"""Konfigurasi bawaan dan perangkaian komponen."""

from collections.abc import Mapping
from typing import Any

from task_runner.executor import TaskExecutor
from task_runner.scheduler import Scheduler, TaskSchedule
from task_runner.strategies import BackupStrategy, DeleteStrategy, SyncStrategy
from task_runner.tasks import Task
from task_runner.users import UserManager

DEFAULT_CONFIG: dict[str, Any] = {
    "users": {
        "alice": {"quota": 3, "executed": 0},
        "bob": {"quota": 5, "executed": 0},
    },
    "tasks": [
        {"user": "alice", "time": "12:00", "action": "sync", "target": "/data/x"},
        {"user": "bob", "time": "12:00", "action": "backup", "target": "/srv/y"},
        {"user": "alice", "time": "12:00", "action": "delete", "target": "/tmp/z"},
    ],
}


def build_scheduler(config: Mapping[str, Any]) -> Scheduler:
    users = UserManager.from_dict(config["users"])
    schedule = TaskSchedule(Task.from_dict(task) for task in config["tasks"])
    handlers = {
        "sync": SyncStrategy(),
        "backup": BackupStrategy(),
        "delete": DeleteStrategy(),
    }
    return Scheduler(schedule, TaskExecutor(users, handlers))
