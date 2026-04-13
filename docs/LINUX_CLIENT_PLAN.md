# План: Linux-клиент Юки

**Статус:** 📋 Запланировано  
**Файл:** `client/frontend_app_linux.py` — **отдельный клиент**, не замена Windows-версии  
**Точка входа:** `frontend_linux.py` (аналог `frontend.py`)

---

## Принципы

- `client/frontend_app.py` — Windows-клиент, **не трогаем**
- `client/frontend_app_linux.py` — Linux-клиент, **отдельный файл**
- Оба реализуют один и тот же WS-протокол
- Бэкенд не знает с какого клиента пришло подключение
- Максимум общего кода выносится в базовый класс `client/frontend_base.py`

---

## Структура после реализации

```
client/
├── frontend_base.py        # НОВЫЙ — общая логика (AudioPlayer, dispatch WS, dialogue)
├── frontend_app.py         # Windows — без изменений
├── frontend_app_linux.py   # НОВЫЙ — Linux-специфичный код
└── ws_client.py            # без изменений

frontend.py                 # без изменений (Windows)
frontend_linux.py           # НОВЫЙ — Linux entry point
```

---

## Задачи

### 1. Вынести общую логику в `frontend_base.py`

Всё что не зависит от платформы:
- `_AudioPlayer` (sounddevice — кроссплатформенный)
- `_dispatch_ws()` — обработка всех WS-сообщений
- `_apply_capabilities()` — capability negotiation
- `_send_ptt_audio()` — упаковка WAV и отправка
- `_on_ws_binary()`, `_on_ws_connected()`, `_on_ws_disconnected()`
- Диалоговый ввод (`_on_dialogue_submit`, `_on_dialogue_cancel`)
- Touch-зоны (`_detect_zone`, `_touch_tick`, `_cancel_touch`)

---

### 2. Позиционирование окна

**Windows:** `SystemParametersInfoW(SPI_GETWORKAREA)` — получает рабочую область с учётом таскбара.

**Linux (X11):**
```python
import subprocess, json
# xrandr или python-xlib для _NET_WORKAREA
result = subprocess.run(['xprop', '-root', '_NET_WORKAREA'], capture_output=True, text=True)
# парсим: _NET_WORKAREA(CARDINAL) = x, y, width, height
```

**Linux (Wayland fallback):**
```python
# Без доступа к _NET_WORKAREA — используем winfo_screenwidth/height
# и вычитаем примерную высоту панели (30px)
screen_w = self.root.winfo_screenwidth()
screen_h = self.root.winfo_screenheight()
x = screen_w - total_w - 10
y = screen_h - win_h - 30  # приблизительный отступ для панели
```

---

### 3. Прозрачность окна

**Windows:** `root.attributes("-transparentcolor", "#010101")` — конкретный цвет становится прозрачным.

**Linux:** `-transparentcolor` не поддерживается. Альтернативы:

**Вариант A — PNG с альфа-каналом (рекомендуется):**
Спрайты уже PNG с прозрачностью. Tkinter на Linux с compositing-менеджером (Picom, KWin, Mutter) корректно рендерит RGBA через:
```python
self.root.attributes("-alpha", 1.0)   # окно само по себе непрозрачное
# canvas bg совпадает с фоном рабочего стола — "псевдо-прозрачность"
# либо используем overrideredirect + rgba через PIL
```

**Вариант B — RGBA через PIL:**
```python
from PIL import Image, ImageTk
# Рендерим спрайт на прозрачный фон, передаём в canvas как RGBA PhotoImage
```

**Требование:** Compositor должен быть включён (Picom/KWin/Mutter). Без compositor — только прямоугольное окно.

---

### 4. Always-on-top

**Windows:** `root.attributes("-topmost", True)` — работает всегда.

**Linux X11:**
```python
root.attributes("-topmost", True)  # работает через _NET_WM_STATE_ABOVE
```

**Linux Wayland:**
`-topmost` игнорируется большинством Wayland-композиторов. Варианты:
- `wmctrl -r "Yuki" -b add,above` (если установлен wmctrl, только X11/XWayland)
- Принять как known limitation — задокументировать

---

### 5. PTT (push-to-talk)

**Windows:** `keyboard` модуль, без привилегий.

**Linux:** `keyboard` требует root или членства в группе `input`.

**Решение — `pynput`** (не требует root на большинстве дистрибутивов):
```python
from pynput import keyboard as kb

def _start_ptt(self):
    def on_press(key):
        if key == kb.Key.space and self._ctrl_held:
            # начать запись
    def on_release(key):
        if key == kb.Key.space and self._ptt_recording:
            # отправить аудио
    listener = kb.Listener(on_press=on_press, on_release=on_release)
    listener.daemon = True
    listener.start()
```

Определять Ctrl через `kb.Key.ctrl_l` / `kb.Key.ctrl_r`.

---

### 6. Активное окно (`context_update`)

**Windows:** Win32 API — `GetForegroundWindow`, `GetWindowTextW`, `QueryFullProcessImageNameW`.

**Linux X11 — `python-xlib`:**
```python
from Xlib import display, X
from Xlib.ext import ewmh

def get_foreground_info_linux():
    d = display.Display()
    e = ewmh.EWMH(d)
    win = e.getActiveWindow()
    if not win:
        return "", "", 0
    title = e.getWmName(win) or ""
    pid = win.get_full_property(d.intern_atom('_NET_WM_PID'), X.AnyPropertyType)
    pid_val = pid.value[0] if pid else 0
    exe = Path(f"/proc/{pid_val}/exe").resolve().name if pid_val else ""
    return title, exe, 0
```

**Linux Wayland:**
Доступ к чужим окнам заблокирован по дизайну. Деградация:
- `context_update` не отправляется
- Бэкенд уже обрабатывает это через fallback в `_build_workflow_context()`
- В capabilities бэкенд может НЕ включать `context_update` если клиент сообщил что он Linux/Wayland

**Определение Wayland vs X11:**
```python
is_wayland = os.environ.get("WAYLAND_DISPLAY") is not None
```

---

### 7. Медиаклавиши (в `mods/commands.py`)

**Windows:** `ctypes.windll.user32.keybd_event(0xB3, ...)`.

**Linux:**
```python
import subprocess
KEY_MAP = {
    "play_pause": "XF86AudioPlay",
    "next":       "XF86AudioNext",
    "prev":       "XF86AudioPrev",
    "vol_up":     "XF86AudioRaiseVolume",
    "vol_down":   "XF86AudioLowerVolume",
}
subprocess.run(["xdotool", "key", KEY_MAP[action]], check=False)
```

Это в `mods/commands.py` — нужна платформенная ветка, не в клиенте.

---

### 8. `window_utils.py` — платформенный модуль

Вынести платформозависимое в отдельные реализации:

```
core/
├── window_utils.py          # точка входа — определяет платформу и импортирует нужное
├── window_utils_win32.py    # текущий код (ctypes Win32)
└── window_utils_linux.py    # НОВЫЙ — python-xlib / Wayland fallback
```

`window_utils.py`:
```python
import sys
if sys.platform == "win32":
    from core.window_utils_win32 import get_foreground_info, get_window_minutes
else:
    from core.window_utils_linux import get_foreground_info, get_window_minutes
```

---

## Новые зависимости (Linux)

```bash
pip install pynput          # PTT без root
pip install python-xlib     # активное окно (X11)
sudo apt install xdotool    # медиаклавиши (опционально)
# Compositor (один из):
sudo apt install picom      # X11 compositor для прозрачности
# KWin (KDE) или Mutter (GNOME) — уже встроены
```

---

## Ограничения Linux-клиента

| Функция | X11 | Wayland |
|---------|-----|---------|
| Прозрачный фон | ✅ (с compositor) | ⚠️ зависит от DE |
| Always-on-top | ✅ | ⚠️ зависит от compositor |
| PTT (Ctrl+Space) | ✅ pynput | ✅ pynput |
| Активное окно | ✅ python-xlib | ❌ недоступно (деградация) |
| TTS аудио | ✅ sounddevice/PulseAudio | ✅ |
| Медиаклавиши | ✅ xdotool | ✅ xdotool |

---

## Known limitations

- На Wayland `context_update` не работает — бэкенд не включит его в capabilities
- Прозрачность без compositor даёт серый/чёрный фон вместо прозрачного
- `keyboard` модуль (из `mods/ears.py`) на Linux требует root — заменяется на `pynput` в Linux-клиенте

---

*Теги: #linux #клиент #план #x11 #wayland*
