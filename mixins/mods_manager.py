"""
Миксин для управления модами через UI.

Добавляет:
- Окно со списком модулей
- Кнопки включить/выключить/перезагрузить
- Просмотр логов модуля
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from pathlib import Path
from typing import Optional

from services.mod_manager import get_mod_manager, ModState
from core import log

from config import MODS_DIR

PROJECT_ROOT = Path(__file__).parent.parent


class ModsManagerMixin:
    """Миксин для управления модами через UI окно."""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._mods_window: Optional[tk.Toplevel] = None
    
    def open_mods_manager(self) -> None:
        """Открывает окно управления модами."""
        if self._mods_window is not None:
            # Уже открыто — поднимаем наверх
            self._mods_window.lift()
            self._mods_window.focus_force()
            return
        
        # Создаём окно
        self._mods_window = tk.Toplevel(self.root)
        self._mods_window.title("📦 Модули Юки")
        self._mods_window.geometry("500x400")
        self._mods_window.resizable(True, True)
        
        # Делаем модальным (опционально)
        # self._mods_window.transient(self.root)
        
        # -- Кнопки ------------------------------------------------------------
        btn_frame = ttk.Frame(self._mods_window, padding=10)
        btn_frame.pack(fill=tk.X)

        title_label = ttk.Label(
            btn_frame,
            text="📦 Модули Юки",
            font=("Segoe UI", 14, "bold"),
        )
        title_label.pack(side=tk.LEFT)

        # -- Кнопки справа -----------------------------------------------------
        right_btns = ttk.Frame(btn_frame)
        right_btns.pack(side=tk.RIGHT)

        compile_btn = ttk.Button(
            right_btns,
            text="🔨 Компилировать все",
            command=self._on_compile_all,
        )
        compile_btn.pack(side=tk.RIGHT, padx=5)

        reload_btn = ttk.Button(
            right_btns,
            text="🔄 Перезагрузить все",
            command=self._on_reload_all,
        )
        reload_btn.pack(side=tk.RIGHT, padx=5)

        refresh_btn = ttk.Button(
            right_btns,
            text="🔍 Обновить список",
            command=self._refresh_mod_list,
        )
        refresh_btn.pack(side=tk.RIGHT, padx=5)

        close_btn = ttk.Button(
            right_btns,
            text="✕ Закрыть",
            command=self._close_mods_window,
        )
        close_btn.pack(side=tk.RIGHT, padx=5)
        
        # -- Список модулей ----------------------------------------------------
        list_frame = ttk.Frame(self._mods_window, padding=10)
        list_frame.pack(fill=tk.BOTH, expand=True)
        
        # Создаём Treeview
        columns = ("status", "name", "loaded", "error")
        self._mods_tree = ttk.Treeview(
            list_frame,
            columns=columns,
            show="headings",
            selectmode="extended",
        )
        
        # Заголовки
        self._mods_tree.heading("status", text="")
        self._mods_tree.heading("name", text="Модуль")
        self._mods_tree.heading("loaded", text="Загружен")
        self._mods_tree.heading("error", text="Ошибка")
        
        # Ширина колонок
        self._mods_tree.column("status", width=30, anchor="center")
        self._mods_tree.column("name", width=200)
        self._mods_tree.column("loaded", width=80, anchor="center")
        self._mods_tree.column("error", width=150)
        
        # Скроллбар
        scrollbar = ttk.Scrollbar(list_frame, orient=tk.VERTICAL, command=self._mods_tree.yview)
        self._mods_tree.configure(yscrollcommand=scrollbar.set)
        
        self._mods_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # -- Кнопки действий ---------------------------------------------------
        action_frame = ttk.Frame(self._mods_window, padding=10)
        action_frame.pack(fill=tk.X)
        
        enable_btn = ttk.Button(
            action_frame,
            text="✓ Включить",
            command=self._on_enable,
        )
        enable_btn.pack(side=tk.LEFT, padx=5)
        
        disable_btn = ttk.Button(
            action_frame,
            text="✗ Выключить",
            command=self._on_disable,
        )
        disable_btn.pack(side=tk.LEFT, padx=5)
        
        logs_btn = ttk.Button(
            action_frame,
            text="📋 Логи",
            command=self._on_show_logs,
        )
        logs_btn.pack(side=tk.LEFT, padx=5)
        
        open_folder_btn = ttk.Button(
            action_frame,
            text="📁 Папка mods",
            command=self._on_open_folder,
        )
        open_folder_btn.pack(side=tk.LEFT, padx=5)
        
        # -- Статус бар --------------------------------------------------------
        self._status_var = tk.StringVar(value="Готово")
        status_bar = ttk.Label(
            self._mods_window,
            textvariable=self._status_var,
            relief=tk.SUNKEN,
            anchor=tk.W,
            padding=5,
        )
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)
        
        # -- Заполняем список --------------------------------------------------
        self._refresh_mod_list()
        
        # -- Обработчик закрытия -----------------------------------------------
        self._mods_window.protocol("WM_DELETE_WINDOW", self._close_mods_window)
    
    def _refresh_mod_list(self) -> None:
        """Обновляет список модулей в UI."""
        # Очищаем текущий список
        for item in self._mods_tree.get_children():
            self._mods_tree.delete(item)
        
        # Получаем менеджер модулей
        mod_manager = get_mod_manager()
        if not mod_manager:
            self._status_var.set("Менеджер модулей не инициализирован")
            return
        
        # Сканируем на наличие новых
        new_mods = mod_manager.scan_for_new_mods()
        
        # Получаем все состояния
        states = mod_manager.get_all_states()
        
        for state in sorted(states, key=lambda s: s.name):
            # Статус иконка
            if state.loaded:
                status_icon = "🟢"
            elif state.error:
                status_icon = "🔴"
            else:
                status_icon = "⚪"
            
            # Загружен
            loaded_text = "✅" if state.loaded else "❌"
            
            # Ошибка
            error_text = state.error[:50] if state.error else ""
            
            self._mods_tree.insert(
                "",
                tk.END,
                values=(status_icon, state.name, loaded_text, error_text),
                tags=("enabled" if state.enabled else "disabled",),
            )
        
        # Настраиваем цвета
        self._mods_tree.tag_configure("enabled", foreground="black")
        self._mods_tree.tag_configure("disabled", foreground="gray")
        
        # Статус
        total = len(states)
        loaded = sum(1 for s in states if s.loaded)
        self._status_var.set(f"Модулей: {total} | Загружено: {loaded}")

    def _on_compile_all(self) -> None:
        """Компилирует все .py файлы в .ymf."""
        import subprocess
        import sys
        
        self._status_var.set("🔨 Компиляция модов...")
        
        def _do_compile():
            try:
                # Запускаем компилятор
                result = subprocess.run(
                    [sys.executable, str(PROJECT_ROOT / "scripts" / "yuki-compile.py"), "--all"],
                    capture_output=True,
                    text=True,
                    timeout=30
                )
                
                # Обновляем список после компиляции
                self.root.after(0, lambda: (
                    self._status_var.set("✅ Компиляция завершена"),
                    self._refresh_mod_list()
                ))
                
            except Exception as e:
                self.root.after(0, lambda: self._status_var.set(f"❌ Ошибка: {e}"))
        
        import threading
        threading.Thread(target=_do_compile, daemon=True).start()

    def _on_reload_all(self) -> None:
        """Перезагружает все модули."""
        mod_manager = get_mod_manager()
        if not mod_manager:
            self._status_var.set("Ошибка: менеджер модулей не инициализирован")
            return
        
        self._status_var.set("Перезагрузка модулей...")
        self.root.update()
        
        # Перезагружаем в отдельном потоке
        def _reload():
            results = mod_manager.reload_all()
            # Обновляем UI после загрузки
            self.root.after(0, lambda: self._on_reload_complete(results))
        
        import threading
        threading.Thread(target=_reload, daemon=True).start()
    
    def _on_reload_complete(self, results: dict[str, bool]) -> None:
        """Вызывается после завершения перезагрузки."""
        self._refresh_mod_list()
        
        total = len(results)
        success = sum(1 for v in results.values() if v)
        failed = total - success
        
        if failed == 0:
            self._status_var.set(f"✅ Перезагружено: {success} модулей")
        else:
            self._status_var.set(f"⚠️ {success} ок, {failed} ошибок")
    
    def _on_enable(self) -> None:
        """Включает выбранные модули."""
        mod_manager = get_mod_manager()
        if not mod_manager:
            return
        
        selection = self._mods_tree.selection()
        for item in selection:
            values = self._mods_tree.item(item, "values")
            if len(values) >= 2:
                mod_name = values[1]
                mod_manager.enable_mod(mod_name)
        
        self._refresh_mod_list()
        self._status_var.set("Модули включены")
    
    def _on_disable(self) -> None:
        """Выключает выбранные модули."""
        mod_manager = get_mod_manager()
        if not mod_manager:
            return
        
        selection = self._mods_tree.selection()
        for item in selection:
            values = self._mods_tree.item(item, "values")
            if len(values) >= 2:
                mod_name = values[1]
                mod_manager.disable_mod(mod_name)
        
        self._refresh_mod_list()
        self._status_var.set("Модули выключены")
    
    def _on_show_logs(self) -> None:
        """Показывает логи модулей."""
        log_file = MODS_DIR / ".mod_log.json"
        
        # Создаём окно логов
        logs_window = tk.Toplevel(self._mods_window)
        logs_window.title("📋 Логи модулей")
        logs_window.geometry("600x400")
        
        # Текст
        text_widget = tk.Text(logs_window, wrap=tk.WORD, font=("Consolas", 9))
        text_widget.pack(fill=tk.BOTH, expand=True)
        
        # Читаем логи
        if log_file.exists():
            import json
            try:
                logs = json.loads(log_file.read_text(encoding="utf-8"))
                for entry in reversed(logs[-100:]):  # Последние 100
                    line = f"[{entry['timestamp']}] {entry['action']}: {entry['mod']} {entry.get('details', '')}\n"
                    text_widget.insert(tk.END, line)
            except Exception as e:
                text_widget.insert(tk.END, f"Ошибка чтения логов: {e}\n")
        else:
            text_widget.insert(tk.END, "Логов пока нет.\n")
        
        text_widget.configure(state="disabled")
        
        # Кнопка закрытия
        close_btn = ttk.Button(
            logs_window,
            text="Закрыть",
            command=logs_window.destroy,
        )
        close_btn.pack(pady=10)
    
    def _on_open_folder(self) -> None:
        """Открывает папку mods в проводнике."""
        import os
        MODS_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(MODS_DIR))
    
    def _close_mods_window(self) -> None:
        """Закрывает окно управления модами."""
        if self._mods_window:
            self._mods_window.destroy()
            self._mods_window = None
