import unittest
from datetime import datetime

from task_runner.config import DEFAULT_CONFIG, build_scheduler
from task_runner.executor import ExecutionStatus, TaskExecutor
from task_runner.strategies import (
    ActionStrategy,
    BackupStrategy,
    DeleteStrategy,
    SyncStrategy,
)
from task_runner.tasks import Task
from task_runner.users import User, UserManager

LOGGER = "task_runner.strategies"
NOON = datetime(2026, 1, 1, 12, 0)


class StrategiesTest(unittest.TestCase):
    def test_action_strategy_is_abstract(self):
        with self.assertRaises(TypeError):
            ActionStrategy()

    def test_builtin_strategies_log_only_their_own_debug_message(self):
        cases = (
            (SyncStrategy, "Simulating sync of /data/x"),
            (BackupStrategy, "Simulating backup of /data/x"),
            (DeleteStrategy, "Simulating deletion of /data/x"),
        )
        for strategy, message in cases:
            with self.subTest(strategy=strategy.__name__):
                with self.assertLogs(LOGGER, level="DEBUG") as logs:
                    strategy()(Task("alice", "12:00", "any", "/data/x"))
                self.assertEqual(
                    [(r.levelname, r.getMessage()) for r in logs.records],
                    [("DEBUG", message)],
                )

    def test_custom_strategy_can_be_registered(self):
        handled = []

        class ArchiveStrategy(ActionStrategy):
            def execute(self, task):
                handled.append(task)

        executor = TaskExecutor(UserManager([User("alice", quota=1)]), {})
        executor.register("archive", ArchiveStrategy())
        task = Task("alice", "12:00", "archive", "/data/x")
        with self.assertLogs("task_runner.executor", level="INFO"):
            status = executor.execute(task, NOON)
        self.assertIs(status, ExecutionStatus.SUCCESS)
        self.assertEqual(handled, [task])

    def test_default_actions_use_matching_strategies(self):
        with self.assertLogs(LOGGER, level="DEBUG") as logs:
            build_scheduler(DEFAULT_CONFIG).tick(NOON)
        self.assertEqual(
            [r.getMessage() for r in logs.records],
            [
                "Simulating sync of /data/x",
                "Simulating backup of /srv/y",
                "Simulating deletion of /tmp/z",
            ],
        )


if __name__ == "__main__":
    unittest.main()
