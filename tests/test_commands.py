"""
VYOM Tests – Command processor
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import pytest
from backend.core.command_processor import CommandProcessor


@pytest.fixture
def processor():
    return CommandProcessor()


class TestTimeDate:
    def test_time_query(self, processor):
        result = processor.classify("what's the time")
        assert result is not None
        assert result.command == 'time'
        assert result.text_response is not None

    def test_date_query(self, processor):
        result = processor.classify("what is today's date")
        assert result is not None
        assert result.command == 'date'

    def test_time_variation(self, processor):
        result = processor.classify("tell me the time")
        assert result is not None and result.command == 'time'


class TestAppCommands:
    def test_open_notepad(self, processor):
        result = processor.classify("open notepad")
        assert result is not None and result.command == 'open_notepad'

    def test_open_calculator(self, processor):
        result = processor.classify("open calculator")
        assert result is not None and result.command == 'open_calculator'

    def test_open_browser(self, processor):
        result = processor.classify("open browser")
        assert result is not None and result.command == 'open_browser'

    def test_open_camera(self, processor):
        result = processor.classify("open camera")
        assert result is not None and result.command == 'open_camera'


class TestWebCommands:
    def test_open_google(self, processor):
        result = processor.classify("open google")
        assert result is not None and result.command == 'open_google'

    def test_open_youtube(self, processor):
        result = processor.classify("open youtube")
        assert result is not None and result.command == 'open_youtube'

    def test_search_google(self, processor):
        result = processor.classify("search for python tutorials")
        assert result is not None and result.command == 'search_google'
        assert 'python tutorials' in result.params.get('query', '')

    def test_search_youtube(self, processor):
        result = processor.classify("search youtube for lofi music")
        assert result is not None and result.command == 'search_youtube'
        assert 'lofi music' in result.params.get('query', '')


class TestNotesTasks:
    def test_create_note(self, processor):
        result = processor.classify("create a note saying buy milk")
        assert result is not None and result.command == 'create_note'
        assert 'buy milk' in result.params.get('content', '')

    def test_show_notes(self, processor):
        result = processor.classify("show my notes")
        assert result is not None and result.command == 'show_notes'

    def test_create_task(self, processor):
        result = processor.classify("add a task to review the report")
        assert result is not None and result.command == 'create_task'

    def test_create_reminder(self, processor):
        result = processor.classify("remind me to call mom")
        assert result is not None and result.command == 'create_reminder'


class TestCalculatorCommand:
    def test_calculate(self, processor):
        result = processor.classify("calculate 25 + 75")
        assert result is not None and result.command == 'calculate'

    def test_what_is(self, processor):
        result = processor.classify("what is 10 * 5")
        assert result is not None and result.command == 'calculate'

    def test_calculate_sqrt_expr(self, processor):
        result = processor.classify("Calculate sqrt(144) + 25 * 4")
        assert result is not None and result.command == 'calculate'
        assert 'sqrt(144)' in result.params.get('expr', '')

    def test_what_is_non_math_falls_to_ai(self, processor):
        result = processor.classify("what is 1984 the novel about")
        assert result is None


class TestFallthrough:
    def test_general_question_falls_to_ai(self, processor):
        result = processor.classify("what is the capital of France?")
        assert result is None  # → AI

    def test_creative_request_falls_to_ai(self, processor):
        result = processor.classify("write me a poem about the ocean")
        assert result is None  # → AI

    def test_empty_string(self, processor):
        result = processor.classify("")
        assert result is None

    def test_greeting(self, processor):
        result = processor.classify("hello")
        assert result is not None and result.command == 'hello'

    def test_help(self, processor):
        result = processor.classify("what can you do")
        assert result is not None and result.command == 'help'

    def test_greeting_prefix_falls_to_ai(self, processor):
        result = processor.classify("hi, explain quantum physics")
        assert result is None

    def test_help_phrase_falls_to_ai(self, processor):
        result = processor.classify("help me brainstorm ideas")
        assert result is None

    def test_exit_in_sentence_falls_to_ai(self, processor):
        result = processor.classify("how do I exit vim")
        assert result is None
