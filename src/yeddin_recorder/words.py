"""The recorder's own sentences. The rest, such as "Hold up an open hand", Yeddin says in the same words."""

from __future__ import annotations

import json
from pathlib import Path

from yeddin.ui.language import words

FOLDER = Path(__file__).parent / "languages"


def own(language: str) -> dict[str, str]:
    table: dict[str, str] = json.loads((FOLDER / f"{language}.json").read_text(encoding="utf-8"))
    return table


def learn() -> None:
    """Adds them to Yeddin's. Call it before the window opens."""
    for file in FOLDER.glob("*.json"):
        words(file.stem).update(own(file.stem))
