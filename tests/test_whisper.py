import io
import wave
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np

from app.services.whisper import PEAK_LEVEL, load_audio, transcribe_sync


@dataclass
class Segment:
    start: float
    end: float
    text: str


class FakeModel:
    """Stands in for WhisperModel: returns canned segments, lazily."""

    def __init__(self, segments, duration):
        self.segments, self.duration = segments, duration

    def transcribe(self, audio, **options):
        info = SimpleNamespace(duration=self.duration, duration_after_vad=self.duration)
        return iter(self.segments), info


def wav_bytes(samples: np.ndarray, rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes((samples * 32767).astype(np.int16).tobytes())
    return buffer.getvalue()


AUDIO = np.zeros(16000, dtype=np.float32)


def test_returns_the_segments_and_durations():
    model = FakeModel(
        [Segment(0.0, 4.0, " Bonjour."), Segment(4.0, 9.5, " Ça va ?")], 10.0
    )

    result = transcribe_sync(AUDIO, model=model)

    assert [s.text for s in result.segments] == [" Bonjour.", " Ça va ?"]
    assert result.audio_duration == 10.0


def texts(model):
    return [s.text for s in transcribe_sync(AUDIO, model=model).segments]


def test_ignores_an_invented_ending():
    # Timings observed on a real message: the last sentence, then two
    # "Merci." that Whisper placed over the final silence and beyond.
    model = FakeModel(
        [
            Segment(56.94, 79.10, " Voilà, je crois que j'ai tout dit."),
            Segment(79.10, 80.10, " Merci."),
            Segment(80.10, 81.10, " Merci."),
        ],
        duration=79.66,
    )
    seen = []

    result = transcribe_sync(AUDIO, model=model, on_segment=seen.append)

    assert [s.text for s in result.segments] == [" Voilà, je crois que j'ai tout dit."]
    assert seen == result.segments  # never shown while transcribing either


def test_ignores_an_invented_ending_that_runs_far_past_the_audio():
    model = FakeModel(
        [
            Segment(217.14, 219.14, " À demain."),
            Segment(219.14, 249.12, " Merci d'avoir regardé cette vidéo !"),
        ],
        duration=220.30,
    )
    assert texts(model) == [" À demain."]


def test_keeps_a_last_segment_that_ends_with_the_audio():
    model = FakeModel(
        [Segment(0.0, 5.0, " D'accord."), Segment(9.1, 9.7, " Merci.")], 9.66
    )
    assert texts(model) == [" D'accord.", " Merci."]


def test_keeps_real_speech_cut_off_by_the_end_of_the_recording():
    # Observed on a recording cut mid-sentence: Whisper dated the end of a
    # real 4-second segment 1.2 s after the end of the audio.
    model = FakeModel(
        [Segment(0.0, 8.82, " Début."), Segment(8.82, 13.20, " Suite.")], 12.0
    )
    assert texts(model) == [" Début.", " Suite."]


def test_never_removes_the_only_text_of_a_message():
    model = FakeModel([Segment(0.0, 2.0, " Oui.")], duration=1.2)
    assert texts(model) == [" Oui."]


def test_quiet_audio_is_brought_to_full_volume():
    tone = 0.05 * np.sin(2 * np.pi * 440 * np.arange(16000) / 16000)

    audio = load_audio(wav_bytes(tone))

    assert len(audio) == 16000
    assert abs(float(np.abs(audio).max()) - PEAK_LEVEL) < 0.01


def test_silent_audio_stays_silent():
    audio = load_audio(wav_bytes(np.zeros(8000)))

    assert not audio.any()
