import logging
import unittest
from datetime import datetime
from unittest.mock import Mock, call

from task_runner.executor import ExecutionStatus, TaskExecutor
from task_runner.scheduler import Scheduler, TaskSchedule
from task_runner.tasks import Task
from task_runner.users import UserManager

SUCCESS = ExecutionStatus.SUCCESS
NOON = datetime(2026, 1, 1, 12, 0)
NEXT_NOON = datetime(2026, 1, 2, 12, 0)
SYNC = Task("alice", "12:00", "sync", "/data/x")
DELETE = Task("alice", "12:00", "delete", "/tmp/z")


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)
        self.handled = []

    def make(self, tasks, alice=None, **kwargs):
        users = UserManager.from_dict({"alice": alice or {"quota": 10}})
        handlers = {
            "sync": self.handled.append,
            "delete": self.handled.append,
            "fail": Mock(side_effect=RuntimeError("boom")),
        }
        return Scheduler(TaskSchedule(tasks), TaskExecutor(users, handlers), **kwargs)

    def test_same_user_same_minute_runs_in_order(self):
        scheduler = self.make([SYNC, DELETE])
        self.assertEqual(scheduler.tick(NOON), [SUCCESS, SUCCESS])
        self.assertEqual(self.handled, [SYNC, DELETE])

    def test_runs_once_per_minute_and_again_next_day(self):
        scheduler = self.make([SYNC])
        self.assertEqual(scheduler.tick(NOON), [SUCCESS])
        self.assertEqual(scheduler.tick(NOON.replace(second=30)), [])
        self.assertEqual(scheduler.tick(NEXT_NOON), [SUCCESS])

    def test_not_due(self):
        self.assertEqual(self.make([SYNC]).tick(NOON.replace(minute=1)), [])

    def test_identical_entries_both_run(self):
        self.assertEqual(self.make([SYNC, SYNC]).tick(NOON), [SUCCESS, SUCCESS])

    def test_continues_after_failure_or_unknown_user(self):
        failing = Task("alice", "12:00", "fail", "/data/x")
        unknown = Task("mallory", "12:00", "sync", "/data/x")
        scheduler = self.make([failing, unknown, SYNC])
        self.assertEqual(
            scheduler.tick(NOON),
            [ExecutionStatus.FAILED, ExecutionStatus.UNKNOWN_USER, SUCCESS],
        )
        # Hasil apa pun tidak dicoba ulang pada menit yang sama.
        self.assertEqual(scheduler.tick(NOON), [])

    def test_quota_on_next_day_depends_on_period(self):
        exceeded = ExecutionStatus.QUOTA_EXCEEDED
        for period, next_day in (("daily", SUCCESS), ("never", exceeded)):
            with self.subTest(period=period):
                scheduler = self.make(
                    [SYNC, DELETE], alice={"quota": 1, "period": period}
                )
                self.assertEqual(scheduler.tick(NOON), [SUCCESS, exceeded])
                self.assertEqual(scheduler.tick(NEXT_NOON)[0], next_day)

    def test_tick_uses_one_clock_reading_for_all_tasks(self):
        clock = Mock(return_value=NOON)
        scheduler = self.make([SYNC, DELETE], clock=clock)
        self.assertEqual(scheduler.tick(), [SUCCESS, SUCCESS])
        clock.assert_called_once_with()

    def test_run_forever_ticks_then_sleeps(self):
        events = Mock()
        events.sleep.side_effect = [None, KeyboardInterrupt]
        scheduler = self.make([])
        scheduler.tick = events.tick
        with self.assertRaises(KeyboardInterrupt):
            scheduler.run_forever(poll_seconds=0.5, sleep=events.sleep)
        self.assertEqual(
            events.mock_calls,
            [call.tick(), call.sleep(0.5), call.tick(), call.sleep(0.5)],
        )


if __name__ == "__main__":
    unittest.main()
