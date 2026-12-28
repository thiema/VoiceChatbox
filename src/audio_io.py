from __future__ import annotations
import io
import os
import sys
import time
import threading
import wave
import re
import subprocess
import shutil
import numpy as np
import sounddevice as sd
from scipy.signal import resample_poly

_playback_active = threading.Event()
_volume_lock = threading.Lock()
_idle_muted = False

def _status_sound_enabled() -> bool:
    return os.getenv("STATUS_SOUND_ENABLED", "true").strip().lower() in ("1", "true", "yes", "y", "on")

def is_playback_active() -> bool:
    return _playback_active.is_set()

def wait_for_playback_end(poll_interval: float = 0.05) -> None:
    """Block until playback is finished."""
    while _playback_active.is_set():
        time.sleep(poll_interval)

def stop_playback() -> None:
    """Stop any ongoing playback immediately."""
    try:
        sd.stop()
    except Exception:
        pass
    _playback_active.clear()
    _mute_output_when_idle(True)

def _mute_output_when_idle(enabled: bool) -> None:
    """Mute/unmute system output when idle to avoid noise."""
    if os.getenv("MUTE_OUTPUT_WHEN_IDLE", "false").strip().lower() not in ("1", "true", "yes", "y", "on"):
        return
    if not _amixer_available():
        return
    global _idle_muted
    with _volume_lock:
        if enabled:
            if _idle_muted:
                return
            if _set_system_volume_percent(0):
                _idle_muted = True
        else:
            if not _idle_muted:
                return
            target = _get_output_volume_percent()
            if _set_system_volume_percent(target):
                _idle_muted = False

def _get_output_volume_percent() -> int:
    try:
        return int(float(os.getenv("OUTPUT_VOLUME_PERCENT", "60")))
    except ValueError:
        return 60

def _amixer_available() -> bool:
    return shutil.which("amixer") is not None

def _set_system_volume_percent(percent: int) -> bool:
    control = os.getenv("OUTPUT_VOLUME_CONTROL", "Master").strip() or "Master"
    percent = max(0, min(int(percent), 100))
    try:
        subprocess.run(
            ["amixer", "set", control, f"{percent}%"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        return True
    except Exception:
        return False

def _get_input_devices() -> list[tuple[int, dict]]:
    """Return list of (device_id, device_info) for input-capable devices."""
    try:
        devices = sd.query_devices()
        return [
            (i, d)
            for i, d in enumerate(devices)
            if d.get("max_input_channels", 0) > 0
        ]
    except Exception:
        return []

def _get_output_devices() -> list[tuple[int, dict]]:
    """Return list of (device_id, device_info) for output-capable devices."""
    try:
        devices = sd.query_devices()
        return [
            (i, d)
            for i, d in enumerate(devices)
            if d.get("max_output_channels", 0) > 0
        ]
    except Exception:
        return []

def _resolve_device_id(device_spec: str | int | None) -> int | None:
    """Resolve device specification (name or ID) to device ID.

    Supports:
    - int or numeric string (device ID)
    - partial name match
    - composite match using "token1|token2" (all tokens must match)
    - key-value match like "card=...;device=..." or "card=... , device=..."
    """
    if device_spec is None:
        return None
    
    # If it's already an integer, return it
    if isinstance(device_spec, int):
        return device_spec
    
    # Try to parse as integer
    try:
        return int(device_spec)
    except ValueError:
        pass
    
    spec = str(device_spec).strip()
    tokens: list[str] = []
    
    # Parse key-value spec: card=...;device=...
    if "card=" in spec.lower() or "device=" in spec.lower():
        parts = re.split(r"[;,]", spec)
        kv = {}
        for part in parts:
            if "=" in part:
                k, v = part.split("=", 1)
                kv[k.strip().lower()] = v.strip()
        card = kv.get("card")
        device = kv.get("device")
        if card:
            tokens.append(card)
        if device:
            tokens.append(device)
        # If numeric card/device are provided, add hw:card,device token
        if card and device and card.isdigit() and device.isdigit():
            tokens.append(f"hw:{card},{device}")
    elif "|" in spec:
        tokens = [t.strip() for t in spec.split("|") if t.strip()]
    else:
        tokens = [spec]
    
    # Search by name (case-insensitive partial match for all tokens)
    devices = sd.query_devices()
    tokens_lower = [t.lower() for t in tokens if t]
    for i, device in enumerate(devices):
        name = device.get('name', '').lower()
        if all(token in name for token in tokens_lower):
            return i
    # Second pass ignoring punctuation, so ALSA card ids from `aplay -l`
    # ("vc4hdmi0", "sndrpihifiberry") match PortAudio names ("vc4-hdmi-0: ...").
    def _compact(text: str) -> str:
        return re.sub(r"[^a-z0-9]+", "", text.lower())

    tokens_compact = [_compact(t) for t in tokens_lower if _compact(t)]
    if tokens_compact:
        for i, device in enumerate(devices):
            name = _compact(device.get('name', ''))
            if all(token in name for token in tokens_compact):
                return i
    
    # Not found, return None (caller may fallback)
    return None

def _print_input_devices() -> None:
    """Print available input devices for troubleshooting."""
    input_devices = _get_input_devices()
    if not input_devices:
        return
    print("Verfügbare Input-Geräte:", file=sys.stderr)
    for i, d in input_devices:
        print(f"  {i}: {d['name']} (in={d['max_input_channels']})", file=sys.stderr)

def _print_output_devices() -> None:
    """Print available output devices for troubleshooting."""
    output_devices = _get_output_devices()
    if not output_devices:
        return
    print("Verfügbare Output-Geräte:", file=sys.stderr)
    for i, d in output_devices:
        print(f"  {i}: {d['name']} (out={d['max_output_channels']})", file=sys.stderr)

def select_input_device(device_spec: str | int | None, announce: bool = True) -> int | None:
    """Select input device; optionally announce list and selection.

    Falls back to first available input device if spec not found.
    """
    if announce:
        _print_input_devices()
    device_id = _resolve_device_id(device_spec)
    if device_id is None and device_spec:
        retry_sec = float(os.getenv("INPUT_DEVICE_RETRY_SEC", "5.0"))
        retry_interval = float(os.getenv("INPUT_DEVICE_RETRY_INTERVAL", "0.5"))
        if retry_sec > 0 and retry_interval > 0:
            deadline = time.time() + retry_sec
            while time.time() < deadline and device_id is None:
                time.sleep(retry_interval)
                device_id = _resolve_device_id(device_spec)
    if device_id is None:
        input_devices = _get_input_devices()
        if input_devices:
            fallback_id, _ = input_devices[0]
            if announce and device_spec:
                print(
                    f"⚠️  Eingabegerät '{device_spec}' nicht gefunden. "
                    f"Fallback auf erstes verfügbares Gerät (ID: {fallback_id}).",
                    file=sys.stderr
                )
            play_error_tone(device=None)
            device_id = fallback_id
        elif announce:
            print("❌ Kein Eingabegerät gefunden.", file=sys.stderr)
            play_error_tone(device=None)
    if announce and device_id is not None:
        try:
            dev_info = sd.query_devices(device_id)
            print(f"Verwendetes Input-Gerät: {dev_info['name']} (ID: {device_id})", file=sys.stderr)
        except Exception:
            pass
    return device_id

# Fallback order. A sound card addressed directly (e.g. the HifiBerry DAC) comes
# first: "default"/"pulse"/"pipewire" route through the desktop sound server,
# which a systemd service often cannot reach after boot (ALSA "AlsaOpen" fails
# even though the format check passed). HDMI comes last.
_SOUND_SERVER_OUTPUTS = ("plughw", "sysdefault", "default", "pulse", "pipewire")
_output_selection_cache: dict[str, int] = {}
# device_id -> time of the last failed open; such devices are avoided for a while
_output_failures: dict[int, float] = {}
_OUTPUT_FAILURE_HOLD_SEC = 60.0


def _output_rank(name: str) -> int:
    name = name.lower()
    if "hdmi" in name:
        return len(_SOUND_SERVER_OUTPUTS) + 1
    for pos, prefix in enumerate(_SOUND_SERVER_OUTPUTS):
        if name.startswith(prefix):
            return pos + 1
    return 0  # a real sound card


def _recently_failed(device_id: int | None) -> bool:
    ts = _output_failures.get(device_id) if device_id is not None else None
    return ts is not None and (time.time() - ts) < _OUTPUT_FAILURE_HOLD_SEC


def mark_output_failed(device_id: int | None) -> None:
    """Remember that opening this output failed; the next playback picks another."""
    if device_id is not None:
        _output_failures[device_id] = time.time()
    forget_output_selection()


def _output_device_usable(device_id: int) -> bool:
    """True if PortAudio can open the device with any supported format.

    Raw HDMI devices on the Pi (vc4-hdmi, hw:X,Y) only take IEC958 frames and
    fail here; so do devices that are busy or gone.
    """
    try:
        info = sd.query_devices(device_id)
    except Exception:
        return False
    max_ch = int(info.get("max_output_channels", 0) or 0)
    if max_ch <= 0:
        return False
    channels = 2 if max_ch >= 2 else 1
    default_sr = int(info.get("default_samplerate") or 48000)
    for sr in dict.fromkeys((default_sr, 48000, 44100)):
        for dtype in _OUTPUT_DTYPES:
            try:
                sd.check_output_settings(device=device_id, samplerate=sr, channels=channels, dtype=dtype)
                return True
            except sd.PortAudioError:
                continue
    return False


def _usable_output_fallback(exclude: int | None = None) -> int | None:
    """First usable output: sound cards, then sound-server devices, HDMI last.
    Devices that failed to open recently are skipped."""
    devices = [
        (i, d) for i, d in _get_output_devices()
        if i != exclude and not _recently_failed(i)
    ]
    for device_id, _ in sorted(devices, key=lambda item: _output_rank(str(item[1].get("name", "")))):
        if _output_device_usable(device_id):
            return device_id
    return None


def forget_output_selection() -> None:
    """Drop cached device choices (e.g. after a playback error or hot-plug)."""
    _output_selection_cache.clear()


def select_output_device(device_spec: str | int | None, announce: bool = True) -> int | None:
    """Select output device; optionally announce list and selection.

    Falls back to the first *usable* output device if the spec is not found
    or cannot be opened with any sample format. The choice is cached per
    spec, so the (noisy) ALSA format probing runs only once.
    """
    cache_key = repr(device_spec)
    if cache_key in _output_selection_cache:
        return _output_selection_cache[cache_key]
    if announce:
        _print_output_devices()
    device_id = _resolve_device_id(device_spec)
    if device_id is None and device_spec:
        retry_sec = float(os.getenv("OUTPUT_DEVICE_RETRY_SEC", "5.0"))
        retry_interval = float(os.getenv("OUTPUT_DEVICE_RETRY_INTERVAL", "0.5"))
        if retry_sec > 0 and retry_interval > 0:
            deadline = time.time() + retry_sec
            while time.time() < deadline and device_id is None:
                time.sleep(retry_interval)
                device_id = _resolve_device_id(device_spec)
    reason = None
    if device_id is None:
        reason = "nicht gefunden" if device_spec else None
    elif _recently_failed(device_id):
        reason = "ließ sich eben nicht öffnen"
    elif not _output_device_usable(device_id):
        reason = "kein unterstütztes Sample-Format (z. B. HDMI-Rohgerät hw:X,Y)"
    if reason is not None or device_id is None:
        rejected = device_id
        device_id = _usable_output_fallback(exclude=rejected)
        if device_id is not None:
            try:
                fb_name = sd.query_devices(device_id).get("name", "?")
            except Exception:
                fb_name = "?"
            if reason:
                print(
                    f"⚠️  Ausgabegerät '{device_spec}' {reason}. "
                    f"Nutze stattdessen '{fb_name}' (ID: {device_id}). "
                    f"AUDIO_OUTPUT_DEVICE in .env anpassen.",
                    file=sys.stderr,
                )
        else:
            print(
                f"❌ Kein nutzbares Ausgabegerät gefunden (gesucht: '{device_spec}'). "
                "Geräte anzeigen: python -m src.audio_test --list",
                file=sys.stderr,
            )
    if announce and device_id is not None:
        try:
            dev_info = sd.query_devices(device_id)
            print(f"Verwendetes Output-Gerät: {dev_info['name']} (ID: {device_id})", file=sys.stderr)
        except Exception:
            pass
    if device_id is not None and reason != "ließ sich eben nicht öffnen":
        # (after an open failure the configured device is retried later)
        _output_selection_cache[cache_key] = device_id
    return device_id


_OUTPUT_DTYPES = ("int16", "int32", "float32")


def _pick_output_format(
    device_id: int | None,
    samplerate: int,
    channels: int,
    dev_info: dict | None = None,
) -> tuple[int, str]:
    """Return (samplerate, dtype) the output device accepts; prefers the source rate and int16."""
    default_sr = int((dev_info or {}).get("default_samplerate") or 48000)
    rates: list[int] = []
    for sr in (samplerate, default_sr, 48000, 44100):
        if sr and sr not in rates:
            rates.append(sr)
    for sr in rates:
        for dtype in _OUTPUT_DTYPES:
            try:
                sd.check_output_settings(device=device_id, samplerate=sr, channels=channels, dtype=dtype)
                return sr, dtype
            except sd.PortAudioError:
                continue
    # Nothing confirmed; let OutputStream report the real error.
    return default_sr, "int16"


def _convert_int16(audio: np.ndarray, dtype: str) -> np.ndarray:
    if dtype == "int16":
        return audio
    if dtype == "int32":
        return audio.astype(np.int32) << 16
    return audio.astype(np.float32) / 32768.0


def play_wav_bytes(wav_bytes: bytes, device: str | int | None = None, announce: bool = True) -> None:
    """Play WAV audio bytes; if the output cannot be opened, retry once on the
    next usable device (e.g. sound server not reachable after boot)."""
    if not wav_bytes:
        return
    try:
        _play_wav_bytes_once(wav_bytes, device, announce)
    except sd.PortAudioError as e:
        print(f"⚠️  Ausgabe fehlgeschlagen ({e}) – versuche anderes Gerät", file=sys.stderr)
        _play_wav_bytes_once(wav_bytes, device, announce)


def _play_wav_bytes_once(wav_bytes: bytes, device: str | int | None, announce: bool) -> None:
    _mute_output_when_idle(False)
    device_id = select_output_device(device, announce=announce)
    with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
        channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        samplerate = wf.getframerate()
        frames = wf.readframes(wf.getnframes())

    if sampwidth != 2:
        raise ValueError(f"Unsupported sample width: {sampwidth * 8} bits")

    audio = np.frombuffer(frames, dtype=np.int16)
    if channels > 1:
        audio = audio.reshape(-1, channels)

    dev_info = None
    try:
        if device_id is not None:
            dev_info = sd.query_devices(device_id)
    except Exception:
        dev_info = None

    target_channels = channels
    if dev_info and channels == 1 and dev_info.get("max_output_channels", 0) >= 2:
        target_channels = 2

    # Some devices (e.g. I2S DACs addressed as hw:) reject int16 or the
    # TTS sample rate; pick a supported rate/format and convert.
    target_sr, out_dtype = _pick_output_format(device_id, samplerate, target_channels, dev_info)

    if target_sr != samplerate and audio.size > 0:
        # Resample using polyphase filtering for quality.
        audio = np.clip(resample_poly(audio, target_sr, samplerate, axis=0), -32768, 32767).astype(np.int16)

    if target_channels == 2 and channels == 1 and audio.size > 0:
        audio = np.column_stack([audio, audio])

    if audio.size == 0:
        return

    # Optional tail padding to avoid truncating the last syllable.
    try:
        tail_ms = float(os.getenv("OUTPUT_TAIL_PAD_MS", "50"))
    except ValueError:
        tail_ms = 50.0
    if tail_ms > 0 and target_sr > 0:
        pad_frames = int(target_sr * (tail_ms / 1000.0))
        if pad_frames > 0:
            if audio.ndim == 1:
                audio = np.concatenate([audio, np.zeros(pad_frames, dtype=np.int16)])
            else:
                audio = np.concatenate([audio, np.zeros((pad_frames, audio.shape[1]), dtype=np.int16)], axis=0)

    audio = _convert_int16(audio, out_dtype)

    # Use a dedicated OutputStream to avoid PortAudio crashes on stop/play.
    try:
        stream = sd.OutputStream(
            device=device_id,
            samplerate=target_sr,
            channels=target_channels,
            dtype=out_dtype,
        )
    except sd.PortAudioError:
        mark_output_failed(device_id)  # next attempt picks another device
        raise
    _playback_active.set()
    try:
        try:
            stream.start()
        except sd.PortAudioError:
            mark_output_failed(device_id)
            raise
        stream.write(audio)
    finally:
        _playback_active.clear()
        stream.stop()
        stream.close()
        _mute_output_when_idle(True)

def record_audio_chunk(
    frames_to_record: int,
    samplerate: int,
    device_id: int | None = None,
    channels: int = 1,
    dtype: str = "int16",
) -> np.ndarray:
    """Record audio with fallback sample rate and resample to target if needed."""
    target_sr = samplerate
    actual_sr = target_sr
    try:
        sd.check_input_settings(
            device=device_id,
            samplerate=target_sr,
            channels=channels,
            dtype=dtype,
        )
    except sd.PortAudioError:
        dev_info = None
        try:
            if device_id is not None:
                dev_info = sd.query_devices(device_id, "input")
        except Exception:
            dev_info = None
        candidates = []
        default_sr = int((dev_info or {}).get("default_samplerate") or 48000)
        for sr in (default_sr, 48000, 44100, 16000):
            if sr not in candidates:
                candidates.append(sr)
        for sr in candidates:
            try:
                sd.check_input_settings(
                    device=device_id,
                    samplerate=sr,
                    channels=channels,
                    dtype=dtype,
                )
                actual_sr = sr
                break
            except sd.PortAudioError:
                continue
    recording = sd.rec(
        frames_to_record if actual_sr == target_sr else int(actual_sr * (frames_to_record / target_sr)),
        samplerate=actual_sr,
        channels=channels,
        dtype=dtype,
        device=device_id,
    )
    sd.wait()
    # Convert to mono if needed.
    if len(recording.shape) > 1:
        recording = recording[:, 0]
    if actual_sr != target_sr and recording.size > 0:
        recording = resample_poly(recording, target_sr, actual_sr).astype(np.int16)
    return recording

def _tone_wav_bytes(
    frequency: float = 880.0,
    duration_sec: float = 0.08,
    samplerate: int = 48000,
    volume: float = 0.2,
) -> bytes:
    """Generate a short sine beep as WAV bytes."""
    t = np.linspace(0, duration_sec, int(samplerate * duration_sec), endpoint=False)
    wave_data = np.sin(2 * np.pi * frequency * t) * volume
    # Apply short fade-in/out to avoid clicks
    fade_len = max(1, int(0.005 * samplerate))
    fade = np.linspace(0, 1, fade_len)
    wave_data[:fade_len] *= fade
    wave_data[-fade_len:] *= fade[::-1]
    audio = (wave_data * 32767.0).astype(np.int16)

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()

def play_beep_sequence(
    count: int = 2,
    gap_sec: float = 0.06,
    frequency: float = 880.0,
    duration_sec: float = 0.08,
    volume: float = 0.2,
    device: str | int | None = None,
    announce: bool = False,
) -> None:
    """Play a short double-beep sequence."""
    if count <= 0:
        return
    beep = _tone_wav_bytes(
        frequency=frequency,
        duration_sec=duration_sec,
        volume=volume,
    )
    for i in range(count):
        try:
            play_wav_bytes(beep, device=device, announce=announce)
        except Exception as e:
            print(f"Beep-Fehler: {e}", file=sys.stderr)
            break
        if i < count - 1:
            time.sleep(gap_sec)

def play_hangup_tone(device: str | int | None = None, announce: bool = False) -> None:
    """Play a short descending tone (MS Teams-like hangup)."""
    play_beep_sequence(
        count=1,
        gap_sec=0.0,
        frequency=740.0,
        duration_sec=0.08,
        volume=0.18,
        device=device,
        announce=announce,
    )
    time.sleep(0.04)
    play_beep_sequence(
        count=1,
        gap_sec=0.0,
        frequency=520.0,
        duration_sec=0.1,
        volume=0.18,
        device=device,
        announce=announce,
    )

def play_status_listening(device: str | int | None = None) -> None:
    """Acoustic cue: recognition running."""
    if not _status_sound_enabled():
        return
    play_beep_sequence(count=3, gap_sec=0.05, frequency=980.0, duration_sec=0.06, volume=0.18, device=device, announce=False)

def play_status_waiting(device: str | int | None = None) -> None:
    """Acoustic cue: waiting for OpenAI response."""
    if not _status_sound_enabled():
        return
    play_beep_sequence(count=1, gap_sec=0.0, frequency=720.0, duration_sec=0.12, volume=0.18, device=device, announce=False)

def _notes_wav_bytes(
    notes: list[tuple[float, float, float]],
    harmonics: tuple[tuple[int, float], ...] = (),
    decay_sec: float | None = None,
    volume: float = 0.15,
    samplerate: int = 48000,
) -> bytes:
    """
    Render a short note sequence as mono WAV bytes.

    notes: (frequency_hz, start_sec, duration_sec); notes may overlap.
    harmonics: (multiple, relative_amplitude) added to each note for timbre.
    decay_sec: exponential decay (bell/marimba-like); None = sustained note.
    """
    total = max(start + dur for _, start, dur in notes)
    out = np.zeros(int(samplerate * total) + 1, dtype=np.float64)
    fade_len = max(1, int(0.006 * samplerate))
    for freq, start, dur in notes:
        n = int(samplerate * dur)
        t = np.arange(n) / samplerate
        tone = np.sin(2 * np.pi * freq * t)
        for mult, amp in harmonics:
            tone += amp * np.sin(2 * np.pi * freq * mult * t)
        env = np.exp(-t / decay_sec) if decay_sec else np.ones(n)
        env[:fade_len] *= np.linspace(0, 1, fade_len)
        env[-fade_len:] *= np.linspace(1, 0, fade_len)
        offset = int(samplerate * start)
        out[offset:offset + n] += tone * env
    peak = float(np.max(np.abs(out))) or 1.0
    audio = (out / peak * volume * 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()


def waiting_chime_wav_bytes() -> bytes:
    """Soft rising two-note chime (E5 -> A5) with a bell-like decay."""
    return _notes_wav_bytes(
        [(659.25, 0.0, 0.45), (880.0, 0.16, 0.55)],
        harmonics=((2, 0.2), (3, 0.05)),
        decay_sec=0.18,
        volume=0.14,
    )


def error_sound_wav_bytes() -> bytes:
    """Clearly different from the chime: low, buzzy, descending (G4 -> C4)."""
    return _notes_wav_bytes(
        [(392.0, 0.0, 0.18), (261.63, 0.22, 0.32)],
        harmonics=((3, 0.35), (5, 0.18), (7, 0.08)),
        decay_sec=None,
        volume=0.22,
    )


def _waiting_interval_sec() -> float:
    try:
        return max(0.3, float(os.getenv("WAITING_TONE_INTERVAL_SEC", "2.0")))
    except ValueError:
        return 2.0


class WaitingTone:
    """Repeat a pleasant chime in a background thread until stop() is called."""

    def __init__(
        self,
        device: str | int | None = None,
        interval_sec: float | None = None,
        play_fn=None,
    ) -> None:
        self._device = device
        self._interval = _waiting_interval_sec() if interval_sec is None else interval_sec
        self._play = play_fn or play_wav_bytes
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.played = 0

    def start(self) -> "WaitingTone":
        if self._thread is None:
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
        return self

    def _loop(self) -> None:
        chime = waiting_chime_wav_bytes()
        while not self._stop.is_set():
            try:
                self._play(chime, device=self._device, announce=False)
                self.played += 1
            except Exception as e:
                print(f"Warteton-Fehler: {e}", file=sys.stderr)
                return
            if self._stop.wait(self._interval):
                return

    def stop(self) -> None:
        """Stop repeating; waits for a chime in progress (<1 s) so the
        following playback does not open a second output stream."""
        self._stop.set()
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)


def start_waiting_tone(device: str | int | None = None) -> WaitingTone | None:
    """Acoustic cue while a request to the AI service is running."""
    if not _status_sound_enabled():
        return None
    return WaitingTone(device=device).start()


def play_error_sound(device: str | int | None = None) -> None:
    """Acoustic cue: the AI request (or its answer) failed."""
    if not _status_sound_enabled():
        return
    try:
        play_wav_bytes(error_sound_wav_bytes(), device=device, announce=False)
    except Exception as e:
        print(f"Fehlerton-Fehler: {e}", file=sys.stderr)


def play_error_tone(device: str | int | None = None) -> None:
    """Acoustic cue: error."""
    if not _status_sound_enabled():
        return
    play_beep_sequence(count=2, gap_sec=0.07, frequency=320.0, duration_sec=0.08, volume=0.2, device=device, announce=False)

def record_while_pressed(is_pressed_fn, samplerate: int = 16000, device: str | int | None = None) -> bytes:
    """
    Record mono audio until is_pressed_fn() becomes False. Returns WAV bytes.
    
    Args:
        is_pressed_fn: Function that returns True while recording should continue
        samplerate: Sample rate in Hz (default: 16000)
        device: Audio input device (ID, name, or None for default)
    """
    channels = 1
    dtype = "int16"
    frames = []
    
    # Warte, falls gerade Ausgabe läuft
    wait_for_playback_end()

    # Liste Geräte und zeige gewähltes Device
    device_id = select_input_device(device, announce=True)
    
    # Verwende InputStream mit Callback statt sd.rec() um Konflikte zu vermeiden
    def callback(indata, frames_count, time_info, status):
        if status:
            print(f"Audio-Status: {status}", file=sys.stderr)
        frames.append(indata.copy())
    
    def _open_stream(selected_device: int | None):
        return sd.InputStream(
            device=selected_device,
            samplerate=samplerate,
            channels=channels,
            dtype=dtype,
            callback=callback,
            blocksize=int(samplerate * 0.1)  # 0.1 Sekunden Blöcke
        )
    
    stream = None
    try:
        try:
            stream = _open_stream(device_id)
            stream.start()
        except sd.PortAudioError as e:
            print(f"Audio-Fehler beim Öffnen InputStream (device={device_id}): {e}", file=sys.stderr)
            if device_id is not None:
                # Fallback auf Standardgerät
                print("Versuche Standardgerät...", file=sys.stderr)
                time.sleep(0.1)
                stream = _open_stream(None)
                stream.start()
            else:
                _print_input_devices()
                raise
        
        # Warte während Taster gedrückt ist
        while is_pressed_fn():
            sd.sleep(100)  # 100ms Pause
        
        # Kurze Pause um letzten Block zu erfassen
        sd.sleep(100)
        
    except sd.PortAudioError:
        _print_input_devices()
        raise
    finally:
        if stream is not None:
            stream.stop()
            stream.close()
    
    # Konkateniere alle Frames
    if frames:
        audio = np.concatenate(frames, axis=0)
        # Konvertiere zu mono falls nötig
        if len(audio.shape) > 1:
            audio = audio[:, 0]
    else:
        audio = np.zeros((0,), dtype=np.int16)

    # Konvertiere zu WAV
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(channels)
        wf.setsampwidth(2)  # int16
        wf.setframerate(samplerate)
        wf.writeframes(audio.tobytes())
    return buf.getvalue()
