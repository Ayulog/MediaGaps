"""Lifecycle integration tests for the real plugin entry point.

MoviePilot scheduling and upstream adapters are isolated. Store, API, coverage,
scan scheduling and the MediaGaps class execute their production code.
"""
import sys
import types
import unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

import bootstrap
import test_api  # Reuse the suite's authentication fixture without replacing it.
import test_recovery as fixtures


class StartupLifecycleTests(unittest.TestCase):
    def setUp(self):
        fixtures.LedgerTests.setUp(self)
        self.addCleanup(fixtures.LedgerTests.tearDown, self)
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.jobs = {}
        self.host_scheduler = types.ModuleType('app.sdk.scheduler')

        def register(**job):
            self.jobs[job['job_id']] = job
            return True

        def remove(plugin_id, job_id):
            self.jobs.pop(job_id, None)
            return True

        self.host_scheduler.add_plugin_once_job = Mock(side_effect=register)
        self.host_scheduler.remove_plugin_once_job = Mock(side_effect=remove)
        plugin_module = types.ModuleType('app.sdk.plugin')

        class PluginBase:
            def get_database(self):
                return types.SimpleNamespace(engine=self._test_engine)

        plugin_module._PluginBase = PluginBase
        logging_module = types.ModuleType('app.sdk.logging')
        logging_module.logger = Mock()
        app = types.ModuleType('app')
        app.__path__ = []
        sdk = types.ModuleType('app.sdk')
        sdk.__path__ = []
        sdk.scheduler = self.host_scheduler
        app.sdk = sdk
        self.stack.enter_context(patch.dict(sys.modules, {
            'app': app, 'app.sdk': sdk, 'app.sdk.plugin': plugin_module,
            'app.sdk.logging': logging_module, 'app.sdk.scheduler': self.host_scheduler,
        }))
        source = Path(bootstrap.ROOT) / 'plugins.v3' / 'mediagaps' / '__init__.py'
        self.entry = types.ModuleType('mediagaps._startup_fixture_v041')
        self.entry.__file__ = str(source)
        self.entry.__package__ = 'mediagaps'
        exec(compile(source.read_text(encoding='utf-8'), str(source), 'exec'), self.entry.__dict__)
        self.reader = Mock(spec=['list_all', 'matching'])
        self.reader.list_all.return_value = []
        self.reader.matching.side_effect = AssertionError('Lifecycle must not preflight subscriptions')
        self.creator = Mock(spec=['create', 'create_quick'])
        self.creator.create.side_effect = AssertionError('Lifecycle must never create subscriptions')
        self.creator.create_quick.side_effect = AssertionError('Lifecycle must never create subscriptions')
        self.emby_factory = self.stack.enter_context(patch.object(self.entry, 'EmbyReadAdapter',
            side_effect=AssertionError('Lifecycle must not enumerate Emby')))
        self.metadata_factory = self.stack.enter_context(patch.object(self.entry, 'MetadataReadAdapter',
            side_effect=AssertionError('Lifecycle must not read TMDB')))
        self.stack.enter_context(patch.object(self.entry, 'SubscriptionReadAdapter', return_value=self.reader))
        self.stack.enter_context(patch.object(self.entry, 'SubscriptionCreateAdapter', return_value=self.creator))
        self.stack.enter_context(patch.object(self.entry, 'host_fingerprint',
            return_value=next(iter(self.entry.MediaGaps.KNOWN_HOST_FINGERPRINTS))))
        self.plugin = self.entry.MediaGaps()
        self.plugin._test_engine = self.engine
        self.addCleanup(self.plugin.stop_service)

    def initialize(self, enabled=True, subscription_enabled=True):
        with patch.object(self.entry.API, 'warm_catalog',
                          side_effect=AssertionError('Startup must not build the catalog')):
            self.plugin.init_plugin({'enabled': enabled, 'subscription_enabled': subscription_enabled})
        self.assertIsNone(self.plugin.startup_error)
        self.assertIsInstance(self.plugin.store, self.entry.Store)

    def seed_report(self):
        with self.plugin.store.transaction() as tx:
            tx.put('state', 'active', {'generation': 'ready', 'inventory_generation': 'ready',
                'metadata_complete': True, 'coverage': 'complete', 'libraries': []})
            tx.put('groups:ready', 'movie:101', {'key': 'movie:101', 'title': 'Fixture',
                'historical': False, 'rows': [{
                    'key': 'themoviedb:movie:101', 'media_source': 'themoviedb',
                    'media_type': 'movie', 'media_id': '101', 'season': None, 'episode': None,
                    'title': 'Fixture', 'year': 2020, 'eligibility': 'eligible',
                    'inventory_state': 'missing', 'evidence_refs': []}]})

    def job_calls(self):
        return [call.kwargs for call in self.host_scheduler.add_plugin_once_job.call_args_list]

    def assert_no_upstream_or_creation(self):
        self.emby_factory.assert_not_called()
        self.metadata_factory.assert_not_called()
        self.reader.list_all.assert_not_called()
        self.reader.matching.assert_not_called()
        self.creator.create.assert_not_called()
        self.creator.create_quick.assert_not_called()

    def test_init_and_catalog_request_are_local_until_background_tick(self):
        self.initialize()
        self.assert_no_upstream_or_creation()
        self.assertEqual(set(self.jobs), {'mediagaps_tick', 'mediagaps_catalog_tick'})
        self.assertEqual(self.jobs['mediagaps_catalog_tick']['delay_seconds'], 1)
        self.assertEqual(self.plugin.store.list_all('tasks'), [])
        self.assertIn('total_ms', self.plugin.startup_timings)
        self.seed_report()
        user = types.SimpleNamespace(id=1, name='owner', is_superuser=True)
        first = self.plugin.api.report_catalog(user=user).data['result']
        self.assertFalse(first['items'][0]['covered'])
        self.assert_no_upstream_or_creation()
        self.reader.list_all.return_value = [{'id': 77, 'media_source': 'themoviedb',
            'media_id': '101', 'type': '电影', 'state': '订阅中'}]
        with patch.object(self.plugin.api, 'warm_catalog', wraps=self.plugin.api.warm_catalog) as warm:
            self.jobs['mediagaps_catalog_tick']['func']()
            self.assertEqual(warm.call_count, 2)
        self.reader.list_all.assert_called_once()
        self.emby_factory.assert_not_called()
        self.metadata_factory.assert_not_called()
        self.assertTrue(self.plugin.api.report_catalog(user=user).data['result']['items'][0]['covered'])
        self.assertEqual(self.jobs['mediagaps_catalog_tick']['delay_seconds'], 15)
        self.assertIsNotNone(self.plugin.store.get('state', 'subscription_snapshot'))
        self.assertEqual(self.plugin.store.list_all('actions'), [])

    def test_restart_restores_catalog_and_subscription_snapshot_without_upstream(self):
        self.initialize()
        self.seed_report()
        self.reader.list_all.return_value = [{'id': 77, 'media_source': 'themoviedb',
            'media_id': '101', 'type': '电影', 'state': '订阅中'}]
        self.plugin.catalog_tick()
        self.reader.list_all.reset_mock()
        self.reader.list_all.side_effect = AssertionError('Restart/page read must not query upstream')
        self.initialize()
        user = types.SimpleNamespace(id=1, name='owner', is_superuser=True)
        result = self.plugin.api.report_catalog(user=user).data['result']
        self.assertEqual(result['cache']['source'], 'persisted')
        self.assertTrue(result['items'][0]['covered'])
        self.assert_no_upstream_or_creation()

    def test_catalog_stop_during_first_warm_does_not_start_upstream(self):
        self.initialize()
        self.host_scheduler.add_plugin_once_job.reset_mock()
        with patch.object(self.plugin.api, 'warm_catalog', side_effect=self.plugin.stop_service) as warm:
            self.plugin.catalog_tick()
            warm.assert_called_once()
        self.assert_no_upstream_or_creation()
        self.host_scheduler.add_plugin_once_job.assert_not_called()
        self.assertEqual(self.jobs, {})

    def test_catalog_reload_during_first_warm_skips_old_reader(self):
        self.initialize()
        old_api = self.plugin.api
        old_token = self.plugin._runtime_token
        self.host_scheduler.add_plugin_once_job.reset_mock()
        with patch.object(old_api, 'warm_catalog', side_effect=lambda: self.initialize()) as warm:
            self.plugin.catalog_tick()
            warm.assert_called_once()
        self.assertIsNot(self.plugin._runtime_token, old_token)
        self.assert_no_upstream_or_creation()
        self.assertEqual([(job['job_id'], job['delay_seconds']) for job in self.job_calls()],
                         [('mediagaps_tick', 30), ('mediagaps_catalog_tick', 1)])

    def test_old_catalog_result_does_not_publish_warm_twice_or_reschedule(self):
        self.initialize()
        self.seed_report()
        old_api = self.plugin.api
        old_token = self.plugin._runtime_token

        def reload_during_upstream():
            self.initialize()
            return [{'id': 77, 'media_source': 'themoviedb', 'media_id': '101',
                     'type': '电影', 'state': '订阅中'}]

        self.reader.list_all.side_effect = reload_during_upstream
        self.host_scheduler.add_plugin_once_job.reset_mock()
        with patch.object(old_api, 'warm_catalog', wraps=old_api.warm_catalog) as warm:
            self.plugin.catalog_tick()
            warm.assert_called_once()
        self.assertIsNot(self.plugin._runtime_token, old_token)
        self.assertIsNone(self.plugin.store.get('state', 'subscription_snapshot'))
        self.assertEqual([(job['job_id'], job['delay_seconds']) for job in self.job_calls()],
                         [('mediagaps_tick', 30), ('mediagaps_catalog_tick', 1)])

    def test_old_scanner_does_not_run_reloaded_plans_or_scheduler(self):
        self.initialize()
        old_scanner, old_plans, old_scheduler = self.plugin.scanner, self.plugin.plans, self.plugin.scheduler
        replacement_plans = Mock(spec=['tick'])
        replacement_scheduler = Mock(spec=['start_due'])

        def reload_during_scan():
            self.initialize()
            self.plugin.plans = replacement_plans
            self.plugin.scheduler = replacement_scheduler

        self.host_scheduler.add_plugin_once_job.reset_mock()
        with patch.object(old_scanner, 'tick', side_effect=reload_during_scan), \
             patch.object(old_plans, 'tick') as old_plan_tick, \
             patch.object(old_scheduler, 'start_due') as old_schedule_start:
            self.plugin.tick()
            old_plan_tick.assert_not_called()
            old_schedule_start.assert_not_called()
        replacement_plans.tick.assert_not_called()
        replacement_scheduler.start_due.assert_not_called()
        self.assertEqual([(job['job_id'], job['delay_seconds']) for job in self.job_calls()],
                         [('mediagaps_tick', 30), ('mediagaps_catalog_tick', 1)])

    def test_action_job_requires_queued_action_and_enabled_subscription(self):
        self.initialize()
        self.assertNotIn('mediagaps_action_tick', self.jobs)
        with self.plugin.store.transaction() as tx:
            tx.put('actions', 'unknown', {'state': 'RECONCILING', 'items': [{'state': 'UNKNOWN'}]})
        self.host_scheduler.add_plugin_once_job.reset_mock()
        self.plugin.schedule()
        self.assertEqual([job['job_id'] for job in self.job_calls()], ['mediagaps_tick'])
        with self.plugin.store.transaction() as tx:
            tx.put('actions', 'queued', {'state': 'QUEUED', 'items': [{'state': 'QUEUED'}]})
        self.host_scheduler.add_plugin_once_job.reset_mock()
        self.plugin.schedule()
        self.assertIn('mediagaps_action_tick', [job['job_id'] for job in self.job_calls()])
        self.plugin.config['subscription_enabled'] = False
        self.host_scheduler.add_plugin_once_job.reset_mock()
        self.plugin.schedule()
        self.assertNotIn('mediagaps_action_tick', [job['job_id'] for job in self.job_calls()])
        self.creator.create.assert_not_called()
        self.creator.create_quick.assert_not_called()

    def test_paused_scan_alone_keeps_idle_polling_delay(self):
        self.initialize()
        with self.plugin.store.transaction() as tx:
            tx.put('tasks', 'paused', {'id': 'paused', 'state': 'PAUSED', 'kind': 'target_refresh'})
        self.host_scheduler.add_plugin_once_job.reset_mock()
        self.plugin.schedule()
        self.assertEqual(self.plugin._next_delay(), 30)
        self.assertEqual([(job['job_id'], job['delay_seconds']) for job in self.job_calls()],
                         [('mediagaps_tick', 30)])

    def test_disabled_subscriptions_do_not_poll_fast_for_old_queued_actions(self):
        self.initialize(subscription_enabled=False)
        with self.plugin.store.transaction() as tx:
            tx.put('actions', 'old-queued', {
                'state': 'QUEUED', 'items': [{'state': 'QUEUED'}]})
        self.host_scheduler.add_plugin_once_job.reset_mock()
        self.plugin.schedule()
        self.assertEqual(self.plugin._next_delay(), 30)
        self.assertEqual([(job['job_id'], job['delay_seconds']) for job in self.job_calls()],
                         [('mediagaps_tick', 30)])
        self.assert_no_upstream_or_creation()

    def test_background_schedule_error_uses_retry_state_not_startup_error(self):
        self.initialize()
        self.seed_report()
        # The report deliberately has no source task. The real scheduler tries
        # a recheck, receives SCOPE_CHANGED, and records its bounded retry.
        self.plugin.tick()
        retry = self.plugin.store.get('state', 'scan_retry')['reconcile']
        self.assertEqual(retry['code'], 'SCOPE_CHANGED')
        self.assertEqual(retry['failures'], 1)
        self.assertTrue(retry['retry_at'])
        self.assertIsNone(self.plugin.startup_error)
        self.assertTrue(self.plugin.get_state())
        self.assertEqual(self.jobs['mediagaps_tick']['delay_seconds'], 30)
        self.assert_no_upstream_or_creation()

    def test_disabled_plugin_does_not_register_or_execute_catalog_worker(self):
        self.initialize(enabled=False)
        self.assertEqual(self.jobs, {})
        self.host_scheduler.add_plugin_once_job.reset_mock()
        with patch.object(self.plugin.api, 'warm_catalog') as warm:
            self.plugin.catalog_tick()
            self.plugin.schedule_catalog()
            self.plugin.ensure_scheduled()
            warm.assert_not_called()
        self.host_scheduler.add_plugin_once_job.assert_not_called()
        self.assert_no_upstream_or_creation()
        self.initialize(enabled=True)
        self.assertIn('mediagaps_catalog_tick', self.jobs)
        self.plugin.stop_service()
        self.assertEqual(self.jobs, {})
        self.assertFalse(self.plugin._catalog_job_registered)


if __name__ == '__main__':
    unittest.main()
