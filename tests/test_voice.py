import asyncio
from dataclasses import dataclass
from unittest.mock import AsyncMock, MagicMock

from telegram.error import RetryAfter

from app.handlers import voice
from app.services.whisper import Transcription
from app.state import authorized_groups

GROUP_ID = -1001


@dataclass
class Segment:
    start: float
    end: float
    text: str


def make_update(chat_type="private", chat_id=42):
    status = MagicMock()
    status.edit_text = AsyncMock()
    status.delete = AsyncMock()

    message = MagicMock()
    message.reply_text = AsyncMock(return_value=status)
    message.from_user.first_name = "Camille"

    update = MagicMock()
    update.message = message
    update.effective_chat.id = chat_id
    update.effective_chat.type = chat_type

    voice_file = MagicMock()
    voice_file.download_as_bytearray = AsyncMock(return_value=bytearray(b"ogg"))
    context = MagicMock()
    context.bot.get_file = AsyncMock(return_value=voice_file)
    return update, context, message, status


def fake_transcription(monkeypatch, *texts, error=None):
    """Replaces the Whisper call by a canned result."""

    async def transcribe(data, on_segment=None):
        if error:
            raise error
        segments = [Segment(i * 2.0, i * 2.0 + 2.0, t) for i, t in enumerate(texts)]
        return Transcription(segments, audio_duration=10.0, speech_duration=9.0)

    monkeypatch.setattr(voice, "transcribe_voice", transcribe)


def sent_texts(message):
    return [call.args[0] for call in message.reply_text.await_args_list]


def test_replies_with_the_transcription(monkeypatch):
    fake_transcription(monkeypatch, " Salut, ça va ?", " On se voit demain.")
    update, context, message, status = make_update()

    asyncio.run(voice.handle_voice(update, context))

    texts = sent_texts(message)
    assert texts[0] == voice.STATUS_TEXT
    assert texts[1].startswith("🎙️ Voice message from Camille:")
    assert texts[1].endswith("Salut, ça va ? On se voit demain.")
    status.delete.assert_awaited_once()


def test_long_transcription_is_sent_in_several_messages(monkeypatch):
    sentences = [f" Ceci est la phrase numéro {i}." for i in range(400)]
    fake_transcription(monkeypatch, *sentences)
    update, context, message, _ = make_update()

    asyncio.run(voice.handle_voice(update, context))

    parts = sent_texts(message)[1:]
    assert len(parts) > 1
    assert all(len(part) <= 4096 for part in parts)
    assert "phrase numéro 0." in parts[0] and "phrase numéro 399." in parts[-1]


def test_says_so_when_there_is_no_speech(monkeypatch):
    fake_transcription(monkeypatch)
    update, context, message, _ = make_update()

    asyncio.run(voice.handle_voice(update, context))

    assert "No speech detected" in sent_texts(message)[1]


def test_error_message_does_not_leak_details(monkeypatch):
    fake_transcription(monkeypatch, error=RuntimeError("/secret/path exploded"))
    update, context, message, _ = make_update()

    asyncio.run(voice.handle_voice(update, context))

    assert sent_texts(message)[-1].startswith("❌")
    assert "secret" not in sent_texts(message)[-1]


def test_ignores_groups_that_are_not_authorized(monkeypatch):
    fake_transcription(monkeypatch, " Bonjour.")
    update, context, message, _ = make_update("group", chat_id=GROUP_ID)

    asyncio.run(voice.handle_voice(update, context))

    message.reply_text.assert_not_awaited()


def test_transcribes_in_authorized_groups(monkeypatch):
    fake_transcription(monkeypatch, " Bonjour.")
    update, context, message, _ = make_update("supergroup", chat_id=GROUP_ID)
    authorized_groups.add(GROUP_ID)
    try:
        asyncio.run(voice.handle_voice(update, context))
    finally:
        authorized_groups.discard(GROUP_ID)

    assert sent_texts(message)[1].endswith("Bonjour.")


def test_waits_and_retries_when_telegram_asks_to_slow_down(monkeypatch):
    monkeypatch.setattr(voice.asyncio, "sleep", AsyncMock())
    message = MagicMock()
    message.reply_text = AsyncMock(side_effect=[RetryAfter(3), None])

    asyncio.run(voice.reply(message, "texte"))

    assert message.reply_text.await_count == 2
    voice.asyncio.sleep.assert_awaited_once_with(3)


def test_progress_display_shows_text_while_transcribing(monkeypatch):
    monkeypatch.setattr(voice, "PROGRESS_BURST_SECONDS", 0.01)
    update, context, message, status = make_update()

    async def transcribe(data, on_segment=None):
        on_segment(Segment(0.0, 2.0, " Début du message."))
        await asyncio.sleep(0.1)  # the rest of the audio is being decoded
        return Transcription([Segment(0.0, 2.0, " Début du message.")], 60.0, 55.0)

    monkeypatch.setattr(voice, "transcribe_voice", transcribe)

    asyncio.run(voice.handle_voice(update, context))

    shown = status.edit_text.await_args.args[0]
    assert shown.startswith(voice.STATUS_TEXT) and "Début du message." in shown


def test_no_progress_edit_when_the_result_arrives_right_away(monkeypatch):
    update, context, message, status = make_update()

    async def transcribe(data, on_segment=None):
        on_segment(Segment(0.0, 2.0, " Message court."))
        return Transcription([Segment(0.0, 2.0, " Message court.")], 2.0, 2.0)

    monkeypatch.setattr(voice, "transcribe_voice", transcribe)

    asyncio.run(voice.handle_voice(update, context))

    status.edit_text.assert_not_awaited()


def test_edited_messages_and_channel_posts_are_ignored():
    update, context, message, _ = make_update()
    update.message = None  # what Telegram sends for those updates

    asyncio.run(voice.handle_voice(update, context))

    context.bot.get_file.assert_not_awaited()
