"""
Hold a recognized question back before it goes to the AI service.

Two modes:
- "veto":    the question is read back; it is sent after a short window
             unless the user says "nein"/"stopp" (a confirm phrase sends at once).
- "confirm": the user is asked; only a confirm phrase ("ok"/"ja") sends it,
             silence or "nein" discards it.

Plain module (no audio imports) so the decision logic is unit-testable.
"""
from __future__ import annotations

from typing import Iterable, Optional, Tuple

from .voice_commands import normalize_command_text

MODES = ("off", "veto", "confirm")


def _phrases(items: Iterable[str]) -> tuple[str, ...]:
    out = []
    for p in items or ():
        norm = normalize_command_text(p)
        if norm and norm not in out:
            out.append(norm)
    return tuple(out)


class QuestionGate:
    def __init__(
        self,
        mode: str = "off",
        window_sec: float = 3.0,
        confirm_phrases: Iterable[str] = ("ok", "okay", "ja"),
        reject_phrases: Iterable[str] = ("nein", "stopp", "stop"),
        speech_grace_sec: float = 5.0,
    ) -> None:
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode
        self.window_sec = max(0.5, float(window_sec))
        self.confirm_phrases = _phrases(confirm_phrases)
        self.reject_phrases = _phrases(reject_phrases)
        # Veto mode: if the user is still speaking when the window ends, wait
        # for the utterance to finish (it may be "nein") - but not forever.
        self.speech_grace_sec = max(0.0, float(speech_grace_sec))
        self._text: Optional[str] = None
        self._prompt: Optional[str] = None
        self._deadline: Optional[float] = None

    @property
    def enabled(self) -> bool:
        return self.mode != "off"

    @property
    def active(self) -> bool:
        return self._text is not None

    @property
    def pending_text(self) -> Optional[str]:
        return self._text

    def arm(self, text: str, prompt: Optional[str], now: float) -> None:
        """Start the window; call this after the read-back has finished."""
        self._text = text
        self._prompt = prompt
        self._deadline = now + self.window_sec

    def take(self) -> Tuple[Optional[str], Optional[str]]:
        """Return (text, prompt) and clear the pending question."""
        result = (self._text, self._prompt)
        self._text = self._prompt = self._deadline = None
        return result

    def decide(self, utterance: str) -> Optional[str]:
        """'send', 'cancel' or None (utterance is not an answer to the gate)."""
        if not self.active:
            return None
        norm = normalize_command_text(utterance)
        if not norm:
            return None
        padded = f" {norm} "
        # A reject word anywhere counts ("nein danke", "stopp bitte").
        if any(f" {p} " in padded for p in self.reject_phrases):
            return "cancel"
        # Confirm only as the whole utterance, so "ok google ..." is no "ok".
        if norm in self.confirm_phrases:
            return "send"
        return None

    def on_tick(self, now: float, speech_active: bool) -> Optional[str]:
        """Action when time passes: 'send', 'cancel' or None (keep waiting)."""
        if not self.active or self._deadline is None or now < self._deadline:
            return None
        if self.mode == "confirm":
            return "cancel"
        if speech_active and now < self._deadline + self.speech_grace_sec:
            return None
        return "send"
