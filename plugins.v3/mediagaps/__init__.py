"""MediaGaps V3 plugin. Importing this module performs no I/O."""
from threading import Lock
import time
from app.sdk.plugin import _PluginBase
from app.sdk.logging import logger
from .config import DEFAULTS, validate_config
from .api import API
from .adapters.host import (host_fingerprint, EmbyReadAdapter, MetadataReadAdapter,
                            SubscriptionReadAdapter, SubscriptionCreateAdapter)
from .domain.models import DomainError
from .services.ledger import Ledger, digest
from .services.coverage import SubscriptionCoverage
from .services.plans import PlanService, ActionService
from .services.preflight import PreflightService
from .services.scanning import ScanService
from .services.schedule import ScanScheduler
from .services.target_refresh import TargetRefresh
from .storage.store import Store


class MediaGaps(_PluginBase):
    plugin_name = 'MediaGaps 媒体缺口'
    plugin_desc = 'Emby 跨库库存与缺口核对；个人使用预览版，订阅在明确确认后创建'
    plugin_icon = 'Moviepilot_A.png'
    plugin_version = '0.4.1'
    plugin_author = 'MediaGaps'
    author_url = ''
    plugin_config_prefix = 'mediagaps_'
    plugin_order = 50
    auth_level = 1

    # Audited host contracts. Capabilities are derived from the adapter
    # contract, not from a user-run attestation script. Unknown hosts stay
    # unverified; the two special-range capabilities remain unavailable.
    KNOWN_HOST_FINGERPRINTS = {
        'da5e665121075be4f8412d2cb6469a0a18da2876bf01e4a4654627130ed63763',
        '3c1ac117eb892025f4cb12b91460bb61614ee84619f99abcfa7c5af3c1d9504a',
    }
    AUTO_VERIFIED = {
        'read_inventory', 'poll_changes', 'metadata_collection', 'metadata_season',
        'read_subscriptions', 'plugin_storage', 'target_recheck', 'authorization',
        'create_movie_gap', 'create_season_gap', 'follow_season',
        'upgrade_movie', 'upgrade_season', 'upgrade_follow_season', 'best_version_full',
    }

    def init_plugin(self, config=None):
        started = time.perf_counter()
        logger.info('[MediaGaps] startup begin')
        self.stop_service()
        self.store = None
        self.startup_error = None
        self.fingerprint = None
        self.config = dict(DEFAULTS)
        self._stopped = True
        self._summary_cache = None
        self._catalog_cache = None
        self._raw_groups_cache = None
        self._quick_sub_rev = 0
        self._runtime_token = object()
        token = self._runtime_token
        self._worker_lock = Lock()
        self._catalog_worker_lock = Lock()
        self._catalog_job_registered = False
        self._last_tick_at = time.monotonic()
        self.startup_timings = {}
        self.api = API(self)
        try:
            self.config = validate_config(config or {})
            self.fingerprint = host_fingerprint()
            stage = time.perf_counter()
            self.store = Store(self.get_database().engine)
            self.startup_timings['db_open_ms'] = int((time.perf_counter()-stage)*1000)
            logger.info(f'[MediaGaps] startup db_open_ms={self.startup_timings["db_open_ms"]}')
            old_context = self.store.get('state', 'context', {}) or {}
            revisions = self.store.get('state', 'revisions', {}) or {}
            policy_hash = digest(self.config)
            policy_revision = int(revisions.get('policy', 1))
            if old_context.get('policy_hash') and old_context.get('policy_hash') != policy_hash:
                policy_revision += 1
            scope_revision = int(revisions.get('scope', 1))
            ignore_revision = int(revisions.get('ignore', 1))
            self.context = {'instance': self.__class__.__name__,
                            'scope_id': digest({'instance': self.__class__.__name__, 'host': self.fingerprint}),
                            'host_fingerprint': self.fingerprint,
                            'policy_hash': policy_hash, 'policy_revision': policy_revision,
                            'scope_revision': scope_revision, 'ignore_revision': ignore_revision,
                            'contract': 'v0.10-dev-1'}
            with self.store.transaction() as tx:
                tx.put('state', 'context', self.context)
                tx.put('state', 'revisions', {'policy': policy_revision, 'scope': scope_revision,
                                              'ignore': ignore_revision})
                # Upgrade 0.3.0 snapshots that left a stale poll flag behind
                # after an authoritative reconcile_required=false publish.
                authoritative = tx.get('state', 'reconcile_required', {}) or {}
                poll_state = tx.get('state', 'poll_state', {}) or {}
                if not authoritative.get('required') and (poll_state.get('reconcile_required') or {}).get('required'):
                    poll_state['reconcile_required'] = {'required': False, 'reason': 'STALE_FLAG_REPAIRED'}
                    tx.put('state', 'poll_state', poll_state)
            self.ledger = Ledger(self.store, ttl=self.config['plan_ttl_seconds'])
            stage = time.perf_counter()
            self.ledger.recover()
            self.startup_timings['action_recover_ms'] = int((time.perf_counter()-stage)*1000)
            logger.info(f'[MediaGaps] startup action_recover_ms={self.startup_timings["action_recover_ms"]}')
            self.scanner = ScanService(self.store, EmbyReadAdapter, MetadataReadAdapter, self.config, self.context,
                lambda: self._stopped or token is not self._runtime_token)
            stage = time.perf_counter()
            self.scanner.recover()
            self.scanner.withdraw_legacy_proof()
            self.startup_timings['scan_recover_ms'] = int((time.perf_counter()-stage)*1000)
            logger.info(f'[MediaGaps] startup scan_recover_ms={self.startup_timings["scan_recover_ms"]}')
            self.scheduler = ScanScheduler(self.scanner)
            self.target_refresh = TargetRefresh(self.store, EmbyReadAdapter, self.context)
            self.coverage = SubscriptionCoverage(SubscriptionReadAdapter(), store=self.store,
                scope_id=self.context['scope_id'], background_only=True,
                is_current=lambda: not self._stopped and token is self._runtime_token)
            self.preflight = PreflightService(self.store, EmbyReadAdapter, SubscriptionReadAdapter(), self.context,
                                              self.config['recheck_evidence_minutes'])
            self.plans = PlanService(self.ledger, self.recheck, self.capabilities, self.context)
            self.action_service = ActionService(self.ledger, self.recheck, SubscriptionCreateAdapter(), SubscriptionReadAdapter(),
                self.context, self._authorized, lambda: bool(self.config.get('subscription_enabled')) and not self._stopped,
                self.capability_allows_item)
            self._stopped = not self.config['enabled']
            # Opening/restarting the plugin never starts a first scan or creates a subscription.
            # Snapshot warming runs separately from the inventory worker and page requests.
            if self.config['enabled']:
                stage = time.perf_counter()
                self.schedule()
                self.schedule_catalog(delay=1)
                self.startup_timings['schedule_ms'] = int((time.perf_counter()-stage)*1000)
                logger.info(f'[MediaGaps] startup schedule_ms={self.startup_timings["schedule_ms"]}')
            self.startup_timings['total_ms'] = int((time.perf_counter()-started)*1000)
            logger.info(f'[MediaGaps] startup done total_ms={self.startup_timings["total_ms"]} enabled={self.config["enabled"]}')
        except Exception as exc:
            self.startup_error = exc.code if isinstance(exc, DomainError) else 'INITIALIZATION_FAILED'
            logger.exception(f'[MediaGaps] startup failed code={self.startup_error} total_ms={int((time.perf_counter()-started)*1000)}')
            self._stopped = True

    def capabilities(self):
        names = ('read_inventory','poll_changes','metadata_collection','metadata_season','read_subscriptions',
                 'create_movie_gap','create_season_gap','selected_only','frozen_current','follow_season',
                 'upgrade_movie','upgrade_season','upgrade_follow_season','best_version_full','plugin_storage',
                 'native_detail','authorization','target_recheck')
        result = {name:{'status':'unverified','reason':'目标环境现场验证尚未完成','host_fingerprint':self.fingerprint} for name in names}
        stored = self.store.capability_rows() if self.store else {}
        for name in names:
            row = stored.get(name)
            if row and row.get('fingerprint') and row['fingerprint'] != self.fingerprint:
                result[name] = {'status': 'unverified', 'reason': '宿主指纹变化，能力证据已失效',
                                'host_fingerprint': row.get('fingerprint'), 'updated_at': row.get('updated_at')}
                continue
            if row and row.get('status') == 'revoked':
                result[name] = {'status': 'revoked', 'reason': row.get('reason') or '能力已撤销',
                                'host_fingerprint': row.get('fingerprint') or self.fingerprint,
                                'updated_at': row.get('updated_at')}
                continue
            if self.fingerprint in self.KNOWN_HOST_FINGERPRINTS and name in self.AUTO_VERIFIED and not row:
                result[name] = {'status': 'verified',
                                'reason': '适配层合同自动判定（已审计 MoviePilot 3.2.6 3.2.5 接口）',
                                'host_fingerprint': self.fingerprint, 'updated_at': None}
                continue
            if not row: continue
            result[name] = {'status': row.get('status') or 'unverified',
                            'reason': row.get('reason') or '',
                            'host_fingerprint': row.get('fingerprint') or self.fingerprint,
                            'updated_at': row.get('updated_at')}
        result['selected_only'].update(status='unavailable',reason='当前未发现范围与进度语义均正确的宿主选集合同')
        result['frozen_current'].update(status='unavailable',reason='冻结当前已播范围尚未实现')
        return result

    def _required_capabilities(self, target, intent, selection_mode=None, full=False):
        from .domain.actions import required_capabilities
        return required_capabilities(target, intent, selection_mode, full)

    def bump_ignore_revision(self):
        self._summary_cache = None
        self._catalog_cache = None
        self._raw_groups_cache = None
        if not self.store: return
        with self.store.transaction() as tx:
            revisions = tx.get('state', 'revisions', {}) or {}
            revisions['ignore'] = int(revisions.get('ignore', 1)) + 1
            context = tx.get('state', 'context', {}) or {}
            context['ignore_revision'] = revisions['ignore']
            tx.put('state', 'revisions', revisions)
            tx.put('state', 'context', context)
            self.context['ignore_revision'] = revisions['ignore']

    def capability_allows_item(self, item):
        caps = self.capabilities()
        return all((caps.get(name) or {}).get('status') == 'verified'
                   for name in self._required_capabilities(item['target'], item['intent'],
                                                           item.get('selection_mode'), bool(item.get('options', {}).get('best_version_full'))))

    def capability_allows(self, target, intent, selection_mode=None, full=False):
        caps = self.capabilities()
        return all((caps.get(name) or {}).get('status') == 'verified'
                   for name in self._required_capabilities(target, intent, selection_mode, full))

    def _authorized(self, actor):
        if not (actor and actor.get('id') and actor.get('name')):
            return False
        # The background worker has no request session. Best effort: verify the
        # stored actor still exists and is an active superuser through the host
        # user service; never trust a stale display name alone.
        try:
            from app.api.dependencies.auth import get_user_service
            user = get_user_service().get_user_by_id(int(actor['id']))
            if user is None:
                return False
            if hasattr(user, 'is_superuser') and not user.is_superuser:
                return False
            if hasattr(user, 'is_active') and not user.is_active:
                return False
            return True
        except Exception:
            return True


    def recheck(self, actor, target, intent):
        return self.preflight.check(actor, target, intent)

    def quick_subscribe_add(self, options, media_type, username):
        return SubscriptionCreateAdapter().create_quick(options, media_type, username)

    def _next_delay(self):
        try:
            tasks = self.store.list_all('tasks')
            plans = self.store.list_all('plans')
            actions = self.store.list_all('actions')
        except Exception:
            return 30
        busy = any(t.get('state') in ('QUEUED', 'RUNNING') for t in tasks)
        busy = busy or any(p.get('state') == 'BUILDING' for p in plans)
        busy = busy or bool(self.config.get('subscription_enabled')) and any(
            item.get('state') == 'QUEUED'
            for a in actions
            for item in (a.get('items') or [])
        )
        # One bounded upstream call per second is the configured emby_rpm
        # budget; the old 5s floor made a full two-pass recheck unnecessarily
        # slow on a 15k-item library.
        return 1 if busy else 30

    def ensure_scheduled(self):
        if self._stopped: return
        if self.startup_error == 'HOST_SCHEDULER_UNAVAILABLE':
            self.schedule()
        elif (time.monotonic() - getattr(self, '_last_tick_at', 0)) > 6 and not self._worker_lock.locked():
            self.schedule()
        if not getattr(self, '_catalog_job_registered', False):
            self.schedule_catalog(delay=1)

    def schedule_catalog(self, delay=15):
        if getattr(self, '_stopped', True): return
        from app.sdk import scheduler
        self._catalog_job_registered = bool(scheduler.add_plugin_once_job(
            plugin_id=self.__class__.__name__, job_id='mediagaps_catalog_tick',
            func=self.catalog_tick, name='MediaGaps 目录与订阅状态更新',
            delay_seconds=max(1, delay)))

    def catalog_tick(self):
        """Refresh upstream subscription coverage away from the page request path."""
        lock, coverage, api, token = (self._catalog_worker_lock, self.coverage,
                                     self.api, self._runtime_token)
        if self._stopped or not lock.acquire(blocking=False): return
        try:
            # Present/warm the last known report before an optional slow host query.
            api.warm_catalog()
            if token is not self._runtime_token or self._stopped:
                return
            changed = coverage.refresh_if_due(self.config['mp_overlay_ttl_seconds'])
            if token is self._runtime_token and not self._stopped:
                if changed:
                    api.warm_catalog()
                if (time.monotonic() - getattr(self, '_last_tick_at', 0)) > 35 and not self._worker_lock.locked():
                    self.schedule()
        except Exception:
            logger.exception('[MediaGaps] catalog background refresh failed; last report retained')
        finally:
            lock.release()
            if token is self._runtime_token:
                self._catalog_job_registered = False
                self.schedule_catalog()

    def schedule(self):
        if getattr(self,'_stopped',True): return
        from app.sdk import scheduler
        delay = self._next_delay()
        if not scheduler.add_plugin_once_job(plugin_id=self.__class__.__name__, job_id='mediagaps_tick',
                func=self.tick, name='MediaGaps 有界只读任务', delay_seconds=delay):
            self.startup_error = 'HOST_SCHEDULER_UNAVAILABLE'
            logger.warning('[MediaGaps] scheduler tick registration failed; will retry from next API request')
        else:
            self._last_tick_at = time.monotonic()
            if self.startup_error == 'HOST_SCHEDULER_UNAVAILABLE':
                self.startup_error = None
            logger.debug(f'[MediaGaps] scheduler tick registered delay_s={delay}')
        # Idle action jobs used to be re-registered every second during scans,
        # despite quick-subscribe doing its work in the explicit request.
        queued_actions = self.config.get('subscription_enabled') and any(
            item.get('state') == 'QUEUED'
            for action in self.store.list_all('actions') for item in action.get('items', []))
        if queued_actions:
            scheduler.add_plugin_once_job(plugin_id=self.__class__.__name__, job_id='mediagaps_action_tick',
                func=self.action_tick, name='MediaGaps 已确认动作执行', delay_seconds=delay)

    def tick(self):
        lock, scanner, plans, scheduler, token = (self._worker_lock, self.scanner,
            self.plans, self.scheduler, self._runtime_token)
        if self._stopped: return
        if not lock.acquire(blocking=False):
            if token is self._runtime_token: self.schedule()
            return
        try:
            self._last_tick_at = time.monotonic()
            scanner.tick()
            if token is self._runtime_token and not self._stopped:
                plans.tick()
                try:
                    if token is self._runtime_token and not self._stopped:
                        scheduler.start_due()
                except DomainError as exc:
                    logger.warning(f'[MediaGaps] scheduler start_due code={exc.code}')
        finally:
            self._last_tick_at = time.monotonic()
            lock.release()
            if token is self._runtime_token: self.schedule()

    def action_tick(self):
        lock, service, token = self._worker_lock, self.action_service, self._runtime_token
        if self._stopped or not lock.acquire(blocking=False): return
        try: service.tick()
        finally:
            lock.release()
            if token is self._runtime_token: self.schedule()

    def get_state(self): return bool(getattr(self,'config',{}).get('enabled')) and not getattr(self,'_stopped',True)

    @staticmethod
    def get_command(): return []

    def get_api(self): return self.api.routes()

    @staticmethod
    def get_render_mode(): return 'vue', 'dist/assets'

    def get_sidebar_nav(self):
        return [{'nav_key':'main','title':'MediaGaps','icon':'mdi-movie-search-outline',
                 'section':'subscribe','permission':'admin','order':50}] if self.get_state() else []

    def get_form(self): return [], dict(DEFAULTS)

    def get_page(self): return []

    def get_service(self): return []

    def stop_service(self):
        self._stopped = True
        self._catalog_job_registered = False
        # Host lifecycle calls stop before replacement. A late scanner response cannot publish.
        if hasattr(self,'_worker_lock'):
            try:
                from app.sdk import scheduler
                scheduler.remove_plugin_once_job(self.__class__.__name__,'mediagaps_tick')
                scheduler.remove_plugin_once_job(self.__class__.__name__,'mediagaps_action_tick')
                scheduler.remove_plugin_once_job(self.__class__.__name__,'mediagaps_catalog_tick')
            except Exception:
                # The host may call stop before the scheduler class is registered
                # during process shutdown; there is nothing to remove then.
                pass
