"""
VYOM Tests – Notes and Tasks modules
"""
import pytest
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))


@pytest.fixture(autouse=True)
def temp_db(monkeypatch, tmp_path):
    import backend.database.db_manager as dm
    monkeypatch.setattr(dm, 'DB_PATH', tmp_path / 'test.db')
    dm.DatabaseManager._instance = None
    dm.db._initialize_schema()
    yield
    dm.DatabaseManager._instance = None


class TestNotesModule:
    def test_quick_create(self):
        from backend.modules.notes import NotesModule
        note_id = NotesModule.quick_create("Remember to review the PR")
        assert note_id > 0

    def test_quick_create_long_content(self):
        from backend.modules.notes import NotesModule
        content = "x" * 200
        note_id = NotesModule.quick_create(content)
        notes = NotesModule.get_all()
        note = next(n for n in notes if n['id'] == note_id)
        assert len(note['title']) <= 53  # 50 + '...'

    def test_create_with_category(self):
        from backend.modules.notes import NotesModule
        note_id = NotesModule.create('Work Note', 'Important info', 'Work')
        notes = NotesModule.get_all()
        note = next((n for n in notes if n['id'] == note_id), None)
        assert note['category'] == 'Work'

    def test_search(self):
        from backend.modules.notes import NotesModule
        NotesModule.create('Python tips', 'Use f-strings', 'Tech')
        NotesModule.create('Meeting notes', 'Discussed roadmap', 'Work')
        results = NotesModule.get_all(search='python')
        # Should find only notes with 'python' in title/content
        assert len(results) >= 1
        assert all('python' in r['title'].lower() or 'python' in r['content'].lower() for r in results)

    def test_update(self):
        from backend.modules.notes import NotesModule
        note_id = NotesModule.create('Old', 'Old content')
        NotesModule.update(note_id, 'New', 'New content', 'Personal')
        notes = NotesModule.get_all()
        note = next(n for n in notes if n['id'] == note_id)
        assert note['title'] == 'New'

    def test_delete(self):
        from backend.modules.notes import NotesModule
        note_id = NotesModule.create('Delete me', 'bye')
        NotesModule.delete(note_id)
        notes = NotesModule.get_all()
        assert all(n['id'] != note_id for n in notes)


class TestTasksModule:
    def test_quick_create(self):
        from backend.modules.tasks import TasksModule
        task_id = TasksModule.quick_create("Buy groceries")
        assert task_id > 0

    def test_create_with_priority(self):
        from backend.modules.tasks import TasksModule
        task_id = TasksModule.create('Urgent task', priority='high')
        tasks = TasksModule.get_all()
        task = next((t for t in tasks if t['id'] == task_id), None)
        assert task['priority'] == 'high'

    def test_complete_task(self):
        from backend.modules.tasks import TasksModule
        task_id = TasksModule.create('Complete me')
        TasksModule.complete(task_id)
        done = TasksModule.get_all(completed=True)
        assert any(t['id'] == task_id for t in done)

    def test_pending_tasks_filter(self):
        from backend.modules.tasks import TasksModule
        t1 = TasksModule.create('Done task')
        t2 = TasksModule.create('Pending task')
        TasksModule.complete(t1)
        pending = TasksModule.get_all(completed=False)
        assert all(not t['is_completed'] for t in pending)

    def test_delete_task(self):
        from backend.modules.tasks import TasksModule
        task_id = TasksModule.create('Delete me')
        TasksModule.delete(task_id)
        tasks = TasksModule.get_all()
        assert all(t['id'] != task_id for t in tasks)

    def test_stats(self):
        from backend.modules.tasks import TasksModule
        # Get baseline (other tests may have added tasks)
        before = TasksModule.get_stats()
        t1 = TasksModule.create('T1')
        t2 = TasksModule.create('T2')
        t3 = TasksModule.create('T3')
        TasksModule.complete(t1)
        stats = TasksModule.get_stats()
        assert stats['total'] == before['total'] + 3
        assert stats['completed'] == before['completed'] + 1
        assert stats['pending'] == before['pending'] + 2
