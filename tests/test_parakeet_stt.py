
from src.parakeet_stt import _find_model_file


def test_prefers_int8_model_files(tmp_path):
    for name in ("encoder.onnx", "encoder.int8.onnx", "decoder.int8.onnx"):
        (tmp_path / name).write_bytes(b"")
    assert _find_model_file(tmp_path, "encoder").name == "encoder.int8.onnx"
    assert _find_model_file(tmp_path, "decoder").name == "decoder.int8.onnx"


def test_missing_model_file_raises(tmp_path):
    try:
        _find_model_file(tmp_path, "joiner")
    except FileNotFoundError as e:
        assert "joiner" in str(e)
    else:
        raise AssertionError("expected FileNotFoundError")
