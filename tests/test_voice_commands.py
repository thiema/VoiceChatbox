import pytest

from src.voice_commands import WAKE_ALIASES, match_command

STOP = ("stopp", "stop")
CONTEXT = ("ok google weiter", "okay google weiter", "ok weiter", "okay weiter", "weiter")
WAKE = ("ok google", "okay google", "hey google", "start")


def cmd(text, fuzzy=False):
    return match_command(text, STOP, CONTEXT, WAKE, fuzzy=fuzzy, wake_aliases=WAKE_ALIASES)


@pytest.mark.parametrize("fuzzy", [False, True])
@pytest.mark.parametrize(
    "question",
    [
        "Wie wird das Wetter morgen",
        "Wann startet das Spiel heute",
        "Was ist ein Stoppschild",
        "Erzähl mir mehr über Google",
    ],
)
def test_questions_are_not_commands(question, fuzzy):
    assert cmd(question, fuzzy=fuzzy) is None


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Stopp", "stop"),
        ("stop!", "stop"),
        ("OK Google", "wake"),
        ("okgoogle", "wake"),
        ("ok google weiter", "wake_context"),
        ("Weiter", "wake_context"),
    ],
)
def test_exact_commands_while_listening(text, expected):
    assert cmd(text, fuzzy=False) == expected


def test_fuzzy_only_when_paused():
    assert cmd("ok googel", fuzzy=False) is None
    assert cmd("ok googel", fuzzy=True) == "wake"
    assert cmd("bitte vereinbar", fuzzy=False) is None
    assert cmd("bitte vereinbar", fuzzy=True) == "wake"


def test_wake_followed_by_question_is_not_a_command():
    # A command has to be the whole utterance.
    assert cmd("ok google wie spät ist es", fuzzy=True) is None
