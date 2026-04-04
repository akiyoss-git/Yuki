"""
youtube.py — Юки управляет YouTube через Playwright (CDP).

Команды в диалоге:
  "ютуб" / "открой ютуб"          → открыть YouTube
  "включи видео" / "включи первое" → включить первое видео на странице
  "найди [запрос]"                 → найти и включить по запросу
  "поищи [запрос]"                 → то же самое

Правый клик:
  🎬 Открыть YouTube
  ▶ Включить первое видео
"""

import subprocess
import threading
import time

from core import log

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
    _PLAYWRIGHT_OK = True
except ImportError:
    sync_playwright = None
    PWTimeout = Exception
    _PLAYWRIGHT_OK = False

_CHROMIUM   = r"C:\Users\sawer\AppData\Local\Chromium\Application\chrome.exe"
_DEBUG_PORT = 9222
_DEBUG_URL  = f"http://localhost:{_DEBUG_PORT}"

_OPEN_TRIGGERS   = ("ютуб", "youtube", "открой ютуб", "запусти ютуб", "включи ютуб")
_PLAY_TRIGGERS   = ("включи видео", "включи первое", "поставь видео", "play")
_SEARCH_PREFIXES = ("найди ", "поищи ", "search ")


# ---------------------------------------------------------------------------
# Browser helpers
# ---------------------------------------------------------------------------

def _launch():
    """Запускает Chromium с debug-портом."""
    log.debug("[youtube] запуск Chromium")
    subprocess.Popen([
        _CHROMIUM,
        f"--remote-debugging-port={_DEBUG_PORT}",
        "--new-window",
        "--force-dark-mode",
        "https://youtube.com",
    ])


def _connect(retries: int = 4, delay: float = 1.5):
    """
    Подключается к уже запущенному Chromium через CDP.
    Делает несколько попыток — браузер мог только что открыться.
    Возвращает (playwright_instance, page) или (None, None).
    """
    pw = sync_playwright().start()
    for attempt in range(retries):
        try:
            browser = pw.chromium.connect_over_cdp(_DEBUG_URL)
            contexts = browser.contexts
            if not contexts or not contexts[0].pages:
                raise RuntimeError("no pages")
            page = contexts[0].pages[0]
            log.debug(f"[youtube] подключились, url={page.url!r}")
            return pw, page
        except Exception as e:
            log.debug(f"[youtube] connect attempt {attempt+1}/{retries}: {e}")
            if attempt < retries - 1:
                time.sleep(delay)
    pw.stop()
    return None, None


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

def _play_first(page, api):
    """Кликает на первое видео на текущей странице."""
    try:
        page.wait_for_load_state("domcontentloaded", timeout=15000)
        page.wait_for_selector(
            "ytd-rich-item-renderer, ytd-video-renderer",
            timeout=15000,
        )
        # Получаем заголовок
        title_el = page.locator("#video-title").first
        title = (title_el.text_content() or "").strip()

        # Кликаем по заголовку-ссылке (работает и на главной, и в поиске)
        page.locator("a#video-title").first.click()

        short = title[:40] + ("…" if len(title) > 40 else "")
        api.show_phrase(short or "Включила.", "pleased")

    except PWTimeout:
        log.debug("[youtube] timeout ожидания видео")
        api.show_phrase("Страница не загрузилась.", "deadpan")
    except Exception as e:
        log.debug(f"[youtube] ошибка play_first: {e}")
        api.show_phrase("Что-то пошло не так.", "deadpan")


def _ensure_connected(api):
    """Подключается к браузеру, при необходимости запускает его."""
    pw, page = _connect(retries=1, delay=0)
    if page is not None:
        return pw, page
    # Браузер не открыт — запускаем и ждём
    api.show_phrase("Открываю.", "neutral")
    _launch()
    return _connect(retries=6, delay=2.0)


def _do_play(api):
    pw, page = _ensure_connected(api)
    if page is None:
        api.show_phrase("Не получилось открыть.", "annoyed")
        return
    try:
        _play_first(page, api)
    finally:
        pw.stop()


def _do_search(query: str, api):
    pw, page = _ensure_connected(api)
    if page is None:
        api.show_phrase("Не получилось открыть.", "annoyed")
        return
    try:
        page.goto(f"https://www.youtube.com/results?search_query={query}")
        _play_first(page, api)
    finally:
        pw.stop()


def _bg(fn, *args):
    threading.Thread(target=fn, args=args, daemon=True).start()


# ---------------------------------------------------------------------------
# Mod setup
# ---------------------------------------------------------------------------

def setup(api):
    if not _PLAYWRIGHT_OK:
        log.debug("[youtube] playwright не установлен — модуль отключён")
        return

    @api.on("message")
    def on_message(text: str):
        lower = text.lower().strip()
        log.debug(f"[youtube] message: {text!r}")

        # Открыть YouTube
        if any(t in lower for t in _OPEN_TRIGGERS):
            _open(api)
            return True

        # Поиск: "найди котов" / "поищи lofi"
        # Пропускаем аниме-запросы — их обрабатывает anime.py
        if "аниме" in lower:
            return

        # Пропускаем команды умного дома — их обрабатывает yandex_smart_home.py
        _SMART_HOME_WORDS = ("свет", "лампа", "люстра", "розетка", "чайник",
                             "кондиционер", "обогреватель", "пылесос", "шторы",
                             "яркость", "температура", "сцену", "устройств")
        if any(w in lower for w in _SMART_HOME_WORDS):
            return

        for prefix in _SEARCH_PREFIXES:
            if lower.startswith(prefix):
                query = text[len(prefix):].strip()
                if query:
                    api.show_phrase("Ищу.", "neutral")
                    _bg(_do_search, query, api)
                    return True

        # Включить первое видео на текущей странице
        if any(t in lower for t in _PLAY_TRIGGERS):
            api.show_phrase("Сейчас.", "neutral")
            _bg(_do_play, api)
            return True


def _open(api):
    _launch()
    api.show_phrase("Открываю.", "neutral")
