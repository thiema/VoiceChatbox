# Raspberry Pi KI-Chatbox (Sprachassistent)

DIY-Sprachassistent / KI-Chatbox auf Basis eines **Raspberry Pi 5 (16 GB)** mit **ReSpeaker XVF3800 4‑Mic Array (USB)**.
Das System arbeitet sprachbasiert (Sprache rein, Sprache raus) und nutzt Cloud‑KI‑Dienste (z. B. OpenAI/ChatGPT).
Ein externer Monitor ist nicht erforderlich.

> Dieses Repo ist bewusst **dokumentations‑ und praxisorientiert**: erst Hardware + Verdrahtung + Betrieb, dann Code.

---

## Features (Zielbild)

- Push‑to‑Talk per Taster (kein Wake‑Word nötig)
- Sprachaufnahme → Speech‑to‑Text (Cloud, z. B. Whisper via OpenAI)
- Chat‑Antwort (Cloud‑LLM, z. B. OpenAI Chat Completions)
- Sprachausgabe (TTS, Cloud – OpenAI TTS)
- Statusanzeige per **3 LEDs (Rot/Gelb/Grün)** und optional **OLED (I2C, SH1106/SSD1306)**

---

## Projektstruktur

```
VoiceChatbox/
├── README.md
├── requirements.txt
├── .env.example
├── src/
│   ├── main.py                          # CLI-Einstieg, Modusauswahl
│   ├── config.py                        # Settings aus .env
│   ├── speech_recognition_vosk.py       # Live-Erkennung Vosk (Standardbetrieb)
│   ├── speech_recognition_live.py       # Live-Erkennung OpenAI/whisper.cpp
│   ├── speech_recognition_ptt.py        # Push-to-Talk
│   ├── speech_recognition_multilang.py  # Vosk DE+EN
│   ├── smart_multilang.py               # Vosk DE primär, EN für Lehnwörter
│   ├── voice_commands.py                # Wake-/Stopp-Befehle
│   ├── chat_assistant.py                # ChatGPT + TTS + Verlauf
│   ├── sentence_detection.py            # Satzerkennung, Chat-Filter
│   ├── context_correction.py            # Kontext-Wortkorrektur
│   ├── audio_io.py, resample.py         # Audio-Ein/Ausgabe, Resampling
│   ├── led_status.py, gpio_inputs.py, oled_display.py
│   └── *_test.py                        # Hardware-Tests
├── tests/                               # pytest (ohne Hardware)
├── docs/
└── scripts/
    ├── install.sh
    ├── validate_stt_pipeline.py
    └── chatbox.service
```

---

## Schnellstart (kurz)

1. **Raspberry Pi OS (64‑bit) installieren**
2. Repo klonen
3. Installation:
   ```bash
   cd VoiceChatbox
   bash scripts/install.sh
   ```
4. Konfiguration:
   ```bash
   cp .env.example .env
   nano .env
   ```
5. Starten:
   ```bash
   source .venv/bin/activate
   python -m src.main
   ```

**Live-Spracherkennung mit Laufband-Anzeige:**
```bash
# Kontinuierliche Aufnahme (ohne Taster)
python -m src.main --live-recognition
python -m src.main --live-recognition --vosk  # Mit Vosk
python -m src.main --live-recognition --chatgpt  # Sendet an ChatGPT + TTS

# Push-to-Talk (mit Taster)
python -m src.main --live-recognition --ptt
python -m src.main --live-recognition --ptt --vosk  # Mit Vosk
python -m src.main --live-recognition --ptt --chatgpt  # ChatGPT + TTS

# Intelligente mehrsprachige Erkennung (DE primär, EN nur für bestimmte Wörter) - NEU!
python -m src.main --live-recognition --vosk --smart-multilang

# Mehrsprachig (Deutsch + Englisch) - Standard
python -m src.main --live-recognition --vosk --multilang
python -m src.main --live-recognition --vosk --multilang --combined  # Kombiniert
python -m src.main --live-recognition --ptt --vosk --multilang  # Push-to-Talk mehrsprachig
```

Siehe **docs/multilang-setup.md** für Setup-Anleitung (Standard-Mehrsprachig).
Siehe **docs/smart-multilang.md** für intelligente mehrsprachige Erkennung (DE primär, EN nur für bestimmte Wörter).

**Tests (ohne Hardware):**
```bash
pip install -r requirements-dev.txt
python -m pytest tests
python -m pyflakes src
```

**Taster-Test (GPIO17, Pin 11):**
```bash
python -m src.main --test-button
# Oder direkt:
python -m src.button_test
```

Siehe **docs/whisper-setup.md** für Whisper-Setup (OpenAI API).
Siehe **docs/vosk-setup.md** für Vosk-Setup (lokal, offline).
Siehe **docs/semantic-sentences.md** für **semantische Satzerkennung** (Satzgrenzen, Satztyp, Sentiment).
Siehe **docs/context-correction.md** für **kontext-basierte Wortkorrektur** (Kontext-Erkennung, Wort-Korrektur).

Für Autostart siehe **docs/software.md**.

---

## Dokumentation

- **docs/hardware.md** – Hardwareliste & Hinweise
- **docs/wiring.md** – Verdrahtungsübersicht
- **docs/gpio-mapping.md** – GPIO‑Belegung (Taster, LED, OLED)
- **docs/software.md** – Installation, Audio‑Setup, Autostart (systemd)
- **docs/audio-setup.md** – **Audio-Setup & Test-Anleitung** (Mikrofon & Lautsprecher)
- **docs/pcm5122-pinout.md** – **PCM5122 GPIO Pinout & Anschluss** (grafische Darstellung)
- **docs/whisper-setup.md** – **Whisper-Setup (OpenAI API)** – Spracherkennung mit Whisper
- **docs/vosk-setup.md** – **Vosk-Setup (lokal, offline)** – Lokale Spracherkennung
- **docs/semantic-sentences.md** – **Semantische Satzerkennung** – Satzgrenzen, Satztyp, Sentiment-Analyse
- **docs/context-correction.md** – **Kontext-basierte Wortkorrektur** – Kontext-Erkennung, Wort-Korrektur
- **docs/smart-multilang.md** – **Intelligente mehrsprachige Erkennung** – DE primär, EN nur für bestimmte Wörter
- **docs/troubleshooting.md** – typische Fehler & Lösungen

---

## Sicherheit / Betriebshinweise

- Verstärker **nicht** aus GPIO‑Pins speisen.
- Alle Module müssen eine **gemeinsame Masse (GND)** haben.
- Erst mit niedriger Lautstärke testen, Mikrofon & Lautsprecher räumlich trennen (Echo).

---

## Lizenz

MIT (kannst du bei Bedarf ergänzen).
