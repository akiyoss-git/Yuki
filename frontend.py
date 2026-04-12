"""
frontend.py — запускает только Tkinter-фронтенд Юки.
Подключается к запущенному backend'у по WebSocket.

Использование:
    python frontend.py                          # localhost:7532
    python frontend.py ws://192.168.1.5:7532/ws # удалённый backend
"""
import sys
from client.frontend_app import run_frontend

if __name__ == "__main__":
    url = sys.argv[1] if len(sys.argv) > 1 else "ws://localhost:7532/ws"
    run_frontend(ws_url=url)
