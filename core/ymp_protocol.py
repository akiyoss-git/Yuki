"""
Yuki Mod Protocol (YMP) — Базовые классы и протоколы.

Универсальная система модулей с поддержкой:
- Кастомных хуков
- Источников данных (Sources)
- Действий (Actions)
- Контекста для модулей
"""

from __future__ import annotations

import threading
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple, TypeVar
from pathlib import Path

from core import log

# ---------------------------------------------------------------------------
# Type variables
# ---------------------------------------------------------------------------

T = TypeVar('T')
HookCallback = Callable[..., Any]


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class YMPHook:
    """
    Дескриптор хука.
    
    Attributes:
        name: Имя хука
        arg_types: Ожидаемые типы аргументов (tuple)
        description: Описание хука
        priority: Приоритет выполнения (0 = нормальный, >0 = раньше, <0 = позже)
        filters: Список фильтров для хука
    """
    name: str
    arg_types: Tuple[type, ...] = field(default_factory=tuple)
    description: str = ""
    priority: int = 0
    filters: List[HookFilter] = field(default_factory=list)
    
    def validate_args(self, *args) -> bool:
        """Проверяет типы аргументов."""
        if not self.arg_types:
            return True  # Без типизации
        
        if len(args) != len(self.arg_types):
            log.debug(f"[ymp] mismatch args count: expected {len(self.arg_types)}, got {len(args)}")
            return False
        
        for arg, expected_type in zip(args, self.arg_types):
            if not isinstance(arg, expected_type):
                log.debug(f"[ymp] type mismatch: expected {expected_type}, got {type(arg)}")
                return False
        
        return True


@dataclass
class YMPContext:
    """
    Контекст для модулей — общее хранилище данных.
    
    Attributes:
        data: Словарь с данными
        lock: Lock для потокобезопасности
    """
    data: Dict[str, Any] = field(default_factory=dict)
    lock: threading.RLock = field(default_factory=threading.RLock)
    
    def get(self, key: str, default: Any = None) -> Any:
        """Получить значение из контекста."""
        with self.lock:
            return self.data.get(key, default)
    
    def set(self, key: str, value: Any) -> None:
        """Установить значение в контексте."""
        with self.lock:
            self.data[key] = value
    
    def delete(self, key: str) -> bool:
        """Удалить значение из контекста."""
        with self.lock:
            if key in self.data:
                del self.data[key]
                return True
            return False
    
    def has(self, key: str) -> bool:
        """Проверить наличие ключа."""
        with self.lock:
            return key in self.data
    
    def clear(self) -> None:
        """Очистить контекст."""
        with self.lock:
            self.data.clear()
    
    def to_dict(self) -> Dict[str, Any]:
        """Вернуть копию данных."""
        with self.lock:
            return self.data.copy()


# ---------------------------------------------------------------------------
# Hook Filters
# ---------------------------------------------------------------------------

class HookFilter(ABC):
    """Базовый класс для фильтров хуков."""
    
    @abstractmethod
    def match(self, *args, **kwargs) -> bool:
        """Проверяет соответствие фильтру."""
        pass


class SubstringFilter(HookFilter):
    """Фильтр по подстроке (case-insensitive)."""
    
    def __init__(self, substring: str, arg_index: int = 0):
        self.substring = substring.lower()
        self.arg_index = arg_index
    
    def match(self, *args, **kwargs) -> bool:
        if len(args) <= self.arg_index:
            return False
        return self.substring in str(args[self.arg_index]).lower()


class RegexFilter(HookFilter):
    """Фильтр по regex."""
    
    def __init__(self, pattern: str, arg_index: int = 0):
        import re
        self.pattern = re.compile(pattern, re.IGNORECASE)
        self.arg_index = arg_index
    
    def match(self, *args, **kwargs) -> bool:
        if len(args) <= self.arg_index:
            return False
        return bool(self.pattern.search(str(args[self.arg_index])))


class FunctionFilter(HookFilter):
    """Фильтр по функции."""
    
    def __init__(self, predicate: Callable[..., bool]):
        self.predicate = predicate
    
    def match(self, *args, **kwargs) -> bool:
        try:
            return bool(self.predicate(*args, **kwargs))
        except Exception:
            return False


# ---------------------------------------------------------------------------
# Sources
# ---------------------------------------------------------------------------

class YMPSource(ABC):
    """
    Базовый класс для источников данных.
    
    Источник — это компонент который генерирует события для хуков.
    Примеры: webhook, polling API, WebSocket, file watch, etc.
    """
    
    def __init__(self, name: str = ""):
        self.name = name or self.__class__.__name__
        self._running = False
        self._trigger_callback: Optional[Callable] = None
    
    def set_trigger(self, callback: Callable) -> None:
        """
        Устанавливает callback для триггера хука.
        
        Вызывается YMP Registry при регистрации источника.
        """
        self._trigger_callback = callback
    
    def trigger(self, hook_name: str, *args, **kwargs) -> None:
        """
        Триггерит хук с данными.
        
        Args:
            hook_name: Имя хука
            *args: Аргументы хука
            **kwargs: Keyword аргументы
        """
        if self._trigger_callback:
            self._trigger_callback(hook_name, *args, **kwargs)
        else:
            log.debug(f"[ymp.source] {self.name}: нет callback для {hook_name}")
    
    @abstractmethod
    def start(self) -> bool:
        """
        Запускает источник.
        
        Returns:
            True если успешно запущен
        """
        pass
    
    @abstractmethod
    def stop(self) -> None:
        """Останавливает источник."""
        pass
    
    @property
    def is_running(self) -> bool:
        """Проверяет запущен ли источник."""
        return self._running


class PollingSource(YMPSource):
    """
    Источник с периодическим опросом.
    
    Пример использования:
        class WeatherSource(PollingSource):
            def poll(self):
                response = requests.get("https://api.weather.com/...")
                return {"temp": response.json()["temp"]}
            
            def on_data(self, data):
                if data["temp"] < -10:
                    self.trigger("cold_weather", data["temp"])
    """
    
    def __init__(self, interval: float = 60.0, name: str = ""):
        """
        Args:
            interval: Интервал опроса в секундах
            name: Имя источника
        """
        super().__init__(name)
        self.interval = interval
        self._poll_thread: Optional[threading.Thread] = None
    
    @abstractmethod
    def poll(self) -> Any:
        """
        Метод опроса.
        
        Returns:
            Данные от источника
        """
        pass
    
    def on_data(self, data: Any) -> None:
        """
        Обработчик данных от poll().
        
        Переопредели для обработки данных и вызова trigger().
        """
        pass
    
    def _poll_loop(self) -> None:
        """Цикл опроса."""
        import time
        
        while self._running:
            try:
                data = self.poll()
                self.on_data(data)
            except Exception as e:
                log.debug(f"[ymp.polling] {self.name}: ошибка poll: {e}")
            
            # Ждём интервал
            for _ in range(int(self.interval * 10)):
                if not self._running:
                    break
                time.sleep(0.1)
    
    def start(self) -> bool:
        if self._running:
            return False
        
        self._running = True
        self._poll_thread = threading.Thread(
            target=self._poll_loop,
            daemon=True,
            name=f"YMP-Polling-{self.name}"
        )
        self._poll_thread.start()
        log.debug(f"[ymp.polling] {self.name}: запущен (interval={self.interval}s)")
        return True
    
    def stop(self) -> None:
        self._running = False
        if self._poll_thread:
            self._poll_thread.join(timeout=2)
        log.debug(f"[ymp.polling] {self.name}: остановлен")


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

class YMPAction:
    """
    Действие — функция которую могут вызывать модули.
    
    Пример:
        @api.register_action("send_notification")
        def send_notification(title: str, message: str):
            # Логика отправки
            pass
        
        # В другом модуле:
        api.call_action("send_notification", "Заголовок", "Текст")
    """
    
    def __init__(
        self,
        name: str,
        handler: Callable,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
    ):
        self.name = name
        self.handler = handler
        self.arg_types = arg_types
        self.description = description
        self.call_count = 0
    
    def validate_args(self, *args) -> bool:
        """Проверяет типы аргументов."""
        if not self.arg_types:
            return True
        
        if len(args) != len(self.arg_types):
            return False
        
        for arg, expected_type in zip(args, self.arg_types):
            if not isinstance(arg, expected_type):
                return False
        
        return True
    
    def call(self, *args, **kwargs) -> Any:
        """Вызывает действие."""
        if not self.validate_args(*args):
            log.debug(f"[ymp.action] {self.name}: mismatch аргументов")
            return None
        
        self.call_count += 1
        return self.handler(*args, **kwargs)


# ---------------------------------------------------------------------------
# Context manager for modules
# ---------------------------------------------------------------------------

class YMPModuleContext:
    """
    Контекстный менеджер для модуля.
    
    Используется для автоматической очистки ресурсов модуля.
    
    Пример:
        def setup(api):
            with api.module_context("my_mod") as ctx:
                ctx.on_cleanup(lambda: print("Модуль выгружается"))
    """
    
    def __init__(self, name: str, context: YMPContext):
        self.name = name
        self._context = context
        self._cleanup_callbacks: List[Callable] = []
    
    def on_cleanup(self, callback: Callable) -> None:
        """Регистрирует callback для очистки."""
        self._cleanup_callbacks.append(callback)
    
    def set_data(self, key: str, value: Any) -> None:
        """Сохраняет данные модуля в контексте."""
        self._context.set(f"mod.{self.name}.{key}", value)
    
    def get_data(self, key: str, default: Any = None) -> Any:
        """Получает данные модуля из контекста."""
        return self._context.get(f"mod.{self.name}.{key}", default)
    
    def __enter__(self) -> "YMPModuleContext":
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        """Вызывает cleanup callbacks."""
        for callback in reversed(self._cleanup_callbacks):
            try:
                callback()
            except Exception as e:
                log.debug(f"[ymp.context] {self.name}: ошибка cleanup: {e}")


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------

def create_hook(
    name: str,
    arg_types: Tuple[type, ...] = tuple(),
    description: str = "",
    priority: int = 0,
) -> YMPHook:
    """Создаёт хук с параметрами."""
    return YMPHook(
        name=name,
        arg_types=arg_types,
        description=description,
        priority=priority,
    )


def create_filter(
    filter_type: str,
    value: Any,
    arg_index: int = 0,
) -> HookFilter:
    """
    Создаёт фильтр по типу.
    
    Args:
        filter_type: "substring", "regex", "function"
        value: Значение фильтра
        arg_index: Индекс аргумента для фильтрации
    
    Returns:
        Экземпляр фильтра
    """
    if filter_type == "substring":
        return SubstringFilter(str(value), arg_index)
    elif filter_type == "regex":
        return RegexFilter(str(value), arg_index)
    elif filter_type == "function":
        return FunctionFilter(value)
    else:
        raise ValueError(f"Unknown filter type: {filter_type}")
