import asyncio
import threading
from typing import Optional

from core import log

_current_track: Optional[tuple[str, str]] = None  # (artist, title)
_lock = threading.Lock()


_PRIORITY_SOURCES = ("yandex", "яндекс", "яндекс.музыка")
_SKIP_SOURCES     = ("youtube", "chrome", "chromium", "msedge", "firefox")


async def _fetch() -> Optional[tuple[str, str]]:
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager,
            GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
        )
        sessions = await MediaManager.request_async()
        all_sessions = list(sessions.get_sessions())

        if not all_sessions:
            return None

        preferred: list = []   # Яндекс
        neutral:   list = []   # всё остальное кроме YouTube
        fallback:  list = []   # YouTube / браузер

        for s in all_sessions:
            app_id = (s.source_app_user_model_id or "").lower()
            is_priority = any(k in app_id for k in _PRIORITY_SOURCES)
            is_skip     = any(k in app_id for k in _SKIP_SOURCES)

            if is_priority:
                preferred.append(s)
            elif is_skip:
                fallback.append(s)
            else:
                neutral.append(s)

        log.debug(
            f"[music] sessions: preferred={len(preferred)}"
            f" neutral={len(neutral)} fallback={len(fallback)}"
        )

        for s in preferred + neutral + fallback:
            try:
                if s.get_playback_info().playback_status != Status.PLAYING:
                    continue
                info = await s.try_get_media_properties_async()
                title  = (info.title  or "").strip()
                artist = (info.artist or "").strip()
                if title:
                    return (artist, title)
            except Exception:
                continue

    except Exception as e:
        log.debug(f"[music] fetch error: {e}")
    return None


def _poll() -> None:
    global _current_track
    result = asyncio.run(_fetch())
    with _lock:
        _current_track = result
    log.debug(f"[music] current track: {result}")


def get_current_track() -> Optional[tuple[str, str]]:
    """Возвращает (artist, title) текущего трека или None."""
    with _lock:
        return _current_track


def start_polling(root, interval_ms: int = 30_000, on_tick=None) -> None:
    """Запускает фоновый поллинг треков. root — tkinter root для планирования.
    on_tick(track) вызывается после каждого опроса (track может быть None)."""

    def _poll_and_notify():
        _poll()
        if on_tick:
            on_tick(_current_track)

    threading.Thread(target=_poll_and_notify, daemon=True).start()

    def _schedule():
        threading.Thread(target=_poll_and_notify, daemon=True).start()
        root.after(interval_ms, _schedule)

    root.after(interval_ms, _schedule)
