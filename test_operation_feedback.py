"""Exercise production coroutine bodies without importing playback dependencies."""
import ast
import asyncio
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock
from operation_store import OperationStore, OperationConflict


class FeedbackTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = OperationStore(self.tmp.name + '/ops.sqlite')
        self.store.initialize()
        self.request = {'operationId': 'feedback_test_01', 'kind': 'delete',
                        'origin': {'sourceKey': 'NAS', 'path': '/clip.mp4'},
                        'destination': None, 'configRevision': 'rev'}
        module = ast.parse(Path(__file__).with_name('main.py').read_text())
        names = {'submit_media_operation', '_execute_media_operation', '_track_operation_task',
                 '_start_operation_watch', '_operation_submission_feedback', '_watch_operation',
                 '_watch_native_move', '_recover_operations_after_reload'}
        nodes = [n for n in module.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
        for node in nodes:
            node.decorator_list = []
        self.g = {'asyncio': asyncio, 'time': time, 'OPERATION_STORE': self.store, 'operation_tasks': {},
                  'OperationConflict': OperationConflict,
                  '_operation_request': lambda payload, require_id=False: (payload, [], 'rev'),
                  '_prepare_operation': lambda *args: {'allowed': True},
                  '_reconcile_operation': AsyncMock(side_effect=lambda record: record)}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), 'main.py', 'exec'), self.g)

    async def asyncTearDown(self):
        tasks = list(self.g['operation_tasks'].values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def test_post_returns_quick_completed_result(self):
        async def execute(record):
            self.store.update(record['operationId'], 'confirmed', message='done')
        self.g['_execute_media_operation'] = execute
        result = await self.g['submit_media_operation'](self.request)
        self.assertEqual(result['status'], 'confirmed')

    async def test_post_wait_is_bounded_and_does_not_cancel_mutation(self):
        waiting = asyncio.Event()
        async def execute(record):
            self.store.update(record['operationId'], 'pending', message='running')
            await waiting.wait()
        self.g['_execute_media_operation'] = execute
        started = time.monotonic()
        result = await self.g['submit_media_operation'](self.request)
        elapsed = time.monotonic() - started
        self.assertEqual(result['status'], 'pending')
        self.assertGreaterEqual(elapsed, 1.1)
        self.assertLess(elapsed, 1.7)
        task = self.g['operation_tasks'][self.request['operationId']]
        self.assertFalse(task.cancelled())
        self.assertFalse(task.done())
        waiting.set()
        await task

    async def test_duplicate_submission_does_not_execute_again(self):
        execute = AsyncMock(side_effect=lambda record: self.store.update(record['operationId'], 'confirmed'))
        self.g['_execute_media_operation'] = execute
        await self.g['submit_media_operation'](self.request)
        result = await self.g['submit_media_operation'](self.request)
        self.assertEqual(result['status'], 'confirmed')
        execute.assert_awaited_once()

    async def test_immediate_reconcile_happens_before_any_sleep(self):
        self.store.create(self.request)
        self.store.update(self.request['operationId'], 'pending', verification={'originExisted': True})
        async def reconcile(record):
            return self.store.update(record['operationId'], 'confirmed')
        self.g['_reconcile_operation'] = AsyncMock(side_effect=reconcile)
        await self.g['_watch_operation'](self.request['operationId'])
        self.g['_reconcile_operation'].assert_awaited_once()
        self.assertEqual(self.store.get(self.request['operationId'])['status'], 'confirmed')

    async def test_delete_pending_starts_watch_after_execution(self):
        self.store.create(self.request)
        self.g.update(operation_semaphore=asyncio.Semaphore(2), load_config=lambda: [],
                      _config_revision=lambda sources: 'rev', alist_instances={'NAS': {'url': 'http://test'}},
                      _probe_media_exists=AsyncMock(return_value=(True, None)),
                      _operation_file_details=AsyncMock(return_value=({'is_dir': False}, None)),
                      _execute_delete_video=AsyncMock(return_value={'status': 'pending', 'message': 'waiting'}))
        watch = Mock()
        self.g['_start_operation_watch'] = watch
        await self.g['_execute_media_operation'](self.store.get(self.request['operationId']))
        self.g['_execute_delete_video'].assert_awaited_once()
        watch.assert_called_once_with(self.request['operationId'])
        self.assertEqual(self.store.get(self.request['operationId'])['status'], 'pending')
        self.assertEqual(self.g['operation_semaphore']._value, 2)

    async def test_old_execution_callback_cannot_remove_replacement_watch(self):
        first = asyncio.create_task(asyncio.sleep(0))
        self.g['_track_operation_task']('id', first)
        replacement = asyncio.create_task(asyncio.sleep(10))
        self.g['_track_operation_task']('id', replacement)
        await first
        await asyncio.sleep(0)
        self.assertIs(self.g['operation_tasks']['id'], replacement)

    async def test_recovery_starts_delete_watch(self):
        self.store.create(self.request)
        current = self.store.update(self.request['operationId'], 'pending', verification={'originExisted': True})
        event = asyncio.Event()
        event.set()
        self.g['initial_reload_complete_event'] = event
        self.g['_start_operation_watch'] = Mock()
        await self.g['_recover_operations_after_reload']([current])
        self.g['_start_operation_watch'].assert_called_once_with(self.request['operationId'])


if __name__ == '__main__':
    unittest.main()
