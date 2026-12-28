import errno
import hashlib
import socket
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from yeddin.infrastructure import model_store
from yeddin.infrastructure.model_store import (
    ModelAsset,
    ModelStoreError,
    PausedError,
    ensure_model,
    ensure_models,
    intact,
    remove_models,
    sha256_of,
)

PAYLOAD = b"fake model bytes" * 1000


def _asset(source, digest):
    return ModelAsset(name="test", url=source.as_uri(), sha256=digest, filename="model.task")


@pytest.fixture(autouse=True)
def room(monkeypatch):
    """However full the disk is that the tests run on."""
    monkeypatch.setattr(model_store.shutil, "disk_usage", lambda _: SimpleNamespace(free=10**12))


@pytest.fixture
def source(tmp_path):
    path = tmp_path / "remote.task"
    path.write_bytes(PAYLOAD)
    return path


def test_download_verify_and_reuse(tmp_path, source):
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    calls = []
    target_dir = tmp_path / "models"
    path = ensure_model(_asset(source, digest), target_dir, progress=lambda d, t: calls.append(d))
    assert path.read_bytes() == PAYLOAD
    assert sha256_of(path) == digest
    assert calls
    assert calls[-1] == len(PAYLOAD)
    source.unlink()  # second call must not need the network/source
    assert ensure_model(_asset(source, digest), target_dir) == path


def test_checksum_mismatch_is_rejected_and_cleaned(tmp_path, source):
    target_dir = tmp_path / "models"
    with pytest.raises(ModelStoreError, match="SHA-256"):
        ensure_model(_asset(source, "0" * 64), target_dir)
    assert list(target_dir.iterdir()) == []


def test_corrupted_local_file_is_replaced(tmp_path, source):
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    target_dir = tmp_path / "models"
    target_dir.mkdir()
    (target_dir / "model.task").write_bytes(b"truncated")
    path = ensure_model(_asset(source, digest), target_dir)
    assert path.read_bytes() == PAYLOAD


def test_unreachable_source_raises(tmp_path):
    asset = ModelAsset("test", (tmp_path / "missing").as_uri(), "0" * 64, "model.task")
    with pytest.raises(ModelStoreError, match="Could not download"):
        ensure_model(asset, tmp_path / "models")


class Shaky(BaseHTTPRequestHandler):
    """Gives a third of the file at a time, then the connection breaks."""

    asked: list = []  # noqa: RUF012 - one server at a time
    ranges = True

    def do_GET(self):
        begin = int(self.headers.get("Range", "bytes=0-")[6:-1]) if self.ranges else 0
        self.asked.append(begin)
        self.send_response(206 if begin else 200)
        self.send_header("Content-Length", str(len(PAYLOAD) - begin))
        self.end_headers()
        self.wfile.write(PAYLOAD[begin : begin + len(PAYLOAD) // 3 + 1])

    def log_message(self, *args): ...


@pytest.fixture
def shaky(monkeypatch):
    monkeypatch.setattr(model_store, "_WAIT_S", 0.01)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(Shaky, "asked", [])
    server = HTTPServer(("127.0.0.1", 0), Shaky)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield ModelAsset(
        "test", f"http://127.0.0.1:{server.server_port}/", hashlib.sha256(PAYLOAD).hexdigest(), "a/b.bin", len(PAYLOAD)
    )
    server.shutdown()
    server.server_close()


def test_a_broken_download_goes_on_where_it_stopped(tmp_path, shaky):
    calls = []
    path = ensure_model(shaky, tmp_path, progress=lambda done, total: calls.append((done, total)))
    assert path.read_bytes() == PAYLOAD
    assert Shaky.asked == [0, 5334, 10668]
    assert calls[-1] == (len(PAYLOAD), len(PAYLOAD))
    assert [file.name for file in path.parent.iterdir()] == ["b.bin"]


def test_the_next_attempt_goes_on_too(tmp_path, shaky):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.bin.part").write_bytes(PAYLOAD[:9000])
    assert ensure_model(shaky, tmp_path).read_bytes() == PAYLOAD
    assert Shaky.asked[0] == 9000


def test_a_server_that_only_gives_whole_files_is_no_endless_loop(tmp_path, shaky, monkeypatch):
    monkeypatch.setattr(Shaky, "ranges", False)
    with pytest.raises(ModelStoreError, match="Could not download"):
        ensure_model(shaky, tmp_path)


@pytest.fixture
def cable(monkeypatch):
    """Pull it out, and names can't be looked up any more, as on a computer that has lost its internet."""

    class Cable:
        lookups, out = 0, False
        back_after: int | None = None  # lookups in vain

    cable, lookup = Cable(), socket.getaddrinfo

    def look_up(*args, **kwargs):
        if cable.out:
            cable.lookups += 1
            if cable.lookups == cable.back_after:
                cable.out = False
            raise socket.gaierror(11001, "getaddrinfo failed")
        return lookup(*args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", look_up)
    monkeypatch.setattr(model_store, "_LONGEST_WAIT_S", 0.02)
    return cable


def test_it_waits_until_the_internet_is_back(tmp_path, shaky, cable, caplog):
    """A friend's computer lost it after 404 MB. Nobody has to press the button again."""
    caplog.set_level("INFO")
    cable.back_after = 40

    def progress(done, total):
        cable.out = cable.out or not cable.lookups

    assert ensure_model(shaky, tmp_path, progress).read_bytes() == PAYLOAD
    assert (cable.lookups, Shaky.asked) == (40, [0, 5334, 10668])
    assert sum("getaddrinfo" in line for line in caplog.messages) == 1, "a night without internet fills no log"


def test_also_between_two_files(tmp_path, shaky, cable):
    second = replace(shaky, filename="a/c.bin")
    cable.back_after = 10

    def progress(done, total):
        cable.out = cable.out or (done == len(PAYLOAD) and not cable.lookups)

    ensure_models((shaky, second), tmp_path, progress)
    assert (tmp_path / "a" / "c.bin").read_bytes() == PAYLOAD
    assert cable.lookups == 10


def test_who_asks_without_internet_hears_it_at_once(tmp_path, shaky, cable):
    cable.out = True
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.bin.part").write_bytes(PAYLOAD[:9000])
    with pytest.raises(ModelStoreError, match="getaddrinfo"):
        ensure_models((shaky,), tmp_path, lambda done, total: None)
    assert (cable.lookups, (tmp_path / "a" / "b.bin.part").stat().st_size) == (1, 9000)


@pytest.mark.parametrize("quits", [True, False], ids=["quit", "stopped"])
def test_while_it_waits_it_can_be_ended(tmp_path, shaky, cable, monkeypatch, quits):
    class NoMoreError(Exception): ...

    monkeypatch.setattr(model_store, "_LONGEST_WAIT_S", 60)
    monkeypatch.setattr(model_store, "_WAIT_S", 60)
    monkeypatch.setattr(model_store, "_ASK_S", 0.01)
    asked = []

    def progress(done, total):
        cable.out = True
        asked.append((done, total))
        if len(asked) == 5:
            raise PausedError if quits else NoMoreError

    begun = time.monotonic()
    with pytest.raises(PausedError if quits else NoMoreError):
        ensure_model(shaky, tmp_path, progress)
    assert time.monotonic() - begun < 10
    assert asked == [(5334, len(PAYLOAD))] * 5
    assert [part.stat().st_size for part in (tmp_path / "a").iterdir()] == ([5334] if quits else [])


def test_a_server_that_refuses_is_not_asked_for_ever(tmp_path, shaky, monkeypatch):
    give = Shaky.do_GET

    def refuse(self):
        if not self.asked:
            return give(self)
        self.asked.append("refused")
        return self.send_error(403)

    monkeypatch.setattr(Shaky, "do_GET", refuse)
    with pytest.raises(ModelStoreError, match="403"):
        ensure_model(shaky, tmp_path)
    assert Shaky.asked == [0, *["refused"] * 3]


def test_a_full_disk_is_said_and_not_left_full(tmp_path, shaky):
    def progress(done, total):
        if done > 9000:
            raise OSError(errno.ENOSPC, "No space left on device")

    with pytest.raises(model_store.DiskFullError):
        ensure_model(shaky, tmp_path, progress)
    assert not list((tmp_path / "a").iterdir())


def test_nothing_is_downloaded_onto_a_disk_that_it_would_fill(tmp_path, shaky, monkeypatch):
    free = model_store._STAYS_FREE + len(PAYLOAD) - 1
    monkeypatch.setattr(model_store.shutil, "disk_usage", lambda _: SimpleNamespace(free=free))
    with pytest.raises(model_store.DiskFullError) as told:
        ensure_models((shaky,), tmp_path, lambda done, total: None)
    assert (told.value.needed, Shaky.asked) == (free + 1, [])
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "b.bin.part").write_bytes(PAYLOAD[:9000])
    ensure_models((shaky,), tmp_path, lambda done, total: None)
    assert Shaky.asked[0] == 9000, "only what is still to come needs room"
    monkeypatch.setattr(model_store.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    ensure_models((shaky,), tmp_path, lambda done, total: None)


def test_what_nobody_wants_any_more_leaves_nothing(tmp_path, shaky):
    class NoMoreError(Exception): ...

    def progress(done, total):
        raise NoMoreError

    with pytest.raises(NoMoreError):
        ensure_model(shaky, tmp_path, progress)
    assert not list((tmp_path / "a").iterdir())


def test_several_files_count_together(tmp_path, source):
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    assets = tuple(ModelAsset("test", source.as_uri(), digest, f"m/{n}.bin", len(PAYLOAD)) for n in range(3))
    calls = []
    ensure_models(assets, tmp_path, lambda done, total: calls.append((done, total)))
    assert calls[-1] == (3 * len(PAYLOAD), 3 * len(PAYLOAD))
    assert [done for done, _ in calls] == sorted(done for done, _ in calls)
    assert intact(assets, tmp_path)
    (tmp_path / "m" / "1.bin").write_bytes(b"damaged")
    assert not intact(assets, tmp_path)
    assert not (tmp_path / "m" / "1.bin").exists()  # to be downloaded again


def test_a_download_that_yeddins_end_interrupts_keeps_what_it_has(tmp_path, shaky):
    def progress(done, total):
        if done > 9000:
            raise PausedError

    with pytest.raises(PausedError):
        ensure_model(shaky, tmp_path, progress)
    part = (tmp_path / "a" / "b.bin.part").stat().st_size
    assert 0 < part < len(PAYLOAD)
    Shaky.asked.clear()
    assert ensure_model(shaky, tmp_path).read_bytes() == PAYLOAD
    assert Shaky.asked[0] == part


def test_a_removed_model_leaves_nothing_and_the_others_stay(tmp_path, shaky):
    ensure_model(shaky, tmp_path)
    (tmp_path / "a" / "made from it").touch()
    (tmp_path / "hand_landmarker.task").touch()
    (tmp_path / "c").mkdir()
    remove_models((shaky,), tmp_path)
    assert {path.name for path in tmp_path.iterdir()} == {"hand_landmarker.task", "c"}
    remove_models((shaky,), tmp_path)


class Stuck(BaseHTTPRequestHandler):
    """Gives half of the file, and the rest only when it may."""

    begun = may = threading.Event()

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Length", str(len(PAYLOAD)))
        self.end_headers()
        self.wfile.write(PAYLOAD[: len(PAYLOAD) // 2])
        self.wfile.flush()
        self.begun.set()
        self.may.wait(10)
        self.wfile.write(PAYLOAD[len(PAYLOAD) // 2 :])

    def log_message(self, *args): ...


def test_a_download_keeps_only_those_waiting_who_want_the_same_file(tmp_path, source, monkeypatch):
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(Stuck, "may", threading.Event())
    monkeypatch.setattr(Stuck, "begun", threading.Event())
    server = HTTPServer(("127.0.0.1", 0), Stuck)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    digest = hashlib.sha256(PAYLOAD).hexdigest()
    speech = ModelAsset("speech", f"http://127.0.0.1:{server.server_port}/", digest, "speech/model.onnx", len(PAYLOAD))
    models, done = tmp_path / "models", []
    both = [threading.Thread(target=lambda: done.append(ensure_model(speech, models))) for _ in range(2)]
    for thread in both:
        thread.start()
    try:
        assert Stuck.begun.wait(5)
        camera = threading.Thread(target=ensure_model, args=(_asset(source, digest), models), daemon=True)
        camera.start()
        camera.join(5)
        assert not camera.is_alive(), "the hand model, which the camera needs"
        assert done == []
    finally:
        Stuck.may.set()
        for thread in both:
            thread.join(5)
        server.shutdown()
        server.server_close()
    assert [path.read_bytes() for path in done] == [PAYLOAD, PAYLOAD]
