# Running and changing Yeddin

## From source

Windows 10/11, a Mac with an Apple chip and macOS 15 or newer, or Linux (x64); Python 3.12 or newer and a webcam.

```powershell
python -m venv .venv
.venv\Scripts\activate      # macOS and Linux: source .venv/bin/activate
pip install -r requirements.txt
pip install -e . --no-deps
yeddin
```

On the first start from source, Yeddin downloads Google's hand model (7.8 MB) and checks it against a pinned SHA-256 before every use. The packaged app brings the model along.

```powershell
python -m yeddin --camera 1           # use another webcam
python -m yeddin --benchmark 10       # measure FPS and latency for 10 s, print JSON
python -m yeddin --self-test pictures # start without a camera and write pictures of the windows
python -m yeddin --as-version 1.0.0   # see what somebody with an older version sees when there is a new one
```

Settings and logs live in `%LOCALAPPDATA%\Yeddin\`, on a Mac in `~/Library/Application Support/Yeddin/`, on Linux in `~/.local/share/Yeddin/`. `settings.json` keeps only what differs from the defaults in `src/yeddin/core/settings.py`, where every setting is explained. Some that the app doesn't show, for its `control` section:

- `pinch_on` / `pinch_off`: thumb-to-fingertip distance, in palm lengths, that starts and ends a click;
- `drag_start`: how far a pinched hand moves before a click becomes a drag;
- `precision`: how much the cursor slows down with a slow hand (1 is not at all);
- `region_*`: the part of the image that stands for the whole screen;
- `swipe_notches`: how far a flick up or down turns the wheel, for the next video;
- `mute_hold_s`, `sleep_hold_s`: how long the fist is held to mute, and the open hand, after it changed the mode, to sleep;
- `swipe_rule`: `stroke` (the model and the movement decide together) or `model` (the first rule, the model alone);
- `hotkey`: the global shortcut.

A file with bad or unknown values falls back to defaults, field by field, with a warning in the log.

## Architecture

Dependencies only point inwards, and only `bootstrap.py` knows which concrete adapters are used.

```
src/yeddin/
  domain/          Hand model, scale-invariant features, poses, filters, ports. NumPy only.
  application/     Tracking engine, pinches, scrolling, mouse and gesture control (state machine), swipes, practice, session.
  infrastructure/  Adapters: camera, MediaPipe, the trained models in NumPy, each system's mouse and keys, the gliding pointer.
  core/            Settings (typed, validated, saved atomically), paths, logging, performance meters.
  ui/              Qt Quick interface: backend.py and status.py are what the QML in qml/ binds to.
  bootstrap.py     Composition root.
```

- **The camera never waits for the window.** Capture and recognition run on their own thread, and send a new frame only once the window has taken the last one.
- **The cursor doesn't move at the camera's rate.** `SmoothPointer` glides at 144 steps a second towards the hand's last known point, so 30 frames a second don't show as steps.
- **The application layer has no camera, window or mouse in it.** The tests drive it with drawn hands and fake pointers.
- **The practice is the real thing with other outputs.** It gives the controller a pointer and keys that write down what they are told (`application/practice.py`), so what works there works afterwards.
- **Without a hand, it looks less often.** After 2 s, only every third picture is searched, because the search is nearly all of the work (8.6 ms of processor time per picture; everything else takes 1 ms).
- **Far away** (`application/framing.py`): the tracker gets a part of the picture. Without a hand it is set around a face (`infrastructure/face_finder.py`, YuNet); while one is used, by how far away the hand is (`seen_size`). The hand's points are fractions of that part, so the cursor moves as it does near the camera. `detail.py` asks for larger pictures, once. The camera is opened again for that: on Windows, one that runs can't change its size. The recorders in `tools` switch all of it off: their files hold the coordinates of one picture.
- **Presentations:** `infrastructure/{win,mac,x11}_front.py` say which window is in front, `application/presentation.py` whether that is a slide show, and `ui/presenting.py` asks. Another program is one more name in `presentation.py`.
- **Voice typing:** `microphone.py` → `phrases.py`, which cuts at pauses with `speech_detector.py` → `tinyasr.py`, with one model per language → `dictation.py`, which takes out the fillers → the field. `application/voice_typing.py` runs it on its own thread, `ui/voice.py` is the key, and `ui/packs.py` downloads and removes the models. The models only ever get what the detector took for speech. TinyASR's engine lies built in `infrastructure/native`, one library for each system. `python installer/speech_engine.py` builds all three from the published source on Linux; for another version, change `COMMIT` there. GitHub builds them again whenever they change, and compares every byte.
- **New versions** (`ui/updates.py`): one question a day to GitHub, which only ever yields a number; the page to download from is fixed in `ui/backend.py`. The copy from the Microsoft Store never asks (`from_store` in `core/session.py`), and the Store's texts promise that. `installer/store/try.ps1` checks it on the real package.
- **Languages** (`ui/language.py`): the code says everything in English, and `Words.say("…")` in QML or `say(…)` in Python shows it in the user's language, from `ui/assets/words`. Another language is one more file there, its name in `LANGUAGES`, and the packages' few texts (`installer`). `tests/test_language.py` finds a text without words, words without a text, a line that is cut off, and a place that Arabic doesn't mirror.
- **Buttons are always released** when control sleeps, is switched off, or tracking stops.
- **Glass.** `GlassStage` keeps a sharp and a blurred picture of what lies behind; `glass.frag` bends them at the rim by Snell's law. After changing a shader, run `python tools/build_shaders.py` and commit the `.qsb` files.
- **Qt draws from the main thread** (`ui/app.py`, `prepare`): items painted in Python can deadlock with a render thread.

## The three systems

| | Windows | macOS | Linux, X11 | Linux, Wayland |
|---|---|---|---|---|
| Mouse and keys | `win_input.py` (SendInput) | `mac.py` (Quartz events) | `x11.py` (XTEST) | `uinput.py` (a virtual mouse and keyboard in the kernel) |
| Permission | none | Accessibility, and the camera | none | `/dev/uinput`, by a udev rule |
| Global shortcut | yes | yes | yes | no: a program only hears the keys meant for it |

- **Permission.** The mouse adapters raise `ControlNotAllowedError` when the system says no, and the Start button becomes Allow. On Wayland that asks for an administrator's password once and writes `70-yeddin.rules`; the `.deb` brings the same file along. On a Mac the answer is a switch in System Settings, so the app looks every second and starts once it is on. Without a paid certificate every version is a new app to macOS, and the last one's entry in that list has no effect: `ask_for_control` removes it first.
- **Wayland** lets no window place itself or stay on top, so the windows go through its X server (`ui/app.py`, `prepare`).
- **Closing the window** is decided in `Backend.windowClosing`: hide behind the icon (`ui/tray.py`) or quit. The handler is in QML, because PySide can't hand Qt's close event to Python. `tests/test_closing.py` runs the app as a process and checks that it ends.
- **One at a time.** `ui/single.py`: starting Yeddin again shows the one that runs.

## Checks

```powershell
pip install -r requirements-dev.txt
pytest
ruff check .
ruff format .
mypy
pip-audit      # known vulnerabilities in the environment
```

GitHub runs them on Windows, Linux and macOS for every push. There they also move the real mouse (`YEDDIN_DESKTOP_TESTS=1`), let the real speech models read a sentence (100 MB, kept in the folder that `YEDDIN_SPEECH_MODELS` names) and use a real `/dev/uinput`. It builds the packages, installs the Windows setup over 1.1.1 (called Gestura then), closes, updates and removes the app (`installer/try.ps1`), does the like with the Mac's disk image (`installer/mac/try.py`), and installs the Linux packages on bare Ubuntu, Debian, Fedora and Arch (`installer/linux/try.sh`).

## MediaPipe's reports

MediaPipe reports each use to Google, and has no option against it. So Yeddin uses a copy of its library whose address leads nowhere (`infrastructure/quiet_mediapipe.py`). `installer/build.py` puts one into the package, and stops if Google's address is still in there. Started from its source, Yeddin makes one in its data folder. Then GitHub runs the packaged app on Linux with every connection watched, and stops if there is one to the internet.

## Releasing

1. Write the version's section in [CHANGELOG.md](../CHANGELOG.md) and set `__version__` in `src/yeddin/__init__.py`.
2. Merge into `main`, then push a tag with the same number: `git tag v1.0.0` and `git push origin v1.0.0`.

GitHub then builds the packages of the three systems, starts each app to check that nothing is missing, and publishes them with their checksums, a proof of where they were built, and the changelog's section as the text. A tag with a hyphen (`v1.1.0-beta`) becomes a pre-release. To build the same on your own machine:

```powershell
pip install -r requirements-build.txt
python installer/build.py --package    # the Windows setup needs Inno Setup 6
```

On Linux, first replace OpenCV by its version without windows, which would bring a second Qt: `pip uninstall opencv-contrib-python`, then `pip install --no-deps opencv-contrib-python-headless` in the same version.

## The Microsoft Store

Every Windows build also makes a package for the Store (`store_package` in `installer/build.py`), from the manifest and the names in `installer/store`. GitHub signs a copy with a certificate of its own, installs it, uses it and removes it (`installer/store/try.ps1`). The unsigned one is the file **Microsoft-Store** at the bottom of each *Checks* run; the Store signs it.

## Measuring with real hands

```powershell
python tools/capture.py                  # guided 2-minute recording of hand landmarks (no images saved)
python tools/capture.py --script sleep   # 1 minute: fist against pinches and normal use
python tools/analyze_capture.py          # tracking quality, jitter, pinch distances, replayed clicks, filters
```

## Training the gesture models

Recording takes about 10 minutes a person, at their own pace, and keeps landmarks only ([DATASET.md](DATASET.md)):

```powershell
python tools/record_gestures.py --participant P1
```

List the recordings in [dataset/recordings.toml](../dataset/recordings.toml), and build the dataset:

```powershell
python tools/build_dataset.py    # -> %LOCALAPPDATA%\Yeddin\datasets\yeddin-<date>.npz
```

Both models are trained on this computer, also with the hands of people who never recorded anything: the commands are in [DATASET.md](DATASET.md#people-who-never-swipe-or-click). [notebooks/train_gestures.ipynb](../notebooks/train_gestures.ipynb) trained the first ones, on Kaggle or Colab.

Then test the models on recordings they never saw (the `[[test]]` entries), the way the app runs them, with either swipe rule:

```powershell
python tools/evaluate_models.py --models D:/Downloads
python tools/evaluate_models.py --models D:/Downloads --rule model
```

After a change to what hands do, play the same recordings through the whole app, as it was at a version and as it is now:

```powershell
python tools/compare_versions.py                    # 1.3.1 against this code
python tools/compare_versions.py --before v1.2.1
```

`python tools/pack_recordings.py` puts the test recordings into one small file, only the points of the hand, to do this on another computer.

## Pictures

```powershell
python tools/build_icon.py                          # the app's icon
python tools/draw_hands.py                          # the README's hands
python tools/make_demo.py demo.mp4 --size 1920x1080 # the demo film (needs ffmpeg)
python tools/make_trailer.py --help                  # the trailer: its three steps are at the top of the file
```
