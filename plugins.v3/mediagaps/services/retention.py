"""Explicit, conservative removal of old report generations.

Only generation-scoped, reproducible records are eligible. Current report,
user rules, tracked targets, quick actions, idempotency and locks are
never selected by the data prefix list below.
"""
from datetime import datetime, timezone, timedelta
import time
from ..domain.models import DomainError

DATA_PREFIXES = ('groups:', 'items:', 'title_items:', 'recheck_seen:', 'recheck_first:', 'recheck_second:')
REPORT_KINDS = {'baseline', 'target_refresh', 'report_rebuild', 'metadata_retry', 'proof_withdrawal'}


def _generation(namespace):
    for prefix in DATA_PREFIXES:
        if namespace.startswith(prefix):
            rest = namespace[len(prefix):]
            if prefix in ('recheck_seen:', 'recheck_first:', 'recheck_second:'):
                return rest.split(':', 1)[0]
            return rest
    return None


def cleanup_generations(store, keep=5, vacuum=True):
    if type(keep) is not int or not 2 <= keep <= 10:
        raise DomainError('INVALID_RANGE')
    with store.transaction() as tx:
        active = tx.get('state', 'active')
        if not active:
            raise DomainError('REPORT_REQUIRED')
        tasks = tx.list_all('tasks')
        if any(t.get('state') in ('QUEUED', 'RUNNING', 'PAUSED') for t in tasks):
            raise DomainError('SCAN_ALREADY_ACTIVE')
        successful = {}
        for task in tasks:
            if task.get('state') == 'SUCCEEDED' and task.get('generation') and (
                    task.get('kind') in REPORT_KINDS or not task.get('kind')):
                successful.setdefault(task['generation'], task)
        ordered = sorted(successful.values(), key=lambda t: t.get('created_at') or '', reverse=True)
        keep_generations = []
        candidates = [{'generation': active['generation']}] + ordered
        for task in candidates:
            generation = task['generation']
            if generation not in keep_generations:
                keep_generations.append(generation)
            if len(keep_generations) >= keep:
                break
        protected = set(keep_generations)
        keep_inventories = set()
        active_inventory = active.get('inventory_generation')
        if active_inventory:
            keep_inventories.add(active_inventory)
        for generation in keep_generations:
            task = successful.get(generation)
            inventory = (task or {}).get('inventory_generation', generation)
            if inventory:
                keep_inventories.add(inventory)
        protected.update(keep_inventories)
        inv_prefixes = ('items:', 'title_items:', 'recheck_seen:', 'recheck_first:', 'recheck_second:')
        deleted_namespaces, deleted_generations, deleted_records = [], set(), 0
        for namespace in list(tx.namespaces()):
            generation = _generation(namespace)
            if not generation or not namespace.startswith(DATA_PREFIXES):
                continue
            required = keep_inventories if namespace.startswith(inv_prefixes) else keep_generations
            if generation in required:
                continue
            deleted_records += tx.count_namespace(namespace)
            tx.delete_namespace(namespace)
            deleted_namespaces.append(namespace)
            deleted_generations.add(generation)
        for generation in tx.keys('diagnostics'):
            if generation in keep_generations:
                continue
            tx.remove('diagnostics', generation)
            deleted_records += 1
            deleted_namespaces.append('diagnostics:' + generation)
            deleted_generations.add(generation)
        kept_namespaces = sorted(ns for ns in tx.namespaces()
                                 if _generation(ns) in (keep_inventories if ns.startswith(inv_prefixes) else keep_generations))
        kept_namespaces += ['diagnostics:' + generation for generation in tx.keys('diagnostics') if generation in keep_generations]
        result = {
            'keep_generations': keep_generations,
            'protected_generations': sorted(protected),
            'deleted_generations': sorted(deleted_generations),
            'deleted_namespaces': sorted(deleted_namespaces),
            'deleted_records': deleted_records,
            'kept_namespaces': sorted(kept_namespaces),
        }
    if not vacuum:
        result['vacuumed'] = False
        return result
    try:
        result['vacuumed'] = store.vacuum()
    except Exception:
        result['vacuumed'] = False
    return result


def cleanup_idempotency(store, keep_days=7):
    """Remove expired idempotency keys (quick and legacy), never unresolved records."""
    if type(keep_days) is not int or not 1 <= keep_days <= 90:
        raise DomainError('INVALID_RANGE')
    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=keep_days)
    cutoff_epoch = time.time() - keep_days * 86400
    removed = 0
    with store.transaction() as tx:
        # Clean quick_idempotency protecting locked/running batches
        locked_batches = {lock.get('batch_id') for lock in tx.list_all('quick_target_locks') if lock.get('batch_id')}
        for key in tx.keys('quick_idempotency'):
            record = tx.get('quick_idempotency', key) or {}
            if record.get('created_epoch', 0) >= cutoff_epoch:
                continue
            batch_id = record.get('batch_id')
            if batch_id in locked_batches:
                continue
            batch = tx.get('quick_actions', batch_id) if batch_id else None
            if batch and (batch.get('state') in ('RUNNING', 'UNKNOWN')):
                continue
            tx.remove('quick_idempotency', key)
            removed += 1
        # Safely clean any legacy idempotency keys left from 0.4.x
        for key in tx.keys('idempotency'):
            record = tx.get('idempotency', key) or {}
            created = record.get('created_at')
            try:
                when = datetime.fromisoformat(str(created).replace('Z', '+00:00'))
                if when.tzinfo is None:
                    when = when.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if when >= cutoff_dt:
                continue
            action = tx.get('actions', record.get('action_id'))
            if action and (action.get('state') in ('QUEUED', 'RUNNING', 'RECONCILING') or
                           any(i.get('state') == 'UNKNOWN' for i in action.get('items', []))):
                continue
            tx.remove('idempotency', key)
            removed += 1
    return removed
