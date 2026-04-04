"""
commands.py — голосовые / текстовые команды Юки.

Слушает @api.on("message") — перехватывает команды до LLM.
Возвращает True → Юки не отвечает голосом, только реакция мода.

Команды:
  громче / тише                       → системная громкость (pycaw)
  пауза / играй / следующий / назад   → медиа-клавиши (keyboard)
  включи помодоро / стоп помодоро     → помодоро таймер
  открой [сайт / приложение]          → браузер или subprocess
  иду спать / ночи                    → api.go_sleep() (дублирует goodnight.py если не загружен)

Примечание: ютуб и аниме обрабатываются в youtube.py и anime.py.
"""

import re
import subprocess
import threading
import webbrowser
from typing import Optional

from core import log

# ---------------------------------------------------------------------------
# Громкость
# ---------------------------------------------------------------------------

def _volume_delta(delta: float) -> bool:
    """Изменяет системную громкость на delta (-1.0..1.0). Возвращает успех."""
    try:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices   = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol       = interface.QueryInterface(IAudioEndpointVolume)
        current   = vol.GetMasterVolumeLevelScalar()
        vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, current + delta)), None)
        log.debug(f"[commands] громкость: {max(0.0, min(1.0, current + delta)):.0%}")
        return True
    except Exception as e:
        log.debug(f"[commands] ошибка громкости: {e}")
        return False


def _volume_set(level: float) -> bool:
    try:
        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        devices   = AudioUtilities.GetSpeakers()
        interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        vol       = interface.QueryInterface(IAudioEndpointVolume)
        vol.SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
        return True
    except Exception as e:
        log.debug(f"[commands] ошибка установки громкости: {e}")
        return False


# ---------------------------------------------------------------------------
# Медиа-клавиши
# ---------------------------------------------------------------------------

def _media(action: str) -> bool:
    try:
        import keyboard
        keys = {
            "play_pause": "play/pause media",
            "next":       "next track",
            "prev":       "previous track",
        }
        if action in keys:
            keyboard.send(keys[action])
            return True
    except Exception as e:
        log.debug(f"[commands] ошибка медиа: {e}")
    return False


# ---------------------------------------------------------------------------
# Открыть URL / приложение
# ---------------------------------------------------------------------------

_URLS: dict[str, str] = {
    "музыку":        "https://music.yandex.ru",
    "яндекс музыку": "https://music.yandex.ru",
    "spotify":       "https://open.spotify.com",
    "кинопоиск":     "https://kinopoisk.ru",
    "нетфликс":      "https://netflix.com",
    "твич":          "https://twitch.tv",
    "twitch":        "https://twitch.tv",
    "редит":         "https://reddit.com",
    "reddit":        "https://reddit.com",
    "github":        "https://github.com",
    "гитхаб":        "https://github.com",
    "гугл":          "https://google.com",
    "google":        "https://google.com",
}

_APPS: dict[str, str] = {
    "телеграм":  "telegram.exe",
    "telegram":  "telegram.exe",
    "блокнот":   "notepad.exe",
    "проводник": "explorer.exe",
    "vscode":    "code",
    "код":       "code",
}

def _open_what(what: str, api) -> Optional[str]:
    """Открывает URL или приложение по ключевому слову. Возвращает что открыли или None."""
    w = what.strip().lower()
    for key, url in _URLS.items():
        if key in w:
            webbrowser.open(url)
            return key
    for key, exe in _APPS.items():
        if key in w:
            subprocess.Popen(exe, shell=True, creationflags=subprocess.CREATE_NO_WINDOW)
            return key
    return None


# ---------------------------------------------------------------------------
# Помодоро
# ---------------------------------------------------------------------------

def _pomo_start(api) -> bool:
    if api.is_pomo_running:
        api.show_phrase("Уже идёт.", "deadpan")
        return True
    app = api._app
    app.root.after(0, app._pomo_start_work)
    api.show_phrase("Запустила.", "neutral")
    return True


def _pomo_stop(api) -> bool:
    if not api.is_pomo_running:
        return False
    app = api._app
    def _do():
        app._pomo_running = False
        if getattr(app, "_pomo_tick_job", None):
            app.root.after_cancel(app._pomo_tick_job)
    app.root.after(0, _do)
    api.show_phrase("Остановила.", "neutral")
    return True


def _pomo_pause(api) -> bool:
    app = api._app
    def _do():
        app._pomo_paused = not getattr(app, "_pomo_paused", False)
        state = "пауза" if app._pomo_paused else "продолжаю"
        api.show_phrase(state.capitalize() + ".", "neutral")
    app.root.after(0, _do)
    return True


# ---------------------------------------------------------------------------
# Паттерны → обработчики
# ---------------------------------------------------------------------------

def _handle(text: str, api) -> bool:
    """Обрабатывает команду. Возвращает True если команда выполнена."""
    t = text.strip().lower()

    # --- Громкость ---
    m = re.search(r"\b(?P<d>громче|тише)\b", t)
    if m:
        delta = 0.12 if m.group("d") == "громче" else -0.12
        _volume_delta(delta)
        return True

    m = re.search(r"громкость\s+(?P<n>\d+)", t)
    if m:
        _volume_set(int(m.group("n")) / 100)
        return True

    m = re.search(r"(?:выключи|убери|без)\s+звук", t)
    if m:
        _volume_set(0.0)
        return True

    # --- Медиа ---
    if re.search(r"\bпауза\b|\bpausa\b|поставь на паузу|останови (музыку|трек|плеер)", t):
        _media("play_pause")
        return True
    if re.search(r"\bиграй\b|\bplay\b|продолжи (музыку|трек)|возобнови", t):
        _media("play_pause")
        return True
    if re.search(r"следующий (трек|песня|песню)?|следующая (песня)?|дальше|next", t):
        _media("next")
        return True
    if re.search(r"предыдущий (трек|песня)?|предыдущая|назад (трек|песня)?|back", t):
        _media("prev")
        return True

    # --- Помодоро ---
    if re.search(r"(включи|старт|начни|запусти|поставь)\s+(помодоро|pomodoro|таймер|timer)", t):
        return _pomo_start(api)
    if re.search(r"(помодоро|pomodoro|таймер)\s+(старт|start|включи)", t):
        return _pomo_start(api)
    if re.search(r"(выключи|стоп|останови|хватит|отмени)\s+(помодоро|pomodoro|таймер|timer)", t):
        return _pomo_stop(api)
    if re.search(r"(помодоро|pomodoro|таймер)\s+(стоп|stop|выключи|отмени)", t):
        return _pomo_stop(api)
    if re.search(r"(пауза)\s+(помодоро|pomodoro|таймер)|помодоро\s+(пауза|pause)", t):
        return _pomo_pause(api)

    # --- Открыть (не ютуб/аниме/умный дом — они в своих модах) ---
    _SMART_HOME_WORDS = (
        "свет", "лампа", "люстра", "бра", "торшер", "подсветка",
        "розетку", "розетка", "чайник", "кондиционер", "обогреватель",
        "увлажнитель", "пылесос", "шторы", "замок", "колонку", "телевизор",
    )
    m = re.search(r"(открой|включи|запусти|зайди на)\s+(?P<what>.+)", t)
    if m:
        what = m.group("what")
        if not re.search(r"ютуб|youtube|аниме|anime|anilibria", what):
            if not any(w in what for w in _SMART_HOME_WORDS):
                result = _open_what(what, api)
                if result:
                    api.show_phrase("Открываю.", "neutral")
                    return True

    return False


# ---------------------------------------------------------------------------
# Mod setup
# ---------------------------------------------------------------------------

def setup(api):
    log.debug("[commands] загружен")

    @api.on("message")
    def on_message(text: str):
        return _handle(text, api) or None
