"""Model data task."""

import re
from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime

_TIME_PATTERN = r"(?:[01][0-9]|2[0-3]):[0-5][0-9]"


@dataclass(frozen=True)
class Task:
    user: str
    time: str
    action: str
    target: str

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if not isinstance(value, str) or not value:
                raise ValueError(
                    f"Task field {field.name!r} must be a non-empty string, "
                    f"got {value!r}"
                )
        if not re.fullmatch(_TIME_PATTERN, self.time):
            raise ValueError(f"Task field 'time' must be HH:MM, got {self.time!r}")

    @classmethod
    def from_dict(cls, data: Mapping[str, str]) -> "Task":
        names = [field.name for field in fields(cls)]
        missing = [name for name in names if name not in data]
        if missing:
            raise ValueError(f"Missing task fields: {', '.join(missing)}")
        unknown = [str(name) for name in data if name not in names]
        if unknown:
            raise ValueError(f"Unknown task fields: {', '.join(unknown)}")
        return cls(**data)

    def is_due(self, now: datetime) -> bool:
        return now.strftime("%H:%M") == self.time
