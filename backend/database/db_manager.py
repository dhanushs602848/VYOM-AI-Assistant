"""
VYOM Database Manager – SQLite layer for all persistent storage.
"""
import sqlite3
import os
import threading
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime
from backend.config import get_data_dir


DB_PATH = get_data_dir() / 'vyom.db'


class DatabaseManager:
    """Thread-safe SQLite database manager."""

    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        with cls._lock:
            if cls._instance is None:
                cls._instance = super().__new__(cls)
                cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._initialized = True
        self._local = threading.local()
        DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()

    def _get_connection(self) -> sqlite3.Connection:
        current_path = str(DB_PATH)
        if (
            not hasattr(self._local, 'conn')
            or self._local.conn is None
            or getattr(self._local, 'db_path', None) != current_path
        ):
            if getattr(self._local, 'conn', None) is not None:
                try:
                    self._local.conn.close()
                except Exception:
                    pass
            DB_PATH.parent.mkdir(parents=True, exist_ok=True)
            self._local.conn = sqlite3.connect(current_path, check_same_thread=False)
            self._local.conn.row_factory = sqlite3.Row
            self._local.conn.execute("PRAGMA journal_mode=WAL")
            self._local.conn.execute("PRAGMA foreign_keys=ON")
            self._local.db_path = current_path
        return self._local.conn

    @contextmanager
    def get_db(self):
        conn = self._get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise

    def _initialize_schema(self):
        with self.get_db() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT 'New Conversation',
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                    is_archived INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id INTEGER NOT NULL,
                    role TEXT NOT NULL CHECK(role IN ('user','assistant','system')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS notes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL DEFAULT 'Untitled Note',
                    content TEXT NOT NULL DEFAULT '',
                    category TEXT NOT NULL DEFAULT 'General',
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                    is_deleted INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    priority TEXT NOT NULL DEFAULT 'medium' CHECK(priority IN ('low','medium','high')),
                    due_date TEXT,
                    is_completed INTEGER NOT NULL DEFAULT 0,
                    completed_at TEXT,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS reminders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    remind_at TEXT NOT NULL,
                    is_fired INTEGER NOT NULL DEFAULT 0,
                    is_dismissed INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS user_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'fact' CHECK(category IN ('preference','project','fact','context')),
                    content TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'user_approved',
                    is_pinned INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now')),
                    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                CREATE TABLE IF NOT EXISTS action_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    tool_name TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    params_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'executed' CHECK(status IN ('proposed','confirmed','cancelled','executed','failed','blocked')),
                    outcome TEXT NOT NULL DEFAULT '',
                    requires_confirmation INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );

                -- Indexes
                CREATE INDEX IF NOT EXISTS idx_messages_conv ON messages(conversation_id);
                CREATE INDEX IF NOT EXISTS idx_reminders_time ON reminders(remind_at);
                CREATE INDEX IF NOT EXISTS idx_tasks_completed ON tasks(is_completed);
                CREATE INDEX IF NOT EXISTS idx_memories_cat ON memories(category);
                CREATE INDEX IF NOT EXISTS idx_action_logs_time ON action_logs(created_at DESC);
            """)

    # ── Settings ─────────────────────────────────────────────────────────────

    def get_setting(self, key: str, default=None):
        with self.get_db() as conn:
            row = conn.execute(
                "SELECT value FROM user_settings WHERE key = ?", (key,)
            ).fetchone()
            return row['value'] if row else default

    def set_setting(self, key: str, value: str):
        with self.get_db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO user_settings (key, value, updated_at) VALUES (?, ?, datetime('now'))",
                (key, str(value))
            )

    def get_all_settings(self) -> dict:
        with self.get_db() as conn:
            rows = conn.execute("SELECT key, value FROM user_settings").fetchall()
            return {row['key']: row['value'] for row in rows}

    def delete_setting(self, key: str):
        with self.get_db() as conn:
            conn.execute("DELETE FROM user_settings WHERE key = ?", (key,))

    # ── Conversations ─────────────────────────────────────────────────────────

    def create_conversation(self, title: str = 'New Conversation') -> int:
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO conversations (title) VALUES (?)", (title,)
            )
            return cur.lastrowid

    def get_conversations(self, limit: int = 50) -> list:
        with self.get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM conversations WHERE is_archived=0 ORDER BY updated_at DESC LIMIT ?",
                (limit,)
            ).fetchall()
            return [dict(r) for r in rows]

    def update_conversation_title(self, conv_id: int, title: str):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE conversations SET title=?, updated_at=datetime('now') WHERE id=?",
                (title, conv_id)
            )

    def delete_conversation(self, conv_id: int):
        with self.get_db() as conn:
            conn.execute("DELETE FROM conversations WHERE id=?", (conv_id,))

    # ── Messages ─────────────────────────────────────────────────────────────

    def add_message(self, conv_id: int, role: str, content: str) -> int:
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO messages (conversation_id, role, content) VALUES (?, ?, ?)",
                (conv_id, role, content)
            )
            conn.execute(
                "UPDATE conversations SET updated_at=datetime('now') WHERE id=?",
                (conv_id,)
            )
            return cur.lastrowid

    def get_messages(self, conv_id: int, limit: int = 100) -> list:
        with self.get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM messages WHERE conversation_id=? ORDER BY created_at ASC, id ASC LIMIT ?",
                (conv_id, limit)
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_conversation_messages(self, conv_id: int):
        with self.get_db() as conn:
            conn.execute("DELETE FROM messages WHERE conversation_id=?", (conv_id,))

    # ── Notes ─────────────────────────────────────────────────────────────────

    def create_note(self, title: str, content: str, category: str = 'General') -> int:
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO notes (title, content, category) VALUES (?, ?, ?)",
                (title, content, category)
            )
            return cur.lastrowid

    def get_notes(self, search: str = '') -> list:
        with self.get_db() as conn:
            if search:
                rows = conn.execute(
                    "SELECT * FROM notes WHERE is_deleted=0 AND (title LIKE ? OR content LIKE ?) ORDER BY updated_at DESC",
                    (f'%{search}%', f'%{search}%')
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM notes WHERE is_deleted=0 ORDER BY updated_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def update_note(self, note_id: int, title: str, content: str, category: str):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE notes SET title=?, content=?, category=?, updated_at=datetime('now') WHERE id=?",
                (title, content, category, note_id)
            )

    def delete_note(self, note_id: int):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE notes SET is_deleted=1, updated_at=datetime('now') WHERE id=?",
                (note_id,)
            )

    # ── Tasks ─────────────────────────────────────────────────────────────────

    def create_task(self, title: str, description: str = '', priority: str = 'medium', due_date: str = None) -> int:
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO tasks (title, description, priority, due_date) VALUES (?, ?, ?, ?)",
                (title, description, priority, due_date)
            )
            return cur.lastrowid

    def get_tasks(self, completed: bool = None) -> list:
        with self.get_db() as conn:
            if completed is None:
                rows = conn.execute("SELECT * FROM tasks ORDER BY created_at DESC").fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM tasks WHERE is_completed=? ORDER BY created_at DESC",
                    (1 if completed else 0,)
                ).fetchall()
            return [dict(r) for r in rows]

    def complete_task(self, task_id: int):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE tasks SET is_completed=1, completed_at=datetime('now'), updated_at=datetime('now') WHERE id=?",
                (task_id,)
            )

    def toggle_task(self, task_id: int):
        with self.get_db() as conn:
            row = conn.execute("SELECT is_completed FROM tasks WHERE id=?", (task_id,)).fetchone()
            if not row:
                return
            new_val = 0 if row['is_completed'] else 1
            comp_at = "datetime('now')" if new_val else "NULL"
            conn.execute(
                f"UPDATE tasks SET is_completed=?, completed_at={comp_at}, updated_at=datetime('now') WHERE id=?",
                (new_val, task_id)
            )

    def update_task(self, task_id: int, title: str, description: str = '', priority: str = 'medium', due_date: str = None):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE tasks SET title=?, description=?, priority=?, due_date=?, updated_at=datetime('now') WHERE id=?",
                (title, description, priority, due_date, task_id)
            )

    def delete_task(self, task_id: int):
        with self.get_db() as conn:
            conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    def get_task_stats(self) -> dict:
        with self.get_db() as conn:
            total = conn.execute("SELECT COUNT(*) as c FROM tasks").fetchone()['c']
            done = conn.execute("SELECT COUNT(*) as c FROM tasks WHERE is_completed=1").fetchone()['c']
            return {'total': total, 'completed': done, 'pending': total - done}

    # ── Reminders ─────────────────────────────────────────────────────────────

    def create_reminder(self, title: str, description: str = '', remind_at: str = '') -> int:
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO reminders (title, description, remind_at) VALUES (?, ?, ?)",
                (title, description, remind_at)
            )
            return cur.lastrowid

    def get_reminders(self, only_pending: bool = False) -> list:
        with self.get_db() as conn:
            if only_pending:
                rows = conn.execute(
                    "SELECT * FROM reminders WHERE is_fired=0 AND is_dismissed=0 ORDER BY remind_at ASC"
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM reminders ORDER BY remind_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def get_due_reminders(self) -> list:
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        with self.get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM reminders WHERE is_fired=0 AND is_dismissed=0 AND remind_at <= ?",
                (now,)
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_reminder_fired(self, reminder_id: int):
        with self.get_db() as conn:
            conn.execute("UPDATE reminders SET is_fired=1 WHERE id=?", (reminder_id,))

    def dismiss_reminder(self, reminder_id: int):
        with self.get_db() as conn:
            conn.execute("UPDATE reminders SET is_dismissed=1 WHERE id=?", (reminder_id,))

    def update_reminder(self, reminder_id: int, title: str, description: str = '', remind_at: str = ''):
        with self.get_db() as conn:
            conn.execute(
                "UPDATE reminders SET title=?, description=?, remind_at=?, is_fired=0 WHERE id=?",
                (title, description, remind_at, reminder_id)
            )

    def delete_reminder(self, reminder_id: int):
        with self.get_db() as conn:
            conn.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))

    # ── Persistent Memory ────────────────────────────────────────────────────

    def create_memory(
        self,
        content: str,
        category: str = "fact",
        source: str = "user_approved",
        is_pinned: bool = False,
    ) -> int:
        cat = category if category in ("preference", "project", "fact", "context") else "fact"
        with self.get_db() as conn:
            cur = conn.execute(
                "INSERT INTO memories (category, content, source, is_pinned) VALUES (?, ?, ?, ?)",
                (cat, content.strip(), source, 1 if is_pinned else 0),
            )
            return cur.lastrowid

    def get_memories(self, search: str = "", category: str = "") -> list:
        with self.get_db() as conn:
            clauses = []
            params = []
            if search:
                clauses.append("content LIKE ?")
                params.append(f"%{search}%")
            if category and category in ("preference", "project", "fact", "context"):
                clauses.append("category = ?")
                params.append(category)
            where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
            rows = conn.execute(
                f"SELECT * FROM memories {where} ORDER BY is_pinned DESC, updated_at DESC, id DESC",
                tuple(params),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_memory_by_id(self, memory_id: int):
        with self.get_db() as conn:
            row = conn.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
            return dict(row) if row else None

    def update_memory(
        self,
        memory_id: int,
        content: str,
        category: str = "fact",
        is_pinned: bool = False,
    ) -> bool:
        cat = category if category in ("preference", "project", "fact", "context") else "fact"
        with self.get_db() as conn:
            cur = conn.execute(
                "UPDATE memories SET content=?, category=?, is_pinned=?, updated_at=datetime('now') WHERE id=?",
                (content.strip(), cat, 1 if is_pinned else 0, memory_id),
            )
            return cur.rowcount > 0

    def delete_memory(self, memory_id: int) -> bool:
        with self.get_db() as conn:
            cur = conn.execute("DELETE FROM memories WHERE id=?", (memory_id,))
            return cur.rowcount > 0

    def clear_memories(self) -> int:
        with self.get_db() as conn:
            cur = conn.execute("DELETE FROM memories")
            return cur.rowcount

    # ── Agent Action Audit Logs ──────────────────────────────────────────────

    def log_action(
        self,
        tool_name: str,
        summary: str,
        status: str = "executed",
        outcome: str = "",
        params_json: str = "{}",
        requires_confirmation: bool = False,
    ) -> int:
        allowed_status = {"proposed", "confirmed", "cancelled", "executed", "failed", "blocked"}
        st = status if status in allowed_status else "executed"
        with self.get_db() as conn:
            cur = conn.execute(
                """
                INSERT INTO action_logs (tool_name, summary, params_json, status, outcome, requires_confirmation)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (tool_name, summary[:400], params_json[:2000], st, outcome[:1000], 1 if requires_confirmation else 0),
            )
            return cur.lastrowid

    def get_action_logs(self, limit: int = 100) -> list:
        with self.get_db() as conn:
            rows = conn.execute(
                "SELECT * FROM action_logs ORDER BY created_at DESC, id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_action_logs(self) -> int:
        with self.get_db() as conn:
            cur = conn.execute("DELETE FROM action_logs")
            return cur.rowcount

    def clear_all_data(self):
        """Clear all user data (notes, tasks, reminders, conversations, memories, action logs)."""
        with self.get_db() as conn:
            conn.executescript("""
                DELETE FROM messages;
                DELETE FROM conversations;
                DELETE FROM notes;
                DELETE FROM tasks;
                DELETE FROM reminders;
                DELETE FROM memories;
                DELETE FROM action_logs;
            """)


# Singleton instance
db = DatabaseManager()
