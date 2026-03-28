"""
Webhook Mod — пример webhook сервера для Юки.

Создаёт HTTP endpoint на порту 8765.

Использование:
    curl -X POST http://localhost:8765/notify \
         -H "Content-Type: application/json" \
         -d '{"message": "Привет!", "priority": "high"}'

Хуки:
    webhook_request(method, path, body)
"""

from core.ymp_sources import WebhookSource


def setup(api):
    # Создаём webhook на порту 8765
    webhook = WebhookSource(port=8765)
    api.create_source("webhook", webhook)
    
    @api.on("webhook_request")
    def on_request(method, path, body):
        """Обрабатывает все webhook запросы."""
        api.show_phrase(f"{method} {path}", "deadpan")
        
        if path == "/notify":
            message = body.get("message", "Без сообщения")
            priority = body.get("priority", "normal")
            
            if priority == "high":
                api.show_phrase(f"Срочно: {message}", "annoyed")
            else:
                api.show_phrase(message, "pleased")
        
        elif path == "/tts":
            # Текст для озвучки
            text = body.get("text", "")
            if text:
                api.send_message(text)
        
        elif path == "/emotion":
            # Смена эмоции
            emotion = body.get("emotion", "neutral")
            api.set_emotion(emotion)
