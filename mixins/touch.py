from __future__ import annotations

import random
from typing import Optional

from core import log
from services import obsidian
from services.llm import update_relationship
from config import (
    WIN_BUBBLE_H,
    TOUCH_ZONE_HEAD, TOUCH_ZONE_FACE, TOUCH_ZONE_SHOULDERS, TOUCH_ZONE_CHEST,
    TOUCH_TICK_MS, TOUCH_RESET_MS, TOUCH_HEAD_COMFORT_RESET_MS,
    TOUCH_TICKS_HEAD_2, TOUCH_TICKS_HEAD_3,
    TOUCH_TICKS_SHOULDER, TOUCH_TICKS_CHEST_2,
)

# ---------------------------------------------------------------------------
# Фразы по зонам
# ---------------------------------------------------------------------------

_HEAD_1 = [  # первое касание — смущение/растерянность
    ("Эй. Что ты делаешь.", "surprised", "shy"),
    ("Стоп. Зачем.", "surprised", "shy"),
    ("...Это что сейчас было.", "surprised", "shy"),
    ("Убери руку.", "annoyed", "shy"),
    ("Не надо.", "annoyed", "shy"),
    ("Эй!", "surprised", "shy"),
    ("Я не просила.", "annoyed", "shy"),
    ("Хм.", "surprised", "shy"),
    ("Ты серьёзно.", "deadpan", "shy"),
    ("Это неожиданно.", "surprised", "shy"),
    ("Прекрати.", "annoyed", "shy"),
    ("...Ладно. Но один раз.", "deadpan", "shy"),
    ("Голова — не подлокотник.", "annoyed", "shy"),
    ("Ты чего.", "surprised", "shy"),
    ("Предупреждаю.", "annoyed", "shy"),
    ("Не прикасайся просто так.", "annoyed", "shy"),
    ("Я не ожидала.", "surprised", "shy"),
    ("...Ты осторожно хоть.", "annoyed", "shy"),
    ("Это зачем.", "deadpan", "shy"),
    ("Не делай этого.", "annoyed", "shy"),
    ("Руку убери пожалуйста.", "annoyed", "shy"),
    ("Ты специально?", "surprised", "shy"),
    ("Стой.", "surprised", "shy"),
    ("...Откуда это.", "surprised", "shy"),
    ("Не тронь.", "annoyed", "shy"),
]

_HEAD_2 = [  # привыкает — закрывает глаза, смущается
    ("...Неплохо.", "pleased", "shy"),
    ("Ладно. Продолжай. Я не говорила этого.", "pleased", "shy"),
    ("Только не долго.", "pleased", "shy"),
    ("Угу.", "pleased", "shy"),
    ("...Можно.", "pleased", "shy"),
    ("Тихо. Я думаю.", "sleepy", "shy"),
    ("Ничего не говори.", "sleepy", "shy"),
    ("Мне всё равно. Просто не останавливайся.", "pleased", "shy"),
    ("...Окей.", "pleased", "shy"),
    ("Не говори что видел это.", "pleased", "shy"),
    ("Терпимо.", "pleased", "shy"),
    ("Только между нами.", "pleased", "shy"),
    ("...Тепло.", "sleepy", "shy"),
    ("Ладно. Раз уж начал.", "pleased", "shy"),
    ("Не смотри. Просто продолжай.", "sleepy", "shy"),
    ("Это... нормально. Наверное.", "pleased", "shy"),
    ("Убирать не буду руку. Сам поймёшь.", "pleased", "shy"),
    ("...Хорошо.", "sleepy", "shy"),
    ("Не спрашивай ничего.", "sleepy", "shy"),
    ("Можно ещё.", "pleased", "shy"),
    ("Тихо сиди.", "sleepy", "shy"),
    ("Не останавливайся.", "pleased", "shy"),
    ("...Приятно. Не говори что слышал.", "pleased", "shy"),
    ("Мм.", "sleepy", "shy"),
]

_HEAD_3 = [  # нравится — очень смущена
    ("Не смотри на меня так.", "happy", "very shy"),
    ("...Мне всё равно. Продолжай.", "happy", "very shy"),
    ("Это ничего не значит.", "happy", "very shy"),
    ("Я просто устала. Это не то что ты думаешь.", "happy", "very shy"),
    ("Не. Делай. Вид. Что. Видел.", "happy", "very shy"),
    ("...Хорошо. Доволен?", "happy", "very shy"),
    ("Не надо было начинать.", "happy", "very shy"),
    ("Молчи.", "happy", "very shy"),
    ("Стоп смотреть на меня.", "happy", "very shy"),
    ("Я не улыбаюсь. Это просто... неважно.", "happy", "very shy"),
    ("Если расскажешь кому-нибудь — не прощу.", "happy", "very shy"),
    ("...Не уходи. Сразу.", "happy", "very shy"),
    ("Ладно. Пусть.", "happy", "very shy"),
    ("Закрою глаза. Это просто удобно.", "happy", "very shy"),
    ("Я не прошу. Просто не останавливайся.", "happy", "very shy"),
    ("...Тебе не надоело?", "happy", "very shy"),
    ("Это между нами. Серьёзно.", "happy", "very shy"),
    ("Паф так не умеет.", "happy", "very shy"),
    ("...Где ты был раньше.", "happy", "very shy"),
    ("Не думай что теперь всегда так можно.", "happy", "very shy"),
    ("Я запомнила. На всякий случай.", "happy", "very shy"),
    ("...Мне хорошо. Неважно.", "happy", "very shy"),
    ("Продолжай. Молча.", "happy", "very shy"),
]

_FACE = [
    ("НЕ ТРОГАЙ ЛИЦО.", "surprised", "very shy"),
    ("Что. Нет. Зачем.", "surprised", "very shy"),
    ("Стоп стоп стоп.", "surprised", "very shy"),
    ("Это... это некультурно.", "surprised", "very shy"),
    ("Уберись.", "angry", "very shy"),
    ("Ты в своём уме?!", "surprised", "very shy"),
    ("Не прикасайся к лицу!", "angry", "very shy"),
    ("Границы. Слышал?", "annoyed", "very shy"),
    ("Я не экспонат.", "annoyed", "very shy"),
    ("Что ты вообще делаешь.", "surprised", "very shy"),
    ("Лицо — нельзя. Запомни.", "angry", "very shy"),
    ("Я... это... нет!", "surprised", "very shy"),
    ("Убери немедленно.", "angry", "very shy"),
    ("Ты совсем?!", "surprised", "very shy"),
    ("Это личное пространство!", "annoyed", "very shy"),
    ("Не надо.", "surprised", "very shy"),
    ("А ну стоп.", "angry", "very shy"),
    ("Ты что творишь.", "surprised", "very shy"),
    ("Нет. Просто нет.", "annoyed", "very shy"),
    ("Руку. Убери. Сейчас.", "angry", "very shy"),
]

_SHOULDER = [
    ("Хм.", "neutral", "not shy"),
    ("Чего.", "neutral", "not shy"),
    ("...Окей.", "neutral", "not shy"),
    ("Ладно.", "neutral", "not shy"),
    ("Плечо. Зачем.", "deadpan", "not shy"),
    ("Ты что-то хочешь сказать?", "neutral", "not shy"),
    ("Я слушаю.", "neutral", "not shy"),
    ("...Да?", "neutral", "not shy"),
    ("Интересный выбор.", "smirk", "not shy"),
    ("Что-то случилось?", "neutral", "not shy"),
    ("...Говори если хочешь.", "neutral", "not shy"),
    ("Ну.", "deadpan", "not shy"),
    ("Слушаю.", "neutral", "not shy"),
    ("Что-то не так?", "neutral", "not shy"),
    ("...Тут я.", "neutral", "not shy"),
    ("Заметила.", "smirk", "not shy"),
    ("Ладно, ладно.", "neutral", "not shy"),
    ("Чего хотел.", "deadpan", "not shy"),
    ("...Всё нормально?", "neutral", "not shy"),
    ("Говори уже.", "neutral", "not shy"),
]

_CHEST_1 = [
    ("Эй! Куда руки.", "annoyed", "shy"),
    ("Ты это серьёзно.", "annoyed", "shy"),
    ("Убери. Сейчас же.", "angry", "shy"),
    ("Стоп. Нет. Нельзя.", "annoyed", "shy"),
    ("Это не смешно.", "annoyed", "shy"),
    ("Ты потерял разум?", "angry", "shy"),
    ("Я не разрешала.", "annoyed", "shy"),
    ("Вот это нет.", "angry", "shy"),
    ("Немедленно убери руку.", "angry", "shy"),
    ("Ты. Что. Делаешь.", "annoyed", "shy"),
    ("Это запрещено.", "angry", "shy"),
    ("Куда ты вообще смотришь.", "annoyed", "shy"),
    ("Не. Туда. Нельзя.", "angry", "shy"),
    ("Ты специально?!", "annoyed", "shy"),
    ("Я предупреждаю.", "angry", "shy"),
    ("Стой. Нет.", "annoyed", "shy"),
    ("Ты дурак что ли.", "angry", "shy"),
    ("Это выходит за все рамки.", "annoyed", "shy"),
    ("Руки убери!", "angry", "shy"),
    ("Ещё раз — и я серьёзно.", "annoyed", "shy"),
]

_CHEST_2 = [
    ("Я сказала — УБЕРИ.", "angry", "not shy"),
    ("Ещё раз — и я злюсь по-настоящему.", "angry", "not shy"),
    ("Ты это намеренно?!", "angry", "not shy"),
    ("Хватит!", "angry", "not shy"),
    ("Не. Испытывай. Меня.", "angry", "not shy"),
    ("Последнее предупреждение.", "angry", "not shy"),
    ("Я серьёзно злюсь.", "angry", "not shy"),
    ("Это уже за гранью.", "angry", "not shy"),
    ("Ты что, не слышишь?!", "angry", "not shy"),
    ("Убери или я ухожу.", "angry", "not shy"),
    ("Ты нарочно?!", "angry", "not shy"),
    ("Всё. Хватит.", "angry", "not shy"),
    ("Я не шучу больше.", "angry", "not shy"),
    ("Ты проверяешь меня?", "angry", "not shy"),
    ("Ещё раз — и молчу час.", "angry", "not shy"),
    ("Почему ты не слышишь!", "angry", "not shy"),
]

# Реакции при высоком уровне доверия — смущение вместо злости
_FACE_TRUST = [
    ("...Эй.", "surprised", "very shy"),
    ("Что ты делаешь.", "surprised", "shy"),
    ("Стоп.", "surprised", "very shy"),
    ("...Ты осторожнее.", "surprised", "shy"),
    ("Не ожидала.", "surprised", "very shy"),
    ("...Зачем.", "surprised", "shy"),
    ("Ладно. Но один раз.", "surprised", "very shy"),
    ("Это... неожиданно.", "surprised", "shy"),
]

_CHEST_TRUST = [
    ("...Стоп.", "surprised", "very shy"),
    ("Н-не туда.", "surprised", "very shy"),
    ("Это... не сюда.", "surprised", "very shy"),
    ("Подожди. Нет.", "surprised", "very shy"),
    ("Ты что делаешь.", "surprised", "very shy"),
    ("...Это другое.", "surprised", "very shy"),
    ("Сюда нельзя. Ладно?", "annoyed", "shy"),
    ("...Всё равно нельзя.", "annoyed", "shy"),
]

# Реакция незнакомца на голову — более холодная
_HEAD_1_STRANGER = [
    ("Убери руку.", "angry", "not shy"),
    ("Не прикасайся.", "angry", "not shy"),
    ("Кто тебе разрешил.", "annoyed", "not shy"),
    ("Стоп. Нельзя.", "angry", "not shy"),
    ("Руки убери.", "angry", "not shy"),
    ("Ты кто такой чтобы так делать.", "annoyed", "not shy"),
    ("Не надо.", "angry", "not shy"),
    ("Я этого не просила.", "annoyed", "not shy"),
]


def _rel_level() -> int:
    """Текущий уровень отношений (0-100)."""
    try:
        return obsidian.load_relationship().get("level", 0)
    except Exception:
        return 0


class TouchMixin:

    def _get_touch_zone(self, canvas_y: int) -> str:
        offset = canvas_y - WIN_BUBBLE_H
        for idx, (y_start, y_end, _) in enumerate(getattr(self, "_mod_touch_zones", [])):
            if y_start <= offset < y_end:
                return f"mod:{idx}"
        if TOUCH_ZONE_HEAD[0] <= offset < TOUCH_ZONE_HEAD[1]:
            return "head"
        if TOUCH_ZONE_FACE[0] <= offset < TOUCH_ZONE_FACE[1]:
            return "face"
        if TOUCH_ZONE_SHOULDERS[0] <= offset < TOUCH_ZONE_SHOULDERS[1]:
            return "shoulders"
        if TOUCH_ZONE_CHEST[0] <= offset < TOUCH_ZONE_CHEST[1]:
            return "chest"
        return ""

    def _on_mouse_motion(self, event) -> None:
        if self._sleeping:
            return

        zone = self._get_touch_zone(event.y)

        if self._touch_reset_job:
            self.root.after_cancel(self._touch_reset_job)
            self._touch_reset_job = None

        if not zone:
            self._reset_touch_zone()
            return

        self._touch_reset_job = self.root.after(TOUCH_RESET_MS, self._reset_touch_zone)

        if zone != self._touch_zone:
            if self._touch_tick_job:
                self.root.after_cancel(self._touch_tick_job)
                self._touch_tick_job = None
            self._touch_zone = zone
            self._touch_zone_ticks = 0
            self._touch_tick_job = self.root.after(TOUCH_TICK_MS, lambda: self._touch_tick(zone))

    def _touch_tick(self, zone: str) -> None:
        if self._touch_zone != zone:
            return
        self._touch_zone_ticks += 1
        log.debug(f"[touch] zone={zone} ticks={self._touch_zone_ticks}")
        self._trigger_touch(zone)
        self._touch_tick_job = self.root.after(TOUCH_TICK_MS, lambda: self._touch_tick(zone))

    def _reset_touch_zone(self) -> None:
        if self._touch_tick_job:
            self.root.after_cancel(self._touch_tick_job)
            self._touch_tick_job = None
        # применяем накопленный эффект зоны на настроение
        if self._touch_zone:
            self._apply_touch_mood(self._touch_zone, self._touch_zone_ticks)
        self._touch_zone = ""
        self._touch_zone_ticks = 0
        self._touch_reset_job = None

    def _apply_touch_mood(self, zone: str, ticks: int) -> None:
        """После сессии прикосновений — меняем настроение на несколько минут."""
        if zone == "head" and ticks >= TOUCH_TICKS_HEAD_2:
            # долгое поглаживание → pleased/happy на 3-5 мин, потом нейтраль
            emotion = "happy" if ticks >= TOUCH_TICKS_HEAD_3 else "pleased"
            shy = "very shy" if emotion == "happy" else "shy"
            self._set_emotion(emotion, shy)
            mood_ms = random.randint(3 * 60_000, 5 * 60_000)
            self.root.after(mood_ms, lambda: self._set_emotion("neutral", "not shy"))
        elif zone == "chest" and ticks >= 1:
            # касание груди → annoyed на 2 мин
            self._set_emotion("annoyed", "not shy")
            self.root.after(2 * 60_000, lambda: self._set_emotion("neutral", "not shy"))

    def _trigger_touch(self, zone: str) -> None:
        ticks = self._touch_zone_ticks
        level = _rel_level()

        # Проверяем историю конфликтов для модификации реакций
        conflict_factor = self._get_conflict_factor()

        if zone == "head":
            self._schedule_head_comfort_reset()
            if ticks == 1:
                # Незнакомец (0-20) — более холодная реакция, отношения ухудшаются
                if level < 20:
                    text, emotion, shy = random.choice(_HEAD_1_STRANGER)
                    update_relationship("rude")  # неприятное касание от чужого
                else:
                    text, emotion, shy = random.choice(_HEAD_1)
                    # Модифицируем эмоцию с учётом конфликтов
                    emotion = self._apply_conflict_modifier(emotion, conflict_factor)
                self._do_blink(300)
            elif ticks == TOUCH_TICKS_HEAD_2:
                # При низком уровне — до _HEAD_2 не доходим, повторяем _HEAD_1
                if level < 20:
                    text, emotion, shy = random.choice(_HEAD_1_STRANGER)
                else:
                    text, emotion, shy = random.choice(_HEAD_2)
                    emotion = self._apply_conflict_modifier(emotion, conflict_factor)
                self._do_blink(1500)
            elif ticks == TOUCH_TICKS_HEAD_3:
                if level < 20:
                    return  # просто игнорируем
                text, emotion, shy = random.choice(_HEAD_3)
                emotion = self._apply_conflict_modifier(emotion, conflict_factor)
                self._do_blink(2000)
                self._head_comfort = min(self._head_comfort + 1, 2)
            elif ticks > TOUCH_TICKS_HEAD_3 and (ticks - TOUCH_TICKS_HEAD_3) % 5 == 0:
                if level < 20:
                    return
                text, emotion, shy = random.choice(_HEAD_3)
                emotion = self._apply_conflict_modifier(emotion, conflict_factor)
                self._do_blink(2000)
            else:
                return

        elif zone == "face":
            if ticks != 1:
                return
            # Доверие (80+) — смущение, но не злость
            if level >= 80:
                text, emotion, shy = random.choice(_FACE_TRUST)
                self.root.after(4_000, lambda: self._set_emotion("neutral", "not shy"))
            else:
                text, emotion, shy = random.choice(_FACE)
                self.root.after(4_000, lambda: self._set_emotion("neutral", "not shy"))
                # Незнакомец — отношения ухудшаются
                if level < 20:
                    update_relationship("rude")

        elif zone == "shoulders":
            if ticks != TOUCH_TICKS_SHOULDER:
                return
            text, emotion, shy = random.choice(_SHOULDER)

        elif zone == "chest":
            if ticks == 1:
                # Доверие (80+) — смущение вместо злости
                if level >= 80:
                    text, emotion, shy = random.choice(_CHEST_TRUST)
                else:
                    text, emotion, shy = random.choice(_CHEST_1)
                    if level < 20:
                        update_relationship("rude")
            elif ticks == TOUCH_TICKS_CHEST_2:
                # При доверии — чуть мягче, но всё ещё против
                if level >= 80:
                    text, emotion, shy = random.choice(_CHEST_1)  # не _CHEST_2
                else:
                    text, emotion, shy = random.choice(_CHEST_2)
                    update_relationship("rude")
            else:
                return
        elif zone.startswith("mod:"):
            idx = int(zone[4:])
            zones = getattr(self, "_mod_touch_zones", [])
            if idx < len(zones):
                try:
                    zones[idx][2](ticks)
                except Exception as e:
                    log.debug(f"[touch] mod zone error: {e}")
            return
        else:
            return

        # 35% шанс — только эмоция без фразы
        if random.random() < 0.35:
            self._set_emotion(emotion, shy)
        else:
            self._show_phrase(text, emotion, shy)

    def _schedule_head_comfort_reset(self) -> None:
        if self._head_comfort_reset_job:
            self.root.after_cancel(self._head_comfort_reset_job)
        self._head_comfort_reset_job = self.root.after(
            TOUCH_HEAD_COMFORT_RESET_MS, self._head_comfort_reset
        )

    def _head_comfort_reset(self) -> None:
        self._head_comfort = 0
        self._head_comfort_reset_job = None

    def _get_conflict_factor(self) -> float:
        """
        Возвращает множитель холодности на основе истории конфликтов.
        0.0 = нет конфликтов (тёплая реакция)
        1.0 = много недавних конфликтов (холодная реакция)
        """
        try:
            from services.obsidian import load_relationship
            from datetime import datetime, timedelta

            data = load_relationship()
            conflicts = data.get("conflicts", [])

            if not conflicts:
                return 0.0

            # Считаем недавние конфликты (последние 24 часа)
            now = datetime.now()
            recent_conflicts = 0
            unresolved = 0

            for c in conflicts:
                date_str = c.get("date", "")
                try:
                    conflict_time = datetime.fromisoformat(date_str)
                    if (now - conflict_time) < timedelta(hours=24):
                        recent_conflicts += 1
                        if not c.get("resolution"):
                            unresolved += 1
                except (ValueError, TypeError):
                    continue

            # Формула: каждый недавный конфликт +0.2, каждый неразрешённый +0.3
            factor = min(1.0, recent_conflicts * 0.2 + unresolved * 0.3)
            return factor
        except Exception as e:
            from core import log
            log.debug(f"[touch] conflict_factor error: {e}")
            return 0.0

    def _apply_conflict_modifier(self, emotion: str, conflict_factor: float) -> str:
        """
        Модифицирует эмоцию на основе истории конфликтов.
        Если Саша недавно грубил — более холодная реакция.
        """
        if conflict_factor < 0.3:
            return emotion  # нет конфликтов — обычная реакция

        # При наличии конфликтов — более холодная реакция
        if emotion in ("happy", "pleased", "laughing"):
            # Позитивные эмоции → более сдержанные
            return "neutral" if conflict_factor > 0.6 else emotion
        elif emotion in ("neutral", "deadpan"):
            # Нейтральные → более холодные
            return "annoyed" if conflict_factor > 0.7 else "deadpan"

        return emotion  # негативные остаются негативными

