"""
anime.py — Юки открывает аниме на anilibria.top через Playwright (CDP).

Команды в диалоге:
  "аниме" / "открой аниме"          → открыть anilibria.top
  "найди аниме [название]"           → найти и открыть
  "поищи аниме [название]"           → то же
  "включи аниме [название]"          → то же

Правый клик:
  📺 Открыть аниме
"""

import json
import subprocess
import threading
import time
import urllib.parse
import urllib.request

from core import log

try:
    from playwright.sync_api import sync_playwright

    _PLAYWRIGHT_OK = True
except ImportError:
    sync_playwright = None
    _PLAYWRIGHT_OK = False

_CHROMIUM = r"C:\Users\sawer\AppData\Local\Chromium\Application\chrome.exe"
_DEBUG_PORT = 9222
_DEBUG_URL = f"http://localhost:{_DEBUG_PORT}"
_ANIME_URL = "https://anilibria.top/"
_API_SEARCH = "https://anilibria.top/api/v1/anime/catalog/releases?limit=1&f[search]={}"

_OPEN_TRIGGERS = (
    "открой аниме",
    "запусти аниме",
    "включи аниме",
    "включай аниме",
    "anilibria",
)
_RANDOM_TRIGGERS = (
    "случайное аниме",
    "случайный аниме",
    "рандомное аниме",
    "рандом аниме",
)
_SEARCH_PREFIXES = (
    "найди аниме ",
    "поищи аниме ",
    "включи аниме ",
    "включай аниме ",
    "открой аниме ",
)

# Слова, которые говорят что это разговор, а не команда
_CHAT_WORDS = (
    "?",
    "что ",
    "как ",
    "почему ",
    "когда ",
    "где ",
    "зачем ",
    "какое",
    "какой",
    "какая",
    "расскажи",
    "объясни",
    "посоветуй",
    "рекомендуй",
    "нравится",
    "смотрел",
    "смотрела",
    "знаешь",
    "слышала",
    "видела",
    "любишь",
    "лучше",
    "хорошее",
    "топ ",
    "список",
    "стоит ли",
    "советуешь",
)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def _api_search(query: str):
    """Возвращает (alias, title) первого результата или (None, None)."""
    url = _API_SEARCH.format(urllib.parse.quote(query))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=8).read())
        items = data.get("data", [])
        if items:
            alias = items[0].get("alias", "")
            title = items[0].get("name", {}).get("main", alias)
            return alias, title
    except Exception as e:
        log.debug(f"[anime] api search error: {e}")
    return None, None


def _api_random():
    """Возвращает (alias, title) случайного аниме или (None, None)."""
    req = urllib.request.Request(
        "https://anilibria.top/api/v1/anime/releases/random",
        headers={"User-Agent": "Mozilla/5.0"},
    )
    try:
        data = json.loads(urllib.request.urlopen(req, timeout=8).read())
        item = data[0] if isinstance(data, list) and data else data
        alias = item.get("alias", "")
        title = item.get("name", {}).get("main", alias)
        return alias, title
    except Exception as e:
        log.debug(f"[anime] api random error: {e}")
    return None, None


# ---------------------------------------------------------------------------
# Browser helpers (shared Chromium on port 9222)
# ---------------------------------------------------------------------------


def _launch(url: str = _ANIME_URL):
    log.debug(f"[anime] запуск Chromium → {url}")
    subprocess.Popen(
        [
            _CHROMIUM,
            f"--remote-debugging-port={_DEBUG_PORT}",
            "--new-window",
            "--force-dark-mode",
            url,
        ]
    )


def _connect(retries: int = 4, delay: float = 1.5):
    pw = sync_playwright().start()
    for attempt in range(retries):
        try:
            browser = pw.chromium.connect_over_cdp(_DEBUG_URL)
            contexts = browser.contexts
            if not contexts or not contexts[0].pages:
                raise RuntimeError("no pages")
            page = contexts[0].pages[0]
            log.debug(f"[anime] подключились, url={page.url!r}")
            return pw, page
        except Exception as e:
            log.debug(f"[anime] connect attempt {attempt + 1}/{retries}: {e}")
            if attempt < retries - 1:
                time.sleep(delay)
    pw.stop()
    return None, None


def _ensure_connected(api):
    pw, page = _connect(retries=1, delay=0)
    if page is not None:
        return pw, page
    api.show_phrase("Открываю.", "neutral")
    _launch()
    return _connect(retries=6, delay=2.0)


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------


def _do_random(api):
    alias, title = _api_random()
    if not alias:
        api.show_phrase("Не нашла ничего.", "deadpan")
        return
    log.debug(f"[anime] random: {alias!r} — {title!r}")
    _do_search_by_alias(alias, title, api)


def _do_open(api):
    _launch()
    api.show_phrase("Открываю.", "neutral")


def _do_search_by_alias(alias: str, title: str, api):
    episodes_url = f"https://anilibria.top/anime/releases/release/{alias}/episodes"
    log.debug(f"[anime] navigate → {episodes_url}")

    pw, page = _ensure_connected(api)
    if page is None:
        api.show_phrase("Не получилось открыть.", "annoyed")
        return
    try:
        page.goto(episodes_url)
        page.wait_for_load_state("domcontentloaded")
        page.wait_for_selector("a[href*='/anime/video/episode/']", timeout=15000)
        page.click("a[href*='/anime/video/episode/']")
        page.wait_for_selector("video", timeout=20000)
        page.evaluate("document.querySelector('video').play()")
        short = title[:40] + ("…" if len(title) > 40 else "")
        api.show_phrase(short or "Включила.", "pleased")
    except Exception as e:
        log.debug(f"[anime] error: {e}")
        api.show_phrase("Что-то пошло не так.", "deadpan")
    finally:
        pw.stop()


def _do_search(query: str, api):
    alias, title = _api_search(query)
    if not alias:
        api.show_phrase("Не нашла такого.", "deadpan")
        return
    _do_search_by_alias(alias, title, api)


def _bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


# ---------------------------------------------------------------------------
# Public API for intent classifier
# ---------------------------------------------------------------------------


def search_and_play(query: str) -> None:
    """Публичный API для поиска аниме по названию."""
    from server.backend_app import get_backend_app
    _app_instance = get_backend_app()

    if _app_instance is None:
        return

    api = type(
        "MockAPI",
        (),
        {
            "show_phrase": lambda self, s, e: _app_instance._show_phrase(s, e),
        },
    )()
    _bg(_do_search, query, api)


def play_random() -> None:
    """Публичный API для случайного аниме."""
    from server.backend_app import get_backend_app
    _app_instance = get_backend_app()

    if _app_instance is None:
        return

    api = type(
        "MockAPI",
        (),
        {
            "show_phrase": lambda self, s, e: _app_instance._show_phrase(s, e),
        },
    )()
    _bg(_do_random, api)


# ---------------------------------------------------------------------------
# Mod setup
# ---------------------------------------------------------------------------


def setup(api):
    if not _PLAYWRIGHT_OK:
        log.debug("[anime] playwright не установлен — модуль отключён")
        return

    @api.on("message")
    def on_message(text: str):
        lower = text.lower().strip()
        log.debug(f"[anime] message: {text!r}")

        # Случайное аниме
        if any(t in lower for t in _RANDOM_TRIGGERS):
            api.show_phrase("Сейчас найду что-нибудь.", "neutral")
            _bg(_do_random, api)
            return True

        # Поиск: "найди аниме наруто" / "включи аниме ванпис"
        for prefix in _SEARCH_PREFIXES:
            if lower.startswith(prefix):
                query = text[len(prefix) :].strip()
                if query:
                    api.show_phrase("Ищу.", "neutral")
                    _bg(_do_search, query, api)
                    return True

        # Если сообщение — явный разговор об аниме, не перехватываем
        if "аниме" in lower and any(w in lower for w in _CHAT_WORDS):
            return

        # Открыть сайт: "открой аниме" / "включи аниме" / "аниме" (короткая команда)
        if any(t in lower for t in _OPEN_TRIGGERS):
            _bg(_do_open, api)
            return True

        # Голое слово "аниме" как команда — только если сообщение не длиннее 2 слов
        if "аниме" in lower.split() and len(lower.split()) <= 2:
            _bg(_do_open, api)
            return True
