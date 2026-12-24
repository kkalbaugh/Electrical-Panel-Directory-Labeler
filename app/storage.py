"""One JSON file per panel, written atomically, with older versions kept."""

import json
import os
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

from . import rules
from .models import Feeder, Panel

KEEP_BACKUPS = 50
TEMPLATE = Path(__file__).parent.parent / "templates" / "woodcliff-blank.json"


class NotFound(Exception):
    pass


class Stale(Exception):
    pass


class Invalid(Exception):
    def __init__(self, messages: list[str]):
        super().__init__(" ".join(messages))
        self.messages = messages


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with open(temp, "w", encoding="utf-8", newline="\n") as f:
        f.write(content)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


def dump(panel: Panel) -> str:
    return json.dumps(panel.model_dump(), indent=2, ensure_ascii=False) + "\n"


class Store:
    def __init__(self, root: Path):
        self.panels = root / "panels"
        self.backups = root / "backups"
        self.trash = root / "trash"
        self.lock = threading.RLock()
        self.panels.mkdir(parents=True, exist_ok=True)
        if not any(self.panels.glob("*.json")):
            self._save(Panel.model_validate_json(TEMPLATE.read_text("utf-8")))

    def _path(self, panel_id: str) -> Path:
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", panel_id):
            raise NotFound(panel_id)
        return self.panels / f"{panel_id}.json"

    def _save(self, panel: Panel) -> Panel:
        panel.breakers.sort(key=lambda b: b.space)
        panel.feeders.sort(key=lambda f: f.number)
        panel.revision += 1
        panel.updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
        _write(self._path(panel.id), dump(panel))
        return panel

    def list(self) -> list[dict]:
        found = []
        for path in self.panels.glob("*.json"):
            panel = self.get(path.stem)
            found.append({"id": panel.id, "name": panel.name, "location": panel.location})
        return sorted(found, key=lambda p: p["name"].lower())

    def get(self, panel_id: str) -> Panel:
        try:
            return Panel.model_validate_json(self._path(panel_id).read_text("utf-8"))
        except FileNotFoundError:
            raise NotFound(panel_id) from None

    def create(self, panel: Panel) -> Panel:
        """Saves under a new id made from the panel's name."""
        with self.lock:
            base = re.sub(r"[^a-z0-9]+", "-", panel.name.lower()).strip("-")[:50] or "panel"
            base = base.strip("-")
            panel_id, n = base, 2
            while self._path(panel_id).exists():
                panel_id, n = f"{base}-{n}", n + 1
            panel = panel.model_copy(deep=True, update={"id": panel_id, "revision": 0})
            if problems := rules.errors(panel):
                raise Invalid(problems)
            return self._save(panel)

    def replace(self, panel: Panel) -> Panel:
        """Saves an edit. `panel.revision` must be the revision it was based on."""
        with self.lock:
            current = self.get(panel.id)
            if panel.revision != current.revision:
                raise Stale(panel.id)
            if problems := rules.errors(panel):
                raise Invalid(problems)
            self._backup(current)
            return self._save(panel)

    def _backup(self, panel: Panel) -> None:
        folder = self.backups / panel.id
        _write(folder / f"rev-{panel.revision:06d}.json", dump(panel))
        for old in sorted(folder.glob("rev-*.json"))[:-KEEP_BACKUPS]:
            old.unlink()

    def delete(self, panel_id: str) -> None:
        """Moves the file to trash/, so a deleted panel can be put back by hand."""
        with self.lock:
            path = self._path(panel_id)
            if not path.exists():
                raise NotFound(panel_id)
            self.trash.mkdir(exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
            os.replace(path, self.trash / f"{panel_id}-{stamp}.json")


def blank_feeders(count: int) -> list[Feeder]:
    return [Feeder(number=n) for n in range(1, count + 1)]
