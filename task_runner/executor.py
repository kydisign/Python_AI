"""Eksekusi task lewat registry `nama action -> handler`."""

import logging
from collections.abc import Callable, Mapping
from datetime import datetime
from enum import Enum

from task_runner.tasks import Task
from task_runner.users import UserManager

logger = logging.getLogger(__name__)

ActionHandler = Callable[[Task], None]


class ExecutionStatus(Enum):
    SUCCESS = "success"
    QUOTA_EXCEEDED = "quota_exceeded"
    UNKNOWN_USER = "unknown_user"
    UNKNOWN_ACTION = "unknown_action"
    FAILED = "failed"


def simulate_action(task: Task) -> None:
    """Simulasikan action tanpa menyentuh file, proses, atau jaringan."""
    logger.debug("Simulating %s on %s", task.action, task.target)


class TaskExecutor:
    def __init__(
        self, users: UserManager, handlers: Mapping[str, ActionHandler]
    ) -> None:
        self._users = users
        self._handlers = dict(handlers)

    def register(self, action: str, handler: ActionHandler) -> None:
        """Tambahkan handler untuk `action`, atau ganti yang sudah ada."""
        self._handlers[action] = handler

    def execute(self, task: Task, now: datetime) -> ExecutionStatus:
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

        logger.info("Executing %s on %s for %s", task.action, task.target, task.user)
        try:
            handler(task)
        except Exception:
            logger.exception(
                "Failed %s on %s for %s", task.action, task.target, task.user
            )
            return ExecutionStatus.FAILED
        self._users.record_execution(task.user, now)
        logger.info("Completed %s on %s for %s", task.action, task.target, task.user)
        return ExecutionStatus.SUCCESS
