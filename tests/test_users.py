import copy
import unittest
from datetime import date, datetime

from task_runner.users import QuotaPeriod, User, UserManager


def exhausted(period: str, now: datetime) -> UserManager:
    """Buat user berkuota 1 yang kuotanya habis pada `now`."""
    users = UserManager.from_dict({"alice": {"quota": 1, "period": period}})
    users.record_execution("alice", now)
    return users


class QuotaPeriodTest(unittest.TestCase):
    def test_start(self):
        now = datetime(2026, 1, 1, 15, 30)  # Kamis
        self.assertEqual(QuotaPeriod.DAILY.start(now), date(2026, 1, 1))
        self.assertEqual(QuotaPeriod.WEEKLY.start(now), date(2025, 12, 29))
        self.assertEqual(QuotaPeriod.MONTHLY.start(now), date(2026, 1, 1))
        self.assertEqual(QuotaPeriod.NEVER.start(now), date.min)


class UserTest(unittest.TestCase):
    def test_rejects_invalid_numbers(self):
        for value in (-1, 1.5, "3", None, True):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    User("alice", value)
                with self.assertRaises(ValueError):
                    User("alice", 3, executed=value)


class UserManagerTest(unittest.TestCase):
    now = datetime(2026, 1, 1, 12, 0)

    def test_quota_available_until_exactly_used_up(self):
        users = UserManager.from_dict({"alice": {"quota": 2}})
        self.assertTrue(users.has_quota("alice", self.now))
        users.record_execution("alice", self.now)
        self.assertTrue(users.has_quota("alice", self.now))
        users.record_execution("alice", self.now)
        self.assertFalse(users.has_quota("alice", self.now))

    def test_zero_quota_is_valid_and_never_available(self):
        users = UserManager.from_dict({"alice": {"quota": 0}})
        self.assertFalse(users.has_quota("alice", self.now))

    def test_unknown_user(self):
        users = UserManager([])
        self.assertIsNone(users.get("mallory"))
        with self.assertRaises(KeyError):
            users.has_quota("mallory", self.now)
        with self.assertRaises(KeyError):
            users.record_execution("mallory", self.now)

    def test_rejects_duplicate_names(self):
        with self.assertRaisesRegex(ValueError, "alice"):
            UserManager([User("alice", 1), User("alice", 2)])

    def test_from_dict_requires_quota(self):
        with self.assertRaisesRegex(ValueError, "alice.*quota"):
            UserManager.from_dict({"alice": {}})

    def test_from_dict_unknown_period_names_user_and_valid_values(self):
        with self.assertRaises(ValueError) as caught:
            UserManager.from_dict({"alice": {"quota": 1, "period": "hourly"}})
        for text in ("alice", "daily", "weekly", "monthly", "never"):
            self.assertIn(text, str(caught.exception))

    def test_from_dict_rejects_unknown_fields(self):
        with self.assertRaises(ValueError) as caught:
            UserManager.from_dict({"alice": {"quota": 1, "peroid": "weekly"}})
        for text in ("alice", "peroid"):
            self.assertIn(text, str(caught.exception))

    def test_from_dict_does_not_change_input(self):
        data = {"alice": {"quota": 3, "executed": 0}}
        original = copy.deepcopy(data)
        UserManager.from_dict(data).record_execution("alice", self.now)
        self.assertEqual(data, original)

    def test_daily_is_default_and_resets_at_midnight(self):
        users = UserManager.from_dict({"alice": {"quota": 1}})
        self.assertIs(users.get("alice").period, QuotaPeriod.DAILY)
        users.record_execution("alice", datetime(2026, 1, 1, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 1, 23, 59)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 1, 2, 0, 0)))

    def test_weekly_resets_on_monday(self):
        users = exhausted("weekly", datetime(2026, 1, 7, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 11, 23, 59)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 1, 12, 0, 0)))

    def test_weekly_across_new_year(self):
        users = exhausted("weekly", datetime(2025, 12, 30, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 1, 0, 0)))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 4, 23, 59)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 1, 5, 0, 0)))

    def test_monthly_resets_on_first_day(self):
        users = exhausted("monthly", datetime(2026, 2, 3, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2026, 2, 28, 23, 59)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 3, 1, 0, 0)))

    def test_monthly_december_to_january(self):
        users = exhausted("monthly", datetime(2025, 12, 1, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2025, 12, 31, 23, 59)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 1, 1, 0, 0)))

    def test_never_stays_exhausted(self):
        users = exhausted("never", datetime(2025, 12, 31, 12, 0))
        self.assertFalse(users.has_quota("alice", datetime(2027, 1, 1, 0, 0)))

    def test_configured_executed_counts_in_first_period_only(self):
        users = UserManager.from_dict({"alice": {"quota": 2, "executed": 2}})
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 1, 12, 0)))
        self.assertTrue(users.has_quota("alice", datetime(2026, 1, 2, 12, 0)))
        self.assertEqual(users.get("alice").executed, 0)

    def test_record_execution_refreshes_period(self):
        users = exhausted("daily", datetime(2026, 1, 1, 12, 0))
        users.record_execution("alice", datetime(2026, 1, 2, 12, 0))
        self.assertEqual(users.get("alice").executed, 1)

    def test_release_execution_restores_quota(self):
        for period in ("daily", "weekly", "monthly", "never"):
            with self.subTest(period=period):
                users = exhausted(period, self.now)
                users.release_execution("alice", self.now)
                self.assertEqual(users.get("alice").executed, 0)
                self.assertTrue(users.has_quota("alice", self.now))

    def test_release_execution_from_old_period_is_ignored(self):
        users = exhausted("daily", datetime(2026, 1, 1, 23, 59))
        users.record_execution("alice", datetime(2026, 1, 2, 0, 0))
        users.release_execution("alice", datetime(2026, 1, 1, 23, 59))
        self.assertEqual(users.get("alice").executed, 1)
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 2, 0, 0)))

    def test_release_execution_unknown_user(self):
        with self.assertRaises(KeyError):
            UserManager([]).release_execution("mallory", self.now)

    def test_users_reset_independently(self):
        users = UserManager.from_dict(
            {
                "alice": {"quota": 1, "period": "daily"},
                "bob": {"quota": 1, "period": "monthly"},
            }
        )
        for name in ("alice", "bob"):
            users.record_execution(name, datetime(2026, 1, 1, 12, 0))
        tomorrow = datetime(2026, 1, 2, 12, 0)
        self.assertTrue(users.has_quota("alice", tomorrow))
        self.assertFalse(users.has_quota("bob", tomorrow))

    def test_clock_moving_back_does_not_reset(self):
        users = exhausted("daily", datetime(2026, 1, 2, 0, 1))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 1, 23, 59)))
        self.assertFalse(users.has_quota("alice", datetime(2026, 1, 2, 0, 2)))


if __name__ == "__main__":
    unittest.main()
