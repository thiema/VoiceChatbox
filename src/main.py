from __future__ import annotations
import os
import sys
from time import sleep
from openai import OpenAI

from .config import load_settings, require_openai_key
from . import __version__
from .gpio_inputs import PushToTalk
from .led_status import LedStatus, Status
from .audio_io import record_while_pressed, play_wav_bytes, play_status_listening
from .whisper_cpp import transcribe_wav_bytes

def _tts_play(
    client: OpenAI,
    model_tts: str,
    voice: str,
    text: str,
    output_device: str | int | None = None,
    announce_output: bool = True,
) -> None:
    speech = client.audio.speech.create(
        model=model_tts,
        voice=voice,
        input=text,
        response_format="wav",
    )
    play_wav_bytes(speech.read(), device=output_device, announce=announce_output)

def _stt_transcribe(client: OpenAI, model_stt: str, wav_bytes: bytes) -> str:
    stt = client.audio.transcriptions.create(model=model_stt, file=("audio.wav", wav_bytes))
    return (stt.text or "").strip()

def _make_transcribe_fn(settings, client: OpenAI):
    if settings.use_whisper_cpp:
        def _whispercpp_transcribe(wav_bytes: bytes) -> str:
            return transcribe_wav_bytes(
                wav_bytes,
                bin_path=settings.whisper_cpp_bin,
                model_path=settings.whisper_cpp_model,
                language=settings.whisper_cpp_language,
                threads=settings.whisper_cpp_threads,
                temperature=settings.whisper_cpp_temperature,
                extra_args=settings.whisper_cpp_extra_args,
            )
        return _whispercpp_transcribe
    return lambda wav_bytes: _stt_transcribe(client, settings.model_stt, wav_bytes)

def test_leds():
    s = load_settings()
    leds = LedStatus(s.gpio_led_red, s.gpio_led_yellow, s.gpio_led_green, enabled=True)
    print("LED-Test: Rot"); leds.set(Status.ERROR); sleep(1)
    print("LED-Test: Gelb"); leds.set(Status.THINKING); sleep(1)
    print("LED-Test: Grün"); leds.set(Status.SPEAKING); sleep(1)
    print("LED-Test: Aus"); leds.set(Status.IDLE); sleep(0.2)
    print("OK")

def test_ptt():
    """PTT-Test: zeigt PRESSED/RELEASED und signalisiert mit grüner LED."""
    s = load_settings()
    if not s.use_gpio:
        print("USE_GPIO=false – PTT-Test benötigt GPIO.")
        return
    leds = LedStatus(s.gpio_led_red, s.gpio_led_yellow, s.gpio_led_green, enabled=True)
    ptt = PushToTalk(s.gpio_ptt)
    print("PTT-Test läuft. Verbinde GPIO17 kurz mit GND (Improvisierter Kontakt). Strg+C zum Beenden.")
    last = None
    try:
        while True:
            state = ptt.is_pressed
            if state != last:
                last = state
                if state:
                    print("PRESSED")
                    leds.set(Status.SPEAKING)  # grün an
                else:
                    print("RELEASED")
                    leds.set(Status.IDLE)
            sleep(0.05)
    except KeyboardInterrupt:
        leds.set(Status.IDLE)
        print("\nBeendet.")

def _select_mode_by_voice(transcribe_fn, client: OpenAI, settings, ptt: PushToTalk, leds: LedStatus) -> str:
    prompt = (
        "Willkommen. Bitte sage jetzt entweder: Echo. Oder: Chatbox. "
        "Halte dazu den Kontakt gedrückt und sprich."
    )
    _tts_play(
        client,
        settings.model_tts,
        settings.tts_voice,
        prompt,
        output_device=settings.audio_output_device,
    )

    for _ in range(3):
        ptt.wait_for_press()
        leds.set(Status.LISTENING)
        wav_bytes = record_while_pressed(lambda: ptt.is_pressed, device=settings.audio_input_device)
        leds.set(Status.THINKING)

        text = (transcribe_fn(wav_bytes) or "").lower()
        if "echo" in text:
            _tts_play(
                client,
                settings.model_tts,
                settings.tts_voice,
                "Echo Modus aktiviert.",
                output_device=settings.audio_output_device,
                announce_output=False,
            )
            return "echo"
        if "chat" in text or "chatbox" in text:
            _tts_play(
                client,
                settings.model_tts,
                settings.tts_voice,
                "Chatbox Modus aktiviert.",
                output_device=settings.audio_output_device,
                announce_output=False,
            )
            return "chatbox"

        _tts_play(
            client,
            settings.model_tts,
            settings.tts_voice,
            "Ich habe das nicht verstanden. Bitte sage Echo oder Chatbox.",
            output_device=settings.audio_output_device,
            announce_output=False,
        )

    _tts_play(
        client,
        settings.model_tts,
        settings.tts_voice,
        "Ich wähle automatisch Chatbox.",
        output_device=settings.audio_output_device,
        announce_output=False,
    )
    return "chatbox"

def main():
    if "--version" in sys.argv:
        print(f"VoiceChatbox Version: {__version__}")
        return

    if "--test-leds" in sys.argv:
        test_leds()
        return
    if "--test-ptt" in sys.argv:
        test_ptt()
        return
    if "--test-oled" in sys.argv:
        from .oled_test import run_oled_test
        run_oled_test()
        return
    if "--test-button" in sys.argv or "--test-taster" in sys.argv:
        from .button_test import run_button_test
        run_button_test()
        return
    if "--test-speaker" in sys.argv or "--test-lautsprecher" in sys.argv:
        from .audio_test import run_speaker_test_from_settings
        auto = "--auto" in sys.argv or "--yes" in sys.argv or not sys.stdin.isatty()
        run_speaker_test_from_settings(auto=auto)
        return
    if "--live-recognition" in sys.argv or "--live-stt" in sys.argv:
        # Prüfe, ob Push-to-Talk verwendet werden soll
        use_ptt = "--ptt" in sys.argv or os.getenv("USE_PTT", "").lower() in ("1", "true", "yes")
        use_chatgpt = "--chatgpt" in sys.argv or os.getenv("USE_CHATGPT", "").lower() in ("1", "true", "yes")
        
        if use_ptt:
            # Push-to-Talk Modus (mit Taster)
            from .speech_recognition_ptt import run_ptt_live_recognition
            use_vosk = "--vosk" in sys.argv or os.getenv("USE_VOSK", "").lower() in ("1", "true", "yes")
            run_ptt_live_recognition(use_vosk=use_vosk, enable_chatgpt=use_chatgpt)
        else:
            # Kontinuierliche Aufnahme (ohne Taster)
            use_vosk = "--vosk" in sys.argv or os.getenv("USE_VOSK", "").lower() in ("1", "true", "yes")
            
            if use_vosk:
                # Prüfe, ob intelligente mehrsprachige Erkennung verwendet werden soll
                use_smart_multilang = "--smart-multilang" in sys.argv or os.getenv("USE_SMART_MULTILANG", "").lower() in ("1", "true", "yes")
                
                if use_smart_multilang:
                    from .smart_multilang import run_smart_multilang_recognition
                    settings = load_settings()
                    
                    model_path_de = settings.vosk_model_path or "models/vosk-model-de-0.22"
                    model_path_en = getattr(settings, 'vosk_model_path_en', None)
                    
                    run_smart_multilang_recognition(
                        model_path_de=model_path_de,
                        model_path_en=model_path_en,
                        device=settings.audio_input_device,
                        enable_chatgpt=use_chatgpt,
                    )
                else:
                    # Prüfe, ob mehrsprachig verwendet werden soll
                    use_multilang = "--multilang" in sys.argv or os.getenv("USE_MULTILANG", "").lower() in ("1", "true", "yes")
                    
                    if use_multilang:
                        from .speech_recognition_multilang import run_multilang_vosk_recognition
                        settings = load_settings()
                        
                        model_paths = {}
                        if settings.vosk_model_path:
                            model_paths["de"] = settings.vosk_model_path
                        if settings.vosk_model_path_en:
                            model_paths["en"] = settings.vosk_model_path_en
                        
                        mode = "best"
                        if "--combined" in sys.argv:
                            mode = "combined"
                        elif "--all" in sys.argv:
                            mode = "all"
                        
                        run_multilang_vosk_recognition(
                            model_paths=model_paths if model_paths else None,
                            mode=mode,
                            enable_chatgpt=use_chatgpt,
                        )
                    else:
                        from .speech_recognition_vosk import run_live_vosk_recognition
                        settings = load_settings()
                        model_path = settings.vosk_model_path or "models/vosk-model-de-0.22"
                        use_parakeet = True if "--parakeet" in sys.argv else None  # None → USE_PARAKEET
                        run_live_vosk_recognition(
                            model_path, enable_chatgpt=use_chatgpt, use_parakeet=use_parakeet
                        )
            else:
                from .speech_recognition_live import run_live_recognition
                run_live_recognition(enable_chatgpt=use_chatgpt)
        return

    forced_mode = None
    if "--mode" in sys.argv:
        try:
            forced_mode = sys.argv[sys.argv.index("--mode") + 1].strip().lower()
        except Exception:
            forced_mode = None

    settings = load_settings()
    print(f"VoiceChatbox Version: {__version__}")
    # Optional OLED Statusanzeige
    oled = None
    try:
        from .oled_display import OledDisplay
        oled = OledDisplay()
        if oled.init():
            oled.show_ready()
        else:
            oled = None
    except Exception:
        oled = None

    if not settings.use_gpio:
        print("USE_GPIO=false – dieser Build nutzt GPIO für Kontakt/LEDs. Bitte USE_GPIO=true setzen.")
        return

    client = OpenAI(api_key=require_openai_key(settings))
    transcribe_fn = _make_transcribe_fn(settings, client)

    leds = LedStatus(settings.gpio_led_red, settings.gpio_led_yellow, settings.gpio_led_green, enabled=True)
    leds.set(Status.IDLE)

    ptt = PushToTalk(settings.gpio_ptt)

    if forced_mode in ("echo", "chatbox"):
        mode = forced_mode
    else:
        mode = _select_mode_by_voice(transcribe_fn, client, settings, ptt, leds)

    print(f"Modus: {mode}")
    print("Bereit. Kontakt gedrückt halten zum Sprechen. Strg+C zum Beenden.")
    play_status_listening(device=settings.audio_output_device)

    while True:
        try:
            ptt.wait_for_press()
            leds.set(Status.LISTENING)

            wav_bytes = record_while_pressed(lambda: ptt.is_pressed, device=settings.audio_input_device)
            leds.set(Status.THINKING)

            if settings.play_input_before_stt:
                try:
                    play_wav_bytes(wav_bytes, device=settings.audio_output_device, announce=False)
                except Exception as e:
                    print(f"Audio-Playback-Fehler: {e}")
            user_text = transcribe_fn(wav_bytes)

            if not user_text:
                leds.set(Status.IDLE)
                continue

            if mode == "echo":
                answer = user_text
            else:
                chat = client.chat.completions.create(
                    model=settings.model_chat,
                    messages=[
                        {"role": "system", "content": "Du bist ein hilfreicher, knapper Sprachassistent."},
                        {"role": "user", "content": user_text},
                    ],
                )
                answer = (chat.choices[0].message.content or "").strip()

            leds.set(Status.SPEAKING)
            _tts_play(
                client,
                settings.model_tts,
                settings.tts_voice,
                answer,
                output_device=settings.audio_output_device,
                announce_output=False,
            )
            leds.set(Status.IDLE)

        except KeyboardInterrupt:
            leds.set(Status.IDLE)
            print("\nBeendet.")
            break
        except Exception as e:
            print("Fehler:", e)
            leds.blink_error()
            leds.set(Status.IDLE)

if __name__ == "__main__":
    main()
