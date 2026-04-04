# Настройка окружения

---

## Конфигурационный файл

Юки читает конфиг из `yuki.conf` (TOML). Шаблон: `yuki.conf.example`.

```bash
copy yuki.conf.example yuki.conf
```

Файл `yuki.conf` в `.gitignore` — не коммитится.

---

## Секции конфига

### [api] — LLM и Telegram

```toml
[api]
llm_key = "sk-..."              # API ключ (aitunnel, OpenAI и др.)
llm_base_url = "https://api.aitunnel.ru/v1/"
llm_model = "gemini-3.1-flash-lite-preview"

tg_token = ""                   # Токен бота (@BotFather)
tg_chat_id = 0                  # Твой chat_id (@userinfobot)
```

### [tts] — синтез речи

```toml
[tts]
engine = "pyttsx3"              # "pyttsx3" или "server"
rate = 175
volume = 0.9
```

### [stt] — распознавание речи

```toml
[stt]
engine = "gemini"               # используется Gemini API
```

### [memory] — память

```toml
[memory]
backend = "lightrag"            # "files", "obsidian" или "lightrag"
obsidian_vault = ""             # путь к vault (только для backend = obsidian)

# LightRAG — модели через Ollama
lightrag_model = "qwen3:8b"             # для извлечения сущностей (insert)
lightrag_query_model = "qwen2.5:1.5b"  # для синтеза (query)
lightrag_base_url = "http://localhost:11434"
lightrag_api_key = "ollama"

# Эмбеддинги
embedding_model = "nomic-embed-text"
embedding_dim = 768
embedding_base_url = "http://localhost:11434"
embedding_api_key = "ollama"
```

### [app]

```toml
[app]
language = "ru"
```

---

## LightRAG — настройка

LightRAG использует Ollama для локальных моделей.

### 1. Установить Ollama

Скачать: https://ollama.com

### 2. Скачать модели

```bash
ollama pull qwen3:8b
ollama pull qwen2.5:1.5b
ollama pull nomic-embed-text
```

### 3. Проверить что Ollama запущена

```bash
ollama list
```

### 4. Настроить yuki.conf

```toml
[memory]
backend = lightrag
lightrag_model = qwen3:8b
lightrag_query_model = qwen2.5:1.5b
lightrag_base_url = http://localhost:11434
lightrag_api_key = ollama
embedding_model = nomic-embed-text
embedding_dim = 768
embedding_base_url = http://localhost:11434
embedding_api_key = ollama
```

### 5. Миграция из Obsidian (если нужно)

```bash
python scripts/migrate_to_lightrag.py
```

---

## Telegram бот

1. Открыть @BotFather → `/newbot`
2. Скопировать токен в `tg_token`
3. Узнать свой chat_id через @userinfobot → в `tg_chat_id`

---

## Яндекс Умный дом

Токен хранится в `mods/.yandex_smart_home.json` (в .gitignore).

```bash
# PowerShell скрипт для получения токена
.\mods\get_yandex_token.ps1
```

---

## LLM API ключ

Поддерживаются любые OpenAI-совместимые провайдеры:

| Провайдер | base_url |
|-----------|----------|
| aitunnel.ru | `https://api.aitunnel.ru/v1/` |
| OpenAI | `https://api.openai.com/v1/` |
| OpenRouter | `https://openrouter.ai/api/v1/` |

---

## Проверка настройки

```bash
python -c "from config import LLM_KEY, TG_TOKEN; print('OK')"
```

---

## Ссылки

- [DEPENDENCIES.md](DEPENDENCIES.md) — что установить
- [YUKI_MODULAR_ARCHITECTURE.md](YUKI_MODULAR_ARCHITECTURE.md) — архитектура
