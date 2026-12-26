"""Which of two versions of Yeddin is the newer one."""

from __future__ import annotations

import re

_VERSION = re.compile(r"v?([0-9]{1,5})\.([0-9]{1,5})\.([0-9]{1,5})(-[0-9A-Za-z.]+)?")


def finished_version(tag: object) -> str:
    """The number in a release's tag, "1.5.1" for "v1.5.1". Empty for a trial version and for anything else."""
    match = _VERSION.fullmatch(tag) if isinstance(tag, str) else None
    return tag.removeprefix("v") if isinstance(tag, str) and match and not match[4] else ""


def is_newer(version: str, than: str) -> bool:
    """A finished version is newer than its own trials: 1.5.0 than 1.5.0-beta.1. What can't be read is never newer."""
    new, old = _VERSION.fullmatch(version), _VERSION.fullmatch(than)
    if new is None or old is None:
        return False
    numbers, former = tuple(map(int, new.group(1, 2, 3))), tuple(map(int, old.group(1, 2, 3)))
    return numbers > former or (numbers == former and new[4] is None and old[4] is not None)
