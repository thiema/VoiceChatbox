"""Important runtime states for humans: console/journal, status log file and OLED.

The status log (STATUS_LOG_PATH, default data/status.log) is what the desktop
monitor window (scripts/chatbox-monitor.sh) follows. The OLED shows the
current state as title plus the latest detail text (e.g. the Pironman OLED).
"""
from __future__ import annotations

import os
import threading
import time
from typing import Optional

_MAX_LOG_BYTES = 256 * 1024

_lock = threading.Lock()
_oled = None
_state = ""
_log_path: Optional[str] = None
_last_oled: tuple[str, str] | None = None


def configure(oled=None, log_path: Optional[str] = None) -> None:
    """Register the OLED (optional) and the status log file."""
    global _oled, _log_path
    _oled = oled if (oled is not None and getattr(oled, "device", None)) else None
    _log_path = log_path if log_path is not None else os.getenv("STATUS_LOG_PATH", "data/status.log")
    if _log_path:
        try:
            os.makedirs(os.path.dirname(_log_path) or ".", exist_ok=True)
        except OSError:
            _log_path = None


def report(state: str, detail: str = "") -> None:
    """Log a state change (console + status file) and show it on the OLED."""
    global _state
    state = (state or "").strip().upper()
    detail = " ".join((detail or "").split())
    line = f"[{time.strftime('%H:%M:%S')}] {state:<10} {detail}".rstrip()
    with _lock:
        _state = state
        print(line, flush=True)
        _append_log(line)
    _draw(state, detail)


def show_text(text: str) -> None:
    """Update only the OLED detail line (e.g. live partials); not logged."""
    _draw(_state or "", " ".join((text or "").split()))


def _append_log(line: str) -> None:
    if not _log_path:
        return
    try:
        if os.path.exists(_log_path) and os.path.getsize(_log_path) > _MAX_LOG_BYTES:
            os.replace(_log_path, _log_path + ".1")
        with open(_log_path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _draw(state: str, detail: str) -> None:
    global _last_oled
    if _oled is None:
        return
    key = (state, detail)
    # I2C drawing is not thread-safe; recognizer and chat thread both report.
    with _lock:
        if key == _last_oled:
            return
        _last_oled = key
        try:
            _oled.show_status(state, detail)
        except Exception as e:
            print(f"OLED-Fehler: {e}", flush=True)
