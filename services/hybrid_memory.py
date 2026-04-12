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
import re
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
    MEMORY_DIR, HYBRID_VECTOR_DIM,
    COSINE_SIMILARITY_THRESHOLD, PLAGIARISM_THRESHOLD,
    RELEVANCE_HALF_LIFE_HOURS, RELEVANCE_BOOST_ON_USE,
    PLAGIARISM_CHECK_ENABLED,
    LIGHTRAG_EMBEDDING_BASE_URL as EMBEDDING_BASE_URL,
    LIGHTRAG_EMBEDDING_MODEL as EMBEDDING_MODEL,
    LIGHTRAG_EMBEDDING_API_KEY as EMBEDDING_API_KEY,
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
        # Поддержка старых записей без всех полей
        defaults = {
            "embedding": [],
            "confidence": 0.0,
            "usage_count": 0,
            "last_used": "never",
            "relevance": 0.0,
            "mem_type": "observation",
            "retrieval_cues": [],
            "source_event": "observation",
            "entities": [],
        }
        defaults.update({k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        return cls(**defaults)


@dataclass
class MemoryEntry:
    id: str
    text: str
    metadata: MemoryMetadata

    def to_json(self) -> str:
        return json.dumps(
            {"id": self.id, "text": self.text, "meta": self.metadata.to_dict()},
            ensure_ascii=False,
            indent=2,
        )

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
        loaded = 0
        for f in self._path.glob("*.json"):
            try:
                entry = MemoryEntry.from_json(f.read_text(encoding="utf-8"))
                self._entries[entry.id] = entry
                if entry.metadata.embedding:
                    self._vectors[entry.id] = np.array(entry.metadata.embedding)
                    loaded += 1
            except Exception as e:
                log.debug(f"[vector_index] load error {f}: {e}")
        log.debug(f"[vector_index] loaded {len(self._entries)} entries ({loaded} с embeddings)")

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
                entry.metadata.relevance = min(
                    1.0, entry.metadata.relevance + RELEVANCE_BOOST_ON_USE
                )
                self._save(entry)

    def cosine_similarity(
        self,
        query_embedding: list[float],
        top_n: int = 10,
        min_score: float = COSINE_SIMILARITY_THRESHOLD,
    ) -> list[tuple[MemoryEntry, float]]:
        """
        Kuni-style: cosine similarity + confidence weighting.
        relatedness = (cosine_sim + 1) / 2 + confidence * confidence_factor
        """
        if not self._vectors:
            return []

        query_vec = np.array(query_embedding)
        results = []
        confidence_factor = 0.01  # как у Kuni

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
            final_score = normalized + conf * confidence_factor

            # Time decay on relevance
            entry = self._entries[entry_id]
            hours_since_use = _hours_since(entry.metadata.last_used)
            decay = math.exp(-hours_since_use / (RELEVANCE_HALF_LIFE_HOURS))
            # Relevance: новые записи имеют relevance=0, считаем как 1.0
            rel = entry.metadata.relevance if entry.metadata.relevance > 0 else 1.0
            # Множитель: 1.0 для свежих/использованных, 0.5 для очень старых
            final_score *= (decay * rel * 0.3 + 0.7)

            if final_score >= min_score:
                results.append((entry, final_score))

        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_n]

    def check_plagiarism(
        self, embedding: list[float], threshold: float = PLAGIARISM_THRESHOLD
    ) -> Optional[MemoryEntry]:
        """Перед записью проверяет нет ли почти идентичной записи."""
        if not PLAGIARISM_CHECK_ENABLED:
            return None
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

_emb_client: Optional[openai.OpenAI] = None
_emb_client_lock = threading.Lock()


def _get_emb_client() -> openai.OpenAI:
    global _emb_client
    if _emb_client is None:
        with _emb_client_lock:
            if _emb_client is None:
                _emb_client = openai.OpenAI(
                    api_key=EMBEDDING_API_KEY,
                    base_url=f"{EMBEDDING_BASE_URL.rstrip('/')}/v1/",
                    timeout=30.0,
                )
    return _emb_client


def generate_embedding(text: str) -> list[float]:
    client = _get_emb_client()
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=text)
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
        self._lightrag = None
        try:
            from services import lightrag_memory
            self._lightrag = lightrag_memory
        except Exception:
            pass

    def _load_pending(self):
        try:
            if self._pending_file.exists():
                self._pending = json.loads(
                    self._pending_file.read_text(encoding="utf-8")
                )
        except Exception:
            self._pending = []

    def _save_pending(self):
        self._pending_file.write_text(
            json.dumps(self._pending, ensure_ascii=False), encoding="utf-8"
        )

    # ---- INSERT ----

    def insert(
        self,
        text: str,
        mem_type: str = "observation",
        confidence: float = 0.0,
        source_event: str = "observation",
        entities: list[str] = None,
    ) -> Optional[str]:
        """
        Добавляет наблюдение в pending buffer.
        При flush → vector index + LightRAG graph.
        """
        if not text or not text.strip():
            return None

        entry_id = f"{self._gen_id_counter}"
        self._gen_id_counter += 1

        # Check plagiarism against vector index
        embedding = []
        if PLAGIARISM_CHECK_ENABLED:
            try:
                embedding = generate_embedding(text)
                existing = self._vector.check_plagiarism(embedding)
                if existing:
                    log.debug(
                        f"[hybrid_memory] plagiarism skip: similar to {existing.id}"
                    )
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

    def insert_emotion(
        self,
        emotion: str,
        trigger: str,
        intensity: float,
        related_entries: list[str] = None,
    ) -> Optional[str]:
        """Специальный insert для эмоций."""
        text = f"Эмоция: {emotion} (intensity={intensity:.2f}). Триггер: {trigger}"
        if related_entries:
            text += f". Связанные записи: {', '.join(related_entries)}"
        return self.insert(
            text,
            mem_type="emotion",
            source_event="emotion",
            confidence=intensity * 0.5,  # higher intensity → higher initial confidence
        )

    def insert_relationship_event(
        self, event: str, delta: int, new_level: int, emotion: str = ""
    ) -> Optional[str]:
        """Insert для событий отношений."""
        text = (
            f"Отношения: {event}. Delta: {delta:+d}. "
            f"Новый уровень: {new_level}/100"
        )
        if emotion:
            text += f". Эмоция: {emotion}"
        return self.insert(text, mem_type="relationship", source_event="relationship")

    # ---- QUERY ----

    def query(
        self, text: str, top_n: int = 10, use_graph: bool = True
    ) -> list[tuple[MemoryEntry, float]]:
        """
        Запрос: vector index (мгновенно) + опционально graph (cache).
        """
        # 1. Fast vector search
        results = []
        try:
            embedding = generate_embedding(text)
            results = self._vector.cosine_similarity(embedding, top_n=top_n)

            # Update usage
            for entry, _ in results:
                self._vector.update_usage(entry.id)

        except Exception as e:
            log.debug(f"[hybrid_memory] query vector error: {e}")

        # 2. Graph query (optional, cached)
        if use_graph and self._lightrag and self._lightrag.is_ready():
            try:
                graph_result = self._lightrag.query_situational("", text)
                if graph_result and not any(
                    r[0].id.startswith("graph:") for r in results
                ):
                    # Add graph result as synthetic entry
                    synthetic = MemoryEntry(
                        id=f"graph:{int(time.time())}",
                        text=graph_result,
                        metadata=MemoryMetadata(
                            confidence=0.5, mem_type="graph_summary"
                        ),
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

    def get_consolidation_candidates(
        self, max_entries: int = 50, recent_weight: float = 0.8
    ) -> list[MemoryEntry]:
        """
        Kuni-style: 80% новые + 20% случайные старые.
        """
        import random

        all_entries = self._vector.get_all()
        if not all_entries:
            return []

        # Sort by last_used (recent first)
        all_entries.sort(key=lambda e: e.metadata.last_used, reverse=True)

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

    # ---- STATS ----

    def get_stats(self) -> dict:
        """Возвращает статистику по памяти."""
        all_entries = self._vector.get_all()
        types = {}
        for entry in all_entries:
            t = entry.metadata.mem_type
            types[t] = types.get(t, 0) + 1

        return {
            "total_entries": len(all_entries),
            "pending_count": len(self._pending),
            "vector_count": self._vector.count,
            "by_type": types,
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hours_since(iso_str: str) -> float:
    if iso_str == "never":
        return 0.0  # Для новых записей decay = 1.0 (полный score)
    try:
        dt = datetime.fromisoformat(iso_str)
        return (datetime.now() - dt).total_seconds() / 3600
    except Exception:
        return 0.0  # Fallback: считаем что запись свежая


def _extract_cues(text: str, max_cues: int = 5) -> list[str]:
    """Простая экстракция retrieval cues из текста."""
    # Naive: take noun phrases (can be replaced with LLM extraction)
    words = re.findall(r"\b[а-яa-z]{4,}\b", text.lower())
    stopwords = {
        "этот", "такой", "который", "быть", "стать", "очень", "просто",
        "потом", "что", "как", "так", "себя", "свой", "своей", "своего",
        "своему", "юки", "саша",
    }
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
