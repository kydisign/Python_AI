"""Versi async: task yang jatuh tempo pada menit yang sama berjalan bersamaan."""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime

from task_runner.executor import ExecutionStatus
from task_runner.scheduler import TaskSchedule
from task_runner.tasks import Task
from task_runner.users import UserManager

logger = logging.getLogger(__name__)

AsyncActionHandler = Callable[[Task], Awaitable[None]]


class AsyncTaskExecutor:
    def __init__(
        self, users: UserManager, handlers: Mapping[str, AsyncActionHandler]
    ) -> None:
        self._users = users
        self._handlers = dict(handlers)

    async def execute(self, task: Task, now: datetime) -> ExecutionStatus:
        if self._users.get(task.user) is None:
            logger.error("Unknown user: %s", task.user)
            return ExecutionStatus.UNKNOWN_USER
        if not self._users.has_quota(task.user, now):
            logger.warning("%s has exceeded quota.", task.user)
            return ExecutionStatus.QUOTA_EXCEEDED
        handler = self._handlers.get(task.action)
        if handler is None:
            logger.error("Unknown action: %s", task.action)
            return ExecutionStatus.UNKNOWN_ACTION

        # Pesan kuota sebelum await pertama agar task lain milik user yang sama
        # tidak lolos pengecekan dengan sisa kuota yang sama.
        self._users.record_execution(task.user, now)
        logger.info("Executing %s on %s for %s", task.action, task.target, task.user)
        try:
            await handler(task)
        except Exception:
            self._users.release_execution(task.user, now)
            logger.exception(
                "Failed %s on %s for %s", task.action, task.target, task.user
            )
            return ExecutionStatus.FAILED
        except BaseException:
            # Termasuk asyncio.CancelledError, yang bukan turunan Exception.
            self._users.release_execution(task.user, now)
            raise
        logger.info("Completed %s on %s for %s", task.action, task.target, task.user)
        return ExecutionStatus.SUCCESS


class AsyncScheduler:
    def __init__(
        self,
        schedule: TaskSchedule,
        executor: AsyncTaskExecutor,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self._schedule = schedule
        self._executor = executor
        self._clock = clock

    async def tick(self, now: datetime | None = None) -> list[ExecutionStatus]:
        if now is None:
            now = self._clock()
        due = self._schedule.claim_due(now)
        return await asyncio.gather(
            *(self._executor.execute(task, now) for task in due)
        )

    async def run_forever(self, poll_seconds: float = 1.0) -> None:
        while True:
            await self.tick()
            await asyncio.sleep(poll_seconds)
