"""Поиск ударов на выходе WASAPI. В памяти только текущее окно и уровни."""
import logging
from math import exp, sin, pi
from threading import Event, Thread
from time import monotonic

import numpy as np

log = logging.getLogger("yuki.beat")


class Detector:
    def __init__(self, rate):
        self.hop = round(rate * .01)
        self.samples = np.zeros(3*self.hop, dtype=np.float32)
        self.window = np.hanning(len(self.samples)).astype(np.float32)
        self.floor = self.previous = 0.
        self.threshold = .0008
        self.last = -1.
        self.time = 0.

    def feed(self, mono):
        """Блок в 10 мс. Спектральный фронт низких частот, с адаптацией к громкости."""
        self.time += .01
        self.samples[:-self.hop] = self.samples[self.hop:]
        self.samples[-self.hop:] = mono
        spectrum = np.abs(np.fft.rfft(self.samples * self.window)) / len(self.samples)
        bass = float(np.linalg.norm(spectrum[1:5]))
        body = float(np.linalg.norm(spectrum[5:18]))
        energy = bass
        flux = max(0., energy - self.previous)
        self.previous = energy
        detect = (self.time - self.last >= .225 and energy > max(.00065, self.floor*1.38)
                  and bass > body*.76 and flux > max(.00022, self.threshold*2.7))
        self.floor += .035 * (energy - self.floor)
        self.threshold += .065 * (flux - self.threshold)
        if detect:
            self.last = self.time
            return min(1., .42 + .16 * energy / max(.001, self.floor))
        return 0.


def pulse(age, strength=1.):
    """Быстрый наклон, пружинящий возврат и остановка в покое."""
    if age < 0 or age >= .42:
        return 0.
    return strength * (sin(pi*age/.22) * exp(-age*6.8) * 1.84) * min(1., (.42-age)/.07)


class Loopback:
    def __init__(self):
        self.worker = None
        self.stop_event = Event()
        self.hit = (-1., 0.)
        self.status = "выключен"

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        self.stop_event = Event()
        self.status = "подключение"
        self.worker = Thread(target=self._listen, args=(self.stop_event,), daemon=True, name="yuki-beat")
        self.worker.start()

    def stop(self):
        self.stop_event.set()
        self.hit = (-1., 0.)
        self.status = "выключен"

    def value(self, now):
        stamp, strength = self.hit
        return pulse(now - stamp, strength)

    def _listen(self, stop):
        while not stop.is_set():
            try:
                self._read(stop)
            except Exception as exc:
                if stop.is_set():
                    break
                self.status = "нет доступа к выходу"
                log.debug("[beat] WASAPI: %s", type(exc).__name__)
                stop.wait(10)

    def _read(self, stop):
        import pyaudiowpatch as audio
        with audio.PyAudio() as api:
            device = api.get_default_wasapi_loopback()
            if not device.get("isLoopbackDevice"):
                raise LookupError("Нужен WASAPI loopback")
            rate, channels = int(device["defaultSampleRate"]), int(device["maxInputChannels"])
            detector = Detector(rate)
            hop = detector.hop
            stream = api.open(format=audio.paFloat32, rate=rate, channels=channels,
                              input=True, input_device_index=device["index"], frames_per_buffer=hop)
            try:
                if stop.is_set():
                    return
                self.status = "системный звук"
                last_data = monotonic()
                while not stop.is_set():
                    ready = stream.get_read_available()
                    if ready < hop:
                        if monotonic() - last_data > 6:
                            break
                        stop.wait(.004)
                        continue
                    if ready > 6*hop:
                        stream.read(ready - hop, exception_on_overflow=False)
                    data = stream.read(hop, exception_on_overflow=False)
                    block = np.frombuffer(data, np.float32).reshape(hop, channels)
                    strength = detector.feed(block[:, :2].mean(axis=1))
                    last_data = monotonic()
                    if strength and not stop.is_set():
                        self.hit = (last_data, strength)
            finally:
                stream.close()
