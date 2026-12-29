import unittest
from datetime import datetime

from task_runner.config import DEFAULT_CONFIG, build_scheduler
from task_runner.executor import ExecutionStatus

LOGGER = "task_runner.executor"
SUCCESS = ExecutionStatus.SUCCESS
NOON = datetime(2026, 1, 1, 12, 0)


class BuildSchedulerTest(unittest.TestCase):
    def test_default_config_at_noon(self):
        with self.assertLogs(LOGGER, level="INFO") as logs:
            result = build_scheduler(DEFAULT_CONFIG).tick(NOON)
        self.assertEqual(result, [SUCCESS] * 3)
        messages = [record.getMessage() for record in logs.records]
        self.assertEqual(
            [m for m in messages if m.startswith("Executing")],
            [
                "Executing sync on /data/x for alice",
                "Executing backup on /srv/y for bob",
                "Executing delete on /tmp/z for alice",
            ],
        )

    def test_custom_config(self):
        config = {
            "users": {"carol": {"quota": 1, "period": "weekly"}},
            "tasks": [
                {"user": "carol", "time": "08:30", "action": "sync", "target": "/a"},
                {"user": "carol", "time": "08:30", "action": "backup", "target": "/b"},
            ],
        }
        scheduler = build_scheduler(config)
        self.assertEqual(scheduler.tick(NOON), [])
        with self.assertLogs(LOGGER, level="INFO"):
            result = scheduler.tick(datetime(2026, 1, 1, 8, 30))
        self.assertEqual(result, [SUCCESS, ExecutionStatus.QUOTA_EXCEEDED])

    def test_invalid_time_fails_when_config_is_loaded(self):
        task = {**DEFAULT_CONFIG["tasks"][0], "time": "9:00"}
        with self.assertRaises(ValueError):
            build_scheduler({"users": DEFAULT_CONFIG["users"], "tasks": [task]})

    def test_schedulers_do_not_share_quota(self):
        config = {
            "users": {"alice": {"quota": 1}},
            "tasks": [DEFAULT_CONFIG["tasks"][0]],
        }
        first, second = build_scheduler(config), build_scheduler(config)
        with self.assertLogs(LOGGER, level="INFO"):
            self.assertEqual(first.tick(NOON), [SUCCESS])
            self.assertEqual(second.tick(NOON), [SUCCESS])


if __name__ == "__main__":
    unittest.main()
