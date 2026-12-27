"""Pictures of a 3-D hand before real webcam backgrounds, each found by MediaPipe as Yeddin does, with the true gap
between thumb and index: what ``tools/train_touch.py`` learns from.

    pip install numba scipy
    python tools/render_hands.py right.glb VIDEOS --out hands.npz --count 26000

right.glb is the "generic-hand" of the npm package @webxr-input-profiles/assets 1.0.20 (MIT licence, (c) 2019 Amazon).
VIDEOS holds videos of IPN Hand (CC BY 4.0, see tools/strangers.py): people before a webcam, for the backgrounds.
Four processor cores make about 2,000 pictures a minute.
"""

from __future__ import annotations

import argparse
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import numpy.typing as npt
from hand3d import INDEX, KNUCKLES, THUMB, Camera, Hand3D

from yeddin.core.paths import models_dir
from yeddin.infrastructure.model_store import HAND_LANDMARKER, ensure_model
from yeddin.infrastructure.quiet_mediapipe import use_quiet_copy
from yeddin.infrastructure.touch_model import cut_out

Array = npt.NDArray[Any]
SEED, PIECE = 1000, 250
_SHOTS = 2  # pictures of one pose, from other sides, in another light
_FROM_VIDEO = 4  # backgrounds of each video
#: MediaPipe's points that lie on knuckles, and the joints of the 3-D hand there. The first is the thumb's.
_THERE, _HERE = (2, 5, 9, 13, 17), (1, *KNUCKLES)
_MISSED, _TIPS_MISSED = 0.45, 0.4  # palm lengths: farther off, and the points are of something else


def backgrounds(videos: Path) -> Array:
    """Some frames of each video, 640 x 480."""
    paths = sorted(p for p in videos.rglob("*") if p.suffix.lower() in {".avi", ".mp4", ".mov"})
    found = []
    for path in paths:
        video = cv2.VideoCapture(str(path))
        for share in np.linspace(0.02, 0.9, _FROM_VIDEO):
            video.set(cv2.CAP_PROP_POS_FRAMES, int(share * video.get(cv2.CAP_PROP_FRAME_COUNT)))
            read, frame = video.read()
            if read:
                found.append(cv2.resize(frame, (Camera.WIDTH, Camera.HEIGHT)))
    if not found:
        raise SystemExit(f"No videos in {videos}")
    return np.array(found)


def _landmarker() -> Any:
    from mediapipe.tasks.python import BaseOptions, vision

    use_quiet_copy()
    path = ensure_model(HAND_LANDMARKER, models_dir())
    options = vision.HandLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(path)), num_hands=3, min_hand_detection_confidence=0.4
    )
    return vision.HandLandmarker.create_from_options(options)


def piece(glb: Path, behind: Path, seed: int) -> dict[str, Array]:
    """``PIECE`` hands: ``cut`` (the fingertips, RGB), ``landmarks`` (21, 3) and ``gap`` in palm lengths."""
    import mediapipe as mp

    cv2.setNumThreads(1)
    rng, hand, scenes = np.random.default_rng(seed), Hand3D(glb), np.load(behind, mmap_mode="r")
    camera, tracker = Camera(hand), _landmarker()
    ends = {finger: hand.end(finger) for finger in (THUMB, INDEX)}
    cuts, landmarks, gaps = [], [], []
    while len(cuts) < PIECE:
        pose = hand.sample(rng)
        for _ in range(_SHOTS):
            shot = camera.shoot(pose, np.asarray(scenes[rng.integers(len(scenes))]), rng)
            if shot is None:
                continue
            rgb, skin = cv2.cvtColor(shot[0], cv2.COLOR_BGR2RGB), shot[1]
            result = tracker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
            truth = np.array([skin[hand.joint_of == j].mean(axis=0) for j in _HERE])
            tips = np.array([skin[v].mean(axis=0) for v in ends.values()])
            best = _best([np.array([(p.x, p.y, p.z) for p in h]) for h in result.hand_landmarks], truth, tips)
            if best is None:
                continue
            cuts.append(cut_out(rgb, best[:, :2] * (Camera.WIDTH, Camera.HEIGHT), flipped=False))
            landmarks.append(best)
            gaps.append(pose.index_gap)
    tracker.close()
    return {
        "cut": np.array(cuts[:PIECE]),
        "landmarks": np.array(landmarks[:PIECE], np.float32),
        "gap": np.array(gaps[:PIECE], np.float32),
    }


def _best(hands: list[Array], truth: Array, tips: Array) -> Array | None:
    """The hand that MediaPipe found where the drawn one is, if it did."""
    for hand in hands:
        points = hand[:, :2] * (Camera.WIDTH, Camera.HEIGHT)
        palm = max(float(np.linalg.norm(points[9] - points[0])), 1.0)
        off = np.linalg.norm(points[list(_THERE)] - truth, axis=1).mean() / palm
        tips_off = np.linalg.norm(points[[4, 8]] - tips, axis=1).max() / palm
        if off < _MISSED and tips_off < _TIPS_MISSED:
            return hand
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("hand", type=Path)
    parser.add_argument("videos", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--count", type=int, default=26000)
    parser.add_argument("--jobs", type=int, default=multiprocessing.cpu_count())
    args = parser.parse_args()
    behind = args.out.with_suffix(".backgrounds.npy")
    np.save(behind, backgrounds(args.videos))
    seeds = range(SEED, SEED + -(-args.count // PIECE))
    parts = []
    with ProcessPoolExecutor(args.jobs, multiprocessing.get_context("spawn")) as pool:
        for part in pool.map(partial(piece, args.hand, behind), seeds):
            parts.append(part)
            print(f"\r{len(parts) * PIECE} of {len(seeds) * PIECE}", end="", flush=True)
    np.savez(args.out, **{k: np.concatenate([p[k] for p in parts]) for k in parts[0]})
    behind.unlink()
    print(f"\n{args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
