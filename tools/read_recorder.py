"""Says what the files of the recorder (docs/RECORDER.md) show, with one Yeddin or several.

    python tools/read_recorder.py FOLDER                                          # this code
    python tools/read_recorder.py FOLDER --with main --with main+an-idea.patch    # these instead

Every file is played through the whole app, as it would have reacted. Nothing reaches the mouse or the keyboard.

- woke: of the times somebody held up an open hand to wake it, each played from sleep;
  A step that nobody did is left out, and said so: no open hand to be seen, and nobody pressed "my hand is up";
- flicks: a flick is a movement of a certain size in the direction asked for (yeddin_recorder.guide.Flicks), whatever
  Yeddin makes of it. Each takes at most one answer: understood, or read as something else. Before each direction Yeddin
  forgets the hand, so the first flick is a first one;
- nobody asked: answers that no flick explains, and everything done while pointing or in the ten ordinary minutes;
- with a second look: the same, had Yeddin used the hands that second_look.py found while it had none. An estimate:
  the real tracking would have gone on from there.

People who had used Yeddin before are counted apart. A few people show what goes wrong, not how often it does.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
from compare_versions import _NEVER, OPPOSITE, ROOT, Action, Desk, code_of

import yeddin
from yeddin.application.gesture_control import ControlState
from yeddin.bootstrap import build_controller
from yeddin.core.settings import Settings
from yeddin.domain.hand import Hand, TrackingResult
from yeddin.domain.ports import MouseButton, SystemKey
from yeddin_recorder.guide import WAYS, Flicks
from yeddin_recorder.keeping import Received

HERE = "this code"
#: An answer comes this long after its flick (Yeddin may wait 0.9 s to see which way was the flick), or this long before
#: the flick has the size that counts.
_LATE_MS, _EARLY_MS = 1100, 250
_LEAD_MS, _TAIL_MS = 1000, _EARLY_MS + _LATE_MS  # what is played before and after a step
_AWAKE = (ControlState.MOUSE, ControlState.SWIPE)


class _Notes(Desk):
    """The pretended desktop, which also notes clicks, scrolling and every other key."""

    def tap(self, key: SystemKey) -> None:
        before = len(self.actions)
        super().tap(key)
        if len(self.actions) == before:
            self.actions.append((self.t_ms, str(key)))

    def scroll(self, units: int) -> None:
        before = len(self.actions)
        super().scroll(units)
        if len(self.actions) == before and not any(a == "scroll" and self.t_ms - t < 1000 for t, a in self.actions):
            self.actions.append((self.t_ms, "scroll"))

    def press(self, button: MouseButton) -> None:
        self.actions.append((self.t_ms, "click" if button is MouseButton.LEFT else "right click"))


class _File:
    def __init__(self, path: Path) -> None:
        self.got = Received.load(path)
        self.recording = self.got.recording
        steps = np.arange(len(self.recording.t_ms))  # two pictures can come within the same thousandth of a second
        self.t_ms = np.maximum.accumulate(self.recording.t_ms - steps) + steps
        self.hands = self.got.hands()
        self.more = [hand if hand is not None else self.got.looks.get(k) for k, hand in enumerate(self.hands)]

    def play(
        self, step: str, state: ControlState, hands: Sequence[Hand | None], *, stays: bool
    ) -> tuple[list[int], list[Action], int, int]:
        """From a moment before the step to a moment after it. When it woke, what it did, and when the step was."""
        at = np.flatnonzero(self.recording.mask(step))
        begin, end = int(self.t_ms[at[0]]), int(self.t_ms[at[-1]])
        settings = Settings()
        control = dataclasses.replace(
            settings.control, enabled_on_start=True, dominant_hand=self.recording.dominant_hand, swipes_for="videos"
        )
        if stays:  # in its mode, whatever the hand does
            control = dataclasses.replace(
                control, switch_hold_s=_NEVER, sleep_hold_s=_NEVER, sleep_after_s=_NEVER, mute_hold_s=_NEVER
            )
        camera = dataclasses.replace(settings.camera, mirror=self.recording.mirrored)
        desk = _Notes(control.swipe_notches)
        app = build_controller(dataclasses.replace(settings, control=control, camera=camera), desk, desk)
        app.go_to(state)
        woke, last = [], state
        lead = 0 if state is ControlState.SLEEPING else _LEAD_MS  # a hand still up from before would wake it
        for k in np.flatnonzero((self.t_ms >= begin - lead) & (self.t_ms <= end + _TAIL_MS)):
            desk.t_ms, hand = int(self.t_ms[k]), hands[k]
            now = app.update(TrackingResult(desk.t_ms, () if hand is None else (hand,), 0.0)).state
            if now in _AWAKE and last is ControlState.SLEEPING:
                woke.append(desk.t_ms)
            last = now
        return woke, desk.actions, begin, end


def _answers(made: Sequence[int], actions: Sequence[Action], way: str, end: int) -> dict[str, Any]:
    """Which flick got which answer, one to one. What comes with the next flick is an answer to that one."""
    left, got = list(actions), []
    for t, after in zip(made, [*made, math.inf][1:], strict=True):
        answer = next((a for a in left if t - _EARLY_MS <= a[0] <= min(t + _LATE_MS, after - _EARLY_MS)), None)
        if answer is not None:
            left.remove(answer)
        got.append(answer[1] if answer else "")
    wanted = f"swipe_{way}"
    return {
        "made": len(made),
        "understood": got.count(wanted),
        "opposite": got.count(OPPOSITE[wanted]),
        "other": sum(a not in ("", wanted, OPPOSITE[wanted]) for a in got),
        "first": got[0] == wanted if got else None,
        "nobody": [a for t, a in left if t <= end],
    }


def read(path: Path) -> dict[str, Any]:
    """One person."""
    file = _File(path)
    said = file.recording.meta["recorder"]
    names = {file.recording.segments[n].name for n in set(file.recording.segment.tolist()) if n >= 0}
    person: dict[str, Any] = {
        "file": path.name,
        "knew": said["answers"]["used Yeddin before"] == "Yes",
        "hand": said["answers"]["hand"],
        "notes": said["tasks"],
        "wakes": {}, "wakes_look": {}, "flicks": {}, "pointing": {}, "ordinary": None, "ordinary_look": None,
        "left_out": [],
    }  # fmt: skip
    for name in sorted(names):
        task, *_ = name.split("/")
        note = said["tasks"].get(name, {})
        if task == "open_palm" and not (note.get("finished") or note.get("said_hand_is_up")):
            person["left_out"].append(name)
        elif task == "open_palm":
            for key, hands in (("wakes", file.hands), ("wakes_look", file.more)):
                woke, _, begin, _ = file.play(name, ControlState.SLEEPING, hands, stays=False)
                person[key][name] = (woke[0] - begin) / 1000 if woke else None
        elif task.startswith("flick_"):
            way = task.removeprefix("flick_")
            _, actions, begin, end = file.play(name, ControlState.SWIPE, file.hands, stays=True)
            counter, made = Flicks(way), []
            for k in np.flatnonzero((file.t_ms >= begin) & (file.t_ms <= end + _EARLY_MS)):  # one may be under way
                hand, before = file.hands[k], counter.count
                if hand is not None:
                    counter.update(int(file.t_ms[k]), hand)
                if counter.count > before:
                    made.append(int(file.t_ms[k]))
            person["flicks"][name] = _answers(made, [a for a in actions if a[0] >= begin], way, end)
        elif task == "point":
            for state in _AWAKE:
                _, actions, begin, end = file.play(name, state, file.hands, stays=True)
                person["pointing"][str(state)] = [a for t, a in actions if begin <= t <= end]
        elif task == "natural":
            for key, hands in (("ordinary", file.hands), ("ordinary_look", file.more)):
                woke, actions, begin, end = file.play(name, ControlState.SLEEPING, hands, stays=False)
                person[key] = {"minutes": (end - begin) / 60_000, "woke": len(woke), "did": [a for _, a in actions]}
    return person


# --------------------------------------------------------------------------------------------- the Yeddin to test
def code_with(what: str, into: Path) -> Path:
    """``main``, ``v1.9.1``, or ``main+idea.patch``."""
    version, *patches = what.split("+")
    source = code_of(version, into)
    for patch in patches:
        command = ["git", "apply", "--include=src/*", str(Path(patch).resolve())]
        subprocess.run(command, cwd=into, check=True)  # noqa: S603
    return source


def play_with(source: Path, files: Sequence[Path], work: Path) -> list[dict[str, Any]]:
    """In a process of its own, with that code first on its path."""
    out = work / "people.json"
    path = os.pathsep.join([str(source), str(ROOT / "src")])  # yeddin_recorder is in the second
    env = {**os.environ, "PYTHONPATH": path, "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"}
    command = [sys.executable, str(Path(__file__).resolve()), "--play", str(out), *map(str, files)]
    subprocess.run(command, env=env, check=True)  # noqa: S603 - this file, with this Python
    played = json.loads(out.read_text(encoding="utf-8"))
    if not Path(played["code"]).is_relative_to(source.resolve()):
        raise RuntimeError(f"played {played['code']}, not the code in {source}")
    return list(played["people"])


# ------------------------------------------------------------------------------------------------------- telling
def likely(yes: int, of: int) -> tuple[float, float]:
    """The shares of all people that fit ``yes`` of ``of`` (exact, 95 %)."""

    def at_least(share: float) -> float:
        return sum(math.comb(of, k) * share**k * (1 - share) ** (of - k) for k in range(yes, of + 1))

    def where(target: float, value: Any) -> float:
        low, high = 0.0, 1.0
        for _ in range(40):
            middle = (low + high) / 2
            low, high = (middle, high) if value(middle) < target else (low, middle)
        return low

    lowest = where(0.025, at_least) if yes else 0.0
    highest = where(0.975, lambda s: at_least(s) - math.comb(of, yes) * s**yes * (1 - s) ** (of - yes))
    return lowest, highest if yes < of else 1.0


def _people(yes: int, of: int) -> str:
    low, high = likely(yes, of)
    return f"{yes} of {of} people (fits {low:.0%} to {high:.0%} of everybody)" if of else "nobody was asked"


def _woke(wakes: dict[str, float | None]) -> str:
    return f"{sum(w is not None for w in wakes.values())}/{len(wakes)}"


def _ordinary(did: dict[str, Any] | None) -> str:
    return "-" if did is None else f"{did['woke']} and {len(did['did'])} in {did['minutes']:.0f} min"


def table(people: Sequence[dict[str, Any]]) -> list[str]:
    ways = "".join(f"{way:>9s}" for way in WAYS)
    lines = [f"{'file':42s}{'hand':>6s}{'seen':>6s}{'woke':>6s}{'+look':>6s}{ways}{'nobody asked':>14s}   ten minutes"]
    for p in people:
        asked = [note for name, note in p["notes"].items() if not name.startswith("natural")]
        seen = sum(n["seen"] for n in asked) / max(sum(n["seconds"] for n in asked), 1e-6)
        cells, nobody = "", sum(map(len, p["pointing"].values()))
        for way in WAYS:
            each = [f for name, f in p["flicks"].items() if name.split("/")[0] == f"flick_{way}"]
            nobody += sum(len(f["nobody"]) for f in each)
            made, understood = sum(f["made"] for f in each), sum(f["understood"] for f in each)
            cells += f"{f'{understood}/{made}' if each else '-':>9s}"
        lines.append(
            f"{p['file'][:41]:42s}{p['hand']:>6s}{seen:6.0%}{_woke(p['wakes']):>6s}{_woke(p['wakes_look']):>6s}"
            f"{cells}{nobody:14d}   woke {_ordinary(p['ordinary'])}, +look {_ordinary(p['ordinary_look'])}"
        )
    return lines


def summary(people: Sequence[dict[str, Any]]) -> list[str]:
    """Each person counts once, however many flicks they made."""
    lines = []
    first = [p["wakes"]["open_palm/1"] is not None for p in people if "open_palm/1" in p["wakes"]]
    lines.append(f"  woke it the first time:       {_people(sum(first), len(first))}")
    for way in WAYS:
        its = [f for p in people if (f := p["flicks"].get(f"flick_{way}")) and f["made"]]
        shares = [f["understood"] / f["made"] for f in its]
        lines.append(f"  first flick {way + ' understood:':18s}{_people(sum(f['first'] for f in its), len(its))}")
        if shares:
            wrong = sum(f["opposite"] for f in its), sum(f["other"] for f in its)
            lines.append(
                f"    of each person's flicks {np.mean(shares):.0%} (from {min(shares):.0%} to {max(shares):.0%});"
                f" {wrong[0]} read as the opposite, {wrong[1]} as something else"
            )
    if left_out := sum(len(p["left_out"]) for p in people):
        lines.append(f"  left out: {left_out} times to wake it that nobody did")
    for key, words in (("ordinary", "ordinary time"), ("ordinary_look", "  with a second look")):
        times = [p[key] for p in people if p[key] is not None]
        minutes = sum(o["minutes"] for o in times)
        did = sum(len(o["did"]) for o in times)
        lines.append(
            f"  {words + ':':30s}woke {sum(o['woke'] for o in times)} times and did {did}, in {minutes:.0f} min"
        )
    return lines


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", type=Path, help="the files, or the folder they are in")
    parser.add_argument("--with", action="append", dest="versions", metavar="VERSION[+PATCH]", help="see above")
    parser.add_argument("--play", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    files = [f for given in args.files for f in (sorted(given.rglob("*.zip")) if given.is_dir() else [given])]
    if not files:
        raise RuntimeError(f"there is no .zip in {args.files[0]}")
    if args.play:
        with ProcessPoolExecutor(min(len(files), max(1, (os.cpu_count() or 2) - 1))) as pool:
            people = list(pool.map(read, files))
        code = str(Path(yeddin.__file__).resolve())
        args.play.write_text(json.dumps({"code": code, "people": people}), encoding="utf-8")
        return 0
    for version in args.versions or [HERE]:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            work = Path(folder)
            people = play_with(ROOT / "src" if version == HERE else code_with(version, work), files, work)
        print(f"\n=== {version}")
        for knew, who in ((False, "New to Yeddin"), (True, "Had used Yeddin before")):
            if its := [p for p in people if p["knew"] is knew]:
                print("\n".join([f"\n{who}: {len(its)}", *table(its), "", *summary(its)]))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        raise SystemExit(f"Could not read them: {exc!r}") from None
