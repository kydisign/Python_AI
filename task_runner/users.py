"""User, periode kuota, dan pencatatan pemakaian kuota."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any

_CONFIG_FIELDS = ("quota", "executed", "period")


class QuotaPeriod(Enum):
    DAILY = "daily"
    WEEKLY = "weekly"
    MONTHLY = "monthly"
    NEVER = "never"

    def start(self, now: datetime) -> date:
        """Kembalikan tanggal awal periode yang memuat `now`."""
        today = now.date()
        if self is QuotaPeriod.DAILY:
            return today
        if self is QuotaPeriod.WEEKLY:
            return today - timedelta(days=today.weekday())
        if self is QuotaPeriod.MONTHLY:
            return today.replace(day=1)
        return date.min


@dataclass
class User:
    name: str
    quota: int
    executed: int = 0
    period: QuotaPeriod = QuotaPeriod.DAILY
    period_start: date | None = None  # diisi UserManager, bukan dari konfigurasi

    def __post_init__(self) -> None:
        for field in ("quota", "executed"):
            value = getattr(self, field)
            # bool adalah subclass int, jadi harus ditolak secara eksplisit.
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(
                    f"User {self.name!r}: {field} must be a non-negative integer, "
                    f"got {value!r}"
                )


class UserManager:
    def __init__(self, users: Iterable[User]) -> None:
        self._users: dict[str, User] = {}
        for user in users:
            if user.name in self._users:
                raise ValueError(f"Duplicate user: {user.name!r}")
            self._users[user.name] = user

    @classmethod
    def from_dict(cls, data: Mapping[str, Mapping[str, Any]]) -> "UserManager":
        users = []
        for name, settings in data.items():
            if "quota" not in settings:
                raise ValueError(f"User {name!r}: missing field 'quota'")
            unknown = [str(key) for key in settings if key not in _CONFIG_FIELDS]
            if unknown:
                raise ValueError(f"User {name!r}: unknown fields: {', '.join(unknown)}")
            period_value = settings.get("period", QuotaPeriod.DAILY.value)
            try:
                period = QuotaPeriod(period_value)
            except ValueError:
                valid = ", ".join(p.value for p in QuotaPeriod)
                raise ValueError(
                    f"User {name!r}: unknown period {period_value!r}, "
                    f"expected one of: {valid}"
                ) from None
            users.append(
                User(name, settings["quota"], settings.get("executed", 0), period)
            )
        return cls(users)

    def get(self, name: str) -> User | None:
        return self._users.get(name)

    def has_quota(self, name: str, now: datetime) -> bool:
        user = self._users[name]
        self._refresh_period(user, now)
        return user.executed < user.quota

    def record_execution(self, name: str, now: datetime) -> None:
        user = self._users[name]
        self._refresh_period(user, now)
        user.executed += 1

    def release_execution(self, name: str, now: datetime) -> None:
        """Kembalikan kuota yang dipesan `record_execution` pada waktu `now`."""
        user = self._users[name]
        # Pesanan dari periode lama sudah hangus saat `executed` di-reset.
        if user.period.start(now) == user.period_start:
            user.executed -= 1

    @staticmethod
    def _refresh_period(user: User, now: datetime) -> None:
        start = user.period.start(now)
        if user.period_start is None:
            # Nilai awal dari konfigurasi dihitung pada periode pertama.
            user.period_start = start
        elif start > user.period_start:
            user.executed = 0
            user.period_start = start
