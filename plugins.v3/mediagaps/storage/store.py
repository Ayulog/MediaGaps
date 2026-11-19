import copy
from contextlib import contextmanager
from threading import RLock
from sqlalchemy import MetaData, Table, Column, String, Integer, Text, select, insert, update, delete, func
import json
from ..domain.models import DomainError


class Store:
    """Transactional namespace store on the host-provided, isolated plugin engine.

    Large inventory is one record per Item, never a single mutable JSON document.
    The guard UPDATE serializes mutations across threads/processes on SQLite and PostgreSQL.
    """
    CACHED_NS = frozenset(('tasks', 'plans', 'actions', 'rules'))

    def __init__(self, engine):
        self.engine = engine
        self.lock = RLock()
        self._ns_cache = {}
        md = MetaData()
        self.records = Table('mediagaps_record', md,
            Column('namespace', String(160), primary_key=True), Column('key', String(500), primary_key=True),
            Column('revision', Integer, nullable=False), Column('data', Text, nullable=False))
        self.guard = Table('mediagaps_schema', md, Column('id', Integer, primary_key=True),
                           Column('version', Integer, nullable=False), Column('epoch', Integer, nullable=False))
        self.capability = Table('mediagaps_capability', md,
            Column('name', String(160), primary_key=True), Column('status', String(32), nullable=False),
            Column('reason', Text), Column('evidence', Text), Column('fingerprint', String(128)),
            Column('updated_at', String(40)))
        # Only this fresh, plugin-owned metadata is created.
        md.create_all(engine)
        with engine.begin() as conn:
            row = conn.execute(select(self.guard)).first()
            if row is None:
                conn.execute(insert(self.guard).values(id=1, version=2, epoch=0))
            elif row.version == 1:
                # v2 adds the capability evidence table. create_all() has just
                # created it, so only the guard needs to advance atomically.
                conn.execute(update(self.guard).where(self.guard.c.id == 1).values(version=2))
            elif row.version != 2:
                raise DomainError('SCHEMA_UNSUPPORTED', '未知数据版本；保留原数据并停止运行')

    @contextmanager
    def transaction(self):
        with self.lock:
            try:
                with self.engine.begin() as conn:
                    conn.execute(update(self.guard).where(self.guard.c.id == 1).values(epoch=self.guard.c.epoch + 1))
                    yield Transaction(self, conn)
            except Exception:
                self._ns_cache.clear()
                raise

    def get(self, ns, key, default=None):
        if ns in self.CACHED_NS:
            with self.lock:
                bucket = self._ns_cache.get(ns)
                if bucket is not None:
                    val = bucket.get(str(key))
                    return copy.deepcopy(val) if val is not None else copy.deepcopy(default)
        with self.engine.connect() as conn:
            return Transaction(self, conn).get(ns, key, default)

    def list(self, ns, limit=100, offset=0):
        with self.engine.connect() as conn:
            return Transaction(self, conn).list(ns, limit, offset)

    def list_all(self, ns, batch=1000):
        """Read every record in a namespace; never truncate recovery/scheduling."""
        if ns in self.CACHED_NS:
            with self.lock:
                bucket = self._ns_cache.get(ns)
                if bucket is not None:
                    return [copy.deepcopy(bucket[k]) for k in sorted(bucket)]
                t = self.records
                with self.engine.connect() as conn:
                    rows = conn.execute(select(t.c.key, t.c.data).where(t.c.namespace == ns).order_by(t.c.key)).all()
                bucket = {row[0]: json.loads(row[1]) for row in rows}
                self._ns_cache[ns] = bucket
                return [copy.deepcopy(bucket[k]) for k in sorted(bucket)]
        rows, offset = [], 0
        while True:
            page = self.list(ns, batch, offset)
            rows.extend(page)
            if len(page) < batch:
                return rows
            offset += len(page)

    def namespaces(self):
        with self.engine.connect() as conn:
            return Transaction(self, conn).namespaces()

    def records_with_prefixes(self, ns, prefixes):
        from sqlalchemy import or_
        t = self.records
        query = select(t.c.key, t.c.data).where(t.c.namespace == ns,
                or_(*(t.c.key.startswith(prefix) for prefix in prefixes))).order_by(t.c.key)
        with self.engine.connect() as conn:
            for key, data in conn.execute(query):
                yield key, json.loads(data)

    def keys(self, ns):
        with self.engine.connect() as conn:
            return Transaction(self, conn).keys(ns)

    def capability_rows(self):
        with self.engine.connect() as conn:
            rows = conn.execute(select(self.capability)).all()
        return {row[0]: {'status': row[1], 'reason': row[2], 'evidence': row[3],
                         'fingerprint': row[4], 'updated_at': row[5]} for row in rows}

    def put_capability(self, name, status, reason='', evidence=None, fingerprint=None, updated_at=''):
        values = {'status': status, 'reason': reason or '',
                  'evidence': json.dumps(evidence, ensure_ascii=False, sort_keys=True) if evidence is not None else None,
                  'fingerprint': fingerprint, 'updated_at': updated_at}
        with self.transaction() as tx:
            changed = tx.conn.execute(update(self.capability).where(self.capability.c.name == name).values(**values))
            if not changed.rowcount:
                tx.conn.execute(insert(self.capability).values(name=name, **values))

    def vacuum(self):
        """Reclaim SQLite pages after an explicit generation cleanup."""
        if self.engine.dialect.name != 'sqlite':
            return False
        with self.lock:
            with self.engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
                conn.exec_driver_sql('VACUUM')
                try:
                    conn.exec_driver_sql('PRAGMA wal_checkpoint(TRUNCATE)')
                except Exception:
                    pass
        return True


class Transaction:
    def __init__(self, store, conn): self.store, self.conn = store, conn

    def get(self, ns, key, default=None):
        t = self.store.records
        value = self.conn.execute(select(t.c.data).where(t.c.namespace == ns, t.c.key == str(key))).scalar_one_or_none()
        return json.loads(value) if value is not None else copy.deepcopy(default)

    def list(self, ns, limit=100, offset=0):
        t = self.store.records
        values = self.conn.execute(select(t.c.data).where(t.c.namespace == ns).order_by(t.c.key).limit(limit).offset(offset)).scalars()
        return [json.loads(v) for v in values]

    def list_all(self, ns, batch=1000):
        rows, offset = [], 0
        while True:
            page = self.list(ns, batch, offset)
            rows.extend(page)
            if len(page) < batch:
                return rows
            offset += len(page)

    def namespaces(self):
        return sorted(row[0] for row in self.conn.execute(select(self.store.records.c.namespace).distinct()))

    def count_namespace(self, ns):
        t = self.store.records
        return int(self.conn.execute(select(func.count()).select_from(t).where(t.c.namespace == ns)).scalar_one())

    def keys(self, ns):
        t = self.store.records
        return [row[0] for row in self.conn.execute(select(t.c.key).where(t.c.namespace == ns).order_by(t.c.key))]

    def delete_namespace(self, ns):
        self.store._ns_cache.pop(ns, None)
        t = self.store.records
        return int(self.conn.execute(delete(t).where(t.c.namespace == ns)).rowcount)

    def put(self, ns, key, value):
        t = self.store.records
        key = str(key)
        data = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
        changed = self.conn.execute(update(t).where(t.c.namespace == ns, t.c.key == key).values(data=data, revision=t.c.revision+1))
        if not changed.rowcount:
            self.conn.execute(insert(t).values(namespace=ns, key=key, revision=1, data=data))
        bucket = self.store._ns_cache.get(ns)
        if bucket is not None:
            bucket[key] = copy.deepcopy(value)

    def remove(self, ns, key):
        t = self.store.records
        self.conn.execute(delete(t).where(t.c.namespace == ns, t.c.key == str(key)))
        bucket = self.store._ns_cache.get(ns)
        if bucket is not None:
            bucket.pop(str(key), None)

    def clear_namespace(self, ns):
        if not ns.startswith(('cache:', 'staging:')):
            raise DomainError('PROTECTED_DATA')
        self.store._ns_cache.pop(ns, None)
        self.conn.execute(delete(self.store.records).where(self.store.records.c.namespace == ns))
