"""Offline speech recognition with NVIDIA Parakeet (NeMo transducer) via sherpa-onnx."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import numpy as np


def _find_model_file(model_dir: Path, prefix: str) -> Path:
    """Pick e.g. encoder.int8.onnx over encoder.onnx if both exist."""
    candidates = sorted(model_dir.glob(f"{prefix}*.onnx"))
    if not candidates:
        raise FileNotFoundError(f"Parakeet: {prefix}*.onnx fehlt in {model_dir}")
    int8 = [c for c in candidates if "int8" in c.name]
    return (int8 or candidates)[0]


class ParakeetRecognizer:
    """Transcribes one finished utterance (non-streaming)."""

    def __init__(
        self,
        model_dir: str,
        num_threads: int = 4,
        provider: str = "cpu",
        debug: bool = False,
    ) -> None:
        self.model_dir = Path(model_dir)
        self.debug = debug
        self.samplerate = 16000
        if not self.model_dir.is_dir():
            raise FileNotFoundError(
                f"Parakeet-Modell nicht gefunden: {self.model_dir}\n"
                "PARAKEET_MODEL_DIR in .env prüfen."
            )
        tokens = self.model_dir / "tokens.txt"
        if not tokens.exists():
            raise FileNotFoundError(f"Parakeet: tokens.txt fehlt in {self.model_dir}")
        try:
            import sherpa_onnx  # type: ignore
        except ImportError as e:
            raise ImportError("sherpa-onnx ist nicht installiert: pip install sherpa-onnx") from e

        start_ts = time.time()
        print(f"Lade Parakeet-Modell von: {self.model_dir}")
        self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(_find_model_file(self.model_dir, "encoder")),
            decoder=str(_find_model_file(self.model_dir, "decoder")),
            joiner=str(_find_model_file(self.model_dir, "joiner")),
            tokens=str(tokens),
            num_threads=max(1, int(num_threads)),
            provider=provider,
            decoding_method="greedy_search",
            model_type="nemo_transducer",
        )
        print(f"Parakeet-Modell geladen. ({time.time() - start_ts:.1f}s)")

    def transcribe(self, audio: np.ndarray, sample_rate: Optional[int] = None) -> str:
        """audio: int16 (or float32 in [-1, 1]) mono samples."""
        if audio is None or audio.size == 0:
            return ""
        if audio.dtype == np.int16:
            samples = audio.astype(np.float32) / 32768.0
        else:
            samples = audio.astype(np.float32, copy=False)
        start_ts = time.time()
        stream = self._recognizer.create_stream()
        stream.accept_waveform(sample_rate or self.samplerate, samples)
        self._recognizer.decode_stream(stream)
        text = (stream.result.text or "").strip()
        if self.debug:
            audio_sec = len(samples) / float(sample_rate or self.samplerate)
            took = time.time() - start_ts
            rtf = took / audio_sec if audio_sec > 0 else 0.0
            print(f"[DEBUG] parakeet: {audio_sec:.2f}s audio in {took:.2f}s (RTF {rtf:.2f}) '{text}'")
        return text
