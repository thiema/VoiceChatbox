"""Voice command matching shared by all live recognizers."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Iterable

# Common Vosk mishearings of wake phrases ("bereit machen" etc.); fuzzy-only.
WAKE_ALIASES = (
    "bereitmachen",
    "bitte bereitmachen",
    "eismacher",
    "bitte eismacher",
    "reizbar",
    "überreicht machen",
    "ueberreicht machen",
    "vereinbar",
    "bitte vereinbar",
)


def normalize_command_text(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[^a-z0-9äöüß ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def phrase_matches(norm_text: str, phrase: str, fuzzy: bool = False, threshold: float = 0.74) -> bool:
    """
    True if the whole utterance is the phrase.

    A command must make up the entire utterance, so "Wann startet das Spiel"
    never triggers "start". With fuzzy=True, small recognition errors are
    tolerated, but still compared against the whole utterance.
    """
    phrase = normalize_command_text(phrase)
    if not phrase or not norm_text:
        return False
    if norm_text == phrase:
        return True
    compact_text = norm_text.replace(" ", "")
    compact_phrase = phrase.replace(" ", "")
    if compact_text == compact_phrase:
        return True
    if not fuzzy:
        return False
    # A longer utterance is a sentence, not a misheard command.
    if len(norm_text.split()) > len(phrase.split()) + 1:
        return False
    if SequenceMatcher(None, norm_text, phrase).ratio() >= threshold:
        return True
    return SequenceMatcher(None, compact_text, compact_phrase).ratio() >= 0.82


def match_command(
    text: str,
    stop_phrases: Iterable[str],
    context_phrases: Iterable[str],
    wake_phrases: Iterable[str],
    fuzzy: bool = False,
    wake_aliases: Iterable[str] = (),
) -> str | None:
    """
    Return "stop", "wake_context", "wake" or None.

    Recognizers pass fuzzy=True only while paused: then every utterance is a
    command candidate anyway. While listening, only exact commands count, so
    normal questions reach the chat.
    """
    norm = normalize_command_text(text)
    if not norm:
        return None
    if any(phrase_matches(norm, p, fuzzy) for p in stop_phrases):
        return "stop"
    if any(phrase_matches(norm, p, fuzzy) for p in context_phrases):
        return "wake_context"
    if any(phrase_matches(norm, p, fuzzy) for p in wake_phrases):
        return "wake"
    if fuzzy and any(phrase_matches(norm, p, True, threshold=0.70) for p in wake_aliases):
        return "wake"
    return None
