"""Packs the recordings into one small file, to work on the gestures on another computer.

    python tools/pack_recordings.py                       # -> yeddin-test-recordings.zip in your user folder
    python tools/pack_recordings.py --training            # -> yeddin-training-recordings.zip, those trained on
    python tools/pack_recordings.py --unpack FILE FOLDER  # the other way, for both

For every [[test]] (or [[recording]]) of dataset/recordings.toml it holds the 21 points of the hand in each picture
(to 1/20000 of the picture), the times, which hand it was, and the steps. No picture was ever recorded. The world
coordinates, the date, the participant, the camera and the settings stay out of the metadata, except the values
a replay needs. The archive keeps the manifest filenames, which include participant codes and timestamps.
"""

from __future__ import annotations

import argparse
import io
import json
import re
import sys
import zipfile
from pathlib import Path

import numpy as np
from build_dataset import MANIFEST, load_manifest
from evaluate_models import load_tests

from yeddin.core.paths import data_dir
from yeddin.domain.hand import Hand, Handedness, TrackingResult
from yeddin.infrastructure.recordings import DISCARDED, NO_SEGMENT, LabelKind, Recording, RecordingWriter, Segment

OUT = Path.home()
_SCALE = 20000


def pack(rec: Recording) -> bytes:
    found = rec.found()
    points = np.clip(np.round(rec.image[found] * _SCALE), -32768, 32767).astype(np.int32).reshape(-1, 63)
    steps = np.diff(points, axis=0, prepend=np.zeros((1, 63), np.int32)).astype("<i4").T.copy()
    file = io.BytesIO()
    np.savez(
        file,
        t_ms=rec.t_ms - (rec.t_ms[0] if len(rec.t_ms) else 0),
        segment=rec.segment,
        found=found,
        left=rec.handedness == str(Handedness.LEFT),
        # the hand moves little from one picture to the next: the differences, split into bytes, pack well
        points=np.frombuffer(steps.tobytes(), np.uint8).reshape(-1, 4).T,
        meta=np.asarray(
            json.dumps(
                {
                    "frame_size": list(rec.meta["frame_size"]),
                    "mirror": rec.mirrored,
                    "dominant_hand": str(rec.dominant_hand),
                    "swipe_hand": rec.meta.get("swipe_hand"),
                    "segments": [[s.name, s.label, str(s.kind), s.seconds] for s in rec.segments],
                }
            )
        ),
    )
    return file.getvalue()


def unpack(packed: bytes, path: Path) -> None:
    with np.load(io.BytesIO(packed)) as z:
        a = {k: z[k] for k in z.files}
    meta = json.loads(str(a["meta"]))
    steps = np.frombuffer(a["points"].T.tobytes(), "<i4").reshape(63, -1).T
    image = (np.cumsum(steps, axis=0) / _SCALE).astype(np.float32).reshape(-1, 21, 3)
    width, height = meta["frame_size"]
    writer = RecordingWriter(
        [Segment(name, label, LabelKind(kind), seconds, "") for name, label, kind, seconds in meta["segments"]],
        Handedness(meta["dominant_hand"]),
    )
    hands = iter(image)
    for t, segment, found, left in zip(a["t_ms"].tolist(), a["segment"].tolist(), a["found"], a["left"], strict=True):
        points = next(hands) if found else None
        side = Handedness.LEFT if left else Handedness.RIGHT
        hand = () if points is None else (Hand(points, points, side, 1.0, width / height),)
        writer.add(TrackingResult(t, hand, 0.0), max(segment, NO_SEGMENT))
    settings = {"camera": {"mirror": meta["mirror"]}, "control": {"dominant_hand": meta["dominant_hand"]}}
    # Earlier packs dropped this field. Only recover it from the recorder's exact pointing-swipe naming convention.
    swipe_hand = meta.get("swipe_hand")
    if "swipe_hand" not in meta and re.fullmatch(
        r"rec-[A-Za-z0-9_-]{1,16}-(?:motions|all)-point(?:-slow)?-\d{8}-\d{6}\.npz", path.name
    ):
        swipe_hand = "point"
    replay = {"swipe_hand": swipe_hand} if swipe_hand in ("point", "open") else {}
    writer.save(path, {"frame_size": meta["frame_size"], "settings": settings, **replay})
    if DISCARDED in a["segment"]:  # the writer has no way to add a frame of a dropped attempt
        with np.load(path) as z:
            arrays = {k: z[k] for k in z.files}
        np.savez_compressed(path, **{**arrays, "segment": a["segment"]})


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--data", type=Path, default=data_dir(), help="folder the manifest paths are relative to")
    parser.add_argument("--training", action="store_true", help="the recordings the models are trained on")
    parser.add_argument("--out", type=Path, help="the file to write")
    parser.add_argument("--unpack", nargs=2, type=Path, metavar=("FILE", "FOLDER"))
    args = parser.parse_args()
    kind = "training" if args.training else "test"
    trained = [s.file for s in load_manifest(args.manifest)] if args.training or args.unpack else []
    names = trained if args.training else [t.file for t in load_tests(args.manifest)]
    if args.unpack:
        names = [*names, *trained]
        file, folder = args.unpack
        with zipfile.ZipFile(file) as z:
            held = set(z.namelist())
            for name in (n for n in names if n in held):  # only names of the manifest: nothing lands elsewhere
                unpack(z.read(name), folder / name)
        print(f"{len(held & set(names))} recordings in {folder}")
        return 0
    there = [n for n in names if (args.data / n).exists()]
    if not there:
        print(f"None of the {len(names)} {kind} recordings is in {args.data}")
        return 1
    out = args.out or OUT / f"yeddin-{kind}-recordings.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_LZMA) as z:
        for name in there:
            z.writestr(name, pack(Recording.load(args.data / name)))
    print(f"{len(there)} of {len(names)} recordings, {out.stat().st_size / 1e6:.1f} MB: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
