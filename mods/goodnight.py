"""
goodnight.py — детектирует "спокойной ночи" в любом канале и отправляет Юки спать.

Каналы:
  - микрофон (через ears.py → message)
  - текстовый чат (диалог)
  - Telegram (tg_message)
"""

_KEYWORDS = (
    "спокойной ночи",
    "доброй ночи",
    "спать иду",
    "иду спать",
    "пошел спать",
    "пошёл спать",
    "пойду спать",
    "ложусь спать",
    "ухожу спать",
)


def setup(api):

    def _check(text: str) -> bool:
        lower = text.lower()
        return any(kw in lower for kw in _KEYWORDS)

    @api.on("message")
    def on_message(text: str):
        if _check(text):
            api.go_sleep()
            return True   # подавляем обычный ответ Юки

    @api.on("tg_message")
    def on_tg(text: str):
        if _check(text):
            api.go_sleep()
