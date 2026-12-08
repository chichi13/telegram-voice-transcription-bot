import json
import os
from pathlib import Path

from app.config import settings
from app.logger import logger


class AuthorizedGroups:
    """Groups where the bot is activated, saved on disk so that the list
    survives a restart (voice messages would otherwise be ignored until
    someone sends /start again)."""

    def __init__(self, path: Path):
        self._path = path
        self._ids = self._load()

    def __contains__(self, chat_id: int) -> bool:
        return chat_id in self._ids

    def add(self, chat_id: int) -> None:
        if chat_id not in self._ids:
            self._ids.add(chat_id)
            self._save()

    def discard(self, chat_id: int) -> None:
        if chat_id in self._ids:
            self._ids.discard(chat_id)
            self._save()

    def _load(self) -> set[int]:
        try:
            ids = set(json.loads(self._path.read_text()))
        except FileNotFoundError:
            return set()
        except (ValueError, TypeError) as error:
            logger.error(f"Unreadable {self._path}, starting with no group: {error}")
            return set()
        logger.info(f"{len(ids)} authorized group(s) loaded from {self._path}")
        return ids

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        # Write next to the file then swap, so a crash never leaves it half-written
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(json.dumps(sorted(self._ids)))
        os.replace(temporary, self._path)


authorized_groups = AuthorizedGroups(Path(settings.DATA_DIR) / "authorized_groups.json")
