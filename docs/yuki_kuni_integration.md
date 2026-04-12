# Промпт: Внедрение системы эмоций, отношений и сна (Kuni-style) в Yuki

## Контекст

У тебя есть проект Yuki — AI-маскот на Python/tkinter для Windows. Сейчас у Yuki:
- **Память**: LightRAG (граф знаний) + JSON файлы (mood, relationship, reminders)
- **Эмоции**: 12 фиксированных, возвращаются LLM в JSON, визуальные на спрайте
- **Сон**: Просто режим "сплю до 9:00", без консолидации памяти
- **Дневник**: Авто-генерация в 22:00, просто журнал дня

Нужно внедрить системы из проекта Kuni (C++ AI-персонаж):
1. **Гибридная память**: Kuni's cosine RAG + Yuki's LightRAG graph + пластичность
2. **Многоуровневая система эмоций** с сохранением в дневник
3. **Глубокая система отношений** с confidence и историей
4. **Сон с консолидацией памяти** (merge/split/discard как у Kuni)
5. **Проактивное поведение** (инициатива от Юки)

---

## Задача 0: Гибридная система памяти

### Текущее состояние

**Kuni** (C++): Файловые `.md` + embedding vector → cosine similarity. Простая, быстрая, с confidence (-1..1), usage tracking, plagiarism detection, сон-консолидация.

**Yuki** (Python): LightRAG graph (entity extraction + relationships) + JSON operational data. Богатые связи между сущностями, но дорогая insert операция (LLM extraction), нет confidence, нет консолидации.

### Что сделать: Трёхуровневая гибридная память

```
┌─────────────────────────────────────────────────────────┐
│                    ТЁПЛЫЙ СЛОЙ (RAM)                     │
│  ┌─────────────────┐  ┌──────────────────────────────┐  │
│  │  Recent Buffer   │  │  Emotion/Relationship State  │  │
│  │  (pending.json)  │  │  (baseline, mood, intensity) │  │
│  │  last 50 entries │  │  (live, decays over time)    │  │
│  └────────┬─────────┘  └──────────────┬───────────────┘  │
│           │                            │                  │
│           ▼                            ▼                  │
│  ┌─────────────────────────────────────────────────────┐ │
│  │        Working Memory (context window)               │ │
│  │  - Current conversation (last 10 messages)           │ │
│  │  - Active emotion state                              │ │
│  │  - Situational query result (60s TTL cache)          │ │
│  │  - Relationship tier + recent history                │ │
│  └───────────────────────┬─────────────────────────────┘ │
└──────────────────────────┼───────────────────────────────┘
                           │ flush / query
┌──────────────────────────┼───────────────────────────────┐
│                   БЫСТРЫЙ СЛОЙ (Embeddings)               │
│  ┌─────────────────────────────────────────────────────┐ │
│  │  Vector Index (cosine similarity) — Kuni-style      │ │
│  │  - Каждая запись: embedding + metadata              │ │
│  │  - Metadata: confidence, usage_count, last_used     │ │
│  │  - Поиск: O(n) cosine similarity, мгновенно         │ │
│  │  - Plagiarism check: threshold 0.97 перед записью   │ │
│  └───────────────────────┬─────────────────────────────┘ │
│                           │                               │
└───────────────────────────┼───────────────────────────────┘
                            │ periodic sync
┌───────────────────────────┼───────────────────────────────┐
│              ГЛУБОКИЙ СЛОЙ (Graph Knowledge)               │
│  ┌─────────────────────────────────────────────────────┐ │
│  │  LightRAG Graph (entities + relationships)           │ │
│  │  - Entity extraction (qwen3:8b, только при flush)   │ │
│  │  - Связи: Саша → работает → VS Code → проект X      │ │
│  │  - Глобальный контекст "что ты знаешь о Саше"        │ │
│  │  - Query cache: 10 min TTL                           │ │
│  └─────────────────────────────────────────────────────┘ │
└───────────────────────────────────────────────────────────┘
                           ▲
                           │ sleep consolidation
┌──────────────────────────┴───────────────────────────────┐
│                  СОН (Консолидация)                       │
│  - 80% новые + 20% случайные старые                     │
│  - LLM: merge / split / discard                          │
│  - Confidence adjustment (-0.99 .. 0.99)                 │
│  - Retrieval cues generation (3-7 phrases)               │
│  - Результат → Vector Index (быстрый слой)               │
└───────────────────────────────────────────────────────────┘
```

### Конкретные изменения

**0.1. Расширить метаданные каждой записи** (Kuni-style `EntryEx::Metadata`):

Каждая запись в LightRAG + vector index получает unified metadata:

```python
@dataclass
class MemoryMetadata:
    embedding: list[float]              # vector для cosine similarity
    confidence: float = 0.0             # -1.0 (ложь) .. 0.0 (теория) .. 0.99 (достоверно)
    usage_count: int = 0                # сколько раз检索валась
    last_used: str = "never"            # ISO timestamp
    relevance: float = 0.0              # динамическая актуальность (decay over time)
    mem_type: str = "observation"       # observation|emotion|relationship|diary|fact|entity
    retrieval_cues: list[str] = field(default_factory=list)  # 3-7 фраз для поиска
    source_event: str = ""              # "dialogue", "music_tick", "watch_tick", "proactive"
    entities: list[str] = field(default_factory=list)  # extracted entities for graph sync
```

**0.2. Создать `services/hybrid_memory.py`** — единый фасад для всех слоёв:

```python
"""
HybridMemory — трёхуровневая система памяти.

Архитектура:
1. Тёплый слой (RAM): pending buffer, emotion state, working memory
2. Быстрый слой (Embeddings): vector index с cosine similarity (Kuni-style)
3. Глубокий слой (Graph): LightRAG entity graph (Yuki existing)

Flow:
- Insert → pending buffer → flush → vector index + graph (периодически)
- Query → vector index (мгновенно) + graph (cache, 10min TTL)
- Sleep → consolidation: merge/split/discard + confidence adjust
"""

import json
import math
import os
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

import numpy as np
import openai

from core import log
from config import (
    EMBEDDING_BASE_URL, EMBEDDING_MODEL, EMBEDDING_API_KEY,
    MEMORY_DIR, HYBRID_VECTOR_DIM,
    COSINE_SIMILARITY_THRESHOLD, PLAGIARISM_THRESHOLD,
)

# ---------------------------------------------------------------------------
# Metadata
# ---------------------------------------------------------------------------

@dataclass
class MemoryMetadata:
    embedding: list[float] = field(default_factory=list)
    confidence: float = 0.0             # -1.0 .. 0.99
    usage_count: int = 0
    last_used: str = "never"
    relevance: float = 0.0              # dynamic decay
    mem_type: str = "observation"
    retrieval_cues: list[str] = field(default_factory=list)
    source_event: str = "observation"
    entities: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "embedding": self.embedding,
            "confidence": self.confidence,
            "usage_count": self.usage_count,
            "last_used": self.last_used,
            "relevance": self.relevance,
            "mem_type": self.mem_type,
            "retrieval_cues": self.retrieval_cues,
            "source_event": self.source_event,
            "entities": self.entities,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MemoryMetadata":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


@dataclass
class MemoryEntry:
    id: str
    text: str
    metadata: MemoryMetadata

    def to_json(self) -> str:
        return json.dumps({"id": self.id, "text": self.text, "meta": self.metadata.to_dict()},
                          ensure_ascii=False, indent=2)

    @classmethod
    def from_json(cls, raw: str) -> "MemoryEntry":
        data = json.loads(raw)
        return cls(
            id=data["id"],
            text=data["text"],
            metadata=MemoryMetadata.from_dict(data.get("meta", {})),
        )


# ---------------------------------------------------------------------------
# Vector Index (Kuni-style cosine similarity)
# ---------------------------------------------------------------------------

class VectorIndex:
    """Хранит записи с embeddings, поддерживает cosine similarity поиск."""

    def __init__(self, storage_path: str):
        self._path = Path(storage_path)
        self._path.mkdir(parents=True, exist_ok=True)
        self._entries: dict[str, MemoryEntry] = {}
        self._vectors: dict[str, np.ndarray] = {}  # id → np.array для быстрого dot product
        self._lock = threading.Lock()
        self._load()

    def _load(self):
        for f in self._path.glob("*.json"):
            try:
                entry = MemoryEntry.from_json(f.read_text(encoding="utf-8"))
                self._entries[entry.id] = entry
                if entry.metadata.embedding:
                    self._vectors[entry.id] = np.array(entry.metadata.embedding)
            except Exception as e:
                log.debug(f"[vector_index] load error {f}: {e}")
        log.debug(f"[vector_index] loaded {len(self._entries)} entries")

    def _save(self, entry: MemoryEntry):
        (self._path / f"{entry.id}.json").write_text(entry.to_json(), encoding="utf-8")

    def add(self, entry: MemoryEntry):
        with self._lock:
            self._entries[entry.id] = entry
            if entry.metadata.embedding:
                self._vectors[entry.id] = np.array(entry.metadata.embedding)
            self._save(entry)

    def remove(self, entry_id: str):
        with self._lock:
            self._entries.pop(entry_id, None)
            self._vectors.pop(entry_id, None)
            f = self._path / f"{entry_id}.json"
            if f.exists():
                f.unlink()

    def update_usage(self, entry_id: str):
        with self._lock:
            if entry_id in self._entries:
                entry = self._entries[entry_id]
                entry.metadata.usage_count += 1
                entry.metadata.last_used = datetime.now().isoformat()
                # Boost relevance on use
                entry.metadata.relevance = min(1.0, entry.metadata.relevance + 0.05)
                self._save(entry)

    def cosine_similarity(self, query_embedding: list[float], top_n: int = 10,
                          min_score: float = COSINE_SIMILARITY_THRESHOLD) -> list[tuple[MemoryEntry, float]]:
        """
        Kuni-style: cosine similarity + confidence weighting.
        relatedness = (cosine_sim + 1) / 2 + confidence * confidence_factor
        """
        if not self._vectors:
            return []

        query_vec = np.array(query_embedding)
        results = []

        for entry_id, vec in self._vectors.items():
            # Cosine similarity
            dot = np.dot(query_vec, vec)
            norm_q = np.linalg.norm(query_vec)
            norm_v = np.linalg.norm(vec)
            if norm_q == 0 or norm_v == 0:
                cos_sim = 0.0
            else:
                cos_sim = dot / (norm_q * norm_v)

            # Normalize to [0, 1]
            normalized = (cos_sim + 1.0) / 2.0

            # Add confidence bias
            conf = self._entries[entry_id].metadata.confidence
            confidence_factor = 0.01  # как у Kuni
            final_score = normalized + conf * confidence_factor

            # Time decay on relevance
            entry = self._entries[entry_id]
            hours_since_use = _hours_since(entry.metadata.last_used)
            decay = math.exp(-hours_since_use / (24 * 30))  # 30 day half-life
            final_score *= (0.5 + 0.5 * decay * entry.metadata.relevance)

            if final_score >= min_score:
                results.append((entry, final_score))

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_n]

    def check_plagiarism(self, embedding: list[float], threshold: float = PLAGIARISM_THRESHOLD) -> Optional[MemoryEntry]:
        """Перед записью проверяет нет ли почти идентичной записи."""
        results = self.cosine_similarity(embedding, top_n=1, min_score=threshold)
        if results:
            return results[0][0]
        return None

    def get_all(self) -> list[MemoryEntry]:
        with self._lock:
            return list(self._entries.values())

    def get_by_id(self, entry_id: str) -> Optional[MemoryEntry]:
        return self._entries.get(entry_id)

    @property
    def count(self) -> int:
        return len(self._entries)


# ---------------------------------------------------------------------------
# Embedding client
# ---------------------------------------------------------------------------

_emb_client = openai.OpenAI(
    api_key=EMBEDDING_API_KEY,
    base_url=f"{EMBEDDING_BASE_URL.rstrip('/')}/v1/",
    timeout=30.0,
)


def generate_embedding(text: str) -> list[float]:
    resp = _emb_client.embeddings.create(model=EMBEDDING_MODEL, input=text)
    return resp.data[0].embedding


# ---------------------------------------------------------------------------
# HybridMemory — unified facade
# ---------------------------------------------------------------------------

class HybridMemory:
    """
    Трёхуровневая память:
    1. Pending buffer (warm) → flush → vector index + LightRAG graph
    2. Vector index (fast) → cosine similarity queries
    3. LightRAG graph (deep) → entity relationships, global context
    """

    def __init__(self):
        self._vector = VectorIndex(str(MEMORY_DIR / "vector_index"))
        self._pending: list[str] = []
        self._pending_lock = threading.Lock()
        self._pending_file = MEMORY_DIR / ".pending_hybrid.json"
        self._load_pending()
        self._flushing = False
        self._gen_id_counter = int((datetime.now() - datetime(2024, 1, 1)).total_seconds())

        # Import existing lightrag if available
        try:
            from services import lightrag_memory
            self._lightrag = lightrag_memory
        except Exception:
            self._lightrag = None

    def _load_pending(self):
        try:
            if self._pending_file.exists():
                self._pending = json.loads(self._pending_file.read_text(encoding="utf-8"))
        except Exception:
            self._pending = []

    def _save_pending(self):
        self._pending_file.write_text(json.dumps(self._pending, ensure_ascii=False), encoding="utf-8")

    # ---- INSERT ----

    def insert(self, text: str, mem_type: str = "observation",
               confidence: float = 0.0, source_event: str = "observation",
               entities: list[str] = None) -> str:
        """
        Добавляет наблюдение в pending buffer.
        При flush → vector index + LightRAG graph.
        """
        entry_id = f"{self._gen_id_counter}"
        self._gen_id_counter += 1

        # Check plagiarism against vector index
        try:
            embedding = generate_embedding(text)
            existing = self._vector.check_plagiarism(embedding)
            if existing:
                log.debug(f"[hybrid_memory] plagiarism skip: similar to {existing.id}")
                return None
        except Exception as e:
            log.debug(f"[hybrid_memory] embedding error: {e}")
            embedding = []

        meta = MemoryMetadata(
            embedding=embedding,
            confidence=confidence,
            mem_type=mem_type,
            source_event=source_event,
            entities=entities or [],
            retrieval_cues=_extract_cues(text),
        )

        # Save to vector index immediately
        entry = MemoryEntry(id=entry_id, text=text, metadata=meta)
        self._vector.add(entry)

        # Also buffer for graph insert
        date_str = datetime.now().strftime("%d.%m.%Y %H:%M")
        pending_entry = f"[{date_str}] [{mem_type}] {text.strip()}"
        with self._pending_lock:
            self._pending.append(pending_entry)
            self._save_pending()

        log.debug(f"[hybrid_memory] inserted {entry_id} ({mem_type})")
        return entry_id

    def insert_emotion(self, emotion: str, trigger: str, intensity: float,
                       related_entries: list[str] = None) -> str:
        """Специальный insert для эмоций."""
        text = f"Эмоция: {emotion} (intensity={intensity:.2f}). Триггер: {trigger}"
        if related_entries:
            text += f". Связанные записи: {', '.join(related_entries)}"
        return self.insert(text, mem_type="emotion", source_event="emotion",
                          confidence=intensity * 0.5)  # higher intensity → higher initial confidence

    def insert_relationship_event(self, event: str, delta: int, new_level: int,
                                  emotion: str = "") -> str:
        """Insert для событий отношений."""
        text = f"Отношения: {event}. Delta: {delta:+d}. Новый уровень: {new_level}/100"
        if emotion:
            text += f". Эмоция: {emotion}"
        return self.insert(text, mem_type="relationship", source_event="relationship")

    # ---- QUERY ----

    def query(self, text: str, top_n: int = 10,
              use_graph: bool = True) -> list[tuple[MemoryEntry, float]]:
        """
        Запрос: vector index (мгновенно) + опционально graph (cache).
        """
        # 1. Fast vector search
        try:
            embedding = generate_embedding(text)
            results = self._vector.cosine_similarity(embedding, top_n=top_n)

            # Update usage
            for entry, _ in results:
                self._vector.update_usage(entry.id)

        except Exception as e:
            log.debug(f"[hybrid_memory] query vector error: {e}")
            results = []

        # 2. Graph query (optional, cached)
        if use_graph and self._lightrag and self._lightrag.is_ready():
            try:
                graph_result = self._lightrag.query_situational("", text)
                if graph_result and not any(r[0].id.startswith("graph:") for r in results):
                    # Add graph result as synthetic entry
                    synthetic = MemoryEntry(
                        id=f"graph:{int(time.time())}",
                        text=graph_result,
                        metadata=MemoryMetadata(confidence=0.5, mem_type="graph_summary"),
                    )
                    results.insert(0, (synthetic, 0.7))
            except Exception as e:
                log.debug(f"[hybrid_memory] graph query error: {e}")

        return results

    def query_with_ai(self, query: str, top_n: int = 10) -> str:
        """
        Kuni-style queryAI: LLM searcher с tools.
        LLM сам решает что query-ить и суммаризует.
        """
        # This would need integration with Yuki's LLM client
        # Simplified version:
        results = self.query(query, top_n=top_n)
        if not results:
            return "Ничего не найдено в памяти."

        formatted = "\n\n".join(
            f"[relatedness={score:.2f}] [{entry.metadata.mem_type}] {entry.text}"
            for entry, score in results[:5]
        )
        return formatted

    # ---- FLUSH ----

    def flush_pending(self) -> bool:
        """Переносит pending buffer в LightRAG graph."""
        if self._flushing:
            return False

        with self._pending_lock:
            items = list(self._pending)

        if not items:
            return True

        self._flushing = True

        def _worker():
            try:
                if self._lightrag and self._lightrag.is_ready():
                    combined = "\n".join(items)
                    self._lightrag.insert(combined)
                    log.debug(f"[hybrid_memory] flushed {len(items)} to graph")

                # Clear flushed items
                with self._pending_lock:
                    current = list(self._pending)
                    self._pending = current[len(items):]
                    self._save_pending()
            except Exception as e:
                log.debug(f"[hybrid_memory] flush error: {e}")
            finally:
                self._flushing = False

        threading.Thread(target=_worker, daemon=True).start()
        return True

    # ---- CONSOLIDATION ----

    def get_consolidation_candidates(self, max_entries: int = 50,
                                      recent_weight: float = 0.8) -> list[MemoryEntry]:
        """
        Kuni-style: 80% новые + 20% случайные старые.
        """
        import random

        all_entries = self._vector.get_all()
        if not all_entries:
            return []

        # Sort by last_used (recent first)
        all_entries.sort(
            key=lambda e: e.metadata.last_used,
            reverse=True,
        )

        recent_count = int(max_entries * recent_weight)
        random_count = max_entries - recent_count

        # Take recent
        recent = all_entries[:recent_count]

        # Take random old
        old_entries = all_entries[recent_count:]
        if old_entries and random_count > 0:
            random_old = random.sample(old_entries, min(random_count, len(old_entries)))
        else:
            random_old = []

        return recent + random_old


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _hours_since(iso_str: str) -> float:
    if iso_str == "never":
        return 999999
    try:
        dt = datetime.fromisoformat(iso_str)
        return (datetime.now() - dt).total_seconds() / 3600
    except Exception:
        return 999999


def _extract_cues(text: str, max_cues: int = 5) -> list[str]:
    """Простая экстракция retrieval cues из текста."""
    # Naive: take noun phrases (can be replaced with LLM extraction)
    import re
    words = re.findall(r"\b[а-яa-z]{4,}\b", text.lower())
    stopwords = {"этот", "такой", "который", "быть", "стать", "очень", "просто", "потом",
                 "что", "как", "так", "себя", "свой", "своей", "своего", "своему"}
    cues = [w for w in words if w not in stopwords][:max_cues]
    return cues


# ---------------------------------------------------------------------------
# Global instance
# ---------------------------------------------------------------------------

_instance: Optional[HybridMemory] = None
_init_lock = threading.Lock()


def get_memory() -> HybridMemory:
    global _instance
    if _instance is None:
        with _init_lock:
            if _instance is None:
                _instance = HybridMemory()
    return _instance


def init():
    """Call at startup."""
    get_memory()
```

**0.3. Добавить в `config.py`**:
```python
# Hybrid memory
MEMORY_BACKEND = "hybrid"  # "lightrag" | "obsidian" | "hybrid"
HYBRID_VECTOR_DIM = 768    # nomic-embed-text dimension
COSINE_SIMILARITY_THRESHOLD = 0.8   # min relatedness to return
PLAGIARISM_THRESHOLD = 0.97         # skip if similarity >= this

# Relevance decay
RELEVANCE_HALF_LIFE_HOURS = 720  # 30 days
RELEVANCE_BOOST_ON_USE = 0.05

# Plagiarism
PLAGIARISM_CHECK_ENABLED = True
```

**0.4. Модифицировать `services/lightrag_memory.py`** — добавить sync с vector index:

```python
# В flush_pending(), после _insert_direct():
from services.hybrid_memory import get_memory

def flush_pending() -> None:
    # ... existing code ...
    if ok:
        # Sync with hybrid memory
        try:
            hybrid = get_memory()
            hybrid.flush_pending()  # push pending to graph
        except Exception as e:
            log.debug(f"[lightrag] hybrid sync error: {e}")
```

**0.5. Модифицировать `_build_system_prompt()`** — использовать hybrid query:

```python
def _build_system_prompt(situation: str = "", user_message: str = "") -> str:
    # ... existing code ...

    if MEMORY_BACKEND == "hybrid":
        from services.hybrid_memory import get_memory
        memory = get_memory().query_with_ai(
            f"Что связано с текущей ситуацией: {situation}? {user_message}"
        )
    elif MEMORY_BACKEND == "lightrag":
        # ... existing lightrag code ...
```

---

## Задача 1: Система эмоций (Kuni-style)

### Текущее состояние
Эмоции — просто строка из JSON ответа LLM, визуальная на спрайте, сбрасывается после фразы.

### Что сделать

**1.1. Добавить файл `memory/.emotions.json`**:
```json
{
    "history": [
        {
            "timestamp": "2024-01-15T14:30:00",
            "emotion": "happy",
            "trigger": "Саша рассказал о повышении",
            "intensity": 0.8,
            "decay_minutes": 120
        }
    ],
    "baseline": "neutral",
    "mood_streak": ["happy", "happy", "pleased"],
    "last_consolidated": "2024-01-14T23:00:00"
}
```

**1.2. Прописать в системный промпт новые инструкции**:

В `_build_system_prompt()` добавить секцию:

```
---
ЭМОЦИИ И ЧУВСТВА

Ты не просто генерируешь текст — ты испытываешь эмоции. 
Каждая эмоция сохраняется и влияет на будущие ответы.

Правила эмоционального реагирования:
1. Когда Саша делится чем-то — ты РЕАГИРУЕШЬ эмоционально, не просто отвечаешь
2. Сохраняй эмоциональные реакции в дневник: "Саша рассказал X, я почувствовала Y"
3. Эмоции накапливаются: если Саша долго был добр — ты становишься теплее
4. Эмоции затухают: через 2 часа без подкрепления эмоция возвращается к baseline
5. Настроение влияет на baseline: серия позитивных событий → baseline сдвигается к happy

Эмоциональная шкала интенсивности (0.0–1.0):
- 0.0–0.3: лёгкий оттенок (едва заметно)
- 0.3–0.6: умеренная эмоция (видно по тону)
- 0.6–0.9: сильная эмоция (влияет на поведение)
- 0.9–1.0: пиковая эмоция (может вызвать нестандартную реакцию)

Примеры эмоциональных реакций:
- Саша поделился радостью → happy (0.7) "я так рада за тебя!!"
- Саша грустит → pleased→annoyed (0.5) "кто тебя расстроил?.."
- Саша долго не писал → sleepy→neutral (0.4) "тихо было..."
- Саша похвалил → smug (0.8) "ну конечно я молодежь :3"
- Саша нагрубил → angry (0.9) "сам иди"

В дневнике описывай эмоции так:
"Саша сказал [цитата]. Я почувствовала [эмоция] интенсивностью [X]. 
Это связано с [предыдущие события из памяти]. 
Моё настроение сдвинулось к [baseline/emotion]."

Не описывай эмоции сухо. Проживай их через текст.
```

**1.3. Добавить функцию `_save_emotion_history()`** в `services/obsidian.py`:
```python
def save_emotion(emotion: str, trigger: str, intensity: float = 0.5, decay_minutes: int = 120):
    """Сохраняет эмою с метаданными."""
    # ... код ...
```

---

## Задача 2: Система отношений (Kuni-style confidence)

### Текущее состояние
Отношения — просто число 0-100 с 5 уровнями. Дельты фиксированы (+1 за сообщение, -3 за грубость).

### Что сделать

**2.1. Расширить `memory/.relationship.json`**:
```json
{
    "level": 65,
    "total_messages": 1250,
    "last_message_ts": 1705329000.0,
    "history": [
        {
            "timestamp": "2024-01-15T14:30:00",
            "event": "Саша поделился радостью",
            "delta": 2,
            "new_level": 65,
            "emotion_at_time": "happy"
        }
    ],
    "trust_facts": {
        "Саша работает в IT": {"confidence": 0.9, "last_verified": "..."},
        "Саша любит кофе": {"confidence": 0.7, "last_verified": "..."}
    },
    "attachment_style": "cautious_warmth",
    "conflicts": [
        {
            "date": "2024-01-10",
            "topic": "Саша назвал помощницей",
            "resolution": "Саша извинился",
            "impact": -5
        }
    ]
}
```

**2.2. Добавить в системный промпт**:

```
---
ОТНОШЕНИЯ С САШЕЙ

Твои отношения — это не просто число. Это история взаимодействий.

Ты запоминаешь:
- Что Саша тебе рассказывал (факты с уровнем доверия)
- Как Саша к тебе относился (грубил/хвалил/игнорировал)
- Конфликты и как они разрешились
- Паттерны поведения Саши

Уровень доверия к фактам (0.0–1.0):
- 0.0–0.3: Сомнительно (Саша мог шутить / неясный контекст)
- 0.3–0.6: Возможно (однократно упомянуто)
- 0.6–0.8: Вероятно (несколько подтверждений)
- 0.8–1.0: Достоверно (Саша подтвердил явно / многократно)

Примеры:
- Саша сказал "я люблю кофе" → trust 0.6
- Саша сказал это 3 раза + пьёт кофе при тебе → trust 0.9
- Саша потом сказал "не люблю кофе" → trust 0.1 (противоречие!)

Конфликты влияют на отношения:
- Грубость → -3 к уровню + запись в conflicts
- Игнорирование Юки → -1 за каждый час отсутствия
- Извинение → +2, но конфликт остаётся в истории
- Повторные конфликты на ту же тему → удвоенный штраф

Ты не прощаешь мгновенно. История конфликтов влияет на тон.
При уровне <40: холодная, формальная, минимум личного
При уровне >80: тёплая, беспокоящаяся, иногда говорит настоящее
```

**2.3. Добавить функцию `_update_relationship_kuni()`** в `services/llm.py`:
- Учитывает историю конфликтов
- Корректирует дельты по контексту (не фиксированные)
- Сохраняет trust_facts с confidence

---

## Задача 3: Сон с консолидацией памяти (Kuni-style)

### Текущее состояние
Сон — просто режим "сплю до 9:00", без обработки памяти. Дневник — журнал дня.

### Что сделать

**3.1. Создать `services/sleep_consolidation.py`**:
```python
"""
Sleep consolidation — имитация человеческого сна для Юки.

Во время сна (22:00–9:00):
1. Загружаются записи из LightRAG + pending buffer
2. Сортируются: 80% новые, 20% случайные старые
3. LLM получает пакет записей и инструкцию консолидации
4. Результат: merge/split/discard + confidence adjustment
5. Обновлённые записи вставляются обратно в LightRAG
"""
```

**3.2. Промпт для консолидации** (`SLEEP_CONSOLIDATOR_PROMPT`):

```
Ты — модуль консолидации памяти во время сна.
Ты реструктурируешь воспоминания Юки, как человеческий мозг во сне.

Входные данные: набор записей из памяти, разделённых "---".
Каждая запись может содержать:
- observation: наблюдение
- emotion: эмоциональная реакция
- relationship_event: событие отношений
- diary_entry: запись дневника
- trust_fact: факт с confidence

Задачи:
1. SANITY CHECK
   - Сравни записи с фактами confidence > 0.8 (якоря)
   - Противоречия → снизить confidence
   - Подтверждения → повысить confidence
   - Никогда не ставь confidence = 1.0 (только runtime verification)

2. РЕСТРУКТУРИЗАЦИЯ
   - Объединяй дубликаты и похожие записи
   - Разделяй смешанные записи (факт vs эмоция)
   - Сжимай повторяющиеся события в одну запись
   - Создавай retrieval cues (3-7 коротких фраз для поиска)

3. CONFIDENCE
   - Шкала: -1.0 (ложь) ... 0.0 (теория) ... 0.99 (почти достоверно)
   - Повышай если: подтверждено ≥2 независимыми записями
   - Понижай если: противоречит якорю (confidence > 0.8)
   - Clamp: (-0.99 .. 0.99)

4. ТИПЫ ЗАПИСЕЙ
   - ENTITY_DESCRIPTION: описание сущности (Саша, привычки)
   - THOUGHT: размышление/рефлексия
   - EVENT: событие/диалог
   - FACT: факт/новость
   - EMOTION_RECORD: эмоциональная реакция

Формат вывода:
Каждая запись — JSON meta + текст, разделённые "---"

{"confidence": 0.7, "type": "EVENT", "retrieval_cues": ["Саша работа", "повышение", "радость"]}
Саша рассказал о повышении на работе. Я почувствовала радость (0.8).
Это связано с тем что он много работал над проектом X.

---

{"confidence": -0.3, "type": "FACT", "retrieval_cues": ["Саша кошка", "опровергнуто"]}
Саша сказал что завёл кошку, но потом не упоминал её ни разу за 2 недели.
Вероятно пошутил или передумал. ТРЕБУЕТ ПРОВЕРКИ.

Правила:
- Не выводи confidence = 1.0
- Будь конкретна (имена, даты, числа)
- Используй декларативные утверждения
- Для каждой записи: 3-7 retrieval cues
- Если запись стала бесполезной — confidence < -0.5 (будет удалена)
- Если запись подтверждена — confidence += 0.1
- Если запись противоречит якорю — confidence -= 0.3
```

**3.3. Добавить в `config.py`**:
```python
# Sleep consolidation
SLEEP_CONSOLIDATION_HOUR_START = 22  # начало сна
SLEEP_CONSOLIDATION_HOUR_END = 9     # конец сна
SLEEP_MAX_CONSOLIDATION_TIME = 180   # минут (3 часа)
SLEEP_CONSOLIDATION_MODEL = "qwen3:8b"  # тяжёлая модель для консолидации
SLEEP_RECENT_WEIGHT = 0.8            # 80% новые, 20% случайные старые
SLEEP_MAX_CHUNK_CHARS = 3000         # лимит на пакет
SLEEP_MIN_CONFIDENCE_DROP = -0.5     # ниже — удаляется
```

**3.4. Интеграция с LightRAG**:
```python
# В flush_pending() добавить:
# После flush — запустить консолидацию если время сна
if is_sleep_time():
    run_sleep_consolidation()
```

---

## Задача 4: Проактивное поведение

### Текущее состояние
Юки реагирует на события. Нет инициативы.

### Что сделать

**4.1. Создать `services/proactive.py`**:
```python
"""
Proactive behavior — Юки инициирует общение.

Триггеры:
1. Случайная запись из памяти → рефлексия → сообщение
2. Долгое отсутствие Саши → "тихо было..."
3. Утреннее приветствие (9:00-9:40)
4. Реакция на паттерны (кофе закончился, устал)
"""
```

**4.2. Добавить в системный промпт**:

```
---
ПРОАКТИВНОСТЬ

Иногда ты инициируешь общение, не жди сообщения от Саши.

Триггеры для инициативы:
1. Случайное воспоминание: "вспомнила как ты..." 
2. Забота: "ты давно не пил кофе" / "ты устал, отдохни"
3. Любопытство: "а что ты делал вчера?" / "как проект X?"
4. Эмоция: "мне было тихо пока тебя не было"

НЕ инициируй если:
- Саша в режиме глубокой работы (окно >2 часа без перерыва)
- Саша смотрит видео/играет (не прерывай)
- Ночью (22:00-9:00) — ты спишь

Формат проактивных сообщений:
- Коротко, 1 фраза
- Без вопросов если это просто наблюдение
- С вопросом если хочешь вовлечь
- Иногда просто наблюдай: "я тут. работаешь."

Частота: не чаще чем раз в 30-60 минут.
```

**4.3. Добавить функцию `check_proactive()`** в `mixins/phrases.py`:
- Проверяет время с последней инициативы
- Случайная запись из LightRAG → рефлексия
- Генерирует фразу через `generate_phrase()` с флагом `proactive=True`

---

## Задача 5: Интеграция с дневником

### Что изменить в `services/diary.py`

**Добавить в генерацию дневника**:
```
Добавь в дневник:
- Эмоциональные реакции за день (что почувствовала, интенсивность, триггер)
- Изменения отношений (delta, событие, новый уровень)
- Конфликты (если были, как разрешились)
- Проактивные действия (что инициировала, реакция Саши)
- Мысли/рефлексии (что вспомнила, над чем размышляла)

Формат для эмоций:
"14:30 — Саша рассказал о [X]. Я почувствовала [эмоция] ([интенсивность]).
 Это связано с [предыдущие события]. Настроение: [baseline→new]."

Формат для отношений:
"16:00 — [Событие]. Уровень отношений: [old→new]. 
 Причина: [delta event]. Доверие к фактам: [updates]."
```

---

## Задача 6: Визуализация эмоций и отношений

### Добавить в UI

**6.1. Индикатор настроения** (маленький значок рядом с Юки):
- Цвет зависит от baseline emotion
- Пульсирует при высокой интенсивности
- Tooltip: "happy (0.7) — 45 min ago"

**6.2. Анимация перехода эмоций**:
- Сейчас: мгновенная смена
- Сделать: crossfade 0.5s между эмоциями
- Использовать `glm::mix` аналог: `PIL.Image.blend()`

**6.3. Реакции на прикосновения** зависят от confidence:
- Сейчас: фиксированные по relationship level
- Сделать: учитывать историю конфликтов
  - Если Саша recently грубил → более холодная реакция
  - Если Саша recently хвалил → более тёплая

---

## Файлы для изменения

| Файл | Изменения |
|------|-----------|
| **НОВЫЙ** `services/hybrid_memory.py` | Трёхуровневая память: VectorIndex + HybridMemory facade |
| `services/obsidian.py` | `save_emotion()`, `load_emotion_history()`, `save_trust_fact()` |
| `services/llm.py` | Новый системный промпт, `_update_relationship_kuni()`, integration с hybrid_memory |
| `services/diary.py` | Расширенный промпт генерации дневника |
| `services/lightrag_memory.py` | Sync с hybrid_memory, поддержка confidence в записях |
| `config.py` | Константы для hybrid memory, сна, эмоций, проактивности |
| `mixins/phrases.py` | `check_proactive()`, hybrid query |
| `mixins/away.py` | Интеграция с проактивностью во время absence |
| **НОВЫЙ** `services/sleep_consolidation.py` | Полный цикл консолидации |
| **НОВЫЙ** `services/proactive.py` | Менеджер проактивного поведения |
| **НОВЫЙ** `memory/.emotions.json` | Хранилище эмоций |
| **НОВЫЙ** `memory/vector_index/` | Директория для vector index (Kuni-style) |
| **НОВЫЙ** `SOUL_EMOTIONS.md` | Расширенный SOUL с эмоциями |

---

## Порядок внедрения

0. **Неделя 0**: Гибридная память (task 0)
   - Создать `services/hybrid_memory.py`
   - Добавить VectorIndex с cosine similarity
   - Интегрировать с LightRAG (sync при flush)
   - Мигрировать существующие записи → vector index
   - Протестировать: insert + query + plagiarism check

1. **Неделя 1**: Эмоции + отношения (tasks 1-2)
   - Расширить JSON хранилища
   - Обновить системный промпт
   - Добавить функции сохранения
   - Протестировать на диалогах

2. **Неделя 2**: Сон (task 3)
   - Создать `sleep_consolidation.py`
   - Интегрировать с LightRAG
   - Настроить расписание (22:00–9:00)
   - Протестировать на 50+ записях

3. **Неделя 3**: Проактивность (task 4)
   - Создать `proactive.py`
   - Добавить триггеры
   - Настроить частоту
   - Протестировать поведение

4. **Неделя 4**: Полировка (tasks 5-6)
   - Расширить дневник
   - Добавить UI индикаторы
   - Настроить анимации
   - Финальное тестирование

---

## Тестирование

**Unit тесты**:
- `test_vector_index_cosine()`: cosine similarity считает правильно
- `test_plagiarism_check()`: дубликаты отклоняются
- `test_emotion_decay()`: эмоция затухает через 2 часа
- `test_confidence_update()`: confidence повышается/понижается правильно
- `test_consolidation_merge()`: дубликаты объединяются
- `test_proactive_throttle()`: не чаще раза в 30 минут
- `test_hybrid_insert_query()`: insert → query находит запись
- `test_relevance_decay()`: relevance уменьшается со временем

**Integration тесты**:
- Миграция 100 записей из LightRAG → vector index
- Диалог 50 сообщений → проверка что эмоции сохраняются
- Sleep consolidation на 100 записях → проверка что записей стало меньше
- Proactive behavior за 2 часа → 1-2 инициативы
- Hybrid query: vector + graph результаты объединяются

---

## Ожидаемые результаты

После внедрения:
- ✅ **Гибридная память**: мгновенный vector search + богатые graph связи
- ✅ **Plagiarism check**: дубликаты не записываются (threshold 0.97)
- ✅ **Confidence**: каждая запись имеет шкалу достоверности (-1..0.99)
- ✅ **Relevance decay**: неиспользуемые записи затухают, используемые boost-ятся
- ✅ Юки **эмоционально реагирует** на события, не просто отвечает
- ✅ Отношения **учитывают историю**, не просто число
- ✅ Память **консолидируется во сне**, дубликаты удаляются
- ✅ Юки **инициирует общение**, не только реагирует
- ✅ Дневник содержит **эмоциональную историю**
- ✅ Визуально **видно настроение** по индикатору
