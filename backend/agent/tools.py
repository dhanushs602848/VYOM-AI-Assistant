"""
VYOM Secure AI Desktop Agent Tools.
Allowlisted tool registry, question-vs-action gating, mandatory confirmations, and SQLite audit logging.
Never executes arbitrary AI-generated shell commands.
"""
import json
import os
import platform
import re
import shutil
import urllib.parse
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Optional, Tuple

from backend.database.db_manager import db
from backend.memory.memory_manager import memory_manager


QUESTION_PREFIX_RE = re.compile(
    r"^\s*(?:how\s+(?:do\s+i|to|can\s+i|does)|why\s+|explain\s+|what\s+does|tell\s+me\s+(?:about|how)|describe\s+|compare\s+|difference\s+between|should\s+i)\b",
    re.I,
)

DANGEROUS_SHELL_RE = re.compile(
    r"(?:\b(?:cmd\.exe|powershell(?:\.exe)?|rm\s+-rf|del\s+/[sqf]|rmdir\s+/s|format\s+[a-z]:|reg\s+(?:delete|add)|shutdown\s+/[rs]|bcdedit|diskpart|schtasks)\b|&&|\|\||;\s*rm\b)",
    re.I,
)

TOOL_CATALOG: Dict[str, str] = {
    "open_app": "Open an allowlisted Windows app: notepad, calculator, browser, file_explorer, paint, camera, task_manager",
    "open_url": "Open an https/http website URL (params: {url})",
    "web_search": "Search Google, YouTube, or Wikipedia (params: {engine, query})",
    "create_note": "Save a new note (params: {title, content, category})",
    "list_notes": "List recent saved notes (params: {})",
    "delete_note": "Delete a note by ID or title (requires confirmation; params: {query})",
    "create_task": "Add a task (params: {title, priority})",
    "complete_task": "Mark a task completed by ID or title (params: {query})",
    "delete_task": "Delete a task by ID or title (requires confirmation; params: {query})",
    "list_tasks": "List pending tasks (params: {})",
    "create_reminder": "Schedule a reminder (params: {title, remind_at})",
    "list_reminders": "List active reminders (params: {})",
    "calculate": "Evaluate a math expression safely (params: {expr})",
    "get_datetime": "Get current local date and time (params: {})",
    "take_screenshot": "Capture a desktop screenshot to Pictures/VYOM (params: {})",
    "set_volume": "Set Windows system volume 0-100 (params: {level})",
    "lock_computer": "Lock Windows screen (requires confirmation; params: {})",
    "organize_folder": "Organize top-level files in a safe user folder such as Downloads/Desktop/Documents (requires preview + confirmation; params: {folder})",
    "memory_save": "Save a user-approved preference, project, or fact into persistent memory (params: {content, category})",
    "memory_list": "Inspect saved memories (params: {})",
    "memory_delete": "Delete matching saved memories (requires confirmation; params: {query})",
    "system_status": "Show CPU, RAM, and disk status on this PC (params: {})",
}


@dataclass
class AgentProposal:
    tool: str
    params: Dict[str, Any] = field(default_factory=dict)
    requires_confirmation: bool = False
    confirm_title: str = "Confirm Action"
    confirm_message: str = ""
    direct_response: Optional[str] = None
    blocked_reason: Optional[str] = None


class DesktopAgent:
    """Validates, logs, confirms, and executes allowlisted desktop agent actions."""

    @staticmethod
    def is_informational_question(text: str) -> bool:
        return bool(QUESTION_PREFIX_RE.match((text or "").strip()))

    @staticmethod
    def _blocked_for_unsafe_shell(text: str) -> Optional[str]:
        if DANGEROUS_SHELL_RE.search(text or ""):
            return "Blocked arbitrary shell or destructive system command. VYOM only runs verified, allowlisted actions with your approval."
        return None

    def plan_deterministic(self, text: str) -> Optional[AgentProposal]:
        """Match high-signal natural companion/agent intents cleanly before AI fallback."""
        clean = (text or "").strip()
        if not clean:
            return None

        unsafe = self._blocked_for_unsafe_shell(clean)
        if unsafe:
            db.log_action("shell_guard", clean[:200], status="blocked", outcome=unsafe)
            return AgentProposal(tool="blocked", blocked_reason=unsafe, direct_response=unsafe)

        if self.is_informational_question(clean):
            return None

        low = clean.lower()

        # ── Memory intents ──────────────────────────────────────────────────
        m_mem_list = re.match(
            r"^\s*(?:what\s+do\s+you\s+remember(?:\s+about\s+me)?|show\s+(?:my\s+)?memor(?:y|ies)|list\s+(?:my\s+)?memor(?:y|ies)|inspect\s+memory)\s*\??\s*$",
            low,
        )
        if m_mem_list:
            return AgentProposal(tool="memory_list")

        m_mem_clear = re.match(r"^\s*(?:clear|delete|erase|forget)\s+all\s+(?:my\s+)?memor(?:y|ies)\s*[.!]?\s*$", low)
        if m_mem_clear:
            return AgentProposal(
                tool="memory_clear",
                requires_confirmation=True,
                confirm_title="Clear Saved Memory",
                confirm_message="Delete ALL persistent memories saved by VYOM? Conversations and notes will stay untouched.",
            )

        m_mem_del = re.match(
            r"^\s*(?:forget(?:\s+that|\s+about)?|delete\s+memory(?:\s+about)?|remove\s+from\s+memory)\s+(.+)$",
            clean,
            re.I,
        )
        if m_mem_del:
            target = m_mem_del.group(1).strip().rstrip(".")
            if target:
                return AgentProposal(
                    tool="memory_delete",
                    params={"query": target},
                    requires_confirmation=True,
                    confirm_title="Confirm Memory Deletion",
                    confirm_message=f'Delete saved memories matching "{target}"?',
                )

        m_mem_save = re.match(
            r"^\s*(?:please\s+)?(?:remember\s+(?:that\s+)?|save\s+to\s+memory(?:\s*:|\s+that)?\s+)(.+)$",
            clean,
            re.I,
        )
        if m_mem_save:
            fact = m_mem_save.group(1).strip()
            # Ensure "remember to ..." isn't confused with reminder
            if not fact.lower().startswith("to "):
                return AgentProposal(tool="memory_save", params={"content": fact})

        # ── Folder organization (dry-run + mandatory confirmation) ───────────
        m_org = re.match(
            r"^\s*(?:please\s+)?(?:organize|sort|clean\s+up|tidy\s+up)\s+(?:the\s+|my\s+)?(?:folder\s+)?(.+?)(?:\s+folder|\s+directory|\s+by\s+file\s+type)?\s*[.!]?\s*$",
            clean,
            re.I,
        )
        if m_org:
            from backend.automation.file_organizer import FileOrganizer
            folder_spec = m_org.group(1).strip()
            plan = FileOrganizer.preview_plan(folder_spec)
            if not plan.get("ok"):
                err = plan.get("error", "Cannot organize that folder.")
                db.log_action("organize_folder", f"Blocked/invalid: {folder_spec}", status="blocked", outcome=err)
                return AgentProposal(tool="organize_folder", direct_response=err)
            if not plan.get("moves"):
                return AgentProposal(tool="organize_folder", direct_response=plan["summary"])
            return AgentProposal(
                tool="organize_folder",
                params={"folder": plan["folder"]},
                requires_confirmation=True,
                confirm_title="Confirm Folder Organization",
                confirm_message=plan["summary"],
            )

        # ── Task completion & deletion ──────────────────────────────────────
        m_done = re.match(
            r"^\s*(?:please\s+)?(?:complete|finish|mark\s+(?:as\s+)?done|check\s+off)\s+(?:task\s+)?#?(.+?)\s*[.!]?\s*$",
            clean,
            re.I,
        )
        if m_done:
            return AgentProposal(tool="complete_task", params={"query": m_done.group(1).strip()})

        m_del_task = re.match(
            r"^\s*(?:please\s+)?(?:delete|remove)\s+task\s+#?(.+?)\s*[.!]?\s*$",
            clean,
            re.I,
        )
        if m_del_task:
            q = m_del_task.group(1).strip()
            return AgentProposal(
                tool="delete_task",
                params={"query": q},
                requires_confirmation=True,
                confirm_title="Confirm Task Deletion",
                confirm_message=f'Permanently delete task matching "{q}"?',
            )

        m_del_note = re.match(
            r"^\s*(?:please\s+)?(?:delete|remove)\s+note\s+#?(.+?)\s*[.!]?\s*$",
            clean,
            re.I,
        )
        if m_del_note:
            q = m_del_note.group(1).strip()
            return AgentProposal(
                tool="delete_note",
                params={"query": q},
                requires_confirmation=True,
                confirm_title="Confirm Note Deletion",
                confirm_message=f'Delete note matching "{q}"?',
            )

        # ── System status ───────────────────────────────────────────────────
        if re.match(r"^\s*(?:system\s+(?:status|info|health)|check\s+(?:pc|system|ram|memory|disk)\s*(?:status|usage)?|how\s+much\s+ram)\s*\??\s*$", low):
            return AgentProposal(tool="system_status")

        # ── Direct website open with validation & confirmation for non-allowlisted domains ──
        m_url = re.match(r"^\s*(?:open\s+(?:website|site|url)|go\s+to)\s+(?P<target>\S+)\s*[.!]?\s*$", clean, re.I)
        if m_url:
            raw_target = m_url.group("target").strip().rstrip(".,;")
            # Let known Google/YouTube/Wikipedia/Gmail/GitHub work via existing CommandProcessor or allowlist
            if "." in raw_target:
                candidate = raw_target if raw_target.startswith(("http://", "https://")) else f"https://{raw_target}"
                return self._build_url_proposal(candidate)

        return None

    def _build_url_proposal(self, url: str) -> AgentProposal:
        from backend.automation.browser_control import BrowserControl
        parsed = urllib.parse.urlparse(url)
        scheme = (parsed.scheme or "").lower()
        host = (parsed.hostname or "").lower()
        if scheme not in ("http", "https") or not host or host in {"localhost", "127.0.0.1", "0.0.0.0"}:
            msg = f"Blocked unsafe URL scheme or local host target: {url}"
            db.log_action("open_url", f"Blocked {url}", status="blocked", outcome=msg)
            return AgentProposal(tool="open_url", direct_response=msg)

        if BrowserControl._is_safe_domain(url):
            return AgentProposal(tool="open_url", params={"url": url}, requires_confirmation=False)

        return AgentProposal(
            tool="open_url",
            params={"url": url},
            requires_confirmation=True,
            confirm_title="Confirm External Website",
            confirm_message=f'Open external website "{url}" in your default browser?',
        )

    def maybe_plan_with_ai(self, text: str, provider_manager) -> Optional[AgentProposal]:
        """
        Use configured AI provider to classify ambiguous natural phrasing into an allowlisted tool or plain Q&A.
        Strictly validates output against TOOL_CATALOG; rejects anything unlisted or unsafe.
        """
        if not provider_manager or self.is_informational_question(text):
            return None
        # Only trigger AI tool planner when text appears plausibly action-oriented
        low = (text or "").lower()
        action_hints = (
            "open ", "launch ", "start ", "organize ", "sort ", "clean ", "complete ",
            "finish ", "mark ", "delete ", "remove ", "remind ", "note ", "task ",
            "remember ", "forget ", "volume", "screenshot", "lock ", "search ",
        )
        if not any(h in low for h in action_hints):
            return None

        tool_lines = "\n".join(f"- {k}: {v}" for k, v in TOOL_CATALOG.items())
        planner_prompt = (
            "Classify whether the user is asking for a direct desktop/productivity action or just asking a question/conversation.\n"
            "Available allowlisted tools:\n"
            f"{tool_lines}\n\n"
            "Respond ONLY with valid JSON on one line:\n"
            '{"mode":"answer"} OR {"mode":"tool","tool":"<exact_tool_name>","params":{...}}\n'
            "Rules:\n"
            "- Never invent tools not in the list.\n"
            "- If the user asks how/why or wants explanation, always return {\"mode\":\"answer\"}.\n"
            f"User request: {text}"
        )
        try:
            raw, pid, _, _ = provider_manager.chat(
                message=planner_prompt,
                history=[],
                stream_callback=None,
            )
            if pid == "none":
                return None
            match = re.search(r"\{[\s\S]*\}", raw or "")
            if not match:
                return None
            parsed = json.loads(match.group(0))
            if parsed.get("mode") != "tool":
                return None
            tool = str(parsed.get("tool") or "").strip()
            params = parsed.get("params") if isinstance(parsed.get("params"), dict) else {}
            return self.validate_tool_proposal(tool, params)
        except Exception:
            return None

    def validate_tool_proposal(self, tool: str, params: Dict[str, Any]) -> Optional[AgentProposal]:
        """Strict allowlist validator for AI-proposed tool calls."""
        if tool not in TOOL_CATALOG:
            db.log_action("ai_planner", f"Rejected unknown tool: {tool}", status="blocked", outcome="Not in allowlist")
            return None

        if tool == "open_app":
            from backend.automation.app_launcher import ALLOWED_APPS
            app = str(params.get("app_name") or params.get("app") or "").strip().lower().replace(" ", "_")
            if app not in ALLOWED_APPS:
                return None
            return AgentProposal(tool="open_app", params={"app_name": app})

        if tool == "open_url":
            url = str(params.get("url") or "").strip()
            if url and not url.startswith(("http://", "https://")):
                url = "https://" + url
            return self._build_url_proposal(url) if url else None

        if tool == "organize_folder":
            folder = str(params.get("folder") or "").strip()
            return self.plan_deterministic(f"organize {folder}") if folder else None

        confirm_tools = {
            "lock_computer": ("Confirm Screen Lock", "Lock your Windows computer screen now?"),
            "delete_task": ("Confirm Task Deletion", f'Delete task "{params.get("query", "")}"?'),
            "delete_note": ("Confirm Note Deletion", f'Delete note "{params.get("query", "")}"?'),
            "memory_delete": ("Confirm Memory Deletion", f'Delete saved memory matching "{params.get("query", "")}"?'),
        }
        if tool in confirm_tools:
            title, msg = confirm_tools[tool]
            return AgentProposal(
                tool=tool,
                params=params,
                requires_confirmation=True,
                confirm_title=title,
                confirm_message=msg,
            )

        return AgentProposal(tool=tool, params=params)

    def execute_proposal(self, proposal: AgentProposal, step_cb: Optional[Callable[[str, str], None]] = None) -> str:
        """Execute a validated AgentProposal cleanly and write a persistent SQLite audit record."""
        from backend.automation.app_launcher import AppLauncher
        from backend.automation.browser_control import BrowserControl
        from backend.automation.file_organizer import FileOrganizer
        from backend.automation.system_control import SystemControl
        from backend.modules.calculator import CalculatorModule
        from backend.modules.notes import NotesModule
        from backend.modules.reminders import RemindersModule
        from backend.modules.tasks import TasksModule

        if proposal.direct_response is not None:
            return proposal.direct_response

        tool = proposal.tool
        p = proposal.params or {}
        if step_cb:
            step_cb(tool, f"Executing {tool.replace('_', ' ')}...")

        try:
            outcome = ""
            if tool == "memory_save":
                ok, msg, _ = memory_manager.save_memory(p.get("content", ""), category=p.get("category"))
                outcome = msg
                db.log_action(tool, f"Save memory: {p.get('content', '')[:80]}", status="executed" if ok else "blocked", outcome=msg)
                return outcome

            if tool == "memory_list":
                items = memory_manager.list_memories()
                if not items:
                    outcome = "I have no saved personal memories yet. You can tell me things like 'Remember that I prefer concise Python answers', or inspect/manage Memory under My Spaces -> Memory."
                else:
                    lines = [f"- **[{m['category']}]** {m['content']} *(id #{m['id']})*" for m in items[:15]]
                    outcome = f"Here is what I currently have saved in your Memory ({len(items)} item(s)):\n\n" + "\n".join(lines)
                db.log_action(tool, f"Inspected {len(items)} memory item(s)", status="executed", outcome="Displayed")
                return outcome

            if tool == "memory_delete":
                q = p.get("query", "")
                if str(q).isdigit():
                    ok, msg = memory_manager.delete_memory(int(q))
                    db.log_action(tool, f"Delete memory #{q}", status="executed" if ok else "failed", outcome=msg, requires_confirmation=True)
                    return msg
                cnt, removed = memory_manager.forget_matching(q)
                if cnt == 0:
                    outcome = f'No saved memory matched "{q}".'
                else:
                    outcome = f"Deleted and verified removal of {cnt} saved memory item(s): " + "; ".join(f'"{r}"' for r in removed[:5])
                db.log_action(tool, f"Forget '{q}'", status="executed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "memory_clear":
                ok, cnt = memory_manager.clear_all_memories()
                outcome = f"Cleared and verified deletion of {cnt} saved memory item(s)." if ok else "Some memory items could not be removed."
                db.log_action(tool, "Clear all memories", status="executed" if ok else "failed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "organize_folder":
                res = FileOrganizer.execute_plan(p.get("folder", ""))
                outcome = res.get("summary", "Folder organization finished.")
                db.log_action(tool, f"Organize {p.get('folder', '')}", status="executed" if res.get("ok") else "failed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "complete_task":
                q = str(p.get("query", "")).strip()
                pending = db.get_tasks(completed=False)
                match = None
                if q.isdigit():
                    match = next((t for t in pending if t["id"] == int(q)), None)
                if match is None:
                    q_low = q.lower()
                    match = next((t for t in pending if q_low in t["title"].lower()), None)
                if not match:
                    outcome = f'No pending task found matching "{q}".'
                    db.log_action(tool, f"Complete task '{q}'", status="failed", outcome=outcome)
                    return outcome
                db.complete_task(match["id"])
                outcome = f'Marked task #{match["id"]} "{match["title"]}" as completed.'
                db.log_action(tool, outcome, status="executed", outcome=outcome)
                return outcome

            if tool == "delete_task":
                q = str(p.get("query", "")).strip()
                tasks = db.get_tasks()
                chosen = next((t for t in tasks if (q.isdigit() and t["id"] == int(q)) or q.lower() in t["title"].lower()), None)
                if not chosen:
                    outcome = f'No task found matching "{q}".'
                    db.log_action(tool, f"Delete task '{q}'", status="failed", outcome=outcome, requires_confirmation=True)
                    return outcome
                db.delete_task(chosen["id"])
                outcome = f'Deleted task #{chosen["id"]} "{chosen["title"]}".'
                db.log_action(tool, outcome, status="executed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "delete_note":
                q = str(p.get("query", "")).strip()
                notes = db.get_notes()
                chosen = next((n for n in notes if (q.isdigit() and n["id"] == int(q)) or q.lower() in (n["title"] + " " + n["content"]).lower()), None)
                if not chosen:
                    outcome = f'No note found matching "{q}".'
                    db.log_action(tool, f"Delete note '{q}'", status="failed", outcome=outcome, requires_confirmation=True)
                    return outcome
                db.delete_note(chosen["id"])
                outcome = f'Deleted note "{chosen["title"]}".'
                db.log_action(tool, outcome, status="executed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "open_app":
                app = str(p.get("app_name", "")).strip().lower()
                ok = AppLauncher.open_app(app)
                outcome = f"Opened {app.replace('_', ' ').title()}." if ok else f"App '{app}' is not in VYOM's allowlist."
                db.log_action(tool, f"Open app {app}", status="executed" if ok else "blocked", outcome=outcome)
                return outcome

            if tool == "open_url":
                url = str(p.get("url", "")).strip()
                parsed = urllib.parse.urlparse(url)
                if parsed.scheme not in ("http", "https") or not parsed.hostname:
                    outcome = f"Blocked invalid URL: {url}"
                    db.log_action(tool, outcome, status="blocked", outcome=outcome)
                    return outcome
                BrowserControl.open_url(url)
                outcome = f"Opened {url} in your default browser."
                db.log_action(tool, f"Open URL {url}", status="executed", outcome=outcome, requires_confirmation=proposal.requires_confirmation)
                return outcome

            if tool == "web_search":
                eng = str(p.get("engine", "google")).lower()
                q = str(p.get("query", "")).strip()
                if eng == "youtube":
                    BrowserControl.search_youtube(q)
                elif eng == "wikipedia":
                    BrowserControl.search_wikipedia(q)
                else:
                    eng = "google"
                    BrowserControl.search_google(q)
                outcome = f"Opened {eng.title()} search for: {q}"
                db.log_action(tool, outcome, status="executed", outcome=outcome)
                return outcome

            if tool == "create_note":
                content = str(p.get("content") or p.get("title") or "").strip()
                note_id = NotesModule.quick_create(content)
                outcome = f'Note saved (id #{note_id}): "{content[:60]}".'
                db.log_action(tool, outcome, status="executed", outcome=outcome)
                return outcome

            if tool == "list_notes":
                notes = db.get_notes()
                outcome = "No notes saved yet." if not notes else f"You have {len(notes)} note(s). Latest: " + ", ".join(n["title"] for n in notes[:5])
                db.log_action(tool, "List notes", status="executed", outcome=outcome)
                return outcome

            if tool == "create_task":
                title = str(p.get("title", "")).strip()
                TasksModule.quick_create(title)
                outcome = f'Task added: "{title}".'
                db.log_action(tool, outcome, status="executed", outcome=outcome)
                return outcome

            if tool == "list_tasks":
                tasks = db.get_tasks(completed=False)
                outcome = "You have no pending tasks." if not tasks else f"You have {len(tasks)} pending task(s): " + "; ".join(f"#{t['id']} {t['title']}" for t in tasks[:6])
                db.log_action(tool, "List tasks", status="executed", outcome=outcome)
                return outcome

            if tool == "create_reminder":
                title = str(p.get("title") or p.get("content") or "").strip()
                RemindersModule.quick_create(title)
                outcome = f"Reminder scheduled: {title}"
                db.log_action(tool, outcome, status="executed", outcome=outcome)
                return outcome

            if tool == "list_reminders":
                rems = db.get_reminders(only_pending=True)
                outcome = "You have no active reminders." if not rems else "Active reminders: " + "; ".join(f"{r['title']} ({r['remind_at']})" for r in rems[:5])
                db.log_action(tool, "List reminders", status="executed", outcome=outcome)
                return outcome

            if tool == "calculate":
                expr = str(p.get("expr", "")).strip()
                val = CalculatorModule.evaluate(expr)
                outcome = f"The result of {expr} is **{val}**."
                db.log_action(tool, f"Calculate {expr}", status="executed", outcome=str(val))
                return outcome

            if tool == "get_datetime":
                now = datetime.now().strftime("%A, %B %d, %Y at %I:%M %p")
                outcome = f"Current local date & time: {now}."
                db.log_action(tool, "Get date/time", status="executed", outcome=outcome)
                return outcome

            if tool == "take_screenshot":
                path = SystemControl.take_screenshot()
                outcome = f"Screenshot saved to: {path}" if not path.startswith("Screenshot ") else path
                db.log_action(tool, "Take screenshot", status="executed", outcome=outcome)
                return outcome

            if tool == "set_volume":
                lvl = max(0, min(100, int(p.get("level", 50))))
                ok = SystemControl.set_volume(lvl)
                outcome = f"System volume set to {lvl}%." if ok else "Could not adjust system volume on this device."
                db.log_action(tool, f"Set volume {lvl}%", status="executed" if ok else "failed", outcome=outcome)
                return outcome

            if tool == "lock_computer":
                SystemControl.lock_screen()
                outcome = "Locking your computer now."
                db.log_action(tool, "Lock computer", status="executed", outcome=outcome, requires_confirmation=True)
                return outcome

            if tool == "system_status":
                from backend.config import get_total_ram_gb
                disk = shutil.disk_usage(os.path.expanduser("~"))
                free_gb = round(disk.free / (1024 ** 3), 1)
                total_gb = round(disk.total / (1024 ** 3), 1)
                outcome = (
                    f"**System Status ({platform.node()})**: {platform.system()} {platform.release()} • "
                    f"CPU cores: {os.cpu_count()} • RAM: {get_total_ram_gb()} GB • "
                    f"Disk free: {free_gb} GB / {total_gb} GB."
                )
                db.log_action(tool, "System status check", status="executed", outcome=outcome)
                return outcome

            return f"Tool '{tool}' has no handler."
        except Exception as e:
            db.log_action(tool, f"Error executing {tool}", status="failed", outcome=str(e))
            return f"Action failed: {e}"


desktop_agent = DesktopAgent()
