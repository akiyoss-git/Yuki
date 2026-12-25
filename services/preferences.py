"""Локальные настройки рабочего стола. Не меняют yuki.conf."""
import json
from pathlib import Path

from core import log


def load(path: Path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            result = {key: data.get(key) is True for key in ("radio", "auto_vision", "muted")}
            if data.get("pastimes_off") is True:
                result["pastimes_off"] = True
            if data.get("beat_off") is True:
                result["beat_off"] = True
            xy = data.get("position")
            if (isinstance(xy, list) and len(xy) == 2
                    and all(type(n) is int and abs(n) <= 100000 for n in xy)):
                result["position"] = tuple(xy)
            return result
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log.warning("[prefs] Не удалось прочитать настройки Юки")
    return {"radio": False, "auto_vision": False, "muted": False}


def save(path: Path, radio: bool, auto_vision: bool, muted=False, position=None, pastimes_off=False, beat_off=False):
    try:
        path.parent.mkdir(exist_ok=True, parents=True)
        tmp = path.with_suffix(".tmp")
        data = {"radio": radio, "auto_vision": auto_vision, "muted": muted, "position": position}
        data["pastimes_off"] = pastimes_off
        data["beat_off"] = beat_off
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        log.warning("[prefs] Не удалось сохранить настройки Юки")
        return False
