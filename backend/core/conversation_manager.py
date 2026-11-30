"""
VYOM Conversation Manager – maintains conversation context for AI.
"""
from typing import List, Dict, Optional
from backend.database.db_manager import db


MAX_CONTEXT_MESSAGES = 20  # Keep last N messages for AI context


class ConversationManager:
    def __init__(self):
        self._current_conv_id: Optional[int] = None
        self._messages_cache: List[Dict] = []

    def new_conversation(self, title: str = 'New Conversation') -> int:
        self._current_conv_id = db.create_conversation(title)
        self._messages_cache = []
        return self._current_conv_id

    def get_or_create_conversation(self) -> int:
        if self._current_conv_id is None:
            self.new_conversation()
        return self._current_conv_id

    def add_user_message(self, content: str) -> int:
        conv_id = self.get_or_create_conversation()
        msg_id = db.add_message(conv_id, 'user', content)
        self._messages_cache.append({'role': 'user', 'content': content})
        self._trim_cache()
        # Auto-title from first message
        if len(self._messages_cache) == 1:
            title = content[:50] + ('...' if len(content) > 50 else '')
            db.update_conversation_title(conv_id, title)
        return msg_id

    def add_assistant_message(self, content: str) -> int:
        conv_id = self.get_or_create_conversation()
        msg_id = db.add_message(conv_id, 'assistant', content)
        self._messages_cache.append({'role': 'assistant', 'content': content})
        self._trim_cache()
        return msg_id

    def get_context_messages(self) -> List[Dict]:
        """Return recent messages for AI context (Gemini format)."""
        return self._messages_cache[-MAX_CONTEXT_MESSAGES:]

    def load_conversation(self, conv_id: int):
        self._current_conv_id = conv_id
        messages = db.get_messages(conv_id, limit=MAX_CONTEXT_MESSAGES)
        self._messages_cache = [
            {'role': m['role'], 'content': m['content']} for m in messages
        ]

    def clear_current(self):
        if self._current_conv_id:
            db.clear_conversation_messages(self._current_conv_id)
        self._messages_cache = []
        self._current_conv_id = None

    def get_all_conversations(self) -> list:
        return db.get_conversations()

    def delete_conversation(self, conv_id: int):
        db.delete_conversation(conv_id)
        if self._current_conv_id == conv_id:
            self._current_conv_id = None
            self._messages_cache = []

    def get_messages_for_display(self) -> list:
        if not self._current_conv_id:
            return []
        return db.get_messages(self._current_conv_id)

    def _trim_cache(self):
        if len(self._messages_cache) > MAX_CONTEXT_MESSAGES * 2:
            self._messages_cache = self._messages_cache[-MAX_CONTEXT_MESSAGES:]

    @property
    def current_conversation_id(self) -> Optional[int]:
        return self._current_conv_id
