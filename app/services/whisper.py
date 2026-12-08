import asyncio
import io
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio
from faster_whisper.transcribe import Segment

from app.config import Config, settings
from app.logger import logger

SAMPLE_RATE = 16000
# Loudest sample after normalisation: just below the maximum (-0.1 dB)
PEAK_LEVEL = 10 ** (-0.1 / 20)

BEAM_SIZE = 5
# When a decoding fails (text looping on itself), Whisper retries it at the
# next temperature. Costs nothing when the first attempt is good.
TEMPERATURES = (0.0, 0.2, 0.4)

# Whisper sometimes invents a closing sentence ("Merci.", "Merci d'avoir
# regardé cette vidéo !") in the silence at the end of a message. It gives
# itself away: it starts in the last moments of the audio and claims to run
# past its end. Real endings measured on cut-off recordings never do both.
END_WINDOW_SECONDS = 1.5
END_OVERRUN_SECONDS = 0.3

# A single worker: voice messages are transcribed one at a time, in order of
# arrival, so that two of them never compete for the same CPU cores.
_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="whisper")
_model = None


@dataclass
class Transcription:
    segments: list[Segment]
    audio_duration: float
    speech_duration: float  # what is left once silences are removed


def load_model(cfg: Config = settings) -> WhisperModel:
    return WhisperModel(
        cfg.WHISPER_MODEL,
        device=cfg.WHISPER_DEVICE,
        compute_type=cfg.WHISPER_COMPUTE_TYPE,
        cpu_threads=cfg.WHISPER_CPU_THREADS,
    )


def get_model():
    """The model used by the bot, loaded on first use."""
    global _model
    if _model is None:
        logger.info(
            f"Loading Whisper model {settings.WHISPER_MODEL} "
            f"({settings.WHISPER_CPU_THREADS} CPU threads)..."
        )
        _model = load_model()
        logger.info("Whisper model loaded!")
    return _model


def load_audio(data: bytes) -> np.ndarray:
    """Decodes a voice message (OGG/Opus or any common format) for Whisper:
    mono, 16 kHz, with the volume brought to a constant level."""
    audio = decode_audio(io.BytesIO(data), sampling_rate=SAMPLE_RATE)
    peak = float(np.abs(audio).max()) if audio.size else 0.0
    if peak > 0:
        audio = audio * (PEAK_LEVEL / peak)
    return audio


def is_invented_ending(segment: Segment, audio_duration: float) -> bool:
    starts_at_the_end = segment.start > audio_duration - END_WINDOW_SECONDS
    runs_past_the_end = segment.end > audio_duration + END_OVERRUN_SECONDS
    return starts_at_the_end and runs_past_the_end


def transcribe_sync(
    audio: np.ndarray,
    model=None,
    cfg: Config = settings,
    on_segment: Optional[Callable[[Segment], None]] = None,
) -> Transcription:
    """Transcribes decoded audio. Blocks until done: call it from a thread."""
    model = model or get_model()
    lazy_segments, info = model.transcribe(
        audio,
        language=cfg.AUDIO_LANGUAGE,
        beam_size=BEAM_SIZE,
        temperature=TEMPERATURES,
        initial_prompt=cfg.AUDIO_INITIAL_PROMPT or None,
        hotwords=cfg.AUDIO_HOTWORDS or None,
        vad_filter=True,  # skips the silences
    )
    segments = []
    # transcribe() only prepares the work: the text is produced here,
    # segment by segment, as the loop pulls it.
    for segment in lazy_segments:
        # Never applied to the first segment: a message keeps at least its text
        if segments and is_invented_ending(segment, info.duration):
            logger.info("Ignored text that Whisper placed after the end of the audio")
            continue
        segments.append(segment)
        if on_segment is not None:
            on_segment(segment)
    return Transcription(segments, info.duration, info.duration_after_vad)


def _transcribe_bytes(data: bytes, on_segment) -> Transcription:
    started = time.perf_counter()
    result = transcribe_sync(load_audio(data), on_segment=on_segment)
    elapsed = time.perf_counter() - started
    speed = result.audio_duration / elapsed if elapsed else 0.0
    logger.info(
        f"Transcribed {result.audio_duration:.1f}s of audio "
        f"({result.speech_duration:.1f}s of speech) in {elapsed:.1f}s "
        f"- {speed:.1f}x real time"
    )
    return result


async def transcribe_voice(
    data: bytes, on_segment: Optional[Callable[[Segment], None]] = None
) -> Transcription:
    """Transcribes a voice message without blocking the bot.

    `on_segment` is called from the worker thread each time a piece of text
    is ready.
    """
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_executor, _transcribe_bytes, data, on_segment)
