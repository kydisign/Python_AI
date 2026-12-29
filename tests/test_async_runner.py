import asyncio
import unittest
from datetime import datetime
from unittest.mock import AsyncMock, Mock, call, patch

from task_runner.async_runner import AsyncScheduler, AsyncTaskExecutor
from task_runner.executor import ExecutionStatus
from task_runner.scheduler import TaskSchedule
from task_runner.tasks import Task
from task_runner.users import User, UserManager

LOGGER = "task_runner.async_runner"
SUCCESS = ExecutionStatus.SUCCESS
QUOTA_EXCEEDED = ExecutionStatus.QUOTA_EXCEEDED
NOON = datetime(2026, 1, 1, 12, 0)
NEXT_NOON = datetime(2026, 1, 2, 12, 0)
SYNC = Task("alice", "12:00", "sync", "/data/x")
DELETE = Task("alice", "12:00", "delete", "/tmp/z")
TIMEOUT = 2


class AsyncTaskExecutorTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.alice = User("alice", quota=1)
        self.handler = AsyncMock()
        self.executor = AsyncTaskExecutor(
            UserManager([self.alice]), {"sync": self.handler}
        )

    async def execute(self, task=SYNC):
        """Jalankan task; kembalikan status dan pasangan (level, pesan) log."""
        with self.assertLogs(LOGGER, level="INFO") as logs:
            status = await self.executor.execute(task, NOON)
        self.records = logs.records
        return status, [(r.levelname, r.getMessage()) for r in logs.records]

    async def start_blocked(self):
        """Mulai SYNC dengan handler yang menunggu; kembalikan task dan Future-nya."""
        started = asyncio.Event()
        finish = asyncio.get_running_loop().create_future()

        async def handler(task):
            started.set()
            await finish

        self.handler.side_effect = handler
        running = asyncio.create_task(self.executor.execute(SYNC, NOON))
        await asyncio.wait_for(started.wait(), TIMEOUT)
        return running, finish

    async def test_success(self):
        status, logs = await self.execute()
        self.assertIs(status, SUCCESS)
        self.assertEqual(
            logs,
            [
                ("INFO", "Executing sync on /data/x for alice"),
                ("INFO", "Completed sync on /data/x for alice"),
            ],
        )
        self.handler.assert_awaited_once_with(SYNC)
        self.assertEqual(self.alice.executed, 1)

    async def test_quota_exceeded_does_not_call_handler(self):
        self.alice.executed = 1
        status, logs = await self.execute()
        self.assertIs(status, QUOTA_EXCEEDED)
        self.assertEqual(logs, [("WARNING", "alice has exceeded quota.")])
        self.handler.assert_not_called()
        self.assertEqual(self.alice.executed, 1)

    async def test_unknown_user(self):
        status, logs = await self.execute(Task("mallory", "12:00", "sync", "/a"))
        self.assertIs(status, ExecutionStatus.UNKNOWN_USER)
        self.assertEqual(logs, [("ERROR", "Unknown user: mallory")])

    async def test_unknown_action_does_not_reserve_quota(self):
        status, logs = await self.execute(Task("alice", "12:00", "explode", "/a"))
        self.assertIs(status, ExecutionStatus.UNKNOWN_ACTION)
        self.assertEqual(logs, [("ERROR", "Unknown action: explode")])
        self.assertEqual(self.alice.executed, 0)

    async def test_failure_logs_traceback_and_releases_quota(self):
        self.handler.side_effect = RuntimeError("disk full")
        status, logs = await self.execute()
        self.assertIs(status, ExecutionStatus.FAILED)
        self.assertEqual(
            logs,
            [
                ("INFO", "Executing sync on /data/x for alice"),
                ("ERROR", "Failed sync on /data/x for alice"),
            ],
        )
        self.assertIs(self.records[-1].exc_info[0], RuntimeError)
        self.assertEqual(self.alice.executed, 0)

    async def test_cancellation_releases_quota_and_propagates(self):
        with self.assertLogs(LOGGER, level="INFO"):
            running, _ = await self.start_blocked()
            self.assertEqual(self.alice.executed, 1)  # dipesan selama berjalan
            running.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await running
        self.assertEqual(self.alice.executed, 0)

    async def start_old_then_run_in_new_period(self):
        """Selesaikan satu task di periode baru selagi task lama masih berjalan."""
        old, finish = await self.start_blocked()
        self.handler.side_effect = None
        self.assertIs(await self.executor.execute(SYNC, NEXT_NOON), SUCCESS)
        self.assertEqual(self.alice.executed, 1)
        return old, finish

    async def test_old_failure_does_not_reduce_new_period(self):
        with self.assertLogs(LOGGER, level="INFO"):
            old, finish = await self.start_old_then_run_in_new_period()
            finish.set_exception(RuntimeError("disk full"))
            self.assertIs(await old, ExecutionStatus.FAILED)
        self.assertEqual(self.alice.executed, 1)

    async def test_old_cancellation_does_not_reduce_new_period(self):
        with self.assertLogs(LOGGER, level="INFO"):
            old, _ = await self.start_old_then_run_in_new_period()
            old.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await old
        self.assertEqual(self.alice.executed, 1)


class AsyncSchedulerTest(unittest.IsolatedAsyncioTestCase):
    def make(self, tasks, handlers, quota=10, **kwargs):
        self.alice = User("alice", quota=quota)
        executor = AsyncTaskExecutor(UserManager([self.alice]), handlers)
        return AsyncScheduler(TaskSchedule(tasks), executor, **kwargs)

    async def tick(self, scheduler, now=NOON):
        with self.assertLogs(LOGGER, level="INFO"):
            return await scheduler.tick(now)

    async def test_tasks_of_one_user_overlap(self):
        sync_started, delete_started = asyncio.Event(), asyncio.Event()

        async def sync(task):
            sync_started.set()
            await asyncio.wait_for(delete_started.wait(), TIMEOUT)

        async def delete(task):
            delete_started.set()
            await asyncio.wait_for(sync_started.wait(), TIMEOUT)

        scheduler = self.make([SYNC, DELETE], {"sync": sync, "delete": delete})
        self.assertEqual(await self.tick(scheduler), [SUCCESS, SUCCESS])
        self.assertEqual(self.alice.executed, 2)

    async def test_concurrent_tasks_cannot_exceed_quota(self):
        async def handler(task):
            await asyncio.sleep(0)  # beri giliran task lain sebelum selesai

        scheduler = self.make(
            [SYNC, DELETE], {"sync": handler, "delete": handler}, quota=1
        )
        self.assertEqual(await self.tick(scheduler), [SUCCESS, QUOTA_EXCEEDED])
        self.assertEqual(self.alice.executed, 1)

    async def test_results_keep_list_order(self):
        finished = []
        delete_done = asyncio.Event()

        async def sync(task):
            await asyncio.wait_for(delete_done.wait(), TIMEOUT)
            finished.append("sync")

        async def delete(task):
            finished.append("delete")
            delete_done.set()
            raise RuntimeError("boom")

        scheduler = self.make([SYNC, DELETE], {"sync": sync, "delete": delete})
        self.assertEqual(
            await self.tick(scheduler), [SUCCESS, ExecutionStatus.FAILED]
        )
        self.assertEqual(finished, ["delete", "sync"])

    async def test_cancelling_tick_releases_all_reservations(self):
        both_started = asyncio.Event()
        started = []

        async def handler(task):
            started.append(task)
            if len(started) == 2:
                both_started.set()
            await asyncio.Event().wait()

        scheduler = self.make([SYNC, DELETE], {"sync": handler, "delete": handler})
        with self.assertLogs(LOGGER, level="INFO"):
            running = asyncio.create_task(scheduler.tick(NOON))
            await asyncio.wait_for(both_started.wait(), TIMEOUT)
            self.assertEqual(self.alice.executed, 2)
            running.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await running
        self.assertEqual(self.alice.executed, 0)

    async def test_runs_once_per_minute_using_clock(self):
        clock = Mock(return_value=NOON)
        scheduler = self.make([SYNC], {"sync": AsyncMock()}, clock=clock)
        self.assertEqual(await self.tick(scheduler, None), [SUCCESS])
        self.assertEqual(await scheduler.tick(), [])
        self.assertEqual(clock.call_count, 2)

    async def test_run_forever_ticks_then_sleeps(self):
        events = Mock()
        events.tick = AsyncMock()
        events.sleep = AsyncMock(side_effect=[None, asyncio.CancelledError])
        scheduler = self.make([], {})
        scheduler.tick = events.tick
        with patch("task_runner.async_runner.asyncio.sleep", events.sleep):
            with self.assertRaises(asyncio.CancelledError):
                await scheduler.run_forever(poll_seconds=0.5)
        self.assertEqual(
            events.mock_calls,
            [call.tick(), call.sleep(0.5), call.tick(), call.sleep(0.5)],
        )


if __name__ == "__main__":
    unittest.main()
