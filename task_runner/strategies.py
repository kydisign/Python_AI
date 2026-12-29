"""Strategi action. Semua strategi bawaan hanya simulasi."""

import logging
from abc import ABC, abstractmethod

from task_runner.tasks import Task

logger = logging.getLogger(__name__)


class ActionStrategy(ABC):
    @abstractmethod
    def execute(self, task: Task) -> None:
        """Jalankan action; lempar `Exception` jika gagal."""

    def __call__(self, task: Task) -> None:
        # Membuat instance strategi cocok dengan `ActionHandler`.
        self.execute(task)


class SyncStrategy(ActionStrategy):
    def execute(self, task: Task) -> None:
        logger.debug("Simulating sync of %s", task.target)


class BackupStrategy(ActionStrategy):
    def execute(self, task: Task) -> None:
        logger.debug("Simulating backup of %s", task.target)


class DeleteStrategy(ActionStrategy):
    def execute(self, task: Task) -> None:
        logger.debug("Simulating deletion of %s", task.target)
