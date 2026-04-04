"""
YukiModManager — управление модами через графический интерфейс.

Читает mods/ папку, показывает список .py файлов.
Читает и пишет mods/.enabled.json для включения/отключения.
Не требует запущенной Юки.
"""

import json
import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# ---------------------------------------------------------------------------
# Base dir (mirrors config.py logic)
# ---------------------------------------------------------------------------


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


BASE_DIR = _base_dir()
MODS_DIR = BASE_DIR / "mods"
ENABLED_FILE = MODS_DIR / ".enabled.json"


# ---------------------------------------------------------------------------
# Enabled state I/O
# ---------------------------------------------------------------------------


def _load_enabled() -> dict[str, bool]:
    """Возвращает {mod_name: enabled}."""
    if not ENABLED_FILE.exists():
        return {}
    try:
        data = json.loads(ENABLED_FILE.read_text(encoding="utf-8"))
        result = {}
        for name, state in data.get("mods", {}).items():
            if isinstance(state, dict):
                result[name] = state.get("enabled", True)
            elif isinstance(state, bool):
                result[name] = state
        return result
    except Exception:
        return {}


def _save_enabled(enabled: dict[str, bool]) -> None:
    MODS_DIR.mkdir(parents=True, exist_ok=True)
    # Merge with existing data to preserve other fields (load_time, error, etc.)
    existing: dict = {}
    if ENABLED_FILE.exists():
        try:
            existing = json.loads(ENABLED_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass

    mods = existing.get("mods", {})
    for name, is_enabled in enabled.items():
        if name in mods and isinstance(mods[name], dict):
            mods[name]["enabled"] = is_enabled
        else:
            mods[name] = {
                "name": name,
                "enabled": is_enabled,
                "loaded": False,
                "load_time": None,
                "error": None,
                "reload_count": 0,
            }

    existing["mods"] = mods
    from datetime import datetime

    existing["updated"] = datetime.now().isoformat()

    ENABLED_FILE.write_text(
        json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8"
    )


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------


class ModManagerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YukiModManager")
        self.resizable(False, False)
        self.configure(bg="#1e1e2e")
        self.geometry("520x420")

        self._enabled: dict[str, bool] = _load_enabled()

        self._build_ui()
        self._apply_style()
        self._refresh()

    # ------------------------------------------------------------------
    # UI construction
    # ------------------------------------------------------------------

    def _build_ui(self):
        # --- Top frame: path label ---
        top = tk.Frame(self, bg="#1e1e2e")
        top.pack(fill="x", padx=10, pady=(10, 4))

        tk.Label(
            top,
            text="Папка с модами:",
            bg="#1e1e2e",
            fg="#6c7086",
            font=("Segoe UI", 8),
        ).pack(side="left")
        self._path_lbl = tk.Label(
            top,
            text=str(MODS_DIR),
            bg="#1e1e2e",
            fg="#a6adc8",
            font=("Segoe UI", 8),
        )
        self._path_lbl.pack(side="left", padx=(4, 0))

        # --- List frame ---
        list_frame = tk.Frame(self, bg="#181825", relief="flat")
        list_frame.pack(fill="both", expand=True, padx=10, pady=4)

        # Columns: Name | Status | Size
        cols = ("name", "status", "size")
        self._tree = ttk.Treeview(
            list_frame,
            columns=cols,
            show="headings",
            selectmode="browse",
            height=12,
        )
        self._tree.heading("name", text="Файл")
        self._tree.heading("status", text="Статус")
        self._tree.heading("size", text="Размер")
        self._tree.column("name", width=260, anchor="w")
        self._tree.column("status", width=100, anchor="center")
        self._tree.column("size", width=80, anchor="e")

        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self._tree.yview)
        self._tree.configure(yscrollcommand=vsb.set)
        self._tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self._tree.tag_configure("enabled", foreground="#a6e3a1")
        self._tree.tag_configure("disabled", foreground="#6c7086")

        self._tree.bind("<Double-1>", lambda e: self._toggle_selected())

        # --- Button row ---
        btn_frame = tk.Frame(self, bg="#1e1e2e")
        btn_frame.pack(fill="x", padx=10, pady=(4, 10))

        def _btn(text, cmd, bg="#313244"):
            return tk.Button(
                btn_frame,
                text=text,
                command=cmd,
                bg=bg,
                fg="#cdd6f4",
                activebackground="#45475a",
                relief="flat",
                padx=12,
                pady=6,
                font=("Segoe UI", 9),
            )

        _btn("Обновить", self._refresh).pack(side="left")
        _btn("Установить...", self._install, bg="#89b4fa").pack(
            side="left", padx=(6, 0)
        )
        _btn("Вкл / Выкл", self._toggle_selected).pack(side="left", padx=(6, 0))
        _btn("Удалить", self._delete_selected, bg="#f38ba8").pack(
            side="left", padx=(6, 0)
        )

        # --- Status bar ---
        self._status_var = tk.StringVar(value="")
        tk.Label(
            self,
            textvariable=self._status_var,
            bg="#1e1e2e",
            fg="#6c7086",
            font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill="x", padx=10, pady=(0, 6))

    # ------------------------------------------------------------------
    # Refresh
    # ------------------------------------------------------------------

    def _refresh(self):
        self._enabled = _load_enabled()
        self._tree.delete(*self._tree.get_children())

        if not MODS_DIR.exists():
            self._status_var.set("mods/ не найдена")
            return

        # Показываем только .py файлы (исходники модов)
        files = sorted(MODS_DIR.glob("*.py"))
        if not files:
            self._status_var.set("Нет .py файлов")
            return

        for path in files:
            if path.name.startswith("_"):
                continue
            is_enabled = self._enabled.get(path.name, True)
            status = "Включён" if is_enabled else "Выключен"
            size_kb = f"{path.stat().st_size / 1024:.1f} KB"
            tag = "enabled" if is_enabled else "disabled"
            self._tree.insert(
                "", "end", values=(path.name, status, size_kb), tags=(tag,)
            )

        count = len(self._tree.get_children())
        self._status_var.set(f"{count} мод(ов)")

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------

    def _selected_name(self) -> str | None:
        sel = self._tree.selection()
        if not sel:
            return None
        return self._tree.item(sel[0], "values")[0]

    def _toggle_selected(self):
        name = self._selected_name()
        if not name:
            messagebox.showinfo("YukiModManager", "Выберите мод из списка.")
            return
        current = self._enabled.get(name, True)
        self._enabled[name] = not current
        try:
            _save_enabled(self._enabled)
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")
            return
        self._refresh()
        # Re-select the same mod after refresh
        for iid in self._tree.get_children():
            if self._tree.item(iid, "values")[0] == name:
                self._tree.selection_set(iid)
                break

    def _install(self):
        paths = filedialog.askopenfilenames(
            title="Выбрать .py файлы модов",
            filetypes=[("Python files", "*.py"), ("All files", "*.*")],
        )
        if not paths:
            return

        MODS_DIR.mkdir(parents=True, exist_ok=True)
        installed = []
        skipped = []

        for src in paths:
            src_path = Path(src)
            dest = MODS_DIR / src_path.name
            if dest.exists():
                if not messagebox.askyesno(
                    "Заменить?", f"{src_path.name} уже существует.\nЗаменить?"
                ):
                    skipped.append(src_path.name)
                    continue
            shutil.copy2(src_path, dest)
            installed.append(src_path.name)

        if installed:
            messagebox.showinfo(
                "Установлено",
                "Установлено:\n"
                + "\n".join(installed)
                + (("\n\nПропущено:\n" + "\n".join(skipped)) if skipped else ""),
            )
        elif skipped:
            messagebox.showinfo("Пропущено", "\n".join(skipped))

        self._refresh()

    def _delete_selected(self):
        name = self._selected_name()
        if not name:
            messagebox.showinfo("YukiModManager", "Выберите мод из списка.")
            return
        if not messagebox.askyesno(
            "Удалить мод", f"Удалить {name}?\nФайл будет удалён из mods/."
        ):
            return
        path = MODS_DIR / name
        try:
            path.unlink()
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось удалить:\n{e}")
            return
        # Remove from enabled state
        self._enabled.pop(name, None)
        try:
            _save_enabled(self._enabled)
        except Exception:
            pass
        self._refresh()

    # ------------------------------------------------------------------
    # Style
    # ------------------------------------------------------------------

    def _apply_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure(
            "Treeview",
            background="#181825",
            foreground="#cdd6f4",
            fieldbackground="#181825",
            rowheight=24,
            font=("Segoe UI", 9),
        )
        style.configure(
            "Treeview.Heading",
            background="#313244",
            foreground="#cdd6f4",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
        )
        style.map(
            "Treeview",
            background=[("selected", "#45475a")],
            foreground=[("selected", "#cdd6f4")],
        )
        style.configure(
            "TScrollbar",
            background="#313244",
            troughcolor="#181825",
            arrowcolor="#cdd6f4",
        )


def main():
    app = ModManagerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
