from __future__ import annotations
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

def _get_bool(name: str, default: bool = False) -> bool:
    v = os.getenv(name)
    if v is None:
        return default
    return v.strip().lower() in ("1", "true", "yes", "y", "on")

@dataclass(frozen=True)
class Settings:
    openai_api_key: str
    model_chat: str
    model_stt: str
    model_tts: str
    tts_voice: str

    use_gpio: bool
    gpiozero_pin_factory: str | None

    gpio_ptt: int
    gpio_led_red: int
    gpio_led_yellow: int
    gpio_led_green: int

    audio_input_device: str | None
    audio_output_device: str | None
    
    # Vosk (lokales Sprachmodell)
    vosk_model_path: str | None
    vosk_model_path_en: str | None  # Englisch
    live_pause_duration: float
    wake_phrases: list[str]
    context_phrases: list[str]
    stop_phrases: list[str]
    min_chat_words: int
    trivial_words: list[str]
    chat_filter_debug: bool
    chat_ignore_after_tts_sec: float
    auto_pause_after_sec: float
    debug_logs: bool
    chat_system_prompt_new: str
    chat_system_prompt_context: str
    chat_context_max_messages: int
    echo_input_before_chat: bool
    echo_input_local_tts: bool
    enable_audio_processing: bool
    vad_rms_threshold: float
    vad_noise_multiplier: float
    vad_noise_alpha: float
    vad_hangover_factor: float
    vad_preroll_sec: float
    vad_use_webrtcvad: bool
    vad_webrtcvad_mode: int
    vad_webrtcvad_frame_ms: int
    vad_speech_ratio: float
    announce_chat_request: bool
    confirm_before_chat: bool
    confirm_phrases: list[str]
    read_back_before_chat: bool
    read_back_cancel_sec: float
    reject_phrases: list[str]
    vosk_chunk_duration: float
    vosk_pause_duration: float
    confirm_timeout_sec: float
    history_path: str
    history_dir: str
    history_max: int
    ready_hold_sec: float
    min_speech_sec: float
    confirm_min_speech_sec: float
    use_whisper_cpp: bool
    whisper_cpp_bin: str
    whisper_cpp_model: str
    whisper_cpp_language: str | None
    whisper_cpp_threads: int
    whisper_cpp_temperature: float
    whisper_cpp_extra_args: str | None
    play_input_before_stt: bool
    use_parakeet: bool
    parakeet_model_dir: str
    parakeet_num_threads: int

def _is_placeholder_key(key: str) -> bool:
    return not key or key == "PASTE_YOUR_KEY_HERE" or "dein-api-key" in key

def require_openai_key(settings: "Settings") -> str:
    """Return the OpenAI key or fail; only modes that call OpenAI need it."""
    if _is_placeholder_key(settings.openai_api_key):
        raise RuntimeError("OPENAI_API_KEY fehlt. Bitte in .env setzen.")
    return settings.openai_api_key

def load_settings() -> Settings:
    key = os.getenv("OPENAI_API_KEY", "").strip()

    wake_phrases = [p.strip().lower() for p in os.getenv("WAKE_PHRASES", "ok google,okay google,hey google,start").split(",") if p.strip()]
    context_phrases = [p.strip().lower() for p in os.getenv(
        "CONTEXT_PHRASES",
        "ok google weiter,okay google weiter,hey google weiter,ok weiter,okay weiter,weiter",
    ).split(",") if p.strip()]
    stop_phrases = [p.strip().lower() for p in os.getenv("STOP_PHRASES", "stopp,stop").split(",") if p.strip()]
    min_chat_words = int(os.getenv("MIN_CHAT_WORDS", "2"))
    trivial_words = [p.strip().lower() for p in os.getenv("TRIVIAL_WORDS", "").split(",") if p.strip()]
    chat_filter_debug = _get_bool("CHAT_FILTER_DEBUG", False)
    chat_ignore_after_tts_sec = float(os.getenv("CHAT_IGNORE_AFTER_TTS_SEC", "2.0"))
    auto_pause_after_sec = float(os.getenv("AUTO_PAUSE_AFTER_SEC", "10"))
    debug_logs = _get_bool("DEBUG_LOGS", False)
    echo_input_before_chat = _get_bool("ECHO_INPUT_BEFORE_CHAT", False)
    echo_input_local_tts = _get_bool("ECHO_INPUT_LOCAL_TTS", True)
    enable_audio_processing = _get_bool("ENABLE_AUDIO_PROCESSING", True)
    vad_rms_threshold = float(os.getenv("VAD_RMS_THRESHOLD", "0.01"))
    vad_noise_multiplier = float(os.getenv("VAD_NOISE_MULTIPLIER", "3.0"))
    vad_noise_alpha = float(os.getenv("VAD_NOISE_ALPHA", "0.1"))
    vad_hangover_factor = float(os.getenv("VAD_HANGOVER_FACTOR", "0.6"))
    vad_preroll_sec = float(os.getenv("VAD_PREROLL_SEC", "0.30"))
    vad_use_webrtcvad = _get_bool("VAD_USE_WEBRTCVAD", True)
    vad_webrtcvad_mode = int(os.getenv("VAD_WEBRTCVAD_MODE", "1"))
    vad_webrtcvad_frame_ms = int(os.getenv("VAD_WEBRTCVAD_FRAME_MS", "30"))
    vad_speech_ratio = float(os.getenv("VAD_SPEECH_RATIO", "0.2"))
    announce_chat_request = _get_bool("ANNOUNCE_CHAT_REQUEST", True)
    confirm_before_chat = _get_bool("CONFIRM_BEFORE_CHAT", False)
    confirm_phrases = [p.strip().lower() for p in os.getenv("CONFIRM_PHRASES", "ok,okay,ja,yes").split(",") if p.strip()]
    read_back_before_chat = _get_bool("READ_BACK_BEFORE_CHAT", True)
    read_back_cancel_sec = float(os.getenv("READ_BACK_CANCEL_SEC", "3.0"))
    reject_phrases = [p.strip().lower() for p in os.getenv("REJECT_PHRASES", "nein,nee,no,falsch,abbruch,abbrechen").split(",") if p.strip()]
    vosk_chunk_duration = float(os.getenv("VOSK_CHUNK_DURATION", "3.0"))  # legacy (streaming uses VAD frames)
    vosk_pause_duration = float(os.getenv("VOSK_PAUSE_DURATION", "1.2"))
    confirm_timeout_sec = float(os.getenv("CONFIRM_TIMEOUT_SEC", "6.0"))
    history_path = os.getenv("HISTORY_PATH", "data/tts_history/index.json")
    history_dir = os.getenv("HISTORY_DIR", "data/tts_history")
    history_max = int(os.getenv("HISTORY_MAX", "50"))
    ready_hold_sec = float(os.getenv("READY_HOLD_SEC", "10.0"))
    min_speech_sec = float(os.getenv("MIN_SPEECH_SEC", "0.6"))
    confirm_min_speech_sec = float(os.getenv("CONFIRM_MIN_SPEECH_SEC", "0.2"))
    use_whisper_cpp = _get_bool("USE_WHISPER_CPP", False)
    whisper_cpp_bin = os.getenv("WHISPER_CPP_BIN", "whisper.cpp/main")
    whisper_cpp_model = os.getenv("WHISPER_CPP_MODEL", "models/ggml-base.bin")
    whisper_cpp_language = os.getenv("WHISPER_CPP_LANGUAGE") or None
    whisper_cpp_threads = int(os.getenv("WHISPER_CPP_THREADS", "4"))
    whisper_cpp_temperature = float(os.getenv("WHISPER_CPP_TEMPERATURE", "0.0"))
    whisper_cpp_extra_args = os.getenv("WHISPER_CPP_EXTRA_ARGS") or None
    play_input_before_stt = _get_bool("PLAY_INPUT_BEFORE_STT", False)
    chat_context_max_messages = int(os.getenv("CHAT_CONTEXT_MAX_MESSAGES", "8"))
    chat_system_prompt_new = os.getenv(
        "CHAT_SYSTEM_PROMPT_NEW",
        "Du behandelst jede Eingabe als eigenständige, neue Frage. "
        "Kein Bezug zu früheren Fragen oder Antworten. Keine Kontextübernahme."
    )
    chat_system_prompt_context = os.getenv(
        "CHAT_SYSTEM_PROMPT_CONTEXT",
        "Du bist ein hilfreicher, knapper Sprachassistent. "
        "Du darfst Kontext der laufenden Unterhaltung berücksichtigen."
    )

    return Settings(
        openai_api_key=key,
        model_chat=os.getenv("OPENAI_MODEL_CHAT", "gpt-4.1-mini"),
        model_stt=os.getenv("OPENAI_MODEL_STT", "gpt-4o-mini-transcribe"),
        model_tts=os.getenv("OPENAI_MODEL_TTS", "gpt-4o-mini-tts"),
        tts_voice=os.getenv("OPENAI_TTS_VOICE", "alloy"),

        use_gpio=_get_bool("USE_GPIO", True),
        gpiozero_pin_factory=(os.getenv("GPIOZERO_PIN_FACTORY") or None),

        gpio_ptt=int(os.getenv("GPIO_PTT", "17")),
        gpio_led_red=int(os.getenv("GPIO_LED_RED", "16")),
        gpio_led_yellow=int(os.getenv("GPIO_LED_YELLOW", "20")),
        gpio_led_green=int(os.getenv("GPIO_LED_GREEN", "21")),

        audio_input_device=os.getenv("AUDIO_INPUT_DEVICE") or "reSpeaker XVF3800 4-Mic Array",
        audio_output_device=os.getenv("AUDIO_OUTPUT_DEVICE") or "Logitech USB Headset",
        
        vosk_model_path=os.getenv("VOSK_MODEL_PATH") or None,
        vosk_model_path_en=os.getenv("VOSK_MODEL_PATH_EN") or None,
        live_pause_duration=float(os.getenv("LIVE_PAUSE_DURATION", "0.9")),
        wake_phrases=wake_phrases,
        context_phrases=context_phrases,
        stop_phrases=stop_phrases,
        min_chat_words=min_chat_words,
        trivial_words=trivial_words,
        chat_filter_debug=chat_filter_debug,
        chat_ignore_after_tts_sec=chat_ignore_after_tts_sec,
        auto_pause_after_sec=auto_pause_after_sec,
        debug_logs=debug_logs,
        chat_system_prompt_new=chat_system_prompt_new,
        chat_system_prompt_context=chat_system_prompt_context,
        chat_context_max_messages=chat_context_max_messages,
        echo_input_before_chat=echo_input_before_chat,
        echo_input_local_tts=echo_input_local_tts,
        enable_audio_processing=enable_audio_processing,
        vad_rms_threshold=vad_rms_threshold,
        vad_noise_multiplier=vad_noise_multiplier,
        vad_noise_alpha=vad_noise_alpha,
        vad_hangover_factor=vad_hangover_factor,
        vad_preroll_sec=vad_preroll_sec,
        vad_use_webrtcvad=vad_use_webrtcvad,
        vad_webrtcvad_mode=vad_webrtcvad_mode,
        vad_webrtcvad_frame_ms=vad_webrtcvad_frame_ms,
        vad_speech_ratio=vad_speech_ratio,
        announce_chat_request=announce_chat_request,
        confirm_before_chat=confirm_before_chat,
        confirm_phrases=confirm_phrases,
        read_back_before_chat=read_back_before_chat,
        read_back_cancel_sec=read_back_cancel_sec,
        reject_phrases=reject_phrases,
        vosk_chunk_duration=vosk_chunk_duration,
        vosk_pause_duration=vosk_pause_duration,
        confirm_timeout_sec=confirm_timeout_sec,
        history_path=history_path,
        history_dir=history_dir,
        history_max=history_max,
        ready_hold_sec=ready_hold_sec,
        min_speech_sec=min_speech_sec,
        confirm_min_speech_sec=confirm_min_speech_sec,
        use_whisper_cpp=use_whisper_cpp,
        whisper_cpp_bin=whisper_cpp_bin,
        whisper_cpp_model=whisper_cpp_model,
        whisper_cpp_language=whisper_cpp_language,
        whisper_cpp_threads=whisper_cpp_threads,
        whisper_cpp_temperature=whisper_cpp_temperature,
        whisper_cpp_extra_args=whisper_cpp_extra_args,
        play_input_before_stt=play_input_before_stt,
        use_parakeet=_get_bool("USE_PARAKEET", False),
        parakeet_model_dir=os.getenv("PARAKEET_MODEL_DIR") or "models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        parakeet_num_threads=int(os.getenv("PARAKEET_NUM_THREADS", "4")),
    )
