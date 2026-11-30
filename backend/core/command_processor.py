"""
VYOM Command Processor – routes commands to the right handler.
Allowlist-based: never executes arbitrary shell commands.
"""
import re
from typing import Optional, Tuple
from datetime import datetime


COMMAND_REGISTRY = {
    # Time / Date
    'time': r'\b(what(?:\'s|\s+is)\s+the\s+time|tell\s+me\s+the\s+time|current\s+time)\b',
    'date': r'\b(what(?:\'s|\s+is)\s+the\s+date|today(?:\'s)?\s+date|current\s+date)\b',

    # Applications
    'open_notepad': r'\b(open\s+notepad|launch\s+notepad|start\s+notepad)\b',
    'open_calculator': r'\b(open\s+calculator|launch\s+calculator|start\s+calculator)\b',
    'open_browser': r'\b(open\s+browser|open\s+chrome|open\s+edge|open\s+firefox|launch\s+browser)\b',
    'open_file_explorer': r'\b(open\s+(?:file\s+)?explorer|open\s+files|file\s+manager)\b',
    'open_paint': r'\b(open\s+paint|launch\s+paint|start\s+paint)\b',
    'open_camera': r'\b(open\s+camera|launch\s+camera)\b',

    # Websites
    'open_google': r'\b(open\s+google|go\s+to\s+google)\b',
    'open_youtube': r'\b(open\s+youtube|go\s+to\s+youtube)\b',
    'open_gmail': r'\b(open\s+gmail|go\s+to\s+gmail)\b',
    'open_wikipedia': r'\b(open\s+wikipedia|go\s+to\s+wikipedia)\b',
    'open_github': r'\b(open\s+github|go\s+to\s+github)\b',

    # Search
    'search_google': r'\bsearch\s+(?:google\s+)?(?:for\s+)?(?P<query>.+)',
    'search_youtube': r'\b(?:search\s+youtube|youtube\s+search|find\s+on\s+youtube)\s+(?:for\s+)?(?P<query>.+)',
    'search_wikipedia': r'\b(?:search\s+wikipedia|wikipedia\s+search|look\s+up\s+on\s+wikipedia)\s+(?:for\s+)?(?P<query>.+)',

    # Notes
    'create_note': r'\b(?:create|make|add|save)\s+(?:a\s+)?note\s+(?:saying\s+|about\s+|titled\s+)?(?P<content>.+)',
    'show_notes': r'\b(?:show|list|view)\s+(?:my\s+)?notes\b',

    # Tasks
    'create_task': r'\b(?:add|create|set)\s+(?:a\s+)?task\s+(?:to\s+)?(?P<title>.+)',
    'show_tasks': r'\b(?:show|list|view)\s+(?:my\s+)?tasks\b',

    # Reminders
    'create_reminder': r'\bremind\s+me\s+(?:to\s+)?(?P<content>.+)',

    # Calculator
    'calculate': r'^\s*(?P<trigger>calculate|compute|what\s+is|solve)\s+(?P<expr>[\d\s\+\-\*\/\(\)\.\^%,a-zA-Z_]+?)\s*\??\s*$',

    # System
    'screenshot': r'\b(?:take\s+a?\s+screenshot|capture\s+screen)\b',
    'lock_computer': r'\b(?:lock\s+(?:the\s+)?(?:computer|screen|pc|laptop|my\s+computer|my\s+screen))\b',
    'set_volume': r'\b(?:set\s+volume\s+(?:to\s+)?(?P<level>\d{1,3})%?|volume\s+(?:to\s+)?(?P<level2>\d{1,3})%?)\b',

    # Greetings / Meta (anchored so queries like "hi explain X" or "help me write Y" reach AI)
    'hello': r'^\s*(?:hello|hi|hey)(?:\s+vyom)?[!.,?\s]*$',
    'help': r'^\s*(?:help|what\s+(?:all\s+)?can\s+you\s+do)[?!.\s]*$',
    'goodbye': r'^\s*(?:bye|goodbye|exit|quit|close)(?:\s+vyom)?[!.,?\s]*$',
}


class CommandResult:
    def __init__(self, command: str, params: dict = None, text_response: str = None, requires_confirmation: bool = False):
        self.command = command
        self.params = params or {}
        self.text_response = text_response  # Non-None means no AI call needed
        self.requires_confirmation = requires_confirmation


class CommandProcessor:
    def __init__(self):
        self._compiled = {
            name: re.compile(pattern, re.IGNORECASE)
            for name, pattern in COMMAND_REGISTRY.items()
        }

    def classify(self, text: str) -> Optional[CommandResult]:
        """
        Attempt to classify text as a local command.
        Returns CommandResult if matched, None to pass to AI.
        """
        text = text.strip().lower()

        # Time
        if self._compiled['time'].search(text):
            now = datetime.now().strftime('%I:%M %p')
            return CommandResult('time', {}, f"The current time is {now}.")

        # Date
        if self._compiled['date'].search(text):
            today = datetime.now().strftime('%A, %B %d, %Y')
            return CommandResult('date', {}, f"Today is {today}.")

        # Hello
        if self._compiled['hello'].search(text):
            return CommandResult('hello', {}, "Hello! I'm VYOM, your intelligent AI assistant. How can I help you today?")

        # Help
        if self._compiled['help'].search(text):
            return CommandResult('help', {}, self._help_text())

        # Goodbye
        if self._compiled['goodbye'].search(text):
            return CommandResult('goodbye', {}, "Goodbye! Have a great day! VYOM will keep running in the background.")

        # App launchers
        for app_cmd in ['open_notepad','open_calculator','open_browser','open_file_explorer','open_paint','open_camera']:
            if self._compiled[app_cmd].search(text):
                return CommandResult(app_cmd, {})

        # Websites
        for site_cmd in ['open_google','open_youtube','open_gmail','open_wikipedia','open_github']:
            if self._compiled[site_cmd].search(text):
                return CommandResult(site_cmd, {})

        # Search (extract query)
        for search_cmd in ['search_youtube','search_wikipedia','search_google']:
            m = self._compiled[search_cmd].search(text)
            if m and 'query' in m.groupdict():
                return CommandResult(search_cmd, {'query': m.group('query').strip()})

        # Note
        m = self._compiled['create_note'].search(text)
        if m:
            return CommandResult('create_note', {'content': m.group('content').strip()})
        if self._compiled['show_notes'].search(text):
            return CommandResult('show_notes', {})

        # Task
        m = self._compiled['create_task'].search(text)
        if m:
            return CommandResult('create_task', {'title': m.group('title').strip()})
        if self._compiled['show_tasks'].search(text):
            return CommandResult('show_tasks', {})

        # Reminder
        m = self._compiled['create_reminder'].search(text)
        if m:
            return CommandResult('create_reminder', {'content': m.group('content').strip()})

        # Calculator
        m = self._compiled['calculate'].search(text)
        if m:
            trigger = m.group('trigger').lower()
            expr = m.group('expr').strip()
            if self._is_valid_math_expr(expr, require_operator=trigger.startswith('what')):
                return CommandResult('calculate', {'expr': expr})

        # System
        if self._compiled['screenshot'].search(text):
            return CommandResult('screenshot', {})
        if self._compiled['lock_computer'].search(text):
            return CommandResult('lock_computer', {}, requires_confirmation=True)
        m = self._compiled['set_volume'].search(text)
        if m:
            raw_lvl = m.group('level') or m.group('level2')
            return CommandResult('set_volume', {'level': int(raw_lvl)})

        return None  # No local command – pass to AI

    @staticmethod
    def _is_valid_math_expr(expr: str, require_operator: bool = False) -> bool:
        allowed_names = {'sqrt', 'abs', 'round', 'sin', 'cos', 'tan', 'log', 'log10', 'ceil', 'floor', 'pi', 'e'}
        identifiers = re.findall(r'[a-zA-Z_]+', expr)
        if any(ident not in allowed_names for ident in identifiers):
            return False
        if not (re.search(r'\d', expr) or any(ident in {'pi', 'e'} for ident in identifiers)):
            return False
        if require_operator and not re.search(r'[\+\-\*\/\^%\(\)]', expr):
            return False
        return True

    def _help_text(self) -> str:
        return (
            "I'm VYOM, your intelligent AI assistant! Here's what I can do:\n\n"
            "🎙️ **Voice & Chat** – Talk to me using 'Namaste Vyom' or type your message.\n"
            "🤖 **AI Conversations** – Ask me anything – knowledge, coding, writing, math.\n"
            "🚀 **App Launcher** – 'Open Notepad', 'Open Calculator', 'Open Browser'.\n"
            "🌐 **Web Search** – 'Search Google for Python tutorials'.\n"
            "📝 **Notes** – 'Create a note saying...' or 'Show my notes'.\n"
            "✅ **Tasks** – 'Add a task to review my project'.\n"
            "⏰ **Reminders** – 'Remind me to drink water'.\n"
            "🕐 **Time & Date** – 'What's the time?' or 'What's today's date?'.\n"
            "📸 **Screenshot** – 'Take a screenshot'.\n"
        )
