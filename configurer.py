"""
YukiConfigurer — настройка Юки через графический интерфейс.

Читает и пишет yuki.conf (TOML).
Вкладки: API, TTS, STT, Память, Общие.
"""

import shutil
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# ---------------------------------------------------------------------------
# TOML I/O
# ---------------------------------------------------------------------------

def _load_conf(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        import tomllib
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        messagebox.showerror("Ошибка", f"Не удалось прочитать yuki.conf:\n{e}")
        return {}


def _save_conf(path: Path, data: dict) -> None:
    lines = []
    for section, values in data.items():
        lines.append(f"[{section}]")
        for k, v in values.items():
            if isinstance(v, str):
                lines.append(f'{k} = "{v}"')
            elif isinstance(v, bool):
                lines.append(f'{k} = {"true" if v else "false"}')
            else:
                lines.append(f"{k} = {v}")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# Base dir (mirrors config.py logic)
# ---------------------------------------------------------------------------

def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


BASE_DIR  = _base_dir()
CONF_FILE = BASE_DIR / "yuki.conf"
SOUL_FILE = BASE_DIR / "SOUL.md"
SOUL_DEFAULT = BASE_DIR / "SOUL.md.default"

# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class ConfigurerApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("YukiConfigurer")
        self.resizable(False, False)
        self.configure(bg="#1e1e2e")

        self._conf = _load_conf(CONF_FILE)
        self._vars: dict[str, tk.Variable] = {}

        notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=10)

        self._tab_api(notebook)
        self._tab_tts(notebook)
        self._tab_stt(notebook)
        self._tab_memory(notebook)
        self._tab_general(notebook)

        btn_frame = tk.Frame(self, bg="#1e1e2e")
        btn_frame.pack(fill="x", padx=10, pady=(0, 10))

        tk.Button(
            btn_frame, text="Сохранить", command=self._save,
            bg="#89b4fa", fg="#1e1e2e", activebackground="#74c7ec",
            relief="flat", padx=16, pady=6, font=("Segoe UI", 10, "bold"),
        ).pack(side="right")

        tk.Button(
            btn_frame, text="Отмена", command=self.destroy,
            bg="#313244", fg="#cdd6f4", activebackground="#45475a",
            relief="flat", padx=16, pady=6, font=("Segoe UI", 10),
        ).pack(side="right", padx=(0, 6))

        self._apply_style()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _get(self, section: str, key: str, default: str = "") -> str:
        return str(self._conf.get(section, {}).get(key, default))

    def _var(self, section: str, key: str, default: str = "") -> tk.StringVar:
        name = f"{section}.{key}"
        if name not in self._vars:
            self._vars[name] = tk.StringVar(value=self._get(section, key, default))
        return self._vars[name]

    def _row(self, parent, label: str, widget_factory, row: int):
        tk.Label(
            parent, text=label, bg="#181825", fg="#cdd6f4",
            font=("Segoe UI", 9), anchor="w",
        ).grid(row=row, column=0, sticky="w", padx=(10, 6), pady=4)
        w = widget_factory(parent)
        w.grid(row=row, column=1, sticky="ew", padx=(0, 10), pady=4)
        return w

    def _entry(self, parent, var: tk.StringVar, show: str = "") -> tk.Entry:
        return tk.Entry(
            parent, textvariable=var, show=show,
            bg="#313244", fg="#cdd6f4", insertbackground="#cdd6f4",
            relief="flat", font=("Segoe UI", 9), width=40,
        )

    def _frame(self, notebook, title: str) -> tk.Frame:
        frame = tk.Frame(notebook, bg="#181825")
        frame.columnconfigure(1, weight=1)
        notebook.add(frame, text=title)
        return frame

    # ------------------------------------------------------------------
    # Tabs
    # ------------------------------------------------------------------

    def _tab_api(self, nb):
        f = self._frame(nb, "  API  ")
        defs = [
            ("LLM API ключ",  "api", "llm_key",      "", True),
            ("Base URL",      "api", "llm_base_url",  "https://api.aitunnel.ru/v1/", False),
            ("Модель",        "api", "llm_model",     "gemini-3.1-flash-lite-preview", False),
            ("Telegram токен","api", "tg_token",      "", True),
        ]
        for i, (label, sec, key, default, secret) in enumerate(defs):
            var = self._var(sec, key, default)
            self._row(f, label,
                lambda p, v=var, s=secret: self._entry(p, v, show="•" if s else ""),
                row=i,
            )

    def _tab_tts(self, nb):
        f = self._frame(nb, "  TTS  ")
        engines = ["pyttsx3", "xtts"]
        engine_var = self._var("tts", "engine", "pyttsx3")
        self._row(f, "Движок",
            lambda p: ttk.Combobox(p, textvariable=engine_var, values=engines, state="readonly", width=20),
            row=0,
        )
        self._row(f, "Скорость (слов/мин)",
            lambda p: self._entry(p, self._var("tts", "rate", "175")),
            row=1,
        )
        self._row(f, "Громкость (0.0–1.0)",
            lambda p: self._entry(p, self._var("tts", "volume", "0.9")),
            row=2,
        )

    def _tab_stt(self, nb):
        f = self._frame(nb, "  STT  ")
        engines = ["gemini", "vosk"]
        engine_var = self._var("stt", "engine", "gemini")
        self._row(f, "Движок",
            lambda p: ttk.Combobox(p, textvariable=engine_var, values=engines, state="readonly", width=20),
            row=0,
        )

    def _tab_memory(self, nb):
        f = self._frame(nb, "  Память  ")
        f.columnconfigure(1, weight=1)

        backend_var = self._var("memory", "backend", "files")

        tk.Label(f, text="Хранение памяти", bg="#181825", fg="#cdd6f4",
                 font=("Segoe UI", 9), anchor="w"
                 ).grid(row=0, column=0, sticky="w", padx=(10, 6), pady=4)

        rb_frame = tk.Frame(f, bg="#181825")
        rb_frame.grid(row=0, column=1, sticky="w", padx=(0, 10), pady=4)
        tk.Radiobutton(rb_frame, text="Файлы (рядом с exe)", variable=backend_var,
                       value="files", bg="#181825", fg="#cdd6f4",
                       selectcolor="#313244", activebackground="#181825",
                       font=("Segoe UI", 9),
                       command=self._on_backend_change,
                       ).pack(side="left")
        tk.Radiobutton(rb_frame, text="Obsidian vault", variable=backend_var,
                       value="obsidian", bg="#181825", fg="#cdd6f4",
                       selectcolor="#313244", activebackground="#181825",
                       font=("Segoe UI", 9),
                       command=self._on_backend_change,
                       ).pack(side="left", padx=(12, 0))

        vault_var = self._var("memory", "obsidian_vault", "")
        self._vault_label = tk.Label(f, text="Путь к vault", bg="#181825", fg="#cdd6f4",
                                     font=("Segoe UI", 9), anchor="w")
        self._vault_label.grid(row=1, column=0, sticky="w", padx=(10, 6), pady=4)

        vault_frame = tk.Frame(f, bg="#181825")
        vault_frame.grid(row=1, column=1, sticky="ew", padx=(0, 10), pady=4)
        vault_frame.columnconfigure(0, weight=1)

        self._vault_entry = tk.Entry(
            vault_frame, textvariable=vault_var,
            bg="#313244", fg="#cdd6f4", insertbackground="#cdd6f4",
            relief="flat", font=("Segoe UI", 9),
        )
        self._vault_entry.grid(row=0, column=0, sticky="ew")
        tk.Button(
            vault_frame, text="...", command=lambda: self._browse_vault(vault_var),
            bg="#45475a", fg="#cdd6f4", relief="flat", padx=6,
        ).grid(row=0, column=1, padx=(4, 0))

        # Separator
        ttk.Separator(f, orient="horizontal").grid(
            row=2, column=0, columnspan=2, sticky="ew", padx=10, pady=8,
        )

        # Reset soul button
        tk.Button(
            f, text="Сбросить личность (SOUL.md)",
            command=self._reset_soul,
            bg="#f38ba8", fg="#1e1e2e", activebackground="#eba0ac",
            relief="flat", padx=12, pady=5, font=("Segoe UI", 9),
        ).grid(row=3, column=0, columnspan=2, padx=10, pady=4, sticky="w")

        tk.Label(
            f, text="Вернёт SOUL.md к заводским настройкам из SOUL.md.default",
            bg="#181825", fg="#6c7086", font=("Segoe UI", 8),
        ).grid(row=4, column=0, columnspan=2, padx=10, sticky="w")

        self._on_backend_change()

    def _on_backend_change(self):
        is_obsidian = self._vars.get("memory.backend", tk.StringVar()).get() == "obsidian"
        state = "normal" if is_obsidian else "disabled"
        fg = "#cdd6f4" if is_obsidian else "#6c7086"
        self._vault_entry.config(state=state)
        self._vault_label.config(fg=fg)

    def _browse_vault(self, var: tk.StringVar):
        path = filedialog.askdirectory(title="Выбрать Obsidian vault")
        if path:
            var.set(path)

    def _reset_soul(self):
        if not SOUL_DEFAULT.exists():
            messagebox.showerror("Ошибка", "SOUL.md.default не найден.")
            return
        if not messagebox.askyesno(
            "Сбросить личность",
            "SOUL.md будет перезаписан из SOUL.md.default.\nПродолжить?",
        ):
            return
        shutil.copy2(SOUL_DEFAULT, SOUL_FILE)
        messagebox.showinfo("Готово", "SOUL.md сброшен к заводским настройкам.")

    def _tab_general(self, nb):
        f = self._frame(nb, "  Общие  ")
        self._row(f, "Язык",
            lambda p: ttk.Combobox(
                p, textvariable=self._var("app", "language", "ru"),
                values=["ru", "en"], state="readonly", width=10,
            ),
            row=0,
        )

    # ------------------------------------------------------------------
    # Save
    # ------------------------------------------------------------------

    def _save(self):
        data: dict[str, dict] = {}
        for full_key, var in self._vars.items():
            section, key = full_key.split(".", 1)
            data.setdefault(section, {})[key] = var.get()

        # Convert numeric fields
        for sec, key in [("tts", "rate"), ("tts", "volume")]:
            raw = data.get(sec, {}).get(key, "")
            try:
                data[sec][key] = float(raw) if "." in raw else int(raw)
            except ValueError:
                pass

        try:
            _save_conf(CONF_FILE, data)
            messagebox.showinfo("Сохранено", f"Конфиг сохранён:\n{CONF_FILE}")
        except Exception as e:
            messagebox.showerror("Ошибка", f"Не удалось сохранить:\n{e}")

    # ------------------------------------------------------------------
    # Style
    # ------------------------------------------------------------------

    def _apply_style(self):
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TNotebook", background="#1e1e2e", borderwidth=0)
        style.configure("TNotebook.Tab",
                         background="#313244", foreground="#cdd6f4",
                         padding=[12, 4], font=("Segoe UI", 9))
        style.map("TNotebook.Tab",
                  background=[("selected", "#89b4fa")],
                  foreground=[("selected", "#1e1e2e")])
        style.configure("TCombobox",
                         fieldbackground="#313244", background="#313244",
                         foreground="#cdd6f4", selectbackground="#45475a")
        style.configure("TSeparator", background="#45475a")


def main():
    app = ConfigurerApp()
    app.mainloop()


if __name__ == "__main__":
    main()
