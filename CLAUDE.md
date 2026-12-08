# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

Telegram bot that transcribes voice messages to text using faster-whisper (local Whisper inference, CPU). Supports groups and private chats. Default language is French.

## Commands

```bash
# Run the bot
python main.py

# Install dependencies
pip install -r requirements/dev.txt   # dev (includes linting, formatting, tests)
pip install -r requirements/prod.txt  # production only

# Tests (no Telegram token or Whisper model needed)
pytest

# Format and lint (activates venv internally)
bash scripts/format.sh

# Measure speed and compare settings on real voice messages
python scripts/benchmark.py ../samples --label defaults
python scripts/benchmark.py ../samples --label turbo --set WHISPER_MODEL=turbo \
    --compare benchmarks/defaults.json --show-diff
```

## Configuration

All settings via `.env` file or environment variables (loaded by pydantic-settings). `TELEGRAM_BOT_TOKEN` is required; all others have defaults. `app/config.py` is the reference, with a comment per setting. The ones that matter most:

- `WHISPER_MODEL`: faster-whisper model name (`large-v3`, `turbo`...) or local folder.
- `WHISPER_CPU_THREADS`: 4 by default. More threads were measured slower on the production server.
- `AUDIO_HOTWORDS`: names (people, places, brands) the model should spell right. Empty by default.
- `DATA_DIR`: where the list of authorized groups is saved.

Beam size and temperature fallback are constants in `app/services/whisper.py`.

## Measured, do not retry blindly

Benchmarks run on the production server (i5-13500, CPU only) on real voice messages, December 2026. Before changing a setting, re-measure with `scripts/benchmark.py` on the target machine: results on an Apple Silicon Mac did not transfer (speed, and even some texts).

- More than 4 CPU threads, `int8_float32`, beam size 1, a shorter `chunk_length` for short audio: no gain.
- Batched inference (`BatchedInferencePipeline`): 1.2x faster with turbo, but drops phrases and slipped into English once; it also prevents the progressive display.
- French initial prompt: long run-on sentences, fewer full stops. VAD `min_silence_duration_ms=500`: garbled a sentence.
- French distilled Whisper models (bofenghuang), NVIDIA Parakeet v3 and Canary v2 (onnx-asr): faster, but clearly more transcription errors on casual French; Parakeet switches to English mid-sentence.
- One Whisper encoder pass costs about 4 s on that server whatever the audio length: this is the floor for a short voice message.
- Invented endings ("Merci.", "Merci d'avoir regardé cette vidéo !"): Whisper places them after the end of the audio. `is_invented_ending` was tuned on 3 reproduced cases and 150 real segments, including recordings cut mid-word, where a real segment can end up to 1.2 s "after" the audio. Loosening it drops real speech.

## Architecture

```
main.py              → Entry point: loads the model, registers handlers, starts polling
app/config.py        → Pydantic BaseSettings (env-based config)
app/state.py         → authorized_groups, saved to DATA_DIR/authorized_groups.json
app/logger.py        → Logging setup (httpx silenced: its URLs contain the bot token)
app/handlers/
  voice.py           → Voice handler: download → transcribe → reply, progressive display
  commands.py        → /start command (greeting in DM, group authorization)
  chat.py            → ChatMemberHandler: auto-authorize/deauthorize groups on join/leave
app/services/
  whisper.py         → Model loading, audio decoding, transcription in a worker thread, invented-ending filter
app/utils/
  text.py            → Segments → text (paragraphs, hallucination filter), message splitting
scripts/benchmark.py → Speed/text comparison between settings
tests/               → pytest: text assembly, handler logic (mocked Telegram), state
```

**Key flow**: Voice message → download OGG in memory → decode to 16 kHz mono and normalise volume (PyAV, bundled with faster-whisper) → transcribe in the worker thread → assemble text → reply (several messages above Telegram's 4096-character limit).

**Concurrency**: Whisper inference is blocking. It runs in a single-worker `ThreadPoolExecutor` (`app/services/whisper.py`), so the event loop stays free and voice messages are transcribed one at a time, in order. Updates are processed concurrently (`concurrent_updates(True)`), so each voice message gets its "in progress" reply immediately. `model.transcribe()` returns a lazy generator: the actual decoding happens while iterating it, which must stay inside the worker thread.

**Progressive display**: while a long message is transcribed, `ProgressDisplay` (`app/handlers/voice.py`) edits the status message with the text so far, throttled. The final transcription is always sent as a new message.

**State**: `authorized_groups` is persisted as JSON in `DATA_DIR`. The Whisper model is loaded once at startup (`get_model()`), downloaded from Hugging Face on first run into `HF_HOME`.

## Key Libraries

- `python-telegram-bot` 21.10 — async Telegram bot framework (telegram.ext)
- `faster-whisper` 1.1.1 — CTranslate2-based Whisper inference (CPU/CUDA), also decodes audio (PyAV) and filters silence (Silero VAD)
- `pydantic-settings` 2.7.1 — typed config from env vars

## System Requirements

- Python 3.11+
- No system dependency: FFmpeg is not needed (PyAV ships its own libraries)

## Code Style

- Formatter: black (line length default 88)
- Import sorting: isort
- Linter: flake8 (max line 125, see `.flake8`)
- flake8 plugins: flake8-print, flake8-super, flake8-tidy-imports

## Docker

Dockerfile is at `docker/Dockerfile`, built from the project root (`docker build -f docker/Dockerfile .`). Base image: `python:3.11.9-slim-bullseye`, production dependencies only. `/data` is a volume holding the downloaded model (`HF_HOME=/data/huggingface`) and the authorized groups (`DATA_DIR=/data`): without a volume mounted there, both are lost with the container.
