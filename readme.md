# Telegram Voice Transcription Bot

A Telegram bot that automatically transcribes voice messages into text using OpenAI's Whisper model.

## Features

- Automatic transcription of voice messages to text
- Support for both groups and private conversations
- Automatic activation when added to a group
- Runs fully locally: the audio never leaves the machine
- Long voice messages: the text appears progressively, and is split over several messages when needed
- Groups stay activated after a restart

## Prerequisites

- Python 3.11+
- A Telegram bot token (obtained from [@BotFather](https://t.me/botfather))

## Installation

### Using Docker (recommended)

1. Clone the repository:

```bash
git clone https://github.com/[your-username]/telegram-voice-transcription-bot.git
cd telegram-voice-transcription-bot
```

2. Build and run the container, with your Telegram token and a volume for `/data`
   (it keeps the downloaded Whisper model and the list of activated groups):

```bash
docker build -f docker/Dockerfile -t voice-transcription-bot .
docker run -d -e TELEGRAM_BOT_TOKEN=your-token-here -v transcript-data:/data voice-transcription-bot
```

### Manual Installation

1. Clone the repository:

```bash
git clone https://github.com/[your-username]/telegram-voice-transcription-bot.git
cd telegram-voice-transcription-bot
```

2. Install dependencies:

```bash
pip install -r requirements/dev.txt
# Or for production
pip install -r requirements/prod.txt
```

3. Configure your environment:
   - Create a `.env` file in the project root directory
   - Add your Telegram bot token:
     ```bash
     TELEGRAM_BOT_TOKEN=your-token-here

     ```
   - Everything else is optional. The most useful settings (see `app/config.py` for the full list):
     ```bash
     LOGGING_LEVEL=INFO          # DEBUG, INFO, WARNING, ERROR
     WHISPER_MODEL=large-v3      # Model name, local folder or Hugging Face repository
     WHISPER_DEVICE=cpu          # cpu, cuda
     WHISPER_COMPUTE_TYPE=int8   # int8, float16, float32
     WHISPER_CPU_THREADS=4       # More threads is not faster (measured)
     AUDIO_LANGUAGE=fr           # Language code (en, fr, es, etc.)
     AUDIO_HOTWORDS=             # Names or brands the model should recognise
     DATA_DIR=data               # Where the list of activated groups is saved
     ```

4. Run the bot:

```bash
python main.py
```

## Usage

1. Start a private conversation with the bot or add it to a group

2. In private conversation:
   - Send a voice message
   - The bot will automatically transcribe the message

3. In group:
   - Add the bot to the group
   - The bot activates automatically
   - Send a voice message
   - The bot will reply with the transcription

## Technologies Used

- [python-telegram-bot](https://python-telegram-bot.org/) - Framework for Telegram bots
- [faster-whisper](https://github.com/SYSTRAN/faster-whisper) - Optimized implementation of Whisper
