"""Load only SignalDesk/broker/delivery settings from an explicit local env file."""
import os
from pathlib import Path

KEYS = {
    "ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PIN", "ANGEL_TOTP_SECRET", "ANGEL_PUBLIC_IP", "ANGEL_MAC_ADDRESS",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
    "TELEGRAM_COMMODITIES_CHAT_ID", "TELEGRAM_COMMODITIES_THREAD_ID",
    "TELEGRAM_EQUITIES_CHAT_ID", "TELEGRAM_EQUITIES_THREAD_ID",
    "TELEGRAM_SYSTEM_CHAT_ID", "TELEGRAM_SYSTEM_THREAD_ID",
    "GEMINI_API_KEY", "2nd_GEMINI_API", "premium_api_key",
    "GROQ_API_KEY", "groq_api",
    "EIA_API_KEY", "FRED_API_KEY",
}


def load_environment(path, *, override=False):
    path = Path(path)
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line.startswith("export "):
            line = line[7:]
        key, sep, value = line.partition("=")
        key = key.strip()
        if not sep or not (key in KEYS or key.startswith("SIGNALDESK_")):
            continue
        value = value.strip()
        if value.startswith(('"', "'")) and len(value) > 1:
            quote = value[0]
            value = value[1:value.find(quote, 1)] if quote in value[1:] else value[1:]
        else:
            value = value.split(" #", 1)[0].strip()
        if override or key not in os.environ:
            os.environ[key] = value
