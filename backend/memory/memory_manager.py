"""
VYOM Personal AI Memory & Privacy-Conscious Companion Context.
Cleanly separates persistent user-approved memory from temporary conversation history.
"""
import re
from typing import Dict, List, Optional, Tuple
from backend.database.db_manager import db


SENSITIVE_PATTERNS = [
    re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b"),
    re.compile(r"\bgsk_[0-9A-Za-z]{20,}\b"),
    re.compile(r"\bsk-(?:or-v1-)?[0-9A-Za-z\-_]{16,}\b"),
    re.compile(r"\b(?:password|passcode|pin|secret\s+key|api\s+key|token|otp|cvv|ssn)\s*(?:is|=|:)\s*\S+", re.I),
    re.compile(r"\b(?:\d[ -]*?){13,19}\b"),  # payment card digit runs
]

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "for", "from", "how",
    "i", "in", "is", "it", "me", "my", "of", "on", "or", "that", "the", "this",
    "to", "was", "what", "when", "where", "which", "who", "why", "with", "you", "your",
}


class MemoryManager:
    """Manages persistent user memory, sensitivity checks, retrieval, and explicit edits."""

    MAX_MEMORY_LENGTH = 500

    @staticmethod
    def contains_sensitive_info(text: str) -> Optional[str]:
        """Return a reason string if text contains likely credentials or private secrets."""
        val = (text or "").strip()
        for pat in SENSITIVE_PATTERNS:
            if pat.search(val):
                return "Detected credentials, API key, password, or payment digits."
        return None

    @staticmethod
    def infer_category(text: str) -> str:
        low = (text or "").lower()
        if any(k in low for k in ("prefer", "favorite", "favourite", "like ", "dislike", "always use", "tone", "style", "concise", "language")):
            return "preference"
        if any(k in low for k in ("project", "working on", "building", "thesis", "deadline", "milestone", "app", "repo")):
            return "project"
        return "fact"

    def save_memory(
        self,
        content: str,
        category: Optional[str] = None,
        source: str = "user_approved",
        is_pinned: bool = False,
    ) -> Tuple[bool, str, Optional[dict]]:
        """Persist a verified memory item; refuses sensitive data and confirms DB readback."""
        clean = " ".join((content or "").strip().split())
        if not clean:
            return False, "Memory content cannot be empty.", None
        if len(clean) > self.MAX_MEMORY_LENGTH:
            clean = clean[:self.MAX_MEMORY_LENGTH].rstrip()

        reason = self.contains_sensitive_info(clean)
        if reason:
            return False, f"Refused to save into memory for privacy: {reason}", None

        existing = db.get_memories()
        norm_new = clean.lower().rstrip(".")
        for item in existing:
            if item["content"].strip().lower().rstrip(".") == norm_new:
                return True, f'Already remembered: "{item["content"]}".', item

        cat = category if category in ("preference", "project", "fact", "context") else self.infer_category(clean)
        new_id = db.create_memory(clean, category=cat, source=source, is_pinned=is_pinned)
        verified = db.get_memory_by_id(new_id)
        if not verified:
            return False, "Database verification failed after saving memory.", None
        return True, f'Saved to your memory ({cat}): "{verified["content"]}".', verified

    def list_memories(self, search: str = "", category: str = "") -> List[dict]:
        return db.get_memories(search=search, category=category)

    def update_memory(
        self,
        memory_id: int,
        content: str,
        category: str = "fact",
        is_pinned: bool = False,
    ) -> Tuple[bool, str, Optional[dict]]:
        clean = " ".join((content or "").strip().split())
        if not clean:
            return False, "Memory content cannot be empty.", None
        reason = self.contains_sensitive_info(clean)
        if reason:
            return False, f"Refused to save into memory for privacy: {reason}", None
        ok = db.update_memory(int(memory_id), clean[:self.MAX_MEMORY_LENGTH], category=category, is_pinned=is_pinned)
        if not ok:
            return False, "Memory item not found.", None
        verified = db.get_memory_by_id(int(memory_id))
        return True, "Memory updated.", verified

    def delete_memory(self, memory_id: int) -> Tuple[bool, str]:
        ok = db.delete_memory(int(memory_id))
        if not ok:
            return False, "Memory item was not found or already deleted."
        still_there = db.get_memory_by_id(int(memory_id))
        if still_there is not None:
            return False, "Memory deletion could not be verified."
        return True, "Memory deleted."

    def forget_matching(self, query: str) -> Tuple[int, List[str]]:
        """Delete memories matching a user phrase and verify removal."""
        q_tokens = self._tokenize(query)
        q_low = (query or "").strip().lower()
        removed: List[str] = []
        for item in db.get_memories():
            c_low = item["content"].lower()
            c_tokens = self._tokenize(c_low)
            overlap = len(q_tokens & c_tokens)
            if (q_low and q_low in c_low) or (q_tokens and overlap >= max(1, min(len(q_tokens), 2))):
                if db.delete_memory(item["id"]) and db.get_memory_by_id(item["id"]) is None:
                    removed.append(item["content"])
        return len(removed), removed

    def clear_all_memories(self) -> Tuple[bool, int]:
        count = db.clear_memories()
        remaining = len(db.get_memories())
        return remaining == 0, count

    @staticmethod
    def _tokenize(text: str) -> set:
        words = re.findall(r"[a-z0-9]{2,}", (text or "").lower())
        return {w for w in words if w not in STOPWORDS}

    def retrieve_relevant(self, query: str, limit: int = 6) -> List[dict]:
        """Rank persistent memories by relevance to query plus pinned preferences."""
        all_items = db.get_memories()
        if not all_items:
            return []
        q_tokens = self._tokenize(query)

        scored: List[Tuple[int, int, dict]] = []
        for idx, item in enumerate(all_items):
            m_tokens = self._tokenize(item["content"])
            score = len(q_tokens & m_tokens) * 3
            if item.get("is_pinned"):
                score += 4
            if item.get("category") == "preference":
                score += 1
            scored.append((score, -idx, item))

        scored.sort(reverse=True)
        # Always prioritize pinned or keyword-matched; fill remaining slots with newest facts up to limit
        chosen = [row[2] for row in scored if row[0] > 0][:limit]
        if len(chosen) < min(3, len(all_items)):
            seen_ids = {m["id"] for m in chosen}
            for item in all_items:
                if item["id"] not in seen_ids:
                    chosen.append(item)
                    if len(chosen) >= min(3, len(all_items)):
                        break
        return chosen

    def build_companion_context(self, query: str) -> str:
        """
        Build a bounded, truthful prompt block with approved persistent memories and active workspace summary.
        """
        sections: List[str] = []
        relevant = self.retrieve_relevant(query, limit=6)
        if relevant:
            lines = [f"- [{m['category']}] {m['content']}" for m in relevant]
            sections.append("User-Approved Persistent Memory:\n" + "\n".join(lines))

        # Concise active workspace summary (avoids repeating questions about tasks/notes)
        pending_tasks = db.get_tasks(completed=False)[:5]
        active_rems = db.get_reminders(only_pending=True)[:4]
        recent_notes = db.get_notes()[:4]
        ws_lines: List[str] = []
        if pending_tasks:
            ws_lines.append("Pending tasks: " + "; ".join(f"#{t['id']} {t['title']} ({t['priority']})" for t in pending_tasks))
        if active_rems:
            ws_lines.append("Active reminders: " + "; ".join(f"{r['title']} @ {r['remind_at']}" for r in active_rems))
        if recent_notes:
            ws_lines.append("Recent notes: " + "; ".join(n["title"] for n in recent_notes))
        if ws_lines:
            sections.append("Active Local Workspace Summary:\n" + "\n".join(ws_lines))

        return "\n\n".join(sections)


memory_manager = MemoryManager()
