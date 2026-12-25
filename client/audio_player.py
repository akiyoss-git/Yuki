"""Воспроизведение моно PCM float32 с произвольными границами пакетов."""
from collections import deque
from time import monotonic
import logging

import numpy as np

log = logging.getLogger("yuki.audio")


class AudioPlayer:
    def __init__(self):
        self._stream = None
        self._blocks = deque()
        self._tail = b""
        self._queued = 0
        self._played = 0
        self.level = 0.
        self.spread = .5
        self.word_at = -10.
        self._clock = deque(maxlen=128)
        self._marks = deque()
        self._rate = 24000
        self._audible = (0., 0, 0, 0., .5)
        self.shape = None
        self._end_time = 0.

    def set_cues(self, cues):
        self._marks = deque(cues)
        self.shape = None

    def articulation(self, now):
        """На потоке Tk. Паузы вывода не продвигают позицию в реплике."""
        while self._clock and self._clock[0][0] <= now:
            self._audible = self._clock.popleft()
        start, first, count, level, spread = self._audible
        if not count or now-start > count/self._rate + .025:
            return (self.mouth_level(now) if 0 <= now-self.word_at < .19 else 0., .5, None)
        pos = first + min(count-1, max(0, int((now-start)*self._rate)))
        while self._marks and self._marks[0][0] <= pos:
            sample, shape = self._marks.popleft()
            if shape == -1:
                self.word_at = now - (pos-sample)/self._rate
            else:
                self.shape = shape
        return level, spread, self.shape

    @property
    def drained(self):
        return self._played >= self._queued and monotonic() >= self._end_time

    def start(self, sample_rate=24000):
        self.stop()
        self._rate = sample_rate
        try:
            import sounddevice as sd
            self._stream = sd.OutputStream(
                samplerate=sample_rate, channels=1, dtype="float32",
                callback=self._render, blocksize=480,
            )
            self._stream.start()
        except Exception as exc:
            self.stop()
            log.warning(f"[audio] Не удалось запустить вывод: {exc}")

    def push(self, data):
        if self._stream is None:
            return
        data = self._tail + data
        size = len(data) - len(data) % 4
        self._tail = data[size:]
        if size:
            samples = np.frombuffer(data, dtype="<f4", count=size // 4) * 5.0
            np.clip(samples, -1.0, 1.0, out=samples)
            self._queued += len(samples)
            self._blocks.append(samples)

    def _render(self, output, frames, timing, status):
        offset = 0
        while offset < frames and self._blocks:
            block = self._blocks.popleft()
            count = min(frames - offset, len(block))
            output[offset:offset + count, 0] = block[:count]
            if count < len(block):
                self._blocks.appendleft(block[count:])
            offset += count
        output[offset:, 0] = 0
        first = self._played
        # Меряем воспроизводимый блок, а не поступившие от синтезатора пакеты.
        if offset:
            mono = output[:offset, 0]
            rms = float(np.sqrt(np.dot(mono, mono) / offset))
            # Частота смены знака отличает глухое округлое звучание от яркого.
            crossings = np.count_nonzero(mono[1:] * mono[:-1] < 0)
            self.spread = min(1., crossings * 8 / offset) if rms > .008 else .5
            self.level = max(self.level * .64, min(1., max(0., rms-.008)**.65 * 2.8))
        else:
            self.level = 0.
        delay = max(0., timing.outputBufferDacTime - timing.currentTime) if timing else 0.
        at = monotonic() + delay
        if offset:
            self._end_time = at + offset/self._rate if timing else 0.
        self._clock.append((at, first, offset, self.level, self.spread))
        self._played += offset

    def mouth_level(self, now):
        elapsed = now-self.word_at
        if 0 <= elapsed < .19:
            return max(self.level, .66 * (1.-elapsed/.19))
        return self.level

    def stop(self):
        if self._stream is not None:
            try:
                self._stream.close()
            except Exception as exc:
                log.debug(f"[audio] Ошибка закрытия потока: {exc}")
            self._stream = None
        self._blocks.clear()
        self._clock.clear()
        self._audible = (0., 0, 0, 0., .5)
        self._end_time = 0.
        self.set_cues(())
        self._tail = b""
        self._queued = self._played = 0
        self.level = 0.
        self.spread = .5
        self.word_at = -10.
