"""
VYOM Reminders Module – with background polling and Qt notification.
"""
import threading
import time
from datetime import datetime
from typing import Callable, Optional
from backend.database.db_manager import db


class RemindersModule:

    _poll_thread: Optional[threading.Thread] = None
    _running = False
    _stop_event = threading.Event()
    _fire_callback: Optional[Callable] = None

    @staticmethod
    def quick_create(content: str) -> int:
        """Create a reminder. Time parsing is basic – just saves content."""
        # For quick voice creation, set reminder 5 minutes from now as default
        from datetime import timedelta
        remind_at = (datetime.now() + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')
        return db.create_reminder(title=content, description='', remind_at=remind_at)

    @staticmethod
    def create(title: str, description: str = '', remind_at_str: str = '') -> int:
        try:
            # Parse common date formats
            for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S', '%d/%m/%Y %H:%M'):
                try:
                    dt = datetime.strptime(remind_at_str, fmt)
                    remind_at = dt.strftime('%Y-%m-%d %H:%M:%S')
                    break
                except ValueError:
                    continue
            else:
                remind_at = remind_at_str
        except Exception:
            remind_at = remind_at_str
        return db.create_reminder(title=title, description=description, remind_at=remind_at)

    @staticmethod
    def get_all(only_pending: bool = False) -> list:
        return db.get_reminders(only_pending=only_pending)

    @staticmethod
    def dismiss(reminder_id: int):
        db.dismiss_reminder(reminder_id)

    @staticmethod
    def update(reminder_id: int, title: str, description: str = '', remind_at_str: str = ''):
        remind_at = remind_at_str
        for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d %H:%M:%S', '%d/%m/%Y %H:%M'):
            try:
                dt = datetime.strptime(remind_at_str, fmt)
                remind_at = dt.strftime('%Y-%m-%d %H:%M:%S')
                break
            except ValueError:
                continue
        db.update_reminder(reminder_id, title, description, remind_at)

    @staticmethod
    def delete(reminder_id: int):
        db.delete_reminder(reminder_id)

    @classmethod
    def start_polling(cls, fire_callback: Callable):
        """Start a background thread that checks for due reminders every 30s."""
        cls._fire_callback = fire_callback
        if cls._running:
            return
        cls._running = True
        cls._stop_event.clear()
        cls._poll_thread = threading.Thread(target=cls._poll_loop, daemon=True)
        cls._poll_thread.start()

    @classmethod
    def stop_polling(cls):
        cls._running = False
        cls._stop_event.set()

    @classmethod
    def _poll_loop(cls):
        while cls._running:
            try:
                due = db.get_due_reminders()
                for reminder in due:
                    db.mark_reminder_fired(reminder['id'])
                    if cls._fire_callback:
                        cls._fire_callback(reminder['title'], reminder.get('description', ''))
            except Exception as e:
                print(f"[Reminders] Poll error: {e}")
            cls._stop_event.wait(30)
