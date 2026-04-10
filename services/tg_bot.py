"""Telegram-бот для Юки.

- Принимает сообщения от Саши и отвечает через LLM
- Умеет сам писать (вызов send_message из app.py)
- Запоминает chat_id при первом сообщении
- Коллекционирует стикеры и иногда отвечает ими
"""

import asyncio
import json
import random
import tempfile
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

from telegram import Update
from telegram.ext import (
    ApplicationBuilder,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ---------------------------------------------------------------------------
# Sticker storage
# ---------------------------------------------------------------------------
from config import BASE_DIR as _BASE_DIR
from config import TG_BOT_TOKEN, TG_CHAT_ID_PATH
from core import log
from services import stt

_STICKERS_PATH = _BASE_DIR / "tg_stickers.json"
_STICKER_SEND_CHANCE = 0.25  # вероятность отправить стикер вместе с ответом

# Маппинг эмоций Юки → подходящие эмодзи для стикеров
_EMOTION_EMOJIS = {
    "happy": {"😊", "😄", "🥰", "☺️", "😁"},
    "pleased": {"😊", "🥹", "☺️", "🫶"},
    "laughing": {"😂", "🤣", "😆", "😹"},
    "smug": {"😏", "🙃", "😌"},
    "smirk": {"😏", "🤭", "😒"},
    "annoyed": {"😒", "🙄", "😤", "😑"},
    "angry": {"😡", "🤬", "💢", "😠"},
    "deadpan": {"😐", "🫤", "😶", "🥱"},
    "neutral": {"😐", "🙂", "👀"},
    "sleepy": {"😴", "🥱", "💤", "😪"},
    "surprised": {"😮", "😲", "👀", "🫨"},
}


def _load_stickers() -> list[dict]:
    try:
        if _STICKERS_PATH.exists():
            return json.loads(_STICKERS_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return []


def _save_stickers(stickers: list[dict]) -> None:
    try:
        _STICKERS_PATH.write_text(
            json.dumps(stickers, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception as e:
        log.debug(f"[tg] ошибка сохранения стикеров: {e}")


def pick_sticker_for_emotion(emotion: str) -> Optional[str]:
    """Возвращает file_id стикера подходящего к эмоции, или None."""
    stickers = _load_stickers()
    if not stickers:
        return None
    target_emojis = _EMOTION_EMOJIS.get(emotion, set())
    # Сначала ищем стикер с подходящим эмодзи
    matching = [s for s in stickers if s.get("emoji") in target_emojis]
    pool = matching if matching else stickers
    return random.choice(pool)["file_id"]


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

_NO_LOAD_REPLIES = [
    "Не грузит. Что там вообще было.",
    "Не загрузилось. Потом.",
    "Ничего не вижу. Отлично.",
    "Не открылось. Наверное и не надо.",
]

_chat_id: Optional[int] = None
_app = None
_loop = None
_on_message_cb: Optional[Callable[[str, int], None]] = None
_on_photo_cb: Optional[Callable[[bytes, int], None]] = None
_collecting_stickers = False

# Отслеживание типа входящего сообщения для соответствующего ответа
_last_message_type: str = "text"  # "text", "voice", или "photo"

# ---------------------------------------------------------------------------
# Conversation history
# ---------------------------------------------------------------------------

_tg_history: list[dict] = []
TG_HISTORY_MAX = 10
_last_repeated_response = ""  # отслеживаем последний повтор


def add_to_history(role: str, content: str) -> None:
    """Добавить сообщение в историю диалога (обрезает до TG_HISTORY_MAX)."""
    global _last_repeated_response

    # Проверяем на повторы от ассистента
    if role == "assistant":
        if content == _last_repeated_response:
            # Юки повторила ту же фразу — очищаем историю
            _tg_history.clear()
            _last_repeated_response = ""
        else:
            _last_repeated_response = content

    _tg_history.append({"role": role, "content": content})
    if len(_tg_history) > TG_HISTORY_MAX:
        _tg_history.pop(0)


def get_tg_history() -> list[dict]:
    return list(_tg_history)


def _load_chat_id() -> Optional[int]:
    try:
        if TG_CHAT_ID_PATH.exists():
            return int(TG_CHAT_ID_PATH.read_text().strip())
    except Exception:
        pass
    return None


def _save_chat_id(chat_id: int) -> None:
    try:
        TG_CHAT_ID_PATH.write_text(str(chat_id))
    except Exception:
        pass


def get_chat_id() -> Optional[int]:
    return _chat_id


def get_last_message_type() -> str:
    """Вернуть тип последнего входящего сообщения: 'text', 'voice', или 'photo'."""
    return _last_message_type


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------


async def _register_user(update: Update) -> None:
    global _chat_id
    if not update.effective_chat:
        return
    chat_id = update.effective_chat.id
    if _chat_id is None:
        _chat_id = chat_id
        _save_chat_id(chat_id)
        log.debug(f"[tg] chat_id сохранён: {chat_id}")


async def _handle_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await _register_user(update)
    await update.message.reply_text("Это Юки. Пиши.")
    log.debug("[tg] /start получен")


async def _handle_addstickers(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    global _collecting_stickers
    await _register_user(update)
    _collecting_stickers = True
    count = len(_load_stickers())
    await update.message.reply_text(
        f"Ладно. Кидай стикеры — запомню.\nУже в коллекции: {count} шт.\n/done чтобы закончить."
    )
    log.debug("[tg] режим сбора стикеров включён")


async def _handle_done(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global _collecting_stickers
    await _register_user(update)
    _collecting_stickers = False
    count = len(_load_stickers())
    await update.message.reply_text(f"Хватит. Сохранила {count} стикеров.")
    log.debug("[tg] режим сбора стикеров выключён")


async def _handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global _last_message_type
    if not update.message or not update.message.text:
        return
    await _register_user(update)
    log.debug(f"[tg] входящее стикер: {update.message.sticker!r}")
    text = update.message.text.strip()
    log.debug(f"[tg] входящее: {text!r}")
    _last_message_type = "text"  # Пользователь написал текст
    if _on_message_cb:
        _on_message_cb(text, _chat_id)


async def _handle_sticker(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    global _collecting_stickers
    if not update.message:
        return
    await _register_user(update)

    sticker = update.message.sticker
    file_id = sticker.file_id
    emoji = sticker.emoji or ""

    if _collecting_stickers:
        stickers = _load_stickers()
        # не дублируем
        if not any(s["file_id"] == file_id for s in stickers):
            stickers.append({"file_id": file_id, "emoji": emoji})
            _save_stickers(stickers)
            await update.message.reply_text(
                f"Запомнила. {emoji or '(без эмодзи)'} — всего {len(stickers)} шт."
            )
            log.debug(f"[tg] стикер сохранён: {emoji!r} {file_id[:20]}...")
        else:
            await update.message.reply_text("Этот уже есть.")
        return

    # Обычный режим — реагируем через LLM
    log.debug(f"[tg] стикер получен: {emoji!r}")
    if _on_message_cb:
        _on_message_cb(f"[стикер: {emoji}]" if emoji else "[стикер]", _chat_id)


async def _handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Голосовое сообщение из Telegram — расшифровать через Vosk и передать как текст."""
    global _last_message_type
    if not update.message or not update.message.voice:
        return
    await _register_user(update)
    _last_message_type = "voice"  # Пользователь отправил голос
    log.debug("[tg] голосовое получено, скачиваю...")

    tg_file = await context.bot.get_file(update.message.voice.file_id)
    with tempfile.NamedTemporaryFile(suffix=".ogg", delete=False) as tmp:
        ogg_path = tmp.name
    try:
        await tg_file.download_to_drive(ogg_path)
        loop = asyncio.get_event_loop()
        text = await loop.run_in_executor(None, stt.transcribe_file, ogg_path)
    finally:
        Path(ogg_path).unlink(missing_ok=True)

    if text:
        log.debug(f"[tg] голосовое расшифровано: {text!r}")
        if _on_message_cb:
            _on_message_cb(text, _chat_id)
    else:
        log.debug("[tg] голосовое не расшифровано")
        await update.message.reply_text("Не расслышала.")


async def _handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Входящая картинка/мем — скачиваем и передаём в колбэк."""
    global _last_message_type
    if not update.message or not update.message.photo:
        return
    await _register_user(update)
    _last_message_type = "photo"  # Пользователь отправил фото
    log.debug("[tg] фото получено, скачиваю...")
    try:
        photo = update.message.photo[-1]  # лучшее качество
        tg_file = await context.bot.get_file(photo.file_id)
        data = await tg_file.download_as_bytearray()
        if _on_photo_cb:
            _on_photo_cb(bytes(data), _chat_id)
    except Exception as e:
        log.debug(f"[tg] ошибка скачки фото: {e}")


async def _handle_no_load(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    await _register_user(update)
    reply = random.choice(_NO_LOAD_REPLIES)
    await update.message.reply_text(reply)
    log.debug(f"[tg] медиа не грузит")


# ---------------------------------------------------------------------------
# Send helpers
# ---------------------------------------------------------------------------


def send_message(text: str, emotion: str = "neutral") -> None:
    """Отправить текст (и иногда стикер) Саше."""
    if _chat_id is None or _app is None or _loop is None:
        log.debug("[tg] send_message: не готов")
        return

    sticker_id: Optional[str] = None
    if random.random() < _STICKER_SEND_CHANCE:
        sticker_id = pick_sticker_for_emotion(emotion)

    async def _send():
        try:
            await _app.bot.send_message(chat_id=_chat_id, text=text)
            log.debug(f"[tg] отправлено: {text!r}")
            if sticker_id:
                await _app.bot.send_sticker(chat_id=_chat_id, sticker=sticker_id)
                log.debug(f"[tg] стикер отправлен")
        except Exception as e:
            log.debug(f"[tg] ошибка отправки: {e}")

    asyncio.run_coroutine_threadsafe(_send(), _loop)


def send_voice(audio_bytes: bytes, duration: float, emotion: str = "neutral") -> None:
    """Отправить голосовое сообщение (OGG Opus) Саше.

    Args:
        audio_bytes: OGG Opus encoded audio data
        duration: Duration of audio in seconds
        emotion: Emotion for optional sticker (unused currently)
    """
    if _chat_id is None or _app is None or _loop is None:
        log.debug("[tg] send_voice: не готов")
        return

    if not audio_bytes:
        log.debug("[tg] send_voice: пустой audio_bytes")
        return

    async def _send():
        ogg_file = None
        try:
            # Создать временный файл с OGG audio
            ogg_file = tempfile.NamedTemporaryFile(suffix=".ogg", delete=False)
            ogg_file.write(audio_bytes)
            ogg_file.flush()
            ogg_file.close()

            # Отправить голос
            with open(ogg_file.name, "rb") as f:
                await _app.bot.send_voice(
                    chat_id=_chat_id,
                    voice=f,
                    duration=int(duration),
                )
            log.debug(
                f"[tg] голос отправлен: {len(audio_bytes)} bytes, {duration:.2f} sec"
            )
        except Exception as e:
            log.debug(f"[tg] ошибка отправки голоса: {e}")
        finally:
            # Очистить временный файл
            if ogg_file and Path(ogg_file.name).exists():
                try:
                    Path(ogg_file.name).unlink()
                except Exception:
                    pass

    asyncio.run_coroutine_threadsafe(_send(), _loop)


# ---------------------------------------------------------------------------
# Start
# ---------------------------------------------------------------------------


def start(
    on_message: Callable[[str, int], None],
    on_photo: Optional[Callable[[bytes, int], None]] = None,
) -> None:
    global _chat_id, _app, _loop, _on_message_cb, _on_photo_cb

    _chat_id = _load_chat_id()
    _on_message_cb = on_message
    _on_photo_cb = on_photo

    def _run():
        global _app, _loop
        import time as _time

        async def _main():
            global _app
            _app = ApplicationBuilder().token(TG_BOT_TOKEN).build()
            _app.add_handler(CommandHandler("start", _handle_start))
            _app.add_handler(CommandHandler("addstickers", _handle_addstickers))
            _app.add_handler(CommandHandler("done", _handle_done))
            _app.add_handler(
                MessageHandler(filters.TEXT & ~filters.COMMAND, _handle_message)
            )
            _app.add_handler(MessageHandler(filters.Sticker.ALL, _handle_sticker))
            _app.add_handler(MessageHandler(filters.VOICE, _handle_voice))
            _app.add_handler(MessageHandler(filters.PHOTO, _handle_photo))
            _app.add_handler(
                MessageHandler(
                    filters.VIDEO | filters.Document.ALL,
                    _handle_no_load,
                )
            )

            async with _app:
                await _app.start()
                await _app.updater.start_polling(drop_pending_updates=True)
                log.debug("[tg] бот запущен")
                await asyncio.Event().wait()

        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)

        # Retry с экспоненциальной задержкой — не даём спам-restart loop
        delay = 5
        while True:
            try:
                _loop.run_until_complete(_main())
                break  # нормальное завершение (не должно случиться)
            except Exception as e:
                log.debug(f"[tg] ошибка loop: {e}, повтор через {delay}с")
                _time.sleep(delay)
                delay = min(delay * 2, 300)  # макс 5 минут между попытками

    threading.Thread(target=_run, daemon=True).start()
