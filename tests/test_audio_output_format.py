import importlib.util
import sys
import types
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def audio_io(monkeypatch):
    """Load the real src/audio_io.py with a fake sounddevice module."""
    fake_sd = types.ModuleType("sounddevice")

    class PortAudioError(Exception):
        pass

    fake_sd.PortAudioError = PortAudioError
    fake_sd.supported = set()

    def check_output_settings(device=None, samplerate=None, channels=None, dtype=None):
        if (samplerate, dtype) not in fake_sd.supported:
            raise PortAudioError("Sample format not supported")

    fake_sd.check_output_settings = check_output_settings
    monkeypatch.setitem(sys.modules, "sounddevice", fake_sd)
    monkeypatch.setenv("OUTPUT_DEVICE_RETRY_SEC", "0")  # no hot-plug wait for missing devices
    spec = importlib.util.spec_from_file_location("audio_io_real", ROOT / "src" / "audio_io.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, fake_sd


def test_prefers_source_rate_and_int16(audio_io):
    mod, sd = audio_io
    sd.supported = {(24000, "int16"), (48000, "int16")}
    assert mod._pick_output_format(1, 24000, 2) == (24000, "int16")


def test_falls_back_to_int32_when_int16_rejected(audio_io):
    # e.g. an I2S DAC opened as hw: that only takes S32_LE at 48 kHz
    mod, sd = audio_io
    sd.supported = {(48000, "int32")}
    assert mod._pick_output_format(1, 24000, 2, {"default_samplerate": 48000}) == (48000, "int32")


def test_falls_back_to_float32(audio_io):
    mod, sd = audio_io
    sd.supported = {(44100, "float32")}
    assert mod._pick_output_format(1, 24000, 2, {"default_samplerate": 44100}) == (44100, "float32")


def test_convert_keeps_full_scale(audio_io):
    mod, _ = audio_io
    a = np.array([-32768, 0, 32767], dtype=np.int16)
    assert mod._convert_int16(a, "int32").tolist() == [-(2**31), 0, 32767 << 16]
    f = mod._convert_int16(a, "float32")
    assert f.dtype == np.float32 and f[0] == -1.0 and abs(f[2] - 1.0) < 1e-4


def _devices(sd, devs):
    sd.query_devices = lambda device=None, kind=None: devs if device is None else devs[device]


def test_hdmi_raw_device_is_skipped_for_converting_default(audio_io):
    mod, sd = audio_io
    _devices(sd, [
        {"name": "vc4-hdmi-0: MAI PCM i2s-hifi-0 (hw:0,0)", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 48000},
        {"name": "USB PnP Sound Device: Audio (hw:2,0)", "max_output_channels": 0, "max_input_channels": 1, "default_samplerate": 44100},
        {"name": "default", "max_output_channels": 32, "max_input_channels": 32, "default_samplerate": 44100},
    ])
    # Only "default" (ALSA plug) accepts a format; raw HDMI accepts none.
    sd.check_output_settings = lambda device=None, samplerate=None, channels=None, dtype=None: (
        None if device == 2 else (_ for _ in ()).throw(sd.PortAudioError("Sample format not supported"))
    )
    mod.forget_output_selection()
    assert mod.select_output_device("Logitech USB Headset", announce=False) == 2
    # Configured but unusable device is replaced as well
    mod.forget_output_selection()
    assert mod.select_output_device("vc4-hdmi-0", announce=False) == 2


def test_selection_is_cached(audio_io, monkeypatch):
    mod, sd = audio_io
    _devices(sd, [{"name": "default", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 48000}])
    calls = []
    sd.check_output_settings = lambda **k: calls.append(k)
    mod.forget_output_selection()
    assert mod.select_output_device("default", announce=False) == 0
    n = len(calls)
    assert mod.select_output_device("default", announce=False) == 0
    assert len(calls) == n


PI5_DEVICES = [
    {"name": "vc4-hdmi-0: MAI PCM i2s-hifi-0 (hw:0,0)", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 44100},
    {"name": "vc4-hdmi-1: MAI PCM i2s-hifi-0 (hw:1,0)", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 44100},
    {"name": "USB PnP Sound Device: Audio (hw:2,0)", "max_output_channels": 0, "max_input_channels": 1, "default_samplerate": 44100},
    {"name": "snd_rpi_hifiberry_dac: HifiBerry DAC HiFi pcm5102a-hifi-0 (hw:3,0)", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 44100},
]


def test_alsa_card_ids_resolve(audio_io):
    mod, sd = audio_io
    _devices(sd, PI5_DEVICES)
    assert mod._resolve_device_id("vc4hdmi0") == 0
    assert mod._resolve_device_id("sndrpihifiberry") == 3
    assert mod._resolve_device_id("hifiberry") == 3


def test_hdmi_spec_falls_back_to_hifiberry(audio_io):
    mod, sd = audio_io
    _devices(sd, PI5_DEVICES)
    sd.supported = {(44100, "int16"), (48000, "int16")}
    real_check = sd.check_output_settings

    def check(device=None, samplerate=None, channels=None, dtype=None):
        if device in (0, 1):  # raw HDMI: IEC958 only
            raise sd.PortAudioError("Sample format not supported")
        return real_check(device=device, samplerate=samplerate, channels=channels, dtype=dtype)

    sd.check_output_settings = check
    mod.forget_output_selection()
    assert mod.select_output_device("vc4hdmi0", announce=False) == 3


def test_waiting_tone_repeats_until_stopped(audio_io):
    import threading
    import time

    mod, _ = audio_io
    played = threading.Event()
    calls = []

    def fake_play(wav, device=None, announce=True):
        calls.append(len(wav))
        if len(calls) >= 3:
            played.set()

    tone = mod.WaitingTone(interval_sec=0.01, play_fn=fake_play).start()
    assert played.wait(2)
    tone.stop()
    n = len(calls)
    time.sleep(0.05)
    assert len(calls) == n  # nothing plays after stop()


def test_chime_and_error_sound_are_valid_wavs(audio_io):
    import io
    import wave

    mod, _ = audio_io
    for data in (mod.waiting_chime_wav_bytes(), mod.error_sound_wav_bytes()):
        with wave.open(io.BytesIO(data)) as wf:
            assert wf.getsampwidth() == 2 and wf.getnchannels() == 1
            frames = np.frombuffer(wf.readframes(wf.getnframes()), dtype=np.int16)
        assert 0.3 < len(frames) / wf.getframerate() < 1.0
        assert 0 < np.max(np.abs(frames)) < 32767 * 0.3  # audible but not loud


PI5_WITH_SERVER = PI5_DEVICES + [
    {"name": "sysdefault", "max_output_channels": 128, "max_input_channels": 128, "default_samplerate": 44100},
    {"name": "hdmi", "max_output_channels": 2, "max_input_channels": 0, "default_samplerate": 44100},
    {"name": "default", "max_output_channels": 32, "max_input_channels": 32, "default_samplerate": 44100},
]


def _hdmi_raw_rejected(sd):
    real_check = sd.check_output_settings

    def check(device=None, samplerate=None, channels=None, dtype=None):
        if device in (0, 1):
            raise sd.PortAudioError("Sample format not supported")
        return real_check(device=device, samplerate=samplerate, channels=channels, dtype=dtype)

    sd.check_output_settings = check


def test_fallback_prefers_sound_card_over_default(audio_io):
    # The log case: AUDIO_OUTPUT_DEVICE=vc4-hdmi-0 used to fall back to "default",
    # which the systemd service often cannot open after boot.
    mod, sd = audio_io
    _devices(sd, PI5_WITH_SERVER)
    sd.supported = {(44100, "int16"), (48000, "int16")}
    _hdmi_raw_rejected(sd)
    mod.forget_output_selection()
    assert mod.select_output_device("vc4-hdmi-0", announce=False) == 3


def _wav(samplerate=48000):
    import io
    import wave

    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(samplerate)
        wf.writeframes(np.zeros(480, dtype=np.int16).tobytes())
    return buf.getvalue()


def test_playback_retries_on_another_device_when_open_fails(audio_io, monkeypatch):
    mod, sd = audio_io
    _devices(sd, PI5_WITH_SERVER)
    sd.supported = {(44100, "int16"), (48000, "int16")}
    _hdmi_raw_rejected(sd)
    monkeypatch.setattr(mod, "_mute_output_when_idle", lambda enabled: None)
    opened = []

    class Stream:
        def __init__(self, device=None, **kw):
            opened.append(device)
            if device == 3:  # e.g. "Device or resource busy" right after boot
                raise sd.PortAudioError("AlsaOpen failed")

        def start(self):
            pass

        def write(self, data):
            pass

        def stop(self):
            pass

        def close(self):
            pass

    sd.OutputStream = Stream
    mod.forget_output_selection()
    mod._output_failures.clear()
    mod.play_wav_bytes(_wav(), device="hifiberry", announce=False)
    assert opened[0] == 3 and opened[-1] not in (0, 1, 3)
    # the configured card is tried again once the hold time is over
    mod._output_failures[3] -= mod._OUTPUT_FAILURE_HOLD_SEC + 1
    opened.clear()
    sd.OutputStream = type("Ok", (Stream,), {"__init__": lambda self, device=None, **kw: opened.append(device)})
    mod.play_wav_bytes(_wav(), device="hifiberry", announce=False)
    assert opened == [3]
