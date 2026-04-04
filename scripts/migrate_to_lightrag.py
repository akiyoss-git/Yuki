"""
Миграция памяти Юки из markdown файлов в LightRAG.

Запуск:
    # Стандартно (из yuki.conf):
    python scripts/migrate_to_lightrag.py

    # LLM через LM Studio, эмбеддинги через Ollama:
    python scripts/migrate_to_lightrag.py \\
        --model openai/gpt-oss-20b \\
        --base-url http://localhost:1234 \\
        --api-key lm-studio

    # Полностью кастомно:
    python scripts/migrate_to_lightrag.py \\
        --model openai/gpt-oss-20b \\
        --base-url http://localhost:1234 \\
        --api-key lm-studio \\
        --emb-base-url http://localhost:1234 \\
        --emb-model nomic-embed-text \\
        --clean
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

from config import (
    MEMORY_DIR,
    LIGHTRAG_DIR, LIGHTRAG_LLM_MODEL, LIGHTRAG_LLM_BASE_URL,
    LIGHTRAG_LLM_API_KEY, LIGHTRAG_EMBEDDING_MODEL,
    LIGHTRAG_EMBEDDING_DIM, LIGHTRAG_EMBEDDING_BASE_URL,
    LIGHTRAG_EMBEDDING_API_KEY,
)
from services import lightrag_memory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", default=None,
                        help="LLM модель (напр. openai/gpt-oss-20b)")
    parser.add_argument("--base-url", default=None,
                        help="LLM base URL (напр. http://localhost:1234)")
    parser.add_argument("--api-key", default=None,
                        help="LLM API key (напр. lm-studio)")
    parser.add_argument("--emb-model", default=None,
                        help="Embedding модель (переопределяет yuki.conf)")
    parser.add_argument("--emb-base-url", default=None,
                        help="Embedding base URL (переопределяет yuki.conf)")
    parser.add_argument("--emb-api-key", default=None,
                        help="Embedding API key")
    parser.add_argument("--clean", action="store_true",
                        help="Очистить граф перед миграцией")
    args = parser.parse_args()

    llm_model    = args.model       or LIGHTRAG_LLM_MODEL
    llm_base_url = args.base_url    or LIGHTRAG_LLM_BASE_URL
    llm_api_key  = args.api_key     or LIGHTRAG_LLM_API_KEY
    emb_model    = args.emb_model   or LIGHTRAG_EMBEDDING_MODEL
    emb_base_url = args.emb_base_url or LIGHTRAG_EMBEDDING_BASE_URL
    emb_api_key  = args.emb_api_key  or LIGHTRAG_EMBEDDING_API_KEY

    print("=== Миграция памяти Юки в LightRAG ===\n")
    print(f"Vault:     {MEMORY_DIR}")
    print(f"LightRAG:  {LIGHTRAG_DIR}")
    print(f"LLM:       {llm_model} @ {llm_base_url}")
    print(f"Embedding: {emb_model} @ {emb_base_url}")
    print()

    if args.clean:
        import shutil
        p = Path(LIGHTRAG_DIR)
        if p.exists():
            shutil.rmtree(p)
            print(f"Очищено: {LIGHTRAG_DIR}\n")

    print("[1/3] Инициализация LightRAG...")
    ok = lightrag_memory.init(
        working_dir=LIGHTRAG_DIR,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        embedding_model=emb_model,
        embedding_dim=LIGHTRAG_EMBEDDING_DIM,
        embedding_base_url=emb_base_url,
        embedding_api_key=emb_api_key,
    )
    if not ok:
        print("ОШИБКА: не удалось инициализировать LightRAG")
        sys.exit(1)
    print("OK\n")

    print("[2/3] Миграция markdown файлов...")
    stats = lightrag_memory.migrate_vault(str(MEMORY_DIR))
    print(f"  Импортировано: {stats['imported']}")
    print(f"  Ошибок:        {stats['failed']}")
    print(f"  Пропущено:     {stats['skipped']}")
    print()

    print("[3/3] Финализация...")
    lightrag_memory.finalize()
    print("OK\n")

    print("=== Миграция завершена ===")


if __name__ == "__main__":
    main()
