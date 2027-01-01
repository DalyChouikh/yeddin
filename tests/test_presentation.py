"""Which window counts as a presentation. The titles of LibreOffice and its windows are real ones."""

import pytest

from yeddin.application.presentation import is_presentation, is_presenter_view
from yeddin.domain.ports import FrontWindow


@pytest.mark.parametrize(
    ("program", "title", "kind"),
    [
        ("soffice.bin", "Presenting: talk", ""),
        ("POWERPNT.EXE", "PowerPoint Slide Show - [talk.pptx]", "screenClass"),
        ("chrome.exe", "Plans - Google Slides - Google Chrome", ""),
        ("firefox", "Plans - Google Slides — Mozilla Firefox", ""),
        ("msedge.exe", "Plans - Google Slides and 3 more pages - Personal - Microsoft\u200b Edge", ""),
        ("Google Chrome", "talk.pdf", ""),
        ("evince", "talk.pdf", ""),
        ("SumatraPDF.exe", "talk.pdf", ""),
        ("Keynote", "", ""),
    ],
)
def test_presentations(program, title, kind):
    assert is_presentation(FrontWindow(program, title, full_screen=True, kind=kind))
    if kind != "screenClass":
        assert not is_presentation(FrontWindow(program, title, full_screen=False, kind=kind))


@pytest.mark.parametrize(
    ("program", "title", "kind"),
    [
        ("chrome.exe", "How to use Google Slides - YouTube - Google Chrome", ""),
        ("chrome.exe", "Google Slides - YouTube - Google Chrome", ""),
        ("firefox", "PowerPoint for beginners — Mozilla Firefox", ""),
        ("soffice.bin", "talk.odp \u2014 LibreOffice Impress", ""),
        ("soffice.bin", "letter.odt - LibreOffice Writer", ""),
        ("POWERPNT.EXE", "talk.pptx - PowerPoint", "PPTFrameClass"),
        ("vlc", "Presenting: a film", ""),
        ("", "", ""),
    ],
)
def test_everything_else(program, title, kind):
    assert not is_presentation(FrontWindow(program, title, full_screen=True, kind=kind))


def test_an_editor_that_fills_the_screen_of_a_mac_has_its_button_to_close():
    assert not is_presentation(FrontWindow("Keynote", "talk", full_screen=True, framed=True))
    assert is_presentation(FrontWindow("Google Chrome", "a - Google Slides", full_screen=True, framed=True))


def test_the_speakers_own_view_counts_but_isnt_what_the_audience_sees():
    window = FrontWindow("POWERPNT.EXE", "PowerPoint Presenter View - [talk]", False, "PodiumParent")
    assert is_presentation(window)
    assert is_presenter_view(window)
    assert not is_presentation(None)
