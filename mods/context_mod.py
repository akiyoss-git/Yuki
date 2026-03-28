"""
Context Mod — пример работы с контекстом.

Показывает как:
- Использовать контекст для хранения данных
- Делиться данными между модулями
- Использовать module_context для изоляции
"""


def setup(api):
    # -- Глобальный контекст ---------------------------------------------------
    
    @api.on("startup")
    def on_startup():
        # Устанавливаем начальные значения
        api.set_context("counter", 0)
        api.set_context("greeting_count", 0)
        api.set_context("last_phrase", "")
    
    # -- Модульный контекст ----------------------------------------------------

    with api.module_context("context_mod") as ctx:
        ctx.set_data("mod_counter", 0)
        ctx.set_data("mod_data", {"key": "value"})

        @ctx.on_cleanup
        def on_cleanup():
            # Сохраняем данные перед выгрузкой
            mod_counter = ctx.get_data("mod_counter", 0)
            api.set_context("context_mod_final_counter", mod_counter)
            # api.show_phrase(f"Контекст сохранён: {mod_counter}", "deadpan")
    
    # -- Пример обмена данными между модулями ----------------------------------
    
    @api.on("tg_message")
    def on_tg_message(text: str):
        # Сохраняем последнее сообщение
        api.set_context("last_tg_message", text)

        # Увеличиваем счётчик сообщений
        msg_count = api.get_context("tg_message_count", 0)
        msg_count += 1
        api.set_context("tg_message_count", msg_count)
    
    # -- Действие для получения статистики -------------------------------------
    
    @api.register_action("get_context_stats")
    def get_context_stats():
        """
        Возвращает статистику контекста.
        
        Вызов: api.call_action("get_context_stats")
        """
        ctx = api.ymp_context_dict()
        return {
            "keys": list(ctx.keys()),
            "count": len(ctx),
        }
