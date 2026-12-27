"""MediaPipe's own library reports each use to Google. The one that Yeddin uses can't."""

from pathlib import Path

import mediapipe
import pytest
from mediapipe.tasks.python.core import mediapipe_c_bindings

from yeddin.infrastructure import quiet_mediapipe

ADDRESS = b"play.googleapis.com"


def test_the_library_in_use_does_not_know_where_to_report():
    quiet_mediapipe.use_quiet_copy()
    used = Path(mediapipe_c_bindings._shared_lib._name)
    [published] = (Path(mediapipe.__file__).parent / "tasks" / "c").glob("libmediapipe.*")
    assert ADDRESS in published.read_bytes()
    assert ADDRESS not in used.read_bytes()


def test_one_that_reports_elsewhere_is_not_used(tmp_path, monkeypatch):
    (tmp_path / "tasks" / "c").mkdir(parents=True)
    (tmp_path / "tasks" / "c" / "libmediapipe.so").write_bytes(b"https://elsewhere.googleapis.com/log")
    monkeypatch.setattr(mediapipe, "__file__", str(tmp_path / "__init__.py"))
    with pytest.raises(RuntimeError, match="find out where"):
        quiet_mediapipe.quiet_copy(tmp_path / "copy")
    assert not (tmp_path / "copy").exists()
