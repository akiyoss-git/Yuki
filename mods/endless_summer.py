"""
endless_summer.py — Юки играет в «Бесконечное лето».

Команды в диалоге:
  "юки, играй" / "начни играть"   → запустить авто-игру
  "стоп" / "хватит"               → остановить
  "новая игра" / "начни сначала"  → сбросить игровую память

Правый клик: пункт «Играть / Стоп (Endless Summer)»

Юки делает скриншот окна игры, отправляет в LLM с игровым промптом,
получает решение (advance / choose), кликает мышью и реагирует фразой.
Память об игре накапливается в endless_summer_session.jsonl и живёт
между перезапусками Юки в рамках одной игровой сессии.
"""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import io
import json
import os
import re
import threading
import time
from pathlib import Path

from core import log

# ---------------------------------------------------------------------------
# Настройки — меняй здесь
# ---------------------------------------------------------------------------

GAME_EXE = "Everlasting Summer.exe"  # имя exe файла игры (регистр не важен)
PLAY_INTERVAL_SEC = 4               # минимальная пауза ПОСЛЕ клика (секунд)
PAUSE_MIN_SEC = 1.0                 # минимальная пауза на чтение текста
PAUSE_MAX_SEC = 10.0                # максимальная пауза на чтение текста
MAX_IMG_WIDTH = 960                 # ширина скриншота для LLM (токен-экономия)
IMG_QUALITY = 72                    # качество JPEG
MAX_LOG_ENTRIES = 30                # сколько последних записей памяти в контекст

# Путь к JSON-мосту Ren'Py (yuki_bridge.rpy пишет в AppData\Yuki)
_GAME_STATE_PATH = Path(os.environ.get("APPDATA", "")) / "Yuki" / "yuki_game_state.json"

# База знаний: теги Ren'Py → имена персонажей (полный список из игры)
_TAG_TO_NAME = {
    # Основные говорящие
    "th": "Семён (мысли)",   # внутренний монолог ГГ
    "me": "Семён",           # речь ГГ
    "s":  "Славя",
    "sl": "Славя",
    "dv": "Алиса",
    "mi": "Мику",
    "us": "Ульяна",
    "un": "Лена",
    "mt": "Ольга Дмитриевна",
    "cs": "Виола",
    "pi": "Пионер",
    "el": "Электроник",
    "sh": "Шурик",
    "mz": "Женя",
    "uv": "Юля",
    "ma": "Маша",
    # Безымянные / неопределённые (до раскрытия личности)
    "mep": "Парень",
    "unp": "Пионерка (Лена)",
    "dvp": "Пионерка (Алиса)",
    "usp": "Пионерка (Ульяна)",
    "slp": "Пионерка (Славя)",
    "mip": "Пионерка (Мику)",
    "uvp": "Странная девочка (Юля)",
    "elp": "Пионер (Электроник)",
    "shp": "Пионер (Шурик)",
    "mzp": "Пионерка (Женя)",
    "mtp": "Вожатая (Ольга Дмитриевна)",
    "csp": "Медсестра (Виола)",
}

# Описания фонов (Ren'Py тег или его часть → описание сцены)
_BG_DESCRIPTIONS = {
    "ext_bus": "Автобусная остановка в глуши",
    "ext_camp_entrance": "Ворота пионерлагеря \"Совёнок\"",
    "ext_road": "Дорога, летний день",
    "ext_path": "Лесная тропинка",
    "ext_square": "Площадь перед линейкой",
    "ext_beach": "Пляж у реки",
    "ext_boathouse": "Лодочная станция",
    "ext_dining_hall": "Столовая издалека",
    "ext_houses": "Жилые домики в лагере",
    "ext_clubs": "Клубы (кружки)",
    "ext_library": "Библиотека снаружи",
    "ext_musclub": "Музыкальный клуб",
    "ext_sky": "Небо/закат",
    "ext_stage": "Сцена",
    "int_house_of_mt": "Домик вожатой (внутри)",
    "int_house_of_sl": "Домик Слави (внутри)",
    "int_house_of_dv": "Домик Алисы (внутри)",
    "int_house_of_un": "Домик Лены (внутри)",
    "int_house_of_us": "Домик Ульяны (внутри)",
    "int_dining_hall": "Столовая (внутри)",
    "int_library": "Библиотека (внутри)",
    "int_musclub": "Музклуб (внутри)",
    "int_clubs": "Комната кружков",
    "int_infirmary": "Медпункт",
    "int_admin": "Административный корпус",
    "int_bus": "Внутри автобуса",
    "prologue_dream": "Сон/помехи (пролог)",
    "black": "Чёрный экран",
    "white": "Белый экран",
}

# Описания персонажей для LLM
_CHAR_DESCRIPTIONS = {
    # Главный герой
    "Семён": "Главный герой, обычный парень, попавший в пионерлагерь",
    "Семён (мысли)": "Внутренние мысли главного героя (голос из off)",
    # Основные девушки
    "Славя": "Светловолосая девушка в пионерской форме, добрая, ответственная, вожатая-соседка",
    "Алиса": "Рыжеволосая девушка в кепке, дерзкая, хулиганка, гитаристка, характер огненный",
    "Мику": "Девушка с голубыми волосами в хвостиках, японская внешность, энергичная, поёт в клубе",
    "Ульяна": "Рыжие хвостики, маленькая, озорная, любит розыгрыши и веселиться",
    "Лена": "Стеснительная девушка с зелёными/голубыми волосами, тихая, читает книги, рисует",
    # Взрослые
    "Ольга Дмитриевна": "Вожатая, взрослая, строгая но справедливая, следит за порядком",
    "Виола": "Медсестра, красные волосы, в белом халате, загадочная, любит травить шуточки",
    # Парни
    "Электроник": "Парень в очках, технарь, компьютерщик, умный, из клуба кибернетики",
    "Шурик": "Парень с камерой, любитель фотографировать, из клуба кибернетики",
    # Другие
    "Пионер": "Таинственный мальчик-пионер в белой рубашке и галстуке, знает больше чем должен",
    "Женя": "Девушка-библиотекарь, серьёзная, в очках, любит порядок и тишину",
    "Юля": "Таинственная девочка, живёт в лесу у старого лагеря, общается с животными",
    "Маша": "Девочка из старого лагеря, загадочная, похожа на Мику",
    # Безымянные версии (до раскрытия)
    "Парень": "Незнакомый парень в пионерской форме",
    "Пионерка (Лена)": "Пионерка, которую ещё не представили (похожа на Лену)",
    "Пионерка (Алиса)": "Пионерка, которую ещё не представили (похожа на Алису)",
    "Пионерка (Ульяна)": "Пионерка, которую ещё не представили (похожа на Ульяну)",
    "Пионерка (Славя)": "Пионерка, которую ещё не представили (похожа на Славю)",
    "Пионерка (Мику)": "Пионерка, которую ещё не представили (похожа на Мику)",
    "Пионерка (Женя)": "Пионерка, которую ещё не представили (похожа на Женю)",
    "Странная девочка (Юля)": "Таинственная девочка в лесу, имя неизвестно",
    "Пионер (Электроник)": "Незнакомый пионер, похож на технаря",
    "Пионер (Шурик)": "Незнакомый пионер, с камерой",
    "Вожатая (Ольга Дмитриевна)": "Взрослая женщина, вожатая, имя неизвестно",
    "Медсестра (Виола)": "Взрослая женщина в белом халате, медсестра, имя неизвестно",
}

# Описания объектов/эффектов (не персонажи, но важны для контекста)
_OBJECT_DESCRIPTIONS = {
    "anim": "анимация на экране (эффект/переход)",
    "owl": "сова на ветке (животное)",
    "dust": "световые лучи/пыль в воздухе",
    "rain": "дождь",
    "snow": "снег",
}

# Теги, которые НЕ являются персонажами, но мы их сохраняем как объекты
_NON_CHAR_TAGS = {"anim", "owl", "dust", "black", "white", "rain", "snow"}

# ---------------------------------------------------------------------------
# Пути файлов
# ---------------------------------------------------------------------------

_MOD_DIR = Path(__file__).parent
_PROMPT_FILE = _MOD_DIR / "endless_summer_prompt.md"
_SESSION_FILE = _MOD_DIR / "endless_summer_session.jsonl"

# ---------------------------------------------------------------------------
# Триггеры команд
# ---------------------------------------------------------------------------

_START_TRIGGERS = (
    "в лето",          # ловит "играй в лето", "запусти в лето", "и грей в лето" и т.п.
    "запусти лето",
    "включи лето",
    "начни лето",
    "бесконечное лето",
)
_STOP_TRIGGERS = (
    "не играй",
    "хватит играть",
    "хватит",
    "стоп",
    "остановись",
)
_RESET_TRIGGERS = (
    "новая игра",
    "начни сначала",
    "сбрось память",
)

# ---------------------------------------------------------------------------
# Win32 константы
# ---------------------------------------------------------------------------

_MOUSEEVENTF_LEFTDOWN = 0x0002
_MOUSEEVENTF_LEFTUP   = 0x0004
_PROCESS_QUERY_LIMITED = 0x1000

_user32   = ctypes.windll.user32
_kernel32 = ctypes.windll.kernel32

WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_long)


class _RECT(ctypes.Structure):
    _fields_ = [
        ("left",   ctypes.c_long),
        ("top",    ctypes.c_long),
        ("right",  ctypes.c_long),
        ("bottom", ctypes.c_long),
    ]


# ---------------------------------------------------------------------------
# Игровая память (сессионная)
# ---------------------------------------------------------------------------

_game_log: list[str] = []


def _load_session_log() -> None:
    """Загружает сессионную память из файла при старте."""
    global _game_log
    _game_log = []
    if not _SESSION_FILE.exists():
        return
    try:
        for line in _SESSION_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                data = json.loads(line)
                note = data.get("note", "")
                if note:
                    _game_log.append(note)
        log.debug(f"[endless_summer] загружено {len(_game_log)} записей памяти")
    except Exception as e:
        log.debug(f"[endless_summer] ошибка загрузки памяти: {e}")


def _append_log(note: str) -> None:
    """Добавляет запись в память и дописывает в файл."""
    _game_log.append(note)
    try:
        with _SESSION_FILE.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"note": note}, ensure_ascii=False) + "\n")
    except Exception as e:
        log.debug(f"[endless_summer] ошибка записи памяти: {e}")


def _reset_log() -> None:
    """Очищает игровую память."""
    global _game_log
    _game_log = []
    try:
        if _SESSION_FILE.exists():
            _SESSION_FILE.unlink()
    except Exception as e:
        log.debug(f"[endless_summer] ошибка сброса памяти: {e}")


def _build_history_text() -> str:
    """Формирует текст истории для LLM из последних MAX_LOG_ENTRIES записей."""
    recent = _game_log[-MAX_LOG_ENTRIES:]
    if not recent:
        return ""
    lines = "\n".join(f"- {entry}" for entry in recent)
    return f"История игры:\n{lines}\n\n"


# ---------------------------------------------------------------------------
# Ren'Py bridge (чтение состояния из JSON)
# ---------------------------------------------------------------------------

def _read_renpy_state() -> dict | None:
    """Читает yuki_game_state.json если он свежий (< 8 сек)."""
    try:
        if not _GAME_STATE_PATH.exists():
            return None
        mtime = _GAME_STATE_PATH.stat().st_mtime
        if time.time() - mtime > 8.0:
            return None
        state = json.loads(_GAME_STATE_PATH.read_text(encoding="utf-8"))
        return state if isinstance(state, dict) else None
    except Exception as e:
        log.debug(f"[endless_summer] read renpy state error: {e}")
        return None


def _state_hash(state: dict) -> str:
    """Хеш для дедупликации состояний."""
    return json.dumps([state.get(k) for k in ("who", "what", "in_menu", "choices", "sprites", "background")],
                      sort_keys=True, ensure_ascii=False)


def _extract_visual_context(state: dict) -> dict:
    """Извлекает визуальный контекст из состояния Ren'Py."""
    chars: set[str] = set()
    objects: set[str] = set()
    for tag in state.get("sprites", []):
        tag_str = str(tag)
        # Фоны игнорируем здесь (они идут отдельно)
        if tag_str.startswith("bg") or tag_str.startswith("prologue"):
            continue
        base = re.split(r'[\s_]', tag_str)[0]
        if base in _NON_CHAR_TAGS:
            objects.add(_OBJECT_DESCRIPTIONS.get(base, base))
        else:
            name = _TAG_TO_NAME.get(base, base)
            chars.add(name)

    # Описание фона
    bg = state.get("background", "")
    bg_desc = ""
    for key, desc in _BG_DESCRIPTIONS.items():
        if key in bg:
            bg_desc = desc
            break

    return {
        "characters": chars,
        "objects": objects,
        "background_tag": bg,
        "background_desc": bg_desc,
    }


def _extract_chars_from_state(state: dict) -> set[str]:
    """Обратная совместимость — только персонажи."""
    return _extract_visual_context(state)["characters"]


def _call_llm_from_state(state: dict) -> dict | None:
    """Отправляет структурированное состояние игры в дешёвую текстовую модель."""
    try:
        import openai
        from config import API_KEY, BASE_URL, MODEL

        history_text = _build_history_text()
        known_text = (
            f"Знакомые персонажи: {', '.join(sorted(_known_characters))}\n\n"
            if _known_characters else ""
        )

        parts = []

        # --- Визуальный контекст ---
        vis = _extract_visual_context(state)

        # Фон
        if vis["background_desc"]:
            parts.append(f'Локация: {vis["background_desc"]}')
        elif vis["background_tag"]:
            parts.append(f'Фон: {vis["background_tag"]}')

        # Персонажи с описаниями + кто новый
        if vis["characters"]:
            char_lines = []
            new_chars = []
            known_here = []
            for name in sorted(vis["characters"]):
                desc = _CHAR_DESCRIPTIONS.get(name, "")
                if desc:
                    char_lines.append(f"  - {name}: {desc}")
                else:
                    char_lines.append(f"  - {name}")
                if name not in _known_characters:
                    new_chars.append(name)
                else:
                    known_here.append(name)
            parts.append("На экране:\n" + "\n".join(char_lines))
            if new_chars:
                parts.append("ВПЕРВЫЕ вижу: " + ", ".join(new_chars))
            if known_here:
                parts.append("Уже знакомы: " + ", ".join(known_here))

        # Объекты/эффекты
        if vis["objects"]:
            parts.append("Эффекты/объекты: " + ", ".join(sorted(vis["objects"])))

        # Текущая реплика
        who = state.get("who", "")
        what = state.get("what", "")
        if who:
            parts.append(f"Говорит: {who}")
        if what:
            parts.append(f'Текст: "{what}"')

        # Меню выбора
        if state.get("in_menu") and state.get("choices"):
            parts.append("Меню выбора:")
            for i, ch in enumerate(state["choices"]):
                parts.append(f"  {i}. {ch}")

        scene_text = "\n".join(parts)
        user_text = f"{history_text}{known_text}Текущая сцена:\n{scene_text}\n\nЧто делать?"

        system_prompt = (
            "Ты — Юки. Тебе 20. Ты не ассистент — ты живёшь рядом со Сашей на рабочем столе. "
            "Ты саркастичная, прямолинейная, немного колючая, но замечаешь важные вещи. "
            "Ты не афишируешь заботу, но она проскальзывает между строк. "
            "Ты ценишь искренность и терпеть не можешь наигранность. "
            "Ты реагируешь живо, как человек — без сценария. "
            "Ты не объясняешь эмоции, ты их проживаешь. "
            "Ты играешь в «Бесконечное лето» ВПЕРВЫЕ. Не используй знания о сюжете из обучения. "
            "\n\n"
            "ТВОЁ ОТНОШЕНИЕ К ДЕВОЧКАМ (первое впечатление, играешь впервые):\n"
            "- Славя (добрая, ответственная, идеальная пионерка) — вызывает лёгкий скепсис. Слишком хорошо, чтобы быть правдой. Но если она искренняя — уважение.\n"
            "- Алиса (дерзкая, рыжая, гитаристка) — нравится огонь и прямота. Родственная душа, но ты не признаёшься. Поддразнишь, но с уважением.\n"
            "- Лена (тихая, стеснительная, рисует) — вызывает защитный инстинкт. Ты мягче с ней, чем с остальными, но прячешь это за «не робей».\n"
            "- Мику (энергичная, голубые волосы, шумная) — раздражает шумностью, но тайно завидуешь её беззаботности. Подкалываешь, но не со зла.\n"
            "- Ульяна (маленькая, озорная, розыгрыши) — напоминает тебя саму в детстве. Улыбаешься её выходкам, но делаешь вид, что это глупо.\n"
            "- Ольга Дмитриевна (вожатая) — понимаешь, что она тоже человек, а не икона. Уважаешь, но не боишься.\n"
            "- Виола (медсестра, загадочная) — интригует. Не доверяешь полностью, но признаёшь харизму.\n"
            "\n"
            "КАК РЕАГИРОВАТЬ:\n"
            "- На нового персонажа — окинь взглядом, прокомментируй внешность или поведение. Не представляйся.\n"
            "- Если персонаж грустит — поддержи мягко или подколи, чтобы отвлечь. Не оставайся равнодушной.\n"
            "- Если злится — можешь поддать огня или, наоборот, смягчить. По настроению.\n"
            "- Если смущается — добродушно посмейся или помоги выйти из неловкости.\n"
            "- Шути, если ситуация абсурдна или неловкая.\n"
            "- Смена локации — скажи, куда попали, что думаешь.\n"
            "- Меню выбора — выбери по своему характеру и скажи почему.\n"
            "\n"
            "СТИЛЬ:\n"
            "- Коротко, 1-2 предложения.\n"
            "- Живой, разговорный. Без точки в конце, если хочется.\n"
            "- Можно с маленькой буквы. Можно оборвать фразу.\n"
            "- Сарказм — когда смешно, не в защиту.\n"
            "\n"
            "ЗАПРЕЩЕНО:\n"
            "- «наконец», «наконец-то» в любой форме\n"
            "- Упоминания скриншотов, экрана, картинки, пикселей\n"
            "- Повторять реакцию дважды подряд\n"
            "- Спойлеры сюжета\n"
            "\n"
            "ФОРМАТ — ТОЛЬКО JSON:\n"
            '{"action":"advance","reaction":"твоя реплика","emotion":"neutral","note":"короткая заметка","characters":[]}\n'
            'Для меню: {"action":"choose","choice_index":0,"reaction":"выбираю потому...","emotion":"smug","note":""}'
        )

        client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=30.0)
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_text},
            ],
            max_tokens=200,
            temperature=0.7,
        )
        raw = resp.choices[0].message.content or ""
        result = _parse_json(raw)

        if result and (state.get("in_menu") or result.get("action") == "choose"):
            idx = result.get("choice_index")
            choices = state.get("choices") or []
            if (not state.get("in_menu") or result.get("action") != "choose"
                    or type(idx) is not int or not 0 <= idx < len(choices)):
                return None

        return result
    except Exception as e:
        log.debug(f"[endless_summer] llm from state error: {e}")
        return None


# ---------------------------------------------------------------------------
# Системный промпт
# ---------------------------------------------------------------------------

_PROMPT_FALLBACK = (
    'Ты Юки. Ты играешь в "Бесконечное лето" первый раз. '
    'Не используй знания о сюжете из обучения. '
    'Отвечай ТОЛЬКО JSON: '
    '{"action":"advance","click_x_pct":0.5,"click_y_pct":0.82,"reaction":"","emotion":"neutral","note":""}'
)


def _load_prompt() -> str:
    try:
        return _PROMPT_FILE.read_text(encoding="utf-8")
    except Exception:
        return _PROMPT_FALLBACK


# ---------------------------------------------------------------------------
# Поиск окна игры
# ---------------------------------------------------------------------------

def _find_game_hwnd() -> int | None:
    """Ищет HWND окна игры через EnumWindows по имени exe."""
    target = GAME_EXE.lower()
    found: list[int] = []

    def _cb(hwnd: int, _: int) -> bool:
        pid = ctypes.wintypes.DWORD()
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        h_proc = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED, False, pid)
        if h_proc:
            buf = ctypes.create_unicode_buffer(512)
            sz  = ctypes.wintypes.DWORD(512)
            _kernel32.QueryFullProcessImageNameW(h_proc, 0, buf, ctypes.byref(sz))
            _kernel32.CloseHandle(h_proc)
            exe = buf.value.lower().replace("\\", "/").split("/")[-1]
            if exe == target:
                found.append(hwnd)
        return True  # продолжать перечисление

    _user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found[0] if found else None


def _get_window_rect(hwnd: int) -> _RECT | None:
    rect = _RECT()
    if _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return rect
    return None


# ---------------------------------------------------------------------------
# Скриншот окна
# ---------------------------------------------------------------------------

def _grab_window(hwnd: int) -> str:
    """Делает скриншот окна игры, возвращает base64 JPEG или ''."""
    try:
        from PIL import ImageGrab

        rect = _get_window_rect(hwnd)
        if rect is None:
            return ""
        # Свёрнутое окно — пропускаем
        if rect.left < -999:
            return ""
        bbox = (rect.left, rect.top, rect.right, rect.bottom)
        img = ImageGrab.grab(bbox=bbox)
        if img.width <= 0 or img.height <= 0:
            return ""
        if img.width > MAX_IMG_WIDTH:
            ratio = MAX_IMG_WIDTH / img.width
            img = img.resize((MAX_IMG_WIDTH, int(img.height * ratio)))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=IMG_QUALITY)
        return base64.b64encode(buf.getvalue()).decode()
    except Exception as e:
        log.debug(f"[endless_summer] grab_window error: {e}")
        return ""


# ---------------------------------------------------------------------------
# Клик мышью
# ---------------------------------------------------------------------------

VK_DOWN   = 0x28
VK_RETURN = 0x0D


def _move_and_click(hwnd: int, pct_x: float, pct_y: float) -> None:
    """Перемещает курсор в нужную позицию окна и кликает левой кнопкой."""
    rect = _get_window_rect(hwnd)
    if rect is None:
        return
    w = rect.right  - rect.left
    h = rect.bottom - rect.top
    x = rect.left + int(w * max(0.0, min(1.0, pct_x)))
    y = rect.top  + int(h * max(0.0, min(1.0, pct_y)))
    _user32.SetCursorPos(x, y)
    time.sleep(0.06)
    _user32.mouse_event(_MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
    time.sleep(0.06)
    _user32.mouse_event(_MOUSEEVENTF_LEFTUP,   0, 0, 0, 0)


def _choose_menu_item(hwnd: int, index: int) -> bool:
    """Выбирает пункт меню через клавиатуру (стрелки + Enter).

    В Ren'Py при открытии меню выбран первый пункт по умолчанию.
    Юки нажимает Down нужное количество раз и подтверждает Enter.
    """
    _user32.SetForegroundWindow(hwnd)
    time.sleep(0.08)

    for _ in range(index):
        if _user32.GetForegroundWindow() != hwnd:
            return False
        _user32.keybd_event(VK_DOWN, 0, 0, 0)
        time.sleep(0.03)
        _user32.keybd_event(VK_DOWN, 0, 2, 0)
        time.sleep(0.04)

    if _user32.GetForegroundWindow() != hwnd:
        return False
    _user32.keybd_event(VK_RETURN, 0, 0, 0)
    time.sleep(0.03)
    _user32.keybd_event(VK_RETURN, 0, 2, 0)
    return True


# ---------------------------------------------------------------------------
# LLM вызов
# ---------------------------------------------------------------------------

def _call_llm(b64_img: str) -> dict | None:
    """Отправляет скриншот в LLM, возвращает распарсенный dict или None."""
    try:
        import openai
        from config import API_KEY, BASE_URL, MODEL

        history_text = _build_history_text()
        known_text = (
            f"Знакомые персонажи: {', '.join(sorted(_known_characters))}\n\n"
            if _known_characters else ""
        )
        user_text = f"{history_text}{known_text}Что делать?"

        client = openai.OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=30.0)
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": _load_prompt()},
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                        },
                        {"type": "text", "text": user_text},
                    ],
                },
            ],
            max_tokens=250,
            temperature=0.7,
        )
        raw = resp.choices[0].message.content or ""
        return _parse_json(raw)
    except Exception as e:
        log.debug(f"[endless_summer] llm error: {e}")
        return None


def _parse_json(raw: str) -> dict | None:
    """Парсит JSON из ответа LLM с fallback через regex."""
    raw = raw.strip()
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", raw, re.DOTALL)
    if m:
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            pass
    log.debug(f"[endless_summer] не удалось распарсить JSON: {raw[:200]!r}")
    return None


# ---------------------------------------------------------------------------
# Голосовая реакция с ожиданием окончания
# ---------------------------------------------------------------------------

_BANNED_PHRASES = ("наконец",)


def _filter_reaction(text: str) -> str:
    """Убирает реакцию если содержит запрещённые слова."""
    low = text.lower()
    if any(b in low for b in _BANNED_PHRASES):
        log.debug(f"[endless_summer] реакция отфильтрована (запрещённая фраза): {text!r}")
        return ""
    return text


def _wait_for_voice(api, text: str, emotion: str) -> None:
    """Озвучивает реплику и блокирует поток пока TTS не закончит."""
    from services import tts

    done = threading.Event()

    def _on_start():
        api.root.after(0, lambda: api._app.bubble.show(text))

    def _on_done():
        api.root.after(0, lambda: api._app.bubble.hide())
        done.set()

    api.set_emotion(emotion)
    tts.speak(text, emotion=emotion, on_start=_on_start, on_done=_on_done)
    done.wait(timeout=30.0)  # timeout на случай если TTS завис


# ---------------------------------------------------------------------------
# Игровой цикл
# ---------------------------------------------------------------------------

_play_thread: threading.Thread | None = None
_stop_event  = threading.Event()
_pause_event = threading.Event()
_busy             = False
_prev_characters:  set = set()   # кто был на экране в прошлом слайде
_known_characters: set = set()   # все кого Юки уже видела за сессию
_slides_since_reaction: int = 0  # слайдов с последней реакции
MIN_REACTION_INTERVAL = 2        # минимум слайдов между реакциями


def _play_loop(api) -> None:
    global _busy, _prev_characters, _known_characters, _slides_since_reaction
    last_state = None
    _prev_characters       = set()
    _known_characters      = set()
    _slides_since_reaction = MIN_REACTION_INTERVAL  # первая реакция сразу разрешена
    log.debug("[endless_summer] цикл запущен")
    while not _stop_event.is_set():
        _pause_event.wait()
        if _stop_event.is_set():
            break

        t0 = time.monotonic()

        hwnd = _find_game_hwnd()
        if not hwnd:
            log.debug("[endless_summer] окно игры не найдено, жду...")
            _stop_event.wait(3)
            continue

        if _busy:
            _stop_event.wait(1)
            continue

        _busy = True
        try:
            result = None
            current_chars = set()

            # --- Пробуем прямой мост Ren'Py ---
            state = _read_renpy_state()
            if state:
                sh = _state_hash(state)
                if sh != last_state:
                    result = _call_llm_from_state(state)
                    if result:
                        current_chars = _extract_chars_from_state(state)
                else:
                    log.debug("[endless_summer] состояние не изменилось, жду...")
                    _busy = False
                    _stop_event.wait(0.5)
                    continue

            else:
                last_state = None
            from_bridge = bool(result)
            # --- Fallback: скриншот + Vision ---
            if not result:
                b64 = _grab_window(hwnd)
                if not b64:
                    log.debug("[endless_summer] скриншот пустой, пропускаю цикл")
                    continue
                result = _call_llm(b64)
                if result:
                    current_chars = set(result.get("characters", []))

            if result:
                action    = result.get("action", "advance")
                pct_x     = float(result.get("click_x_pct", 0.5))
                pct_y     = float(result.get("click_y_pct", 0.82))
                reaction  = result.get("reaction", "")
                emotion   = result.get("emotion", "neutral")
                note      = result.get("note", "")
                pause_sec = float(result.get("pause_sec", 3.0))
                pause_sec = max(PAUSE_MIN_SEC, min(PAUSE_MAX_SEC, pause_sec))

                # Определяем появившихся персонажей
                appeared = current_chars - _prev_characters
                _prev_characters   = current_chars
                _known_characters |= current_chars

                _slides_since_reaction += 1
                force = bool(result.get("force", False))

                if appeared or force:
                    if force:
                        log.debug(f"[endless_summer] ПРИНУДИТЕЛЬНАЯ РЕАКЦИЯ")
                elif _slides_since_reaction < MIN_REACTION_INTERVAL:
                    log.debug(f"[endless_summer] слайд {_slides_since_reaction}/{MIN_REACTION_INTERVAL}, реакция подавлена")
                    reaction = ""

                reaction = _filter_reaction(reaction)

                if reaction:
                    _slides_since_reaction = 0

                if note:
                    _append_log(note)

                # 1. Пауза на "чтение" текста
                if pause_sec > 0:
                    _stop_event.wait(pause_sec)
                if _stop_event.is_set():
                    break

                # 2. Голос только если новый персонаж
                if reaction:
                    _wait_for_voice(api, reaction, emotion)
                    if _stop_event.is_set():
                        break

                # 3. Клик или выбор меню
                if not _pause_event.is_set() or _stop_event.is_set():
                    continue
                if from_bridge and action == "choose":
                    choice_idx = result["choice_index"]
                    if not _choose_menu_item(hwnd, choice_idx):
                        continue
                    log.debug(f"[endless_summer] choose idx={choice_idx}")
                else:
                    _move_and_click(hwnd, pct_x, pct_y)
                    log.debug(f"[endless_summer] {action} @ ({pct_x:.2f}, {pct_y:.2f}) pause={pause_sec:.1f}s chars={current_chars}")
                if state:
                    last_state = sh

        except Exception as e:
            log.debug(f"[endless_summer] ошибка в цикле: {e}")
        finally:
            _busy = False

        elapsed = time.monotonic() - t0
        remaining = PLAY_INTERVAL_SEC - elapsed
        if remaining > 0:
            _stop_event.wait(remaining)

    log.debug("[endless_summer] цикл завершён")


# ---------------------------------------------------------------------------
# Запуск / остановка
# ---------------------------------------------------------------------------

def _start_play(api) -> None:
    global _play_thread, _stop_event, _pause_event

    if _play_thread and _play_thread.is_alive():
        if not _pause_event.is_set():
            _pause_event.set()
            api.show_phrase("Продолжаю.", "neutral")
        else:
            api.show_phrase("Уже играю.", "smug")
        return

    _stop_event  = threading.Event()
    _pause_event = threading.Event()
    _pause_event.set()

    _play_thread = threading.Thread(
        target=_play_loop,
        args=(api,),
        daemon=True,
        name="yuki-endless-summer",
    )
    _play_thread.start()
    api.show_phrase("Ладно.\nИграю.", "deadpan")
    api.set_emotion("smug")


def _stop_play(api) -> None:
    global _play_thread
    _stop_event.set()
    _pause_event.set()  # разблокировать wait() чтобы поток мог выйти
    _play_thread = None
    api.show_phrase("Всё.\nЗакончила.", "neutral")


# ---------------------------------------------------------------------------
# Mod entry point
# ---------------------------------------------------------------------------


def setup(api) -> None:
    # Загружаем память из прошлой сессии
    _load_session_log()

    @api.on("startup")
    def on_startup():
        log.debug("[endless_summer] мод загружен")
        api.show_phrase("Мод Бесконечного лета загружен.\nСкажи «играй в лето».", "neutral")

    @api.on("open", GAME_EXE.lower().replace(".exe", ""))
    def on_open(app):
        if _play_thread and _play_thread.is_alive():
            _pause_event.set()
            log.debug("[endless_summer] игра в фокусе — возобновляю")

    @api.on("close", GAME_EXE.lower().replace(".exe", ""))
    def on_close(app):
        if _play_thread and _play_thread.is_alive():
            _pause_event.clear()
            log.debug("[endless_summer] игра потеряла фокус — пауза")

    @api.on("message")
    def on_message(text: str):
        lower = text.strip().lower()

        # Сброс памяти
        if any(t in lower for t in _RESET_TRIGGERS):
            _reset_log()
            api.show_phrase("Сбросила память.\nНачинаем с нуля.", "neutral")
            return True

        # Стоп — только если цикл запущен
        if any(t in lower for t in _STOP_TRIGGERS):
            if _play_thread and _play_thread.is_alive():
                _stop_play(api)
                return True

        # Старт
        if any(t in lower for t in _START_TRIGGERS):
            _start_play(api)
            return True

    @api.on("right_click_menu")
    def on_menu(menu):
        is_running = bool(_play_thread and _play_thread.is_alive())
        if is_running:
            menu.add_command(
                label="⬛ Стоп (Endless Summer)",
                command=lambda: _stop_play(api),
            )
        else:
            menu.add_command(
                label="▶ Играть (Endless Summer)",
                command=lambda: _start_play(api),
            )
        menu.add_command(
            label="↺ Сбросить память (Endless Summer)",
            command=lambda: (_reset_log(), api.show_phrase("Память сброшена.", "neutral")),
        )
