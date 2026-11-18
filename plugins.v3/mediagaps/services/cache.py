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
    USAGE_KEY = 'metadata_cache_usage_v1'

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

    @staticmethod
    def _size(record):
        return len(json.dumps(record, ensure_ascii=False, sort_keys=True,
                              separators=(',', ':')).encode('utf-8'))

    def records(self):
        """Read the cache in pages, never one SELECT per metadata key."""
        with self.store.transaction() as tx:
            return dict(zip(tx.keys(self.NS), tx.list_all(self.NS)))

    def _usage(self, tx):
        usage = tx.get('state', self.USAGE_KEY)
        if not isinstance(usage, dict) or 'bytes' not in usage or 'count' not in usage:
            # One lazy migration of existing caches; plugin startup does not
            # deserialize the cache and every subsequent write is incremental.
            rows = tx.list_all(self.NS)
            usage = {'bytes': sum(self._size(row) for row in rows), 'count': len(rows)}
        return usage

    @staticmethod
    def current_projection(key, record):
        # Older title and collection records omitted TMDB votes, even when their TTL is valid.
        return not key.startswith(('title:', 'collection:')) or record.get('rating_fields') == 1

    @staticmethod
    def presentation(key, data):
        """Only export artwork and TMDB votes, keyed by the individual title identity."""
        collection = key.startswith('collection:')
        kind = 'movie' if collection else key.split(':')[2]
        rows = data if collection else [data]
        return {f"{kind}:{row['id']}": {
                    'poster': row.get('poster') or row.get('poster_path'),
                    'vote_average': row.get('vote_average'), 'vote_count': row.get('vote_count')}
                for row in rows if isinstance(row, dict) and row.get('id')}

    def presentation_index(self):
        now = self.clock()
        result = {}
        for key, record in self.store.records_with_prefixes(self.NS, ('collection:', 'title:themoviedb:')):
            if self.current_projection(key, record) and record.get('expires_at', 0) > now:
                result.update(self.presentation(key, record['value']))
        return result

    def put(self, key, value, ttl_seconds):
        if ttl_seconds <= 0:
            return
        with self.store.transaction() as tx:
            previous = tx.get(self.NS, key)
            usage = self._usage(tx)
            record = {'value': value, 'expires_at': self.clock() + int(ttl_seconds),
                      'stored_at': utcnow(),
                      'first_stored_at': (previous or {}).get('first_stored_at')
                          or (previous or {}).get('stored_at') or utcnow()}
            if key.startswith(('title:', 'collection:')):
                record['rating_fields'] = 1
            tx.put(self.NS, key, record)
            usage['bytes'] = max(0, usage['bytes'] - (self._size(previous) if previous else 0)) + self._size(record)
            usage['count'] += int(previous is None)
            self._evict(tx, usage)
            tx.put('state', self.USAGE_KEY, usage)
        self._stats_value = None

    def _evict(self, tx, usage):
        if self.max_bytes <= 0 or usage['bytes'] <= self.max_bytes:
            return
        # Fetch candidates together only when over budget. Leave headroom so
        # writes near the limit do not repeatedly sort the whole cache.
        rows = zip(tx.keys(self.NS), tx.list_all(self.NS))
        items = [(record.get('first_stored_at') or record.get('stored_at') or '',
                  self._size(record), key) for key, record in rows]
        target = int(self.max_bytes * 0.9)
        for _, size, key in sorted(items):
            if usage['bytes'] <= target:
                break
            tx.remove(self.NS, key)
            usage['bytes'] = max(0, usage['bytes'] - size)
            usage['count'] = max(0, usage['count'] - 1)

    def remove(self, key):
        with self.store.transaction() as tx:
            previous = tx.get(self.NS, key)
            usage = self._usage(tx)
            tx.remove(self.NS, key)
            if previous:
                usage['bytes'] = max(0, usage['bytes'] - self._size(previous))
                usage['count'] = max(0, usage['count'] - 1)
            tx.put('state', self.USAGE_KEY, usage)
        self._stats_value = None

    def purge_expired(self):
        removed = 0
        now = self.clock()
        with self.store.transaction() as tx:
            usage = self._usage(tx)
            for key, record in zip(tx.keys(self.NS), tx.list_all(self.NS)):
                if record.get('expires_at', 0) <= now:
                    tx.remove(self.NS, key)
                    usage['bytes'] = max(0, usage['bytes'] - self._size(record))
                    usage['count'] = max(0, usage['count'] - 1)
                    removed += 1
            tx.put('state', self.USAGE_KEY, usage)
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
