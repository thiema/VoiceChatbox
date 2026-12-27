import sys, time
import sherpa_onnx
import soundfile as sf

d = "models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
rec = sherpa_onnx.OfflineRecognizer.from_transducer(
    encoder=f"{d}/encoder.int8.onnx",
    decoder=f"{d}/decoder.int8.onnx",
    joiner=f"{d}/joiner.int8.onnx",
    tokens=f"{d}/tokens.txt",
    num_threads=4,
    model_type="nemo_transducer",
)

for wav in sys.argv[1:] or [f"{d}/test_wavs/de.wav"]:
    audio, sr = sf.read(wav, dtype="float32", always_2d=True)
    s = rec.create_stream()
    s.accept_waveform(sr, audio[:, 0])
    t = time.time()
    rec.decode_stream(s)
    print(f"{time.time() - t:.2f}s  {s.result.text}")