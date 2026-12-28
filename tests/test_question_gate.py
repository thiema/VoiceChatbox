import pytest

from src.question_gate import QuestionGate


def veto(**kw):
    return QuestionGate("veto", 3.0, ("ok", "ja"), ("nein", "stopp", "stop", "abbrechen"), **kw)


def test_inactive_until_armed():
    g = veto()
    assert g.enabled and not g.active
    assert g.decide("nein") is None
    assert g.on_tick(100.0, False) is None


@pytest.mark.parametrize("utterance", ["Nein", "nein danke", "Stopp!", "stop", "bitte abbrechen"])
def test_reject_words_cancel(utterance):
    g = veto()
    g.arm("Wie wird das Wetter?", None, now=0.0)
    assert g.decide(utterance) == "cancel"


def test_confirm_only_as_whole_utterance():
    g = veto()
    g.arm("Frage", None, now=0.0)
    assert g.decide("ja") == "send"
    assert g.decide("ok google wie spät ist es") is None
    assert g.decide("das ist gut") is None


def test_veto_sends_after_window():
    g = veto()
    g.arm("Frage", "prompt", now=10.0)
    assert g.on_tick(12.9, False) is None
    assert g.on_tick(13.0, False) == "send"
    assert g.take() == ("Frage", "prompt")
    assert not g.active


def test_veto_waits_for_running_utterance_but_not_forever():
    g = veto(speech_grace_sec=5.0)
    g.arm("Frage", None, now=0.0)
    assert g.on_tick(3.5, speech_active=True) is None  # maybe it's "nein"
    assert g.on_tick(8.0, speech_active=True) == "send"


def test_confirm_mode_discards_on_timeout():
    g = QuestionGate("confirm", 6.0, ("ok",), ("nein",))
    g.arm("Frage", None, now=0.0)
    assert g.on_tick(6.0, speech_active=True) == "cancel"


def test_off_mode():
    g = QuestionGate("off")
    assert not g.enabled
    with pytest.raises(ValueError):
        QuestionGate("vielleicht")
