"""
Basic Mod — базовый пример модуля для Юки.

Использует стандартные хуки:
- startup: при запуске
- hover: мышь наведена
- open: новое приложение
- music: новый трек
"""

def setup(api):

    @api.on("open", "steam")
    def on_steam(app):
        api.show_phrase("Стим? Ладно, играй.", "deadpan")
    
    @api.on("open", "code")
    def on_code(app):
        api.show_phrase("Работаешь? Молодец.", "pleased")
    
    @api.on("music", "radiohead")
    def on_radiohead(title, artist):
        api.show_phrase(f"О, {artist} — {title}.", "pleased")
    
    @api.on("music", "yoasobi")
    def on_yoasobi(title, artist):
        api.show_phrase(f"J-pop? Необычно.", "surprised")
