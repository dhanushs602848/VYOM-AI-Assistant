"""
VYOM Notes Module.
"""
from backend.database.db_manager import db


class NotesModule:

    @staticmethod
    def quick_create(content: str) -> int:
        """Create a note from voice/text with auto-title."""
        title = content[:50].strip()
        if len(content) > 50:
            title += '...'
        return db.create_note(title=title, content=content)

    @staticmethod
    def create(title: str, content: str, category: str = 'General') -> int:
        return db.create_note(title=title, content=content, category=category)

    @staticmethod
    def get_all(search: str = '') -> list:
        return db.get_notes(search=search)

    @staticmethod
    def update(note_id: int, title: str, content: str, category: str = 'General'):
        db.update_note(note_id, title, content, category)

    @staticmethod
    def delete(note_id: int):
        db.delete_note(note_id)

    @staticmethod
    def get_categories() -> list:
        notes = db.get_notes()
        return list(set(n['category'] for n in notes))
