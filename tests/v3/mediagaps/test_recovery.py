import tempfile
import unittest
import uuid
import shutil
from pathlib import Path
from sqlalchemy import create_engine, update
import bootstrap
from mediagaps.storage.store import Store
from mediagaps.services.polling import advance_watermark, enqueue_dirty, complete_dirty, validate_page
from mediagaps.domain.models import DomainError


class _TempDir:
    """Temporary directory with inherited Windows ACLs."""
    def __init__(self):
        self.name = str(Path(tempfile.gettempdir()) / ('mediagaps-' + uuid.uuid4().hex))
        Path(self.name).mkdir(parents=True, exist_ok=True)

    def cleanup(self):
        shutil.rmtree(self.name, ignore_errors=True)


class LedgerTests(unittest.TestCase):
    """Shared SQLite store fixture plus persistence & polling durability tests."""
    def setUp(self):
        self.temp = _TempDir()
        self.engine = create_engine('sqlite:///' + str(Path(self.temp.name) / 'ledger.sqlite'))
        self.store = Store(self.engine)
        self.clock = [100]
        self.actor = {'id': '1', 'name': 'owner'}
        self.context = {'instance': 'test', 'scope': 1, 'scope_revision': 1, 'contract': 'v0.10-dev-1'}

    def tearDown(self):
        self.engine.dispose()
        self.temp.cleanup()

    def test_atomic_rollback(self):
        with self.assertRaises(RuntimeError):
            with self.store.transaction() as tx:
                tx.put('test', 'one', {'x': 1})
                raise RuntimeError()
        self.assertIsNone(self.store.get('test', 'one'))

    def test_schema_unknown_does_not_erase(self):
        with self.store.transaction() as tx:
            tx.put('rules', 'keep', {'active': True})
        with self.engine.begin() as conn:
            conn.execute(update(self.store.guard).values(version=999))
        with self.assertRaises(DomainError) as raised:
            Store(self.engine)
        self.assertEqual(raised.exception.code, 'SCHEMA_UNSUPPORTED')
        self.assertTrue(self.store.get('rules', 'keep')['active'])

    def test_cleanup_protects_rules_and_quick_actions(self):
        for ns in ('rules', 'quick_actions', 'quick_target_locks'):
            with self.assertRaises(DomainError):
                with self.store.transaction() as tx:
                    tx.clear_namespace(ns)

    def test_new_dirty_revision_not_cleared(self):
        with self.store.transaction() as tx:
            enqueue_dirty(tx, 'a')
            enqueue_dirty(tx, 'a')
            complete_dirty(tx, 'a', 1)
        self.assertEqual(self.store.get('dirty', 'a')['revision'], 2)

    def test_queue_overflow_durable_reconcile_flag(self):
        with self.store.transaction() as tx:
            enqueue_dirty(tx, 'a', 1)
            self.assertFalse(enqueue_dirty(tx, 'b', 1))
        self.assertTrue(self.store.get('state', 'reconcile_required')['required'])

    def test_poll_watermark_no_end_or_max_item_time(self):
        kwargs = dict(start=100, complete=True, enqueued=True, persisted=True, contract_matches=True)
        self.assertEqual(advance_watermark(90, **kwargs), 100)
        for flag in ('complete', 'enqueued', 'persisted', 'contract_matches'):
            self.assertEqual(advance_watermark(90, **dict(kwargs, **{flag: False})), 90)

    def test_page_failures_not_empty_success(self):
        for payload, offset, total in [({}, 0, None), ({'Items': [], 'TotalRecordCount': 5}, 2, 5), ({'Items': [{}], 'TotalRecordCount': 7}, 2, 5)]:
            with self.assertRaises(DomainError):
                validate_page(payload, offset, total)


if __name__ == '__main__':
    unittest.main()
