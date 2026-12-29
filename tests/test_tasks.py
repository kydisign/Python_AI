import unittest
from datetime import datetime

from task_runner.tasks import Task

VALID = {"user": "alice", "time": "12:00", "action": "sync", "target": "/data/x"}


class TaskTest(unittest.TestCase):
    def test_from_dict(self):
        self.assertEqual(
            Task.from_dict(VALID), Task("alice", "12:00", "sync", "/data/x")
        )

    def test_missing_field_is_named(self):
        for name in VALID:
            data = {key: value for key, value in VALID.items() if key != name}
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                Task.from_dict(data)

    def test_unknown_field_is_named(self):
        with self.assertRaisesRegex(ValueError, "priority"):
            Task.from_dict({**VALID, "priority": "high"})

    def test_rejects_empty_or_non_string_fields(self):
        for name in VALID:
            for value in ("", None, 5):
                with self.subTest(name=name, value=value):
                    with self.assertRaisesRegex(ValueError, name):
                        Task.from_dict({**VALID, name: value})

    def test_rejects_invalid_time(self):
        for value in ("9:00", "24:00", "25:00", "12:60", "12:00\n"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                Task.from_dict({**VALID, "time": value})

    def test_accepts_time_boundaries(self):
        for value in ("00:00", "09:00", "23:59"):
            with self.subTest(value=value):
                self.assertEqual(Task.from_dict({**VALID, "time": value}).time, value)

    def test_is_due(self):
        task = Task.from_dict(VALID)
        self.assertFalse(task.is_due(datetime(2026, 1, 1, 11, 59)))
        self.assertTrue(task.is_due(datetime(2026, 1, 1, 12, 0, 59)))
        self.assertFalse(task.is_due(datetime(2026, 1, 1, 12, 1)))


if __name__ == "__main__":
    unittest.main()
