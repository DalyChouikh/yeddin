import json
import logging
import sys
from pathlib import Path

import pytest

from yeddin.core import paths
from yeddin.core.settings import CameraBackend, CameraSettings, ControlSettings, Settings, TrackingSettings


def test_missing_file_gives_defaults(tmp_path):
    assert Settings.load(tmp_path / "nope.json") == Settings()


def test_round_trip(tmp_path):
    path = tmp_path / "s.json"
    original = Settings(
        camera=CameraSettings(index=2, width=1280, height=720, backend=CameraBackend.DSHOW, mirror=False),
        tracking=TrackingSettings(min_detection_confidence=0.7),
    )
    original.save(path)
    assert Settings.load(path) == original
    assert not list(tmp_path.glob("*.tmp")), "temporary file left behind"


def test_invalid_values_fall_back_per_field(tmp_path, caplog):
    path = tmp_path / "s.json"
    path.write_text(
        json.dumps(
            {
                "camera": {"index": "zero", "width": 800, "backend": "nonsense", "mirror": 1, "unknown": 3},
                "tracking": {"max_hands": 2, "min_tracking_confidence": 0.7},  # the first is from an early version
                "extra_section": {},
            }
        )
    )
    with caplog.at_level(logging.WARNING):
        s = Settings.load(path)
    assert s.camera.index == 0
    assert s.camera.width == 800
    assert s.camera.backend is CameraBackend.AUTO
    assert s.camera.mirror is True
    assert s.tracking == TrackingSettings(min_tracking_confidence=0.7)
    assert "ignored" in caplog.text


def test_out_of_range_section_falls_back_to_defaults(tmp_path):
    path = tmp_path / "s.json"
    path.write_text(json.dumps({"tracking": {"min_tracking_confidence": 5}, "camera": {"index": 1}}))
    s = Settings.load(path)
    assert s.tracking == TrackingSettings()
    assert s.camera.index == 1


@pytest.mark.parametrize("content", ["{not json", "[1, 2]"])
def test_corrupt_file_gives_defaults(tmp_path, content):
    path = tmp_path / "s.json"
    path.write_text(content)
    assert Settings.load(path) == Settings()


@pytest.mark.parametrize(
    "kwargs",
    [{"index": -1}, {"width": 0}, {"fps": 0}, {"far_aspect": 0.1}, {"far_aspect": -1}],
)
def test_camera_validation(kwargs):
    with pytest.raises(ValueError):
        CameraSettings(**kwargs)


def test_the_file_holds_only_what_was_changed(tmp_path):
    path = tmp_path / "settings.json"
    Settings().save(path)
    assert json.loads(path.read_text()) == {"version": 2}
    Settings(control=ControlSettings(precision=0.5)).save(path)
    assert json.loads(path.read_text()) == {"version": 2, "control": {"precision": 0.5}}


def test_a_file_from_before_versions_gives_way_to_better_defaults(tmp_path):
    path = tmp_path / "settings.json"
    old = {"enabled_on_start": False, "smoothing_min_cutoff": 1.0, "smoothing_beta": 14.0, "pinch_on": 0.18}
    path.write_text(json.dumps({"control": old}))
    control = Settings.load(path).control
    assert control.enabled_on_start
    assert control.smoothing_min_cutoff == ControlSettings().smoothing_min_cutoff
    assert (control.smoothing_beta, control.pinch_on) == (14.0, 0.18), "chosen values stay"
    path.write_text(json.dumps({"version": 1, "control": {"enabled_on_start": False}}))
    assert not Settings.load(path).control.enabled_on_start, "the switch, turned off, stays off"


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The folder that holds a folder for each app, on whichever system this runs."""
    for name in ("LOCALAPPDATA", "XDG_DATA_HOME", "HOME"):
        monkeypatch.setenv(name, str(tmp_path))
    paths.data_dir.cache_clear()
    yield tmp_path / "Library" / "Application Support" if sys.platform == "darwin" else tmp_path
    paths.data_dir.cache_clear()


def _used_gestura(home):
    (home / "Gestura" / "recordings").mkdir(parents=True)
    Settings(camera=CameraSettings(zoom=1.5)).save(home / "Gestura" / "settings.json")


def test_settings_from_when_it_was_called_gestura_come_along(home):
    _used_gestura(home)
    assert Settings.load(paths.settings_file()).camera.zoom == 1.5
    assert (home / "Yeddin" / "recordings").is_dir()
    assert not (home / "Gestura").exists()


def test_they_come_along_too_while_gestura_still_runs(home, monkeypatch):
    _used_gestura(home)

    def refuse(*_):  # as Windows does when a file in the folder is open
        raise PermissionError

    monkeypatch.setattr(Path, "rename", refuse)
    assert Settings.load(paths.settings_file()).camera.zoom == 1.5


def test_but_only_once(home):
    (home / "Yeddin").mkdir(parents=True)
    _used_gestura(home)
    assert Settings.load(paths.settings_file()).camera.zoom == 1.0
    assert (home / "Gestura").exists()


@pytest.mark.parametrize("version", [{}, {"version": 1}])
def test_a_zoom_set_by_hand_stays_as_it_was(tmp_path, version):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({**version, "camera": {"zoom": 2.5}}))
    camera = Settings.load(path).camera
    assert (camera.auto_zoom, camera.zoom) == (False, 2.5)


def test_everybody_else_gets_the_automatic_one(tmp_path):
    path = tmp_path / "settings.json"
    for file in ({"version": 1, "camera": {"index": 1}}, {"camera": {"index": 1, "zoom": 1.0}}):
        path.write_text(json.dumps(file))
        assert Settings.load(path).camera.auto_zoom


def test_a_zoom_set_by_hand_once_doesnt_come_back(tmp_path):
    path = tmp_path / "settings.json"
    Settings(camera=CameraSettings(zoom=2.5, auto_zoom=True)).save(path)
    assert Settings.load(path).camera == CameraSettings(zoom=2.5, auto_zoom=True)
