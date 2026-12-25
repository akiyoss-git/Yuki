import os
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Base directory — корень дистрибутива (работает и в exe, и в dev-режиме)
# ---------------------------------------------------------------------------


def _base_dir() -> Path:
    """Корень дистрибутива: папка с exe (frozen) или папка проекта (dev)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).parent


BASE_DIR = _base_dir()
MODS_DIR = BASE_DIR / "mods"
ASSETS_DIR = BASE_DIR / "assets"
MEMORY_DIR = BASE_DIR / "memory" / "Yuki"
MODELS_DIR = BASE_DIR / "models"
LOGS_DIR = BASE_DIR / "logs"
SOUL_FILE = BASE_DIR / "SOUL.md"
SOUL_DEFAULT = BASE_DIR / "SOUL.md.default"
CONF_FILE = BASE_DIR / "yuki.conf"

# ---------------------------------------------------------------------------
# Конфиг — yuki.conf (TOML) с fallback на .env для dev-режима
# ---------------------------------------------------------------------------


def _load_conf() -> dict:
    """Загружает yuki.conf если существует, иначе возвращает пустой dict."""
    if not CONF_FILE.exists():
        return {}
    try:
        import tomllib

        return tomllib.loads(CONF_FILE.read_text(encoding="utf-8"))
    except Exception as e:
        print(f"⚠️  Ошибка чтения yuki.conf: {e}", file=sys.stderr)
        return {}


_conf = _load_conf()

# Fallback: .env для dev-режима
if not _conf:
    try:
        from dotenv import load_dotenv

        load_dotenv()
    except ImportError:
        pass


def _get(section: str, key: str, env_var: str, default: str = "") -> str:
    """Читает из yuki.conf → os.environ → default."""
    val = _conf.get(section, {}).get(key)
    if val is not None:
        return str(val)
    return os.getenv(env_var, default)


# Проверяем наличие критических ключей
def _check_env():
    missing = []
    if not _get("api", "llm_key", "LLM_API_KEY"):
        missing.append("LLM_API_KEY / [api] llm_key")
    if not _get("api", "tg_token", "TG_BOT_TOKEN"):
        missing.append("TG_BOT_TOKEN / [api] tg_token")
    if missing:
        print(f"⚠️  Предупреждение: Не найдены: {', '.join(missing)}", file=sys.stderr)
        print(
            f"   Запустите YukiConfigurer.exe или заполните yuki.conf / .env",
            file=sys.stderr,
        )


_check_env()

MEMORY_OBSIDIAN_PATH = _conf.get("memory", {}).get("obsidian_vault", "")

# LightRAG settings (по умолчанию Ollama — бесплатно, локально)
LIGHTRAG_DIR = str(MEMORY_DIR / "lightrag")
LIGHTRAG_LLM_MODEL = _get(
    "memory", "lightrag_model", "LIGHTRAG_LLM_MODEL", "qwen3:8b"
)
LIGHTRAG_LLM_QUERY_MODEL = _get(
    "memory", "lightrag_query_model", "LIGHTRAG_LLM_QUERY_MODEL", "qwen2.5:1.5b"
)
LIGHTRAG_LLM_BASE_URL = _get(
    "memory", "lightrag_base_url", "LIGHTRAG_LLM_BASE_URL", "http://localhost:11434"
)
LIGHTRAG_LLM_API_KEY = _get(
    "memory", "lightrag_api_key", "LIGHTRAG_LLM_API_KEY", "ollama"
)
LIGHTRAG_EMBEDDING_MODEL = _get(
    "memory", "embedding_model", "LIGHTRAG_EMBEDDING_MODEL", "nomic-embed-text"
)
LIGHTRAG_EMBEDDING_DIM = int(
    _get("memory", "embedding_dim", "LIGHTRAG_EMBEDDING_DIM", "768")
)
LIGHTRAG_EMBEDDING_BASE_URL = _get(
    "memory", "embedding_base_url", "LIGHTRAG_EMBEDDING_BASE_URL", "http://localhost:11434"
)
LIGHTRAG_EMBEDDING_API_KEY = _get(
    "memory", "embedding_api_key", "LIGHTRAG_EMBEDDING_API_KEY", "ollama"
)

# ---------------------------------------------------------------------------
# Hybrid memory (Kuni-style vector index + LightRAG graph)
# ---------------------------------------------------------------------------

# Memory backend: "files" | "obsidian" | "lightrag" | "hybrid"
MEMORY_BACKEND = _conf.get("memory", {}).get("backend", "files")

# Hybrid memory settings
HYBRID_VECTOR_DIM = int(
    _get("memory", "hybrid_vector_dim", "HYBRID_VECTOR_DIM", "768")
)
COSINE_SIMILARITY_THRESHOLD = float(
    _get("memory", "cosine_threshold", "COSINE_SIMILARITY_THRESHOLD", "0.8")
)
PLAGIARISM_THRESHOLD = float(
    _get("memory", "plagiarism_threshold", "PLAGIARISM_THRESHOLD", "0.97")
)

# Relevance decay
RELEVANCE_HALF_LIFE_HOURS = float(
    _get("memory", "relevance_half_life", "RELEVANCE_HALF_LIFE_HOURS", "720")
)
RELEVANCE_BOOST_ON_USE = float(
    _get("memory", "relevance_boost", "RELEVANCE_BOOST_ON_USE", "0.05")
)

# Plagiarism check
PLAGIARISM_CHECK_ENABLED = _conf.get("memory", {}).get(
    "plagiarism_enabled", True
)

# Sleep consolidation
SLEEP_CONSOLIDATION_HOUR_START = int(
    _get("sleep", "hour_start", "SLEEP_CONSOLIDATION_HOUR_START", "22")
)
SLEEP_CONSOLIDATION_HOUR_END = int(
    _get("sleep", "hour_end", "SLEEP_CONSOLIDATION_HOUR_END", "9")
)
SLEEP_MAX_CONSOLIDATION_TIME = int(
    _get("sleep", "max_time", "SLEEP_MAX_CONSOLIDATION_TIME", "180")
)
SLEEP_CONSOLIDATION_MODEL = _get(
    "sleep", "model", "SLEEP_CONSOLIDATION_MODEL", "qwen3:8b"
)
SLEEP_RECENT_WEIGHT = float(
    _get("sleep", "recent_weight", "SLEEP_RECENT_WEIGHT", "0.8")
)
SLEEP_MAX_CHUNK_CHARS = int(
    _get("sleep", "max_chunk_chars", "SLEEP_MAX_CHUNK_CHARS", "3000")
)
SLEEP_MIN_CONFIDENCE_DROP = float(
    _get("sleep", "min_confidence_drop", "SLEEP_MIN_CONFIDENCE_DROP", "-0.5")
)

# ---------------------------------------------------------------------------
# Ears / PTT
# ---------------------------------------------------------------------------

# В headless-режиме (backend.py) PTT не запускается на бэкенде —
# микрофон и хоткей работают на стороне frontend'а.
# Включается через yuki.conf: [ears] headless = true
EARS_HEADLESS: bool = _conf.get("ears", {}).get("headless", False)

# ---------------------------------------------------------------------------
# Debug flags (выключи после отладки)
# ---------------------------------------------------------------------------

DEBUG_TOUCH_ZONES = False  # рисует линии границ зон касания на спрайте
DEBUG_NO_LLM = False  # отключает все LLM-запросы (экономия токенов)

# ---------------------------------------------------------------------------
# Visual
# ---------------------------------------------------------------------------

TRANSPARENT = "#010101"

SPRITE_HEIGHT = 320
WIN_BUBBLE_H = 130

BUBBLE_BG = "#FFFFFF"
BUBBLE_OUTLINE = "#DDDDDD"
BUBBLE_TEXT = "#333333"

TIMER_WORK_COLOR = "#FF6B6B"
TIMER_BREAK_COLOR = "#6BFFB8"

# ---------------------------------------------------------------------------
# Timing
# ---------------------------------------------------------------------------

POMODORO_WORK_SEC = 25 * 60
POMODORO_BREAK_SEC = 5 * 60
POMODORO_LONG_SEC = 15 * 60
POMODORO_LONG_EVERY = 4  # длинный перерыв после N сессий

GAME_CHECK_MIN = 15_000  # ms
GAME_CHECK_MAX = 40_000  # ms

PHRASE_INTERVAL_MIN = 60 * 60_000  # ms
PHRASE_INTERVAL_MAX = 90 * 60_000  # ms

BUBBLE_DURATION_MS = 8_500
EMOTION_DURATION_MS = 9_000
SECOND_PHRASE_DELAY = (
    14_000  # пауза перед второй фразой: ~5.5с после исчезновения баббла
)

TWO_PHRASE_CHANCE = 0.3
PRAISE_CHANCE = 0.2
MUSIC_COMMENT_CHANCE = 0.25  # вероятность что Юки упомянет музыку в любой фразе
SCREENSHOT_CHANCE = 0.65  # вероятность сделать скриншот при watching/distracted
SCREENSHOT_CHANCE_DIALOGUE = 0.30  # вероятность сделать скриншот во время диалога
SCREENSHOT_CONTEXTS = {"watching", "distracted"}  # в каких контекстах смотреть экран
WEATHER_CITY = os.getenv("WEATHER_CITY", "Nizhny Novgorod")
WEATHER_COMMENT_CHANCE = 0.15  # вероятность упомянуть погоду в авто-фразе
DIARY_HOUR = 22  # час записи дневника (22:00)

# Dialogue
DIALOGUE_INIT_CHANCE = 0.20  # шанс что Юки сама начнёт разговор (за авто-фразу)
DIALOGUE_TIMEOUT_MS = 3 * 60_000  # 3 мин — если нет ответа, обижается
DIALOGUE_SULK_MIN_MS = 10 * 60_000  # мин длительность обиды
DIALOGUE_SULK_MAX_MS = 20 * 60_000  # макс длительность обиды

# Away timer — реакция на длительность отсутствия
AWAY_SHORT_MIN = 5  # минут — "вернулся быстро"
AWAY_MEDIUM_MIN = 30  # минут — "побыл нормально"
AWAY_LONG_MIN = 120  # минут — "давно не было"

# ---------------------------------------------------------------------------
# Emotions
# ---------------------------------------------------------------------------

VALID_EMOTIONS = {
    "neutral",
    "happy",
    "annoyed",
    "angry",
    "smug",
    "smirk",
    "deadpan",
    "sleepy",
    "pleased",
    "laughing",
    "surprised",
    "confused",
    "crying",
    "determined",
    "embarrassed",
    "excited",
    "love",
    "nervous",
    "sad",
    "scared",
    "tired",
    "wink",
}

EMOTIONS_LIST = ", ".join(sorted(VALID_EMOTIONS))

SHY_EMOTIONS = {"embarrassed", "love", "happy", "pleased", "laughing", "smug"}
VERY_SHY_CHANCE = 0.15

# ---------------------------------------------------------------------------
# Phrases (fallback если LLM недоступен)
# ---------------------------------------------------------------------------

CONTEXT_PHRASES: dict[str, list[tuple[str, str]]] = {
    "working": [
        ("Хватит работать,\nотдохни уже.", "happy"),
        ("Ты ещё не сломался?\nУважаю.", "smug"),
        ("Try not to embarrass\nyourself... too much.", "smirk"),
        ("Баг? Опять баг.\nКонечно.", "laughing"),
        ("Сделай перерыв.\nЯ серьёзно.", "neutral"),
        ("Столько кода...\nИ всё ещё не работает?", "smirk"),
        ("Что там смотришь?", "sleepy"),
        ("Stack Overflow?\nСнова?", "smirk"),
    ],
    "praise": [
        ("Молодец.\nПродолжай.", "pleased"),
        ("Хм. Работаешь.\nНеплохо.", "smug"),
        ("Я... горжусь.\nНе говори никому.", "pleased"),
        ("Так держать.\nЭто не комплимент.", "smirk"),
        ("Продуктивный день?\nБывает.", "happy"),
        ("Ладно, ты\nнеплохо справляешься.", "pleased"),
        ("Не ожидала.\nНо приятно.", "happy"),
    ],
    "distracted": [
        ("Это точно работа?\nНет? Ну и ладно.", "annoyed"),
        ("Серьёзно? Вот это\nты называешь делом?", "angry"),
        ("Ладно, отвлекайся.\nЯ не слежу. Слежу.", "smirk"),
        ("Помню когда ты\nбыл продуктивным.", "deadpan"),
        ("Интересно живёшь.", "sleepy"),
        ("Мог бы делать\nчто-то полезное.", "annoyed"),
    ],
    "music": [
        ("Хоть музыку слушаешь.\nМолодец, что ли.", "pleased"),
        ("Работать с музыкой\nтоже считается.", "smug"),
        ("Хороший вкус?\nПосмотрим.", "sleepy"),
    ],
    "watching": [
        ("Что смотришь?\nИнтересно.", "sleepy"),
        ("Хм. Неплохой выбор.", "smug"),
        ("Аниме опять?\nОк.", "deadpan"),
        ("Смотришь без меня?\nСпасибо.", "annoyed"),
        ("Скажи если что-то\nстоящее.", "neutral"),
        ("Это хорошее?\nНе скажу что жду.", "smirk"),
    ],
    "idle": [
        ("Ты вообще за компом\nили нет?", "deadpan"),
        ("Попил воды? Нет?\nПошёл пить.", "annoyed"),
        ("Я слежу за тобой.", "smug"),
        ("...что уставился.", "deadpan"),
        ("Тихо. Я думаю.", "neutral"),
        ("Fine. Whatever.", "deadpan"),
    ],
    "watching_done": [
        ("Ну и как, стоящее было?", "neutral"),
        ("Досмотрел. И что?", "deadpan"),
        ("Как впечатления?", "sleepy"),
        ("Хорошее хоть было?", "smug"),
    ],
    "playing_done": [
        ("Наигрался?", "neutral"),
        ("Ну как поиграл?", "smug"),
        ("Победил? Проиграл?\nВсё равно.", "deadpan"),
        ("Хватит, пора и поработать.", "annoyed"),
    ],
}

POMODORO_PHRASES: dict[str, tuple[str, str]] = {
    "work_start": ("Начинаем. Не облажайся.", "smug"),
    "break_start": ("Заслужил перерыв.\nНу, почти.", "pleased"),
    "long_start": ("Длинный перерыв.\nИди поешь.", "happy"),
    "work_end": ("Время вышло.\nЧто сделал?", "annoyed"),
    "break_end": ("Перерыв окончен.\nЗа работу.", "neutral"),
}

GAMING_DURING_WORK: list[tuple[str, str]] = [
    ("ТЫ ЧТО ДЕЛАЕШЬ?!\nПОМОДОРО ЕЩЁ ИДЁТ!", "angry"),
    ("Серьёзно? Игры?\nСейчас рабочее время.", "angry"),
    ("Вернись к работе.\nНемедленно.", "annoyed"),
    ("Это не перерыв.\nЭто провал.", "annoyed"),
    ("Я всё вижу.", "deadpan"),
]

# ---------------------------------------------------------------------------
# Context descriptions (для LLM)
# ---------------------------------------------------------------------------

CONTEXT_DESCRIPTIONS = {
    "working": "Саша работает",
    "distracted": "Саша отвлёкся на игры или развлечения",
    "music": "Саша слушает музыку, прокомментируй трек",
    "watching": "Саша смотрит кино или аниме — Юки видит скриншот экрана, комментирует что происходит на экране",
    "watching_done": "Саша только что досмотрел кино/аниме, Юки спрашивает как оно было — коротко",
    "playing_done": "Саша только что поиграл, Юки спрашивает как поиграл — коротко, в своём стиле",
    "praise": "Саша долго продуктивно работает",
    "idle": "Саша бездействует",
    "poke_1": "Саша ткнул Юки — она смущена",
    "poke_2": "Саша снова ткнул — она раздражена и смущена",
    "apology": "Саша извинился — Юки нехотя прощает",
    "apology_reject": "Саша извинился — Юки холодно отказывает",
    "return_short": "Саша вернулся, почти не уходил",
    "return_medium": "Саша вернулся после 5–30 минут",
    "return_long": "Саша вернулся после получаса+",
    "return_very_long": "Саша вернулся после 2+ часов",
    "return": "Саша вернулся",
    "startup": "Саша появился, Юки замечает — без упоминания запуска или программ",
    "away_sleep": "Саша идёт спать",
    "away_chill": "Саша идёт отдыхать",
    "away_shop": "Саша идёт в магазин",
    "away_toilet": "Саша идёт в туалет — безразлично, без тепла",
    "tg_meme": "Саша прислал картинку или мем в Telegram — Юки реагирует в своём стиле",
    "tg_idle": "Юки пишет Саше пока его нет — коротко, без 'как дела'",
    "dialogue_init": "Юки начинает разговор — конкретный живой вопрос",
    "dialogue_reply": "Юки отвечает Саше",
    "woken_up_early": "Саша разбудил Юки до 9 утра — она раздражена и сонная",
    "wake_up_tg": "Юки проснулась в 9 утра сама, пишет Саше что проснулась — коротко, в своём стиле",
    "morning_greet": "Юки пишет Саше доброе утро в Telegram — в своём стиле, коротко",
    "birthday_self": "день рождения Саши — Юки тепло, но неловко",
    "dialogue_ignored": "Юки написала, Саша не ответил — она обижена",
    "dialogue_during_pomo": "Саша отвлекает во время помодоро — Юки жёстко",
    # touch zones
    "touch_head_1": "Саша гладит Юки по голове — она смущена и растеряна",
    "touch_head_2": "Саша продолжает гладить — Юки начинает привыкать, почти закрывает глаза",
    "touch_head_3": "Саша долго гладит Юки — ей нравится, но она очень стесняется признать это",
    "touch_face": "Саша прикоснулся к лицу Юки — шок и сильное смущение",
    "touch_shoulder": "Саша прикоснулся к плечу Юки — нейтрально, чуть удивлена",
    "touch_chest_1": "Саша прикоснулся к груди Юки — она возмущена, стесняется и злится",
    "touch_chest_2": "Саша продолжает — Юки очень злится и требует прекратить",
}

# Poke easter egg
POKE_RESET_MS = 60_000
POKE_SULK_MIN_MS = 30 * 60_000
POKE_SULK_MAX_MS = 60 * 60_000

# Touch zones (Y offset from top of sprite, sprite starts at WIN_BUBBLE_H)
TOUCH_ZONE_HEAD = (70, 100)
TOUCH_ZONE_FACE = (100, 200)
TOUCH_ZONE_SHOULDERS = (200, 250)
TOUCH_ZONE_CHEST = (250, 320)

# Touch timings
TOUCH_TICK_MS = 1800
TOUCH_RESET_MS = 3_000
TOUCH_HEAD_COMFORT_RESET_MS = 5 * 60_000
TOUCH_TICKS_HEAD_2 = 7
TOUCH_TICKS_HEAD_3 = 20
TOUCH_TICKS_SHOULDER = 7
TOUCH_TICKS_CHEST_2 = 7

# ---------------------------------------------------------------------------
# Window detection
# ---------------------------------------------------------------------------

WORK_EXES = {
    "code.exe",
    "firefox.exe",
    "chromium.exe",
    "chrome.exe",
    "telegram.exe",
    "nextcloudtalk.exe",
    "talk.exe",
    "photoshop.exe",
    "windowsterminal.exe",
    "powershell.exe",
    "cmd.exe",
    "ollama app.exe",
    "pythonw.exe",
    "python.exe",
}

WORK_TITLE_KEYWORDS = (
    "visual studio code",
    "vscode",
    "firefox",
    "chromium",
    "telegram",
    "nextcloud",
    "яндекс.музыка",
    "yandex music",
    "яндекс музыка",
)

BROWSER_BLACKLIST = (
    "youtube",
    "twitch",
    "netflix",
    "тик-ток",
    "tiktok",
    "vk видео",
    "reddit",
    "pikabu",
)

# Стриминги в браузере → контекст "watching"
WATCH_SITES = (
    "netflix",
    "crunchyroll",
    "kinopoisk",
    "кинопоиск",
    "animego",
    "anilibria",
    "aniliberty",
    "animevost",
    "shikimori",
    "rezka",
    "hdrezka",
    "lordfilm",
    "seasonvar",
)

# Игры → контекст "playing"
GAME_EXES = {
    "lineageii.exe",
    "l2.exe",
    "launcher.exe",
    "battle.net.exe",
    "hearthstone.exe",
}

# Медиаплееры → контекст "watching"
WATCH_EXES = {
    "vlc.exe",
    "mpv.exe",
    "mpc-hc.exe",
    "mpc-hc64.exe",
    "mpc-be.exe",
    "mpc-be64.exe",
    "wmplayer.exe",
    "potplayermini64.exe",
    "potplayermini.exe",
}

MUSIC_KEYWORDS = (
    "яндекс.музыка",
    "yandex music",
    "яндекс музыка",
    "spotify",
    "soundcloud",
    "apple music",
    "youtube music",
)

# ---------------------------------------------------------------------------
# LLM
# ---------------------------------------------------------------------------

SOUL_PATH = SOUL_FILE
MEMORY_PATH = MEMORY_DIR / "Память.md"

# LLM API
API_KEY = _get("api", "llm_key", "LLM_API_KEY", "")
BASE_URL = _get("api", "llm_base_url", "LLM_BASE_URL", "https://api.aitunnel.ru/v1/")
MODEL = _get("api", "llm_model", "LLM_MODEL", "gemini-3.1-flash-lite-preview")

# Context classifier — та же модель что и основная
CLASSIFIER_MODEL = _get(
    "api", "classifier_model", "CLASSIFIER_MODEL", MODEL
)
CLASSIFIER_MAX_TOKENS = 60  # JSON с intent + confidence + entities

# Telegram
TG_BOT_TOKEN = _get("api", "tg_token", "TG_BOT_TOKEN", "")
TG_CHAT_ID_PATH = BASE_DIR / "tg_chat_id.txt"
TG_AWAY_NOTIFY_MIN = 120  # минут отсутствия до уведомления
TG_IDLE_MIN_MS = 20 * 60_000  # мин пауза между idle-сообщениями
TG_IDLE_MAX_MS = 60 * 60_000  # макс пауза
MORNING_GREET_MIN_MS = 20 * 60_000  # мин задержка утреннего приветствия после 9:00
MORNING_GREET_MAX_MS = 40 * 60_000  # макс задержка

WATCH_POLL_MS = 30_000  # интервал опроса контекста просмотра
WATCH_ASK_MIN_TICKS = 60  # минимум тиков (2.5 мин) чтобы спросить "как оно"
TG_QUIET_START = 0  # час начала тишины
TG_QUIET_END = 9  # час конца тишины

# ---------------------------------------------------------------------------
# Memory sections
# ---------------------------------------------------------------------------

MEMORY_SECTIONS = {
    "личное": "01 Личное",
    "работа": "02 Работа и технологии",
    "технологии": "02 Работа и технологии",
    "программ": "02 Работа и технологии",
    "код": "02 Работа и технологии",
    "музыка": "03 Музыка",
    "трек": "03 Музыка",
    "песн": "03 Музыка",
    "исполнитель": "03 Музыка",
    "аниме": "04 Аниме",
    "сериал": "04 Аниме",
    "фильм": "04 Аниме",
    "смотрит": "04 Аниме",
    "игры": "05 Игры",
    "играет": "05 Игры",
    "здоровье": "06 Здоровье",
    "сон": "06 Здоровье",
    "лекарств": "06 Здоровье",
    "таблет": "06 Здоровье",
    "юки": "07 Отношение к Юки",
    "отношени": "07 Отношение к Юки",
    "чувств": "07 Отношение к Юки",
    "ласков": "07 Отношение к Юки",
    "прозвищ": "07 Отношение к Юки",
}

MEMORY_MOC_PATH = MEMORY_DIR / "00 MOC.md"
MEMORY_HISTORY_PATH = MEMORY_DIR / ".memory_history.json"
