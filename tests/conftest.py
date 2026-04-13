"""
conftest.py -- mock heavy dependencies so tests can import project modules
without side effects (no real config files, no Tkinter, no XTTS server, etc.).
"""

import logging
import sys
import types
from pathlib import Path
from unittest.mock import MagicMock

# ---------------------------------------------------------------------------
# Add project root to sys.path
# ---------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# ---------------------------------------------------------------------------
# Stub out config module before anything else imports it
# ---------------------------------------------------------------------------
_config_mod = types.ModuleType("config")
_config_mod._conf = {}
_config_mod.LOGS_DIR = Path(__file__).parent / "_test_logs"
_config_mod.BASE_DIR = PROJECT_ROOT
_config_mod.MODS_DIR = PROJECT_ROOT / "mods"
_config_mod.ASSETS_DIR = PROJECT_ROOT / "assets"
_config_mod.MEMORY_DIR = PROJECT_ROOT / "memory" / "Yuki"
_config_mod.MODELS_DIR = PROJECT_ROOT / "models"
_config_mod.SOUL_FILE = PROJECT_ROOT / "SOUL.md"
_config_mod.SOUL_DEFAULT = PROJECT_ROOT / "SOUL.md.default"
_config_mod.CONF_FILE = PROJECT_ROOT / "yuki.conf"
_config_mod.MEMORY_BACKEND = "local"
_config_mod.SHY_EMOTIONS = []
_config_mod.VERY_SHY_CHANCE = 0.0
_config_mod.WEATHER_CITY = ""
_config_mod.EARS_HEADLESS = False
# intent_classifier / context_classifier fields
_config_mod.API_KEY = "dummy"
_config_mod.BASE_URL = "http://localhost:11434/v1/"
_config_mod.CLASSIFIER_MODEL = "qwen3:8b"
_config_mod.CLASSIFIER_MAX_TOKENS = 60
sys.modules["config"] = _config_mod

# ---------------------------------------------------------------------------
# Stub out core.log with real logging so tests can verify log calls
# ---------------------------------------------------------------------------
_log_mod = types.ModuleType("core.log")
_test_logger = logging.getLogger("yuki.test")

_log_mod.debug = MagicMock(side_effect=lambda msg: _test_logger.debug(msg))
_log_mod.info = MagicMock(side_effect=lambda msg: _test_logger.info(msg))
_log_mod.warning = MagicMock(side_effect=lambda msg: _test_logger.warning(msg))
_log_mod.error = MagicMock(side_effect=lambda msg: _test_logger.error(msg))
sys.modules["core.log"] = _log_mod

# core package itself — must have __path__ so submodules (core.intent_classifier etc.) can be imported
if "core" not in sys.modules:
    _core_mod = types.ModuleType("core")
    _core_mod.__path__ = [str(PROJECT_ROOT / "core")]
    _core_mod.__package__ = "core"
    _core_mod.log = _log_mod
    sys.modules["core"] = _core_mod
else:
    sys.modules["core"].log = _log_mod
    if not hasattr(sys.modules["core"], "__path__"):
        sys.modules["core"].__path__ = [str(PROJECT_ROOT / "core")]
