import asyncio
import threading
from typing import Optional

from core import log

_current_track: Optional[tuple[str, str]] = None  # (artist, title)
_lock = threading.Lock()


async def _fetch() -> Optional[tuple[str, str]]:
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as MediaManager,
        )
        sessions = await MediaManager.request_async()
        session = sessions.get_current_session()
        if not session:
            return None
        info = await session.try_get_media_properties_async()
        title = (info.title or "").strip()
        artist = (info.artist or "").strip()
        if title:
            return (artist, title)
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
