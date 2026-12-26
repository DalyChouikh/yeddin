"""Entry point: ``python -m yeddin`` (GUI) or ``python -m yeddin --benchmark 10`` (headless measurement)."""

from __future__ import annotations

import argparse
import io
import json
import logging
import sys
from dataclasses import replace
from pathlib import Path

from yeddin import APP_NAME, __version__
from yeddin.core.logging_setup import configure_logging
from yeddin.core.paths import settings_file
from yeddin.core.settings import CameraBackend, Settings

log = logging.getLogger(APP_NAME.lower())


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog=APP_NAME.lower(), description="Control your PC with hand gestures.")
    parser.add_argument("--camera", type=int, help="camera index (overrides the saved setting)")
    parser.add_argument("--backend", choices=[b.value for b in CameraBackend], help="camera API")
    parser.add_argument("--benchmark", type=float, metavar="SECONDS", help="measure FPS/latency headless and exit")
    parser.add_argument("--self-test", type=Path, metavar="FOLDER", help="start without a camera, write pictures, exit")
    parser.add_argument(
        "--as-version", metavar="VERSION", help="look for a newer version now, as this older one would (1.0.0)"
    )
    parser.add_argument("--log-level", default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    return parser.parse_args(argv)


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    camera = settings.camera
    if args.camera is not None:
        camera = replace(camera, index=args.camera)
    if args.backend is not None:
        camera = replace(camera, backend=CameraBackend(args.backend))
    return replace(settings, camera=camera)


def _benchmark(settings: Settings, seconds: float) -> int:
    from yeddin.application.benchmark import run_benchmark
    from yeddin.bootstrap import build_engine
    from yeddin.domain.ports import FrameSourceError
    from yeddin.infrastructure.model_store import ModelStoreError

    try:
        report = run_benchmark(build_engine(settings), seconds)
    except (FrameSourceError, ModelStoreError) as exc:
        log.error("%s", exc)
        return 1
    if isinstance(sys.stdout, io.TextIOWrapper):  # Windows consoles default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report.as_dict(), indent=2, ensure_ascii=False))
    return 0


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    configure_logging(args.log_level)
    settings = _apply_overrides(Settings.load(settings_file()), args)
    log.info("%s %s starting", APP_NAME, __version__)
    if args.benchmark is not None:
        return _benchmark(settings, args.benchmark)
    if args.self_test is not None:
        from yeddin.ui.self_test import run_self_test

        return run_self_test(args.self_test)
    from yeddin.ui.app import run_gui

    if args.as_version is not None:
        settings = replace(settings, updates=replace(settings.updates, asked=0.0, told=""))
    return run_gui(settings, settings_file(), args.as_version or __version__)


if __name__ == "__main__":
    sys.exit(main())
