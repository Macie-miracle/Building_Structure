"""Project file: documented JSON format with version history and autosave.

File layout (see docs/project-file-format.md)::

    myproject.rcs.json             current version
    myproject.rcs.json.history/    previous versions, one file per save (timestamped)
    myproject.rcs.json.autosave.json   autosave written when there are unsaved changes
"""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import time

from ..model.project import Project


def _dumps(project: Project) -> str:
    return json.dumps(project.to_dict(), indent=2, ensure_ascii=False, sort_keys=False)


def save(project: Project, path: str | os.PathLike, *, keep_history: int = 50) -> Path:
    """Save atomically; the previous version is moved into the history folder."""
    path = Path(path)
    text = _dumps(project)
    if path.exists() and keep_history:
        old = path.read_text(encoding="utf-8")
        if old != text:
            hist = path.with_name(path.name + ".history")
            hist.mkdir(exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
            (hist / f"{stamp}.json").write_text(old, encoding="utf-8")
            versions = sorted(hist.glob("*.json"))
            for v in versions[:-keep_history]:
                v.unlink()
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)
    auto = autosave_path(path)
    if auto.exists():
        auto.unlink()
    return path


def load(path: str | os.PathLike) -> Project:
    with open(path, encoding="utf-8") as fh:
        return Project.from_dict(json.load(fh))


def history(path: str | os.PathLike) -> list[Path]:
    path = Path(path)
    hist = path.with_name(path.name + ".history")
    return sorted(hist.glob("*.json")) if hist.exists() else []


def restore(path: str | os.PathLike, version: Path) -> Project:
    """Load an older version (does not overwrite the current file until saved)."""
    return load(version)


def autosave_path(path: str | os.PathLike) -> Path:
    path = Path(path)
    return path.with_name(path.name + ".autosave.json")


class Autosaver:
    """Call :meth:`tick` periodically (e.g. from the UI event loop). Writes an
    autosave file when the project changed and ``interval`` seconds passed."""

    def __init__(self, project: Project, path: str | os.PathLike, interval: float = 120.0):
        self.project = project
        self.path = Path(path)
        self.interval = interval
        self._last_hash = self._hash()
        self._last_time = time.monotonic()

    def _hash(self) -> str:
        return hashlib.sha256(_dumps(self.project).encode()).hexdigest()

    @property
    def dirty(self) -> bool:
        return self._hash() != self._last_hash

    def tick(self, force: bool = False) -> bool:
        if not force and time.monotonic() - self._last_time < self.interval:
            return False
        self._last_time = time.monotonic()
        h = self._hash()
        if h == self._last_hash and not force:
            return False
        autosave_path(self.path).write_text(_dumps(self.project), encoding="utf-8")
        self._last_hash = h
        return True
