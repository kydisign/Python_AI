import unittest
from datetime import datetime
from unittest.mock import Mock

from task_runner.executor import ExecutionStatus, TaskExecutor, simulate_action
from task_runner.tasks import Task
from task_runner.users import User, UserManager

LOGGER = "task_runner.executor"
NOW = datetime(2026, 1, 1, 12, 0)
TASK = Task("alice", "12:00", "sync", "/data/x")


class TaskExecutorTest(unittest.TestCase):
    def setUp(self):
        self.alice = User("alice", quota=1)
        self.handler = Mock()
        self.executor = TaskExecutor(
            UserManager([self.alice]), {"sync": self.handler}
        )

    def execute(self, task=TASK):
        """Jalankan task; kembalikan status dan pasangan (level, pesan) log."""
        with self.assertLogs(LOGGER, level="INFO") as logs:
            status = self.executor.execute(task, NOW)
        self.records = logs.records
        return status, [(r.levelname, r.getMessage()) for r in logs.records]

    def test_success(self):
        status, logs = self.execute()
        self.assertIs(status, ExecutionStatus.SUCCESS)
        self.assertEqual(
            logs,
            [
                ("INFO", "Executing sync on /data/x for alice"),
                ("INFO", "Completed sync on /data/x for alice"),
            ],
        )
        self.handler.assert_called_once_with(TASK)
        self.assertEqual(self.alice.executed, 1)

    def test_quota_exceeded_does_not_call_handler(self):
        self.alice.executed = 1
        status, logs = self.execute()
        self.assertIs(status, ExecutionStatus.QUOTA_EXCEEDED)
        self.assertEqual(logs, [("WARNING", "alice has exceeded quota.")])
        self.handler.assert_not_called()
        self.assertEqual(self.alice.executed, 1)

    def test_unknown_user(self):
        status, logs = self.execute(Task("mallory", "12:00", "sync", "/data/x"))
        self.assertIs(status, ExecutionStatus.UNKNOWN_USER)
        self.assertEqual(logs, [("ERROR", "Unknown user: mallory")])
        self.handler.assert_not_called()

    def test_unknown_action(self):
        status, logs = self.execute(Task("alice", "12:00", "explode", "/data/x"))
        self.assertIs(status, ExecutionStatus.UNKNOWN_ACTION)
        self.assertEqual(logs, [("ERROR", "Unknown action: explode")])
        self.assertEqual(self.alice.executed, 0)

    def test_failed_logs_traceback_and_keeps_quota(self):
        self.handler.side_effect = RuntimeError("disk full")
        status, logs = self.execute()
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

    def test_keyboard_interrupt_is_not_swallowed(self):
        self.handler.side_effect = KeyboardInterrupt
        with self.assertLogs(LOGGER), self.assertRaises(KeyboardInterrupt):
            self.executor.execute(TASK, NOW)
        self.assertEqual(self.alice.executed, 0)

    def test_register_custom_handler(self):
        custom = Mock()
        self.executor.register("archive", custom)
        task = Task("alice", "12:00", "archive", "/data/x")
        status, _ = self.execute(task)
        self.assertIs(status, ExecutionStatus.SUCCESS)
        custom.assert_called_once_with(task)

    def test_register_does_not_change_input_mapping(self):
        handlers = {"sync": self.handler}
        TaskExecutor(UserManager([]), handlers).register("archive", Mock())
        self.assertEqual(list(handlers), ["sync"])

    def test_simulate_action_logs_only_debug(self):
        with self.assertLogs(LOGGER, level="DEBUG") as logs:
            simulate_action(TASK)
        self.assertEqual([r.levelname for r in logs.records], ["DEBUG"])


if __name__ == "__main__":
    unittest.main()
