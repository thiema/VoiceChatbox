from __future__ import annotations

import threading
import json
import os
import base64
import time
import shutil
import subprocess
import tempfile
from collections import deque
from typing import Optional, Callable, Deque, Tuple, List, Dict

from openai import OpenAI

from .audio_io import play_wav_bytes, start_waiting_tone, play_error_sound
from . import status_monitor as status

class ChatAssistant:
    """Send text to ChatGPT and play back the response with TTS."""

    def __init__(
        self,
        client: OpenAI,
        model_chat: str,
        model_tts: str,
        tts_voice: str,
        audio_output_device: str | int | None = None,
        announce_output: bool = True,
        on_tts_done: Optional[Callable[[str], None]] = None,
        system_prompt: str = "Du bist ein hilfreicher, knapper Sprachassistent.",
        echo_input_before_chat: bool = False,
        echo_input_local_tts: bool = True,
        announce_chat_request: bool = True,
        history_path: str | None = None,
        history_dir: str | None = None,
        history_max: int = 50,
        context_system_prompt: str | None = None,
        context_max_messages: int = 8,
    ) -> None:
        self.client = client
        self.model_chat = model_chat
        self.model_tts = model_tts
        self.tts_voice = tts_voice
        self.audio_output_device = audio_output_device
        self._announce_output = announce_output
        self._on_tts_done = on_tts_done
        self.system_prompt = system_prompt
        self.echo_input_before_chat = echo_input_before_chat
        self.echo_input_local_tts = echo_input_local_tts
        self.announce_chat_request = announce_chat_request
        self._on_request_failed: Optional[Callable[[str], None]] = None
        self._inflight = False
        self._lock = threading.Lock()
        self._local_tts_lock = threading.Lock()
        # Conversation memory for context mode ("ok google weiter"): the last
        # question/answer pairs, sent along when the context prompt is used.
        self.context_system_prompt = (context_system_prompt or "").strip() or None
        self._conversation: Deque[Dict[str, str]] = deque(maxlen=max(0, context_max_messages))
        self._history_path = history_path or "data/tts_history/index.json"
        self._history_dir = history_dir or os.path.dirname(self._history_path) or "data/tts_history"
        self._history_max = max(1, history_max)
        self._history: Deque[Tuple[str, str, bytes, str]] = deque()
        self._history_seq = 0
        self._load_history()

    def set_on_tts_done(self, callback: Optional[Callable[[str], None]]) -> None:
        """Callback(spoken_text), called after an answer has been played."""
        self._on_tts_done = callback

    def set_on_request_failed(self, callback: Optional[Callable[[str], None]]) -> None:
        """Callback(question), called when a ChatGPT request produced no answer."""
        self._on_request_failed = callback

    def handle_text(
        self,
        text: str,
        system_prompt_override: Optional[str] = None,
        use_context: Optional[bool] = None,
    ) -> None:
        """
        Send text to ChatGPT and speak the response (non-blocking).

        use_context=None infers context mode from the system prompt: the
        recognizers pass the context prompt after "ok google weiter".
        """
        text = (text or "").strip()
        if not text:
            return
        if use_context is None:
            use_context = bool(
                self.context_system_prompt
                and system_prompt_override
                and system_prompt_override.strip() == self.context_system_prompt
            )

        # Only one request at a time; a repeated question is fine once the
        # previous request has finished (successfully or not).
        with self._lock:
            if self._inflight:
                return
            self._inflight = True

        thread = threading.Thread(
            target=self._run, args=(text, system_prompt_override, use_context), daemon=True
        )
        thread.start()

    def speak(self, text: str, notify: bool = True) -> None:
        """Speak text via TTS without sending it to ChatGPT (non-blocking)."""
        text = (text or "").strip()
        if not text:
            return

        def _speak() -> None:
            try:
                self._tts_play(text, notify=notify)
            except Exception as e:
                print(f"TTS-Fehler: {e}")

        thread = threading.Thread(target=_speak, daemon=True)
        thread.start()

    def speak_blocking(self, text: str, notify: bool = True) -> bool:
        """Speak text via TTS and wait for completion. Returns success."""
        text = (text or "").strip()
        if not text:
            return False
        try:
            self._tts_play(text, notify=notify)
            return True
        except Exception as e:
            print(f"TTS-Fehler: {e}")
            return False

    def read_back_blocking(self, text: str) -> bool:
        """Read the question back (local TTS if available, else cloud) and
        wait until it has been played. Returns success."""
        text = (text or "").strip()
        if not text:
            return False
        try:
            self._echo_input(text)
            return True
        except Exception as e:
            print(f"Vorlese-Fehler: {e}")
            return False

    def _build_messages(self, text: str, system_prompt: str, use_context: bool) -> List[Dict[str, str]]:
        messages = [{"role": "system", "content": system_prompt}]
        if use_context:
            messages.extend(self._conversation)
        messages.append({"role": "user", "content": text})
        return messages

    def _remember_exchange(self, text: str, answer: str, use_context: bool) -> None:
        # A new (non-context) question starts a new conversation.
        if not use_context:
            self._conversation.clear()
        self._conversation.append({"role": "user", "content": text})
        self._conversation.append({"role": "assistant", "content": answer})

    def _run(self, text: str, system_prompt_override: Optional[str], use_context: bool = False) -> None:
        answered = False
        waiting = None
        try:
            if self.echo_input_before_chat:
                try:
                    self._echo_input(text)
                except Exception as e:
                    # The echo is a courtesy; never let it cancel the request.
                    print(f"Echo-Fehler: {e}")
            system_prompt = (system_prompt_override or self.system_prompt).strip() or self.system_prompt
            messages = self._build_messages(text, system_prompt, use_context)
            if self.announce_chat_request:
                mode = f"Kontext, {len(messages) - 2} Verlaufsnachrichten" if use_context else "neu"
                print(f"ChatGPT-Anfrage ({mode}): {text}")
            status.report("DENKE", text)
            # Repeating chime while the request and the speech synthesis run.
            waiting = start_waiting_tone(device=self.audio_output_device)
            chat = self.client.chat.completions.create(
                model=self.model_chat,
                messages=messages,
            )
            answer = (chat.choices[0].message.content or "").strip()
            if not answer:
                raise RuntimeError("leere Antwort erhalten")
            print(f"ChatGPT: {answer}")
            self._remember_exchange(text, answer, use_context)
            wav_bytes = self._tts_synthesize(answer)
            self._stop_waiting(waiting)
            self._append_history(text, answer, wav_bytes)
            self._save_history()
            answered = True
            status.report("SPRECHE", answer)
            self._play_wav_bytes(wav_bytes, spoken_text=answer)
        except Exception as e:
            self._stop_waiting(waiting)
            status.report("FEHLER", f"ChatGPT: {e}")
            play_error_sound(device=self.audio_output_device)
        finally:
            self._stop_waiting(waiting)
            with self._lock:
                self._inflight = False
            if not answered and self._on_request_failed:
                try:
                    self._on_request_failed(text)
                except Exception as e:
                    print(f"Callback-Fehler (request_failed): {e}")

    @staticmethod
    def _stop_waiting(waiting) -> None:
        if waiting is not None:
            waiting.stop()

    def _echo_input(self, text: str) -> None:
        """Repeat the recognized question; local TTS avoids a cloud round trip."""
        if self.echo_input_local_tts:
            wav_bytes = self._local_tts_synthesize(text)
            if wav_bytes:
                self._play_wav_bytes(wav_bytes, notify=False)
                return
        self._tts_play(text, notify=False)

    def _local_tts_synthesize(self, text: str) -> bytes | None:
        """Synthesize with pyttsx3 (espeak on the Pi). None if unavailable."""
        wav_path = None
        try:
            import pyttsx3  # type: ignore

            with self._local_tts_lock:
                fd, wav_path = tempfile.mkstemp(suffix=".wav")
                os.close(fd)
                engine = pyttsx3.init()
                engine.save_to_file(text, wav_path)
                engine.runAndWait()
            with open(wav_path, "rb") as f:
                data = f.read()
            return data or None
        except Exception as e:
            print(f"Lokale TTS nicht verfügbar ({e}), nutze Cloud-TTS.")
            return None
        finally:
            if wav_path:
                try:
                    os.remove(wav_path)
                except OSError:
                    pass

    def _tts_play(self, text: str, notify: bool = True) -> None:
        wav_bytes = self._tts_synthesize(text)
        self._play_wav_bytes(wav_bytes, notify=notify, spoken_text=text)

    def _tts_synthesize(self, text: str) -> bytes:
        speech = self.client.audio.speech.create(
            model=self.model_tts,
            voice=self.tts_voice,
            input=text,
            response_format="wav",
        )
        return speech.read()

    def _play_wav_bytes(self, wav_bytes: bytes, notify: bool = True, spoken_text: str = "") -> None:
        announce = self._announce_output
        self._announce_output = False
        play_wav_bytes(wav_bytes, device=self.audio_output_device, announce=announce)
        if notify and self._on_tts_done:
            try:
                self._on_tts_done(spoken_text)
            except Exception as e:
                print(f"Callback-Fehler (tts_done): {e}")

    def play_history(self, index: int) -> bool:
        """Play a previous answer by 1-based index (1 = most recent)."""
        if index <= 0:
            return False
        if not self._history:
            return False
        if index > len(self._history):
            return False
        question, answer, wav_bytes, _ = list(self._history)[-index]
        if question:
            print(f"Historie {index} (Frage): {question}")
        print(f"Historie {index} (Antwort): {answer}")
        self._play_wav_bytes(wav_bytes, spoken_text=answer)
        return True

    def _load_history(self) -> None:
        try:
            if not os.path.exists(self._history_path):
                print("Historie: 0 Aufnahmen vorhanden.")
                return
            with open(self._history_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, list):
                print("Historie: 0 Aufnahmen vorhanden.")
                return
            for item in data[-self._history_max:]:
                if not isinstance(item, dict):
                    continue
                text = (item.get("text") or "").strip()
                question = (item.get("question") or "").strip()
                ogg_rel = (item.get("ogg_path") or "").strip()
                if not text or not ogg_rel:
                    # Backward-compat: older JSON with base64 WAV
                    wav_b64 = (item.get("wav_b64") or "").strip()
                    if not text or not wav_b64:
                        continue
                    try:
                        wav_bytes = base64.b64decode(wav_b64.encode("ascii"))
                    except Exception:
                        continue
                    ogg_rel = self._write_ogg(wav_bytes)
                    if not ogg_rel:
                        continue
                    self._history.append((question, text, wav_bytes, ogg_rel))
                    continue
                ogg_path = os.path.join(self._history_dir, ogg_rel)
                wav_bytes = self._decode_ogg_to_wav(ogg_path)
                if not wav_bytes:
                    continue
                self._history.append((question, text, wav_bytes, ogg_rel))
            print(f"Historie: {len(self._history)} Aufnahme(n) vorhanden.")
        except Exception as e:
            print(f"Historie laden fehlgeschlagen: {e}")

    def _save_history(self) -> None:
        try:
            os.makedirs(os.path.dirname(self._history_path) or ".", exist_ok=True)
            os.makedirs(self._history_dir, exist_ok=True)
            data: List[Dict[str, str]] = []
            for question, text, wav_bytes, ogg_rel in list(self._history):
                data.append({
                    "question": question,
                    "text": text,
                    "ogg_path": ogg_rel,
                })
            with open(self._history_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            self._prune_history_files()
        except Exception as e:
            print(f"Historie speichern fehlgeschlagen: {e}")

    def _append_history(self, question: str, text: str, wav_bytes: bytes) -> None:
        ogg_rel = self._write_ogg(wav_bytes)
        if not ogg_rel:
            return
        if len(self._history) >= self._history_max:
            old = self._history.popleft()
            self._remove_history_file(old[3])
        self._history.append((question, text, wav_bytes, ogg_rel))

    def _write_ogg(self, wav_bytes: bytes) -> str:
        if not self._ffmpeg_available():
            print("Historie: ffmpeg fehlt, OGG kann nicht gespeichert werden.")
            return ""
        os.makedirs(self._history_dir, exist_ok=True)
        self._history_seq += 1
        filename = f"tts_{int(time.time())}_{self._history_seq}.ogg"
        ogg_path = os.path.join(self._history_dir, filename)
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-f",
                    "wav",
                    "-i",
                    "pipe:0",
                    "-c:a",
                    "libopus",
                    ogg_path,
                ],
                input=wav_bytes,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
        except Exception as e:
            print(f"Historie: OGG speichern fehlgeschlagen ({e})")
            return ""
        return filename

    def _decode_ogg_to_wav(self, ogg_path: str) -> bytes:
        if not self._ffmpeg_available():
            print("Historie: ffmpeg fehlt, OGG kann nicht geladen werden.")
            return b""
        try:
            proc = subprocess.run(
                [
                    "ffmpeg",
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-i",
                    ogg_path,
                    "-f",
                    "wav",
                    "pipe:1",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                check=True,
            )
            return proc.stdout
        except Exception as e:
            print(f"Historie: OGG laden fehlgeschlagen ({e})")
            return b""

    def _prune_history_files(self) -> None:
        try:
            keep = {entry[3] for entry in self._history if entry[3]}
            for name in os.listdir(self._history_dir):
                if not name.endswith(".ogg"):
                    continue
                if name.startswith("tts_") and name not in keep:
                    try:
                        os.remove(os.path.join(self._history_dir, name))
                    except OSError:
                        pass
        except Exception:
            pass

    def _remove_history_file(self, ogg_rel: str) -> None:
        if not ogg_rel:
            return
        try:
            os.remove(os.path.join(self._history_dir, ogg_rel))
        except OSError:
            pass

    @staticmethod
    def _ffmpeg_available() -> bool:
        return shutil.which("ffmpeg") is not None