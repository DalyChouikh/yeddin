# Yeddin gesture dataset

The data used to train Yeddin's gesture models (milestone 3). It is recorded with `tools/record_gestures.py`.

## Privacy

- **Hand points only.** Only the 21 hand landmarks per frame are saved (image and world coordinates), with the left/right label and the model's confidence. No image or video is ever stored.
- **No names.** Participants are identified by a short code such as `P1`, never by name.
- **Not in the repository.** Recordings stay in `%LOCALAPPDATA%\Yeddin\recordings\` until we decide to share them for training.

## Gestures

**Poses** are recognised from a single frame. Each one is recorded three times: while the hand moves around the image, comes closer and farther, and turns (palm to the side, then tilted forward and back; 2 s longer, because turned hands were the hardest case). Poses that people make in more than one way are recorded in each way, as variants of the same label: the first pose model, trained on one way only, failed on the other (see DIFFICULTIES.md).

| Label | How to make it | Planned use |
|---|---|---|
| `open_palm` | Fingers spread wide apart, palm to the camera | Wake into mouse mode; held still, switch between mouse and swipe mode; kept up, sleep |
| `fist` | All fingers closed, thumb folded over them or along the side (two variants) | Mute, held still (either mode). Until 1.2.1: sleep |
| `point` | Only the index finger up, other fingers folded, the thumb over the middle finger but not on its tip; or loose, the middle finger half bent (two variants) | Held just before a swipe, which counts only then; the middle and index pinches count there too, because a held point drifts into them (the launcher needs another pose) |
| `two_fingers` | V sign: index and middle up and apart, others folded | Scroll, moving the hand up or down (mouse mode) |
| `pinch_index` | Thumb touching the index fingertip, other fingers curled or open as in an OK sign (two variants, both count) | Left click, drag; in swipe mode, plays or pauses when quick, and pulls the page |
| `pinch_middle` | Thumb touching the middle fingertip, index raised; ring and pinky curled or open, or the middle finger curled into the palm (three variants). Contact decides: the thumb on the middle tip is a middle pinch however bent the middle finger is (team decision, 2026-12-09). With the index down, the landmarks can't tell which tip the thumb touches | Right click |
| `thumbs_up` | Fist, thumb pointing to the ceiling | Volume up |
| `thumbs_down` | Fist, thumb pointing to the floor | Volume down |
| `relaxed` | Two variants: fingers gently bent, as if holding a ball or resting on the mouse; or loose, index and middle almost straight with ring and pinky curled, not spread wide. Thumb touches nothing | "Nothing": keeps normal hand use from triggering actions |

**Motions** are recognised from a sequence of frames, about 1 s.

| Label | How it is recorded |
|---|---|
| `swipe_left`, `swipe_right`, `swipe_up`, `swipe_down` | 8 cued swipes per direction, made pointing (index up, thumb folded over the middle finger, not on its tip; sessions before 2026-12-07 swiped with an open hand). Each cue waits until the hand is visible and still, then the swipe window lasts 2 s (the first session showed swipes ending up to 1.4 s after the cue, too close to the old 1.5 s window). Two of the 8 are made a bit slower (2.5 s window) and two fast, because swipes slower than the training ones were missed (round 5). Directions are the user's own: "left" is towards the user's left. |
| `<direction>/row` | After the 8 cued swipes of each direction, 6 swipes in a row in 10 s, the hand coming back between them and no hold-still check: swiping twice in a row, as for the next slide. Every cued swipe starts from a still hand, and the 1.6 s model missed 13 of 31 swipes made right after the hand came back (round 7). The builder and the evaluator find each swipe in the row (a rise along the direction of at least 0.08 of the image, ended by a fall as large), so a row counts as many swipes as the hand made |
| `idle` | The 1 s of holding still before each cued swipe, recorded once the hand is still |
| `no_swipe` | 130 s of moving without swiping: moving like the mouse, moving freely, moving a pointing hand around and dragging quickly while pinching (pointing and pinching make swipes count, so the swipe model alone must tell these from a swipe), getting into a new place, reaching for the keyboard, talking with the hands and waving, lowering and raising the hand. The last four were measured to fire swipes in the pauses between steps (round 3) |

The recording itself lasts about 10 minutes: 4.7 for poses (`--part poses`, 36 segments) and 5.3 for motions (`--part motions`, the last 2.6 of them the `no_swipe` movements, also recorded alone with `--part noswipe`), countdowns included, plus the pauses the user takes. Use the hand set as the mouse hand in Yeddin.

## Recording

```powershell
python tools/record_gestures.py --participant P1
python tools/record_gestures.py --participant P2 --part poses
python tools/record_gestures.py --participant P1 --poses open_palm,relaxed   # only these poses
python tools/record_gestures.py --participant P1 --part noswipe              # only the movements that are not swipes
```

Swipes are made pointing, and the file's metadata says so (`swipe_hand`); pointing files are named `...-motions-point-...`. `--swipe-hand open` records the older open-hand swipes. Why: a swipe counts only if the hand held the point just before it, because the swipes nobody made were real swipe-sized movements that only a sign of intent can tell apart (docs/DIFFICULTIES.md, 2026-12-07).

`--swipe-pace slow` asks six of the eight swipes of each direction, and the rows, at half speed over the usual distance (files named `...-motions-point-slow-...`, metadata `swipe_pace`). The swipes the models miss most are slow: their out-stroke takes 0.34-0.50 s (medians), where the training sessions' slowest tenth starts (docs/DIFFICULTIES.md, round 14).

An open palm is spread wide on purpose. It wakes Yeddin, and a loose hand with straight fingers close together overlapped it in shape: the model read relaxed as open palm in 34% of a test session's frames (docs/DIFFICULTIES.md).

The session is self-paced, because the first one (fixed timing) was too fast: some segments held the wrong pose and some swipes were cut off.

- **Space** starts each new gesture. Its instruction stays on screen until then, followed by a 3-2-1 countdown.
- The three variations of a pose follow each other with a 3 s countdown ("Same pose, now ...").
- After each swipe, the hand goes back to the start. The next swipe waits until the hand is visible and still for 0.5 s, records 1 s of `idle`, then shows the cue and an arrow. If the hand moves more than 5% of the image during that second, the `idle` segment is dropped and recorded again, so `idle` never contains the return movement.
- **R** redoes the current segment: its frames are marked as dropped (`segment` = -2) and it starts again after a countdown.
- **Esc** stops early. Finished segments are kept and the unfinished one is dropped.
- A red "Hand not visible" warning appears whenever the hand is lost during a segment.
- At the end, the tool prints the frame count per label and warns when the hand was often lost.

## File format (`format: 1`)

One compressed NumPy archive (`.npz`) per session. `N` is the number of frames.

| Array | Shape, type | Meaning |
|---|---|---|
| `t_ms` | (N,) int64 | Frame time in milliseconds |
| `segment` | (N,) int16 | Index into `meta.segments`. `-1` for the pauses between segments, `-2` for attempts dropped with R. Neither is a labelled gesture |
| `image` | (N, 21, 3) float32 | Image landmarks. x and y in 0..1 of the (mirrored) image; z is depth relative to the wrist, in the scale of x. NaN when no hand was found |
| `world` | (N, 21, 3) float32 | World landmarks in metres. NaN when no hand was found |
| `handedness` | (N,) str | `Left`, `Right`, or empty when no hand. This is the user's real hand. When both hands are visible, the mouse hand is kept |
| `score` | (N,) float32 | Handedness confidence |
| `n_hands` | (N,) int8 | Number of hands detected in the frame |
| `meta` | JSON string | See below |

`meta` holds:
- `format` and `version`: the file format and the Yeddin version;
- `created` and `complete`: when it was recorded, and false if stopped with Esc;
- `participant` and `part`;
- `frame_size` (width, height) and `screen_size`;
- `settings`: every setting at the time, including whether the image was mirrored and which hand is the mouse hand;
- `segments`: a list of `{name, label, kind, seconds, instruction}`. `kind` is `pose` or `motion`.

Reading a recording in Python:

```python
from yeddin.infrastructure.recordings import Recording

rec = Recording.load(path)
fist_frames = rec.image[rec.label_mask("fist") & rec.found()]
```

Without Yeddin installed, `np.load(path)` and `json.loads(str(z["meta"]))` are enough.

## Building the training dataset

```powershell
python tools/build_dataset.py
python tools/build_dataset.py --data D:/other/Yeddin --out D:/datasets   # recordings kept elsewhere
```

- **Which recordings.** Only the `[[recording]]` entries of `dataset/recordings.toml` are used, and from each only the kinds of segment listed (`pose`, `motion`). A flawed session can't slip in, and the file records exactly which data each model was trained on. Paths are relative to the data folder (`--data`).
- **Model inputs.** They are computed by `yeddin.domain.features`, the same code the app uses live:
  - all coordinates are as the user sees the preview (x flipped when the camera image is not mirrored);
  - distances are in palm lengths, in true image proportions.
- **Pose samples.** Every frame with a hand in a pose segment: 63 values, the 21 points relative to the wrist. In recordings of pointing swipes whose `use` includes `pose`, the frames of each "hold still" before a swipe are `point` samples too: that is the hand the swipe gate reads. A left hand is mirrored to look like a right hand. The hand's tilt is kept, because it is what tells thumbs up from thumbs down.
- **Motion samples.** Windows of 1.6 s, resampled to 48 evenly spaced frames (features version 2; version 1 used 0.8 s and 24 frames, too short to hold a swipe and the hand coming back, DIFFICULTIES.md round 6), relative to the wrist's mean position over the window. When the hand is missing in more than 25% of a window, the window isn't used, in training or live.
  - **Swipe windows** hold the whole swipe and none of the hand coming back, which starts inside the 2 s swipe segment. Each window ends after the hand covered 90% of the swipe's distance, and before it came back under 90%. It also starts before the swipe began (10% of the distance).
  - **`none` windows** are taken every 0.1 s from movements that must not count as swipes. None of them crosses into another segment.
    - Inside `idle`, `no_swipe` and pose segments: hands still, or moving without swiping.
    - **The hand coming back** after each swipe: windows ending from 0.2 s after the return began to the end of the segment (in a row, to where the next swipe starts). The first models, which never saw a return as `none`, detected many returns as swipes the other way.
    - **The pauses between steps** (`segment` = -1), when `motion` is used: the user moving into place, resting, reading. Only windows entirely inside one pause are used, and not the pause right after a row: people keep swiping there after the row's time is up.
    - The output lists how many came from returns and from pauses.
  - Swipes that moved less than 0.08 of the image, or where the hand was out of view too long, are listed in the output rather than used.
- **Groups.** Each sample keeps a group `<participant>/<session>/<segment>` (the session is the recording's start time, e.g. `P1/20261205-205823/fist/thumb_over/move`), so evaluation can hold out whole segments, sessions or people. Frames of one segment are nearly identical, so splitting them would inflate the scores. Pause windows use `pause<n>` as the segment.

Output, one `.npz` in `%LOCALAPPDATA%\Yeddin\datasets\`:

| Array | Shape, type | Meaning |
|---|---|---|
| `pose_x` | (P, 63) float32 | Pose inputs |
| `pose_y` | (P,) int16 | Index into `meta.pose_classes` |
| `pose_group` | (P,) str | `<participant>/<session>/<segment>` |
| `motion_x` | (M, 48, 63) float32 | Motion inputs |
| `motion_y` | (M,) int16 | Index into `meta.motion_classes` (`none` first) |
| `motion_group` | (M,) str | `<participant>/<session>/<segment>` |
| `meta` | JSON string | Format, creation time, features version, window settings, class names, sources (file, SHA-256, participant, session, kinds used), swipes left out, how many `none` windows came from returns and pauses |

Each cued swipe is there twice more with the hand **swinging back** first (`.../wound1`), as people do before a flick when nobody tells them "now"; the swing itself and the moments before it are `none` (`.../winding1`, `.../before`). See DIFFICULTIES.md, 2026-12-26.

Both models are trained on a computer without a graphics card, with `tools/train_poses.py` and `tools/train_swipes.py`, on this dataset and on the hands of 30 other people (see [below](#people-who-never-swipe-or-click)). The files they write hold none of the recordings: the hands in their self-checks are strangers' hands.

The notebook `notebooks/train_gestures.ipynb` trained the first versions of both (Kaggle or Colab). Its cross-validation holds out whole people when there are several with every class, else whole sessions, else whole segments. For each model it saves:
- `yeddin_<kind>.npz`, what the app runs with NumPy: the layer list, the weights, and a self-check (real samples with Keras's outputs for them). The app refuses a model whose outputs on those samples differ from Keras's;
- `yeddin_<kind>.keras` and `.tflite`, for further work and reference.

`yeddin_models.json` in the app says from what both models were made, and how they did.

## Testing the models on recordings they never saw

```powershell
python tools/evaluate_models.py --models D:/Downloads --json report.json
```

Cross-validation inside one session overestimates: the first pose model scored 100% on its own session and 32% on another (DIFFICULTIES.md). So the `[[test]]` entries of `dataset/recordings.toml` list recordings that are never trained on, and this tool replays them frame by frame through `yeddin.application.gesture_recognition`, the same classes the app uses. `--rule stroke` (the default, what the app runs since 2026-12-23) judges the movement and the model together; `--rule model` is the first rule, by which every round in DIFFICULTIES.md was scored (probability ≥ 0.95, 800 ms cooldown, a `none` in between, the opposite direction ignored for 2 s after a swipe, and the index held up just before: within 1.5 s, a 0.3 s span where the pose model named `point`, `pinch_middle` or `pinch_index` in 80% of the frames). `use` says what to measure:

- `pose`: the share of frames named right, per segment and per class, and the hand-written rules' share for the poses they know (open palm, fist, point). In recordings of pointing swipes, the hand held still before each swipe is a class of its own, `held to swipe`, right when named one of the gate's poses;
- `motion`: cued swipes found in the right direction, missed, or with a wrong extra direction, and swipes found where none was asked (in `idle`, `no_swipe`, between steps). Swipes in dropped attempts are not scored, nor are swipes going a row's way in the pause right after it, where people keep swiping after the row's time is up;
- `natural`: swipes per minute during normal hand use (the tuning captures), where every one is a false alarm.

`skip` lists segments known to be held wrongly, which would otherwise count against the model, as names or shell-style patterns (`relaxed/*`, `swipe_*/idle*`). It works the same in `[[recording]]` entries, where it keeps such segments, or ones recorded under an older definition of a pose, out of training.

`--threshold`, `--cooldown`, `--opposite` (ms after a swipe during which the opposite direction is ignored), `--gate` (the poses, comma-separated, one of which held before a swipe makes it count, or `none`) and `--gate-confidence` try other swipe rules on the same recordings.

**Target: 95%** (`--target`), over all test recordings together. The tool reports each check as pass or FAIL:
- each pose is named right in at least 95% of its frames (the weakest pose decides);
- at least 95% of the cued swipes are found in the right direction;
- at least 95% of the swipes detected, including those during normal use, were asked for.

Models are retrained and improved until all three pass. The first models scored 0% (OK-sign pinches), 93.8% and 44.8%.

The app keeps its hand-written rules until a model does clearly better on these recordings.

## Comparing a candidate with a release

Run this in a checkout of the candidate, with the same Python environment for both versions. Use an empty private folder outside the repository when unpacking. The archive keeps session times and participant codes in filenames. Keep the original recordings, since the copy rounds the image landmarks and omits world coordinates and pictures.

```powershell
python tools/pack_recordings.py --unpack D:/private/yeddin-test-recordings.zip D:/private/replay
python tools/compare_versions.py --before origin/main --data D:/private/replay --require-improvement
```

For repeatable comparisons, replace `origin/main` with the commit you tested. The comparison uses that revision's app and weights with the current manifest and scoring rules. Inspect changes to the scoring code and manifest separately. A local Git checkout must contain the revision.

The strict check needs every test file. It fails if any recording loses cued swipes, gains unintended actions in any scored category, or loses correct frames in any pose class. It checks the frame counts too. A change in the quick-pinch count needs manual review because there are no labelled touch times. At least one measured result must improve. The check prints the differences that prevented a pass and exits with status 1 on a tie or a loss.

Hold frames before a pointing swipe accept three pose names. Keep this measure separate from accuracy on the nine individual poses. New packs retain `swipe_hand`. For earlier packs the unpacker recognizes the recorder's original pointing-swipe filenames. Unpack again if these holds are missing.

This is one check before a release. Counts can hide changes within a class or recording. Compare action traces and response times too. This replay stays in swipe mode and cannot establish mouse clicks, tracking quality, wakes, zooms, performance on a camera or behavior on a new person. Check those separately on people and sessions kept out of tuning.

## People who never swipe or click

`tools/strangers.py` plays the pointing hands of [IPN Hand](https://gibranbenitez.github.io/IPN_Hand/) through the swipe rule, and through the whole app in mouse mode. Nobody swipes or clicks there, so every swipe and click it sees is a mistake. Put the annotations, the hand points and `metadata.csv` from the dataset's page in one folder.

```powershell
python tools/strangers.py D:/IPN                          # the 20 people kept for testing
python tools/strangers.py D:/IPN --windows D:/none.npz    # examples of "none" from the other 30
python tools/other_hands.py D:/IPN                        # recorded swipes, done by the hands of those 20
python tools/other_hands.py D:/IPN --train D:/yeddin.npz --out D:/lent.npz    # the same for training, by the other 30
python tools/train_swipes.py D:/yeddin.npz --strangers D:/none.npz --lent D:/lent.npz --out D:/yeddin_motion.npz
python tools/train_poses.py D:/yeddin.npz --strangers D:/IPN --out D:/yeddin_pose.npz
```

Whether the fingertips touch, the app sees in the picture. So its clicks are only true with the dataset's videos too: `python tools/strangers.py D:/IPN --pictures D:/IPN/videos`. A third of the videos (75 of 200) have a few frames fewer than hand points, which then don't fit the picture. Those are left out.

`none.npz` holds some moments of each person and every one that fools the model in the app, or another one (`--model`). The model in the app now was trained with those that fooled the model of 1.3.1, and those that fooled a first try with drawn flicks.

`lent.npz` also holds 14,000 windows drawn from a formula (`tools/drawn_flicks.py`), done by the same strangers' hands: flicks of the arm, of the wrist or of both, as long as the recorded ones, and what looks close to them but isn't a swipe (swinging back, coming back, going slowly).

A model that meets strangers only as "none" learns to ignore strangers. So the second file has to go with the first (docs/DIFFICULTIES.md, 2026-12-25). For the poses, the recorded hands are used once more with the finger lengths of those people, for the same reason.

IPN Hand: G. Benitez-Garcia, J. Olivares-Mercado, G. Sanchez-Perez, K. Yanai, "IPN Hand: A Video Dataset and Benchmark for Real-Time Continuous Hand Gesture Recognition", ICPR 2020. Its hand points: G. Benitez-Garcia, J. Olivares-Mercado, G. Sanchez-Perez, H. Takahashi, "IPN HandS: Efficient Annotation Tool and Dataset for Skeleton-Based Hand Gesture Recognition", Applied Sciences 15(11), 6321, 2025. Both [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

### Measuring pointing by person

```powershell
python tools/pointing_report.py D:/IPN > pointing.json
```

Use the [IPN HandS](https://github.com/GibranBenitez/IPN-hand/blob/master/README_HandS.md) **MPHands** and **annotations** ZIPs and the same `metadata.csv` as above. Verify checksums and record the versions used. The original IPN Hand annotations follow a different timeline. Supply all 200 clips so Yeddin's seeded 30/20 person split stays fixed.

Each row in `people` covers one test participant in sorted identifier order. Compare the distribution across people as well as the pooled `totals`.

- `tracked / pointing` measures how often the supplied landmarks include a hand during one-finger pointing. It does not check which hand was tracked.
- `named_point / tracked` measures how often the raw pose network names that activity `point`. `clear_named_point / clear_of_middle` restricts that question to the thumb-to-middle distance used for selecting training examples. Both use the same network.
- `named_any_swipe_pose / tracked` includes both pinch poses. It says nothing about whether a swipe actually fires.
- The offline trial learns a typical point from the first 60 tracked pointing frames of each person's first clip by filename. In the other clips it changes a raw middle pinch to point if it is within the 90th percentile of practice distances from the median hand. Divide the extra points by `trial_tracked` and inspect `trial_changed_outside_pointing` too. IPN activity labels cannot establish that a pinch was safe to change. The app never uses this trial.

## Fingers that touch

Nobody can label a photo of a hand, seen from the front, with "a gap of 3 mm". So the network that sees whether thumb and index touch learns from a 3-D hand: `tools/render_hands.py` bends it and photographs it (skin, light, blur, a real room behind it), lets MediaPipe find it as the app does, and writes down the true gap. The network in the app learned from 52,892 such pictures; 22,892 of them come from a first version of the tool.

```powershell
pip install numba scipy keras "jax[cpu]"
python tools/render_hands.py right.glb D:/IPN/videos --out D:/hands.npz --count 53000
python tools/train_touch.py D:/hands.npz --out D:/yeddin_touch.npz
```

The 3-D hand is the "generic-hand" of [WebXR Input Profiles](https://github.com/immersive-web/webxr-input-profiles) (npm package `@webxr-input-profiles/assets` 1.0.20), (c) 2019 Amazon, MIT licence. The rooms are frames of IPN Hand's videos. No recording of our own is used: those only test it.

## Everyday use

Cued swipes start from a hand that waits for the cue. This records flicks, fast pointing, clicks and drags without one, 4 minutes with each hand, points of the hand only:

```powershell
python tools/capture.py --script everyday --hand right
python tools/capture.py --script everyday --hand left
```

The files go to `%LOCALAPPDATA%/Yeddin/captures/`.

## Earlier tuning captures

Made with `tools/capture.py`. They use the same layout, but call segments "phases": a `phase` array and `meta.phases`, without `label` or `kind`. `Recording.load` reads them too. They were used to tune the mouse and the fist rule (see DIFFICULTIES.md), not to train.
