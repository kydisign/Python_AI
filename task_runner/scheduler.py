"""Pemilihan task yang jatuh tempo dan loop penjadwal."""

import time
from collections.abc import Callable, Iterable
from datetime import datetime

from task_runner.executor import ExecutionStatus, TaskExecutor
from task_runner.tasks import Task


class TaskSchedule:
    def __init__(self, tasks: Iterable[Task]) -> None:
        self._tasks = list(tasks)
        # Kunci berupa indeks agar entri yang isinya identik tetap terpisah.
        self._last_claimed: dict[int, datetime] = {}

    def claim_due(self, now: datetime) -> list[Task]:
        """Ambil task yang jatuh tempo, paling banyak sekali per menit."""
        minute = now.replace(second=0, microsecond=0)
        due = []
        for index, task in enumerate(self._tasks):
            if task.is_due(now) and self._last_claimed.get(index) != minute:
                self._last_claimed[index] = minute
                due.append(task)
        return due


class Scheduler:
    def __init__(
        self,
        schedule: TaskSchedule,
        executor: TaskExecutor,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._schedule = schedule
        self._executor = executor
        self._clock = clock

    def tick(self, now: datetime | None = None) -> list[ExecutionStatus]:
        if now is None:
            now = self._clock()
        return [
            self._executor.execute(task, now) for task in self._schedule.claim_due(now)
        ]

    def run_forever(
        self, poll_seconds: float = 1.0, sleep: Callable[[float], None] = time.sleep
    ) -> None:
        while True:
            self.tick()
            sleep(poll_seconds)
