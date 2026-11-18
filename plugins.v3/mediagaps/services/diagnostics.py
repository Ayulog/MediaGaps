"""Sanitized diagnostic bundle for one-click support."""
import json
import re
from pathlib import Path

from .ledger import utcnow
from .quick_actions import QuickActionLog

SENSITIVE = re.compile(r'(password|passwd|token|secret|cookie|authorization|api[_-]?key)', re.I)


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
    if isinstance(value, str) and SENSITIVE.search(value):
        return '<redacted-sensitive>'
    return value


def _log_tail():
    try:
        from app.runtime.settings import get_runtime_setting
        path = Path(get_runtime_setting('LOG_PATH')) / 'plugins' / 'mediagaps.log'
        if not path.exists():
            return {'path': str(path), 'lines': []}
        # Read a bounded tail even after months of operation.
        with path.open('rb') as handle:
            handle.seek(max(0, path.stat().st_size - 131072))
            lines = handle.read(131072).decode('utf-8', errors='replace').splitlines()[-200:]
        lines = ['<redacted>' if SENSITIVE.search(line) else line for line in lines]
        return {'path': str(path), 'lines': lines}
    except Exception as exc:
        return {'path': None, 'error': type(exc).__name__, 'lines': []}


def _brief_task(task):
    return {k: task.get(k) for k in ('id', 'kind', 'state', 'phase', 'generation', 'source_generation',
        'created_at', 'updated_at', 'requests', 'metadata_done', 'dirty_count', 'code', 'target_key')} | {
        'error_count': len(task.get('errors') or []),
        'metadata_pending': len(task.get('metadata_queue') or []),
        'errors': (task.get('errors') or [])[:10],
        'libraries': task.get('libraries') or [],
        'library_index': task.get('library_index'), 'offset': task.get('offset'), 'total': task.get('total')}


def build_bundle(plugin):
    store = plugin.store
    tasks = store.list_all('tasks') if store else []
    plans = store.list_all('plans') if store else []
    actions = store.list_all('actions') if store else []
    active = store.get('state', 'active') if store else None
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
        'subscription_snapshot': (getattr(plugin, 'coverage').info(plugin.config.get('mp_overlay_ttl_seconds', 60))
                                  if getattr(plugin, 'coverage', None) else None),
        'quick_actions': [QuickActionLog.result(row) for row in QuickActionLog(store).recent(50)] if store else [],
        'quick_unresolved': store.list_all('quick_target_locks') if store else [],
        'capabilities': plugin.capabilities(),
        'tasks': [_brief_task(t) for t in tasks],
        'plans': [{k: p.get(k) for k in ('id', 'state', 'revision', 'actor', 'scope_id',
            'scope_revision', 'policy_revision', 'created_at', 'expires_at', 'risk_ids')} |
            {'item_count': len(p.get('items') or []),
             'ready': sum(1 for i in (p.get('items') or []) if i.get('status') == 'READY')}
            for p in plans],
        'actions': [{k: a.get(k) for k in ('id', 'plan_id', 'state', 'revision', 'actor', 'created_at')} |
            {'items': [{k: i.get(k) for k in ('target_key', 'state', 'code', 'host_id',
                'observed_host_ids', 'observed_history_ids', 'updated_at')}
                for i in (a.get('items') or [])]}
            for a in actions],
        'diagnostics': (store.get('diagnostics', active['generation'], {'items': []}) if active and store else {}),
        'log': _log_tail(),
    })


def bundle_text(plugin):
    return json.dumps(build_bundle(plugin), ensure_ascii=False, indent=2)
