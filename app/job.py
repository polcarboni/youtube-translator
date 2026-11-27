"""Small persistent key/value store for one video (job.json).

Stages use it to share facts across separate runs, e.g.:
    job["source_lang"] = "en"        # written by transcribe
    src = job["source_lang"]         # read by translate in a later run
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class Job:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.data: dict[str, Any] = {}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)  # atomic: never leaves a half-written job.json

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def __getitem__(self, key: str) -> Any:
        if key not in self.data:
            raise KeyError(f"'{key}' not in {self.path} - has the stage that sets it run?")
        return self.data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self.data[key] = value
        self.save()

    def mark_done(self, stage: str) -> None:
        self.data.setdefault("done", [])
        if stage not in self.data["done"]:
            self.data["done"].append(stage)
        self.save()