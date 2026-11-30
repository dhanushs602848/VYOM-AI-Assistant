"""
VYOM Tasks Module.
"""
from backend.database.db_manager import db


class TasksModule:

    @staticmethod
    def quick_create(title: str) -> int:
        return db.create_task(title=title)

    @staticmethod
    def create(title: str, description: str = '', priority: str = 'medium', due_date: str = None) -> int:
        return db.create_task(title=title, description=description, priority=priority, due_date=due_date)

    @staticmethod
    def get_all(completed: bool = None) -> list:
        return db.get_tasks(completed=completed)

    @staticmethod
    def complete(task_id: int):
        db.complete_task(task_id)

    @staticmethod
    def toggle(task_id: int):
        db.toggle_task(task_id)

    @staticmethod
    def update(task_id: int, title: str, description: str = '', priority: str = 'medium', due_date: str = None):
        db.update_task(task_id, title, description, priority, due_date)

    @staticmethod
    def delete(task_id: int):
        db.delete_task(task_id)

    @staticmethod
    def get_stats() -> dict:
        return db.get_task_stats()
