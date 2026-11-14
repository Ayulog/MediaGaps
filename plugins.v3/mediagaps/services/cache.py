"""Persistent, TTL-bounded TMDB metadata cache.

Only the normalized fields already accepted by MetadataReadAdapter are stored.
Media paths, credentials and raw upstream payloads are never cached.

Expired records are kept as the last known good value. They are never
presented as fresh evidence; callers may use them with a stale marker when an
upstream refresh fails. Explicit cleanup may still reclaim them.
"""
import json
import time

from .ledger import utcnow


class MetadataCache:
    NS = 'cache:metadata'

    def __init__(self, store, clock=time.time, max_bytes=0):
        self.store, self.clock, self.max_bytes = store, clock, int(max_bytes or 0)
        self._stats_at = 0.0
        self._stats_value = None

    def get_record(self, key):
        return self.store.get(self.NS, key) or None

    def get(self, key):
        record = self.get_record(key)
        if not record or record.get('expires_at', 0) <= self.clock():
            return None
        return record.get('value')

    def put(self, key, value, ttl_seconds):
        if ttl_seconds <= 0:
            return
        previous = self.get_record(key) or {}
        record = {'value': value, 'expires_at': self.clock() + int(ttl_seconds),
                  'stored_at': utcnow(),
                  'first_stored_at': previous.get('first_stored_at') or previous.get('stored_at') or utcnow()}
        with self.store.transaction() as tx:
            tx.put(self.NS, key, record)
        self._stats_value = None
        self._evict()

    def _evict(self):
        if self.max_bytes <= 0:
            return
        items = []
        for key in self.store.keys(self.NS):
            record = self.get_record(key)
            if not record:
                continue
            size = len(json.dumps(record, ensure_ascii=False).encode())
            items.append((record.get('first_stored_at') or record.get('stored_at') or '', size, key))
        total = sum(size for _, size, _ in items)
        for _, size, key in sorted(items):
            if total <= self.max_bytes:
                break
            with self.store.transaction() as tx:
                tx.remove(self.NS, key)
            total -= size
        self._stats_value = None

    def remove(self, key):
        with self.store.transaction() as tx:
            tx.remove(self.NS, key)

    def purge_expired(self):
        removed = 0
        now = self.clock()
        for key in self.store.keys(self.NS):
            record = self.get_record(key)
            if record and record.get('expires_at', 0) <= now:
                with self.store.transaction() as tx:
                    tx.remove(self.NS, key)
                removed += 1
        self._stats_value = None
        return removed

    # Backwards-compatible explicit operation. Normal metadata fallback never
    # calls this automatically.
    def cleanup_expired(self):
        return self.purge_expired()

    def stats(self):
        now = self.clock()
        rows = self.store.list_all(self.NS)
        return {'total': len(rows),
                'expired': sum(1 for r in rows if r.get('expires_at', 0) <= now)}

    def cached_stats(self, ttl=30):
        if self._stats_value is not None and self.clock() - self._stats_at < ttl:
            return self._stats_value
        self._stats_value = self.stats()
        self._stats_at = self.clock()
        return self._stats_value
