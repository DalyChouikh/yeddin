"""Builds the engine of voice typing, TinyASR (Telegram, Apache 2.0), for the three systems from its published source.

    pip install ziglang==0.17.1 cargo-zigbuild==0.25.1
    rustup toolchain install 1.97.0 --profile minimal --target x86_64-pc-windows-gnu,aarch64-apple-darwin
    python installer/speech_engine.py

It runs on Linux with git and Rust, and gives the same files to the last byte wherever it does. GitHub builds them once
more whenever they change, and compares (.github/workflows/speech-engine.yml).
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE, BUILT = ROOT / "build" / "tinyasr", ROOT / "build" / "tinyasr-built"
TARGET = ROOT / "src" / "yeddin" / "infrastructure" / "native"
REPOSITORY = "https://github.com/dkaraush/tinyasr"
COMMIT = "c2e03f26442ab2e4b9e14c3919a85eede2f86d84"  # 2026-12-29, the first under Apache 2.0
RUST = "1.97.0"
#: The library's name, the system with the oldest version that it runs on, and what its linker has to know.
SYSTEMS = (
    ("libtinyasr.so", "x86_64-unknown-linux-gnu.2.28", ""),
    ("tinyasr.dll", "x86_64-pc-windows-gnu", ""),
    ("libtinyasr.dylib", "aarch64-apple-darwin", "-C link-arg=-Wl,-install_name,@rpath/libtinyasr.dylib"),
)
MAC = "11.0"
_SIGNATURE, _ID, _PAGE = 0x1D, 0x1B, 4096


def get_source() -> None:
    """The program alone: the repository also holds a gigabyte of speech models."""
    shutil.rmtree(SOURCE, ignore_errors=True)
    SOURCE.mkdir(parents=True)
    for command in (
        ("init", "-q"),
        ("sparse-checkout", "set", "--no-cone", "/Cargo.toml", "/src/", "/LICENSE"),
        ("fetch", "-q", "--depth=1", "--filter=blob:none", REPOSITORY, COMMIT),
        ("checkout", "-q", "FETCH_HEAD"),
    ):
        subprocess.run(["git", "-C", str(SOURCE), *command], check=True)  # noqa: S603, S607


def build(what: tuple[str, str, str]) -> bytes:
    name, system, for_the_linker = what
    flags = f"--remap-path-prefix={SOURCE}=tinyasr -C strip=symbols {for_the_linker}"
    env = os.environ | {"RUSTFLAGS": flags, "MACOSX_DEPLOYMENT_TARGET": MAC, "RUSTUP_TOOLCHAIN": RUST}
    command = f"cargo-zigbuild rustc --release --features c-api --lib --crate-type cdylib --target {system}"
    subprocess.run([*command.split(), "--target-dir", str(BUILT / name)], check=True, cwd=SOURCE, env=env)  # noqa: S603
    (made,) = (BUILT / name / system.removesuffix(".2.28") / "release").glob(name)
    return made.read_bytes()


def without_its_date(name: str, library: bytes) -> bytes:
    """Windows' libraries say when they were built, and a Mac's have a number of their own."""
    data = bytearray(library)
    if name.endswith(".dll"):
        struct.pack_into("<I", data, struct.unpack_from("<I", data, 0x3C)[0] + 8, 0)
    if name.endswith(".dylib"):
        at, places = 32, {}
        for _ in range(struct.unpack_from("<I", data, 16)[0]):
            command, size = struct.unpack_from("<II", data, at)
            places[command] = at + 8
            at += size
        data[places[_ID] : places[_ID] + 16] = hashlib.sha256(name.encode()).digest()[:16]
        # The first page has changed, so its checksum in the signature has to. The signature names nobody.
        signature = struct.unpack_from("<I", data, places[_SIGNATURE])[0]
        directory = signature + struct.unpack_from(">I", data, signature + 16)[0]
        checksums = directory + struct.unpack_from(">I", data, directory + 16)[0]
        data[checksums : checksums + 32] = hashlib.sha256(data[:_PAGE]).digest()
    return bytes(data)


def main() -> None:
    get_source()
    shutil.rmtree(BUILT, ignore_errors=True)
    TARGET.mkdir(exist_ok=True)
    with ThreadPoolExecutor() as at_once:
        built = list(at_once.map(build, SYSTEMS))
    for (name, *_), library in zip(SYSTEMS, map(without_its_date, (name for name, *_ in SYSTEMS), built), strict=True):
        (TARGET / name).write_bytes(library)
        print(name, len(library), hashlib.sha256(library).hexdigest(), flush=True)


if __name__ == "__main__":
    main()
