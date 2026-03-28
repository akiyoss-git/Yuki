"""
Yuki Mod Protocol (YMP) — Интеграция с приложением.

Миксин для MascotApp который предоставляет:
- Регистрацию кастомных хуков
- Подключение источников
- Вызов хуков из кода приложения
- Доступ к контексту
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

from core import log
from core.ymp_protocol import YMPSource, YMPModuleContext, HookFilter
from services.ymp_registry import YMPRegistry, get_global_registry


class YMPIntegrationMixin:
    """
    Миксин для интеграции YMP с MascotApp.
    
    Использование:
        class MascotApp(..., YMPIntegrationMixin):
            ...
        
        # В коде:
        app.register_custom_hook("my_hook")
        app.trigger_hook("my_hook", arg1, arg2)
    """
    
    # Эти атрибуты будут установлены в __init__
    _ymp_registry: Optional[YMPRegistry] = None
    
    def ymp_init(self) -> None:
        """
        Инициализирует YMP систему.
        
        Вызывать после инициализации приложения.
        """
        self._ymp_registry = get_global_registry()
        log.debug("[ymp] инициализирован")
    
    # -- Hook registration -----------------------------------------------------
    
    def register_custom_hook(
        self,
        name: str,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
        priority: int = 0,
    ) -> None:
        """
        Регистрирует кастомный хук.
        
        Args:
            name: Имя хука
            arg_types: Ожидаемые типы аргументов
            description: Описание для документации
            priority: Приоритет по умолчанию
        """
        if self._ymp_registry:
            self._ymp_registry.register_hook(
                name,
                arg_types=arg_types,
                description=description,
                priority=priority,
            )
    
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
        if self._ymp_registry:
            self._ymp_registry.register_handler(
                hook_name,
                handler,
                filters=filters,
                priority=priority,
            )
    
    # -- Hook triggering -------------------------------------------------------
    
    def trigger_hook(self, hook_name: str, *args, **kwargs) -> List[Any]:
        """
        Вызывает хук с аргументами.
        
        Args:
            hook_name: Имя хука
            *args: Позиционные аргументы
            **kwargs: Keyword аргументы
        
        Returns:
            Список результатов обработчиков
        """
        if self._ymp_registry:
            return self._ymp_registry.fire(hook_name, *args, **kwargs)
        return []
    
    def trigger_hook_until_true(self, hook_name: str, *args, **kwargs) -> bool:
        """
        Вызывает хук пока один из обработчиков не вернёт True.
        
        Returns:
            True если какой-то обработчик вернул True
        """
        if self._ymp_registry:
            return self._ymp_registry.fire_until_true(hook_name, *args, **kwargs)
        return False
    
    # -- Sources ---------------------------------------------------------------
    
    def register_source(self, name: str, source: YMPSource) -> None:
        """
        Регистрирует источник.
        
        Args:
            name: Имя источника
            source: Экземпляр источника
        """
        if self._ymp_registry:
            self._ymp_registry.register_source(name, source)
    
    def start_source(self, name: str) -> bool:
        """Запускает источник."""
        if self._ymp_registry:
            return self._ymp_registry.start_source(name)
        return False
    
    def stop_source(self, name: str) -> None:
        """Останавливает источник."""
        if self._ymp_registry:
            self._ymp_registry.stop_source(name)
    
    def stop_all_sources(self) -> None:
        """Останавливает все источники."""
        if self._ymp_registry:
            self._ymp_registry.stop_all_sources()
    
    # -- Actions ---------------------------------------------------------------
    
    def register_action(
        self,
        name: str,
        handler: Callable,
        arg_types: Tuple[type, ...] = tuple(),
        description: str = "",
    ) -> None:
        """
        Регистрирует действие.
        
        Args:
            name: Имя действия
            handler: Функция действия
            arg_types: Типы аргументов
            description: Описание
        """
        if self._ymp_registry:
            self._ymp_registry.register_action(
                name,
                handler,
                arg_types=arg_types,
                description=description,
            )
    
    def call_action(self, name: str, *args, **kwargs) -> Any:
        """
        Вызывает действие.
        
        Returns:
            Результат действия
        """
        if self._ymp_registry:
            return self._ymp_registry.call_action(name, *args, **kwargs)
        return None
    
    def has_action(self, name: str) -> bool:
        """Проверяет наличие действия."""
        if self._ymp_registry:
            return self._ymp_registry.has_action(name)
        return False
    
    # -- Context ---------------------------------------------------------------
    
    def ymp_get(self, key: str, default: Any = None) -> Any:
        """Получает значение из контекста."""
        if self._ymp_registry:
            return self._ymp_registry.get_context(key, default)
        return default
    
    def ymp_set(self, key: str, value: Any) -> None:
        """Устанавливает значение в контексте."""
        if self._ymp_registry:
            self._ymp_registry.set_context(key, value)
    
    def ymp_delete(self, key: str) -> bool:
        """Удаляет значение из контекста."""
        if self._ymp_registry:
            return self._ymp_registry.delete_context(key)
        return False
    
    def ymp_has(self, key: str) -> bool:
        """Проверяет наличие ключа в контексте."""
        if self._ymp_registry:
            return self._ymp_registry.context_has(key)
        return False
    
    def ymp_context_dict(self) -> Dict[str, Any]:
        """Возвращает копию контекста."""
        if self._ymp_registry:
            return self._ymp_registry.get_context_dict()
        return {}
    
    # -- Module context --------------------------------------------------------
    
    def module_context(self, name: str) -> YMPModuleContext:
        """
        Создаёт контекстный менеджер для модуля.
        
        Пример:
            with app.module_context("my_mod") as ctx:
                ctx.on_cleanup(lambda: print("Cleanup"))
                ctx.set_data("key", "value")
        """
        if self._ymp_registry:
            return YMPModuleContext(name, self._ymp_registry._context)
        return YMPModuleContext(name, YMPRegistry()._context)
    
    # -- Status ----------------------------------------------------------------
    
    def ymp_status(self) -> Dict[str, Any]:
        """
        Возвращает статус YMP системы.
        
        Returns:
            Словарь со статусом хуков, источников, действий
        """
        if self._ymp_registry:
            return self._ymp_registry.get_status()
        return {}
    
    # -- Broadcast -------------------------------------------------------------
    
    def broadcast(self, event_name: str, *args, **kwargs) -> List[Any]:
        """
        Рассылает событие всем модулям.
        
        Алиас для trigger_hook с более семантичным именем.
        
        Args:
            event_name: Имя события
            *args: Аргументы
            **kwargs: Keyword аргументы
        
        Returns:
            Список результатов обработчиков
        """
        return self.trigger_hook(event_name, *args, **kwargs)
    
    # -- Cleanup ---------------------------------------------------------------
    
    def ymp_cleanup(self) -> None:
        """
        Очищает YMP ресурсы.
        
        Вызывать при закрытии приложения.
        """
        if self._ymp_registry:
            self._ymp_registry.stop_all_sources()
            self._ymp_registry.clear_context()
            log.debug("[ymp] очищен")
