# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

German-language DIY voice assistant ("KI-Chatbox") for a **Raspberry Pi 5 (16 GB RAM)** with a USB microphone (docs assume a ReSpeaker XVF3800; currently a "USB PnP Sound Device", hw:2,0), the Pironman case speaker on a HifiBerry DAC (pcm5102a over I2S, ALSA card `sndrpihifiberry`, `AUDIO_OUTPUT_DEVICE=hifiberry`; no hardware volume control), push-to-talk button on GPIO17, three status LEDs (red/yellow/green on GPIO16/20/21) and an optional I2C OLED (SH1106 by default, SSD1306 via `OLED_DRIVER`; address 0x3C). Speech in → STT → OpenAI chat → OpenAI TTS → speech out. The full app only runs on the Pi (GPIO, ALSA devices, Vosk models); on a dev machine you can run the pytest suite and pyflakes, which need no hardware.

Docs, user-facing strings, console output and commit messages are in **German**; identifiers and newer code comments are in English. Keep that mix when editing.

## Commands

Setup on the Pi (creates `.venv`, installs apt packages incl. `portaudio19-dev`, `ffmpeg`, `swig`):
```bash
bash scripts/install.sh
cp .env.example .env   # OPENAI_API_KEY is needed for ChatGPT, cloud STT and TTS
source .venv/bin/activate
```

Run (always as a module from the repo root — the code uses relative imports):
```bash
python -m src.main                                   # classic PTT loop, voice mode selection (echo/chatbox)
python -m src.main --mode chatbox                    # skip voice mode selection
python -m src.main --live-recognition --vosk --parakeet --chatgpt   # production path (scripts/chatbox.service)
python tests/test_parakeet.py [file.wav ...]         # manual Parakeet benchmark (not collected by pytest)
python -m src.main --live-recognition --ptt [--vosk] [--chatgpt]
python -m src.main --live-recognition --vosk --multilang [--combined|--all]
python -m src.main --live-recognition --vosk --smart-multilang
```

Hardware self-tests: `--test-leds`, `--test-ptt`, `--test-button`, `--test-oled`, `--test-speaker [--auto]`, `--version`. Standalone tests: `python -m src.audio_test`, `python -m src.mic_test`, `python -m src.button_test`.

Checks without hardware (no build config or formatter exists):
```bash
pip install -r requirements-dev.txt        # pytest, pyflakes
python -m pytest tests                     # all tests
python -m pytest tests/test_voice_commands.py -k paused   # single test
python -m pyflakes src                     # catches undefined names; the existing unused-import warnings are harmless
python scripts/validate_stt_pipeline.py    # offline STT sanity checks, prints VALIDATION_PASSED
```
`tests/conftest.py` replaces `src.audio_io` with a no-op stub so nothing needs PortAudio. The recognizer modules themselves import `sounddevice`/`vosk` and are not covered by tests. Logic that should be tested belongs in plain modules (`voice_commands.py`, `resample.py`, `chat_assistant.py`).
If you change defaults in `src/config.py` (VAD preroll, WebRTC VAD mode, pause duration, speech ratio) or rename `LiveVoskRecognition._process_frame` / `VoskSpeechRecognition.create_stream_recognizer`, update `validate_stt_pipeline.py` too.

Version string lives in `src/__init__.py` (`__version__`).

## Architecture

**Dispatch**: [src/main.py](src/main.py) parses `sys.argv` by hand (no argparse). Most CLI flags have an env equivalent (`USE_PTT`, `USE_VOSK`, `USE_CHATGPT`, `USE_MULTILANG`, `USE_SMART_MULTILANG`); flag OR env enables the feature. Precedence inside `--live-recognition`: `--ptt` → `speech_recognition_ptt`; else `--vosk` + smart-multilang → `smart_multilang`; else `--vosk` + multilang → `speech_recognition_multilang`; else `--vosk` → `speech_recognition_vosk`; else OpenAI STT → `speech_recognition_live`. Without `--live-recognition`, `main()` runs its own older PTT loop (optionally using whisper.cpp via `USE_WHISPER_CPP`).

**Configuration**: [src/config.py](src/config.py) calls `load_dotenv()` at import and `load_settings()` returns a frozen `Settings` dataclass. `load_settings()` does not require the API key; code that creates an `OpenAI` client calls `require_openai_key(settings)`, so Vosk or whisper.cpp without ChatGPT runs without a key. Adding a setting means touching three places: the dataclass field, the `os.getenv` parsing, and the constructor call — plus documenting it in `.env.example`. Note: a few modules read env directly instead of through `Settings` (`audio_io.py` for volume/mute/status-sound/retry vars, `oled_display.py` via `utils_env.py`, `gpio_inputs.py` for `GPIOZERO_PIN_FACTORY`).

**Recognizer modules are parallel copies, not a class hierarchy.** `speech_recognition_vosk.py` (`LiveVoskRecognition`), `speech_recognition_live.py`, `speech_recognition_multilang.py`, `smart_multilang.py` and `speech_recognition_ptt.py` each re-implement the same conversation logic: wake/context/stop handling (`_check_commands`, which delegates to [src/voice_commands.py](src/voice_commands.py)), listening on/off + auto-pause (`_set_listening`), confirmation flow (`_request_confirmation`/`_handle_confirmation`), history replay commands (`_handle_history_command`, spoken as "Historie 3" / "Historie drei"), post-TTS echo suppression (`_ignore_until`, `_last_tts_text`), and chat filtering. A behavior fix in one usually needs to be ported to the others — check all five, and prefer moving the logic into a shared module (as done for command matching). `speech_recognition_vosk.py` is the most advanced and the one actually deployed:
- continuous `sd.InputStream` callback → queue → `_process_frame` per 30 ms frame
- HPF + gain-capped RMS-AGC, adaptive RMS noise floor, and WebRTC VAD with a speech-ratio gate and hangover
- pre-roll buffer, per-utterance streaming Vosk recognizer (`_begin_utterance` / `_feed_utt` / `_end_utterance`), finalization after `VOSK_PAUSE_DURATION` silence
- optional Parakeet (`--parakeet` / `USE_PARAKEET`, [src/parakeet_stt.py](src/parakeet_stt.py), sherpa-onnx, model in `PARAKEET_MODEL_DIR`): an utterance that *starts while listening* is buffered and transcribed by Parakeet in `_end_utterance`, synchronously in the main loop; Vosk text is the fallback. Utterances in pause keep the Vosk command grammar, and Vosk still provides the live partials. If the model fails to load, the app continues with Vosk only.
- capture at 16 kHz if the device allows it, otherwise 48/44.1 kHz through `StreamResampler` ([src/resample.py](src/resample.py), stateful anti-alias FIR; never decimate with `audio[::3]`)

**Voice commands** ([src/voice_commands.py](src/voice_commands.py)): a command only counts if it is the *whole* utterance (normalized; spaces ignored), so "Wann startet das Spiel" is a question, not `start`. Fuzzy matching (SequenceMatcher, plus `WAKE_ALIASES` for Vosk mishearings) is only used while paused (`fuzzy=not self.listening_active`). A consequence: "ok google wie spät ist es" in one breath is not a wake command; the user has to pause after the wake phrase.

**Question gate** ([src/question_gate.py](src/question_gate.py)): in `speech_recognition_vosk.py` a recognized question is held back before it goes to ChatGPT. With `READ_BACK_BEFORE_CHAT` (default on) it is read back (`ChatAssistant.read_back_blocking`: local TTS, cloud fallback) and sent after `READ_BACK_CANCEL_SEC` (3 s) unless "nein"/"stopp" (reject + stop phrases) cancels it; "ja"/"ok" as the whole utterance sends it at once. A running utterance at the deadline is awaited (it may be the "nein"). `CONFIRM_BEFORE_CHAT` takes precedence and instead requires an explicit "ok". The gate is checked before the echo filter, so a "nein" that also occurs in the last answer still counts. The other four recognizers still use their own old confirm code.

**Chat flow / callbacks**: recognizers call `chat_assistant.handle_text(text, system_prompt_override=self._current_prompt())`. `ChatAssistant` treats the request as context mode when the prompt equals `context_system_prompt` (`CHAT_SYSTEM_PROMPT_CONTEXT`) and then sends the last `CHAT_CONTEXT_MAX_MESSAGES` messages along; a non-context question resets that memory. The `run_*` functions register two callbacks: `set_on_tts_done(recognizer._on_tts_done)` (receives the spoken answer text; sets echo suppression and the READY hold, and clears `_last_chat_text`) and `set_on_request_failed(recognizer._on_chat_failed)` (so a failed question can be repeated). Callback exceptions are printed, not swallowed.

**Status output** ([src/status_monitor.py](src/status_monitor.py)): `status.report(STATE, detail)` is the single place for human-relevant states (START, PAUSE, BEREIT, AUFNAHME, ERKANNT, IGNORIERT, DENKE, SPRECHE, FEHLER, WARNUNG). It prints with flush (journal), appends to `STATUS_LOG_PATH` (followed by the desktop window `scripts/chatbox-monitor.sh`, autostarted via `scripts/chatbox-monitor.desktop`) and draws title + wrapped detail on the OLED (`OledDisplay.show_status`; Pironman 5 OLED = ssd1306 128x64). `status.show_text()` updates only the OLED detail (live partials). Currently wired into `speech_recognition_vosk.py` and `chat_assistant.py`; the other recognizers still use plain prints. With `DEBUG_LOGS=true`, `LiveVoskRecognition._mic_heartbeat` prints a mic line every 5 s (blocks/s, level, noise floor, VAD speech share, state); "no audio for 3 s" and "mic almost silent" warnings are always on.

**Shared building blocks**:
- [src/audio_io.py](src/audio_io.py) — device resolution by name substring, ALSA card id (punctuation ignored) or index with retry (`_resolve_device_id`, `select_input/output_device`); output selection skips devices that accept no PortAudio format (raw `vc4-hdmi` takes only IEC958) and caches the choice; the fallback prefers real sound cards over `default`/pulse/pipewire (often unreachable from the systemd service after boot), HDMI last; if opening a stream fails, `play_wav_bytes` marks the device failed for 60 s and retries once on the next usable one; playback picks int16/int32/float32 and rate per device (`_pick_output_format`), WAV playback with global playback state (`is_playback_active`, `stop_playback`), status tones, `amixer` volume/mute, `record_while_pressed` for PTT.
- [src/chat_assistant.py](src/chat_assistant.py) — `ChatAssistant`: non-blocking ChatGPT call + TTS in a thread (one request in flight), optional echo of the question before the request (`ECHO_INPUT_BEFORE_CHAT`, off by default; `ECHO_INPUT_LOCAL_TTS` uses pyttsx3 with cloud fallback), and a persistent answer history (`data/tts_history/index.json` + OGG files via `ffmpeg`, capped at `HISTORY_MAX`).
- [src/sentence_detection.py](src/sentence_detection.py) — `chatgpt_filter_decision` (min words, trivial/filler words) and `SemanticSpeechRecognition` (sentence boundaries, type, sentiment), which wraps [src/context_correction.py](src/context_correction.py) (domain detection + similarity-based word correction).
- [src/webrtcvad_loader.py](src/webrtcvad_loader.py) — always load `webrtcvad` through `load_webrtcvad()`: setuptools ≥ 82 removed `pkg_resources`, which `webrtcvad` imports, so the loader installs a stub module.
- [src/led_status.py](src/led_status.py) / [src/gpio_inputs.py](src/gpio_inputs.py) / [src/oled_display.py](src/oled_display.py) — thin hardware wrappers; OLED is optional and failures fall back to terminal output.

**Deployment**: [scripts/chatbox.service](scripts/chatbox.service) is a systemd unit hardcoded to user `mariano` and `/home/mariano/VoiceChatbox`; adjust paths when reusing.

## Known limitations

- During playback the mic input is discarded, so "Stopp" cannot interrupt an answer. Barge-in would need echo cancellation (the XVF3800 has AEC, which typically requires playback through the ReSpeaker board).
- The echo filter blocks an utterance that is a substring of the last answer (`_last_tts_text`), until the next answer is played.
- There is no LICENSE file, although the README says MIT.

## Further docs

`docs/` (German) covers hardware, wiring, GPIO mapping, audio setup, Vosk/Whisper setup, multilang modes, semantic sentence detection and context correction. `docs/troubleshooting.md` has GPIO/LED fixes (e.g. `GPIOZERO_PIN_FACTORY=lgpio`).
