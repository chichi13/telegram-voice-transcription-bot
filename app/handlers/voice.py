import asyncio
import time
from contextlib import suppress

from telegram import Message, Update
from telegram.error import RetryAfter, TelegramError
from telegram.ext import ContextTypes

from app.logger import logger
from app.services.whisper import transcribe_voice
from app.state import authorized_groups
from app.utils.text import TELEGRAM_MAX_LENGTH, build_text, split_message

STATUS_TEXT = "📝 Transcription in progress..."

# Telegram limits how often a message can be edited
PROGRESS_INTERVAL_SECONDS = 4.0
# Segments arrive in bursts: wait for the end of a burst before displaying
PROGRESS_BURST_SECONDS = 0.3


class ProgressDisplay:
    """Shows the text transcribed so far in the status message, so that the
    start of a long voice message can be read while the rest is processed."""

    def __init__(self, status: Message):
        self._status = status
        self._loop = asyncio.get_running_loop()
        self._segments = []
        self._next_update = time.monotonic()
        self._task = None
        self._closed = False

    def on_segment(self, segment) -> None:
        """Called from the transcription thread for each new piece of text."""
        self._segments.append(segment)
        self._loop.call_soon_threadsafe(self._schedule_update)

    def _schedule_update(self) -> None:
        if not self._closed and self._task is None:
            self._task = asyncio.create_task(self._update())

    async def _update(self) -> None:
        try:
            wait = self._next_update - time.monotonic()
            await asyncio.sleep(max(PROGRESS_BURST_SECONDS, wait))
            self._next_update = time.monotonic() + PROGRESS_INTERVAL_SECONDS
            segments = list(self._segments)
            await self._show(build_text(segments))
        finally:
            self._task = None
        # Text that arrived while this update was being sent
        if not self._closed and len(self._segments) > len(segments):
            self._schedule_update()

    async def _show(self, text: str) -> None:
        if not text:
            return
        room = TELEGRAM_MAX_LENGTH - len(STATUS_TEXT) - 3
        if len(text) > room:
            text = "…" + text[-room:]
        try:
            await self._status.edit_text(f"{STATUS_TEXT}\n\n{text}")
        except TelegramError as error:
            # This display is a bonus: it must never fail the transcription
            logger.debug(f"Progress display skipped: {error}")

    async def close(self) -> None:
        """Stops the display. An update not sent yet is dropped: once the
        transcription is over, the full text is about to be sent."""
        self._closed = True
        if self._task is not None:
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task


async def reply(message: Message, text: str) -> None:
    """Replies to the voice message, waiting once if Telegram asks to slow down."""
    try:
        await message.reply_text(text, do_quote=True)
    except RetryAfter as slow_down:
        await asyncio.sleep(slow_down.retry_after)
        await message.reply_text(text, do_quote=True)


async def handle_voice(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handles voice message reception"""

    message = update.message
    if message is None:  # edited message or channel post
        return

    chat_id = update.effective_chat.id
    chat_type = update.effective_chat.type

    logger.info(f"Voice message received - Chat ID: {chat_id}")

    if chat_type in ["group", "supergroup"] and chat_id not in authorized_groups:
        logger.warning(f"Unauthorized group: {chat_id}")
        return

    try:
        status = await message.reply_text(STATUS_TEXT)

        voice_file = await context.bot.get_file(message.voice.file_id)
        data = bytes(await voice_file.download_as_bytearray())

        progress = ProgressDisplay(status)
        try:
            transcription = await transcribe_voice(data, progress.on_segment)
        finally:
            await progress.close()

        text = build_text(transcription.segments)

        with suppress(TelegramError):
            await status.delete()

        if not text:
            await reply(message, "🤷 No speech detected in this voice message.")
            return

        sender_name = message.from_user.first_name
        response_text = (
            f"🎙️ Voice message from {sender_name}:\n📝 Transcription:\n\n{text}"
        )
        for part in split_message(response_text):
            await reply(message, part)

    except Exception as e:
        logger.error(f"Error during transcription: {str(e)}", exc_info=True)
        try:
            await message.reply_text(
                "❌ Sorry, an error occurred during transcription."
            )
        except Exception as reply_error:
            logger.error(f"Unable to send error message: {reply_error}")
