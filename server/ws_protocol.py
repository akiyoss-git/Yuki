"""
WebSocket protocol types для Yuki backend ↔ frontend.

Backend → Frontend: события (фразы, эмоции, таймер, меню и т.д.)
Frontend → Backend: действия пользователя (тач, клик, диалог, меню)

Все сообщения — JSON-объекты с полем "type".
"""
from __future__ import annotations

# ── Backend → Frontend ────────────────────────────────────────────────────────

# { type: "show_phrase", text: str, emotion: str, shy: str }
MSG_SHOW_PHRASE = "show_phrase"

# { type: "show_phrase2", text2: str, emotion2: str }
MSG_SHOW_PHRASE2 = "show_phrase2"

# { type: "bubble_hide" }
MSG_BUBBLE_HIDE = "bubble_hide"

# { type: "set_emotion", emotion: str, shy: str }
MSG_SET_EMOTION = "set_emotion"

# { type: "timer_update", text: str, visible: bool }
MSG_TIMER_UPDATE = "timer_update"

# { type: "sleep_mode", sleeping: bool }
MSG_SLEEP_MODE = "sleep_mode"

# { type: "mic_state", recording: bool }
MSG_MIC_STATE = "mic_state"

# { type: "state_sync", away: bool, sleeping: bool, pomo_running: bool,
#                        pomo_phase: str, pomo_remaining: int,
#                        emotion: str, shy: str }
MSG_STATE_SYNC = "state_sync"

# { type: "touch_zones", zones: [{ id: int, y_start: int, y_end: int }] }
MSG_TOUCH_ZONES = "touch_zones"

# { type: "menu_items",
#   items: [{ label: str, action_id: str } | { type: "separator" }] }
MSG_MENU_ITEMS = "menu_items"

# { type: "pong" }
MSG_PONG = "pong"

# ── Frontend → Backend ────────────────────────────────────────────────────────

# { type: "touch", zone: "head" | "face" | "shoulders" | "chest" | "mod:N" }
MSG_TOUCH = "touch"

# { type: "click" }
MSG_CLICK = "click"

# { type: "right_click" }
MSG_RIGHT_CLICK = "right_click"

# { type: "hover_enter" }
MSG_HOVER_ENTER = "hover_enter"

# { type: "hover_leave" }
MSG_HOVER_LEAVE = "hover_leave"

# { type: "mouse_motion", y: int }
MSG_MOUSE_MOTION = "mouse_motion"

# { type: "dialogue_submit", text: str }
MSG_DIALOGUE_SUBMIT = "dialogue_submit"

# { type: "dialogue_cancel" }
MSG_DIALOGUE_CANCEL = "dialogue_cancel"

# { type: "menu_action", action_id: str }
MSG_MENU_ACTION = "menu_action"

# { type: "ping" }
MSG_PING = "ping"

# ── Audio streaming (Backend → Frontend) ─────────────────────────────────────

# { type: "speak_start", speak_id: str, emotion: str, shy: str,
#   text: str, sample_rate: int }
# Далее идут бинарные фреймы (float32 PCM), затем speak_end
MSG_SPEAK_START = "speak_start"

# { type: "speak_end", speak_id: str }
MSG_SPEAK_END = "speak_end"

# { type: "speak_cancel" } — прервать текущее воспроизведение
MSG_SPEAK_CANCEL = "speak_cancel"

# ── Audio / context (Frontend → Backend) ─────────────────────────────────────

# { type: "audio_ptt", wav_b64: str, duration_sec: float }
# WAV 16kHz mono int16, base64-encoded
MSG_AUDIO_PTT = "audio_ptt"

# { type: "context_update", title: str, exe: str, minutes: int }
# Frontend шлёт каждые 10 сек
MSG_CONTEXT_UPDATE = "context_update"

# ── Presence / summon ─────────────────────────────────────────────────────────

# { type: "summon" }
# Frontend → Backend: "хочу стать активным рендерером".
# Backend отвечает summoned этому клиенту и dismissed всем остальным.
MSG_SUMMON = "summon"

# { type: "summoned" }
# Backend → Frontend: ты теперь активный рендерер.
MSG_SUMMONED = "summoned"

# { type: "dismissed" }
# Backend → Frontend: тебя вытеснил другой клиент. Уйди в standby.
MSG_DISMISSED = "dismissed"
