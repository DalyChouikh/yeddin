"""Downloads pre-trained model files once and verifies them with a pinned SHA-256 before every use."""

from __future__ import annotations

import hashlib
import logging
import os
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

ProgressCallback = Callable[[int, int], None]  # (bytes_done, bytes_total or 0 if unknown)
_CHUNK = 1 << 16


@dataclass(frozen=True, slots=True)
class ModelAsset:
    name: str
    url: str
    sha256: str
    filename: str
    megabytes: int = 8


#: Google MediaPipe Hand Landmarker (float16, version 1) — palm detector + 21-keypoint landmark model.
HAND_LANDMARKER = ModelAsset(
    name="MediaPipe Hand Landmarker",
    url="https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task",
    sha256="fbc2a30080c3c557093b5ddfc334698132eb341044ccee322ccf8bcf3607cde1",
    filename="hand_landmarker.task",
)

#: Whisper small (OpenAI, MIT) with 8 bits a number, as whisper.cpp's authors give it out.
WHISPER = ModelAsset(
    name="Whisper small",
    url="https://huggingface.co/ggerganov/whisper.cpp/resolve/5359861c739e955e79d9a303bcbc70fb988958b1/ggml-small-q8_0.bin",
    sha256="49c8fb02b65e6049d5fa6c04f81f53b867b5ec9540406812c643f177317f779f",
    filename="whisper-small-q8_0.bin",
    megabytes=264,
)


class ModelStoreError(RuntimeError):
    """A model could not be downloaded or failed its integrity check."""


def ensure_model(
    asset: ModelAsset, directory: Path, progress: ProgressCallback | None = None, timeout_s: float = 30.0
) -> Path:
    """Return the local path of ``asset``, downloading it if missing or corrupted."""
    path = directory / asset.filename
    if path.is_file():
        if sha256_of(path) == asset.sha256:
            return path
        log.warning("%s failed its checksum; downloading it again", path)
    directory.mkdir(parents=True, exist_ok=True)
    _download_verified(asset, path, progress, timeout_s)
    return path


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def _download_verified(asset: ModelAsset, dest: Path, progress: ProgressCallback | None, timeout_s: float) -> None:
    log.info("Downloading %s from %s", asset.name, asset.url)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=dest.name, suffix=".part")
    tmp = Path(tmp_name)
    digest = hashlib.sha256()
    try:
        with os.fdopen(fd, "wb") as out, urllib.request.urlopen(asset.url, timeout=timeout_s) as response:  # noqa: S310 (URL comes from a pinned ModelAsset)
            total = int(response.headers.get("Content-Length") or 0)
            done = 0
            while chunk := response.read(_CHUNK):
                out.write(chunk)
                digest.update(chunk)
                done += len(chunk)
                if progress:
                    progress(done, total)
        if digest.hexdigest() != asset.sha256:
            raise ModelStoreError(f"{asset.name}: downloaded file does not match the expected SHA-256")
        tmp.replace(dest)
    except OSError as exc:  # URLError and socket timeouts are OSError subclasses
        raise ModelStoreError(f"Could not download {asset.name}: {exc}") from exc
    finally:
        tmp.unlink(missing_ok=True)  # no-op after a successful rename
