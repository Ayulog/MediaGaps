"""Small durable receipt log for one-click subscription requests.

This is not a confirmation workflow.  A click immediately executes the batch;
request deduplication and per-target locks only protect response loss/restarts.
"""
import time
import uuid

from ..domain.models import DomainError
from .ledger import digest, utcnow


class QuickActionLog:
    def __init__(self, store):
        self.store = store

    def begin(self, actor, intent, targets, idempotency_key=None):
        request_hash = digest([intent, targets])
        idem = digest([actor, idempotency_key]) if idempotency_key else None
        with self.store.transaction() as tx:
            if idem:
                previous = tx.get('quick_idempotency', idem)
                if previous:
                    if previous['request_hash'] != request_hash:
                        raise DomainError('IDEMPOTENCY_MISMATCH')
                    record = tx.get('quick_actions', previous['batch_id'])
                    if record:
                        return record, False
                    raise DomainError('ACTION_UNRESOLVED')
            record = {'id': uuid.uuid4().hex, 'actor': actor, 'intent': intent,
                      'request_hash': request_hash, 'state': 'RUNNING', 'targets': targets,
                      'items': [], 'created_at': utcnow(), 'updated_at': utcnow(),
                      'created_epoch': time.time()}
            tx.put('quick_actions', record['id'], record)
            if idem:
                tx.put('quick_idempotency', idem, {'batch_id': record['id'], 'request_hash': request_hash,
                                                 'created_at': record['created_at'], 'created_epoch': record['created_epoch']})
        return record, True

    def claim(self, batch_id, target_key):
        with self.store.transaction() as tx:
            old = tx.get('target_locks', target_key)
            current = tx.get('quick_target_locks', target_key)
            if old or current:
                return False
            tx.put('quick_target_locks', target_key,
                   {'batch_id': batch_id, 'state': 'RUNNING', 'created_at': utcnow()})
        return True

    def record(self, batch_id, result, target_key=None, retain_lock=False):
        with self.store.transaction() as tx:
            batch = tx.get('quick_actions', batch_id)
            batch['items'].append(result)
            batch['updated_at'] = utcnow()
            tx.put('quick_actions', batch_id, batch)
            if target_key:
                lock = tx.get('quick_target_locks', target_key)
                if lock and lock.get('batch_id') == batch_id:
                    if retain_lock:
                        lock.update(state='UNKNOWN', updated_at=utcnow())
                        tx.put('quick_target_locks', target_key, lock)
                    else:
                        tx.remove('quick_target_locks', target_key)
        return batch

    def complete(self, batch_id):
        with self.store.transaction() as tx:
            batch = tx.get('quick_actions', batch_id)
            batch['state'] = 'UNKNOWN' if any(i.get('status') == 'UNKNOWN' for i in batch['items']) else 'FINISHED'
            batch['updated_at'] = utcnow()
            tx.put('quick_actions', batch_id, batch)
        return batch

    def resolve_observed(self, target_key):
        """Observation prevents resending; it does not claim creation attribution."""
        with self.store.transaction() as tx:
            lock = tx.get('quick_target_locks', target_key)
            if lock:
                tx.remove('quick_target_locks', target_key)

    def clear_lock(self, target_key):
        """Explicit user retry clears stale target locks."""
        with self.store.transaction() as tx:
            if tx.get('quick_target_locks', target_key):
                tx.remove('quick_target_locks', target_key)
            if tx.get('target_locks', target_key):
                tx.remove('target_locks', target_key)

    @staticmethod
    def result(batch):
        items = list(batch.get('items') or [])
        if batch.get('state') == 'RUNNING':
            for target in (batch.get('targets') or [])[len(items):]:
                items.append({'target': target, 'status': 'UNKNOWN', 'subscription_id': None,
                              'code': 'REQUEST_IN_PROGRESS', 'message': '请求正在执行或回执未确认，请刷新结果；不会重复提交'})
        created = sum(i.get('status') == 'CREATED' for i in items)
        skipped = sum(i.get('status') == 'SKIPPED_EXISTING' for i in items)
        unknown = sum(i.get('status') == 'UNKNOWN' for i in items)
        conflicts = sum(str(i.get('status', '')).startswith('CONFLICT') for i in items)
        return {'batch_id': batch['id'], 'state': batch['state'], 'created': created, 'skipped': skipped,
                'failed': len(items) - created - skipped, 'unknown': unknown, 'conflicts': conflicts,
                'items': items, 'created_at': batch['created_at'], 'updated_at': batch['updated_at']}

    def recent(self, limit=50):
        batches = self.store.list_all('quick_actions')
        return sorted(batches, key=lambda row: row.get('created_at', ''), reverse=True)[:limit]

    def trim(self, keep=100, idempotency_days=7):
        """Bound completed receipts, always retain unresolved operations."""
        cutoff = time.time() - max(1, idempotency_days) * 86400
        with self.store.transaction() as tx:
            rows = sorted(tx.list_all('quick_actions'), key=lambda row: row.get('created_at', ''), reverse=True)
            protected = {row['id'] for row in rows[:keep]}
            protected.update(row['id'] for row in rows if row.get('state') == 'RUNNING')
            protected.update(lock.get('batch_id') for lock in tx.list_all('quick_target_locks'))
            for key in tx.keys('quick_idempotency'):
                item = tx.get('quick_idempotency', key)
                if item.get('created_epoch', 0) >= cutoff:
                    protected.add(item['batch_id'])
                elif item['batch_id'] not in protected:
                    tx.remove('quick_idempotency', key)
            for row in rows:
                if row['id'] not in protected:
                    tx.remove('quick_actions', row['id'])
