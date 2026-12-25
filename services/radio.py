"""Локальный эфир. Один отсчёт истории соответствует 30 секундам."""
from dataclasses import dataclass
import random


@dataclass
class Radio:
    enabled: bool = False
    track: tuple[str, str] | None = None
    last_announced: tuple[str, str] | None = None
    next_at: float = 0
    ticks: int = 0
    previous_artist: str = ""

    def observe(self, track, ticks):
        self.ticks = ticks
        if track and track != self.track:
            if self.track:
                self.previous_artist = self.track[0]
            self.track = track

    def announce(self, now, manual=False):
        if not self.track:
            return None
        if not manual and (not self.enabled or self.last_announced == self.track
                           or now < self.next_at):
            return None

        artist, title = self.track
        title = " ".join(title.split())[:55]
        artist = " ".join(artist.split())[:42]
        name = f"{artist} — {title}" if artist else title
        self.last_announced = self.track
        self.next_at = now + 8 * 60
        if manual and self.ticks >= 2:
            return f"В эфире {name}. В моей истории уже около {self.ticks // 2} мин. этого трека.", "wink"
        if self.ticks >= 20:
            return f"Опять «{title}»! Кажется, я уже знаю, что у тебя в избранном.", "smug"
        if artist and artist == self.previous_artist:
            return f"Сегодня у нас сольный концерт? Снова {artist}, теперь «{title}».", "excited"
        return random.choice([
            (f"На волне Юки — {name}. Громкость оставляю на твоей совести.", "wink"),
            (f"Сейчас играет {name}. Ладно, на этот раз без моих комментариев.", "smirk"),
            (f"В эфире {name}. Устраивайся поудобнее, я тоже послушаю.", "pleased"),
        ])
