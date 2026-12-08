import os
import sys
import tempfile
from pathlib import Path

# The settings require a token; tests never talk to Telegram.
os.environ["TELEGRAM_BOT_TOKEN"] = "test-token"
# Keep the list of authorized groups written by tests out of the project
os.environ["DATA_DIR"] = tempfile.mkdtemp(prefix="transcript-tests-")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
