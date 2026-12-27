"""Makes ``src/yeddin/models/silero_vad.npz`` from Silero's speech detector (MIT), as whisper.cpp gives it out.

    python tools/convert_speech_detector.py ggml-silero-v6.2.0.bin

The file: https://huggingface.co/ggml-org/whisper-vad. Only its format is changed, no number in it.
"""

from __future__ import annotations

import argparse
import hashlib
import struct
from pathlib import Path

import numpy as np
import numpy.typing as npt

SOURCE_SHA256 = "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"
TARGET = Path(__file__).parents[1] / "src" / "yeddin" / "models" / "silero_vad.npz"
_NAMES = {
    "_model.stft.forward_basis_buffer": "waves",
    "_model.decoder.rnn.weight_ih": "memory_in",
    "_model.decoder.rnn.weight_hh": "memory_back",
    "_model.decoder.decoder.2.weight": "answer",
    "_model.decoder.decoder.2.bias": "answer_bias",
}


def tensors(data: bytes) -> dict[str, npt.NDArray[np.floating]]:
    """What is in a file of ggml's: a head of numbers, then each tensor with its name."""
    named = struct.unpack_from("<i", data, 4)[0]
    at = 8 + named + 4 * (3 + 2 + 1 + 4 * 3 + 2 + 2)  # version, window, layers and their sizes
    found = {}
    while at < len(data):
        dims, length, half = struct.unpack_from("<iii", data, at)
        shape = struct.unpack_from(f"<{dims}i", data, at + 12)[::-1]
        at += 12 + 4 * dims
        name = data[at : at + length].decode()
        kind = np.dtype("<f2" if half else "<f4")
        count = int(np.prod(shape))
        found[name] = np.frombuffer(data, kind, count, at + length).reshape(shape)
        at += length + count * kind.itemsize
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    data = parser.parse_args().file.read_bytes()
    if hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise SystemExit("This isn't the file that the detector was checked with.")
    given = tensors(data)
    arrays = {short: given[name] for name, short in _NAMES.items()}
    arrays["waves"] = arrays["waves"][:, 0]
    arrays["memory_bias"] = given["_model.decoder.rnn.bias_ih"] + given["_model.decoder.rnn.bias_hh"]
    for i in range(4):
        arrays[f"layer{i}"] = given[f"_model.encoder.{i}.reparam_conv.weight"]
        arrays[f"layer{i}_bias"] = given[f"_model.encoder.{i}.reparam_conv.bias"]
    np.savez(TARGET, **arrays)
    print(TARGET, TARGET.stat().st_size, hashlib.sha256(TARGET.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
