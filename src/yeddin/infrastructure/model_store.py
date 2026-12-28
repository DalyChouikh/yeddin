"""Downloads pre-trained model files once and verifies them with a pinned SHA-256 before every use.

Speech models are large, and connections break: what has arrived stays, and the next attempt goes on from there. Once
something has arrived, it waits for the internet to come back, however long that takes.
"""

from __future__ import annotations

import errno
import hashlib
import logging
import shutil
import threading
import time
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError

log = logging.getLogger(__name__)

#: (bytes_done, bytes_total or 0 if unknown). It is also asked while nothing arrives, and may raise to end the download.
ProgressCallback = Callable[[int, int], None]
_CHUNK = 1 << 16
_AGAIN = 3  # times in a row that a server answers and gives nothing, once something has arrived
_WAIT_S, _LONGEST_WAIT_S = 2.0, 15.0  # between two attempts: twice as long each time
_ASK_S = 0.2  # how soon a download that waits ends when nobody wants it any more
_STAYS_FREE = 1_000_000_000  # bytes: a computer whose disk fills up stops working as it should
#: One for each file: who gives up and asks again must not meet the first attempt. Other files don't wait for it, since
#: a download takes minutes, and the camera needs only the hand model.
_in_use: dict[str, threading.Lock] = {}


@dataclass(frozen=True, slots=True)
class ModelAsset:
    name: str
    url: str
    sha256: str
    filename: str  # may name a folder too
    size: int = 0  # in bytes


#: Google MediaPipe Hand Landmarker (float16, version 1) — palm detector + 21-keypoint landmark model.
HAND_LANDMARKER = ModelAsset(
    name="MediaPipe Hand Landmarker",
    url="https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    sha256="fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    filename="hand_landmarker.task",
    size=7_819_105,
)


def _files(folder: str, source: str, files: dict[str, tuple[str, int]]) -> tuple[ModelAsset, ...]:
    """All files of one speech model, from Hugging Face: with each its SHA-256 and its size."""
    return tuple(
        ModelAsset(f"{folder}'s {name}", f"https://huggingface.co/{source}/{name}", sha256, f"{folder}/{name}", size)
        for name, (sha256, size) in files.items()
    )


#: Parakeet TDT 0.6b v3 (NVIDIA, CC BY 4.0) with 8 bits a number, as sherpa-onnx's author gives it out.
PARAKEET = _files(
    "parakeet-v3",
    "csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8/resolve/1b9656b62082e659d631466eedad15e7fa75b2e0",
    {
        "tokens.txt": ("d58544679ea4bc6ac563d1f545eb7d474bd6cfa467f0a6e2c1dc1c7d37e3c35d", 93_939),
        "joiner.int8.onnx": ("cbd02f3696e9944970111fb439d9c3fd365a80374565f13f2b9c7007d253fc98", 6_355_277),
        "decoder.int8.onnx": ("0222a86147299d4dee90edf95b6d13827edb42ad8b7c9cf0b2582f030937c0b5", 11_845_274),
        "encoder.int8.onnx": ("75746d7d8c3c386eb12e4a853f97bc821c577f2635aba078777ed3466c5dfd2f", 653_312_901),
    },
)

#: Nemotron 3.5 ASR streaming 0.6b (NVIDIA, OpenMDW 1.1), made smaller by the same person.
NEMOTRON = _files(
    "nemotron-3.5",
    "csukuangfj2/sherpa-onnx-nemotron-3.5-asr-streaming-0.6b-560ms-int8-2026-06-11/resolve/"
    "ab43d895f5985b1bbab8b6eac8607fcdc05343f3",
    {
        "tokens.txt": ("729cc103155bafa785f9cd45746cd41cabe97eab7182fc04d594129587958f8a", 131_440),
        "joiner.int8.onnx": ("4101c7c679a0bc30483794b27a059e34e79232aa2068d78d51231a22c8b0d7ce", 9_504_438),
        "decoder.int8.onnx": ("19f9c98fc6d0a2c33a65a43b36fdb2e914c26c0aa9764be3aebc502a1e982fb0", 14_978_075),
        "encoder.int8.onnx": ("012e9321373af99021415e0b0eb3ec827b4be3153be6f30d9b448fe65e896e68", 657_601_403),
    },
)


class ModelStoreError(RuntimeError):
    """A model could not be downloaded or failed its integrity check."""


class DamagedError(ModelStoreError):
    """A file that comes with Yeddin is missing, or isn't what it was."""


class DiskFullError(ModelStoreError):
    """There is no room for the file. Either nothing was downloaded, or what had arrived is gone again."""

    def __init__(self, message: str, needed: int = 0) -> None:
        super().__init__(message)
        self.needed = needed  # bytes that have to be free, if that is known


class PausedError(Exception):
    """For ``progress`` to raise: the download ends here, and what has arrived is kept for the next time."""


class _WrongFileError(ModelStoreError):
    """All of it has arrived, and it isn't what was published."""


def ensure_model(
    asset: ModelAsset,
    directory: Path,
    progress: ProgressCallback | None = None,
    timeout_s: float = 30.0,
    *,
    under_way: bool = False,
) -> Path:
    """Return the local path of ``asset``, downloading it if missing or corrupted.

    Without internet it fails at once, so that whoever asked hears of it. If the internet goes while it is
    ``under_way``, it waits.
    """
    path = directory / asset.filename
    with _in_use.setdefault(str(path), threading.Lock()):
        if path.is_file():
            if sha256_of(path) == asset.sha256:
                return path
            log.warning("%s failed its checksum; downloading it again", path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _download_verified(asset, path, progress, timeout_s, under_way)
    return path


def ensure_models(assets: tuple[ModelAsset, ...], directory: Path, progress: ProgressCallback) -> None:
    """All files of one model, if there is room for them. ``progress`` counts them together."""
    _look_for_room(assets, directory)
    total, before, under_way = sum(asset.size for asset in assets), 0, False

    def moved(done: int, _: int) -> None:
        nonlocal under_way
        under_way = True
        progress(before + done, total)

    for asset in assets:
        ensure_model(asset, directory, moved, under_way=under_way)
        before += asset.size


def _look_for_room(assets: tuple[ModelAsset, ...], directory: Path) -> None:
    files = ((directory / asset.filename, asset.size) for asset in assets)
    missing = sum(size - min(_size(_part(path)), size) for path, size in files if not path.is_file())
    if not missing:
        return
    directory.mkdir(parents=True, exist_ok=True)
    free, needed = shutil.disk_usage(directory).free, missing + _STAYS_FREE
    log.info("%.0f MB to download, %.0f MB free on the disk", missing / 1e6, free / 1e6)
    if free < needed:
        raise DiskFullError(f"{free / 1e6:.0f} MB are free, and {needed / 1e6:.0f} have to be", needed)


def remove_models(assets: tuple[ModelAsset, ...], directory: Path) -> None:
    """All files of a model that has a folder of its own, also those that were made from them."""
    for folder in {(directory / asset.filename).parent for asset in assets} - {directory}:
        if folder.is_dir():
            shutil.rmtree(folder)


def intact(assets: tuple[ModelAsset, ...], directory: Path) -> bool:
    """Whether every file is there as it was published. One that isn't is taken away, to be downloaded anew."""
    whole = True
    for path, asset in ((directory / asset.filename, asset) for asset in assets):
        if path.is_file() and sha256_of(path) != asset.sha256:
            log.warning("%s is damaged", path)
            path.unlink()
        whole = whole and path.is_file()
    return whole


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _download_verified(
    asset: ModelAsset, dest: Path, progress: ProgressCallback | None, timeout_s: float, under_way: bool
) -> None:
    log.info("Downloading %s from %s", asset.name, asset.url)
    part = _part(dest)
    tries, in_vain, said = 0, 0, ""  # since something has arrived
    try:
        while True:
            before = _size(part)
            try:
                _download_rest(asset, part, progress, timeout_s)
                break
            except (OSError, HTTPException) as exc:  # URLError and timeouts are OSErrors
                if getattr(exc, "errno", None) == errno.ENOSPC:
                    raise DiskFullError(f"No room for {asset.name}") from exc
                if _size(part) > before:
                    under_way, tries, in_vain, said = True, 0, 0, ""
                elif not _no_connection(exc):
                    in_vain += 1
                if not under_way or in_vain >= _AGAIN:
                    raise ModelStoreError(f"Could not download {asset.name}: {exc}") from exc
                if said != str(exc):  # not every time: it may be a whole night
                    said = str(exc)
                    log.info("%s: %s; %d bytes are there, trying again", asset.name, exc, _size(part))
                _wait(min(_WAIT_S * 2**tries, _LONGEST_WAIT_S), lambda: progress and progress(_size(part), asset.size))
                tries = min(tries + 1, 10)
        if sha256_of(part) != asset.sha256:
            raise _WrongFileError(f"{asset.name}: downloaded file does not match the expected SHA-256")
        part.replace(dest)
        log.info("%s is there", asset.name)
    except ModelStoreError as exc:
        if isinstance(exc, (_WrongFileError, DiskFullError)) or not _size(part):
            part.unlink(missing_ok=True)
        raise
    except PausedError:
        raise
    except Exception:  # the user doesn't want it any more
        part.unlink(missing_ok=True)
        raise


def _no_connection(exc: Exception) -> bool:
    """Whether the internet is the reason, which comes back, and not what a server answers or a disk refuses."""
    return isinstance(exc, (URLError, TimeoutError, ConnectionError)) and not isinstance(exc, HTTPError)


def _wait(seconds: float, ask: Callable[[], object]) -> None:
    end = time.monotonic() + seconds
    while (left := end - time.monotonic()) > 0:
        ask()
        time.sleep(min(left, _ASK_S))


def _download_rest(asset: ModelAsset, part: Path, progress: ProgressCallback | None, timeout_s: float) -> None:
    done = _size(part)
    if asset.size and done >= asset.size:
        return
    request = urllib.request.Request(asset.url, headers={"Range": f"bytes={done}-"} if done else {})  # noqa: S310 (URL comes from a pinned ModelAsset)
    with urllib.request.urlopen(request, timeout=timeout_s) as response:  # noqa: S310
        if done and getattr(response, "status", None) != 206:  # it gives the whole file only
            done = 0
        if done:
            log.info("%s: going on after %d bytes", asset.name, done)
        total = done + int(response.headers.get("Content-Length") or 0)
        with part.open("ab" if done else "wb") as out:
            while chunk := response.read(_CHUNK):
                out.write(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
    if done < total:
        raise OSError(f"the connection broke after {done} of {total} bytes")


def _part(path: Path) -> Path:
    """Where the file is until all of it has arrived."""
    return path.with_name(path.name + ".part")


def _size(path: Path) -> int:
    return path.stat().st_size if path.is_file() else 0
