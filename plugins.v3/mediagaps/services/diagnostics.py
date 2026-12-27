"""Sanitized diagnostic bundle for one-click support."""
import json
import re
from pathlib import Path

from .ledger import utcnow
from .quick_actions import QuickActionLog

SENSITIVE = re.compile(r'(password|passwd|token|secret|cookie|authorization|api[_-]?key|webhook|pick[_-]?code)', re.I)
QUERY_SECRET_RE = re.compile(r'([?&](?:token|api[_-]?key|password|secret|access_token)=)[^&\s]+', re.I)


def _sanitize(value):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if SENSITIVE.search(str(key)):
                out[key] = '<redacted>'
            else:
                out[key] = _sanitize(item)
        return out
    if isinstance(value, list):
        return [_sanitize(v) for v in value]
    if isinstance(value, str):
        if QUERY_SECRET_RE.search(value):
            return QUERY_SECRET_RE.sub(r'\1<redacted>', value)
        if SENSITIVE.search(value):
            return '<redacted-sensitive>'
    return value


def _log_tail():
    try:
        from app.runtime.settings import get_runtime_setting
        path = Path(get_runtime_setting('LOG_PATH')) / 'plugins' / 'mediagaps.log'
        if not path.exists():
            return {'path': str(path), 'lines': []}
        with path.open('rb') as handle:
            handle.seek(max(0, path.stat().st_size - 131072))
            lines = handle.read(131072).decode('utf-8', errors='replace').splitlines()[-200:]
        lines = ['<redacted>' if SENSITIVE.search(line) else line for line in lines]
        return {'path': str(path), 'lines': lines}
    except Exception as exc:
        return {'path': None, 'error': type(exc).__name__, 'lines': []}


def _brief_task(task):
    return {k: task.get(k) for k in ('id', 'kind', 'state', 'phase', 'generation', 'source_generation',
        'created_at', 'updated_at', 'requests', 'metadata_done', 'dirty_count', 'dirty_done', 'code',
        'target_key', 'library_retries', 'storage_done', 'storage_total')} | {
        'error_count': len(task.get('errors') or []),
        'metadata_pending': len(task.get('metadata_queue') or []),
        'errors': (task.get('errors') or [])[:10],
        'libraries': task.get('libraries') or [],
        'library_index': task.get('library_index'), 'offset': task.get('offset'), 'total': task.get('total')}


def _storage_sync_summary(store):
    if not store:
        return None
    rows = store.list_all('storage_sync')
    pending = sum(1 for r in rows if r.get('state') in ('pending', 'synced_waiting_emby'))
    timeout = sum(1 for r in rows if r.get('state') == 'timeout')
    return {
        'total': len(rows),
        'pending': pending,
        'timeout': timeout,
        'recent': [
            {k: r.get(k) for k in ('group_key', 'state', 'mode', 'attempts', 'last_triggered_at',
                                   'next_recheck_at', 'last_error', 'unit_count')}
            for r in sorted(rows, key=lambda x: x.get('last_triggered_at') or '', reverse=True)[:20]
        ],
    }


def build_bundle(plugin):
    store = plugin.store
    tasks = store.list_all('tasks') if store else []
    active = store.get('state', 'active') if store else None
    notify_state = store.get('state', 'notify_state', {}) if store else {}
    notify_pending = store.get('state', 'notify_pending', {}) if store else {}
    generated = utcnow()
    return _sanitize({
        'generated_at': generated,
        'plugin_version': plugin.plugin_version,
        'host_fingerprint': plugin.fingerprint,
        'startup_error': plugin.startup_error,
        'startup_timings': getattr(plugin, 'startup_timings', {}),
        'context': getattr(plugin, 'context', {}),
        'config': getattr(plugin, 'config', {}),
        'active': active,
        'poll_state': store.get('state', 'poll_state', {}) if store else {},
        'scan_retry': store.get('state', 'scan_retry', {}) if store else {},
        'storage_sync': _storage_sync_summary(store),
        'notify': {
            'last_sent_at': (notify_state or {}).get('last_sent_at'),
            'last_title': (notify_state or {}).get('last_title'),
            'last_count': (notify_state or {}).get('last_count', 0),
            'pending_count': len((notify_pending or {}).get('items') or []),
        },
        'subscription_snapshot': (getattr(plugin, 'coverage').info(plugin.config.get('mp_overlay_ttl_seconds', 60))
                                  if getattr(plugin, 'coverage', None) else None),
        'quick_actions': [QuickActionLog.result(row) for row in QuickActionLog(store).recent(50)] if store else [],
        'quick_unresolved': store.list_all('quick_target_locks') if store else [],
        'capabilities': plugin.capabilities(),
        'tasks': [_brief_task(t) for t in tasks],
        'diagnostics': (store.get('diagnostics', active['generation'], {'items': []}) if active and store else {}),
        'log': _log_tail(),
    })


def bundle_text(plugin):
    return json.dumps(build_bundle(plugin), ensure_ascii=False, indent=2)
