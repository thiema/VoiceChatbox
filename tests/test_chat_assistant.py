import threading
from types import SimpleNamespace

from src.chat_assistant import ChatAssistant

CONTEXT_PROMPT = "Kontext erlaubt."


class FakeClient:
    def __init__(self, fail_times=0):
        self.requests = []
        self.fail_times = fail_times
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))
        self.audio = SimpleNamespace(speech=SimpleNamespace(create=lambda **k: SimpleNamespace(read=lambda: b"")))

    def _create(self, model, messages):
        self.requests.append(messages)
        if self.fail_times:
            self.fail_times -= 1
            raise ConnectionError("netz weg")
        answer = f"Antwort {len(self.requests)}"
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])


def make_assistant(tmp_path, client, **kw):
    a = ChatAssistant(
        client=client,
        model_chat="m",
        model_tts="t",
        tts_voice="v",
        history_path=str(tmp_path / "index.json"),
        context_system_prompt=CONTEXT_PROMPT,
        **kw,
    )
    a._write_ogg = lambda wav: ""  # no ffmpeg in tests
    return a


def ask(a, text, prompt=None):
    done = threading.Event()
    a.set_on_tts_done(lambda spoken: done.set())
    a.set_on_request_failed(lambda q: done.set())
    a.handle_text(text, system_prompt_override=prompt)
    assert done.wait(2)


def test_context_mode_sends_previous_exchange(tmp_path):
    client = FakeClient()
    a = make_assistant(tmp_path, client)
    ask(a, "Wer war Einstein?", prompt="Neue Frage.")
    ask(a, "Wann ist er geboren?", prompt=CONTEXT_PROMPT)
    msgs = client.requests[-1]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user"]
    assert msgs[1]["content"] == "Wer war Einstein?"


def test_new_question_starts_fresh(tmp_path):
    client = FakeClient()
    a = make_assistant(tmp_path, client)
    ask(a, "Wer war Einstein?", prompt="Neue Frage.")
    ask(a, "Wie spät ist es?", prompt="Neue Frage.")
    assert len(client.requests[-1]) == 2


def test_context_is_capped(tmp_path):
    client = FakeClient()
    a = make_assistant(tmp_path, client, context_max_messages=4)
    for i in range(5):
        ask(a, f"Frage {i}", prompt=CONTEXT_PROMPT)
    assert len(client.requests[-1]) == 1 + 4 + 1


def test_tts_done_receives_answer_text(tmp_path):
    a = make_assistant(tmp_path, FakeClient())
    spoken = []
    done = threading.Event()
    a.set_on_tts_done(lambda text: (spoken.append(text), done.set()))
    a.handle_text("Hallo du da")
    assert done.wait(2)
    assert spoken == ["Antwort 1"]


def test_same_question_retried_after_failure(tmp_path):
    client = FakeClient(fail_times=1)
    a = make_assistant(tmp_path, client)
    failed = []
    done = threading.Event()
    a.set_on_request_failed(lambda q: (failed.append(q), done.set()))
    a.handle_text("Wie wird das Wetter?")
    assert done.wait(2)
    assert failed == ["Wie wird das Wetter?"]
    ask(a, "Wie wird das Wetter?")
    assert len(client.requests) == 2


class FakeWaiting:
    def __init__(self):
        self.stopped = 0

    def stop(self):
        self.stopped += 1


def _patch_sounds(monkeypatch):
    import src.chat_assistant as ca

    events = []
    waiting = FakeWaiting()

    def start(device=None):
        events.append("warten")
        return waiting

    monkeypatch.setattr(ca, "start_waiting_tone", start)
    monkeypatch.setattr(ca, "play_error_sound", lambda device=None: events.append("fehler"))
    return events, waiting


def test_waiting_tone_runs_until_answer(tmp_path, monkeypatch):
    events, waiting = _patch_sounds(monkeypatch)
    a = make_assistant(tmp_path, FakeClient())
    ask(a, "Hallo du da")
    assert events == ["warten"]
    assert waiting.stopped >= 1


def test_error_sound_on_failed_request(tmp_path, monkeypatch):
    events, waiting = _patch_sounds(monkeypatch)
    a = make_assistant(tmp_path, FakeClient(fail_times=1))
    ask(a, "Wie wird das Wetter?")
    assert events == ["warten", "fehler"]
    assert waiting.stopped >= 1


def test_error_sound_on_empty_answer(tmp_path, monkeypatch):
    events, _ = _patch_sounds(monkeypatch)
    client = FakeClient()
    client.chat.completions.create = lambda model, messages: SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="  "))]
    )
    a = make_assistant(tmp_path, client)
    ask(a, "Hallo du da")
    assert events == ["warten", "fehler"]


def test_read_back_blocking_uses_echo_and_reports_failure(tmp_path):
    a = make_assistant(tmp_path, FakeClient())
    spoken = []
    a._echo_input = lambda text: spoken.append(text)
    assert a.read_back_blocking(" Wie wird das Wetter? ")
    assert spoken == ["Wie wird das Wetter?"]

    def broken(text):
        raise ConnectionError("netz weg")

    a._echo_input = broken
    assert not a.read_back_blocking("Hallo")
    assert not a.read_back_blocking("  ")
