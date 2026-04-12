"""
BackendScheduler — замена root.after() для backend-режима без Tkinter.

В Phase 0 делегирует к реальному root.after() (полная обратная совместимость).
В Phase 3+ работает через asyncio event loop (без Tkinter).

Использование в миксинах:
    self._sched.after(1000, self._pomo_tick)   # вместо self.root.after(...)
    job = self._sched.after(500, fn)
    self._sched.cancel(job)                    # вместо self.root.after_cancel(...)
"""
from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Callable, Optional, Union

log = logging.getLogger("yuki.scheduler")


class _TkProxy:
    """Phase 0/1: тонкая обёртка над Tkinter root — делегирует after/after_cancel."""

    def __init__(self, root: Any) -> None:
        self._root = root

    def after(self, delay_ms: int, fn: Callable, *args) -> str:
        return self._root.after(delay_ms, fn, *args)

    def cancel(self, job_id: str) -> None:
        if job_id:
            try:
                self._root.after_cancel(job_id)
            except Exception:
                pass

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        pass  # TkProxy не использует asyncio loop


class _AsyncProxy:
    """Phase 3+: asyncio-based scheduler — не требует Tkinter.

    Все вызовы after() безопасны из любого потока:
    - Если вызов из asyncio loop thread — schedule_loop.call_later() напрямую
    - Если вызов из другого потока — loop.call_soon_threadsafe(loop.call_later, ...)
    """

    def __init__(self) -> None:
        self._jobs: dict[int, Union[asyncio.TimerHandle, None]] = {}
        self._lock = threading.Lock()
        self._counter = 0
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Устанавливает event loop. Должен быть вызван из startup hook uvicorn."""
        self._loop = loop

    def _get_loop(self) -> Optional[asyncio.AbstractEventLoop]:
        """Возвращает loop: сначала сохранённый, потом текущий running."""
        if self._loop and self._loop.is_running():
            return self._loop
        try:
            loop = asyncio.get_running_loop()
            return loop
        except RuntimeError:
            return None

    def after(self, delay_ms: int, fn: Callable, *args) -> str:
        loop = self._get_loop()

        with self._lock:
            self._counter += 1
            job_id = self._counter

        def _call():
            with self._lock:
                self._jobs.pop(job_id, None)
            try:
                fn(*args)
            except Exception as e:
                log.debug(f"[scheduler] error in job {job_id}: {e}")

        if loop is None:
            # Нет running loop — последний резерв через threading.Timer.
            # Логируем предупреждение, т.к. это может означать гонку при инициализации.
            log.warning(
                f"[scheduler] asyncio loop не найден для job {job_id}, "
                "используем threading.Timer (возможна гонка состояния)"
            )
            t = threading.Timer(delay_ms / 1000.0, _call)
            t.daemon = True
            with self._lock:
                self._jobs[job_id] = t  # Timer тоже имеет .cancel() — отменяем корректно
            t.start()
            return str(job_id)

        try:
            running_loop = asyncio.get_running_loop()
        except RuntimeError:
            running_loop = None

        if running_loop is loop:
            # Вызов из asyncio потока — напрямую
            handle = loop.call_later(delay_ms / 1000.0, _call)
            with self._lock:
                self._jobs[job_id] = handle
        else:
            # Вызов из стороннего потока (TG, STT callbacks и т.п.)
            # call_soon_threadsafe ставит _schedule_in_loop в очередь loop,
            # handle создаётся уже внутри loop.
            # Гонка cancel: если cancel() вызван до _schedule_in_loop —
            # job_id уже удалён из _jobs; _schedule_in_loop обнаружит это и
            # немедленно отменит только что созданный handle.
            with self._lock:
                self._jobs[job_id] = None  # placeholder до выполнения _schedule_in_loop

            def _schedule_in_loop():
                h = loop.call_later(delay_ms / 1000.0, _call)
                with self._lock:
                    if job_id in self._jobs:
                        # job ещё актуален — сохраняем handle
                        self._jobs[job_id] = h
                    else:
                        # cancel() уже вызван пока мы ждали в очереди — отменяем
                        h.cancel()

            loop.call_soon_threadsafe(_schedule_in_loop)

        return str(job_id)

    def cancel(self, job_id: str) -> None:
        if not job_id:
            return
        try:
            jid = int(job_id)
        except (ValueError, TypeError):
            return
        with self._lock:
            handle = self._jobs.pop(jid, None)
        if handle is not None:
            handle.cancel()


class SchedulerProxy:
    """
    Прокси-объект, совместимый с интерфейсом tkinter root.
    Поддерживает .after(ms, fn) и .after_cancel(job_id).

    Используется в BackendApp вместо tk.Tk() — все self.root.after()
    в миксинах продолжают работать без изменений через asyncio.
    """

    def __init__(self, scheduler: "BackendScheduler") -> None:
        self._sched = scheduler

    def after(self, delay_ms: int, fn: Callable, *args) -> str:
        return self._sched.after(delay_ms, fn, *args)

    def after_cancel(self, job_id: Optional[str]) -> None:
        self._sched.cancel(job_id)

    # Заглушки для редких вызовов tkinter API из модов
    def protocol(self, *args, **kwargs) -> None:
        pass

    def destroy(self) -> None:
        pass

    def mainloop(self) -> None:
        pass

    def winfo_pointerx(self) -> int:
        return 0

    def winfo_pointery(self) -> int:
        return 0


class BackendScheduler:
    """
    Унифицированный планировщик.

    Если передан `root` (Tkinter) — делегирует к нему (Phase 0/1/2).
    Если root=None — использует asyncio (Phase 3+ headless).
    """

    def __init__(self, root: Any = None) -> None:
        if root is not None:
            self._impl: Union[_TkProxy, _AsyncProxy] = _TkProxy(root)
        else:
            self._impl = _AsyncProxy()

    def set_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        """Передаёт asyncio loop в _AsyncProxy. Вызывать из uvicorn startup."""
        self._impl.set_loop(loop)

    def after(self, delay_ms: int, fn: Callable, *args) -> str:
        return self._impl.after(delay_ms, fn, *args)

    def cancel(self, job_id: Optional[str]) -> None:
        if job_id:
            self._impl.cancel(job_id)

    # Алиас для совместимости со старым кодом, который мог вызывать after_cancel
    def after_cancel(self, job_id: Optional[str]) -> None:
        self.cancel(job_id)
