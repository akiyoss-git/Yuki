# 🔐 Настройка переменных окружения для Юки

## 📁 Файлы

| Файл | Назначение | Коммитить в git? |
|------|------------|------------------|
| `.env` | **Приватные ключи** (ваша конфигурация) | ❌ НЕТ |
| `.env.example` | Шаблон для других пользователей | ✅ ДА |

---

## 🚀 Быстрая настройка

### Вариант 1: Через файл .env (рекомендуется)

1. **Скопируйте шаблон:**
   ```bash
   copy .env.example .env
   ```

2. **Откройте `.env`** и заполните ключами:
   ```bash
   # LLM API (aitunnel.ru)
   LLM_API_KEY=sk-aitunnel-ваш_ключ
   LLM_BASE_URL=https://api.aitunnel.ru/v1/
   LLM_MODEL=gemini-3.1-flash-lite-preview
   
   # Telegram Bot
   TG_BOT_TOKEN=ваш_токен_бота
   
   # Weather
   WEATHER_CITY=Nizhny Novgorod
   ```

3. **Запустите Юки:**
   ```bash
   python mascot.py
   ```

---

### Вариант 2: Через системные переменные

#### Windows (PowerShell)

```powershell
$env:LLM_API_KEY="sk-aitunnel-ваш_ключ"
$env:TG_BOT_TOKEN="ваш_токен_бота"
python mascot.py
```

#### Linux/macOS

```bash
export LLM_API_KEY="sk-aitunnel-ваш_ключ"
export TG_BOT_TOKEN="ваш_токен_бота"
python mascot.py
```

---

## 🔒 Безопасность

### ✅ Что делать

- ✅ Используйте `.env` для приватных ключей
- ✅ Добавьте `.env` в `.gitignore` (уже сделано)
- ✅ Не передавайте `.env` другим людям

### ❌ Чего не делать

- ❌ Не коммитьте `.env` в git
- ❌ Не используйте `.env.example` для реальных ключей

---

## 📝 Получение ключей

### LLM API (aitunnel.ru)

1. Зарегистрируйтесь на https://aitunnel.ru
2. Создайте API ключ в личном кабинете
3. Скопируйте ключ в `.env.local`

### Telegram Bot

1. Откройте @BotFather в Telegram
2. Отправьте `/newbot`
3. Следуйте инструкциям
4. Скопируйте токен в `.env.local`

---

## 🛠️ Проверка настройки

```bash
python -c "from config import API_KEY, TG_BOT_TOKEN; print('OK' if API_KEY and TG_BOT_TOKEN else 'ERROR')"
```

**Ожидаемый вывод:**
```
OK
```

**Если ошибка:**
```
⚠️  Предупреждение: Не найдены переменные: LLM_API_KEY, TG_BOT_TOKEN
   Скопируйте .env.example в .env.local и заполните ключами
   Или установите системные переменные окружения
```

---

## 📊 Структура файлов

```
my-personal-alt-girl/
├── .env                 # 🔒 Приватные ключи (НЕ КОММИТИТЬ)
├── .env.example         # 📝 Шаблон для других (можно коммитить)
├── .gitignore           # Исключает .env из git
└── config.py            # Загружает переменные
```

---

## 🔗 Ссылки

- [python-dotenv документация](https://pypi.org/project/python-dotenv/)
- [12 Factor App: Config](https://12factor.net/config)
- [aitunnel.ru](https://aitunnel.ru)
- [Telegram Bot API](https://core.telegram.org/bots/api)

---

*Теги: #безопасность #конфигурация #env #ключи*
