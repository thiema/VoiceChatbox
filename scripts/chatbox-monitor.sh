#!/usr/bin/env bash
# Shows the most important VoiceChatbox states (written by src/status_monitor.py).
# Started in a terminal window by scripts/chatbox-monitor.desktop (desktop autostart).
PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
STATUS_LOG="${STATUS_LOG_PATH:-data/status.log}"
case "$STATUS_LOG" in /*) ;; *) STATUS_LOG="$PROJECT_DIR/$STATUS_LOG" ;; esac

printf '\033]0;VoiceChatbox Status\007'
echo "VoiceChatbox – Statusmonitor  (Fenster schließen beendet nur die Anzeige)"
echo "Dienst: $(systemctl is-active chatbox 2>/dev/null || echo unbekannt)   Log: $STATUS_LOG"
echo "Vollständiges Log: journalctl -u chatbox -f"
echo "------------------------------------------------------------------------"
mkdir -p "$(dirname "$STATUS_LOG")"
touch "$STATUS_LOG"
exec tail -n 30 -F "$STATUS_LOG"
