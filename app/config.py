from pydantic_settings import BaseSettings


class Config(BaseSettings):
    LOGGING_LEVEL: str = "INFO"

    # A faster-whisper model name ("large-v3", "turbo"...) or a local folder
    WHISPER_MODEL: str = "large-v3"
    WHISPER_DEVICE: str = "cpu"
    WHISPER_COMPUTE_TYPE: str = "int8"
    # More is not faster: measured on the production server (i5-13500), 12
    # threads are 20% slower than 4, and no other value gains more than 3%.
    WHISPER_CPU_THREADS: int = 4

    AUDIO_LANGUAGE: str = "fr"
    # Sets the style of the transcription. This wording gives well-punctuated
    # sentences; a French prompt we tried gave long run-on sentences instead.
    AUDIO_INITIAL_PROMPT: str = "Transcription of a French voice message."
    # Names the model should spell right: people, places, brands ("Maëlle, Annecy")
    AUDIO_HOTWORDS: str = ""

    # Folder for what must survive a restart (list of authorized groups)
    DATA_DIR: str = "data"

    TELEGRAM_BOT_TOKEN: str


settings = Config(_env_file=".env", _env_file_encoding="utf-8")
