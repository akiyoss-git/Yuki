"""
Yuki Mod Protocol (YMP) — Расширенный реестр хуков.

Возможности:
- Динамическая регистрация хуков
- Типизация аргументов
- Приоритеты выполнения
- Фильтры (субстрока, regex, функция)
- Middleware для хуков
- Источники данных
- Действия (Actions)
"""

from __future__ import annotations

import threading
from typing import Any, Callable, Dict, List, Optional, Tuple
from collections import defaultdict
from pathlib import Path

from core import log
from core.ymp_protocol import (
    YMPHook,
    YMPContext,
    YMPSource,
    YMPAction,
    HookFilter,
    SubstringFilter,
    RegexFilter,
    FunctionFilter,
)


# ---------------------------------------------------------------------------
# Extended Hook Registry
# ---------------------------------------------------------------------------

class YMPRegistry:
    """
    Расширенный реестр хуков с поддержкой:
    - Кастомных хуков
    - Приоритетов
    - Фильтров
    - Middleware
    """
    
    def __init__(self):
        self._hooks: Dict[str, YMPHook] = {}
        self._handlers: Dict[str, List[Tuple[int, Callable, List[HookFilter]]]] = defaultdict(list)
        self._sources: Dict[str, YMPSource] = {}
        self._actions: Dict[str, YMPAction] = {}
        self._context = YMPContext()
        self._lock = threading.RLock()
        
        # Регистрируем стандартные хуки
        self._register_default_hooks()
    
    def _register_default_hooks(self) -> None:
        """Регистрирует стандартные хуки Юки."""
        default_hooks = [
            YMPHook("startup", description="При запуске приложения"),
            YMPHook("periodic", arg_types=(bool,), description="Каждый цикл фраз"),
            YMPHook("hover", description="Мышь наведена на спрайт"),
            YMPHook("open", arg_types=(str,), description="Новое приложение в фокусе"),
            YMPHook("close", arg_types=(str,), description="Приложение потеряло фокус"),
            YMPHook("music", arg_types=(str, str), description="Новый трек"),
            YMPHook("watch", arg_types=(str,), description="Новое видео/аниме"),
            YMPHook("right_click_menu", description="Контекстное меню"),
            YMPHook("tg_message", arg_types=(str,), description="Сообщение из Telegram"),
            YMPHook("message", arg_types=(str,), description="Сообщение в диалоге"),
        ]
        
        for hook in default_hooks:
            self._hooks[hook.name] = hook
    
    # -- Hook registration -----------------------------------------------------
    
    def register_hook(
        self,
        name: str,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
        priority: int = 0,
    ) -> YMPHook:
        """
        Регистрирует новый хук.
        
        Args:
            name: Имя хука
            arg_types: Ожидаемые типы аргументов
            description: Описание
            priority: Приоритет по умолчанию
        
        Returns:
            Созданный хук
        """
        with self._lock:
            if name in self._hooks:
                log.debug(f"[ymp.registry] хук {name} уже зарегистрирован")
                return self._hooks[name]
            
            hook = YMPHook(
                name=name,
                arg_types=arg_types,
                description=description,
                priority=priority,
            )
            self._hooks[name] = hook
            log.debug(f"[ymp.registry] зарегистрирован хук: {name}")
            return hook
    
    def register_handler(
        self,
        hook_name: str,
        handler: Callable,
        filters: Optional[List[HookFilter]] = None,
        priority: int = 0,
    ) -> None:
        """
        Регистрирует обработчик хука.
        
        Args:
            hook_name: Имя хука
            handler: Функция обработчика
            filters: Список фильтров
            priority: Приоритет (>0 = раньше, <0 = позже)
        """
        with self._lock:
            if hook_name not in self._hooks:
                # Авто-регистрация хука без типизации
                self.register_hook(hook_name)
            
            self._handlers[hook_name].append((priority, handler, filters or []))
            # Сортируем по приоритету (убывание)
            self._handlers[hook_name].sort(key=lambda x: x[0], reverse=True)
    
    def unregister_handler(self, hook_name: str, handler: Callable) -> bool:
        """Отменяет регистрацию обработчика."""
        with self._lock:
            handlers = self._handlers.get(hook_name, [])
            for i, (_, h, _) in enumerate(handlers):
                if h == handler:
                    del handlers[i]
                    return True
            return False
    
    # -- Hook firing -----------------------------------------------------------
    
    def fire(self, hook_name: str, *args, **kwargs) -> List[Any]:
        """
        Вызывает хук с аргументами.
        
        Args:
            hook_name: Имя хука
            *args: Позиционные аргументы
            **kwargs: Keyword аргументы
        
        Returns:
            Список результатов обработчиков
        """
        with self._lock:
            if hook_name not in self._hooks:
                log.debug(f"[ymp.registry] неизвестный хук: {hook_name}")
                return []
            
            hook = self._hooks[hook_name]
            
            # Проверяем типы аргументов
            if not hook.validate_args(*args):
                log.debug(f"[ymp.registry] mismatch аргументов для {hook_name}")
                return []
        
        results = []
        handlers = self._handlers.get(hook_name, [])
        
        for priority, handler, filters in handlers:
            # Применяем фильтры
            if filters:
                match = all(f.match(*args, **kwargs) for f in filters)
                if not match:
                    continue
            
            try:
                result = handler(*args, **kwargs)
                results.append(result)
            except Exception as e:
                log.debug(f"[ymp.registry] ошибка в {hook_name}: {e}")
        
        return results
    
    def fire_until_true(self, hook_name: str, *args, **kwargs) -> bool:
        """
        Вызывает хук пока один из обработчиков не вернёт True.
        
        Returns:
            True если какой-то обработчик вернул True
        """
        results = self.fire(hook_name, *args, **kwargs)
        return any(results)
    
    # -- Sources ---------------------------------------------------------------
    
    def register_source(self, name: str, source: YMPSource) -> None:
        """
        Регистрирует источник.
        
        Args:
            name: Имя источника
            source: Экземпляр источника
        """
        with self._lock:
            # Устанавливаем callback для триггера
            source.set_trigger(lambda hook, *a, **kw: self.fire(hook, *a, **kw))
            self._sources[name] = source
            log.debug(f"[ymp.registry] зарегистрирован источник: {name}")
    
    def get_source(self, name: str) -> Optional[YMPSource]:
        """Получает источник по имени."""
        return self._sources.get(name)
    
    def start_source(self, name: str) -> bool:
        """Запускает источник."""
        source = self._sources.get(name)
        if source:
            return source.start()
        return False
    
    def stop_source(self, name: str) -> None:
        """Останавливает источник."""
        source = self._sources.get(name)
        if source:
            source.stop()
    
    def stop_all_sources(self) -> None:
        """Останавливает все источники."""
        for source in self._sources.values():
            source.stop()
    
    # -- Actions ---------------------------------------------------------------
    
    def register_action(
        self,
        name: str,
        handler: Callable,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
    ) -> YMPAction:
        """
        Регистрирует действие.
        
        Args:
            name: Имя действия
            handler: Функция действия
            arg_types: Типы аргументов
            description: Описание
        
        Returns:
            Созданное действие
        """
        with self._lock:
            action = YMPAction(
                name=name,
                handler=handler,
                arg_types=arg_types,
                description=description,
            )
            self._actions[name] = action
            log.debug(f"[ymp.registry] зарегистрировано действие: {name}")
            return action
    
    def call_action(self, name: str, *args, **kwargs) -> Any:
        """
        Вызывает действие.
        
        Args:
            name: Имя действия
            *args: Аргументы
            **kwargs: Keyword аргументы
        
        Returns:
            Результат действия
        """
        action = self._actions.get(name)
        if not action:
            log.debug(f"[ymp.registry] неизвестное действие: {name}")
            return None
        return action.call(*args, **kwargs)
    
    def has_action(self, name: str) -> bool:
        """Проверяет наличие действия."""
        return name in self._actions
    
    # -- Context ---------------------------------------------------------------
    
    def get_context(self, key: str, default: Any = None) -> Any:
        """Получает значение из контекста."""
        return self._context.get(key, default)
    
    def set_context(self, key: str, value: Any) -> None:
        """Устанавливает значение в контексте."""
        self._context.set(key, value)
    
    def delete_context(self, key: str) -> bool:
        """Удаляет значение из контекста."""
        return self._context.delete(key)
    
    def context_has(self, key: str) -> bool:
        """Проверяет наличие ключа в контексте."""
        return self._context.has(key)
    
    def clear_context(self) -> None:
        """Очищает контекст."""
        self._context.clear()
    
    def get_context_dict(self) -> Dict[str, Any]:
        """Возвращает копию контекста."""
        return self._context.to_dict()
    
    # -- Filters ---------------------------------------------------------------
    
    def create_substring_filter(self, substring: str, arg_index: int = 0) -> HookFilter:
        """Создаёт фильтр по подстроке."""
        return SubstringFilter(substring, arg_index)
    
    def create_regex_filter(self, pattern: str, arg_index: int = 0) -> HookFilter:
        """Создаёт фильтр по regex."""
        return RegexFilter(pattern, arg_index)
    
    def create_function_filter(self, predicate: Callable) -> HookFilter:
        """Создаёт фильтр по функции."""
        return FunctionFilter(predicate)
    
    # -- Status ----------------------------------------------------------------
    
    def get_status(self) -> Dict[str, Any]:
        """Возвращает статус реестра."""
        with self._lock:
            return {
                "hooks": {
                    name: {
                        "arg_types": [t.__name__ for t in hook.arg_types],
                        "description": hook.description,
                        "handlers": len(self._handlers.get(name, [])),
                    }
                    for name, hook in self._hooks.items()
                },
                "sources": list(self._sources.keys()),
                "actions": list(self._actions.keys()),
                "context_size": len(self._context.data),
            }


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_global_registry: Optional[YMPRegistry] = None


def get_global_registry() -> YMPRegistry:
    """Возвращает глобальный реестр."""
    global _global_registry
    if _global_registry is None:
        _global_registry = YMPRegistry()
    return _global_registry


def init_global_registry() -> YMPRegistry:
    """Инициализирует глобальный реестр."""
    global _global_registry
    _global_registry = YMPRegistry()
    return _global_registry
