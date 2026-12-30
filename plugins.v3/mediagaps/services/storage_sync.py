"""Self-healing storage sync & delayed Emby recheck service.

Supports three configurable sync modes when a unit exists on cloud storage
(e.g. u115) but is absent from Emby:
  - 'cms_native': Enqueue cursor-safe ('0000...') synthetic copy_folder / upload_file
    events into CMS lift_list via official CMS HTTP APIs and trigger lift sync so CMS
    natively generates .strm, downloads companion subtitles/images, writes cloud_data,
    and refreshes Emby.
  - 'local_strm': Atomically create missing .strm files under strm_local_root without
    ever overwriting existing files, plus optional debounced webhook & Emby refresh.
  - 'webhook': Call configured sync webhook (debounced) + targeted Emby refresh.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import time
from urllib.parse import quote
try:
    from app.sdk.logging import logger
except Exception:  # unit-test/offline imports
    import logging
    logger = logging.getLogger('mediagaps')

from ..domain.gaps import summary
from ..domain.models import DomainError
from .ledger import utcnow
from .storage_verify import norm_posix, parent_posix

SYNC_NS = 'storage_sync'
MAX_AUTO_ATTEMPTS = 3
WEBHOOK_DEBOUNCE_SECONDS = 60
EMBY_REFRESH_DEBOUNCE_SECONDS = 15
DIGIT_RE = re.compile(r'^[0-9]+$')
PICKCODE_RE = re.compile(r'^[A-Za-z0-9_-]{4,64}$')


def _sql_quote(value):
    return "'" + str(value).replace("'", "''") + "'"


def _parse_iso(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _backoff_seconds(base_delay, attempts):
    base = max(10, int(base_delay or 45))
    multipliers = (1, 4, 12)
    mult = multipliers[min(max(0, attempts - 1), len(multipliers) - 1)]
    return min(3600, base * mult)


def render_strm_content(template, file_info):
    """Render .strm content from template without trailing newline (matching CMS format)."""
    tpl = str(template or '').strip()
    if not tpl:
        raise DomainError('SYNC_CONFIG_INCOMPLETE', '未配置 STRM 地址模板')
    pickcode = str(file_info.get('pickcode') or '').strip()
    if '{pickcode}' in tpl and not PICKCODE_RE.fullmatch(pickcode):
        raise DomainError('STRM_PICKCODE_MISSING', '缺少有效的网盘 pickcode，无法生成 STRM')
    name = str(file_info.get('name') or '')
    ext = str(file_info.get('extension') or (name.rsplit('.', 1)[-1] if '.' in name else '')).lstrip('.').lower()
    cloud_path = norm_posix(file_info.get('path') or '')
    fileid = str(file_info.get('fileid') or '')
    values = {
        'pickcode': pickcode,
        'ext': ext,
        'name': name,
        'urlencoded_name': quote(name, safe=''),
        'path': cloud_path,
        'urlencoded_path': quote(cloud_path, safe='/'),
        'fileid': fileid,
    }
    try:
        rendered = tpl.format(**values)
    except KeyError as exc:
        raise DomainError('INVALID_SETTINGS', f'STRM 模板包含未知占位符：{exc}') from exc
    if '\r' in rendered or '\n' in rendered or not rendered.strip():
        raise DomainError('INVALID_SETTINGS', '生成的 STRM 内容无效')
    return rendered


def map_cloud_path_to_local_strm(cloud_path, cloud_prefix, local_root):
    """Map a cloud video path under cloud_prefix into an atomic local .strm Path."""
    root_str = str(local_root or '').strip()
    if not root_str:
        raise DomainError('SYNC_CONFIG_INCOMPLETE', '未配置本地 STRM 根目录')
    c_path = norm_posix(cloud_path)
    c_pref = norm_posix(cloud_prefix) if str(cloud_prefix or '').strip() else '/'
    if c_pref != '/':
        if c_path == c_pref or not c_path.startswith(c_pref + '/'):
            raise DomainError('STRM_PATH_OUT_OF_PREFIX', f'网盘路径不在配置前缀 {c_pref} 之下')
        rel = c_path[len(c_pref) + 1:]
    else:
        rel = c_path.lstrip('/')
    parts = [p for p in rel.split('/') if p]
    if not parts or any(p in ('.', '..') or ':' in p or '\\' in p for p in parts):
        raise DomainError('STRM_PATH_INVALID', '网盘相对路径包含非法目录段')
    filename = parts[-1]
    stem = filename.rsplit('.', 1)[0] if '.' in filename else filename
    parts[-1] = stem + '.strm'
    root_path = Path(root_str).resolve()
    target = (root_path.joinpath(*parts)).resolve()
    try:
        if not target.is_relative_to(root_path):
            raise DomainError('STRM_PATH_TRAVERSAL', '目标 STRM 路径越出本地根目录')
    except AttributeError:
        if str(root_path) not in str(target):
            raise DomainError('STRM_PATH_TRAVERSAL', '目标 STRM 路径越出本地根目录')
    return target


def write_strm_exclusive(target_path, content):
    """Atomically write .strm only when missing; never overwrite an existing file."""
    target_path = Path(target_path)
    if target_path.exists():
        try:
            if target_path.stat().st_size > 0:
                return 'exists'
        except OSError:
            return 'exists'
    target_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with target_path.open('x', encoding='utf-8', newline='') as fh:
            fh.write(content)
        return 'created'
    except FileExistsError:
        return 'exists'


class _DefaultHttpClient:
    """Thin httpx wrapper for CMS API and webhook calls."""

    def request(self, method, url, *, json_body=None, headers=None, timeout=15):
        import httpx
        with httpx.Client(timeout=timeout, follow_redirects=True) as cli:
            resp = cli.request(method, url, json=json_body, headers=headers)
            try:
                body = resp.json()
            except Exception:
                body = resp.text[:500]
            return resp.status_code, body


class CmsNativeReplayer:
    """Native CMS event replayer via /api/auth/login + /api/plugin/sql_exec + /api/sync/lift."""

    def __init__(self, config, http_client=None, clock=time.time):
        self.config = config
        self.http = http_client or _DefaultHttpClient()
        self.clock = clock
        self._jwt = None
        self._jwt_expires_at = 0.0
        self._lid_seq = 0

    def _base_url(self):
        return str(self.config.get('cms_base_url') or '').strip().rstrip('/')

    def _next_safe_lid(self):
        """Generate a 19-digit zero-prefixed lid (< '35...') so CMS get_max_lid cursor never shifts."""
        self._lid_seq = (self._lid_seq + 1) % 1000
        ts = int(self.clock()) % 10_000_000_000
        return f'000000{ts:010d}{self._lid_seq:03d}'

    def _login(self, force=False):
        now = self.clock()
        if not force and self._jwt and now < self._jwt_expires_at:
            return self._jwt
        base = self._base_url()
        user = str(self.config.get('cms_username') or '').strip()
        pwd = str(self.config.get('cms_password') or '')
        if not base or not user or not pwd:
            raise DomainError('SYNC_CONFIG_INCOMPLETE', 'CMS 原生纳管模式需配置 CMS 地址、用户名和密码')
        status, body = self.http.request(
            'POST', f'{base}/api/auth/login',
            json_body={'username': user, 'password': pwd}, timeout=15,
        )
        if status != 200 or not isinstance(body, dict) or str(body.get('code')) != '200':
            raise DomainError('CMS_AUTH_FAILED', 'CMS 登录认证失败，请检查地址与账号密码')
        token = (body.get('data') or {}).get('token')
        if not token:
            raise DomainError('CMS_AUTH_FAILED', 'CMS 登录未返回有效会话令牌')
        self._jwt = str(token)
        self._jwt_expires_at = now + 45 * 60
        return self._jwt

    def _sql_exec(self, sql, retry_auth=True):
        base = self._base_url()
        token = self._login()
        status, body = self.http.request(
            'POST', f'{base}/api/plugin/sql_exec',
            json_body={'sql': sql},
            headers={'Authorization': f'Bearer {token}'},
            timeout=20,
        )
        if status == 401 and retry_auth:
            self._login(force=True)
            return self._sql_exec(sql, retry_auth=False)
        if status != 200 or not isinstance(body, dict) or str(body.get('code')) != '200':
            msg = body.get('msg') if isinstance(body, dict) else ''
            raise DomainError('CMS_SQL_FAILED', f'CMS 接口调用失败：{msg or status}')
        return body.get('data')

    def _trigger_lift(self):
        base = self._base_url()
        api_token = str(self.config.get('cms_api_token') or '').strip()
        if api_token:
            url = f'{base}/api/sync/lift_by_token?token={quote(api_token, safe="")}&type=lift_sync'
            status, body = self.http.request('GET', url, timeout=15)
        else:
            token = self._login()
            status, body = self.http.request(
                'GET', f'{base}/api/sync/lift',
                headers={'Authorization': f'Bearer {token}'},
                timeout=15,
            )
            if status == 401:
                token = self._login(force=True)
                status, body = self.http.request(
                    'GET', f'{base}/api/sync/lift',
                    headers={'Authorization': f'Bearer {token}'},
                    timeout=15,
                )
        if status != 200:
            raise DomainError('CMS_SYNC_TRIGGER_FAILED', f'触发 CMS 增量消费失败（HTTP {status}）')
        if isinstance(body, dict) and str(body.get('code')) not in ('0', '200'):
            raise DomainError('CMS_SYNC_TRIGGER_FAILED', f'CMS 返回失败：{body.get("msg") or body.get("message") or body.get("code")}')
        return True

    def _existing_cloud_fids(self, fids):
        clean_fids = sorted({str(f) for f in fids if f and DIGIT_RE.fullmatch(str(f))})
        if not clean_fids:
            return set()
        found = set()
        for idx in range(0, len(clean_fids), 200):
            chunk = clean_fids[idx:idx + 200]
            in_sql = ','.join(_sql_quote(f) for f in chunk)
            rows = self._sql_exec(f'SELECT fid FROM cloud_data WHERE fid IN ({in_sql})') or []
            for row in rows:
                if isinstance(row, dict) and row.get('fid'):
                    found.add(str(row['fid']))
        return found

    def _pending_lift_file_ids(self):
        rows = self._sql_exec('SELECT item_json FROM lift_list WHERE status = 0') or []
        fids = set()
        for row in rows:
            raw = row.get('item_json') if isinstance(row, dict) else None
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed.get('file_id'):
                    fids.add(str(parsed['file_id']))
            except Exception:
                pass
        return fids

    def replay_items(self, sync_items, storage_reader):
        """Enqueue missing ancestor copy_folder / leaf upload_file events and trigger CMS lift."""
        if not sync_items:
            return {'enqueued': 0, 'skipped_existing': 0, 'triggered': False}
        storage_type = str(self.config.get('storage_type') or 'u115').strip() or 'u115'
        prefix = norm_posix(self.config.get('strm_cloud_prefix') or '/影视')

        # Resolve ancestor chains per unique directory
        ancestors_by_dir = {}
        all_fids = set()
        for item in sync_items:
            dpath = norm_posix(item.get('dir_path') or parent_posix((item.get('file') or {}).get('path') or ''))
            if dpath and dpath not in ancestors_by_dir:
                chain = storage_reader.resolve_ancestors(storage_type, dpath, stop_prefix=prefix) or []
                ancestors_by_dir[dpath] = chain
                for node in chain:
                    if node.get('fileid'):
                        all_fids.add(str(node['fileid']))
            f = item.get('file') or {}
            if f.get('fileid'):
                all_fids.add(str(f['fileid']))
            for comp in item.get('companions') or ():
                if comp.get('fileid'):
                    all_fids.add(str(comp['fileid']))

        existing_fids = self._existing_cloud_fids(all_fids)
        pending_fids = self._pending_lift_file_ids()

        events = []
        queued_fids = set()
        skipped_existing = 0

        for item in sync_items:
            f = item.get('file') or {}
            dpath = norm_posix(item.get('dir_path') or parent_posix(f.get('path') or ''))
            chain = ancestors_by_dir.get(dpath) or []

            # Find highest ancestor folder absent from cloud_data whose parent IS in cloud_data
            missing_folder = None
            for idx, node in enumerate(chain):
                nfid = str(node.get('fileid') or '')
                if not nfid or nfid in existing_fids:
                    continue
                pid = str(node.get('parent_fileid') or (chain[idx - 1].get('fileid') if idx > 0 else '') or '')
                if pid and pid in existing_fids:
                    missing_folder = (node, pid)
                    break

            if missing_folder is not None:
                node, pid = missing_folder
                nfid = str(node['fileid'])
                if nfid in queued_fids or nfid in pending_fids:
                    continue
                queued_fids.add(nfid)
                utime = int(node.get('modify_time') or self.clock())
                payload = {
                    'file_id': nfid,
                    'parent_id': pid,
                    'file_name': str(node.get('name') or ''),
                    'file_category': 0,
                    'file_size': 0,
                    'sha1': '',
                    'pick_code': str(node.get('pickcode') or ''),
                    'update_time': utime,
                    'behavior_type': 'copy_folder',
                }
                events.append(('copy_folder', payload))
                continue

            # Parent folder exists in cloud_data: check whether the video (or companions) is absent from
            # cloud_data OR its local .strm is missing on disk (CMS cloud_data-vs-disk drift).
            # Enqueueing copy_folder on the parent folder is idempotent: CMS skips existing .strm files,
            # natively recreates any missing .strm with real sha1/companions, writes cloud_data, and refreshes Emby.
            parent_node = chain[-1] if chain else None
            parent_fid = str((parent_node.get('fileid') if parent_node else '') or f.get('parent_fileid') or '')
            if not parent_fid or parent_fid not in existing_fids:
                continue
            local_root = str(self.config.get('strm_local_root') or '').strip()
            cloud_prefix = self.config.get('strm_cloud_prefix') or '/影视'

            def _local_strm_present(video_entry):
                if not local_root or not video_entry.get('path'):
                    return False
                try:
                    lp = map_cloud_path_to_local_strm(video_entry.get('path'), cloud_prefix, local_root)
                    return lp.is_file() and lp.stat().st_size > 0
                except Exception:
                    return False

            candidates = [f] + list(item.get('companions') or ())
            needs_copy_folder = False
            for entry in candidates:
                efid = str(entry.get('fileid') or '')
                if not efid or not DIGIT_RE.fullmatch(efid):
                    continue
                if efid in existing_fids:
                    if entry is f:
                        if _local_strm_present(entry):
                            skipped_existing += 1
                        else:
                            # Either local .strm is missing on disk (drift) or strm_local_root is remote/unset
                            needs_copy_folder = True
                    continue
                needs_copy_folder = True
            if not needs_copy_folder:
                continue
            if parent_fid in queued_fids or parent_fid in pending_fids:
                continue
            grandparent_fid = str(
                (parent_node.get('parent_fileid') if parent_node else '')
                or (chain[-2].get('fileid') if len(chain) >= 2 else '')
                or ''
            )
            if not grandparent_fid and DIGIT_RE.fullmatch(parent_fid):
                pid_rows = self._sql_exec(f'SELECT pid FROM cloud_data WHERE fid = {_sql_quote(parent_fid)} LIMIT 1') or []
                if pid_rows and isinstance(pid_rows[0], dict) and pid_rows[0].get('pid'):
                    grandparent_fid = str(pid_rows[0]['pid'])
            if not grandparent_fid:
                continue
            queued_fids.add(parent_fid)
            p_name = str((parent_node.get('name') if parent_node else '') or dpath.rsplit('/', 1)[-1])
            p_pickcode = str((parent_node.get('pickcode') if parent_node else '') or '')
            p_utime = int((parent_node.get('modify_time') if parent_node else 0) or self.clock())
            payload = {
                'file_id': parent_fid,
                'parent_id': grandparent_fid,
                'file_name': p_name,
                'file_category': 0,
                'file_size': 0,
                'sha1': '',
                'pick_code': p_pickcode,
                'update_time': p_utime,
                'behavior_type': 'copy_folder',
            }
            events.append(('copy_folder', payload))

        now_str = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
        for btype, payload in events:
            lid = self._next_safe_lid()
            payload_with_id = dict(payload, id=lid)
            item_json = json.dumps(payload_with_id, ensure_ascii=False, separators=(',', ':'))
            sql = (
                'INSERT INTO lift_list (lid, behavior_type, item_json, status, create_time, last_update_time) '
                f'VALUES ({_sql_quote(lid)}, {_sql_quote(btype)}, {_sql_quote(item_json)}, 0, '
                f'{_sql_quote(now_str)}, {_sql_quote(now_str)})'
            )
            self._sql_exec(sql)

        triggered = False
        if events:
            triggered = self._trigger_lift()
        return {'enqueued': len(events), 'skipped_existing': skipped_existing, 'triggered': triggered}


class StorageSyncService:
    """Orchestrates CMS native replay / local STRM write / webhook / Emby refresh + recheck ledger."""

    def __init__(self, store, config, emby_refresh_factory=None, storage_reader_factory=None,
                 http_client=None, clock=time.time):
        self.store = store
        self.config = config
        self.emby_refresh_factory = emby_refresh_factory
        self.storage_reader_factory = storage_reader_factory
        self.http = http_client or _DefaultHttpClient()
        self.clock = clock
        self._cms_replayer = CmsNativeReplayer(config, http_client=self.http, clock=clock)
        self._last_webhook_at = 0.0
        self._last_emby_refresh_at = 0.0

    def _mode(self):
        return str(self.config.get('storage_sync_mode') or 'cms_native')

    def _trigger_webhook(self, manual=False):
        url = str(self.config.get('sync_webhook_url') or '').strip()
        if not url:
            return False
        now = self.clock()
        if not manual and (now - self._last_webhook_at) < WEBHOOK_DEBOUNCE_SECONDS:
            return False
        status, _ = self.http.request('GET', url, timeout=15)
        self._last_webhook_at = now
        if not (200 <= int(status) < 300):
            raise DomainError('WEBHOOK_FAILED', f'同步 Webhook 返回异常状态码 HTTP {status}')
        return True

    def _refresh_emby(self, *, local_paths=(), series_ids=(), manual=False):
        if not self.config.get('sync_emby_refresh', True):
            return False
        if self.emby_refresh_factory is None:
            return False
        now = self.clock()
        if not manual and not local_paths and not series_ids and (now - self._last_emby_refresh_at) < EMBY_REFRESH_DEBOUNCE_SECONDS:
            return False
        try:
            adapter = self.emby_refresh_factory()
        except Exception as exc:
            logger.warning(f'[MediaGaps] emby_refresh adapter unavailable err={type(exc).__name__}')
            return False
        ok = False
        if local_paths:
            try:
                ok = bool(adapter.notify_media_updated(local_paths)) or ok
            except Exception:
                pass
        for sid in sorted({str(s) for s in (series_ids or ()) if str(s or '').strip()}):
            try:
                ok = bool(adapter.refresh_item(sid)) or ok
            except Exception:
                pass
        if not ok and local_paths:
            try:
                folders = adapter.virtual_folders() or []
                matched_libs = set()
                for lp in local_paths:
                    lp_norm = str(lp).replace('\\', '/').lower()
                    for vf in folders:
                        for loc in vf.get('locations') or ():
                            loc_norm = str(loc).replace('\\', '/').rstrip('/').lower()
                            if loc_norm and lp_norm.startswith(loc_norm + '/'):
                                matched_libs.add(vf['id'])
                for lid in sorted(matched_libs):
                    ok = bool(adapter.refresh_item(lid)) or ok
            except Exception:
                pass
        if not ok and (now - self._last_emby_refresh_at) >= EMBY_REFRESH_DEBOUNCE_SECONDS:
            try:
                ok = bool(adapter.refresh_root())
            except Exception:
                pass
        if ok:
            self._last_emby_refresh_at = now
        return ok

    def sync_group_items(self, group_key, sync_items, *, series_ids=(), manual=False):
        """Execute configured sync strategy for storage-present items in a group and record recheck ledger."""
        if not sync_items:
            return {'status': 'noop', 'synced': 0, 'mode': self._mode(), 'message': '没有可同步的网盘文件'}
        existing = self.store.get(SYNC_NS, group_key) if self.store else None
        unit_keys = sorted({str(it['unit_key']) for it in sync_items if it.get('unit_key')})
        if (not manual and existing and existing.get('state') == 'timeout'
                and set(existing.get('unit_keys') or ()) >= set(unit_keys)):
            return {'status': 'timeout', 'synced': 0, 'mode': self._mode(), 'message': '此前同步已超时，请手动点击“同步入库”重试'}

        mode = self._mode()
        created_paths = []
        detail = {'mode': mode, 'enqueued': 0, 'strm_created': 0, 'strm_exists': 0, 'webhook_ok': False, 'emby_refresh_ok': False}
        err_msg = None

        try:
            if mode == 'cms_native':
                storage_reader = self.storage_reader_factory() if self.storage_reader_factory else None
                if storage_reader is None:
                    from ..adapters.host import CloudStorageReadAdapter
                    storage_reader = CloudStorageReadAdapter()
                res = self._cms_replayer.replay_items(sync_items, storage_reader)
                detail['enqueued'] = res.get('enqueued', 0)
                detail['cms_triggered'] = bool(res.get('triggered'))
                # If already in cloud_data (0 newly enqueued) or as extra safety, nudge Emby refresh
                if res.get('skipped_existing') or series_ids:
                    detail['emby_refresh_ok'] = self._refresh_emby(series_ids=series_ids, manual=manual)
            elif mode == 'local_strm':
                cloud_prefix = self.config.get('strm_cloud_prefix') or '/影视'
                local_root = self.config.get('strm_local_root') or ''
                tpl = self.config.get('strm_url_template') or ''
                for it in sync_items:
                    f = it.get('file') or {}
                    target_path = map_cloud_path_to_local_strm(f.get('path'), cloud_prefix, local_root)
                    content = render_strm_content(tpl, f)
                    action = write_strm_exclusive(target_path, content)
                    if action == 'created':
                        detail['strm_created'] += 1
                    else:
                        detail['strm_exists'] += 1
                    created_paths.append(str(target_path))
                if self.config.get('sync_webhook_url'):
                    detail['webhook_ok'] = self._trigger_webhook(manual=manual)
                detail['emby_refresh_ok'] = self._refresh_emby(
                    local_paths=created_paths, series_ids=series_ids, manual=manual,
                )
            else:  # 'webhook'
                if self.config.get('sync_webhook_url'):
                    detail['webhook_ok'] = self._trigger_webhook(manual=manual)
                detail['emby_refresh_ok'] = self._refresh_emby(series_ids=series_ids, manual=manual)
        except Exception as exc:
            err_msg = str(exc) if isinstance(exc, DomainError) else type(exc).__name__
            logger.warning(f'[MediaGaps] storage_sync failed group={group_key} mode={mode} err={err_msg}')

        delay = int(self.config.get('sync_recheck_delay_seconds', 45))
        attempts = 1 if manual or not existing else min(MAX_AUTO_ATTEMPTS, int(existing.get('attempts', 0)) + 1)
        next_at = (datetime.now(timezone.utc) + timedelta(seconds=_backoff_seconds(delay, attempts))).isoformat()
        now_iso = utcnow()
        ledger = {
            'group_key': group_key,
            'unit_keys': unit_keys,
            'unit_count': len(unit_keys),
            'mode': mode,
            'state': 'synced_waiting_emby',
            'attempts': attempts,
            'max_attempts': MAX_AUTO_ATTEMPTS,
            'first_triggered_at': (existing or {}).get('first_triggered_at') or now_iso,
            'last_triggered_at': now_iso,
            'next_recheck_at': next_at,
            'last_error': err_msg,
            'series_ids': sorted({str(s) for s in (series_ids or ()) if str(s or '').strip()}),
            'local_paths': created_paths[:20],
            'timeout_notified': False,
        }
        if self.store is not None:
            with self.store.transaction() as tx:
                tx.put(SYNC_NS, group_key, ledger)

        if err_msg:
            return {'status': 'error', 'synced': 0, 'error': err_msg, **detail}
        return {'status': 'triggered', 'synced': len(unit_keys), 'next_recheck_at': next_at, **detail}

    def clear_owned_units(self, group_key, owned_unit_keys):
        """Remove units that Emby has ingested from the storage_sync ledger."""
        if not self.store or not owned_unit_keys:
            return
        owned_set = set(owned_unit_keys)
        with self.store.transaction() as tx:
            rec = tx.get(SYNC_NS, group_key)
            if not rec:
                return
            remaining = [k for k in (rec.get('unit_keys') or ()) if k not in owned_set]
            if not remaining:
                tx.remove(SYNC_NS, group_key)
            else:
                rec['unit_keys'] = remaining
                rec['unit_count'] = len(remaining)
                tx.put(SYNC_NS, group_key, rec)

    def has_due_recheck(self):
        if not self.store:
            return False
        now = datetime.now(timezone.utc)
        for rec in self.store.list_all(SYNC_NS):
            if rec.get('state') != 'synced_waiting_emby':
                continue
            due = _parse_iso(rec.get('next_recheck_at'))
            if due is None or now >= due:
                return True
        return False

    def next_recheck_delay_seconds(self):
        if not self.store:
            return None
        now = datetime.now(timezone.utc)
        soonest = None
        for rec in self.store.list_all(SYNC_NS):
            if rec.get('state') != 'synced_waiting_emby':
                continue
            due = _parse_iso(rec.get('next_recheck_at'))
            delta = 1 if due is None else max(1, int((due - now).total_seconds()))
            if soonest is None or delta < soonest:
                soonest = delta
        return soonest

    def process_due_rechecks(self, target_refresh, notifier=None, max_groups=5):
        """Run bounded positive Emby rechecks for due storage_sync entries."""
        if not self.store or target_refresh is None:
            return {'checked': 0, 'resolved': 0, 'timed_out': 0}
        active = self.store.get('state', 'active')
        if not active or not active.get('generation'):
            return {'checked': 0, 'resolved': 0, 'timed_out': 0}
        now = datetime.now(timezone.utc)
        due_rows = []
        for rec in self.store.list_all(SYNC_NS):
            if rec.get('state') != 'synced_waiting_emby':
                continue
            due = _parse_iso(rec.get('next_recheck_at'))
            if due is None or now >= due:
                due_rows.append(rec)
        if not due_rows:
            return {'checked': 0, 'resolved': 0, 'timed_out': 0}

        checked = resolved = timed_out = 0
        timeout_entries = []
        delay = int(self.config.get('sync_recheck_delay_seconds', 45))

        for rec in due_rows[:max_groups]:
            gkey = rec['group_key']
            checked += 1
            try:
                target_refresh.refresh_group(gkey, verify_storage=False)
            except Exception as exc:
                logger.warning(f'[MediaGaps] delayed storage recheck failed group={gkey} err={type(exc).__name__}')
                continue

            cur_active = self.store.get('state', 'active')
            if not cur_active or not cur_active.get('generation'):
                continue
            gen = cur_active['generation']
            grp = self.store.get('groups:' + gen, gkey)
            if not grp:
                with self.store.transaction() as tx:
                    tx.remove(SYNC_NS, gkey)
                resolved += 1
                continue

            rows_by_key = {r['key']: r for r in (grp.get('rows') or ()) if r.get('key')}
            remaining = [
                uk for uk in (rec.get('unit_keys') or ())
                if uk in rows_by_key and rows_by_key[uk].get('inventory_state') != 'owned'
            ]
            if not remaining:
                with self.store.transaction() as tx:
                    tx.remove(SYNC_NS, gkey)
                resolved += 1
                continue

            attempts = int(rec.get('attempts', 1))
            max_att = int(rec.get('max_attempts', MAX_AUTO_ATTEMPTS))
            if attempts < max_att:
                # Re-nudge Emby refresh once before next backoff window
                try:
                    self._refresh_emby(
                        local_paths=rec.get('local_paths') or (),
                        series_ids=rec.get('series_ids') or (),
                        manual=False,
                    )
                except Exception:
                    pass
                next_attempts = attempts + 1
                rec['attempts'] = next_attempts
                rec['unit_keys'] = remaining
                rec['unit_count'] = len(remaining)
                rec['next_recheck_at'] = (
                    datetime.now(timezone.utc) + timedelta(seconds=_backoff_seconds(delay, next_attempts))
                ).isoformat()
                with self.store.transaction() as tx:
                    tx.put(SYNC_NS, gkey, rec)
            else:
                timed_out += 1
                with self.store.transaction() as tx:
                    live_active = tx.get('state', 'active')
                    if live_active and live_active.get('generation') == gen:
                        live_grp = tx.get('groups:' + gen, gkey)
                        if live_grp:
                            changed = False
                            for r in live_grp.get('rows') or ():
                                if r.get('key') in remaining and r.get('storage_state') == 'present':
                                    r['diagnostic_codes'] = ['STORAGE_SYNC_TIMEOUT']
                                    if isinstance(r.get('storage_evidence'), dict):
                                        r['storage_evidence'] = dict(r['storage_evidence'], sync_status='timeout')
                                    changed = True
                                    timeout_entries.append({
                                        'key': r['key'],
                                        'group_key': gkey,
                                        'group_title': live_grp.get('title') or r.get('title') or gkey,
                                        'title': r.get('title') or live_grp.get('title') or r['key'],
                                        'year': r.get('year'),
                                        'media_type': r.get('media_type'),
                                        'media_id': str(r.get('media_id') or ''),
                                        'season': r.get('season'),
                                        'episode': r.get('episode'),
                                    })
                            if changed:
                                live_grp['summary'] = summary(
                                    live_grp['rows'],
                                    not bool(live_active.get('partial')) and not bool(live_grp.get('metadata_stale')),
                                    live_active.get('coverage') == 'complete',
                                )
                                tx.put('groups:' + gen, gkey, live_grp)
                                all_groups = tx.list_all('groups:' + gen)
                                report_rows = [row for g in all_groups if not g.get('historical') for row in g.get('rows', [])]
                                tx.put('state', 'active', dict(
                                    live_active,
                                    observed_at=utcnow(),
                                    catalog_revision=int(live_active.get('catalog_revision', 0)) + 1,
                                    summary=summary(
                                        report_rows,
                                        bool(live_active.get('metadata_complete')),
                                        live_active.get('coverage') == 'complete',
                                    ),
                                ))
                    rec['state'] = 'timeout'
                    rec['unit_keys'] = remaining
                    rec['unit_count'] = len(remaining)
                    rec['next_recheck_at'] = None
                    rec['timeout_notified'] = True
                    tx.put(SYNC_NS, gkey, rec)

        if timeout_entries and notifier is not None and hasattr(notifier, 'notify_sync_timeouts'):
            try:
                notifier.notify_sync_timeouts(timeout_entries)
            except Exception:
                logger.warning('[MediaGaps] notify_sync_timeouts failed')

        return {'checked': checked, 'resolved': resolved, 'timed_out': timed_out}
