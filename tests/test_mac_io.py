"""Mouse, keys and shortcut on a Mac."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

if sys.platform != "darwin":
    pytest.skip("Mac only", allow_module_level=True)

from yeddin.domain.ports import MouseButton
from yeddin.infrastructure.mac import Clicks

LEFT, RIGHT = MouseButton.LEFT, MouseButton.RIGHT


def test_clicks_in_a_row_are_counted():
    clicks = Clicks()
    assert [clicks.press(LEFT, 10, 10, t) for t in (0.0, 0.3, 0.6, 0.9)] == [1, 2, 3, 1]
    assert clicks.press(LEFT, 10, 10, 2.0) == 1, "too late"
    assert clicks.press(LEFT, 30, 10, 2.1) == 1, "somewhere else"
    assert clicks.press(RIGHT, 30, 10, 2.2) == 1, "the other button"


@pytest.fixture(scope="module")
def desktop(tmp_path_factory):
    if not os.environ.get("YEDDIN_DESKTOP_TESTS"):
        pytest.skip("moves the mouse; set YEDDIN_DESKTOP_TESTS=1 to run it")
    env = {k: v for k, v in os.environ.items() if k not in {"QT_QPA_PLATFORM", "QT_QUICK_BACKEND"}}
    script = Path(__file__).with_name("mac_desktop.py")
    pictures = os.environ.get("YEDDIN_PICTURES") or str(tmp_path_factory.mktemp("pictures"))
    ended = subprocess.run(  # noqa: S603
        [sys.executable, str(script), pictures, "-AppleLanguages", "(fr)"],
        capture_output=True,
        text=True,
        env=env,
        timeout=90,
        check=False,
    )
    print(ended.stdout, ended.stderr[-3000:])
    assert ended.returncode == 0
    said = json.loads(ended.stdout.splitlines()[-1])
    if "refused" in said:
        pytest.skip(f"this Mac doesn't let the tests move the mouse: {said['refused']}")
    return said


def test_the_cursor_reaches_every_corner(desktop):
    for wanted, reached in desktop["places"]:
        assert reached == pytest.approx(wanted, abs=1.5)


def test_clicks_reach_the_program(desktop):
    clicks = [e[0] for e in desktop["double click"]]
    assert clicks[:2] == ["press", "release"]
    assert clicks[-2:] == ["double", "release"]
    assert [e[:2] for e in desktop["right click"]] == [["press", "RightButton"], ["release", "RightButton"]]
    kinds = [e[0] for e in desktop["drag"]]
    assert (kinds[0], kinds[-1]) == ("press", "release")
    assert "drag" in kinds


def test_the_wheel_turns_the_right_way(desktop):
    assert sum(e[1] for e in desktop["wheel up"]) == pytest.approx(100, abs=2)
    assert sum(e[1] for e in desktop["wheel down"]) == pytest.approx(-200, abs=2)


def test_the_keys_and_the_shortcut(desktop):
    assert desktop["pages"] == [["key", "Key_PageDown"], ["key", "Key_PageUp"]]
    assert desktop["shortcut registered"]
    assert desktop["shortcut"] == 1


def test_the_apps_own_menu_can_be_named(desktop):
    assert desktop["menu"] == ["Services", "Masquer les autres"]
    ours, of_qt = desktop["languages"]
    assert ours[0] == "fr", "the language that is set for this program alone"
    assert of_qt[0] != "fr", "Qt knows it now too: mac.languages() isn't needed any more"


def test_the_overlay_floats_above_everything(desktop):
    assert set(desktop["overlay levels"]) == {25}


def test_macos_says_whether_the_camera_is_allowed():
    from yeddin.infrastructure.mac import Access, Device, access_to

    assert all(access_to(device) in set(Access) for device in Device)


def test_asking_again_takes_no_permission_back(monkeypatch):
    from yeddin.infrastructure import mac

    def never(*_, **__):
        raise AssertionError("the entry was removed")

    monkeypatch.setattr(mac, "may_control", lambda: True)
    monkeypatch.setattr(mac.sys, "frozen", True, raising=False)
    monkeypatch.setattr(mac.subprocess, "run", never)
    assert mac.ask_for_control()


def test_the_app_and_its_permission_have_one_name():
    from yeddin.infrastructure.mac import BUNDLE

    spec = Path(__file__).parents[1] / "installer" / "yeddin.spec"
    assert f'bundle_identifier="{BUNDLE}"' in spec.read_text(encoding="utf-8")
