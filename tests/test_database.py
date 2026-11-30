"""
VYOM Tests – Database operations
"""
import pytest
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Use a temporary database for tests
import tempfile
from pathlib import Path

@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    """Redirect DB to a temp file for each test."""
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, 'DB_PATH', tmp_path / 'test.db')
    # Reset singleton
    dm.DatabaseManager._instance = None
    yield
    dm.DatabaseManager._instance = None


def get_db():
    from backend.database.db_manager import DatabaseManager
    return DatabaseManager()


class TestDatabaseBasics:
    def test_db_initializes(self):
        db = get_db()
        assert db is not None

    def test_singleton(self):
        db1 = get_db()
        db2 = get_db()
        assert db1 is db2

    def test_settings(self):
        db = get_db()
        db.set_setting('test_key', 'test_value')
        assert db.get_setting('test_key') == 'test_value'

    def test_settings_default(self):
        db = get_db()
        assert db.get_setting('nonexistent', 'default') == 'default'

    def test_settings_update(self):
        db = get_db()
        db.set_setting('key', 'v1')
        db.set_setting('key', 'v2')
        assert db.get_setting('key') == 'v2'

    def test_get_all_settings(self):
        db = get_db()
        db.set_setting('a', '1')
        db.set_setting('b', '2')
        all_s = db.get_all_settings()
        assert all_s.get('a') == '1'
        assert all_s.get('b') == '2'


class TestConversations:
    def test_create_conversation(self):
        db = get_db()
        conv_id = db.create_conversation('Test Conv')
        assert conv_id > 0

    def test_get_conversations(self):
        db = get_db()
        db.create_conversation('Conv 1')
        db.create_conversation('Conv 2')
        convs = db.get_conversations()
        assert len(convs) == 2

    def test_add_and_get_messages(self):
        db = get_db()
        conv_id = db.create_conversation()
        db.add_message(conv_id, 'user', 'Hello')
        db.add_message(conv_id, 'assistant', 'Hi there')
        msgs = db.get_messages(conv_id)
        assert len(msgs) == 2
        assert msgs[0]['role'] == 'user'
        assert msgs[1]['role'] == 'assistant'

    def test_delete_conversation(self):
        db = get_db()
        conv_id = db.create_conversation('Delete me')
        db.delete_conversation(conv_id)
        convs = db.get_conversations()
        assert all(c['id'] != conv_id for c in convs)


class TestNotes:
    def test_create_note(self):
        db = get_db()
        note_id = db.create_note('Title', 'Content', 'Work')
        assert note_id > 0

    def test_get_notes(self):
        db = get_db()
        db.create_note('Note 1', 'Content 1')
        db.create_note('Note 2', 'Content 2')
        notes = db.get_notes()
        assert len(notes) == 2

    def test_search_notes(self):
        db = get_db()
        db.create_note('Python Tips', 'Use list comprehensions')
        db.create_note('Meeting Notes', 'Discussed project')
        results = db.get_notes(search='Python')
        assert len(results) == 1
        assert results[0]['title'] == 'Python Tips'

    def test_update_note(self):
        db = get_db()
        note_id = db.create_note('Old Title', 'Old Content')
        db.update_note(note_id, 'New Title', 'New Content', 'Personal')
        notes = db.get_notes()
        updated = next((n for n in notes if n['id'] == note_id), None)
        assert updated['title'] == 'New Title'

    def test_soft_delete_note(self):
        db = get_db()
        note_id = db.create_note('Delete me', 'content')
        db.delete_note(note_id)
        notes = db.get_notes()
        assert all(n['id'] != note_id for n in notes)


class TestTasks:
    def test_create_task(self):
        db = get_db()
        task_id = db.create_task('Buy groceries', priority='high')
        assert task_id > 0

    def test_get_tasks(self):
        db = get_db()
        db.create_task('Task 1')
        db.create_task('Task 2')
        tasks = db.get_tasks()
        assert len(tasks) == 2

    def test_complete_task(self):
        db = get_db()
        task_id = db.create_task('Finish project')
        db.complete_task(task_id)
        tasks = db.get_tasks(completed=True)
        assert any(t['id'] == task_id for t in tasks)

    def test_task_stats(self):
        db = get_db()
        db.create_task('T1')
        db.create_task('T2')
        t_id = db.create_task('T3')
        db.complete_task(t_id)
        stats = db.get_task_stats()
        assert stats['total'] == 3
        assert stats['completed'] == 1
        assert stats['pending'] == 2

    def test_delete_task(self):
        db = get_db()
        task_id = db.create_task('Delete me')
        db.delete_task(task_id)
        tasks = db.get_tasks()
        assert all(t['id'] != task_id for t in tasks)


class TestReminders:
    def test_create_reminder(self):
        db = get_db()
        rid = db.create_reminder('Water plants', remind_at='2030-01-01 09:00:00')
        assert rid > 0

    def test_get_reminders(self):
        db = get_db()
        db.create_reminder('R1', remind_at='2030-01-01 09:00:00')
        db.create_reminder('R2', remind_at='2030-01-02 09:00:00')
        reminders = db.get_reminders()
        assert len(reminders) == 2

    def test_dismiss_reminder(self):
        db = get_db()
        rid = db.create_reminder('Meeting', remind_at='2030-01-01 09:00:00')
        db.dismiss_reminder(rid)
        active = db.get_reminders(only_pending=True)
        assert all(r['id'] != rid for r in active)
