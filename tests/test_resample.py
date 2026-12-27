import numpy as np

from src.resample import StreamResampler


def _tone(freq, sr, sec=1.0, amp=10000):
    t = np.arange(int(sr * sec)) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.int16)


def _process_in_blocks(rs, audio, block):
    return np.concatenate([rs.process(audio[i : i + block]) for i in range(0, len(audio), block)])


def _rms(x):
    return float(np.sqrt(np.mean(x.astype(np.float64) ** 2)))


def test_48k_alias_tone_is_suppressed():
    # 11 kHz would alias to 5 kHz with plain audio[::3].
    out = _process_in_blocks(StreamResampler(48000, 16000), _tone(11000, 48000), 1440)
    assert len(out) == 16000
    assert _rms(out[200:]) < 0.02 * _rms(_tone(11000, 48000))


def test_48k_speech_band_passes():
    src = _tone(1000, 48000)
    out = _process_in_blocks(StreamResampler(48000, 16000), src, 1440)
    assert abs(_rms(out[200:]) / _rms(src) - 1.0) < 0.05


def test_44k1_length_and_continuity_across_odd_blocks():
    src = _tone(500, 44100)
    out = _process_in_blocks(StreamResampler(44100, 16000), src, 1323)
    assert abs(len(out) - 16000) <= 1
    # No clicks at block boundaries: sample-to-sample steps stay small for 500 Hz.
    assert np.max(np.abs(np.diff(out[200:].astype(np.int32)))) < 2500
