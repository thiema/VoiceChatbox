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
