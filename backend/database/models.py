"""
VYOM Database Models – dataclass representations of DB entities.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Conversation:
    id: Optional[int] = None
    title: str = 'New Conversation'
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    is_archived: bool = False


@dataclass
class Message:
    id: Optional[int] = None
    conversation_id: int = 0
    role: str = 'user'  # 'user' | 'assistant' | 'system'
    content: str = ''
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class Note:
    id: Optional[int] = None
    title: str = 'Untitled Note'
    content: str = ''
    category: str = 'General'
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    is_deleted: bool = False


@dataclass
class Task:
    id: Optional[int] = None
    title: str = ''
    description: str = ''
    priority: str = 'medium'
    due_date: Optional[str] = None
    is_completed: bool = False
    completed_at: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class Reminder:
    id: Optional[int] = None
    title: str = ''
    description: str = ''
    remind_at: str = ''
    is_fired: bool = False
    is_dismissed: bool = False
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class UserSetting:
    key: str = ''
    value: str = ''
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
