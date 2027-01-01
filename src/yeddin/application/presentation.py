"""Whether a presentation is running, told by the window in front.

It decides what swipes do and where the spotlight shows. What isn't named here counts as no presentation, and the
setting "Slides" is always there. LibreOffice's windows were looked at while it ran; the names of PowerPoint's are those
that others have reported (docs/DIFFICULTIES.md, 2027-01-01).
"""

from __future__ import annotations

import re

from yeddin.domain.ports import FrontWindow

_BROWSERS = ("chrome", "google chrome", "chromium", "msedge", "microsoft edge", "microsoft-edge", "firefox", "brave",
             "opera", "vivaldi", "safari")  # fmt: skip
#: How a page's title ends, after the document's own name.
_SITES = ("google slides", "google présentations", "canva", "prezi", "powerpoint", "microsoft powerpoint")
_FILES = (".pdf", ".pptx", ".odp")
_READERS = ("acrobat", "acrord32", "sumatrapdf", "foxit", "evince", "okular", "xreader", "atril", "zathura",
            "impressive", "pympress", "skim")  # fmt: skip
_POWERPOINT = ("powerpnt", "microsoft powerpoint")
_SHOW, _PRESENTER, _EDITOR = "screenClass", "PodiumParent", "PPTFrameClass"  # its windows on Windows
_OFFICE = re.compile(r"[-–—] LibreOffice(Dev)?( \w+)*$")  # how the titles of its ordinary windows end


def is_presenter_view(window: FrontWindow) -> bool:
    """The speaker's own screen with the notes; the audience sees another one."""
    return window.kind == _PRESENTER


def is_presentation(window: FrontWindow | None) -> bool:
    if window is None:
        return False
    program = window.program.casefold().removesuffix(".exe")
    if program.startswith(_POWERPOINT) and window.kind in (_SHOW, _PRESENTER):
        return True
    if not window.full_screen or window.kind == _EDITOR:
        return False
    if program.startswith(_BROWSERS):
        return _is_slides_page(window.title)
    shows = program.startswith((*_POWERPOINT, *_READERS, "soffice")) or program in ("keynote", "libreoffice")
    return shows and not window.framed and not _OFFICE.search(window.title)


def _is_slides_page(title: str) -> bool:
    """As in "Plans - Google Slides - Google Chrome", not as in "About Google Slides - YouTube - Google Chrome"."""
    parts = [p.strip().casefold() for p in re.split(r"\s[-–—|]\s", title.replace("\u200b", ""))]
    edge = parts[-1].startswith("microsoft edge")
    if len(parts) > 1 and parts[-1].startswith(("mozilla firefox", *_BROWSERS)):
        parts.pop()
    ends = parts[-2:] if edge else parts[-1:]  # Edge names the user's profile in between
    alone = len(parts) == 1
    return any(part.endswith(_FILES) or (not alone and part.startswith(_SITES)) for part in ends)
