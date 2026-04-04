# Документация Юки

**Последнее обновление:** 04.04.2026

---

## Основная документация

| Файл | Описание |
|------|----------|
| [YMP_PROTOCOL.md](YMP_PROTOCOL.md) | Yuki Mod Protocol — создание модов, API хуков |
| [YUKI_MODULAR_ARCHITECTURE.md](YUKI_MODULAR_ARCHITECTURE.md) | Архитектура проекта |
| [ENV_SETUP.md](ENV_SETUP.md) | Настройка yuki.conf, ключи API, LightRAG |
| [DEPENDENCIES.md](DEPENDENCIES.md) | Зависимости проекта |
| [HOTSWAP_MODULES.md](HOTSWAP_MODULES.md) | Hot Swap — перезагрузка модов без рестарта |
| [PLUGPLAY.md](PLUGPLAY.md) | Plug & Play — авто-реакция на новые моды |

---

## Дополнительно

| Файл | Описание |
|------|----------|
| [IDEAS_EXPANDED.md](IDEAS_EXPANDED.md) | Идеи с оценкой |
| [SESSION_SUMMARY.md](SESSION_SUMMARY.md) | Итоги сессий разработки |
| [MODS_DEPENDENCIES.md](MODS_DEPENDENCIES.md) | Зависимости отдельных модов |

---

## Структура памяти

Память Юки хранится на двух уровнях:

```
memory/Yuki/
└── lightrag/               # LightRAG граф знаний (в .gitignore)
    ├── graph_chunk_entity_relation.graphml
    ├── kv_store_*.json
    └── vdb_*.json
```

Оперативные данные (relationship, mood, напоминания) хранятся в JSON-файлах через `services/obsidian.py`.

---

## Быстрый старт

```bash
# Установить зависимости
pip install -r requirements.txt

# Настроить конфиг
copy yuki.conf.example yuki.conf
# Заполнить yuki.conf

# Запустить
python app.py
```

---

## Ссылки

- [../README.md](../README.md) — корневой README
- [../yuki.conf.example](../yuki.conf.example) — пример конфигурации
- [../config.py](../config.py) — загрузка конфигурации
