import ctypes
import ctypes.wintypes
import time

from config import (
    BROWSER_BLACKLIST,
    MUSIC_KEYWORDS,
    WATCH_EXES,
    WATCH_SITES,
    WORK_EXES,
    WORK_TITLE_KEYWORDS,
)

# Отслеживаем когда пользователь переключился в текущее окно
_last_window_key: str = ""
_window_since: float = time.monotonic()


def get_foreground_info() -> tuple[str, str]:
    """Возвращает (заголовок окна, имя exe) активного окна, оба в нижнем регистре."""
    try:
        hwnd = ctypes.windll.user32.GetForegroundWindow()
        length = ctypes.windll.user32.GetWindowTextLengthW(hwnd)
        buf = ctypes.create_unicode_buffer(length + 1)
        ctypes.windll.user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.lower()

        pid = ctypes.wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h_proc = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
        exe = ""
        if h_proc:
            exe_buf = ctypes.create_unicode_buffer(512)
            exe_size = ctypes.wintypes.DWORD(512)
            ctypes.windll.kernel32.QueryFullProcessImageNameW(
                h_proc, 0, exe_buf, ctypes.byref(exe_size)
            )
            ctypes.windll.kernel32.CloseHandle(h_proc)
            exe = exe_buf.value.lower().replace("\\", "/").split("/")[-1]

        return title, exe
    except Exception:
        return "", ""


def get_window_minutes(title: str, exe: str) -> int:
    """Возвращает сколько минут пользователь находится в текущем окне.
    Сбрасывается при смене окна (по exe + первые 40 символов заголовка)."""
    global _last_window_key, _window_since
    key = f"{exe}|{title[:40]}"
    if key != _last_window_key:
        _last_window_key = key
        _window_since = time.monotonic()
    elapsed = int((time.monotonic() - _window_since) / 60)
    return elapsed


def detect_context(title: str, exe: str = "") -> str:
    """Определяет контекст активного окна через LLM-классификатор."""
    from core.context_classifier import classify

    if not title and not exe:
        return "idle"

    window_minutes = get_window_minutes(title, exe)
    return classify(title, exe, window_minutes)
