"""Downloads pre-trained model files once and verifies them with a pinned SHA-256 before every use.

Connections break: what has arrived stays, and the next attempt goes on from there. Once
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
_STAYS_FREE = 200_000_000  # bytes: a computer whose disk fills up stops working as it should
#: What versions before 1.9.2 had downloaded for voice typing, up to 1.4 GB. Nothing reads it any more.
_FORMER = ("parakeet-v3", "nemotron-3.5")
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


def _pack(name: str, sha256: str, size: int) -> ModelAsset:
    source = "https://huggingface.co/TelegramMessenger/TinyASR/resolve/0b8ad96c026b90e3d47e20fa2b3d7b0c87a68239/models"
    return ModelAsset(f"TinyASR {name}", f"{source}/{name}.tzf.gz", sha256, f"tinyasr/{name}.tzf.gz", size)


#: TinyASR's packs (Telegram, Apache 2.0). Of the four with English, this one understands it best.
ENGLISH = _pack("en-ru-uk", "5215d4e6c90b9c119f1267862d83833ba5b6ea9c28c5df4ebefe4265e26f2f53", 33_400_935)
FRENCH = _pack("fr-de", "bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226", 32_274_593)
ARABIC = _pack("ar", "ab77dcb6a17fd2b4b0d0ecf1534f6b1147ab28dbabcd6e5a4c4340bdd5eeb4e3", 31_288_180)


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
    asset: ModelAsset, directory: Path, progress: ProgressCallback | None = None, timeout_s: float = 30.0
) -> Path:
    """Return the local path of ``asset``, downloading it if missing or corrupted.

    Without internet it fails at once, so that whoever asked hears of it. If the internet goes later, it waits.
    """
    path = directory / asset.filename
    with _in_use.setdefault(str(path), threading.Lock()):
        if path.is_file():
            if sha256_of(path) == asset.sha256:
                return path
            log.warning("%s failed its checksum; downloading it again", path)
        path.parent.mkdir(parents=True, exist_ok=True)
        _download_verified(asset, path, progress, timeout_s)
    return path


def look_for_room(asset: ModelAsset, directory: Path) -> None:
    """Raises DiskFullError if ``asset`` would leave too little."""
    path = directory / asset.filename
    if path.is_file():
        return
    directory.mkdir(parents=True, exist_ok=True)
    missing, free = asset.size - min(_size(_part(path)), asset.size), shutil.disk_usage(directory).free
    log.info("%.0f MB to download, %.0f MB free on the disk", missing / 1e6, free / 1e6)
    if free < (needed := missing + _STAYS_FREE):
        raise DiskFullError(f"{free / 1e6:.0f} MB are free, and {needed / 1e6:.0f} have to be", needed)


def remove_former_models(directory: Path) -> None:
    for name in _FORMER:
        if (folder := directory / name).is_dir():
            log.info("Removing %s, which isn't used any more", folder)
            shutil.rmtree(folder, ignore_errors=True)


def intact(asset: ModelAsset, directory: Path) -> bool:
    """Whether the file is there as it was published. One that isn't is taken away, to be downloaded anew."""
    path = directory / asset.filename
    if path.is_file() and sha256_of(path) != asset.sha256:
        log.warning("%s is damaged", path)
        path.unlink()
    return path.is_file()


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _download_verified(asset: ModelAsset, dest: Path, progress: ProgressCallback | None, timeout_s: float) -> None:
    log.info("Downloading %s from %s", asset.name, asset.url)
    part = _part(dest)
    under_way = False  # something has arrived this time
    tries, in_vain, said = 0, 0, ""  # since then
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
