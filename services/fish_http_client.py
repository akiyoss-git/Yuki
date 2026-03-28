"""
Fish Speech REST API Client.
Интерфейс совместим с xtts_http_client — speak(), is_available().

Пайплайн: текст разбивается на предложения, каждое синтезируется параллельно
с воспроизведением предыдущего. TTFB = время синтеза первого предложения.
"""

import base64
import io
import re
import threading
import queue
from pathlib import Path
from typing import Optional, Callable

from core import log
from config import _conf as _app_conf, BASE_DIR

# ---------------------------------------------------------------------------
# Конфигурация
# ---------------------------------------------------------------------------

FISH_URL = _app_conf.get("fish_server", {}).get("url", "http://localhost:8080")
VOICES_DIR = BASE_DIR / "voices"

SYNTH_PARAMS = dict(
    max_new_tokens=0,
    chunk_length=300,
    top_p=0.8,
    repetition_penalty=1.1,
    temperature=0.8,
    seed=42,
    use_memory_cache="on",
    streaming=False,
    format="wav",
)

EMOTION_REFS = {
    "neutral":   [
        ("neutral_ru.wav",                   "госпожа руны мы само дерево защищает какую-то бар"),
        ("fern_samples_ru/ep23_01_5.5s.wav", "аня же радостно улыбалась мы-то собирал сумку бесполезный артефакт и мосту"),
        ("fern_samples_ru/ep04_02_5.2s.wav", "боже да позднее вас постигнут потом под дождём в трубке шо чего"),
    ],
    "happy":     [
        ("happy_ru.wav",                     "госпожа фримэн вот эти слоты с джошем вкусно"),
        ("fern_samples_ru/ep04_05_4.7s.wav", "госпожа спас мою страшную"),
        ("fern_samples_ru/ep04_04_5.0s.wav", "конечно нет вы не знали что фто к уровню сто семь коров"),
    ],
    "pleased":   [
        ("pleased_ru.wav",                   "не шуя просто поражён что угодно по шву и господь"),
        ("fern_samples_ru/ep23_01_5.5s.wav", "аня же радостно улыбалась мы-то собирал сумку бесполезный артефакт и мосту"),
        ("fern_samples_ru/ep04_02_5.2s.wav", "боже да позднее вас постигнут потом под дождём в трубке шо чего"),
    ],
    "annoyed":   [
        ("annoyed_ru.wav",                   "животное будет платить попусту госпожа"),
        ("fern_samples_ru/ep09_01_4.9s.wav", "не угодно по горло острозаточенный шмаров"),
        ("fern_samples_ru/ep07_01_4.9s.wav", "но вот уже уже сражается против джонс"),
    ],
    "angry":     [
        ("angry_ru.wav",                     "противоугонный рос раз гера острозаточенный шмаров"),
        ("fern_samples_ru/ep09_01_4.9s.wav", "не угодно по горло острозаточенный шмаров"),
        ("fern_samples_ru/ep07_01_4.9s.wav", "но вот уже уже сражается против джонс"),
    ],
    "sleepy":    [
        ("sleepy_ru.wav",                    "гус боже фрейра скажите же вам он знал"),
        ("fern_samples_ru/ep23_02_5.5s.wav", "жос до полноправной волшебницей чтобы человеку за догму"),
        ("fern_samples_ru/ep08_01_4.8s.wav", "жилстрой нёс с собой свой джемом и мы же уже про думу"),
    ],
    "surprised": [
        ("surprised_ru.wav",                 "позже оформим"),
        ("fern_samples_ru/ep04_01_5.5s.wav", "госпожа руны мы само дерево защищает какую-то бар"),
        ("fern_samples_ru/ep04_03_5.1s.wav", "рождён тьмой не по суду в конскую кукурузную же клюнул срытую покурить"),
    ],
}
EMOTION_REFS["deadpan"]  = EMOTION_REFS["neutral"]
EMOTION_REFS["smug"]     = EMOTION_REFS["neutral"]
EMOTION_REFS["smirk"]    = EMOTION_REFS["neutral"]
EMOTION_REFS["laughing"] = EMOTION_REFS["happy"]

_audio_cache: dict = {}


def _load_ref_audio(filename: str) -> Optional[str]:
    if filename in _audio_cache:
        return _audio_cache[filename]
    p = VOICES_DIR / filename
    if not p.exists():
        return None
    _audio_cache[filename] = base64.b64encode(p.read_bytes()).decode()
    return _audio_cache[filename]


def _build_references(emotion: str) -> list[dict]:
    refs = EMOTION_REFS.get(emotion, EMOTION_REFS["neutral"])
    result = []
    for filename, ref_text in refs:
        audio_b64 = _load_ref_audio(filename)
        if audio_b64:
            result.append({"audio": audio_b64, "text": ref_text})
    return result


def _split_sentences(text: str) -> list[str]:
    """Разбивает текст на предложения по знакам препинания."""
    parts = re.split(r'(?<=[.!?…])\s+', text.strip())
    # Объединяем слишком короткие части
    result = []
    buf = ""
    for part in parts:
        buf = (buf + " " + part).strip() if buf else part
        if len(buf) >= 20:
            result.append(buf)
            buf = ""
    if buf:
        if result:
            result[-1] += " " + buf
        else:
            result.append(buf)
    return result or [text]


def _synthesize(text: str, references: list[dict]) -> Optional[bytes]:
    """Синтезирует одно предложение, возвращает WAV bytes."""
    try:
        import requests as req
        resp = req.post(
            f"{FISH_URL}/v1/tts",
            json={**SYNTH_PARAMS, "text": text, "references": references},
            timeout=60,
        )
        if resp.ok and resp.content:
            return resp.content
        log.debug(f"[fish] ошибка синтеза: {resp.status_code}")
        return None
    except Exception as e:
        log.debug(f"[fish] ошибка синтеза: {e}")
        return None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def is_available() -> bool:
    try:
        import requests as req
        resp = req.get(f"{FISH_URL}/", timeout=5)
        return resp.status_code < 500
    except Exception as e:
        log.debug(f"[fish] недоступен: {e}")
        return False


def speak(text: str, emotion: str = "neutral",
          on_start: Optional[Callable] = None,
          on_done: Optional[Callable] = None) -> bool:
    """
    Синтезирует и воспроизводит речь с пайплайном.
    Пока воспроизводится предложение N, синтезируется предложение N+1.
    on_start вызывается перед первым воспроизведением.
    """
    try:
        import sounddevice as sd
        import soundfile as sf

        references = _build_references(emotion)
        if not references:
            log.debug("[fish] нет референсов")
            return False

        sentences = _split_sentences(text)
        log.debug(f"[fish] {len(sentences)} предложений: {sentences}")

        # Очередь готовых аудио-чанков
        audio_queue: queue.Queue = queue.Queue()
        _sentinel = object()

        def synth_worker():
            for sent in sentences:
                wav_bytes = _synthesize(sent, references)
                if wav_bytes:
                    try:
                        audio, sr = sf.read(io.BytesIO(wav_bytes))
                        audio_queue.put((audio, sr))
                    except Exception as e:
                        log.debug(f"[fish] ошибка декодирования: {e}")
                else:
                    log.debug(f"[fish] не удалось синтезировать: {sent!r}")
            audio_queue.put(_sentinel)

        # Стартуем синтез в фоне
        threading.Thread(target=synth_worker, daemon=True).start()

        first = True
        while True:
            item = audio_queue.get()
            if item is _sentinel:
                break
            audio, sr = item
            if first:
                if on_start:
                    try:
                        on_start()
                    except Exception:
                        pass
                first = False
            sd.play(audio, sr)
            sd.wait()

        if on_done:
            try:
                on_done()
            except Exception:
                pass

        log.debug("[fish] воспроизведено")
        return not first  # False если ни одного чанка не воспроизвелось

    except Exception as e:
        log.debug(f"[fish] ошибка: {e}")
        return False
