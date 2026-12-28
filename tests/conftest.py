import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

# Audio I/O needs PortAudio/ALSA; replace it with no-ops so modules import on any machine.
_audio_io = types.ModuleType("src.audio_io")
_audio_io.play_wav_bytes = lambda *a, **k: None
_audio_io.play_status_waiting = lambda *a, **k: None
_audio_io.start_waiting_tone = lambda *a, **k: None
_audio_io.play_error_sound = lambda *a, **k: None
sys.modules.setdefault("src.audio_io", _audio_io)

# Manual benchmark script (needs sherpa-onnx + model): python tests/test_parakeet.py [wav ...]
collect_ignore = ["test_parakeet.py"]
