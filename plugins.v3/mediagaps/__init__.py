"""MediaGaps V3 plugin. Importing this module performs no I/O."""
from threading import Lock
import time
from app.sdk.plugin import _PluginBase
from app.sdk.logging import logger
from .config import DEFAULTS, validate_config
from .api import API
from .adapters.host import (
    host_fingerprint, runtime_contract_check, list_emby_servers,
    EmbyReadAdapter, EmbyRefreshAdapter, MetadataReadAdapter, SubscriptionReadAdapter, SubscriptionCreateAdapter,
)
from .domain.models import DomainError
from .services.ledger import digest
from .services.coverage import SubscriptionCoverage
from .services.notify import GapNotifier
from .services.scanning import ScanService
from .services.schedule import ScanScheduler
from .services.storage_sync import StorageSyncService
from .services.storage_verify import StorageVerifier
from .services.target_refresh import TargetRefresh
from .storage.store import Store


class MediaGaps(_PluginBase):
    plugin_name = 'MediaGaps 媒体缺口'
    plugin_desc = 'Emby 跨库库存核对与媒体缺口工作台；STRM 与本地统一识别，支持 115 存储核验自愈入库与一键补缺洗版'
    plugin_icon = 'Moviepilot_A.png'
    plugin_version = '0.5.7'
    plugin_author = 'MediaGaps'
    author_url = 'https://github.com/Ayulog/MediaGaps'
    plugin_config_prefix = 'mediagaps_'
    plugin_order = 50
    auth_level = 1

    def _emby_factory(self):
        return EmbyReadAdapter(
            server_name=self.config.get('emby_server', ''),
            excluded_library_ids=self.config.get('excluded_libraries') or (),
        )

    def _emby_refresh_factory(self):
        return EmbyRefreshAdapter(server_name=self.config.get('emby_server', ''))

    def _send_notification(self, title, text):
        from app.schemas.types import NotificationType
        self.post_message(mtype=NotificationType.Plugin, title=title, text=text)

    def list_emby_servers(self):
        return list_emby_servers()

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
            self.startup_timings['db_open_ms'] = int((time.perf_counter() - stage) * 1000)
            logger.info(f'[MediaGaps] startup db_open_ms={self.startup_timings["db_open_ms"]}')
            old_context = self.store.get('state', 'context', {}) or {}
            revisions = self.store.get('state', 'revisions', {}) or {}
            policy_hash = digest(self.config)
            policy_revision = int(revisions.get('policy', 1))
            if old_context.get('policy_hash') and old_context.get('policy_hash') != policy_hash:
                policy_revision += 1
            scope_config_hash = digest({
                'emby_server': self.config.get('emby_server', ''),
                'excluded_libraries': self.config.get('excluded_libraries') or [],
            })
            scope_revision = int(revisions.get('scope', 1))
            if old_context.get('scope_config_hash') and old_context.get('scope_config_hash') != scope_config_hash:
                scope_revision += 1
            ignore_revision = int(revisions.get('ignore', 1))
            self.context = {
                'instance': self.__class__.__name__,
                'scope_id': digest({'instance': self.__class__.__name__, 'host': self.fingerprint}),
                'host_fingerprint': self.fingerprint,
                'policy_hash': policy_hash,
                'policy_revision': policy_revision,
                'scope_config_hash': scope_config_hash,
                'scope_revision': scope_revision,
                'ignore_revision': ignore_revision,
                'contract': 'v0.10-dev-1',
            }
            with self.store.transaction() as tx:
                tx.put('state', 'context', self.context)
                tx.put('state', 'revisions', {'policy': policy_revision, 'scope': scope_revision,
                                              'ignore': ignore_revision})
                authoritative = tx.get('state', 'reconcile_required', {}) or {}
                poll_state = tx.get('state', 'poll_state', {}) or {}
                if not authoritative.get('required') and (poll_state.get('reconcile_required') or {}).get('required'):
                    poll_state['reconcile_required'] = {'required': False, 'reason': 'STALE_FLAG_REPAIRED'}
                    tx.put('state', 'poll_state', poll_state)
            self.notifier = GapNotifier(self.store, self.config, send_fn=self._send_notification)
            self.storage_verifier = StorageVerifier(self.store, self.config)
            self.storage_sync = StorageSyncService(
                self.store, self.config, emby_refresh_factory=self._emby_refresh_factory,
            )
            self.scanner = ScanService(
                self.store, self._emby_factory, MetadataReadAdapter, self.config, self.context,
                lambda: self._stopped or token is not self._runtime_token,
                notifier=self.notifier,
                storage_verifier=self.storage_verifier,
                storage_sync=self.storage_sync,
            )
            stage = time.perf_counter()
            self.scanner.recover()
            self.scanner.withdraw_legacy_proof()
            self.startup_timings['scan_recover_ms'] = int((time.perf_counter() - stage) * 1000)
            logger.info(f'[MediaGaps] startup scan_recover_ms={self.startup_timings["scan_recover_ms"]}')
            self.target_refresh = TargetRefresh(
                self.store, self._emby_factory, self.context,
                multi_episode_limit=self.config['multi_episode_limit'],
                strict_identity_scope=self.config.get('strict_identity_scope', True),
                storage_verifier=self.storage_verifier,
                storage_sync=self.storage_sync,
                config=self.config,
            )
            self.scheduler = ScanScheduler(
                self.scanner,
                storage_sync=self.storage_sync,
                target_refresh=self.target_refresh,
                on_catalog_changed=self.invalidate_catalog_cache,
            )
            self.coverage = SubscriptionCoverage(
                SubscriptionReadAdapter(), store=self.store,
                scope_id=self.context['scope_id'], background_only=True,
                is_current=lambda: not self._stopped and token is self._runtime_token,
            )
            self._stopped = not self.config['enabled']
            if self.config['enabled']:
                stage = time.perf_counter()
                self.schedule()
                self.schedule_catalog(delay=1)
                self.startup_timings['schedule_ms'] = int((time.perf_counter() - stage) * 1000)
                logger.info(f'[MediaGaps] startup schedule_ms={self.startup_timings["schedule_ms"]}')
            self.startup_timings['total_ms'] = int((time.perf_counter() - started) * 1000)
            logger.info(f'[MediaGaps] startup done total_ms={self.startup_timings["total_ms"]} enabled={self.config["enabled"]}')
        except Exception as exc:
            self.startup_error = exc.code if isinstance(exc, DomainError) else 'INITIALIZATION_FAILED'
            logger.exception(f'[MediaGaps] startup failed code={self.startup_error} total_ms={int((time.perf_counter()-started)*1000)}')
            self._stopped = True

    def capabilities(self):
        caps = runtime_contract_check()
        for entry in caps.values():
            entry['host_fingerprint'] = self.fingerprint
        return caps

    def invalidate_catalog_cache(self):
        self._summary_cache = None
        self._catalog_cache = None
        self._raw_groups_cache = None

    def bump_ignore_revision(self):
        if not self.store:
            self.invalidate_catalog_cache()
            return
        with self.store.transaction() as tx:
            revisions = tx.get('state', 'revisions', {}) or {}
            new_rev = int(revisions.get('ignore', 1)) + 1
            revisions['ignore'] = new_rev
            context = tx.get('state', 'context', {}) or {}
            context['ignore_revision'] = new_rev
            tx.put('state', 'revisions', revisions)
            tx.put('state', 'context', context)
        self.context['ignore_revision'] = new_rev
        self.invalidate_catalog_cache()

    def quick_subscribe_add(self, options, media_type, username):
        return SubscriptionCreateAdapter().create_quick(options, media_type, username)

    def _next_delay(self):
        try:
            if hasattr(self.store, 'has_active_task'):
                busy = self.store.has_active_task(('QUEUED', 'RUNNING'))
            else:
                tasks = self.store.list_all('tasks')
                busy = any(t.get('state') in ('QUEUED', 'RUNNING') for t in tasks)
        except Exception:
            return 30
        if busy:
            return 1
        storage_sync = getattr(self, 'storage_sync', None)
        if storage_sync is not None:
            try:
                due_delay = storage_sync.next_recheck_delay_seconds()
                if due_delay is not None:
                    return max(1, min(30, int(due_delay)))
            except Exception:
                pass
        return 30

    def ensure_scheduled(self):
        if self._stopped:
            return
        if self.startup_error == 'HOST_SCHEDULER_UNAVAILABLE':
            self.schedule()
        elif (time.monotonic() - getattr(self, '_last_tick_at', 0)) > 6 and not self._worker_lock.locked():
            self.schedule()
        if not getattr(self, '_catalog_job_registered', False):
            self.schedule_catalog(delay=1)

    def schedule_catalog(self, delay=15):
        if getattr(self, '_stopped', True):
            return
        from app.sdk import scheduler
        self._catalog_job_registered = bool(scheduler.add_plugin_once_job(
            plugin_id=self.__class__.__name__, job_id='mediagaps_catalog_tick',
            func=self.catalog_tick, name='MediaGaps 目录与订阅状态更新',
            delay_seconds=max(1, delay)))

    def catalog_tick(self):
        """Refresh upstream subscription coverage away from the page request path."""
        lock, coverage, api, token = (self._catalog_worker_lock, self.coverage,
                                      self.api, self._runtime_token)
        if self._stopped or not lock.acquire(blocking=False):
            return
        try:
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
        if getattr(self, '_stopped', True):
            return
        from app.sdk import scheduler
        delay = self._next_delay()
        if not scheduler.add_plugin_once_job(
                plugin_id=self.__class__.__name__, job_id='mediagaps_tick',
                func=self.tick, name='MediaGaps 有界只读任务', delay_seconds=delay):
            self.startup_error = 'HOST_SCHEDULER_UNAVAILABLE'
            logger.warning('[MediaGaps] scheduler tick registration failed; will retry from next API request')
        else:
            self._last_tick_at = time.monotonic()
            if self.startup_error == 'HOST_SCHEDULER_UNAVAILABLE':
                self.startup_error = None
            logger.debug(f'[MediaGaps] scheduler tick registered delay_s={delay}')

    def tick(self):
        lock, scanner, scheduler, token = (self._worker_lock, self.scanner,
                                           self.scheduler, self._runtime_token)
        if self._stopped:
            return
        if not lock.acquire(blocking=False):
            if token is self._runtime_token:
                self.schedule()
            return
        try:
            self._last_tick_at = time.monotonic()
            scanner.tick()
            if token is self._runtime_token and not self._stopped:
                try:
                    scheduler.start_due()
                except DomainError as exc:
                    logger.warning(f'[MediaGaps] scheduler start_due code={exc.code}')
        finally:
            self._last_tick_at = time.monotonic()
            lock.release()
            if token is self._runtime_token:
                self.schedule()

    def get_state(self):
        return bool(getattr(self, 'config', {}).get('enabled')) and not getattr(self, '_stopped', True)

    @staticmethod
    def get_command():
        return []

    def get_api(self):
        return self.api.routes()

    @staticmethod
    def get_render_mode():
        return 'vue', 'dist/assets'

    def get_sidebar_nav(self):
        return [{'nav_key': 'main', 'title': 'MediaGaps', 'icon': 'mdi-movie-search-outline',
                 'section': 'subscribe', 'permission': 'admin', 'order': 50}] if self.get_state() else []

    def get_form(self):
        return [], dict(DEFAULTS)

    def get_page(self):
        return []

    def get_service(self):
        if not self.get_state():
            return []
        return [{
            'id': 'mediagaps_watchdog',
            'name': 'MediaGaps 调度守护',
            'trigger': 'interval',
            'func': self.ensure_scheduled,
            'kwargs': {'minutes': 5},
        }]

    def stop_service(self):
        self._stopped = True
        self._catalog_job_registered = False
        if hasattr(self, '_worker_lock'):
            try:
                from app.sdk import scheduler
                scheduler.remove_plugin_once_job(self.__class__.__name__, 'mediagaps_tick')
                scheduler.remove_plugin_once_job(self.__class__.__name__, 'mediagaps_catalog_tick')
            except Exception:
                pass
