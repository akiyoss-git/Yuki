"""Audio processing utilities for TTS→Telegram voice integration."""

import io
import struct
import subprocess
import tempfile
import os
from typing import Tuple
import logging

logger = logging.getLogger(__name__)


def write_wav_header(sample_rate: int, num_samples: int, num_channels: int = 1) -> bytes:
    """Generate WAV header for raw float32 PCM data.

    Args:
        sample_rate: Sample rate in Hz (e.g., 24000)
        num_samples: Total number of samples
        num_channels: Number of audio channels (default: 1 for mono)

    Returns:
        WAV header bytes (44 bytes)
    """
    # WAV file format constants
    byte_rate = sample_rate * num_channels * 4  # 4 bytes per float32 sample
    block_align = num_channels * 4

    header = io.BytesIO()

    # RIFF header
    header.write(b'RIFF')
    header.write(struct.pack('<I', 36 + num_samples * num_channels * 4))  # File size - 8
    header.write(b'WAVE')

    # fmt subchunk
    header.write(b'fmt ')
    header.write(struct.pack('<I', 16))  # Subchunk1Size
    header.write(struct.pack('<H', 3))   # AudioFormat (3 = IEEE float)
    header.write(struct.pack('<H', num_channels))
    header.write(struct.pack('<I', sample_rate))
    header.write(struct.pack('<I', byte_rate))
    header.write(struct.pack('<H', block_align))
    header.write(struct.pack('<H', 32))  # BitsPerSample (32-bit float)

    # data subchunk
    header.write(b'data')
    header.write(struct.pack('<I', num_samples * num_channels * 4))

    return header.getvalue()


def convert_pcm_to_ogg(pcm_bytes: bytes, sample_rate: int = 24000, num_channels: int = 1) -> bytes:
    """Convert float32 PCM audio to OGG Opus format using ffmpeg.

    Args:
        pcm_bytes: Raw float32 PCM audio data
        sample_rate: Sample rate in Hz (default: 24000)
        num_channels: Number of channels (default: 1 for mono)

    Returns:
        OGG Opus encoded audio bytes

    Raises:
        RuntimeError: If ffmpeg is not available or conversion fails
        ValueError: If pcm_bytes is empty or invalid
    """
    if not pcm_bytes:
        raise ValueError("PCM bytes cannot be empty")

    num_samples = len(pcm_bytes) // (num_channels * 4)  # 4 bytes per float32

    # Create temporary files for intermediate processing
    wav_file = None
    ogg_file = None

    try:
        # Create temporary WAV file with proper header
        wav_file = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)

        # Write WAV header
        wav_header = write_wav_header(sample_rate, num_samples, num_channels)
        wav_file.write(wav_header)
        wav_file.write(pcm_bytes)
        wav_file.flush()
        wav_file.close()

        # Create temporary OGG file
        ogg_file = tempfile.NamedTemporaryFile(suffix='.ogg', delete=False)
        ogg_file.close()  # Close so ffmpeg can write to it

        # Convert WAV to OGG Opus using ffmpeg
        cmd = [
            'ffmpeg',
            '-i', wav_file.name,
            '-c:a', 'libopus',
            '-b:a', '96k',  # Bitrate for good quality
            '-application', 'voip',  # Optimize for speech
            '-y',  # Overwrite output file
            ogg_file.name
        ]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=30
        )

        if result.returncode != 0:
            logger.error(f"ffmpeg conversion failed: {result.stderr}")
            raise RuntimeError(f"ffmpeg conversion failed: {result.stderr}")

        # Read the converted OGG file
        with open(ogg_file.name, 'rb') as f:
            ogg_bytes = f.read()

        logger.debug(f"Converted {len(pcm_bytes)} bytes PCM → {len(ogg_bytes)} bytes OGG")
        return ogg_bytes

    except FileNotFoundError:
        raise RuntimeError(
            "ffmpeg not found. Please install ffmpeg: "
            "Windows: winget install ffmpeg or choco install ffmpeg"
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("ffmpeg conversion timed out")
    finally:
        # Cleanup temporary files
        if wav_file and os.path.exists(wav_file.name):
            try:
                os.unlink(wav_file.name)
            except Exception as e:
                logger.warning(f"Failed to delete temp WAV: {e}")

        if ogg_file and os.path.exists(ogg_file.name):
            try:
                os.unlink(ogg_file.name)
            except Exception as e:
                logger.warning(f"Failed to delete temp OGG: {e}")


def get_audio_duration(pcm_bytes: bytes, sample_rate: int = 24000, num_channels: int = 1) -> float:
    """Calculate audio duration from PCM byte data.

    Args:
        pcm_bytes: Raw float32 PCM audio data
        sample_rate: Sample rate in Hz
        num_channels: Number of channels

    Returns:
        Duration in seconds (float)
    """
    if not pcm_bytes:
        return 0.0

    num_samples = len(pcm_bytes) // (num_channels * 4)  # 4 bytes per float32 sample
    duration = num_samples / sample_rate
    return duration
