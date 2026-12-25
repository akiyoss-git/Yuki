"""Явные команды рабочего стола. Не интерпретируем произвольный текст."""
import re

_COMMANDS = {
    "что играет": "track",
    "что сейчас играет": "track",
    "включи радио": "radio_on",
    "выключи радио": "radio_off",
    "только текст": "mute",
    "включи голос": "unmute",
    "тихий режим": "quiet",
    "верни реплики": "resume",
    "начни помодоро": "focus",
    "пауза помодоро": "pause_focus",
    "продолжи помодоро": "resume_focus",
    "останови помодоро": "stop_focus",
    "помощь": "help",
}


def parse(message):
    text = " ".join(message.strip().casefold().split()).rstrip("?!.,…")
    if text.startswith("/"):
        text = text[1:].strip()
    elif re.match(r"^юки[,! ]", text):
        text = text[3:].lstrip(",! ")
    else:
        return None
    return _COMMANDS.get(text)
