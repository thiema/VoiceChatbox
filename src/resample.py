"""Streaming sample-rate conversion for live capture (e.g. 48 kHz -> 16 kHz)."""
from __future__ import annotations

import numpy as np
from scipy.signal import firwin, lfilter


class StreamResampler:
    """
    Block-wise resampler that keeps filter and phase state across blocks.

    Plain decimation (audio[::3]) folds everything above 8 kHz back into the
    speech band (an 11 kHz tone lands at 5 kHz). This applies a low-pass FIR
    at the source rate first, then picks output samples by linear
    interpolation; for integer ratios such as 48k -> 16k that is exact
    decimation of the filtered signal.
    """

    def __init__(self, src_rate: int, dst_rate: int = 16000, numtaps: int = 63) -> None:
        if src_rate <= 0 or dst_rate <= 0:
            raise ValueError("sample rates must be positive")
        self.src_rate = int(src_rate)
        self.dst_rate = int(dst_rate)
        self._step = self.src_rate / float(self.dst_rate)
        cutoff = 0.45 * min(self.src_rate, self.dst_rate)
        self._taps = firwin(numtaps, cutoff, fs=self.src_rate)
        self._zi = np.zeros(numtaps - 1)
        self._pos = 0.0  # next output position, relative to the current block start
        self._prev = 0.0  # last filtered sample of the previous block

    def process(self, block: np.ndarray) -> np.ndarray:
        if block.size == 0:
            return np.zeros(0, dtype=np.int16)
        x = block.astype(np.float64)
        y, self._zi = lfilter(self._taps, 1.0, x, zi=self._zi)
        n = len(y)
        positions = np.arange(self._pos, n, self._step)
        # Index 0 of ext is the previous block's last sample (position -1).
        ext = np.concatenate(([self._prev], y))
        out = np.interp(positions + 1.0, np.arange(n + 1), ext)
        self._pos = (positions[-1] + self._step - n) if positions.size else (self._pos - n)
        self._prev = y[-1]
        return np.clip(np.round(out), -32768, 32767).astype(np.int16)
