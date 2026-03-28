#!/usr/bin/env python
"""
XTTS TTS Server — HTTP сервер для синтеза речи через XTTS v2.

Запуск (Python 3.11!):
    py -3.11 -m venv venv-xtts
    venv-xtts\Scripts\activate
    pip install TTS>=0.21.0 flask flask-cors
    python xtts_server.py

API:
    GET  /health              — проверка доступности
    GET  /speakers            — список доступных голосов
    POST /tts                 — синтез речи
    POST /tts/stream          — потоковый синтез

Пример:
    curl http://localhost:8080/tts \
      -H "Content-Type: application/json" \
      -d '{"text": "Привет", "emotion": "happy"}' \
      --output output.wav
"""

import io
import os
import sys
import tempfile

# Force UTF-8 on Windows stdout/stderr to avoid charmap errors from TTS internals
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8', errors='replace')
import logging
import numpy as np
from pathlib import Path
from flask import Flask, request, send_file, Response, jsonify
from flask_cors import CORS

# PyTorch 2.6+ изменил weights_only=True по умолчанию, что ломает загрузку TTS.
# Патчим до импорта TTS.
import torch as _torch
_orig_torch_load = _torch.load
def _patched_torch_load(f, *args, **kwargs):
    kwargs.setdefault("weights_only", False)
    return _orig_torch_load(f, *args, **kwargs)
_torch.load = _patched_torch_load

# torchaudio 2.5+ использует torchcodec который требует FFmpeg DLL.
# Monkey-patch torchaudio.load чтобы всегда использовал soundfile.
try:
    import torchaudio as _torchaudio
    import soundfile as _sf
    import torch as _torch_audio

    def _soundfile_load(filepath, frame_offset=0, num_frames=-1, normalize=True,  # noqa: ARG001
                        channels_first=True, format=None, backend=None):  # noqa: ARG001
        data, sample_rate = _sf.read(str(filepath), dtype="float32", always_2d=True)
        # data shape: (frames, channels) → (channels, frames)
        tensor = _torch_audio.from_numpy(data.T if channels_first else data)
        if num_frames > 0:
            tensor = tensor[..., frame_offset:frame_offset + num_frames]
        elif frame_offset > 0:
            tensor = tensor[..., frame_offset:]
        return tensor, sample_rate

    _torchaudio.load = _soundfile_load
except Exception:
    pass

# ---------------------------------------------------------------------------
# Настройка
# ---------------------------------------------------------------------------

app = Flask(__name__)
CORS(app)  # Разрешаем CORS для запросов из браузера/Юки

# Порт
PORT = int(os.environ.get("PORT", 8080))
HOST = os.environ.get("HOST", "0.0.0.0")

# Папка с семплами
VOICES_DIR = Path(__file__).parent / "voices"
VOICES_DIR.mkdir(exist_ok=True)

# Логирование
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[logging.StreamHandler()],
)
logging.getLogger().handlers[0].stream = open(
    logging.getLogger().handlers[0].stream.fileno(),
    mode='w', encoding='utf-8', errors='replace', closefd=False
)
log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# XTTS Модель
# ---------------------------------------------------------------------------

_model = None

def get_model():
    """Ленивая загрузка модели."""
    global _model

    if _model is None:
        log.info("📥 Загрузка XTTS v2 модели...")
        try:
            import torch
            from TTS.api import TTS
            _gpu = torch.cuda.is_available()
            _model = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cuda" if _gpu else "cpu")
            log.info(f"✅ Модель загружена ({'GPU' if _gpu else 'CPU'})")
        except Exception as e:
            log.error(f"❌ Ошибка загрузки модели: {e}")
            raise

    return _model


# ---------------------------------------------------------------------------
# Эмоции → файлы
# ---------------------------------------------------------------------------

EMOTION_FILES = {
    "neutral":   ["neutral_jp.wav", "fern_samples/ep08_01_4.9s.wav", "fern_samples/ep16_01_6.8s.wav"],
    "happy":     ["happy_jp.wav",   "fern_samples/ep22_01_4.4s.wav", "fern_samples/ep16_03_3.6s.wav"],
    "pleased":   ["pleased_jp.wav", "fern_samples/ep06_04_4.7s.wav", "fern_samples/ep16_05_3.3s.wav"],
    "annoyed":   ["annoyed_jp.wav", "fern_samples/ep07_04_4.4s.wav", "fern_samples/ep04_05_5.3s.wav"],
    "angry":     ["angry_jp.wav",   "fern_samples/ep09_01_5.2s.wav", "fern_samples/ep06_01_8.7s.wav"],
    "sleepy":    ["sleepy_jp.wav",  "fern_samples/ep09_04_4.6s.wav", "fern_samples/ep23_02_6.1s.wav"],
    "surprised": ["surprised_jp.wav","fern_samples/ep26_04_3.3s.wav","fern_samples/ep06_05_4.6s.wav"],
    "deadpan":   ["neutral_jp.wav", "fern_samples/ep10_01_4.5s.wav"],
    "smug":      ["neutral_jp.wav", "fern_samples/ep09_05_4.3s.wav"],
    "smirk":     ["neutral_jp.wav", "fern_samples/ep09_05_4.3s.wav"],
    "laughing":  ["happy_jp.wav",   "fern_samples/ep22_01_4.4s.wav"],
}


def get_voice_files(emotion: str) -> list[str]:
    """Возвращает список существующих файлов голоса для эмоции."""
    filenames = EMOTION_FILES.get(emotion, EMOTION_FILES["neutral"])
    # Сначала ищем в fern_samples, потом в корне voices/
    paths = []
    for name in filenames:
        p = VOICES_DIR / "fern_samples" / name
        if not p.exists():
            p = VOICES_DIR / name
        if p.exists():
            paths.append(str(p))
    # Fallback на neutral.wav
    if not paths:
        fallback = VOICES_DIR / "neutral.wav"
        if fallback.exists():
            paths.append(str(fallback))
    return paths


# ---------------------------------------------------------------------------
# Ударения
# ---------------------------------------------------------------------------

_accentizer = None

def _get_accentizer():
    global _accentizer
    if _accentizer is None:
        try:
            from ruaccent import RUAccent
            _accentizer = RUAccent()
            _accentizer.load(omograph_model_size='turbo', use_dictionary=True)
            log.info("ruaccent загружен")
        except Exception as e:
            log.warning(f"ruaccent недоступен: {e}")
            _accentizer = False
    return _accentizer if _accentizer else None


def accentuate(text: str) -> str:
    """Расставляет ударения. Конвертирует +гласная -> гласная́ (комбинирующий акут)."""
    return text  # Disabled: combining accent breaks XTTS
    acc = _get_accentizer()
    if acc is None:
        return text
    try:
        marked = acc.process_all(text)
        # Конвертируем +гласная -> гласная + U+0301 (комбинирующий акут)
        # Это безопасно для XTTS — акут не вызывает пауз
        result = []
        i = 0
        while i < len(marked):
            if marked[i] == '+' and i + 1 < len(marked) and marked[i+1] in 'аеёиоуыэюяАЕЁИОУЫЭЮЯ':
                result.append(marked[i+1])
                # Skip combining acute — XTTS doesn't support it
                i += 2
            else:
                result.append(marked[i])
                i += 1
        return ''.join(result)
    except Exception:
        return text


# ---------------------------------------------------------------------------
# Post-processing (stateful — для стриминга)
# ---------------------------------------------------------------------------

from scipy import signal as _signal

# Предвычисляем фильтры один раз
_SR = 24000
_Q = 4.0
_w0 = 3500 / (_SR / 2)
_B_NOTCH, _A_NOTCH = _signal.iirnotch(_w0, _Q)
_SOS_HS   = _signal.butter(2, 9000, btype='low', fs=_SR, output='sos')
_SOS_BODY = _signal.butter(2, [200, 500], btype='band', fs=_SR, output='sos')


def make_warmify_state():
    """Создаёт начальное состояние фильтров для одной сессии."""
    return {
        "notch": _signal.lfilter_zi(_B_NOTCH, _A_NOTCH),
        "hs":    _signal.sosfilt_zi(_SOS_HS),
        "body":  _signal.sosfilt_zi(_SOS_BODY),
    }


def warmify(audio: np.ndarray, state: dict, volume: float = 0.5) -> np.ndarray:
    """Применяет EQ с сохранением состояния между чанками."""
    # Notch 3.5 kHz
    audio, state["notch"] = _signal.lfilter(_B_NOTCH, _A_NOTCH, audio, zi=state["notch"])
    # High-shelf спад выше 9 kHz
    hs, state["hs"] = _signal.sosfilt(_SOS_HS, audio, zi=state["hs"])
    audio = audio * 0.7 + hs * 0.3
    # Boost 200-500 Hz
    body, state["body"] = _signal.sosfilt(_SOS_BODY, audio, zi=state["body"])
    audio = audio + body * 0.12
    # Громкость (нормализуем по чанку, не трогаем глобальный пик)
    audio = audio * volume
    return audio.astype(np.float32)


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------

@app.route('/health', methods=['GET'])
def health():
    """Проверка доступности."""
    return jsonify({
        "status": "ok",
        "model": "xtts_v2",
        "voices_dir": str(VOICES_DIR),
        "voices_available": len(list(VOICES_DIR.glob("*.wav")))
    })


@app.route('/speakers', methods=['GET'])
def speakers():
    """Список доступных голосов (эмоций)."""
    voices = {}
    
    for emotion, filenames in EMOTION_FILES.items():
        files = get_voice_files(emotion)
        voices[emotion] = {
            "files": filenames,
            "found": len(files)
        }
    
    return jsonify(voices)


@app.route('/tts', methods=['POST'])
def tts():
    """
    Синтез речи.
    
    Request JSON:
    {
        "text": "Привет",
        "emotion": "happy",  # опционально
        "speaker": "neutral"  # опционально, имя файла без .wav
    }
    
    Response: WAV файл
    """
    try:
        data = request.get_json()
        
        if not data or "text" not in data:
            return jsonify({"error": "text required"}), 400
        
        text = data["text"]
        emotion = data.get("emotion", "neutral")
        speaker = data.get("speaker")
        
        # Выбираем файлы голоса
        if speaker:
            voice_files = [str(VOICES_DIR / f"{speaker}.wav")]
        else:
            voice_files = get_voice_files(emotion)

        if not voice_files:
            return jsonify({
                "error": "No voice samples found",
                "voices_dir": str(VOICES_DIR)
            }), 400

        # Генерируем речь
        text = accentuate(text)
        log.info(f"🎤 Синтез: {text[:50]!r} ({emotion})")

        model = get_model()

        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp_path = tmp.name

        model.tts_to_file(
            text=text,
            speaker_wav=voice_files,
            language="ru",
            file_path=tmp_path
        )
        
        # Отправляем WAV
        with open(tmp_path, "rb") as f:
            wav_data = f.read()
        
        os.unlink(tmp_path)
        
        log.info(f"✅ Отправлено {len(wav_data)} байт")
        
        return send_file(
            io.BytesIO(wav_data),
            mimetype="audio/wav",
            as_attachment=True,
            download_name="speech.wav"
        )
        
    except Exception as e:
        log.error(f"❌ Ошибка синтеза: {e}")
        return jsonify({"error": str(e)}), 500


@app.route('/tts/stream', methods=['POST'])
def tts_stream():
    """
    Потоковый синтез — чанки float32 PCM, начинает играть сразу.

    Request JSON: {"text": "...", "emotion": "neutral"}
    Response: chunked audio/raw float32 (24000 Hz mono)
    Headers: X-Sample-Rate: 24000
    """
    data = request.get_json()
    if not data or "text" not in data:
        return jsonify({"error": "text required"}), 400

    text     = data["text"]
    emotion  = data.get("emotion", "neutral")

    voice_files = get_voice_files(emotion)
    if not voice_files:
        return jsonify({"error": "No voice samples found"}), 400

    try:
        model      = get_model()
        xtts_model = model.synthesizer.tts_model

        voice_files = get_voice_files(emotion)
        log.info(f"  голос: {[Path(f).name for f in voice_files]}")
        gpt_cond_latent, speaker_embedding = xtts_model.get_conditioning_latents(
            audio_path=voice_files
        )

        text = accentuate(text)
        log.info(f"🎤 Stream: {text[:50]!r} ({emotion})")

        def generate():
            state = make_warmify_state()
            chunks = xtts_model.inference_stream(
                text,
                language="ru",
                gpt_cond_latent=gpt_cond_latent,
                speaker_embedding=speaker_embedding,
            )
            for chunk in chunks:
                audio = chunk.cpu().numpy().astype(np.float32)
                audio = warmify(audio, state)
                yield audio.tobytes()

        return Response(
            generate(),
            mimetype="audio/raw",
            headers={"X-Sample-Rate": "24000"},
        )

    except Exception as e:
        log.error(f"❌ Ошибка стриминга: {e}")
        return jsonify({"error": str(e)}), 500


# ---------------------------------------------------------------------------
# Запуск
# ---------------------------------------------------------------------------

if __name__ == '__main__':
    log.info("=" * 50)
    log.info("🎤 XTTS TTS Server")
    log.info("=" * 50)
    log.info(f"📂 Voices dir: {VOICES_DIR.absolute()}")
    log.info(f"🌐 Слушаем: http://{HOST}:{PORT}")
    log.info("=" * 50)

    # Проверяем семплы
    wav_files = list(VOICES_DIR.glob("*.wav"))
    if wav_files:
        log.info(f"✅ Найдено {len(wav_files)} семплов")
    else:
        log.warning("⚠️  Нет WAV файлов в voices/")
        log.warning("   Положи neutral.wav, happy.wav, etc.")

    log.info("=" * 50)

    # Загружаем модель сразу при старте
    get_model()

    # Загружаем акцентизатор
    _get_accentizer()

    log.info("=" * 50)

    # Запускаем сервер
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
