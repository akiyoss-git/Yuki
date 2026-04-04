"""
Yandex Smart Home Mod — интеграция с Яндекс Умным домом.

Управление устройствами УД через голосовые команды Юки.
Получение статуса устройств и реакция на изменения.

Команды:
  включи свет / выключи свет        → управление светом
  включи [устройство] / выключи [устройство]
  какой свет? / что включено?       → статус устройств
  яркость [N] / яркость плюс / минус
  температура [N]                   → для кондиционера/обогревателя

Настройка:
  1. Получи OAuth токен Яндекса:
     https://yandex.ru/dev/dialogs/smart-home/doc/reference/auth.html
  2. Положи токен в mods/.yandex_smart_home.json:
     {
       "token": "твой-yandex-oauth-token",
       "user_id": "твой-user-id"
     }

Хуки:
  ysh_device_state(device_id, state)  → изменение состояния устройства
  ysh_scene_activated(scene_id)       → активация сцены
"""

import json
import re
import threading
import time
from pathlib import Path
from typing import Optional
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

from core import log

# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

CONFIG_FILE = Path(__file__).parent / ".yandex_smart_home.json"
CACHE_FILE = Path(__file__).parent / ".ysh_cache.json"
CACHE_TTL = 30  # секунд до обновления кэша устройств

# Алиасы устройств — русские И английские ключевые слова
# Яндекс.УД называет устройства по-русски, поэтому русские слова обязательны
DEVICE_ALIASES = {
    "свет": ["light", "lamp", "led", "свет", "лампа", "лампочка", "люстра", "светильник", "освещение", "лента"],
    "люстра": ["chandelier", "ceiling", "люстра", "светильник"],
    "бра": ["sconce", "wall", "бра"],
    "торшер": ["floor_lamp", "торшер"],
    "подсветка": ["strip", "backlight", "ambient", "подсветка", "лента", "rgb"],
    "розетка": ["socket", "plug", "розетка"],
    "чайник": ["kettle", "чайник"],
    "кондиционер": ["conditioner", "ac", "climate", "кондиционер", "сплит"],
    "обогреватель": ["heater", "обогреватель", "конвектор"],
    "увлажнитель": ["humidifier", "увлажнитель"],
    "очиститель": ["purifier", "очиститель"],
    "пылесос": ["vacuum", "robot", "пылесос", "робот"],
    "телевизор": ["tv", "television", "телевизор"],
    "колонка": ["speaker", "station", "колонка"],
    "шторы": ["curtain", "cover", "шторы", "штора", "жалюзи"],
    "замок": ["lock", "замок"],
}

# Цвета: (HSV-значение, [алиасы на русском — стемы и полные слова])
# Стем покрывает все падежи: "красн" → красный/красного/красным/красная/красным
_COLORS: list[tuple[dict, list[str]]] = [
    ({"h": 0,   "s": 100, "v": 100}, ["красн", "алый", "алом", "алым", "кровав", "рубин", "алая"]),
    ({"h": 30,  "s": 100, "v": 100}, ["оранжев", "оранж"]),
    ({"h": 55,  "s": 100, "v": 100}, ["жёлт", "желт", "золот", "лимонн", "лимон"]),
    ({"h": 120, "s": 100, "v": 100}, ["зелён", "зелен", "салатов", "изумрудн", "лаймов", "лайм"]),
    ({"h": 180, "s": 100, "v": 100}, ["бирюз", "циан", "мятн"]),
    ({"h": 200, "s": 100, "v": 100}, ["голуб", "небесн"]),
    ({"h": 240, "s": 100, "v": 100}, ["синий", "синего", "синим", "синяя", "синей", "тёмно-голуб", "темно-голуб", "темно синий", "тёмно синий"]),
    ({"h": 280, "s": 100, "v": 100}, ["фиолет", "пурпурн", "лилов"]),
    ({"h": 310, "s": 100, "v": 100}, ["розов", "пинк", "розовеньк"]),
    ({"h": 0,   "s": 0,   "v": 100}, ["бел", "белоснежн"]),
    ({"h": 0,   "s": 0,   "v": 20},  ["чёрн", "черн"]),
    ({"h": 40,  "s": 30,  "v": 100}, ["тёпл", "тепл", "теплый бел", "тёплый бел"]),
    ({"h": 210, "s": 10,  "v": 100}, ["холодн", "холодный бел", "дневн"]),
]


def _find_color(text: str) -> tuple[Optional[dict], Optional[str]]:
    """Ищет цвет в тексте по алиасам. Возвращает (hsv_dict, найденный_алиас) или (None, None)."""
    t = text.lower()
    for hsv, aliases in _COLORS:
        for alias in aliases:
            if alias in t:
                return hsv, alias
    return None, None


# Словарь эмоций для разных типов устройств
DEVICE_EMOTIONS = {
    "light": "pleased",
    "socket": "neutral",
    "kettle": "happy",
    "conditioner": "deadpan",
    "vacuum": "smug",
    "tv": "pleased",
    "curtain": "happy",
    "default": "neutral",
}


# ---------------------------------------------------------------------------
# Yandex Smart Home API клиент
# ---------------------------------------------------------------------------

class YandexSmartHomeAPI:
    """Клиент для Яндекс Умного дома API."""

    BASE_URL = "https://api.iot.yandex.net/v1.0"

    def __init__(self, token: str, user_id: str = ""):
        self.token = token
        self.user_id = user_id
        self._devices_cache: list[dict] = []
        self._cache_time: float = 0

    def _headers(self, extra: dict = None) -> dict:
        import uuid
        h = {
            "Authorization": f"Bearer {self.token}",
            "Content-Type": "application/json",
            "X-Request-Id": str(uuid.uuid4()),
        }
        if extra:
            h.update(extra)
        return h

    def _request(self, method: str, path: str, data: dict = None) -> dict:
        """Выполняет HTTP запрос к API."""
        url = f"{self.BASE_URL}{path}"
        body = json.dumps(data).encode("utf-8") if data else None
        hdrs = self._headers()
        req = Request(url, data=body, headers=hdrs, method="POST" if data else "GET")

        try:
            with urlopen(req, timeout=10) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except HTTPError as e:
            log.debug(f"[ysh] HTTP ошибка: {e.code} {e.reason}")
            return {"status": "error", "code": e.code}
        except URLError as e:
            log.debug(f"[ysh] URL ошибка: {e.reason}")
            return {"status": "error", "reason": str(e.reason)}
        except Exception as e:
            log.debug(f"[ysh] Неизвестная ошибка: {e}")
            return {"status": "error", "message": str(e)}

    # -- Устройства ------------------------------------------------------------

    def get_devices(self, force: bool = False) -> list[dict]:
        """Получает список устройств (с кэшированием)."""
        now = time.time()
        if not force and self._devices_cache and (now - self._cache_time) < CACHE_TTL:
            return self._devices_cache

        result = self._request("GET", "/user/info")
        if result.get("status") == "ok":
            devices = result.get("devices", [])
            self._devices_cache = devices
            self._cache_time = now
            self._save_cache(devices)
            return devices
        return self._load_cache()

    def _save_cache(self, devices: list[dict]) -> None:
        try:
            CACHE_FILE.write_text(
                json.dumps({"time": time.time(), "devices": devices}, ensure_ascii=False),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _load_cache(self) -> list[dict]:
        try:
            if CACHE_FILE.exists():
                data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
                return data.get("devices", [])
        except Exception:
            pass
        return []

    def get_device_state(self, device_id: str) -> dict:
        """Получает состояние конкретного устройства."""
        result = self._request("GET", f"/devices/{device_id}")
        if result.get("status") == "ok":
            return result.get("state", {})
        return {}

    def get_device_info(self, device_id: str) -> dict:
        """Получает полную информацию об устройстве (capabilities, properties)."""
        result = self._request("GET", f"/devices/{device_id}")
        if result.get("status") == "ok":
            return result
        return {}

    def set_device_state(self, device_id: str, actions: list[dict]) -> bool:
        """Устанавливает состояние устройства."""
        data = {"actions": actions}
        result = self._request("POST", f"/devices/{device_id}/actions", data)
        return result.get("status") == "ok"

    # -- Сцены -----------------------------------------------------------------

    def get_scenes(self) -> list[dict]:
        """Получает список сцен."""
        result = self._request("GET", "/user/scenes")
        if result.get("status") == "ok":
            return result.get("scenes", [])
        return []

    def activate_scene(self, scene_id: str) -> bool:
        """Активирует сцену."""
        result = self._request("POST", f"/user/scenes/{scene_id}/actions")
        return result.get("status") == "ok"

    # -- Поиск устройств -------------------------------------------------------

    def find_device_by_alias(self, alias: str) -> Optional[dict]:
        """Ищет устройство по алиасу (свет, розетка и т.д.)."""
        devices = self.get_devices()
        keywords = DEVICE_ALIASES.get(alias, [alias])

        # Debug: показываем что ищем и что есть
        all_names = [f"{d.get('name','')} (комната: {d.get('room_name','')})" for d in devices]
        log.debug(f"[ysh] find_device_by_alias('{alias}') keywords={keywords}")
        log.debug(f"[ysh] устройства в доме: {all_names}")

        for device in devices:
            name = device.get("name", "").lower()
            room = device.get("room_name", "").lower()
            combined = f"{name} {room}"

            for kw in keywords:
                if kw.lower() in combined:
                    log.debug(f"[ysh] совпадение: '{kw}' в '{combined}'")
                    return device

        log.debug(f"[ysh] устройство для '{alias}' не найдено")
        return None

    def find_device_by_name(self, name: str) -> Optional[dict]:
        """Ищет устройство по точному имени."""
        devices = self.get_devices()
        name_lower = name.lower()

        for device in devices:
            if device.get("name", "").lower() == name_lower:
                return device
        return None


# ---------------------------------------------------------------------------
# Утилиты
# ---------------------------------------------------------------------------

def _load_config() -> Optional[dict]:
    """Загружает конфигурацию из .yandex_smart_home.json."""
    if not CONFIG_FILE.exists():
        return None
    try:
        # utf-8-sig автоматически обрабатывает BOM (если файл открыт через Notepad)
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except Exception as e:
        log.debug(f"[ysh] ошибка загрузки конфига: {e}")
        return None


def _get_device_emotion(device: dict) -> str:
    """Определяет эмоцию по типу устройства."""
    device_type = device.get("type", "").lower()
    for key, emotion in DEVICE_EMOTIONS.items():
        if key in device_type:
            return emotion
    return DEVICE_EMOTIONS["default"]


def _format_device_status(device: dict) -> str:
    """Форматирует статус устройства для отображения."""
    name = device.get("name", "Неизвестно")
    capabilities = device.get("capabilities", [])

    parts = [name]

    for cap in capabilities:
        type_ = cap.get("type", "")
        state = cap.get("state", {})
        value = state.get("value")

        if type_ == "devices.capabilities.on_off":
            status = "включено" if value else "выключено"
            parts.append(status)
        elif type_ == "devices.capabilities.color_setting":
            if value and state.get("instance") == "temperature_k":
                parts.append(f"температура: {value}K")
            elif value and state.get("internal_state", {}).get("color_id"):
                parts.append(f"цвет: {state['internal_state']['color_id']}")
        elif type_ == "devices.capabilities.range":
            instance = state.get("instance", "")
            if value is not None:
                if instance == "brightness":
                    parts.append(f"яркость: {value}%")
                elif instance == "temperature":
                    parts.append(f"температура: {value}°")
                elif instance == "humidity":
                    parts.append(f"влажность: {value}%")
                elif instance == "volume":
                    parts.append(f"громкость: {value}")

    return " | ".join(parts)


# ---------------------------------------------------------------------------
# Обработчики команд
# ---------------------------------------------------------------------------

_ysh_api: Optional[YandexSmartHomeAPI] = None


def _handle_command(text: str, api) -> bool:
    """Обрабатывает команду управления УД. Возвращает True если команда выполнена."""
    global _ysh_api
    if _ysh_api is None:
        return False

    t = text.strip().lower()
    log.debug(f"[ysh] on_message: '{t}'")

    # --- Включить / выключить ------------------------------------------------
    m = re.search(r"(включи|выключи|отключи)\s+(?P<what>.+)", t)
    if m:
        action_word = m.group(1)
        what = m.group("what")
        is_on = action_word == "включи"

        # Проверяем есть ли указание цвета: "включи свет красным"
        color_hsv, color_name = _find_color(what)
        if color_hsv:
            # Убираем найденный алиас из строки чтобы найти устройство
            what = what.replace(color_name, "").strip()

        # Ищем устройство
        device = _ysh_api.find_device_by_name(what)
        if not device:
            for alias in DEVICE_ALIASES:
                if alias in what:
                    device = _ysh_api.find_device_by_alias(alias)
                    break

        if device:
            actions = []
            if is_on:
                actions.append({"type": "devices.capabilities.on_off", "state": {"instance": "on", "value": True}})
            else:
                actions.append({"type": "devices.capabilities.on_off", "state": {"instance": "on", "value": False}})

            if color_hsv and is_on:
                actions.append({"type": "devices.capabilities.color_setting", "state": {"instance": "hsv", "value": color_hsv}})

            success = _ysh_api.set_device_state(device["id"], actions)
            if success:
                if color_name and is_on:
                    api.show_phrase(f"{device['name']} {color_name}.", "pleased")
                else:
                    emotion = _get_device_emotion(device) if is_on else "neutral"
                    status = "включила" if is_on else "выключила"
                    api.show_phrase(f"{device['name']} {status}.", emotion)
            else:
                api.show_phrase("Не получилось.", "annoyed")
            return True
        else:
            api.show_phrase(f"Не нашла {what}.", "deadpan")
            return True

    # --- Статус устройств ----------------------------------------------------
    if re.search(r"(какой свет|что включено|какие устройства|статус|состояние)", t):
        devices = _ysh_api.get_devices()
        if not devices:
            api.show_phrase("Нет устройств.", "deadpan")
            return True

        active = []
        for d in devices:
            state = d.get("state", {})
            for cap in state.get("capabilities", []):
                if cap.get("type") == "devices.capabilities.on_off":
                    if cap.get("state", {}).get("value"):
                        active.append(d.get("name", ""))

        if active:
            api.show_phrase("Включено: " + ", ".join(active), "pleased")
        else:
            api.show_phrase("Всё выключено.", "neutral")
        return True

    # --- Яркость --------------------------------------------------------------
    m = re.search(r"яркость\s+(?P<val>\d+)", t)
    if m:
        level = int(m.group("val"))
        # Ищем свет
        light = _ysh_api.find_device_by_alias("свет")
        if light:
            action = {
                "type": "devices.capabilities.range",
                "state": {"instance": "brightness", "value": level}
            }
            success = _ysh_api.set_device_state(light["id"], [action])
            if success:
                api.show_phrase(f"Яркость {level}%.", "pleased")
            else:
                api.show_phrase("Не удалось изменить яркость.", "annoyed")
            return True

    if re.search(r"яркость\s+(плюс|больше|увеличь)", t):
        light = _ysh_api.find_device_by_alias("свет")
        if light:
            # Получаем текущую яркость
            state = _ysh_api.get_device_state(light["id"])
            current = 50  # default
            for cap in state.get("capabilities", []):
                if cap.get("type") == "devices.capabilities.range":
                    current = cap.get("state", {}).get("value", 50)
            new_val = min(100, current + 20)
            action = {
                "type": "devices.capabilities.range",
                "state": {"instance": "brightness", "value": new_val}
            }
            _ysh_api.set_device_state(light["id"], [action])
            api.show_phrase(f"Яркость {new_val}%.", "pleased")
            return True

    if re.search(r"яркость\s+(минус|меньше|уменьшь)", t):
        light = _ysh_api.find_device_by_alias("свет")
        if light:
            state = _ysh_api.get_device_state(light["id"])
            current = 50
            for cap in state.get("capabilities", []):
                if cap.get("type") == "devices.capabilities.range":
                    current = cap.get("state", {}).get("value", 50)
            new_val = max(0, current - 20)
            action = {
                "type": "devices.capabilities.range",
                "state": {"instance": "brightness", "value": new_val}
            }
            _ysh_api.set_device_state(light["id"], [action])
            api.show_phrase(f"Яркость {new_val}%.", "neutral")
            return True

    # --- Цвет лампочки ---------------------------------------------------------
    m = re.search(r"(цвет|сделай|поставь|установи)\s+(?P<color>.+)", t)
    if m:
        color_text = m.group("color")
        light = _ysh_api.find_device_by_alias("свет")
        if not light:
            light = _ysh_api.find_device_by_alias("подсветка")
            if not light:
                light = _ysh_api.find_device_by_alias("люстра")

        if light:
            hsv, matched_color = _find_color(color_text)

            if hsv:
                action = {
                    "type": "devices.capabilities.color_setting",
                    "state": {"instance": "hsv", "value": hsv}
                }
                success = _ysh_api.set_device_state(light["id"], [action])
                if success:
                    api.show_phrase(f"Цвет: {matched_color}.", "pleased")
                else:
                    api.show_phrase("Не удалось изменить цвет.", "annoyed")
                return True
            else:
                api.show_phrase(f"Цвет '{color_text}' не знаю. Попробуй: красный, синий, зелёный, розовый.", "deadpan")
                return True

    # --- Температура -----------------------------------------------------------
    m = re.search(r"температура\s+(?P<val>\d+)", t)
    if m:
        temp = int(m.group("val"))
        ac = _ysh_api.find_device_by_alias("кондиционер")
        if not ac:
            ac = _ysh_api.find_device_by_alias("обогреватель")
        if ac:
            success = _ysh_api.set_device_state(ac["id"], [
                {"type": "devices.capabilities.range", "state": {"instance": "temperature", "value": temp}}
            ])
            if success:
                api.show_phrase(f"Температура {temp}°.", "pleased")
            else:
                api.show_phrase("Не удалось изменить температуру.", "annoyed")
            return True

    # --- Сцены ----------------------------------------------------------------
    m = re.search(r"(включи|активируй)\s+сцену?\s+(?P<scene>.+)", t)
    if m:
        scene_name = m.group("scene")
        scenes = _ysh_api.get_scenes()
        for scene in scenes:
            if scene_name.lower() in scene.get("name", "").lower():
                success = _ysh_api.activate_scene(scene["id"])
                if success:
                    api.show_phrase(f"Сцена {scene['name']} активирована.", "happy")
                else:
                    api.show_phrase("Не удалось активировать сцену.", "annoyed")
                return True
        api.show_phrase(f"Сцена '{scene_name}' не найдена.", "deadpan")
        return True

    return False


# ---------------------------------------------------------------------------
# Periodic polling (опционально — проверка изменений)
# ---------------------------------------------------------------------------

def _periodic_check(api) -> bool:
    """Периодически проверяет изменения состояния устройств."""
    global _ysh_api
    if _ysh_api is None:
        return False

    last_check = api.get_context("ysh_last_check", 0)
    now = time.time()
    if now - last_check < 60:
        return False

    api.set_context("ysh_last_check", now)

    devices = _ysh_api.get_devices()
    prev_states = api.get_context("ysh_states", {})

    for device in devices:
        dev_id = device["id"]
        info = _ysh_api.get_device_info(dev_id)
        current_caps = info.get("capabilities", [])

        # Простая проверка — сравниваем on_off state
        for cap in current_caps:
            if cap.get("type") == "devices.capabilities.on_off":
                current_on = cap.get("state", {}).get("value")
                prev_on = prev_states.get(dev_id)

                if prev_on is not None and current_on != prev_on:
                    api.call_action("ysh_device_state", dev_id, {"on": current_on})

                prev_states[dev_id] = current_on
                break

    api.set_context("ysh_states", prev_states)
    return False


# ---------------------------------------------------------------------------
# Mod setup
# ---------------------------------------------------------------------------

def setup(api):
    global _ysh_api

    config = _load_config()
    if config is None:
        log.debug("[ysh] конфиг не найден, мод не активен")
        return

    token = config.get("token", "")
    user_id = config.get("user_id", "")

    if not token:
        log.debug("[ysh] токен не указан, мод не активен")
        return

    _ysh_api = YandexSmartHomeAPI(token, user_id)
    log.debug("[ysh] загружен")

    # Регистрируем кастомные хуки
    api.register_hook("ysh_device_state", arg_types=(str, dict))
    api.register_hook("ysh_scene_activated", arg_types=(str,))

    # Подписка на команды
    @api.on("message")
    def on_message(text: str):
        return _handle_command(text, api) or None

    # Периодическая проверка изменений
    @api.on("periodic")
    def on_periodic():
        return _periodic_check(api)

    # Действие для получения списка устройств
    @api.register_action("ysh_get_devices")
    def get_devices():
        """Возвращает список всех устройств."""
        return _ysh_api.get_devices()

    @api.register_action("ysh_get_scenes")
    def get_scenes():
        """Возвращает список сцен."""
        return _ysh_api.get_scenes()

    @api.register_action("ysh_set_device")
    def set_device(device_id: str, capabilities: list):
        """Устанавливает состояние устройства."""
        return _ysh_api.set_device_state(device_id, capabilities)

    # Приветствие при загрузке
    @api.on("startup")
    def on_startup():
        devices = _ysh_api.get_devices()
        count = len(devices)
        if count > 0:
            api.show_phrase(f"Умный дом подключён: {count} устройств.", "pleased")
        else:
            api.show_phrase("Умный дом не отвечает.", "annoyed")
