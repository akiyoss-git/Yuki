"""
LightRAG-based memory for Yuki — граф знаний вместо markdown файлов.

Заменяет memory_links.py:
- Семантический поиск вместо keyword matching
- Автоматический граф сущностей и связей
- Режимы поиска: local, global, hybrid, naive

Реалтайм-архитектура:
- Во время диалога наблюдения копятся в буфер (.pending.json)
- Когда диалог не активен — буфер flush'ится в LightRAG в фоне
- Query кэшируется на QUERY_CACHE_TTL секунд
"""

import asyncio
import json
import threading
import time as _time
from datetime import datetime
from pathlib import Path
from typing import Optional

import numpy as np

from core import log

# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

_rag: Optional[object] = None
_rag_lock = threading.Lock()
_loop: Optional[asyncio.AbstractEventLoop] = None
_loop_thread: Optional[threading.Thread] = None
_working_dir: str = ""

# Раздельные модели для insert (тяжёлая) и query (лёгкая)
_llm_insert_model: str = ""   # qwen3:8b — хорошее извлечение сущностей
_llm_query_model: str = ""    # qwen2.5:1.5b — быстрый синтез ответа
_current_llm_model: str = ""  # текущая активная модель
_llm_base_url: str = ""
_llm_api_key: str = ""

# Буфер pending-наблюдений
_PENDING_FILE = ""  # устанавливается в init()
_pending_lock = threading.Lock()
_flush_thread: Optional[threading.Thread] = None
_flushing = False

# Query cache
QUERY_CACHE_TTL = 600  # 10 минут
_query_cache: dict[str, tuple[float, str]] = {}  # key → (timestamp, result)
_query_cache_lock = threading.Lock()

# Ситуационный кэш (per-message, короткий TTL)
SITUATIONAL_QUERY_TTL = 60  # 1 минута — баланс между точностью и скоростью
_situational_cache: dict[str, tuple[float, str]] = {}
_situational_cache_lock = threading.Lock()

# Последняя известная память для системного промпта (не блокирует)
_last_memory_context: str = ""
_memory_context_lock = threading.Lock()


# ---------------------------------------------------------------------------
# Event loop
# ---------------------------------------------------------------------------


def _ensure_event_loop():
    """Создаёт фоновый event loop для async операций LightRAG."""
    global _loop, _loop_thread
    if _loop is not None and _loop.is_running():
        return

    def _run():
        global _loop
        _loop = asyncio.new_event_loop()
        asyncio.set_event_loop(_loop)
        _loop.run_forever()

    _loop_thread = threading.Thread(target=_run, daemon=True, name="lightrag-loop")
    _loop_thread.start()
    for _ in range(50):
        if _loop is not None and _loop.is_running():
            break
        _time.sleep(0.05)


def _run_async(coro, timeout: int = 300):
    """Запускает корутину в фоновом event loop и ждёт результат."""
    _ensure_event_loop()
    future = asyncio.run_coroutine_threadsafe(coro, _loop)
    return future.result(timeout=timeout)


# ---------------------------------------------------------------------------
# Init
# ---------------------------------------------------------------------------


def init(
    working_dir: str,
    llm_model: str = "qwen3:8b",
    llm_base_url: str = "http://localhost:11434",
    llm_api_key: str = "ollama",
    llm_query_model: str = "",   # если пусто — используется llm_model для всего
    embedding_model: str = "nomic-embed-text",
    embedding_dim: int = 768,
    embedding_base_url: str = "http://localhost:11434",
    embedding_api_key: str = "ollama",
    embedding_max_tokens: int = 8192,
) -> bool:
    """
    Инициализирует LightRAG.

    По умолчанию использует Ollama (бесплатно, локально):
    - LLM: qwen3:8b
    - Embeddings: nomic-embed-text (768d)
    """
    global _rag, _working_dir, _PENDING_FILE
    global _llm_insert_model, _llm_query_model, _current_llm_model
    global _llm_base_url, _llm_api_key

    try:
        from lightrag import LightRAG
        from lightrag.llm.openai import openai_complete_if_cache, openai_embed
        from lightrag.utils import EmbeddingFunc
    except ImportError:
        log.debug("[lightrag] lightrag-hku не установлен, pip install lightrag-hku")
        return False

    _llm_insert_model = llm_model
    _llm_query_model = llm_query_model or llm_model
    _current_llm_model = _llm_query_model  # по умолчанию лёгкая модель
    _llm_base_url = llm_base_url
    _llm_api_key = llm_api_key

    log.debug(f"[lightrag] insert model: {_llm_insert_model}, query model: {_llm_query_model}")

    async def llm_func(
        prompt, system_prompt=None, history_messages=[], keyword_extraction=False, **kwargs
    ) -> str:
        import aiohttp, json as _json

        msgs = []
        if system_prompt:
            msgs.append({"role": "system", "content": system_prompt})
        if history_messages:
            msgs.extend(history_messages)
        msgs.append({"role": "user", "content": prompt})

        _host = llm_base_url.rstrip("/")
        payload = {
            "model": _current_llm_model,  # переключается между insert/query
            "messages": msgs,
            "stream": False,
            "think": False,   # отключаем thinking mode для qwen3 и аналогов
            "options": {
                "num_gpu": 99,
                "temperature": kwargs.get("temperature", 0.1),
                "num_predict": kwargs.get("max_tokens", 4096),
            },
        }
        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{_host}/api/chat",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=600),
            ) as resp:
                data = await resp.json()

        msg = data.get("message", {})
        result = (msg.get("content") or msg.get("thinking") or "").strip()

        # На случай если thinking-модель всё же обернула ответ в <think>...</think>
        import re as _re
        result = _re.sub(r"<think>.*?</think>", "", result, flags=_re.DOTALL).strip()

        return result

    _emb_base = embedding_base_url.rstrip("/") + "/v1/"

    async def embed_func(texts: list[str]) -> np.ndarray:
        # Call openai_embed.func (raw inner function) to bypass its hardcoded
        # embedding_dim=1536 validation — nomic-embed-text returns 768 dims.
        return await openai_embed.func(
            texts,
            model=embedding_model,
            api_key=embedding_api_key,
            base_url=_emb_base,
        )

    embedding_func = EmbeddingFunc(
        embedding_dim=embedding_dim,
        max_token_size=embedding_max_tokens,
        func=embed_func,
    )

    Path(working_dir).mkdir(parents=True, exist_ok=True)
    _working_dir = working_dir
    _PENDING_FILE = str(Path(working_dir) / ".pending.json")

    try:
        _ensure_event_loop()
        rag = LightRAG(
            working_dir=working_dir,
            llm_model_func=llm_func,
            embedding_func=embedding_func,
            default_llm_timeout=600,        # 10 мин на LLM вызов (для больших моделей)
            default_embedding_timeout=60,   # 1 мин на эмбеддинг
        )
        _run_async(rag.initialize_storages())
        with _rag_lock:
            _rag = rag
        log.debug(f"[lightrag] инициализирован в {working_dir}")
        return True
    except Exception as e:
        log.debug(f"[lightrag] ошибка инициализации: {e}")
        return False


def is_ready() -> bool:
    """Проверяет готовность LightRAG."""
    return _rag is not None


# ---------------------------------------------------------------------------
# Pending buffer — накопление наблюдений
# ---------------------------------------------------------------------------


def _load_pending() -> list[str]:
    """Читает pending из файла."""
    try:
        p = Path(_PENDING_FILE)
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass
    return []


def _save_pending(items: list[str]) -> None:
    """Сохраняет pending в файл."""
    try:
        Path(_PENDING_FILE).write_text(
            json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    except Exception as e:
        log.debug(f"[lightrag] save pending error: {e}")


def _clear_pending() -> None:
    """Очищает pending файл."""
    try:
        p = Path(_PENDING_FILE)
        if p.exists():
            p.write_text("[]", encoding="utf-8")
    except Exception:
        pass


def buffer_observation(text: str) -> None:
    """
    Добавляет наблюдение в буфер (не в LightRAG напрямую).
    Вызывается во время диалога или когда insert нежелателен.
    """
    if not text or not text.strip():
        return
    date_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    entry = f"[{date_str}] {text.strip()}"

    with _pending_lock:
        items = _load_pending()
        items.append(entry)
        _save_pending(items)
    log.debug(f"[lightrag] buffered: {text[:60]}...")


def pending_count() -> int:
    """Количество наблюдений в буфере."""
    with _pending_lock:
        return len(_load_pending())


# ---------------------------------------------------------------------------
# Flush — перенос буфера в LightRAG
# ---------------------------------------------------------------------------


def flush_pending() -> None:
    """
    Переносит буфер наблюдений в LightRAG.
    Вызывать когда диалог НЕ активен.
    Работает в фоновом потоке, не блокирует.
    """
    global _flushing, _flush_thread

    if _flushing:
        log.debug("[lightrag] flush уже идёт, пропуск")
        return

    with _pending_lock:
        items = _load_pending()
    if not items:
        return

    def _worker():
        global _flushing, _current_llm_model
        _flushing = True
        _current_llm_model = _llm_insert_model  # тяжёлая модель для извлечения
        try:
            # Объединяем все наблюдения в один документ для экономии
            combined = "\n".join(items)
            log.debug(f"[lightrag] flush {len(items)} наблюдений (model={_llm_insert_model})...")

            ok = _insert_direct(combined)
            if ok:
                with _pending_lock:
                    # Удаляем только те что были при начале flush
                    current = _load_pending()
                    remaining = current[len(items):]
                    _save_pending(remaining)
                log.debug(f"[lightrag] flush ok: {len(items)} наблюдений")
                # Инвалидируем кэш запросов
                _invalidate_query_cache()

                # Sync with hybrid memory
                try:
                    from services.hybrid_memory import get_memory
                    hybrid = get_memory()
                    hybrid.flush_pending()  # push pending to graph

                    # Запускаем консолидацию если время сна
                    from services.sleep_consolidation import is_sleep_time
                    if is_sleep_time():
                        log.debug("[lightrag] время сна — запускаю консолидацию")
                        from services.sleep_consolidation import run_sleep_consolidation
                        threading.Thread(target=run_sleep_consolidation, daemon=True).start()
                except Exception as e:
                    log.debug(f"[lightrag] hybrid sync error: {e}")
            else:
                log.debug("[lightrag] flush failed, оставляем в буфере")
        except Exception as e:
            log.debug(f"[lightrag] flush error: {e}")
        finally:
            _flushing = False
            _current_llm_model = _llm_query_model  # возвращаем лёгкую модель

    _flush_thread = threading.Thread(target=_worker, daemon=True, name="lightrag-flush")
    _flush_thread.start()


def is_flushing() -> bool:
    """Идёт ли сейчас flush."""
    return _flushing


# ---------------------------------------------------------------------------
# Direct insert (для миграции и flush)
# ---------------------------------------------------------------------------


def _insert_direct(text: str, doc_id: str = "") -> bool:
    """Insert напрямую в LightRAG (блокирующий)."""
    global _current_llm_model
    if not _rag:
        return False
    _current_llm_model = _llm_insert_model  # тяжёлая модель для извлечения
    try:
        kwargs = {}
        if doc_id:
            kwargs["ids"] = [doc_id]
        _run_async(_rag.ainsert(text, **kwargs))
        log.debug(f"[lightrag] insert ok: {text[:80]}...")
        return True
    except Exception as e:
        log.debug(f"[lightrag] insert error: {e}")
        return False
    finally:
        _current_llm_model = _llm_query_model


# ---------------------------------------------------------------------------
# Public insert — через буфер
# ---------------------------------------------------------------------------


def insert(text: str, doc_id: str = "") -> bool:
    """Для миграции / прямой вставки. Блокирующий."""
    return _insert_direct(text, doc_id)


def insert_batch(texts: list[str], ids: list[str] = None, timeout: int = 3600) -> bool:
    """Batch insert (для миграции). Блокирующий. timeout в секундах (default 1 час)."""
    if not _rag:
        return False
    try:
        kwargs = {}
        if ids:
            kwargs["ids"] = ids
        _run_async(_rag.ainsert(texts, **kwargs), timeout=timeout)
        log.debug(f"[lightrag] batch insert ok: {len(texts)} docs")
        return True
    except Exception as e:
        import traceback
        print(f"[lightrag] batch insert ERROR: {e}")
        print(traceback.format_exc())
        log.debug(f"[lightrag] batch insert error: {e}")
        return False


def insert_memory(observations: list[str]) -> None:
    """
    Добавляет наблюдения в буфер.
    Они будут перенесены в LightRAG при flush_pending().
    """
    for obs in observations:
        buffer_observation(obs)


# ---------------------------------------------------------------------------
# Query (с кэшем)
# ---------------------------------------------------------------------------


def _invalidate_query_cache() -> None:
    """Сбрасывает кэш запросов."""
    with _query_cache_lock:
        _query_cache.clear()


def query(text: str, mode: str = "naive") -> str:
    """
    Запрашивает граф знаний (с кэшем на QUERY_CACHE_TTL секунд).
    """
    if not _rag:
        return ""

    cache_key = f"{mode}:{text}"
    now = _time.time()

    # Проверяем кэш
    with _query_cache_lock:
        if cache_key in _query_cache:
            ts, result = _query_cache[cache_key]
            if now - ts < QUERY_CACHE_TTL:
                return result

    # Запрос к графу
    try:
        from lightrag import QueryParam
        result = _run_async(_rag.aquery(
            text,
            param=QueryParam(mode=mode, enable_rerank=False),
        ))
        result = str(result).strip()

        # Сохраняем в кэш
        with _query_cache_lock:
            _query_cache[cache_key] = (now, result)
            # Чистим старые записи
            expired = [k for k, (t, _) in _query_cache.items() if now - t > QUERY_CACHE_TTL]
            for k in expired:
                del _query_cache[k]

        return result
    except Exception as e:
        log.debug(f"[lightrag] query error: {e}")
        return ""


def get_memory_context(situation: str = "") -> str:
    """
    Возвращает память мгновенно (последний готовый результат).
    Обновление происходит в фоне через refresh_memory_context().
    """
    with _memory_context_lock:
        return _last_memory_context


def refresh_memory_context(situation: str = "") -> None:
    """
    Обновляет кэш памяти в фоновом потоке.
    Вызывать при старте и периодически.
    """
    if not _rag:
        return

    def _worker():
        global _last_memory_context
        q = "Что ты знаешь о Саше? Основные факты: привычки, интересы, работа, предпочтения."
        if situation:
            q += f" Текущая ситуация: {situation}"
        result = query(q, mode="naive")
        if result:
            with _memory_context_lock:
                _last_memory_context = result
            log.debug(f"[lightrag] memory context обновлён ({len(result)} символов)")

    threading.Thread(target=_worker, daemon=True, name="lightrag-refresh").start()


def query_situational(situation: str, user_message: str = "") -> str:
    """
    Контекстный запрос к графу знаний под текущую ситуацию/сообщение.

    Вместо глобального «что ты знаешь о Саше» — точечный запрос
    с учётом активного окна, музыки, сообщения пользователя.

    Кэш 60 сек — одинаковые ситуации в быстрой беседе не перезапрашиваются.
    При ошибке / таймауте падает на _last_memory_context.
    """
    if not _rag:
        with _memory_context_lock:
            return _last_memory_context

    # Временные якоря — чтобы naive search находил чанки с нужными датами
    from datetime import datetime as _dt, timedelta as _td
    _now = _dt.now()
    _date_anchors = (
        f"Сегодня {_now.strftime('%d.%m.%Y')}. "
        f"Вчера {(_now - _td(days=1)).strftime('%d.%m.%Y')}. "
        f"Неделю назад {(_now - _td(days=7)).strftime('%d.%m.%Y')}."
    )

    # Строим запрос: если есть сообщение — оно главное, ситуация — контекст
    if user_message:
        q = (
            f"{_date_anchors} "
            f"Что ты знаешь о Саше, что связано с этим: «{user_message}»? "
            f"Контекст: {situation}. "
            "Перечисли релевантные факты, привычки, интересы, предпочтения."
        )
    else:
        q = (
            f"{_date_anchors} "
            f"Что ты знаешь о Саше в контексте: {situation}? "
            "Факты, привычки, интересы, предпочтения."
        )

    cache_key = q[:200]
    now = _time.time()

    with _situational_cache_lock:
        if cache_key in _situational_cache:
            ts, cached = _situational_cache[cache_key]
            if now - ts < SITUATIONAL_QUERY_TTL:
                log.debug(f"[lightrag] situational cache hit ({int(now - ts)}s old)")
                return cached

    try:
        from lightrag import QueryParam
        # naive = чистый vector search, без keyword extraction через LLM.
        # hybrid/local требуют JSON от модели → qwen2.5:1.5b с этим не справляется.
        result = _run_async(
            _rag.aquery(q, param=QueryParam(mode="naive", enable_rerank=False)),
            timeout=60,
        )
        result = str(result).strip()

        with _situational_cache_lock:
            _situational_cache[cache_key] = (now, result)
            # Чистим протухшие записи
            expired = [k for k, (t, _) in _situational_cache.items()
                       if now - t > SITUATIONAL_QUERY_TTL]
            for k in expired:
                del _situational_cache[k]

        log.debug(f"[lightrag] situational query ok: {len(result)} chars")
        return result
    except Exception as e:
        log.debug(f"[lightrag] situational query error: {e}")
        # Fallback — хоть что-то лучше чем пусто
        with _memory_context_lock:
            return _last_memory_context


def get_diary_context(observations: list[str]) -> str:
    """Получает контекст для генерации дневника."""
    if not _rag or not observations:
        return ""

    obs_text = ", ".join(observations)
    return query(
        f"Что связано с сегодняшним днём Саши: {obs_text}? "
        "Какие привычки, предпочтения, события связаны?",
        mode="naive",
    )


# ---------------------------------------------------------------------------
# Migration
# ---------------------------------------------------------------------------


_MAX_CHUNK_CHARS = 3000  # ~750 токенов, безопасно для nomic-embed-text


def _split_text(text: str, max_chars: int = _MAX_CHUNK_CHARS) -> list[str]:
    """Делит текст на чанки по абзацам, не превышая max_chars."""
    if len(text) <= max_chars:
        return [text]

    chunks = []
    current = []
    current_len = 0

    for para in text.split("\n\n"):
        para = para.strip()
        if not para:
            continue
        if current_len + len(para) > max_chars and current:
            chunks.append("\n\n".join(current))
            current = [para]
            current_len = len(para)
        else:
            current.append(para)
            current_len += len(para)

    if current:
        chunks.append("\n\n".join(current))

    return chunks or [text[:max_chars]]


def import_markdown_file(filepath: str, section_name: str = "") -> bool:
    """Импортирует markdown файл в граф знаний, дробя на чанки если нужно."""
    try:
        path = Path(filepath)
        if not path.exists():
            return False

        content = path.read_text(encoding="utf-8").strip()
        if not content:
            return False

        prefix = f"Раздел: {section_name}\n\n" if section_name else ""
        chunks = _split_text(prefix + content)

        ok = True
        for i, chunk in enumerate(chunks):
            doc_id = f"{path.stem}_{i}" if len(chunks) > 1 else path.stem
            if not _insert_direct(chunk, doc_id=doc_id):
                ok = False
        return ok
    except Exception as e:
        log.debug(f"[lightrag] import error {filepath}: {e}")
        return False


def migrate_vault(vault_dir: str) -> dict:
    """
    Мигрирует весь Obsidian vault в LightRAG одним батч-вызовом.
    Все чанки собираются сначала, потом вставляются разом — иначе LightRAG
    ставит документы в очередь и они теряются при finalize().
    """
    vault = Path(vault_dir)
    stats = {"imported": 0, "failed": 0, "skipped": 0}

    if not vault.exists():
        return stats

    all_texts: list[str] = []
    all_ids: list[str] = []

    def _collect(md_file: Path, section_name: str):
        try:
            content = md_file.read_text(encoding="utf-8").strip()
            if not content or len(content) < 20:
                stats["skipped"] += 1
                return
            prefix = f"Раздел: {section_name}\n\n"
            chunks = _split_text(prefix + content)
            for i, chunk in enumerate(chunks):
                doc_id = f"{md_file.stem}_{i}" if len(chunks) > 1 else md_file.stem
                all_texts.append(chunk)
                all_ids.append(doc_id)
            stats["imported"] += 1
            log.debug(f"[lightrag] collected: {section_name} ({len(chunks)} chunks)")
        except Exception as e:
            stats["failed"] += 1
            log.debug(f"[lightrag] collect error {md_file}: {e}")

    for md_file in sorted(vault.glob("*.md")):
        name = md_file.stem
        if name.startswith(".") or name == "00 MOC":
            stats["skipped"] += 1
            continue
        _collect(md_file, name)

    diary_dir = vault / "Дневник"
    if diary_dir.exists():
        for diary_file in sorted(diary_dir.glob("*.md")):
            _collect(diary_file, f"Дневник {diary_file.stem}")

    if not all_texts:
        log.debug("[lightrag] nothing to insert")
        return stats

    log.debug(f"[lightrag] batch insert {len(all_texts)} chunks...")
    ok = insert_batch(all_texts, ids=all_ids)
    if not ok:
        stats["failed"] += stats["imported"]
        stats["imported"] = 0

    log.debug(f"[lightrag] migration done: {stats}")
    return stats


# ---------------------------------------------------------------------------
# Cleanup
# ---------------------------------------------------------------------------


def finalize():
    """Завершает работу LightRAG."""
    global _rag, _loop
    if _rag:
        try:
            _run_async(_rag.finalize_storages())
        except Exception:
            pass
        _rag = None
    if _loop and _loop.is_running():
        _loop.call_soon_threadsafe(_loop.stop)
