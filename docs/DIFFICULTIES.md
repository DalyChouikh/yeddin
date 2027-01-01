# Difficulties log

Problems that really happened while building Yeddin, written down when they happened. Up to version 1.1.1 it was called Gestura, so datasets from then carry that name.

---

## 2026-12-05 · Benchmark output garbled in the Windows console

**Problem.** The first real-webcam benchmark printed the camera description with broken characters.

**Observed** (`python -m yeddin --benchmark 10 --backend msmf`):

```
"source": "Camera 0 � 640�480 � 30 fps � MSMF",
```

**Cause.**
- The description contains the Unicode characters `·` and `×`.
- On Windows, Python's `sys.stdout` uses the console's legacy code page, not UTF-8. These characters therefore reached the terminal as bytes it could not decode.

**Fix.** Before printing the JSON report, `__main__._benchmark` reconfigures stdout to UTF-8 (`sys.stdout.reconfigure(encoding="utf-8")`).

---

## 2026-12-05 · MediaPipe's native INFO logs are not silenced (open)

**Problem.** Every start prints MediaPipe/LiteRT messages to stderr, even at log level WARNING. Examples: `INFO: Created TensorFlow Lite XNNPACK delegate for CPU.` and `E0000 ... Failed to register engine: ALREADY_EXISTS`.

**Tried.** Setting `GLOG_minloglevel=2` before importing MediaPipe removed nothing visible in the output above.

**Status.** Cosmetic: tracking works normally. The installed GUI launcher runs without a console, so users never see these messages. To investigate later.

---

## 2026-12-05 · Left and right hands were swapped

**Problem.** In the preview, the user's right hand was labelled "Left" and the left hand "Right". This was reported by the user while testing milestone 1 with the mirrored (selfie) view, which is the default.

**Cause.** The tracker assumed that MediaPipe's handedness label already describes the user's real hand when the image is mirrored, so it only swapped labels for non-mirrored frames. This assumption was wrong: the real test showed the label is the *opposite* of the real hand on mirrored frames.

**Fix.** The swap was inverted: the label is now swapped exactly when the frame is mirrored (`resolve_handedness` in `mediapipe_tracker.py`). The unit test `test_handedness_follows_the_real_hand` pins this behaviour.

**Lesson.** Check the model's conventions against a real measurement before relying on them.

---

## 2026-12-05 · Gesture rules tuned on synthetic hands failed on a real hand

**Problem.** The first version of the open-palm rule passed the unit tests on synthetic hands. On a real open hand (MediaPipe sample photo `woman_hands.jpg`), it answered `none` instead of `open_palm`.

**Observed** (features printed by a check script):

```
woman_hands.jpg Left extended(T,I,M,R,P)= (True, True, True, True, True) pinch_index=0.56 ... -> none
```

**Cause.** The rule also required the thumb tip to be more than 0.6 palm lengths from the index tip, to exclude half-closed pinches. In a relaxed real hand the thumb rests closer to the index (0.56). In parallel, the first synthetic test hand showed that one "finger extended" ratio (1.15) is too strict for the thumb, whose last segment is short.

**Fix.**
- The open-palm limit is now 0.45, the same as the pinch release threshold.
- The thumb has its own extension ratio, 1.05.
- After the fix, the same photo gives `open_palm`, and a thumbs-up photo correctly gives four curled fingers with the thumb extended.

**Next.** The thresholds will be checked on our own recorded data in milestone 3. The live status panel shows the pinch values to help tune them.

---

## 2026-12-05 · Mouse unstable, missed clicks and clicks nobody made

**Problem.** In the first live test of mouse mode, the user reported:
- the cursor kept moving and wasn't accurate;
- clicks were hard to make;
- left or right clicks sometimes fired on their own.

Rather than guess, we wrote a guided recorder (`tools/capture.py`, landmarks only) and an analysis script that replays a recording through the real controller (`tools/analyze_capture.py`). The user recorded 98 s in 7 steps: open palm, point still, point and move, left pinches, right pinches, drag, natural use.

**Measured.**

1. **The 3-D "world" landmarks can't see a pinch.**
   - While the thumb touched the index tip, the world distance was still 0.3-0.6 palm lengths, the same range as a relaxed hand (down to 0.18).
   - Result with the old threshold (0.30): only 1 of 5 left pinches was detected, and natural use produced 6 unwanted clicks.
   - The same distance measured on the image (x, y and the model's relative depth, in true pixel proportions) is 0.12-0.20 when pinched and 0.8-1.0 when open.
2. **The fingertip is the worst point to steer with.** During a pinch, which took ~5 frames (170 ms), the cursor would have moved:
   - index fingertip: ~155 screen px;
   - index knuckle: ~29 px;
   - centre of the four knuckles: ~14 px.
3. **The previous "steady click" trick caused the shaking.** It froze the fingertip offset while the thumb was within 0.60 palm lengths, using the noisy world distance. That distance crossed 0.60 back and forth, so the cursor jumped 22 times per minute by more than 20 px (median 31 px, worst 711 px).
4. **The active box was in the wrong place.** While aiming at every part of the screen, the user's right hand stayed in x 0.48-0.91 and y 0.30-0.49 of the image. The box was x 0.20-0.80, so the left of the screen was out of comfortable reach.

**Fix.**
- Pinches are measured on the image. Thresholds 0.20 to press and 0.32 to release, chosen by replaying the recording:
  - all 5 left pinches and all 8 right pinches detected;
  - 1 wrong-button click;
  - 1 unwanted click in natural use.
- The cursor follows the knuckle centre.
- Click rollback: when a button is pressed, the cursor goes back to where it was just before the fingers started closing (0.2 s window). The median gap between the cursor when the hand was last open and the click fell from 23 px to 5 px. Windows of 0.3 s and 0.45 s were worse (9 and 14 px).
- After a rollback, the cursor catches up with the hand only while the hand moves.
- Active box x 0.45-0.90, y 0.28-0.60, mirrored for a left hand.
- Cursor shaking with a still hand: about 1 screen px RMS.

**Lessons.**
- A test that passes on synthetic hands proves the logic, not the thresholds.
- Measure on recordings of real use before tuning anything.
- The synthetic test hand also had to be corrected: its folded thumb sat on the middle fingertip, which made it a right-click pinch.

---

## 2026-12-05 · A fist looks like a pinch

**Problem.** We added "hold a fist for 1 s" to put mouse control to sleep. The first mouse recording already showed a conflict. The old fist rule (no finger extended, using world landmarks) matched 79% of the frames where the user held a left pinch, because they pinch with middle, ring and pinky curled. A naive fist rule would have put the mouse to sleep in the middle of a drag.

**Measured** on a second guided recording (`tools/capture.py --script sleep`: fist held, open-to-fist cycles, held pinches, natural use):

1. **In a fist, the thumb lies on the index finger.** The thumb-index distance was 0.15-0.18 palm lengths, below the 0.20 click threshold, so a fist also looked like a left click.
2. **What tells them apart is fingertip reach:** the distance from each fingertip to the wrist, in palm lengths, measured on the image.
   - In a held fist, the index reached 0.83-0.90.
   - The index alone is not enough: during a held pinch it went down to 0.87.
   - Requiring all four fingertips below 1.1 matched 100% of the held fist and at most 1% of frames in every pinch, drag and natural-use step, in both recordings.
   - In those other steps, the longest unbroken stretch was 0.2 s, far below the 1 s hold.

**Fix.**
- Fist = all four fingertips within 1.1 palm lengths of the wrist.
- While the hand is a fist: no clicks, the cursor doesn't move, and any held button is released. After a fist, a new click needs both pinches to open first.
- Holding the fist for `sleep_hold_s` (1 s) puts control to sleep.

Replaying both recordings step by step, starting awake:
- **Fist held:** sleeps after 1.0 s, 0 clicks.
- **Open-to-fist cycles:** 4 sleeps, 0 clicks.
- **Every other step:** 0 sleeps.
- **Click counts in the mouse recording:** unchanged.

**Still open.** In the second recording's natural-use step, the thumb stayed 0.18-0.30 from the index tip for 8 s, right at the click threshold, and the replay fired 4 left clicks. That step's instruction didn't say "no pinch", so we can't tell from the data whether those were wanted. This goes to the trained model of milestone 3, which will learn from labelled examples instead of one distance threshold.

## 2026-12-05 · The first training recording was too fast

**Problem.** The first recorder ran on a fixed timer: 2.5 s between segments and a 1.5 s window per swipe. The participant said the instructions came too fast. The recording showed it:
- some swipes ended up to 1.4 s after the cue, nearly at the end of the 1.5 s window;
- left swipes often left the image (hand found in 73% of those frames);
- two pose segments held another pose: `thumbs_down/move` kept the thumb above its base with the index extended, and `two_fingers/move` was an L shape, not a V.

Wrong labels are worse than missing data, because the model learns them.

**Fix.** The session is now self-paced:
- Space starts each new gesture, then a 3-2-1 countdown runs;
- R redoes a segment;
- each swipe waits until the hand is visible and still;
- the swipe window is 2 s;
- a warning appears when the hand is lost;
- the pose instructions are more precise.

That first recording is not used for training.

## 2026-12-05 · The "idle" segments held the hand's return movement

**Problem.** In the first self-paced session, the swipe protocol said "swipe, then stay there". The participant stopped at the end of each swipe long enough for the "still hand" check to pass, then brought the hand back to the start during the 1 s `idle` segment. Measured on the knuckle centre:
- only 2 of 32 `idle` segments were really still (they moved 0.011 and 0.029 of the image);
- 27 moved more than 0.08, up to 0.49: a full swipe in the opposite direction, labelled `idle`.

The swipe segments themselves were fine. Swipe distances were measured along the asked direction:
- left and right: 0.37-0.49 of the image, except one weak left swipe (0.10);
- up and down: 0.12-0.20.

The poses were fine too.

**Fix.**
- The instruction is now "swipe, then bring it back to the start".
- An `idle` step is redone automatically ("You moved: hold still until the cue") when the hand moves more than 0.05 of the image or is lost.

That session's poses are kept, and its motions are recorded again.

## 2026-12-05 · A swipe segment also holds the hand coming back

**Problem.** Each cued swipe is recorded in a 2 s segment, so the label can't simply be "the whole segment". Measured on the motions recording (30 fps, frames every 32 ms):
- the swipe began (10% of its distance) 0.2-0.9 s after the cue;
- its core movement (10% → 90%) took 0.21 s at the median and 0.51 s at most;
- the hand came back between 0.6 and 1.4 s after the cue, still inside the segment.

A window over the whole segment would hold both the swipe and its reverse.

**Fix.** The dataset builder finds each swipe along the asked direction and keeps only 0.8 s windows that hold the whole swipe and end before the hand comes back. A test checks this on a synthetic swipe. Live detection will need a short pause after a recognised swipe, so the return isn't read as the opposite swipe.

Two left swipes gave no window: the hand left the image for 28% and 48% of the frames. Those windows go over the 25% missing-hand limit, the same limit live detection uses, so they are listed rather than used.

## 2026-12-05 · The LiteRT runtime didn't load on the laptop

**Problem.** The plan was to run the trained models with LiteRT (`ai-edge-litert` 2.4.1), Google's runtime for `.tflite` files. It installed, but failed to load ("DLL load failed"). Its DLLs import `MSVCP140.dll` and `VCRUNTIME140_THREADS.dll` from the Microsoft Visual C++ runtime, which wasn't installed: Windows only had the .NET copies, and Python ships `VCRUNTIME140.dll` alone. Yeddin didn't need that runtime until then, because MediaPipe brings its own. Keeping LiteRT would have meant:
- every user installing the Visual C++ runtime, or the `.exe` bundling it;
- about 43 MB of DLLs;
- five more libraries to keep free of vulnerabilities.

**Fix.** The models are small (a dense network and a 1-D convolution network) and use five layer types. So the app runs them with NumPy (`yeddin/infrastructure/gesture_model.py`), which it already uses, and LiteRT was uninstalled.
- The notebook saves each model's layers and weights with a self-check: real samples and the outputs Keras gave for them.
- Loading a model reruns those samples and refuses the model if any output differs from Keras by more than 0.0001.
- Tests compare the NumPy layers with plain-loop versions written separately. Two deliberately planted bugs (a reversed kernel, padding on the wrong side) were both caught.
- Training stays in Keras.

## 2026-12-06 · The first pose model learned one session, not the poses

**Problem.** The first models were trained on one session. Their cross-validation held out whole segments of that same session: 97-99% on poses moved around or brought closer, 72% on turned poses. Replayed on a session they never saw (the first, excluded one), the pose model named only 32.4% of the frames right, against 100% on its own session:

| Pose | open palm | fist | point | V sign | pinch index | pinch middle | thumbs up | thumbs down | relaxed |
|---|---|---|---|---|---|---|---|---|---|
| Right on the other session | 58% | 86% | 43% | 65% | 0% | 5% | 0% | 0% | 37% |

The hand-written rules did better on point (97%) and fist (89%). Part of the gap is the other session itself: some poses were made another way there (pinches with the other fingers open, a bent open palm) and some wrongly (thumbs down with the thumb up). So one session can't show the many ways people make a pose, and a score measured inside one session says little.

**Fix.**
- Poses made in two common ways are recorded both ways: the fist with the thumb over the fingers or along the side, and both pinches with the other fingers curled or open. We decided that an OK-sign pinch counts as a click.
- The turned variation lasts 6 s instead of 4 s.
- Training adds random 3-D rotations (±20° towards or away from the camera, ±15° in the image).
- Cross-validation holds out whole sessions (or people) once there are several.
- `tools/evaluate_models.py` replays recordings that are never trained on, through the same code the app runs, and the app keeps its rules until a model beats them there.

The second pose session (2026-12-06) confirmed it. Replayed through the same model before it was trained on, that session scored 69.5%:
- poses made the same way as in training, moved around or brought closer: 94-100%, except the point brought closer (74%);
- the new variants: OK-sign pinches 0% (read as an open palm), the fist with the thumb along the side 45-88% (read as thumbs up);
- turned hands: 33-86%, except the V sign (100%).

Status: models to be retrained on both pose sessions, then tested on the first session (without its two wrong segments).

## 2026-12-06 · Swipes detected where nobody swiped

**Problem.** The first motion model found 30 of 32 cued swipes in a session it never trained on, with two missed (`swipe_down`) and two wrong extra directions. But it also found 30 swipes nobody made in that session:
- 18 in `idle` steps, which in that session held the hand coming back from the previous swipe;
- 9 between steps, while the hand moved into place;
- 3 in `no_swipe`.

In normal use (the two tuning captures, 2.8 minutes), it found 5 swipes, 1.8 per minute, all false. The model had never been shown a hand coming back, or moving between steps, as "no swipe": its `none` examples were still hands, poses and the `no_swipe` movements. Changing the probability threshold and the cooldown didn't remove these swipes.

A second problem appeared while writing the live detector: one swipe stays inside the 0.8 s window for several frames, so once the cooldown ended, the end of the same movement could count again.

**Fix.**
- The dataset builder adds `none` windows from every return (307 windows) and from the pauses between steps (509).
- After a swipe, the detector waits for the model to say `none` before it accepts another one (re-arming), on top of the 800 ms cooldown. Tests check that one movement gives one swipe.

A return is a movement in the opposite direction, slower and starting from the end of a swipe. Whether the model can tell it from a real swipe is measured by the next evaluation, not assumed.

## 2026-12-06 · Round 2: better poses, lost left swipes, and test sessions that can't measure the target

**Result.** Round 2 was trained on both pose sessions, with the returns and pauses as `none` and 3-D rotations. Tested on recordings it never saw, against round 1:

| | Round 1 | Round 2 |
|---|---|---|
| Pose frames named right (first session) | 42.8% | 68.7% |
| Cued swipes found | 30/32 | 22/32 |
| Swipes nobody made, in the cued test | 37 | 27 |
| False swipes in normal use | 5 in 2.8 min | 0 |

These are measured with the first session's thumb segments left out. In every thumbs-down segment of that session the thumb tip is above its base (−0.35 to −0.45 palm lengths, against +0.38 to +0.52 in the other sessions), and in the thumbs-up segments the fingers are open (reach 1.24–1.67, against 0.67–1.30). They don't show the pose they are labelled with.

**Left swipes lost.** Round 1 gave every left swipe of the test session a probability of 1.00, round 2 gives 0.00–0.01. The returns were suspected first, but the training windows closest to those swipes are `no_swipe` movements, and none of their 10 nearest is a training left swipe. Training holds only 37 left-swipe windows, from 6 swipes of one session (2 more were dropped: the hand left the image), and they don't look like that session's left swipes. There are too few swipes, from too few sessions.

**Swipes nobody made.** 22 of the 25 unasked swipes were the hand coming back, in the opposite direction, 1.6–3.2 s after a detected swipe. A rule was added to the detector: for `opposite_ms` after a swipe, the opposite direction doesn't count. Its first version had a bug that a test caught: an ignored return was still inside the 0.8 s window when the time ran out, and counted then. An ignored return now disarms the detector like a counted swipe.

**The tests themselves.** On the only swipe test session, the rule made things worse (with 3 s, 15/32 found instead of 22/32): that session was recorded with the old instruction, so the hand came back during the next "hold still" step, about 1 s before the next swipe, and the return and the swipe block each other. That session can't tell how the app behaves in real use, and the pose test is the first, too-fast session. A clean session, recorded with the current recorder and never trained on, is needed to measure the 95% target.

**Next.** Record one full session as a test (never trained on) and one more motions session for training. The notebook trains the motion model twice, with and without the returns, to compare them, with and without the rule, on the new test session.

## 2026-12-06 · A clean test session, and a "relaxed" hand that is an open palm

**Result.** A full session (`rec-P1-all-20261206-121009`) was recorded with the current recorder, only as a test. The round 2 models on it:

| | Old test sessions | Clean test session |
|---|---|---|
| Pose frames named right | 68.7% | 92.5% |
| Cued swipes found | 22/32 (no left swipe) | 27/32 (all 8 left) |
| Swipes nobody made | 27 | 8 |

So most of round 2's failures came from the old test sessions, as suspected. On the clean session, open palm, fist, point and thumbs up are right in every frame, two fingers, pinch index and thumbs down in 95–96%, pinch middle in 88% (read as pinch index while turned).

**Swipes.** 3 of the 5 missed swipes reached 0.85–0.89, just under the 0.9 threshold; 2 up swipes stayed at 0.01 and 0.06. The 8 unasked swipes came during the pauses between steps and a redone step, 10–45 s after any cued swipe: hand movements between steps, not returns.

**Relaxed.** The weakest pose is `relaxed`, 66%, read as `open_palm`. Measured in all three sessions, the relaxed hand has straight fingers (reach 1.3–2.0 palm lengths, open palm 1.6–2.2), only slightly closer together (fingertip gaps 0.14–0.50, open palm 0.30–0.69). The two classes overlap, so frames of one can't all be told from the other, by any model. What `relaxed` must mean for the app is a design decision, still open.

**Decision.** An open palm is now spread wide on purpose: it is the wake gesture, so it should be a deliberate shape, and a loose hand, straight or bent, stays `relaxed`. The recorder says so, and `--poses` records only some poses. The older open-palm segments are measured against the new spread-wide ones before they are trained or tested on.

**After the change.** A new pose session and a test with only open palm and relaxed were recorded with the new instructions. The open palm spread wide measured the same as before (fingertip gaps 0.30–0.43 between neighbours, 0.51–0.62 ring to pinky): it was already as wide as this hand goes. The relaxed hand changed: its fingers are now curled (reach 0.5–1.4, before 1.3–2.0). So the straight-fingered relaxed segments of the older sessions are left out of training and testing, as a definition that no longer holds (`skip` now works for training recordings too). Measuring them also showed that, in the first session, the open palm of the depth and turn steps had curled fingers (reach 0.63–1.15) and its relaxed hand was spread like an open palm. Those are skipped as held wrongly.

The curled relaxed hand is now close to a fist: a 5-nearest-neighbour check on the model's inputs, fitted on the new session, named 17–69% of the test's relaxed frames fist. That is a crude stand-in, not the model; round 3 measures it. Relaxed now comes from a single session (602 samples), the situation that made the first pose model fail on another session.

## 2026-12-06 · Round 3: poses near the target on a clean session, swipes found but too many fired

**Result.** Round 3 was trained on three pose sessions (straight-fingered relaxed left out), a half-bent relaxed session and two motions sessions. On recordings it never saw, with the default settings (threshold 0.9, no opposite rule):

| | Round 2 | Round 3 |
|---|---|---|
| Pose frames named right, clean test session | 92.5% | 95.7% |
| Pose frames named right, first session | 68.7% | 84.1% |
| Relaxed, curled (test) / half-bent (test) | – | 70% / 72% |
| Cued swipes found, clean / old session | 27/32 / 22/32 | 32/32 / 22/32 |
| Unasked or wrong-direction swipes, clean session | 8 | 30 |
| False swipes in normal use | 0 in 2.8 min | 0 in 2.8 min |

On the clean session every pose but two is right in at least 95% of frames; pinch middle is 87% (read as pinch index, the thumb touching both tips) and pinch index 94%.

**Relaxed.** The curled relaxed hand is a loose fist: its median finger reach is 0.75–0.80, and 95% of fist frames are under 0.80–0.86. The model names 30–42% of its frames fist. The half-bent hand (median 1.37–1.42) is between fist and open palm; the model gets it right while moved or brought closer (99–100%) but not while turned (32%, read as pinch middle and open palm).

**Swipes fired without being asked.** Every cued swipe of the clean session reaches 0.94–1.00, but so do movements nobody meant as swipes. 20 of the 23 unasked swipes were in the pauses between steps, 11 of them in one 52 s pause where the hand moved sideways by 0.26–0.34 of the image within a second, as much as a cued swipe (0.30–0.48). Pauses hold such movements all the time (45 in the clean session's 7 minutes of pauses, 8–11 in each motions session): the hand going back to the start, or reaching for the keyboard. In real use the hand makes them too, so they stay counted.

Two ways to tell them apart were measured and rejected: the pose model doesn't see an open palm during a swipe (it says pinch middle or point for both kinds), and the hand's movement just before is similar (median 0.055 against 0.104 of the image, with a large overlap).

**Variants.** Compared on both swipe tests:
- The model trained without the returns finds the old session's left swipes (29/32 instead of 22/32) but fires more wrong-direction swipes on the clean session (11 instead of 7).
- Ignoring the opposite direction for 1.5–3 s removes every wrong-direction swipe on the clean session, but on the old session it removes real swipes too (7–14/32 found), because there the hand came back about 1 s before the next swipe.
- A threshold of 0.97 fires fewer unasked swipes (14 instead of 23) and misses 2 cued ones.
None of them brings the share of detected swipes that were asked for above 61%.

**Relaxed is half-bent only.** The curled relaxed segments are left out of training and testing, as a loose fist. Relaxed comes again from one training session (599 samples); on the test, the model gets it right while moved or brought closer, not while turned (32%).

**Nothing in the movement tells a meant swipe from a stray one.** Measured on the 54 found and 57 unasked swipes of both swipe tests (round 3):
- Stillness before the swipe: requiring the hand to have been still (under 0.04 of the image over 200 ms) at most 0.8 s before keeps 96% of the found swipes but removes only 30% of the unasked ones. Stricter settings lose the found swipes faster than the unasked ones.
- Speed: the largest displacement along the swipe within 150 ms is 0.035/0.114/0.214 of the image (10th/50th/90th percentile) for found swipes and 0.046/0.084/0.168 for unasked ones; within 300 ms, 0.037/0.145/0.293 against 0.070/0.130/0.259.
- Pose during the swipe: the pose model names neither kind an open palm.

## 2026-12-06 · Round 4: relaxed solved, pinch middle and stray swipes left

**Result.** Round 4 added two sessions of movements that are not swipes (getting into place, reaching for the keyboard, talking and waving, lowering the hand) and a second half-bent relaxed session. On recordings it never saw (threshold 0.9):

| | Round 3 | Round 4 |
|---|---|---|
| Pose frames named right, clean test session | 95.7% | 96.1% |
| Relaxed, half-bent test | 72% | 99% |
| Pinch middle, all tests | 84% | 84% |
| Cued swipes found, clean / old session | 32/32 / 22/32 | 32/32 / 26/32 |
| Unasked or wrong-direction swipes, clean session | 30 | 14 |
| Swipes in the no-swipe test (2 min) | 2 | 2 |

The model trained without the returns fired 19–27 wrong-direction swipes on the clean session, so the returns stay in training.

**Dropped attempts.** The 3 swipes found inside attempts dropped with R all went the way of the step being redone (left before swipe left 1, up before swipe up 1, down before swipe down 8): swipes made too early, then redone. The evaluation counted them as swipes nobody made. Swipes inside dropped attempts, or inside skipped segments (which a bug also counted), are now not scored.

**Pinch middle.** In about half the frames of the clean session's middle pinches, the thumb tip is nearer the index tip than the middle tip, in the image and in MediaPipe's 3-D estimate: the two tips are side by side. The model is wrong mostly there (53–82% right, against 100% in the other frames). The landmarks can't tell which tip the thumb touches when both are together.

**What is left of the stray swipes.** At threshold 0.9: 25 of the 30 false swipes of the old session are in its "idle" steps, where the hand came back during "hold still" (measured on 2026-12-05); on the clean session, 11 come from the pauses between steps.

**Decisions.** The middle pinch now keeps the index raised (it was made that way in two of the five sessions), so a right click can't look like a left click. Middle pinches made with the index down (index reach 1.22–1.48, thumb at the index tip too, 0.17–0.28) are left out of training and testing as an older definition; those kept have the index at 1.75–2.02 and the thumb away from it (0.6–1.2). The old session's "hold still" steps are skipped in the test as held wrongly. With round 4 and the same models: pinch middle on the clean session 86% → 94%, detected swipes that were asked for 55.8% → 73.4%. The weakest pose is now pinch middle in the first, too-fast session (80%, turned steps 67%).

## 2026-12-06 · A training run used the previous dataset, and one network's answers depend on luck

**Wrong dataset.** The models of the fifth Kaggle run had been trained on the round 4 dataset, not on the new one: the report saved with them names `gestura-20261206-151100.npz`. The notebook took the last file found when sorting full paths, so the folder of an attached dataset or version decided which file won. It now picks the newest file by its name (the build time) and prints every file it found, and `tools/evaluate_models.py` prints, for each model, the dataset it was trained on.

**Two trainings, same data, different results.** That run was still useful: it was a second training on exactly the same data as round 4, with other random seeds. On the same tests:

| | Run A | Run B | Average of both |
|---|---|---|---|
| Cued swipes found | 58/64 | 63/64 | 58/64 |
| Detected swipes that were asked for | 73.4% | 61.8% | 75.3% |
| Swipes nobody asked for, clean session | 12 | 19 | 11 |

So part of every difference between rounds was chance. The old session's left swipes, for example, were found by one network and not the other. The usual fix is an ensemble: the notebook now trains each model 5 times with different seeds and saves the 5 networks in one file (model format 2), and Yeddin averages their answers. The format was checked on real models by merging runs A and B into one file: it passes its self-check and gives the averaged results above. The experiment without the returns was dropped: in both rounds the standard motion model did better.

## 2026-12-06 · Round 5: five networks per model; what is left is in the oldest sessions

**Result.** Round 5 adds the index-up middle pinches and averages 5 networks per model. On recordings it never saw (threshold 0.9):

| | Round 4 | Round 5 |
|---|---|---|
| Each pose named right (weakest pose) | 84.5% (pinch middle) | 91.2% (pinch index) |
| Cued swipes found | 90.6% | 90.5% (57/63) |
| Detected swipes that were asked for | 73.4% | 80.3% |
| Clean session: pose frames / swipes found / stray swipes | 98.2% / 32/32 / 14 | 98.2% / 32/32 / 10 |

Every test made with the current recorder passes the pose check: the weakest pose over them is thumbs down at 95.0% (open palm, relaxed and the index-up middle pinch tests: 99–100%). The first, fixed-timing session alone gives 71% (open palm), with its errors spread through the steps rather than at their starts; the camera, frame rate and hand distance were the same as in later sessions.

**Swipes.** 6 of the 7 missed swipes are in the old swipe session, 5 of them left swipes. Its left swipes took 274–601 ms (10% to 90% of the travel) against 178–398 ms in the later sessions; the model gave three of them 0.30–0.80. One (left 4) was made before its cue (farthest point 1.0 s before the step began) and is skipped as held wrongly; another (left 2) moved only 0.10 of the image, against 0.29–0.48 for the others. Of the 14 stray swipes, 8 are in the clean session's pauses.

**Threshold.** With 5 networks averaged, 0.6 finds 60/63 swipes with 57% of detections asked for, 0.9 finds 57/63 with 80%, 0.95 finds 56/63 with 82%: no setting passes both.

**Next.** The recorder now asks for two of the eight swipes a bit slower and two fast. P1 records another full session for training, and P2 records a full session kept only as a test: the first measure of how the models do for someone they never saw.

## 2026-12-06 · The swipe model learned one person's wrist flick

**Problem.** Round 5's motion model found every swipe in P1's clean test session but only 14 of 32 in P1's next full session and 3 of 32 in P2's first session (a person it never saw). Poses held up: 99.4% (P1) and 95.4% (P2) of frames named right.

**Measured.** The missed swipes were neither slower nor shorter: P2's left swipes moved 0.38-0.55 of the image in 186-466 ms, like P1's. Rotating their windows by ±15-30° or playing them 0.6-1.6 times as fast left their probability at 0.00-0.20. The difference is the hand turning. Frame by frame, the model's probability rose exactly when P1's palm turned over (facing +0.92 to -0.79, pointing +40° to -34°). In the two training sessions the palm turned over in 16/16 left swipes and 11/16 right ones; in P1's new session in 3/8 and 0/8; in P2's session in none of the 32. P2 slides the hand with the palm to the camera.

**Fixes.** P1's new session (fewer turns) is added to training; P2's stays a test. The notebook also trains a second motion model where half of the augmented windows, of every class, are "rigid": one frame's hand shape slid along the knuckles' path, so turning no longer tells a swipe from anything else. The two are compared on the tests.

**Also found.** In the middle-pinch steps with the ring and pinky open, the thumb drifted to the index tip (the OK sign, which is a pinch index) in 34-54% of frames for P1 and 35-49% for P2, and in 30-36% in four older training steps. Those steps are skipped: training them as pinch middle teaches the OK sign as pinch middle, and P2's pinch index with the fingers open was read as pinch middle in 16 frames. P2's relaxed hand (reach up to 1.86) was read as an open palm in 30-43% of frames.

## 2026-12-06 · Round 6: P2's gentle swipes look like P1's returns

**Result.** Trained with P1's fourth session, on recordings never seen (threshold 0.9):

| | Round 5 | Round 6 | Round 6, rigid copies |
|---|---|---|---|
| Each pose named right (weakest pose) | 91.2% | 92.7% (pinch index) | same pose model |
| Cued swipes found | 90.5% (57/63) | 80.0% (76/95) | 81.1% (77/95) |
| Detected swipes that were asked for | 80.3% | 82.6% | 71.3% |
| P2: cued swipes found | 3/32 | 18/32 | 19/32 |

The totals now include P2's 32 swipes. P1's clean session: 32/32 found, 6 unasked (14 in round 5). Without P1's first, fixed-timing session, every pose reaches 95% but relaxed (93.5%; P2's relaxed 88%, read as an open palm). The rigid copies found one more swipe and fired 16 more unasked ones, so the experiment is dropped from the notebook.

**Why P2's swipes are still missed.** All 8 left swipes and the first 4 down swipes. They are as slow as P1's returns, which are trained as `none`: P2's left swipes peak at 1.00 image widths/s (0.47-2.30), P1's left returns at 0.99-1.19, P1's left swipes at 1.66-1.84; P2's down swipes at 0.60, P1's down returns at 0.48-0.60. Inside 0.8 s, a gentle swipe and a return are the same movement. Training without the returns was tried in rounds 2 and 3 and fired 19-27 wrong-direction swipes. What separates them is what came before: every return starts about 150 ms after a swipe ends, and a swipe and its return fit in 0.8-1.3 s (90% of them), so a longer window would hold both.

**Change (features version 2).** The motion window is now 1.6 s (48 frames) instead of 0.8 s (24). With 0.8 s, 24% of the training windows of the hand coming back also held the swipe before it; with 1.6 s, 93% do. The live detector refuses a motion model built for another window length. Side effects, measured on the rebuilt dataset: the five swipes the 0.8 s window dropped as too slow are kept, and the 1 s "hold still" steps, shorter than a window, no longer give `none` examples (10,882 `none` windows from 321 steps instead of 13,017 from 421).

## 2026-12-06 · Round 7: the 1.6 s window finds P2's swipes but not swipes in a row

**Result.** On recordings never trained on (threshold 0.9):

| | Round 6 (0.8 s) | Round 7 (1.6 s) |
|---|---|---|
| Each pose named right (weakest pose) | 92.7% (pinch index) | 92.8% (pinch index) |
| Cued swipes found | 80.0% (76/95) | 74.7% (71/95) |
| Detected swipes that were asked for | 82.6% | 76.3% |
| P2's swipes found | 18/32 (left 0/8) | 21/32 (left 6/8) |
| P1's clean session: found / unasked | 32/32 / 6 | 32/32 / 9 |
| P1's old swipe session found | 26/31 | 18/31 |
| False swipes in normal use | 0 in 2.8 min | 3 in 2.8 min |

Thresholds of 0.7 and 0.8 don't change the picture (old session 24/31 and 21/31, 4 false swipes in normal use).

**Why the old session got worse.** Before each of its 13 missed swipes, the hand had moved 0.14-0.42 of the image the other way inside the 1.6 s window: that session had no stillness gate, so the hand came back from the last swipe and swiped again at once. In the clean session and P2's, the hand was still before every swipe (under 0.06), and so it was in every training swipe, because the recorder waits for a still hand. The model never saw a swipe right after the hand came back, which is what swiping twice in a row (next slide, next slide) looks like.

**P2's remaining misses.** The first four down swipes peak at 0.09-0.40, the last three at 1.00. Down has the fewest training windows (69 from 21 swipes, against 132-157 for the others).

**Change.** The recorder adds, after the 8 cued swipes of each direction, a row: 6 swipes in 10 s, the hand coming back between them, with no hold-still check. The dataset builder and the evaluator find each swipe of a row as a rise of at least 0.08 of the image along its direction, ended by a fall as large. A swipe starts where its speed last rose above a fifth of its peak: the first version took the 10% point from the lowest position, and the hand drifts towards the swipe direction during pauses, which put some starts up to 2.3 s early. Checked by treating each direction's 8 cued swipes (with the pauses between them) as one row, in four sessions: the row finder found the same swipes as the one-swipe finder (every count equal), with start and end times 0-54 ms apart at the median and up to 0.9 s apart for the slowest swipes.

**First rows.** P1's motions session with rows (2026-12-06 23:23): 9-12 swipes per row instead of 6, each 0.05-0.47 s, the hand coming back right after. In the left row the hand left the image for up to 0.9 s, and one "swipe" found there moved 0.01 of the image: the hand reappearing after a gap. A swipe in a row now counts, for training and for scoring, only when its window has enough hand in it, the rule the app itself uses (4 of the 9 left ones don't). Before training on it, round 7 found 30 of its 32 single swipes but 15 of the 36 swipes in rows: 0 of 12 to the right, 1 of 5 left, 5 of 10 up, 9 of 9 down.

## 2026-12-07 · Round 8: rows cut false swipes, not misses

**Result.** Trained with P1's rows session, on recordings never trained on (threshold 0.9):

| | Round 7 | Round 8 |
|---|---|---|
| Each pose named right (weakest pose) | 92.8% (pinch index) | 92.8% (pinch index) |
| Cued swipes found | 74.7% (71/95) | 68.4% (65/95) |
| Detected swipes that were asked for | 76.3% (71/93) | 89.0% (65/73) |
| P2's swipes found | 21/32 | 21/32 |
| P1's clean session: found / unasked | 32/32 / 9 | 29/32 / 5 |
| P1's old swipe session found | 18/31 | 15/31 |
| False swipes in normal use | 3 in 2.8 min | 0 in 2.8 min |

A lower threshold trades one for the other: 0.75 gives 82.1% found and 82.1% asked for, 0.6 gives 89.5% and 74.6%.

**What the missed swipes have in common.** Compared with the 162 training swipes (sizes in palm lengths, as the model sees them):

- P1's old session: its left and right swipes were slower. Their rise from 10% to 90% of the distance took 278-552 ms (most over 400); only 5% of training swipes took over 421 ms. They were also larger: wrist travel 1.2-1.8 palm lengths, the most of any training swipe. Replayed 1.3x faster through round 8, 5 of its 7 missed left and right swipes reach 0.92-1.00. Speed changes little for its up and down swipes (0.62-0.83 at every speed).
- P2's down swipes are wrist flicks: the middle fingertip moves 1.2-1.5 palm lengths, the wrist 0.1-0.2. Round 8 gives 0.00 to two of them at every replay speed. Those two are not unusual in size or speed for P1's training swipes; the models have only seen P1's hands.

**Change.** The notebook trains a second motion model whose augmented copies are replayed 0.6-1.6x as fast (half of the windows of every class, end kept), saved as `yeddin_motion_speed.npz` and compared with the usual one on the test recordings.

**P2's motions session (2026-12-07 08:05), and wrist flicks.** All 74 steps, the hand found in 99-100% of the swipe frames. Its down row holds 9 flicks, but the swipe finder found 5: in 4 of them the knuckle centre rose only 0.04-0.08 of the image, while the fingertips rose 0.18-0.20. Worse, the time between found swipes of a row is trained as `none` (the hand coming back), so those 4 swipes would have been taught as "no swipe". The finder now follows the mean of the four knuckles and the four fingertips. Over every motion recording, it finds all 9, finds the 6 single swipes that were left out as moving too little (3 of them P1's down swipes, which are flicks too), and every other count stays the same; start times move 0 ms at the median (127 ms at the 95th percentile). Before training on it, round 8 found 57 of this session's 70 swipes, all 17 down swipes among them; the misses are 6 of 10 in the left row, 3 of 10 in the right row, the two slow right swipes and 2 others.

**Round 9 dataset.** With P2's session: 330 left, 324 right, 334 up and 222 down windows (round 8: 198, 231, 225, 128), 74 swipes from rows. P2's first session stays a test: from now on it measures a new session of a person in training, no longer a person the models never saw.

## 2026-12-07 · Round 9: P2's data helps; replay speeds don't

**Result.** On the test recordings (threshold 0.9), the usual motion model and the one trained on copies replayed 0.6-1.6x as fast:

| | Round 8 | Round 9 | Round 9, replay speeds |
|---|---|---|---|
| Each pose named right (weakest pose) | 92.8% (pinch index) | 92.6% (relaxed) | same pose model |
| Cued swipes found | 68.4% (65/95) | 76.8% (73/95) | 72.6% (69/95) |
| Detected swipes that were asked for | 89.0% (65/73) | 81.1% (73/90) | 78.4% (69/88) |
| P1's clean session: found / unasked | 29/32 / 5 | 32/32 / 11 | 32/32 / 11 |
| P2's first session found | 21/32 | 24/32 | 20/32 |
| P1's old swipe session found | 15/31 | 17/31 | 17/31 |
| False swipes in normal use | 0 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

At thresholds 0.6 and 0.75 the replay-speed model finds 2 more swipes and fires 4-5 more unasked ones: no better. The experiment is dropped from the notebook.

**The unasked swipes are real movements.** Every unasked detection at 0.9 follows a hand movement of 0.12 of the image or more along its direction (median 0.25, cued swipes 0.26), so a minimum-movement check after the model would remove none of them. In P1's clean session, 9 of the 11 are between steps, where nothing was cued: three left swipes 1.1-1.3 s apart (0.32-0.38 of the image, 230-306 ms, like the cued ones), up swipes as fast as the cued ones, and slower down movements between them (355-387 ms), which look like the hand coming back. What was meant between steps is not recorded, so they stay counted as unasked.

**P2's first session.** Its down swipes 1-5 are still missed, though every down swipe of P2's second session was found. In the first session, the wrist moved 0.03-0.06 of the image while the fingertips moved 0.36-0.46; in the second, the wrist moved 0.06-0.10.

## 2026-12-07 · Trial: swiping while pointing

**Why.** The unasked swipes are real swipe-sized movements, so no amount of open-hand data separates a swipe that was meant from one that wasn't. A held hand shape could: the swipe counts only if the hand was pointing (index up, thumb folded over the middle finger) just before it. The pose is checked before the swipe rather than during it, because the pose model reads moving hands badly: in the open-hand swipes, 0.6% of the frames are named open palm and 63% middle pinch.

**What the gate does on today's recordings** (round 9, threshold 0.6, no pointing anywhere in them). The gate: within 1.5 s before the swipe, a 0.3 s span where the pose model named `point` in 80% of the frames.

| | Without the gate | With it | With it, point at confidence >= 0.995 |
|---|---|---|---|
| Unasked swipes (tests, skipped segments included) | 55 | 25 | 8 |
| Open-hand swipes that would pass (should be none) | | 23 of 96 | 7 of 96 |
| False swipes in normal use | 2 | 2 | 2 |

So the gate leaks. The pose model has no "none of these" class, and it names the open hand held still before a swipe middle pinch (54-98% of those frames) or point (22-36% in P1's sessions, mostly at confidence 0.995 or more). Real pointing is named point at 0.995 or more in 100% of the test sessions' point frames, so a confidence bar costs nothing there, but it is not enough. Both false swipes in the mouse-use capture pass every version of the gate: the hand was named point before them.

**The trial session** (`--part motions --swipe-hand point`) measures what can't be measured on open-hand data: whether a hand held pointing before a swipe is read as point, whether the current swipe model finds pointing swipes, and the same gate numbers on swipes that really were pointing. If pointing is adopted, the pose model will also need examples of hands that are none of the poses (a hand held ready to swipe, hands in motion), so it can stop naming them point.

**Trial result: P1's pointing session (2026-12-07 15:30).** All 74 steps; rows of 10-11 swipes. Round 9's motion model, trained only on open-hand swipes and not on this session, at threshold 0.9:

| | P1's pointing session | P1's open-hand test session (round 9) |
|---|---|---|
| Cued swipes found | 95.9% (70/73, rows 40/41) | 100% (32/32, no rows) |
| Detected swipes that were asked for | 97.2% (70/72) | 74.4% (32/43) |

The pointing hand held still before each swipe was named `point` in 100% of the frames, so the gate was armed before every one of the 73 swipes, rows included; it changed nothing here (2 unasked swipes, 1 with the gate). During the swipes it was named `point` in 71% of the frames. Limits: one session, of the person who recorded most of the training data; no pointing data from P2 yet; and the gate's leak on open hands, measured above, is not tested by this session. At thresholds 0.75 and 0.6 the session gives 94.5% / 94.5% and 94.5% / 90.8%.

**P2's poses session (2026-12-07 15:37).** All 36 steps, hand found in 88-100% of frames. Left out of training: the curled index pinches made with move and depth (the thumb left the index tip in 36% and 75% of frames, and round 9 read a fist), the open middle pinch while turning (thumb off the middle tip in 99% of frames), and the thumbs up (the thumb hardly out: 0.67-0.75 palm lengths from the index knuckle, against 0.84-1.27 in P2's first session, 0.83-1.07 for P1 and 0.41-0.61 for fists; round 9 read a fist in 88-100% of frames). MediaPipe's 3D hand coordinates were tried to measure pinches while the hand turns, and rejected: P1's well-made pinches measure 3-7 cm in them.

**Trial result: P2's pointing session (2026-12-07 16:04).** All 74 steps; rows of 8-10 swipes. Round 9, never trained on pointing swipes, at threshold 0.9: 97.1% of the cued swipes found (67/69), 98.5% of the detected swipes asked for (67/68); at 0.75, 95.7% and 95.7%. All 17 down swipes are found (P2's open-hand down flicks were the hardest swipes so far); the two missed are the slow up swipes (rise 449 and 623 ms). The pointing hand held still was named `point` in 100% of the frames, the gate was armed before all 69 swipes, and there were no unasked swipes for it to stop. Both trial sessions together: 137 of 142 swipes found (96.5%), 137 of 140 detections asked for (97.9%).

P2 also recorded the thumbs up and the index pinches again: the thumb now stands out 0.89-1.16 palm lengths, and round 9 names 96.7% of those frames right.

## 2026-12-07 · Switch: swipes are made pointing

**Decision.** After both trial sessions passed, swipes are made pointing, and a swipe counts only if the hand held the point just before it (`PoseGate` in `yeddin.application.gesture_recognition`: within 1.5 s, a 0.3 s span where the pose model named `point` in 80% of the frames). The app and `tools/evaluate_models.py` use the same class.

**Test set.** The two pointing sessions are now the swipe tests. The open-hand test sessions keep their poses only, and P1's open-hand swipe session is no longer a test: their swipes were made under the older definition. Open-hand swipes are still trained on for now; whether they help or hurt pointing swipes is to be measured once pointing sessions are trained on. The recorder asks for pointing swipes by default and adds a no-swipe step where a pointing hand moves around without swiping: pointing arms the gate, so the swipe model alone has to tell that from a swipe.

**Round 9 on the new test set** (threshold 0.9):

| | No gate | Gate | Gate, point at confidence >= 0.995 |
|---|---|---|---|
| Cued swipes found | 96.5% (137/142) | 96.5% (137/142) | 95.1% (135/142) |
| Detected swipes that were asked for | 95.8% (137/143) | 97.2% (137/141) | 97.1% (135/139) |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

With the gate, at 0.75: 95.1% and 94.4%; at 0.6: 94.4% and 86.5%. The threshold stays 0.9 and the gate takes any confidence. Both swipe checks pass; the pose check does not (92.6%, relaxed). The 2 false swipes in normal use are in the mouse capture, where the hand was named `point` before them, so the gate lets them through; the new no-swipe step is aimed at exactly that.

**First pointing sessions for training (2026-12-07 17:30 and 17:37).** Both complete (75 steps, with the new no-swipe step that moves a pointing hand). In both left rows the hand left the image for up to 0.5-0.7 s. Round 9 with the gate, before training on them: P1 58 of 66 swipes found; P2 **10 of 67**, against 53 of 67 without the gate. The gate blocked P2's swipes: the pose model named P2's still, pointing hand `point` in 17% of the frames (middle pinch 60%, index pinch 17%), against 100% in P2's trial session an hour earlier. The thumb was where it should be (on the folded middle finger, 0.37 palm lengths from its tip, as in every pointing session); the other fingers were folded more loosely in three directions, but even tightly folded frames were named point only 31% of the time. Common to all pointing sessions: before a swipe, the index points sideways in some directions (54-107° from vertical), while the `point` pose segments the model learned from hold it straight up.

**Change.** In a recording of pointing swipes, the "hold still" before each swipe now counts as `point`, for training (`pose` in its `use`) and in the pose check of the tests (`build_dataset.pose_label`). Test set (team decision): P2's second pointing session, the one the gate failed, becomes P2's swipe test, and P2's trial session moves to training, so the test shows whether the fix works on a session it never saw. Round 10 dataset: `point` 3,719 samples (1,600 before, the rest from the holds before swipes); swipe windows 481 left, 467 right, 508 up, 336 down.


## 2026-12-07 · Round 10: the held point is the weak link

**Round 10** (dataset `gestura-20261207-175120.npz`; the Kaggle notebook was still the speed version, so it also trained a speed variant, which gives the same numbers within one swipe). Test set as above, threshold 0.9:

| | Round 9, gate | Round 10, gate | Round 10, no gate |
|---|---|---|---|
| P1's pointing test: swipes found | 70/73 | 72/73 | 72/73 |
| P2's pointing test: swipes found | 10/67 | 27/67 | 58/67 |
| Cued swipes found (all) | 57.1% (80/140) | 70.7% (99/140) | 92.9% (130/140) |
| Detected swipes that were asked for | 92.0% (80/87) | 91.7% (99/108) | 90.3% (130/144) |
| Weakest pose | point 73.8% | point 77.9% | point 77.9% |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

Training on the holds before pointing swipes raised the `point` share of P2's held hand from 17% to 28%, not enough to arm the gate. The weakest pose is now that held hand, scored as `point`.

**What P2's held hand was.** Measured in the image, in palm lengths (p10 / median / p90), the middle fingertip's distance from the wrist ("reach"; folded into the palm is under about 0.9):

| | Middle finger reach | Thumb to middle tip | Thumb to index tip |
|---|---|---|---|
| P2's test session, held before swipes | 1.04 / 1.30 / 1.51 | 0.28 / 0.37 / 0.57 | 0.49 / 0.91 / 1.21 |
| P2's trial session, held before swipes | 0.68 / 0.77 / 1.38 | 0.34 / 0.38 / 0.65 | 0.88 / 1.03 / 1.24 |
| P2's `point` poses (two sessions) | 0.70-0.92 | 0.30-0.56 | 0.74-1.08 |
| P2's middle pinch, index up (two sessions) | 1.12-1.47 | 0.10-0.25 | 0.62-1.11 |

In the test session the middle finger was half open (down swipes: median 1.44, against 0.70 in the trial), as far out as in P2's own middle pinch, with the thumb near its tip: a loose middle pinch rather than a point. Before up swipes the thumb was near the index tip (median 0.52), and the model said index pinch. Correction to the entry above: the thumb was not simply "on the folded middle finger"; the middle finger itself was not folded. So the model's answers are defensible. The problem is the definition: a point with the thumb over the middle finger drifts, within an hour, into the middle-pinch shape.

**Measured: a gate that takes any index-up pose** (point, middle pinch or index pinch; a scratch replay of round 10, not in the code):

| Gate accepts | P1 found | P2 found | Unasked (P1 + P2) | no-swipe test | Normal use |
|---|---|---|---|---|---|
| point | 72/73 | 27/67 | 2 + 3 | 0 | 2 in 2.8 min |
| point, middle pinch | 72/73 | 55/67 | 2 + 6 | 0 | 2 in 2.8 min |
| point, both pinches | 72/73 | 58/67 | 2 + 6 | 0 | 2 in 2.8 min |
| (no gate) | 72/73 | 58/67 | 3 + 6 | 0 | 2 in 2.8 min |

On these tests, the wider gate is worth as much as no gate on P2's session and keeps the one swipe the gate stops in P1's. None of the tests has fast hand movements during a pinch (a quick drag), which is what a wider gate could let through.

**Even without the gate the swipe model is short of 95%** on P2's test: of its 9 misses, the best probability of the asked direction was 0.13 and 0.28 (left 1 and 4), 0.83-0.85 (three, just under the threshold), 0.00 (up 5, hand found in 38% of the frames), and the rest were in the row or went the wrong way. Its 6 unasked swipes: 4 between steps (2 the opposite of the swipe just made), 1 in the idle step, 1 in the no-swipe step.

**Decision: the gate takes any index-up pose** (`SWIPE_POSES`: point, middle pinch, index pinch), in the app and the evaluator. The hand held before pointing swipes is now scored as its own class, `held to swipe`, right when the pose model names one of those poses. Training still labels it `point`: in the two sessions trained on it was measured to be one (middle finger folded, median reach 0.77 and 0.84). The recorder adds a no-swipe step, `no_swipe/pinch_drag` (20 s of quick drags while pinching with the index, then the middle finger), because pinches now arm the gate; no test has measured that risk yet.

Round 10 with the wider gate, threshold 0.9, the whole test set:

| Check | Result |
|---|---|
| Each pose named right | 90.5%, FAIL (relaxed 90.5%, index pinch 94.1%, middle pinch 94.7%, open palm 95.3%; held to swipe 96.9%: P1 100%, P2 93%) |
| Cued swipes found | 92.9% (130/140), FAIL |
| Detected swipes that were asked for | 90.9% (130/143), FAIL |
| False swipes in normal use | 2 in 2.8 min |

**The pinch-drag risk, measured (P1's no-swipe session, 2026-12-07 20:02, a test only).** All 8 steps. In `no_swipe/pinch_drag` the thumb was within 0.3 palm lengths of the index tip in 45% of the frames (pinching and letting go, as asked), never of the middle tip: the middle-pinch half was not made. The drags were fast: hand speed p95 1.69 and up to 5.25 image widths per second, against 0.9-2.2 p95 in P1's cued swipes. Round 10 found no swipe anywhere in the session, with the wide gate, the point-only gate or no gate; its swipe probability stayed at 0.00 during the drags (highest in the session: 0.41, moving a pointing hand). So the wider gate costs nothing on these quick index-pinch drags. Not yet measured: middle-pinch drags, and P2.

## 2026-12-07 · Swiping on after the row: real swipes trained as "none"

**P2's third pointing session (20:09), for training.** All 76 steps. The held point was a point again: middle finger folded (median reach 0.70-0.99 palm lengths, against 1.16-1.44 in P2's test session), and round 10 named it one of the gate's poses in 100% of the frames. Round 10, before training on it: 64 of 66 swipes found, but 5 swipes nobody asked for, 4 of them "between steps". In `no_swipe/pinch_drag` the index pinch held in 96% of the frames, and again no middle pinch was made: both participants skipped the second half of that step.

**Where the unasked swipes came from.** Most were in the row's direction, 0.4-1.9 s after a row's 10 s ended: the hand was still swiping. Counted as the builder counts swipes (rises of at least 0.08 along the row's direction, ended by a fall as large), the pauses right after rows hold 54 such moves in the 7 sessions with rows: 3-13 per session, many within 2 s of the row's end and as fast as swipes (rise 100-300 ms), some later and slow (rises of 1-6 s: the hand moving back into place). The builder took every pause as `none`, so swipes made after the row's time were trained as "no swipe".

**Change.** The pause right after a row is no longer used for training (`build_dataset._after_row`): 20 pauses left out of round 11, of about 6,500 `none` windows from pauses. The evaluator still counts a swipe found there as not asked for; whether those should be scored like swipes in a dropped attempt (not scored) is a team decision, since it changes the bar.

**Round 11 dataset** (`gestura-20261207-202249.npz`, P2's third pointing session added): `point` 4,694 samples; swipe windows 550 left, 533 right, 591 up, 395 down (179 from rows); `none` 21,253.

**Decision: swipes after a row, going its way, are not scored.** In the pause right after a row, a swipe found in the row's direction is neither found nor unasked, like a swipe in a dropped attempt; one found the other way still counts as unasked (it is the hand coming back). Round 10 on the test set: 4 detections move out of the score (2 in each pointing test), and detected swipes that were asked for go from 90.9% (130/143) to 93.5% (130/139). Cued swipes found (92.9%) and the weakest pose (relaxed, 90.5%) don't change.

## 2026-12-07 · Round 11: more swipes found, more false ones

Round 11 trained on `gestura-20261207-202249.npz` (P2's third pointing session added, pauses after rows left out). Kaggle notebook unchanged; it also trained the speed variant (11s), on the same data. Wide gate, threshold 0.9, the whole test set:

| Check | Round 10 | Round 11 | Round 11s |
|---|---|---|---|
| Each pose named right (weakest) | 90.5% (relaxed) | 92.9% (relaxed) | 92.9% (relaxed) |
| Cued swipes found | 92.9% (130/140) | **95.0% (133/140)** | 94.3% (132/140) |
| Detected swipes that were asked for | 93.5% (130/139) | 91.7% (133/145) | 93.0% (132/142) |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

Poses below 95% in round 11: relaxed 92.9%, index pinch 93.9%, held to swipe 94.7% (round 10: 96.9%). Middle pinch went from 94.7% to 95.6%, open palm from 95.3% to 96.5%.

**The 12 detections in round 11 that were not asked for:**
- 2 in normal use, the same as round 10.
- 2 going the wrong way in a cued swipe (P1 `swipe_up/1`, P2 `swipe_up/row`).
- 4 that round 10 didn't make, all false: in P1's no-swipe test while moving like a mouse (`no_swipe/cursor`, left, p 0.93), in P1's pointing test while talking (`no_swipe/talk`, up, p 0.99), in P2's test the hand drifting back slowly after `swipe_right/1` (0.13 image widths in 0.8 s; a swipe covers about 0.3 in 0.2 s), and a second left in P2's `no_swipe/point`.
- In P2's test, 3 up flicks the hand really made outside a cue. Around `swipe_up/1` P2 flicked up three times: 1.9 s before the cue (rise 0.18 image heights), during it (0.15), and right after it ended (0.14). Both rounds missed the one inside the cue. Round 10 found the first, round 11 the first and the third. A third up came 1.3 s after a down row ended: the hand coming back from one more down flick made after the row.

Round 11 also drops 2 of round 10's: a false down in P2's `swipe_up/idle8`, and a wrong-direction down in `swipe_right/5`.

**Higher thresholds don't separate them.** The new false swipes have probability 0.91-0.99:

| Threshold | Round 10 found / asked for | Round 11 found / asked for |
|---|---|---|
| 0.90 | 92.9% / 93.5% | 95.0% / 91.7% |
| 0.95 | 91.4% / 94.8% | 95.7% / 93.1% |
| 0.97 | 88.6% / 96.1% | 94.3% / 93.0% |

**The change between rounds is near what retraining alone moves.** Rounds 11 and 11s trained on the same data differ by 1 swipe found and 2 not asked for, and the 4 new false swipes are not the same in both (11s makes none in the cursor step). Round 11 trained on more `none` windows than round 10 (21,253 against 19,627), so leaving out the pauses after rows didn't cut that class. It isn't measured whether the new false swipes come from the data or from chance.

**What the false swipes have in common:** the hand points, so the gate is armed, and moves at a size the model takes for a swipe: moving the cursor, talking, drifting back. Pointing both moves the cursor and arms swipes, so the gate can't separate the two. The no-swipe training data from pointing is small: P1's two no-swipe sessions (2026-12-06), and 15 s of `no_swipe/point` in each pointing session. P2 has never recorded a no-swipe session.

**No-swipe sessions for round 12 (P1 23:23, P2 23:19, and P2's first try at 23:18, stopped after the cursor step).** All 8 steps in both full sessions. Rounds 10, 11 and 11s find no swipe anywhere in them, with the gate or without it. Round 11's swipe probability (1 − p(none)) stayed at 0.00-0.19 in every step but `no_swipe/point`, where it reached 0.74 (P2) and 0.87 (P1), over 0.5 in 5% and 11% of the windows. So these sessions are mostly easy for the model; the pointing step is the part it can learn from. They didn't reproduce the test's false swipes while moving like a mouse or talking (p 0.93-0.99 there). In `no_swipe/pinch_drag`, the thumb was at the index tip in 100% of the frames and at the middle tip in none, again: the middle-pinch half of the instruction has now been skipped in four sessions out of four.

**Round 12 dataset** (`gestura-20261207-233119.npz`, the three sessions added for training): `none` 24,413 windows (round 11: 21,253); poses and swipes unchanged.

## 2026-12-08 · Round 12: the same false swipes, and settings fitted to the test

Round 12 trained on `gestura-20261207-233119.npz` (round 11 plus the three no-swipe sessions); 12s is the speed variant, on the same data. Wide gate, threshold 0.9:

| Check | Round 11 | Round 12 | Round 12s |
|---|---|---|---|
| Each pose named right (weakest) | 92.9% (relaxed) | 91.3% (relaxed) | 91.3% (relaxed) |
| Cued swipes found | 95.0% (133/140) | **96.4% (135/140)** | 95.7% (134/140) |
| Detected swipes that were asked for | 91.7% (133/145) | 91.2% (135/148) | 90.5% (134/148) |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

The pose data didn't change between rounds 11 and 12, yet relaxed went from 92.9% to 91.3%: retraining alone moves a pose by about 1.6 points. Round 12 found all of P1's cued swipes and no longer fires while P1 talks. The other false swipes are the same events as in round 11: more "none" data from the no-swipe sessions didn't remove them.

**The 13 detections not asked for**, traced one by one:
- 2 real up flicks P2 made outside a cue: before `swipe_up/1` and right after it.
- 3 slow movements while pointing: two left sweeps in P2's `no_swipe/point` (about 0.2 image widths per second for over a second) and P2's hand drifting back after `swipe_right/1`.
- 1 slow up after `swipe_up/8` (0.15 in 0.6 s), most likely the hand getting into place.
- 1 left in P1's `no_swipe/cursor` (rise 0.57 at 1.1 widths per second, as big as a swipe).
- 1 up 1.8 s after a down detection, the hand coming back from a down flick made after the row.
- 3 going the wrong way in a cued swipe: P1 in `swipe_right/4`, P2 twice in `swipe_up/row` (the hand coming back).
- 2 in normal use (the mouse capture), the same as every round.

**Movement speed doesn't separate them fairly.** Peak speed overlaps (cued p5 0.54, unasked median 0.56 widths per second). Rise time (10% to 90% of the movement, frames up to the detection only) is better: the unasked median is 644 ms against 130 ms for cued swipes. But real swipes in the pointing training sessions rise in up to 735 ms (round 10) and 804 ms (round 12). A cut-off set from those, about 750-800 ms, removes 2-3 unasked swipes from the test and leaves asked-for near 93%. The 700 ms cut-off that looks better on the test was fitted to it, so it isn't used.

**Ignoring the opposite direction for 2 s after a swipe** (the detector's `opposite_ms`, off until now):

| Round 12 | Found | Asked for |
|---|---|---|
| threshold 0.90 | 96.4% (135/140) | 91.2% (135/148) |
| 0.90, opposite 1 s | 97.1% (136/140) | 91.9% (136/148) |
| 0.90, opposite 2 s | 95.0% (133/140) | 93.0% (133/143) |
| 0.90, opposite 2.5 s | 94.3% (132/140) | 93.0% (132/142) |
| 0.93 | 95.7% (134/140) | 92.4% (134/145) |
| 0.93, opposite 2 s | 94.3% (132/140) | 93.6% (132/141) |
| 0.95 | 95.7% (134/140) | 94.4% (134/142) |
| **0.95, opposite 2 s** | **95.0% (133/140)** | **95.0% (133/140)** |

Round 12's slow-sweep false swipes have probability 0.90-0.93 (round 11's were 0.91-0.99, which is why a higher threshold didn't help there). Threshold 0.95 with a 2 s opposite rule passes both swipe checks, at exactly 95.0%: one detection less found, or one more unasked, and it fails. Both settings were chosen while looking at these tests, so this is not a clean result. It needs recordings not used to choose them. The opposite rule also has a cost in use: a swipe the other way within 2 s doesn't count (for example, next and straight back).

**A design conflict behind the false swipes.** The app moves the cursor with the hand in any shape, and the index pinch clicks and drags; swipes are made pointing, and the gate takes point and both pinches. So every cursor movement with the index up arms swipes, and the gate can't separate the two. The remaining false swipes are all movements of a pointing hand.

**Decision: threshold 0.95 and the 2 s opposite rule become the defaults** (`SWIPE_THRESHOLD`, `OPPOSITE_MS` in `gesture_recognition`, used by the detector and the evaluator), fixed before the confirming test sessions are evaluated. One new pointing motions session from each participant, never trained on, will check them; nothing is tuned on those sessions.

## 2026-12-08 · The confirming test fails on P1

**Recordings.** One pointing motions session from each participant (P1 14:31, P2 14:48), recorded after the swipe rule was pushed (0906d41) and evaluated with it unchanged: threshold 0.95, opposite 2 s, wide gate. All steps in both; never trained on.

| Round 12, fixed rule | P1 | P2 | Both | Whole test set |
|---|---|---|---|---|
| Each pose named right | 100% | 100% | 100% | 91.3% (relaxed), FAIL |
| Cued swipes found | 44/67 | **73/73** | 83.6% (117/140), FAIL | 89.3% (250/280), FAIL |
| Detected swipes asked for | 4 unasked, 2 wrong way | 1 unasked | 94.4% (117/124), FAIL | 94.7% (250/264), FAIL |

The settings hold on P2 and fail on P1. They are not the cause of P1's misses (diagnosis only, the rule stays fixed): at threshold 0.9 without the opposite rule round 12 finds 47 of 67, without the gate also 44 or 47, and round 10 finds 31. The motion model itself doesn't take P1's swipes today: the best probability of the asked direction was 0.35-0.80 in 4 of the 8 single right swipes (and 0.73-0.93 in 2 more), and 8 of 9 right swipes in the row were missed. Down swipes were all found (1.00).

**What differed.** Size and speed were the same as in P1's earlier test (right swipes 0.21-0.33 of the image in 127-530 ms, against 0.17-0.28 in 93-464 ms). The hand was higher in the image (right swipes at y 0.58-0.65, against 0.76-0.81). And the point was tighter: the thumb tip was 0.19-0.44 palm lengths from the index knuckle (left and right swipes), the middle fingertip 0.55-0.70 from the wrist. In P1's earlier test the thumb was out (0.97-1.05), and in every pointing session trained on its median was 0.69-0.88, never under 0.51. P1 followed the recorder's instruction ("thumb folded over the middle finger") more closely than in any session the model learned from. This doesn't explain everything: left swipes 5-8, also with the thumb in (0.26-0.37), were all found at 1.00, while left 3-4 (0.27-0.29) were missed.

**So the 95% on round 12 was not general.** The swipe model is sensitive to how the same person holds the pointing hand, and the training data covers a narrower range of points than people make. P2's thumb ranged 0.31-1.02 in this session, partly outside the trained range too, and every swipe was found, so the thumb alone isn't the whole explanation.

**P1's tight-point session for training (15:11, and a first try at 15:07 stopped after 7 left swipes).** All 76 steps. The thumb was folded in, 0.33-0.76 palm lengths from the index knuckle (median 0.52; the first try 0.42-0.48): tighter than any session trained on before, but not as tight as P1's confirming test (0.19-0.44), so the two overlap only at 0.33-0.44. Round 12, before training on it, with the fixed rule: 66 of 71 swipes found (missed: left and right 3-4, the "a bit slower" swipes, and one in the up row), 1 unasked, held to swipe 100%. So round 12 already took most of this session's swipes, unlike the test's.

**Round 13 dataset** (`gestura-20261208-152031.npz`): `point` 5,914 samples (round 12: 4,694); swipe windows 669 left, 620 right, 687 up, 466 down; `none` 26,709.

## 2026-12-08 · Round 13: P1's swipes mostly found, the point pose falls

Round 13 trained on `gestura-20261208-152031.npz`; 13s is the speed variant, on the same data. Evaluated with the rule unchanged (threshold 0.95, opposite 2 s, wide gate), on the whole test set:

| Check | Round 12 | Round 13 | Round 13s |
|---|---|---|---|
| Each pose named right (weakest) | 91.3% (relaxed) | 86.6% (point) | 86.6% (point) |
| Cued swipes found | 89.3% (250/280) | 94.6% (265/280) | 91.1% (255/280) |
| Detected swipes that were asked for | 94.7% (250/264) | 92.7% (265/286) | 94.1% (255/271) |
| P1's confirming test, found | 44/67 | **60/67** | 51/67 |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

All three checks fail. P1's confirming test is no longer a clean check: round 12's misses on it are why the tight-point session was recorded. Nothing was tuned on it, but the remedy was chosen after looking at it.

**Swipes.** Training on P1's tight point took P1's confirming test from 44 to 60 of 67, far beyond retraining noise (1-2 swipes). P2's confirming test stays at 73 of 73. The 7 still missed in P1's test are mostly the "a bit slower" swipes: the best probability of the asked direction was 0.77 and 0.76 in right 3-4, 0.19 and 0.69 in up 3-4, 0.84 in up 1, 0.94 in right 7 and down 5. Slow swipes are exactly what the 0.95 threshold was set to reject (slow pointing sweeps reached 0.90-0.93), so they meet the design conflict above. Unasked detections went from 14 to 21: 16 outside any cue (P2's 173718 session 3 to 6, P1's confirming test 4 to 5) and 5 going the wrong way in a cued swipe (3 before). The speed variant finds fewer of P1's swipes (51) and isn't better on unasked ones.

**The point pose.** `point` fell from 96.6% to 86.6%, all of it in the first, too-fast session (`rec-P1-all-20261205-203736`): 147 of 292 frames named right, against 250-258 in rounds 10-12. The other two test sessions with points are unchanged (421/421, 377/378). The missed frames were named `pinch_middle`. In them the thumb tip touches the middle fingertip (0.12-0.19 palm lengths in `point/move`) with the middle finger curled (middle reach 0.49-0.74); trained middle pinches have the middle finger half open (reach 1.03-1.60, 5th to 95th percentile). It isn't one network's luck: each of round 13's five networks names 101, 125, 128, 171 and 249 of the 292 point, round 12's 229-268, so four of five are below every round-12 network. The cause isn't found. The new data should, if anything, have helped: round 13 has 372 training points with the thumb under 0.2 from the middle tip and the middle curled (round 12: 95), and the middle pinches are the same.

For swipes it doesn't matter (the gate takes both). It will matter once the pose model drives actions: today the right click still comes from the hand-written thumb-to-middle-tip distance (`mouse_control`), but a point read as a middle pinch would then trigger the middle pinch's action.

## 2026-12-09 · A hold-still swipe mode, measured

**The idea.** Swipes count only after the hand held a point still, and the gate stays open for a row of them; cursor movement never arms it. In the app the cursor would freeze while the mode is on. Two options added to the swipe gate, off by default: `still` (the knuckle centre inside a box of that size, image fraction, over the hold) and `keep_ms` (the gate stays open after a counted swipe, for rows). The evaluator takes `--gate-hold`, `--gate-still` and `--gate-keep`.

**Without the motion model, on the training recordings.** For every swipe-sized movement (a rise of 0.12 of the image or more along one direction, 10-90% in 1 s or less): how long before it the hand ended a still hold named one of the entry poses by the round 13 pose model. 134 single cued swipes, 16 first swipes of rows, 945 movements that weren't cued swipes (no-swipe sessions, pauses, idle steps):

| Entry | Hold | Still box | Cued kept | Row starts kept | Other movements let through |
|---|---|---|---|---|---|
| point or a pinch (today's gate, no stillness) | 300 ms | - | 134 | 16 | 328 |
| point or a pinch | 500 ms | 0.03 | 134 | 16 | 130 |
| point only, no stillness | 300 ms | - | 134 | 16 | 77 |
| point only | 500 ms | 0.05 | 134 | 16 | 46 |
| point only | 700 ms | 0.05 | 134 | 16 | 33 |
| point only | 1000 ms | 0.03 | 133 | 14 | 12 |

(hold ending at most 1.5 s before the movement's onset). With today's gate, all 54 of the pinch drags in the no-swipe sessions pass: the hand aims still, pinches, drags. With point only and a 500 ms still hold, none do, and none of the cursor steps' 26. Bias: the held points of these sessions are pose training data, so the pose model names them point at 100%; on the test, a held point drifting into a pinch shape (round 10) would close a point-only gate.

**With the motion model, on sessions the model never trained on.** Round 11 never saw P1's tight-point sessions nor the last three no-swipe sessions; round 12 never saw the tight-point ones. 78 cued swipes:

| Gate | Threshold | Round 11: found / unasked | Round 12: found / unasked |
|---|---|---|---|
| today's | 0.6 | 77 / 14 | 77 / 5 |
| today's | 0.8 | 76 / 7 | 77 / 3 |
| today's | 0.95 | 73 / 3 | 73 / 2 |
| point, still 500 ms (box 0.05), open 2 s after a swipe | 0.6 | 77 / 2 | 77 / 1 |
| same | 0.8 | 76 / 1 | 77 / 1 |
| same | 0.95 | 73 / 1 | 73 / 1 |
| point, still 700 ms | 0.9 | 74 / 1 | **66** / 1 |

With a 700 ms hold, round 12 lost the whole up row (10 swipes): a row's swipes count only if its first one opened the gate. A 500 ms hold doesn't have that problem here. Between 0.6 and 0.8 the held-out sessions don't choose (one more swipe found, one more unasked); 0.8 keeps more margin against the 46 movements the gate lets through.

**Settings fixed for the test, before running it:** gate `point`, hold 500 ms, still box 0.05, open 2 s after a swipe, threshold 0.8, opposite 2 s, cooldown 800 ms. The app's defaults don't change until the team decides on the mode. The test set was looked at before (P1's confirming test is no longer clean, see round 13), but not for choosing these.

**Test result: the swipe mode fails, and does worse than today's rule.** Round 13 with the fixed settings, on the whole test set:

| Check | Today's rule (0.95, wide gate) | Swipe mode (0.8, point held still) |
|---|---|---|
| Held to swipe | 98.6% | 80.9% |
| Cued swipes found | 94.6% (265/280) | 78.9% (221/280) |
| Detected swipes that were asked for | 92.7% (265/286) | 92.5% (221/239) |
| P1 153000 / P2 173718 / P1 143143 / P2 144816, found | 71 / 61 / 60 / 73 | 71 / **16** / 61 / 73 |
| False swipes in normal use | 2 in 2.8 min | 1 in 2.8 min |

The failure is the one named before running it: P2's 173718 session, the loose sideways point. The hold is still (knuckle box median 0.028, p90 0.034 over each 1 s hold), but the round 13 pose model names that held hand `pinch_middle` in 63% of its frames, `pinch_index` in 18%, and `point` in 15%, so a point-only gate stays closed. Diagnosis only, not a new choice: with the wide entry and the same stillness, P2's session gives 51 of 67, still below today's 61, because a row whose first swipe doesn't count loses all of its swipes (up row 9 of 9). The mode removed few false swipes on the test (detections not asked for: 21 to 18) and didn't bring back P1's slow swipes (60 to 61 found): their best probabilities (0.19-0.77) are below 0.8, or the model reads them the wrong way (up 3 and 6 as down). Those misses are the motion model's, not the gate's.

**So the mode isn't adopted.** The gate options stay in the code, off by default; the app's rule doesn't change. What the measurements point to instead: the pose model's line between point and middle pinch is unreliable in both directions (P1's first-session points read as middle pinch since round 13, P2's held point read as middle pinch here), and P1's slow swipes need the motion model to know them.

## 2026-12-09 · Point or middle pinch: contact decides

**Two different confusions.** Measured on the held hands, in palm lengths:
- P1's first session (`rec-P1-all-20261205-203736`, a test): its points have the thumb tip on the middle fingertip, the middle finger curled (thumb to middle tip median 0.18; trained points 0.26-0.47, with the thumb on the middle finger's middle joint instead, 0.09-0.35 from it). The app's right-click rule (thumb to middle tip under 0.20) fires on 36% of those point frames. Round 13 names half of them middle pinch.
- P2's loose point (test 173718, the holds before swipes): the middle finger half open (reach 0.92, against 0.55-0.61 in P2's other pointing sessions), the thumb near its tip without touching it (app's measure 0.28-0.57, right click in 0% of frames). Round 13 names 63% of those frames middle pinch. Every trained middle pinch has the middle finger half open (reach 1.0-1.3), so the model seems to have learned "middle finger half open" for middle pinch, while the recorder's point instruction never said where the thumb goes.

**Decision: contact decides.** The thumb on the middle fingertip is a middle pinch however bent the middle finger is, as the app's right click already reads it; anything else with only the index up is a point.

**Contact is not cleanly measurable from the landmarks.** Deliberate middle pinches measure 0.20-0.50 in many segments, mostly turned or moved in depth: the palm looks shorter, so the ratio grows. A low value is still a strong sign of contact. So the rule already used for the OK sign applies: a point segment with the thumb on the middle tip (under 0.20) in 30% of its frames or more is left out. Middle pinch segments with high values are kept, because high values are not evidence the thumb was off the tip. Left out:
- training: P1's tight-point holds `swipe_left/idle4` and `idle5` (100% and 67%), and all 7 holds of the first try at 15:07 (100%, 0.09-0.17);
- test: P1's first session `point/move` and `point/depth` (62% and 40%). `point/turn` stays (thumb near the tip, not on it).

The tests' holds before swipes are not changed: "held to swipe" counts a middle pinch right, so the rule doesn't change their score.

**Effect on round 13, measured after the decision:** `point` 95.5% instead of 86.6%. This comes only from the two test segments left out under the new definition, not from a better model; the weakest pose is relaxed again (91.4%). The model still reads `point/turn` of that session right in 58 of 97 frames.

**Recorder.** The point instruction now says where the thumb goes ("over the middle finger but NOT on its tip"), and two variants were added: a loose point (middle finger half bent, thumb near it, not on its tip) and a middle pinch with the middle finger curled into the palm. The pointing-swipe instruction says "not on its tip" too.

**The sessions (2026-12-09 00:34-00:48).** Each participant recorded `--poses point,pinch_middle` twice; the first goes to training, the second to the test, both recorded before evaluating anything. All 15 segments in each, the hand found in 100% of frames. Measured (thumb on the middle tip: the app's measure under 0.20):
- points: thumb on the middle tip in 0-17% of frames; round 13 names them point in 100%;
- loose points: middle reach 0.81-1.23 (medians), thumb on the tip in 0-29%; round 13 names them `pinch_middle` in 93-100% of frames. That is the confusion, reproduced in all four sessions;
- the new "middle curled" pinch wasn't curled: middle reach 0.89-1.18 (medians), as high as the index-up pinch (0.97-1.17), not the 0.65 of P1's first-session hand. So the case of the thumb on a curled middle fingertip is still not in the data. They are kept as middle pinches.

No point segment reaches the 30% contact rule. **Round 14 dataset** (`gestura-20261209-004928.npz`): `point` 7,300 samples (round 13: 5,914, less the holds left out under the contact rule), `pinch_middle` 6,293 (3,761); the motion data is unchanged.

## 2026-12-09 · Round 14: the loose point is fixed, relaxed and the swipe model's run-to-run spread are what's left

Round 14 was trained on `gestura-20261209-004928.npz` with the notebook unchanged, then scored on the whole test set with the app's rule unchanged (threshold 0.95, wide gate, opposite 2 s). The test set now holds the two new sessions, so round 13 was scored again on the same tests ("round 13" below).

| Check | Round 13 | Round 14 | Round 14, speed variant |
|---|---|---|---|
| Each pose named right (weakest) | 66.6% (point) | 86.2% (relaxed) | 86.2% (relaxed) |
| Cued swipes found | 94.6% (265/280) | 90.7% (254/280) | 94.3% (264/280) |
| Detected swipes that were asked for | 92.7% (265/286) | 93.0% (254/273) | 93.0% (264/284) |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

**Point: fixed.** `point` over all tests 66.6% to 97.4%:
- P1's new test (003930): loose points 0% to 96-100% per segment, the whole session 78.8% to 99.3%;
- P2's new test (004536): loose points 0-8% to 78-100% (turned: 78%, the rest read as middle pinch), the whole session 78.1% to 95.3%;
- P1's first session, `point/turn` (thumb near the middle tip, not on it): 60% to 91%.

`pinch_middle` didn't suffer: 96.2% to 96.8% over all tests. The "held to swipe" check is 99.2%.

**Relaxed: 91.4% to 86.2%.** The whole drop is P2's first session (185138): `relaxed/depth` and `relaxed/turn` read as open palm in 62 and 83 frames (round 13: 32 and 63). That hand is half open: index and middle nearly straight (median reach 1.61-1.76 palm lengths, open palm 1.77-2.07), ring and pinky bent (1.41-1.60 and 1.05-1.26); turned, its 90th percentile reaches open-palm values. No relaxed or open palm data changed this round, so whether the new data or the run moved the line can't be told from one run. Nothing was changed for it: re-labelling a test segment to pass would be tuning on the test.

**Swipes: the drop is the swipe model's run, not the new data.** The motion data is identical to round 13's. Round 14's pose model with round 13's swipe model gives round 13's swipe numbers exactly (265/280 found, 265/286 asked for), so the new pose model doesn't change which swipes the gate lets through. The difference comes from training the swipe model again: on the same data, three runs gave 254, 264 and 265 found (round 14, round 14 speed, round 13), a spread of 3.9 points, more than the 1-2 swipes assumed so far. Almost all of it is P1's 143143 session (slow swipes): 60, 58 and 49 found. The notebook fixes its seeds, but the pose model is trained first and its data changed; whether that, GPU non-determinism, or both moves the swipe runs wasn't measured. **So one run's swipe numbers can't separate changes smaller than about 4 points.** Picking round 13's swipe model because it scores best on the test would be choosing on the test, so the shipped pair isn't decided here.

## 2026-12-09 · Round 15 sessions: the slow swipes weren't slow, the relaxed hand wasn't the loose one

Two sessions were recorded for training after round 14 (the first try of each was cancelled and isn't used): P2's `--poses open_palm,relaxed` (134007) and P1's `--part motions --swipe-pace slow` (134214). Both are complete, the hand found in 100% and 95.4% of frames. Neither covers the case it was meant for:
- **P1's "slower" swipes were longer, not slower.** Out-stroke 0.37 s (median), peak speed 4.7 palm lengths/s, distance 0.92 palm lengths; P1's earlier "a bit slower" swipes were 0.47-0.50 s at 2.0-2.9, and the slow swipes missed on the 143143 test 0.56 s at 2.3, over 0.81. Round 14 already finds 68 of the session's 69 swipes. Also measured: of the 9 single swipes round 14 misses on 143143, 5 were made at the usual pace (0.27 s, 4.5), so slowness explains only about half of them.
- **P2's relaxed hand was more bent than the one that fails.** Index and middle reach 1.44-1.55, against 1.61-1.76 in the test segments read as open palm; round 14 names the new one relaxed in 100% of frames. In the failing segments (depth, turn) the index and middle tips are as far apart as in P2's open palm (0.32 against 0.35 palm lengths): what tells that hand from an open palm is its curled ring and pinky (1.1-1.6 against 1.6-2.0).

Both sessions are kept for training: they are right examples, and P1's no-swipe part is new. The recorder now says what was meant: the slow cue reads "half speed, normal distance" ("one-two"), and `relaxed` gets a second variant, `relaxed/loose` (index and middle almost straight, ring and pinky curled, not spread wide). The test segments aren't changed. Both are recorded again before round 15.

**Recorded again (14:10-14:20).** Both complete. P1's session found the hand in 84.6% of frames, all of the loss where the hand is meant to leave the image (reaching for the keyboard 49.5%, lowering it 64.1%, between steps); every swipe and hold 100%.
- **P1's half-speed swipes (141154) are slower:** out-stroke 0.43 s (median), peak 3.1 palm lengths/s, distance 0.75. Of the 24, 11 peak at 3.0 or less and 9 take 0.45 s or more, but only 1 does both, as the missed ones on 143143 do (0.56 s at 2.3). Round 14 already finds all 24 single slow swipes (it misses 4 of the 10 in the right-swipe row). **So slowness alone doesn't make round 14 miss a swipe:** what else the 143143 misses share isn't known yet.
- **P2's relaxed (141018):** the ordinary relaxed is closer to the failing test hand than the 13:40 one (index 1.52-1.59, middle 1.56-1.57, ring 1.35-1.36, pinky 0.92-0.98; failing hand 1.61-1.68, 1.63-1.76, 1.41-1.60, 1.05-1.26). The new `relaxed/loose` has the index and middle right (1.56-1.74) but curls the ring and pinky like a V sign (pinky 0.63-0.72; P2's V signs 0.57-0.81), and turned, round 14 reads 19 of its frames as `two_fingers`. **Decision: `relaxed/loose` is left out of training**, so the V sign isn't pulled towards relaxed.
- Contact rule: one hold of P1's first slow session (`swipe_left/idle1`, thumb on the middle tip in 56% of frames) is left out.

**Round 15 dataset** (`gestura-20261209-142438.npz`): the four sessions for training (P2 134007 and 141018 without `relaxed/loose`, P1 134214 and 141154). `relaxed` 3,478 samples (round 14: 2,365), `open_palm` 2,422 (2,031), `point` 9,107 (7,300, the holds before swipes); swipes 3,330 (2,442), no swipe 32,625 (27,634). Trained with the notebook's new seeding and 10 swipe networks, so round 15's swipe numbers differ from round 14's by the data and the network count together.

## 2026-12-09 · Round 15: closer on all three checks, none at 95% yet

Round 15 was trained on `gestura-20261209-142438.npz` with the notebook's new seeding and 10 swipe networks (5 pose networks, as before), then scored on the same test set with the app's rule unchanged (threshold 0.95, wide gate, opposite 2 s).

| Check | Round 13 | Round 14 | Round 15 |
|---|---|---|---|
| Each pose named right (weakest) | 66.6% (point) | 86.2% (relaxed) | 93.9% (pinch_index) |
| Cued swipes found | 94.6% (265/280) | 90.7% (254/280) | 93.9% (263/280) |
| Detected swipes that were asked for | 92.7% (265/286) | 93.0% (254/273) | 94.3% (263/279) |
| False swipes in normal use | 2 in 2.8 min | 2 in 2.8 min | 2 in 2.8 min |

**Relaxed: 86.2% to 94.5%.** P2's first session (185138) 72.5% to 89.4% (498/557); P1's relaxed test is unchanged (99.5%). Other poses moved by less than a point: `open_palm` 96.8% to 96.5%, `pinch_middle` 96.8% to 96.5%, `two_fingers` 99.7% to 99.6%, `point` 97.4% unchanged.

**Swipes:** all the change is P1's 143143 session, 49 to 58 of 67 found; the other sessions find the same swipes as round 14. Swipes nobody asked for 19 to 16. Since the swipe data and the network count changed together, and one run can't separate changes under about 4 points (round 14 entry), this isn't credited to either.

**`pinch_index` is now the weakest pose, 93.9%, about where it was in round 14 (94.1%).** Almost all of its misses are in P1's first session (203736), 288/352 in rounds 14 and 15 alike: `pinch_index/depth` 24 frames read as open palm, `pinch_index/turn` 30 as open palm and 5 as two fingers. Those frames come in unbroken stretches (the end of `depth`, the start and middle of `turn`), and in them the thumb and index tips are far apart: 0.59/0.85/0.96 and 0.69/0.88/1.12 palm lengths (10th/50th/90th percentile) in the image, against 0.21-0.41 in the frames named right, and farther in MediaPipe's world coordinates too (6.4-9.3 cm against 3.2-5.3). Only landmarks are saved, so whether the hand opened or the tracker lost the pinch can't be seen. Turned pinches in the training data have such frames as well: in 14 of the training pinch segments (mostly `turn`) 14-53% of frames have the thumb 0.45 palm lengths or more from the fingertip; over all training pinches, 6.0% of `pinch_index` frames and 8.0% of `pinch_middle` frames. Nothing was changed: whether a pinch segment whose fingers are apart still counts as a pinch is a decision about the labels, for the team, not something to settle by what passes the test.

## 2026-12-09 · Why round 15 misses swipes: a dip before rising, slow or small strokes

Each cued swipe round 15 misses was traced through the app's own `SwipeDetector` (threshold 0.95, cooldown 800 ms, opposite 2 s, wide gate), logging per frame the swipe model's answer and which part of the rule held it back. Of the 17 missed:

- **3: a dip before an up-swipe, counted as a down-swipe.** P1 153000 `swipe_up/1`, P1 143143 `swipe_up/1`, the first stroke of P2 173718 `swipe_up/row`. The hand drops before rising (0.26, 0.10 and 0.28 palm lengths over about 0.5 s, from the knuckle centre), the model names that drop `swipe_down` at 0.96-1.00, it counts, and the real up-swipe 0.2 s later (named `swipe_up` at 1.00) is held back by the 800 ms cooldown. These three are also all 3 of the "wrong direction" detections. The same movement read the other way, down-swipe then return, is what the opposite rule exists for, so the rule alone can't tell them apart: what differs is that the dip is shorter than the stroke after it.
- **10: slow or small strokes the model names right, but below 0.95, or not at all.** 8 single swipes and the first 2 strokes of P1 143143's right row (0.70 and 0.84). Over the 128 single cued swipes of the four test sessions, by the stroke's peak speed (palm lengths/s): under 2.5, 8 of 26 missed; 2.5-3.5, 2 of 28; above 3.5, 4 of 74 (and those 4 are the 2 dips, one with the hand found in 38% of frames, and one below). P2 173718's misses are also small: 0.25-0.34 palm lengths of travel.
- **1: the hand mostly lost.** P2 173718 `swipe_up/5`, hand found in 38% of its frames.
- **2: not explained.** P2 173718 `swipe_left/1`, a fast full stroke (0.24 s, peak 7.3, travel 0.90) the model names `none` in every frame; P2 173718 `swipe_left/4`, a slow one read as `swipe_right` at 0.51.

The 16 detections that weren't asked for: the 3 dips above; 4 extra swipes inside rows; 5 between steps (P1 143143's three are downward movements of 0.46-0.58 palm lengths at swipe speed, as large as 16-31% of the session's cued swipes, made while still pointing); 2 in `no_swipe` steps; 2 in the normal-use captures. The between-step ones are real swipe-like movements of a pointing hand, the known conflict between catching small swipes and ignoring ordinary movement.

**Training time.** Round 15's notebook took about 4.5 hours on Kaggle. The swipe models' save times show the swipe stage took about 3 h 10 min, against about 42-44 min in rounds 13 and 14. Twice the networks and 18% more data account for at most about 2.4 times (the cross-validation folds were not doubled); what makes up the rest wasn't measured (the new `enable_op_determinism()` is a suspect: deterministic GPU kernels can be slower). Until it is, a round can't be trained on short notice.

## 2026-12-09 · A rule for the wind-up, designed on the training recordings only

The dip before an up-swipe (previous entry) was found on the test recordings, so the rule for it was designed and its settings fixed on the training recordings only, before scoring it on any test.

**What the training recordings show.**
- Model-free, over the 359 cued single swipes: the hand moves 0.10 palm lengths or more the other way before 12% of up-swipes (0.20 or more before 1 of 88), and almost never before the other directions. After every swipe it comes back about as far as the stroke went (return 0.37-1.53 against stroke 0.37-1.50, 10th-90th percentiles).
- With the app's rule, a counted swipe followed within 800 ms by its opposite at 0.95 or more happened 7 times (round 15 on all training recordings, round 14 on P1's two slow sessions it never trained on). Where the cue asked for the second one (a wind-up), the opposite came 240 and 257 ms after the first counted; where the cue asked for the first (the hand coming back), 372-576 ms after.

**The rule (`SwipeDetector(settle_ms=...)`, `--settle` in the evaluator).** A swipe that passes the rule is held `settle_ms`. If meanwhile the opposite direction is named at the threshold or more and its stroke so far is at least as long as the held swipe's whole stroke (knuckle centre, along the direction), the held one was a wind-up: the opposite counts instead, at once. Otherwise the held one counts when the time is up. The cooldown and opposite timers run from when the movement was named, and the evaluator scores a held swipe where it was made. **Fixed: `settle_ms` 300 (`SETTLE_MS`)**, the stroke comparison as above. Tried on the training recordings: 250, 300, 350 ms, with and without the stroke comparison; on them the comparison made no difference, and is kept because a wind-up is by definition shorter than the stroke after it, which is what keeps a quick way back from replacing a real swipe.

**On the training recordings** (round 15, trained on them, so only a check that nothing breaks): found 628 to 631 of 656, detected swipes that were asked for 628/659 to 631/660. Every replacement was a swipe the cue asked for. On P1's two slow sessions with round 14 (never trained on them) nothing changed (138/143).

**Cost:** every swipe acts 300 ms later in the app. The rule is off by default (`settle_ms=0`) until it is confirmed on new test recordings; the current test recordings showed the problem, so their scores with it don't count as confirmation.

**Scored on the current test set after the settings were fixed** (round 15, `--settle 300`), *not* a confirmation, since these recordings showed the problem: cued swipes found 263 to 266 of 280 (95.0%), detected swipes that were asked for 263/279 to 266/280 (95.0%). The three wind-ups (P1 153000 `swipe_up/1`, P1 143143 `swipe_up/1`, the first stroke of P2 173718's up row) are now found and their 3 wrong-direction detections are gone; one more swipe than made is counted in P2 173718's up row. No other swipe changed. The confirmation is new motion test sessions from both participants, recorded before they are scored, with swipes made as usual.

## 2026-12-09 · The wind-up rule on new tests: no wind-ups, no change; it stays off

P1 (203948) and P2 (204909) each recorded a full motion session after the rule's settings were fixed, added as tests before they were scored (P2's 204746 stopped after 25 of 76 steps and isn't used). Both complete, the hand in 100% of every swipe and hold, no hold under the contact rule. Round 15, the app's rule, without and with `--settle 300`:

| | P1 203948 | P2 204909 | Both |
|---|---|---|---|
| Cued swipes found | 70/70 | 62/69 | 132/139 (94.96%, FAIL) |
| Detected swipes that were asked for | 70/70 | 62/62 | 132/132 (100%) |
| Held to swipe named right | 100% | 100% | |

**With the wait the results are identical, swipe for swipe**: neither session has a wind-up that the rule catches, so it neither helps nor hurts here, and isn't confirmed. It stays off (`settle_ms=0`), as decided before the recording.

**P2's 7 misses are all just below the threshold**: single right swipes (3, 4, 8) named `swipe_right` at 0.83-0.86 for 7-19 frames, `swipe_down/4` (slow: peak 1.1 palm lengths/s, travel 0.40) at 0.88, the last strokes of the right row at 0.73-0.77, one stroke of the left row at 0.94. No swipe was found that wasn't asked for, in either session. The threshold (0.95) was fixed on round 12 and is not changed on a test result.

Over all test recordings now (round 15, the app's rule): cued swipes found 395/419 (94.3%), detected swipes that were asked for 395/411 (96.1%); the poses are unchanged (weakest `pinch_index` 93.9%), the new sessions hold only the hand held before swipes (100%).

## 2026-12-09 · The models in the app: an open palm switched modes by accident

The app now runs round 15's models (shipped in the package, checked by SHA-256): the pose model names the pose, the swipe model acts only in swipe mode. Mode design (team decision): an open palm wakes into mouse mode and switches between mouse and swipe mode, a fist puts either to sleep, thumbs change the volume, a V sign scrolls in mouse mode, swipes made pointing scroll or change track in swipe mode.

**The problem.** Replaying every recording through the app's controller with the real models, with a 0.8 s open-palm hold for the switch, mode changed by itself 1.97 times a minute on the training recordings (outside open-palm and fist segments and pauses, 68 minutes), 4.97 a minute while people moved their hands freely (`no_swipe`), 2.38 a minute on the test recordings. An open hand is the most natural resting and moving pose.

**What separates a deliberate switch.** Hand speed (knuckle centre over the last 0.3 s, in palm lengths per second) in frames the model names an open palm, 50th/75th/90th percentile: held open-palm segments 0.27-0.43 / 0.46-0.85 / 0.70-1.23, free movement 0.46 / 1.49 / 2.58. The middles overlap, the tails don't.

**The rule, chosen on the training recordings only:** between mouse and swipe mode, the open palm must be held 1.2 s with the hand under 0.5 palm lengths per second (`switch_hold_s`, `switch_max_speed`). Waking from sleep keeps 0.8 s, any speed. Tried on training: hold 0.8, 1.2, 1.5, 2.0 s, speed limit none, 1.0, 0.5, 0.3.

| Accidental mode switches per minute | Training | Test |
|---|---|---|
| 0.8 s, any palm | 1.97 | 2.38 |
| 1.2 s, under 0.5 palm lengths/s (chosen) | 0.25 | 0.93 |
| 2.0 s, any palm (not chosen: slower) | 0.31 | |

The app's controller reproduces both numbers exactly. On test, 34 of the 45 remaining switches are in `no_swipe` (hands waved on purpose), 5 in `relaxed`, 5 in `fist_cycles` (a replay artifact: the replay wakes at once after each sleep).

**What it doesn't fix.** An open hand resting still in front of the camera for 1.2 s still switches: stillness can't tell it from a deliberate switch. A dedicated switch gesture, to be recorded, will. Accidental sleeps from a fist the model names by mistake: 0.63 a minute on training, 0.68 on test, mostly in `no_swipe`. Whether a held switch works first time for a user was not measurable from these recordings (people formed the pose in the pause before the segment); it was tried live by the team, who found it fine for now.

## 2026-12-23 · The cursor, the clicks and the swipes: what made them feel bad

The complaint: the cursor isn't smooth, left and right clicks often fail, swipes are unreliable. The recordings stay on the computers they were made on, so this round was measured on what the repository holds (the check samples inside the shipped models: 9 real pinches and 32 real motion windows), on real photos of hands moved along known paths through the real tracker, and on a simulated user with a trembling hand. **None of it replaces a test on the recordings**; what still needs one is listed at the end.

**Would LiteRT predict better than NumPy? No.** The same weights give the same answers: the NumPy runner matches Keras within 1e-4. It isn't slow either (pose 0.05 ms, motion 3.8 ms per frame), and MediaPipe already runs LiteRT inside for the hand model. Going back would add about 43 MB and the Visual C++ runtime for nothing. What limits recognition is the rules around the models and the number of people they were trained on.

**The cursor moved in 30 steps a second.** Every camera frame placed the cursor once, so on a 120 Hz screen it stood still for three pictures and jumped on the fourth. The 1€ filter also ran on x and y separately, each with its own cut-off, which bends diagonal lines, and `time.monotonic` moves in steps of 15.6 ms on Windows before Python 3.13, which reads as the hand changing speed. Now one filter with a shared cut-off feeds a glide (critically damped, 144 steps a second, aimed a little ahead by the measured speed), timed with `perf_counter`.

| Tracked photo on known paths, 120 Hz screen | Before | After |
|---|---|---|
| Unevenness between display steps | 150% | 32% |
| Distance from the path | 18.6 px | 12.4 px |
| Jitter at rest | 1.35 px | 1.06 px |
| Lag | 41 ms | 41 ms |

The first tuning (stiffness 60) was smoother but lagged 58 ms; 100 was chosen because it costs no lag.

**Clicks became drags, and pinches weren't seen.** Two causes.
- The hand moves while the fingers close, and the cursor followed it during the press, so most clicks were tiny drags. The cursor is now pinned while the button is down until the hand moves more than `drag_start` (0.025 of the screen's height), and pinned again for the second click of a double click.
- The pinch was read from the 3-D distance between the fingertips, whose depth is an estimate that can be off by centimetres: it missed 4 of the 9 real pinches. The pose model saw them and was never asked. Now the distance is measured flat in the image and the pose model's opinion moves the threshold.

| Simulated trembling user | Before | After |
|---|---|---|
| A click stays a click (under 4 px) | 27% | 100% |
| Both clicks of a double click land together | 21% | 100% |
| Press lands on a 16 px target | 95% | 100% |
| Time to reach a 16 / 24 / 40 px target | 1.80 / 1.23 / 0.92 s | 1.64 / 1.27 / 1.01 s |

The cursor also slows down with a slow hand (`precision` 0.7): small targets come faster, large ones a little slower. 0.5 was tried and was slower everywhere.

**Swipes: the model alone decided, at 0.95.** The misses listed on 2026-12-09 are mostly strokes the model names right below that. `StrokeSwipeDetector` now lets the movement speak too: at 0.95 the model is enough, from 0.50 and from 0.30 it needs a stroke that is long, fast and straight enough. A stroke counts once, and the way back to where the hand rests is not a swipe. On the 32 real windows it finds the same swipes as the first rule, one or two frames earlier, plus one more in one window, and nothing in the free movements. A rule on the movement alone was tried and dropped: it fired in about 10 of the 30 windows named `none`.

Simulated strokes were also tried (0% found by the first rule, 7-43% by the new one). They say little: real swipes turn the hand by 43-58° around the elbow and start from a wound-up tilt, which the simulation doesn't have. That the model scores clean synthetic strokes low suggests it knows only the way two people swipe, which can't be shown here.

**Scrolling and tracks by pinching (new in swipe mode).** A pinch that pulls the page can't be mistaken for a swipe and gives exact control, so it is offered beside the flick.

**A flick could jump three slides.** A swipe up or down turned the wheel by three notches. That suits a feed, but a presentation takes each notch as a slide. It now sends Page Down or Page Up, as a presenter's clicker does; "Flick up or down: Scroll" in the settings brings the wheel back.

**Old settings would have hidden the new defaults.** `settings.json` held every value, so whoever had run Yeddin before would have kept control off at the start and the old smoothing. It now holds only what differs from the defaults, and an old file loses the values that were just that time's defaults.

**The window froze.** Drawing the new interface with Qt's render thread could stop the app: items painted in Python made that thread wait for Python's lock while the main thread, holding it, waited for the frame. Reproduced with a screenshot, gone with drawing on the main thread.

**Two mistakes only Windows showed.** The bundled font was a web font (WOFF2) with a `.ttf` name. Linux opens those, Windows doesn't, so the interface fell back to another typeface. It is now four TrueType files. And the packaged app's self-test never ended: reporting a problem counted as a new problem. A debugger attached to the stuck process on GitHub's Windows machine showed the loop. The self-test now also runs from source on every push, with the real windows.

**Still to do on the recordings.** `python tools/evaluate_models.py` against `--rule model`: the new rule has to find at least the 395 of 419 cued swipes of the first one without more false ones. Until then `control.swipe_rule: "model"` brings the first rule back.

**Training.** Kaggle's free GPU is enough; a paid cloud would only make the same result arrive sooner. Round 15's 4.5 hours come from small batches (64), 60 epochs, ten networks and `enable_op_determinism`; batches of 512 or more with a falling learning rate and fewer epochs should cut most of it (not measured). What would raise the scores is more people: every recording so far is from the same two.

## 2026-12-25 · Mute, play and pause, without new recordings

**The question.** Mute and play/pause were missing, and every pose the model knows was taken. New poses need recordings from many people. So the poses there are had to do more.

**What other apps do.** A fist is the most common gesture for mute (HandVol, hand-control and others), and an open palm or a tap the most common for play/pause. Sleep has no common gesture. One app uses the "rock" sign, which is an insult around the Mediterranean and hard to make for some hands.

**The fist mutes, the open palm sleeps.** The palm already switched the mode after 1.2 s. Kept up 2 s longer, it now puts Yeddin to sleep. This also makes the most common accident harmless: an open hand resting in view used to end up in the other mode, and now ends asleep.

**The fist has to be still.** The recordings showed 0.63 to 0.68 fists a minute named by mistake and held for 1 s, mostly in hands waved on purpose. Sleeping by accident was easy to miss, the sound going away isn't. The palm switch had the same trouble, and asking for a still hand cut it from 1.97 to 0.25 a minute, so the fist uses the same limit (`switch_max_speed`). **Not measured for the fist**: the recordings aren't on this computer.

**A quick pinch plays or pauses, in swipe mode only.** It counts when it is over within 0.5 s, moves less than 0.2 palm lengths, and the pose model itself names an index pinch in at least half of its pictures, because a pointing hand rests its thumb near the fingertips. It doesn't count right after a swipe, when the hand comes back, nor when it stops a page that is still rolling. Also **not measured on recordings**.

**Slides or videos.** "Flick up or down: Page or Scroll" asked the user how the computer should do something. The setting now asks what they are doing. For slides, all four flicks turn pages, since a sideways flick is what people try first, and a quick pinch does nothing, since people pinch the air while they talk.

**An animation that outlived its item.** Qt warned about "an invalid context" after mode changes. The small hands in the list of gestures moved by an endless animation with a script in it, and Qt kept it running after the list was replaced: one or two more after every change of mode, for as long as the app ran. 1.2.1 has this too. They now move by a timer, which ends with its item.

## 2026-12-25 · The hand coming back, and play or pause by accident: designed on simulated hands

**What was reported.** After a swipe, the hand coming back was sometimes a swipe the other way, and pointing or starting a swipe sometimes played or paused the video. More light made both rarer.

**How it was tested.** The recordings are on another computer, so the hands here are made up: 960 sequences built on the two left swipes found among the 32 real windows, with sizes, speeds, frame rates, noise and lost frames spread over the ranges measured on 2026-12-09. Real models, real controller. The rules were chosen on three sets and checked on others. A first version of these sequences was thrown away, because the app found 21% of its swipes (94% in the recordings): there the whole hand slid, while in a real swipe the index finger turns further than the palm.

**Three causes for the swipe the other way.**
- *The beginning was forgotten.* A stroke is looked for in the last 0.7 s. At the end of a slow way back, those 0.7 s hold only its last part, which starts near home, and a stroke that starts at home is a swipe. The rule now follows the movement back to where it began.
- *Home was forgotten.* A hand lost for 0.4 s in a fast swipe, as in dim light, had no home any more, and four pictures at the far end were enough for a new one. Now it takes 1 s, and a rest counts only when the hand was seen all through it.
- *It wasn't a swipe at all.* The thumb brushes the index finger as the hand flies back, and a pinch that moves sideways is a flick. A flick the other way now needs a pinch that began at least 2 s after the swipe.

**A quick pinch needs a real touch.** It counted from 0.40 palm lengths between the fingertips when the model said "index pinch", and a pointing hand comes that near without touching. Now they have to come within 0.20 (the real pinches at hand: 0.06 to 0.12), from at least 0.40 before and after. The key is pressed 0.25 s later, and not at all when the hand sets off or a swipe counts.

**A false pinch also cost the swipe.** While a pinch holds the page, and for 0.8 s after, swipes didn't count. Now a pinch that did nothing holds nothing back, and a sideways swipe counts when its pinch began less than 0.3 s before.

| Sets not used for the design | 1.3.0 | Now |
|---|---|---|
| The swipe rule alone: ways back that counted, without the hands that rest 2 s or more at the far end | 45 of 562 | 5 of 562 |
| The same rule: swipes found | 90.0% | 91.4% |
| The whole app, 222 swipes, the thumb near the finger in two thirds of the sequences: found | 127 | 154 |
| Swipes the other way | 12 | 5 |
| Play or pause by accident | 19 | 0 |
| Quick pinches on purpose that counted | 216 of 264 | 216 of 264 |

The first two rows are with a surer model than the real one is on these hands, so that it finds as many swipes as in the recordings. Without that: 80.4% and 81.2% found, 24 and 6 ways back.

**Tried and dropped, because they didn't help or cost more than they gave:** remembering every refused way back, a nearer home after small swipes, a flick only from a slow hand, a flick only after a real touch.

**What it doesn't solve.** A hand that rests 2 s or longer at the far end has a new home there, and its way back still counts about as often as before. Movement alone can't tell that from a hand that moved on and swipes on purpose. And when the thumb is near the finger as a swipe begins, about half of the swipes are still missed, mostly because the swipe model isn't sure: it learned from two people. More recordings would help there, not more rules.

**On the 18 test recordings**, with `python tools/compare_versions.py`: better, by much less than on simulated hands.

| The whole app, in swipe mode for videos | 1.3.0 | Now |
|---|---|---|
| Cued swipes found, of 419 | 333 | 345 |
| Swipes the other way | 10 | 8 |
| Other swipes nobody asked for | 33 | 33 |
| Play or pause by accident | 5 | 0 |

The step with quick pinches held none that opened again within half a second, or the tool didn't see them, so the quick pinch is still not measured on a real hand.

**A bigger loss came to light.** On 2026-12-09 the first swipe rule found 395 of these 419 swipes, with 16 nobody asked for. That was the rule alone and this is the whole app, so the two don't compare exactly, but 1.3.0 finds 62 fewer. The two suspects were both from 2026-12-23: the rule that looks at the stroke, which was never scored on the recordings, and the pinch that holds the page, during which swipes don't count.

## 2026-12-25 · One line lost one swipe in six

The 18 recordings were packed (`tools/pack_recordings.py`) and played here, each rule alone and in the whole app.

| Cued swipes found, of 419 | Alone | In the whole app |
|---|---|---|
| First rule (2026-12-09) | 395 | 391 |
| Rule that looks at the stroke | 350 | 345 |

So it was the rule, not the pinch. The loss was in P2's sessions (73 to 48 and 62 to 40), and all of it came from one condition: a frame counted only if **all 21 points of the hand** were in the picture, so that a hand dropping out of it isn't a swipe down. In front of a laptop, with the elbow on the desk, the wrist is often under the lower edge: in 42%, 37% and 27% of the frames of the swipes in three sessions. Every one of those frames was ignored.

Now only the points whose movement is measured have to be in the picture: the four knuckles and the tip of the index finger. In the steps that lower the hand out of the picture, still no swipe is found.

**Up and down lost swipes to the pinch too.** 5 swipes were named 0.03-0.08 s after thumb and index met, so the pinch began during the swipe. A swipe to the side already won over such a pinch; now one up or down does as well, if the pinch began at most 0.1 s before.

**The comparison counted wrong.** Where a step asks to drag quickly while pinching, the app changes track, which is what a pinch flicked sideways is for. 13 to 15 of the "other swipes nobody asked for" were those. They aren't counted any more, so this table doesn't compare with the one above.

| The whole app, in swipe mode for videos | 1.3.0 | Now |
|---|---|---|
| Cued swipes found, of 419 | 333 (79%) | 412 (98%) |
| Swipes the other way | 10 | 9 |
| Other swipes nobody asked for | 20 | 27 |
| Play or pause by accident | 4 | 0 |

(4 and not 5: the packed points are rounded.)

**On recordings that played no part in the fix.** The seven pointing sessions among the training recordings were looked at only afterwards. The swipe model has learned from them, so the totals flatter it, but it is the same model in both columns: the difference comes from the rules.

| 7 other sessions, the same two people | 1.3.0 | Now |
|---|---|---|
| Cued swipes found, of 422 | 375 (89%) | 420 (99.5%) |
| Swipes the other way | 8 | 2 |
| Other swipes nobody asked for | 14 | 19 |
| Play or pause by accident | 4 | 0 |

**What it costs.** 7 more swipes nobody asked for, in frames that were ignored before. Most of the 27 are slow sweeps of a pointing hand that the model is 30-50% sure of, and the small dip before a swipe up. Asking the model for 70% instead of 30% would give 408 found and 20 of these, but the low bar is there for people the model never saw, and no recording says how it does with them: these are two people, and both are in the training data.

**The lesson.** The rule was judged on simulated hands, which were always whole. The check on the recordings was written down as "still to do" on 2026-12-23, and 1.0.0 to 1.3.0 went out without it. `python tools/compare_versions.py` now has to run before a release that touches gestures.

## 2026-12-25 · Swipes seen on people who only point

Every number above is about two people, both in the training data. [IPN Hand](https://gibranbenitez.github.io/IPN_Hand/) has 50 others in front of their own computers, with MediaPipe's hand points and a licence that allows any use with credit (CC BY 4.0). It has no swipes like Yeddin's: its "throws" close the hand and fling it open. But it has two hours of people moving a pointing hand about, which is how Yeddin moves the cursor, so every swipe seen there is a mistake.

**Their pointing hand is recognised.** On one video of each, the check that lets a swipe count was open 96% of the time they pointed (median). It was under 90% for 9 of the 50, and under 70% for one.

**Swipes nobody made: 4.6 a minute** (20 people, 45 minutes; none for 3 of them). 1.3.0 gives the same. Slides or tracks would change while a new user only moves the cursor. The swipe model had learned what pointing isn't from two people.

**Rules don't solve it.** On other people of the 50, 6.8 a minute became 6.2 when the hand had to be still before a swipe; stricter than that, own swipes were lost. Asking the model for 60% instead of 30% gives 2.8 instead of 4.6, and misses swipes of people it never saw.

**Teaching the model does.** Four small trainings: on one of the two people, with and without 30 of the strangers as examples of "none", tested on the other person's sessions and on the 20 strangers who were left out.

| Trained on | Swipes of the other person found | Other way / nobody asked | Swipes nobody made, a minute |
|---|---|---|---|
| Person 1 | 180 of 209 | 1 / 4 | 4.6 |
| Person 1 and 30 strangers | 169 of 209 | 1 / 3 | 0.8 |
| Person 2 | 209 of 210 | 5 / 13 | 4.6 |
| Person 2 and 30 strangers | 210 of 210 | 10 / 21 | 1.1 |

Four to six times fewer, on people the model never saw. It isn't free: 11 fewer swipes found in one direction, and more false ones on person 1 in the other. These trainings had only the 3 to 5 test recordings of that one person, so what it costs with all the training recordings has to be measured. Lending the strangers' hand shapes and other speeds to the swipes was tried too, and was worse: 2.6 to 2.9 a minute on the first video of each of the 20, where the table's last column would say 0.6 and 1.0.

**This was the wrong conclusion:** see the next entry.

**Next.** Train on all the training recordings and the 30 strangers, and ship it only if the 18 test recordings lose nothing and the 20 strangers gain. How many swipes of a new person are found is still only known for one person at a time: no public recordings of such swipes by many people were found.

## 2026-12-25 · The model learned to recognise strangers

The model trained on all the recordings and the 30 strangers looked ready to ship: 410 of 419 swipes found, 8 the other way (1.3.1: 412 and 9), and 0.25 swipes a minute on the 20 strangers instead of 4.8. It was wrong, and none of these numbers could show it.

In its training data, every hand that swiped belonged to one of two people, and every other hand never did. So "a hand I don't know" was enough to answer "no swipe". Testing on the other of the two people didn't show it either: both sat in front of the same kind of camera, with the same tracker.

It came out by chance, when made-up strokes of strangers' hands, meant for the file's self-check, all got "no swipe". A test for it: the 417 swipes of the test recordings, done by the hands of the 20 test strangers. The stranger's hand shape and tracker noise are kept, and the movement and the bending of the fingers come from the swipe.

| Share of those swipes the model sees (30% or more) | Recorded | By strangers' hands |
|---|---|---|
| 1.3.1 | 99.5% | 92% |
| Trained with strangers as "none" (3 networks) | 99% | 68% |
| The same, with every moment that fooled 1.3.1 (10 networks) | 99% | 28% |

It would have ignored most swipes of new users. It was not shipped.

**The lesson.** Examples of one class from a new source teach the source. Whatever is added as "none" has to be added as swipes too.

## 2026-12-26 · Strangers' hands that swipe too

The model has to meet strangers who swipe. No public recordings of that were found, so they are computed: a recorded swipe is done by a stranger's hand, which keeps its own shape and its own tracker noise (`tools/other_hands.py`). The recorded movements that aren't swipes are done by strangers' hands as well, so that a computed hand says nothing about the answer either.

**What it learned from:** the same 30 recordings as before, 69,000 moments of the 30 strangers who only point (among them every one that fooled 1.3.1), and 22,000 computed examples, 10,000 of them swipes. Half of the computed ones are larger, smaller, faster or slower than recorded. With all of them changed, slow swipes were seen more often, but the trial model saw 0.5 swipes a minute that nobody made instead of 0.4.

**The whole app** on the 18 test recordings and the 20 strangers kept for testing:

| | 1.3.1 | Now |
|---|---|---|
| Cued swipes found, of 419 | 412 | 413 |
| Swipes the other way | 9 | 7 |
| Other swipes nobody asked for | 27 | 22 |
| Play or pause by accident | 0 | 0 |
| Swipes a minute on people who only point | 4.8 | 0.45 |

The fewer swipes the other way come from the rule, not the model: a hand that comes back too far now needs a model that is 70% sure. With 1.3.1's model, that rule alone gives 7 too, and 411 found.

Of the 0.45, 0.25 remain with a model that never sees a swipe: they are pinches moved sideways, which change the track too. Alone, the swipe rule went from 4.6 to 0.2 a minute, and sees none for 14 of the 20 people.

**The test the last model failed.** Share of the 417 swipes that the model sees (30% or more):

| | 1.3.1 | The rejected model | Now |
|---|---|---|---|
| As recorded | 99.5% | 99% | 99.8% |
| By strangers' hands | 93% | 28% | 99% |
| By strangers' hands, slower | 81% | | 94% |
| By strangers' hands, faster | 94.5% | | 99.5% |
| By strangers' hands, smaller | 87% | | 98% |

**A person it never saw.** Trained on one of the two people and tested on the other, with 2 networks instead of 10:

| Tested on | Without strangers | With strangers |
|---|---|---|
| Person 2 | 204 of 209, 7 the other way, 9 others | 201 of 209, 2 the other way, 6 others |
| Person 1 | 183 of 210, 4 the other way, 15 others | 181 of 210, 6 the other way, 17 others |

About the same. The strangers cost nothing here, but they don't help with a new person's real swipes either. What helps is recordings of more people: person 2 recorded about a third as many swipes, and the model that learned only from those finds 86%.

**What isn't known.**
- The strangers' swipes are computed. Nobody new has swiped in front of this model yet.
- The 18 test recordings helped to find the last mistakes and to choose this training, so their numbers flatter it a little.
- Swipes drawn from a formula instead of a recording are seen less often than by 1.3.1 (45% and 52%), mostly those going up. Real ones going up are seen more often: 99% by strangers' hands, 85% before.

## 2026-12-26 · Clicks nobody made

The last swipe model was tried on a real desk, and the first complaint wasn't about swipes: in mouse mode, pointing with the thumb near the index, or moving the hand fast, clicked. The tests hadn't said so, because nothing measured it. The steps where nobody clicks were only ever counted for swipes.

**Measured** in mouse mode, through the whole app: the 20 people of IPN Hand kept for testing, who point for 44.6 minutes, and the steps of the own test recordings that aren't pinches (in one of them, moving the cursor, people were told to pinch now and then, so a few of those clicks are right).

| | 1.3.1 | Now |
|---|---|---|
| Left clicks a minute, people who only point | 5.7 | 0.09 |
| Right clicks a minute, the same | 15.5 | 0.13 |
| Left and right clicks in those steps (35 minutes) | 128 and 113 | 20 and 2 |
| Real index pinches that click, of 47 | 47 | 45 |
| Real middle pinches that click, of 9 | 7 | 8 |

**Why.**
- The button was pressed whenever the model said "pinch" and thumb and finger were near each other. A pointing hand rests its thumb on the middle finger or beside the index, so both are often true.
- A fast hand is blurred, and the tracker then guesses where the thumb is.
- The pose model knew the pointing hands of two people. It named 68% of the strangers' pointing hands a point, and 22% of the moments where their thumb and index touch a pinch.
- A bug, since the first version: when the hand was lost for half a second, the button was let go, but the pinch was still remembered as closed. A hand that came back pressed the button again at once.

**What changed** (`src/yeddin/application/pinch.py`).
- **A pinch is a movement, not a shape.** Thumb and index have to have been apart, close within 0.6 s, and touch while the hand isn't flying. Whatever closes in flight does nothing until it opens again. A patent of Google's describes the same filter: pinches seen while the hand moves fast are left out ([US 12572219](https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/12572219)).
- **The right click is a tap.** Thumb and middle finger touch and part again within 1.5 s, and the click comes when they part. A thumb that rests there does nothing.
- **The pose model learned from other people too** (`tools/train_poses.py`): the 30 training people of IPN Hand, pointing, with the thumb beside the index, touching it, with an open hand and with a fist. The recorded poses are also used with the finger lengths of those people, so that a stranger's proportions say nothing about the pose. That lesson is from the day before.

| Pose model: share named right | Before | Now |
|---|---|---|
| Own test recordings | 96.8% | 96.3% |
| Strangers' pointing hands | 68% | 91% |
| Strangers' thumb and index touching | 22% | 77% |
| Strangers' open hands and fists | 66% and 68% | 94% and 80% |

A relaxed hand is named right a little less often (94.5% before, 91% now), mostly as an open one. In 47 minutes of the own recordings that changed the mode 49 times instead of 45 where nobody asked for it, and muted 14 times instead of 23.

**What it costs.** A click comes 33 ms later. And whoever pinches in the middle of a fast move gets no click: the hand has to have arrived first.

**Play or pause by itself** was the other half of the complaint, and it couldn't be reproduced. In 75 minutes of the own test recordings and 37 of the 20 strangers, in swipe mode, there were 9 play/pauses that no step had asked for before, and 11 at first with the new models. Looked at one by one, the fingers really touched each time; four are in the step that asks to pinch now and then. One gap was found by reading the code: only a swipe that counted held back a quick pinch. After a flick that wasn't recognised, a thumb brushing the index could play or pause. Now a hand that has flown within the last 0.9 s doesn't. The four real pinches still count, one made while talking doesn't any more, and strangers hold the page by mistake 191 times instead of 457.

## 2026-12-26 · "Previous" too easily, "next" hardly at all

The second complaint: with the right hand, flicking down is seen all the time and flicking up is hard to get. The test recordings said 98% found, up as well as down.

**What the recordings can't show.** In them, people hold their hand still, wait for the cue, and go. Without a cue, the hand swings back first, as an arm does before a throw: it dips before it goes up. That was tested by adding such a swing to every recorded flick, as long as the flick itself.

| | Left | Right | Up | Down |
|---|---|---|---|---|
| The opposite counted first, before | 9% | 41% | 57% | 44% |
| Now | 0% | 0% | 6% | 0% |
| The flick itself found, before | 91% | 85% | 85% | 77% |
| Now | 98% | 100% | 94% | 100% |
| As a left hand (mirrored): the opposite first, before | 54% | 11% | 62% | 50% |
| Now | 2% | 0% | 11% | 0% |

The dip counted as a flick down. The flick up after it either counted as well, and the two cancelled out, or it was taken for the hand coming back and ignored. Either way a "previous" was seen and no "next". With a swing half as long, 21% of the flicks up did it; now 2%.

**What changed.**
- **The training knows swings** (`tools/build_dataset.py`): each cued swipe twice more with a swing before it, of 15 to 100% of its length, in 0.13 to 0.45 s; and the swing itself as "none", unless it is as long as a swipe, because then nobody can tell. All of it is also done by strangers' hands.
- **The swing counts four times** in the training. Counted once, 15% of the flicks up with a half-length swing still did the opposite first.
- **Under 50% from the model nothing counts,** 30% before. With models that learned from one of the two people and were tested on the other, that loses 4 of 419 swipes and 7 of 34 that nobody asked for.
- **Flicks in other ways than the two recorded ones** (`tools/drawn_flicks.py`). All recorded swipes are of two people, and lending them to other hands changes the hand, not the way it moves. So strangers' still hands now also flick by a formula: with the arm, the wrist or both, as long as the recorded swipes, with and without a swing. The same formula draws what isn't a swipe.
- **More of what fools it.** Drawn flicks made the model more open to any quick movement: false swipes on strangers who point doubled in the first trials. The 1,094 moments of the 30 training strangers that fooled those trials went into the training as "none".

**The whole app** on the 18 test recordings and the 20 strangers kept for testing (44.6 minutes of pointing):

| | 1.3.1 | The version tried | Now |
|---|---|---|---|
| Cued swipes found, of 419 | 412 | 413 | 412 |
| Swipes the other way | 9 | 7 | 3 |
| Other swipes nobody asked for | 27 | 22 | 18 |
| Swipes a minute on people who only point | 4.8 | 0.45 | 0.16 |

**What isn't known.**
- Whether the drawn flicks help a new person. Trained on one of the two people and tested on the other, they changed little: 385 of 419 found without them, 382 with them, and the opposite 6 times and then 2. By a formula the training doesn't use, flicks of the test strangers' hands are found 73% of the time instead of 20%, but both formulas have the same author.
- The swings are computed too, and so is the left hand: every own recording is of a right hand. `python tools/capture.py --script everyday --hand left` records what is missing, without cues.
- The 18 test recordings have helped to choose three trainings by now, so their numbers flatter it a little.

## 2026-12-26 · "Next" still reads as "previous": the finger rests at the top

*The wait described here was replaced the same day; see the next entry.*

The version above was ready to be published. Then came a screen recording of it in use: 37 seconds of flicks up, 16 with the right hand and 13 with the left. Yeddin saw none of the 29, and 23 times a flick down.

**What the hand really does.** A finger that points rests at the top: there is no way up from there. So for a flick up it first goes all the way down, a bit more than a palm's length, stays there for up to half a second, and flies back up to where it was. Yeddin counted the way down as "previous", and took the flick itself for the hand coming back.

**Why the numbers didn't show it.** In the cued recordings the hand waited low and went up from there: it dipped by a tenth of a palm's length first, not by a whole one. The swings added in the entry above were quick, and most of them shorter than the flick: a swing, not a trip down and back. Of flicks with such a run-up, made from recorded swipes, the new model of that entry recognised 6%.

**What tells the two apart.** Not the way down: at its fastest it is 5 palm lengths a second in the recorded swipes down, 5 in the run-ups of the right hand and 7 in those of the left. The way back up is. After a real swipe down the hand came back at 2.3 to 5.3 palm lengths a second (10th to 90th percentile), and in the flicks up it went at 6.2 to 9.9. Together with the pace of the way down, that sorts 99% of all pairs correctly.

**What changed.**
- **A way down waits for what follows** (`src/yeddin/application/swipes.py`). A hand that flies back up made a swipe up. One that comes back slowly, stays down for 0.6 s or leaves made a swipe down.
- **A pinch that begins after the swipe did doesn't hold it back.** The finger that bends for the run-up meets the thumb, and Yeddin took that for a pinch holding the page. That cost three of the 16 flicks of the right hand.
- **One flick counts once,** also when the hand twitches on its way up.
- **A slow camera is allowed for.** With 15 pictures a second, as in dim light, the pace comes out 12% too low.

## 2026-12-26 · Which of the two is the flick

The wait of the entry above was tried in use, on a second screen recording: 81 seconds, 42 flicks down, 8 up and two to the side. "Previous" came late or not at all, and 15 times Yeddin saw "next" instead. Fingers that didn't touch were shown as a pinch for 15 seconds, and held the page for 11.

**What was wrong with the rule.** It took for granted that the finger rests at the top. In this recording, the same person flicking down rests at the bottom: the finger goes up gently first, then flicks down. That is the same habit as with "next", mirrored: a run-up, then the flick, then a rest at its end. In the cued recordings it is the other way round: the flick first, then the hand comes back. So where the hand rests says nothing about what is meant, and nor does which way comes first.

**What does tell.**
- **The pace.** The flick is the faster of the two ways, about 1.5 times in the middle, in both habits. One pair can mislead (the spread is as large as the difference); a few in a row hardly do.
- **The pauses.** Between the two ways of a pair the hand waits 0.1 to 0.3 s, between two pairs 0.3 to 0.75 s.

**What changed** (`src/yeddin/application/up_down.py`). Yeddin follows every way the hand goes up and down, and keeps how likely each of four habits is: flicking up or down, with a run-up first or coming back after. Because the estimate is there before the next flick begins, a swipe counts while the hand is still flying. Only when the habit isn't clear, as with the first swipe after a while, does it wait for what follows. A flick that is like the last ones also counts when the model doesn't see it, but only within 15 seconds of one that it did see.

| | 1.4.0 as first built | With the wait | Now |
|---|---|---|---|
| First recording: "next" found, of 29 | 0 | 26 | 28 |
| Second recording: "previous" found in time, of 42 | 2 | 0 | 29 |
| Second recording: "next" found in time, of 8 | 3 | 3 | 5 |
| Swipes nobody made, both recordings | 38 | 16 | 1 |
| Swipes a minute on people who only point (20 people, 11 minutes) | 0.18 | 0.27 | 0.18 |

"In time" is within 0.6 s of the finger's fastest moment. In the middle, "previous" now counts 13 ms after it.

**Pinches that weren't.** The pose model takes a finger that points down over a hanging thumb for a pinch, and is sure of it. Measured in the image, those fingertips were 0.24 to 0.40 palm lengths apart, and real pinches 0.08 to 0.20. The limit was 0.40 and is 0.28 now, for the button, the page and the picture on the screen. The page was held for 0.5 s instead of 11, and a pinch shown for 1.8 s instead of 15. Real pinches are held as before: 99.5% of the time, and 75% with the hand turned.

A finger that has just flicked down also looks like a fist, and twice muted the sound. A fist now starts to count one second after a swipe.

**What was tried and dropped.**
- **Teaching the model these flicks.** Trained on one recording and judged on the other, it found one or two flicks more, and saw twice as many swipes on people who only point (13 and 15 in 11 minutes, 7 before with the same two networks). Two recordings of one person are too few.
- **Counting by the movement alone,** without the model: 0.5 to 1.5 swipes a minute on people who only point.
- **Naming the next likely pose** when the fingertips are apart. With the model 98% sure of a pinch, that can be a fist at 1%, and a fist lets go: one recorded long pinch was no longer held at all. It is named a pointing finger instead.

**What isn't known, or not solved.**
- The rule was built on these two recordings, both of one person, and on the cued ones of two people, so its numbers there flatter it. The 20 strangers weren't used to build it, but their number was looked at along the way.
- The first flick after changing direction is found about half the time, later ones 86%, in 60 mixes cut from the recordings. The mixes change direction far more often than people do, and there one swipe nobody made comes with every six that were asked for.
- Flicks made with the finger alone, the hand still, are hardly seen by the model. They count only in a row with others.
- With 15 pictures a second, as in dim light, 71% of the flicks in those mixes are found instead of 77%.

## 2026-12-26 · Pinches seen from the front

"I am trying to pinch to click, and it is not detecting it most of the time, but it is detecting it good sideways." A third screen recording shows it: 27 seconds of quick pinches, first with the palm to the camera and the index up, then from the side, then with the back of the hand. Every touch was marked by hand, picture by picture, and the hand points were read back from the drawing of the app itself, so that a replay sees what the app saw. The replay clicks at the same moments as the app had.

**What was wrong.** From the front, the index folds down over the thumb, and three things follow:
- **The distance was measured to the wrong place.** The tracker puts the tip of the folded index *past* the thumb. The two tips were 0.27 to 0.39 palm lengths apart while the fingers touched, and 0.31 to 0.40 while they were open. No limit can tell those apart.
- **The pose model calls it a fist,** and is 80 to 100% sure. It has never been shown a pinch from the front.
- **Open is less open.** From the side the fingers part by 0.40 to 0.50 between two quick pinches, from the front by 0.30 to 0.35. The button wanted 0.35 to be ready for a click, and 0.46 to let go, so two quick pinches from the side often became one long one.

**What changed.**
- **The thumb is measured against the whole last joint of a folded index** (`domain/geometry.py`). A touch is now 0.05 to 0.24, open 0.29 to 0.45. Pinches in the older recordings measure as before.
- **A "fist" with the thumb on the folded index is a pinch** (`domain/gestures.py`), if the index tip isn't far below its knuckle and the thumb keeps away from the middle finger. A fist has it the other way round: of 1979 pictures of fists, 14 are taken for a pinch (5 before). One of the 15 recorded fists clicks, for 0.07 s, while the hand is still closing.
- **Letting go is judged by how much farther apart the fingers are than they were** (`application/pinch.py`): 0.13 for a click, 0.22 for a pinch held longer than half a second.
- **Two pictures are enough** when the hand is still and the model sure. Some quick pinches have no third.
- **Play and pause** use the same distance, and one picture that looks like a fist no longer spoils the pinch that follows.

| | Before | Now |
|---|---|---|
| Pinches from the front that click, of 25 | 4 | 25 |
| From the side, of 14 | 8 | 13 |
| With the back of the hand to the camera, of 9 | 2 | 6 |
| From the first touch to the click, in the middle | 70 ms | 33 ms |
| From the last touch to letting go, in the middle | 330 ms | 100 ms |
| Left clicks a minute, people who only point (20 for testing, 45 minutes) | 0.07 | 0.02 |
| The same, all 50 people (53 minutes) | 0.09 | 0.06 |
| Long pinches held, straight and turned | 99.5% and 75% | 99.2% and 87% |
| Swipes found in the cued recordings, of 419 | 411 | 411 |

In swipe mode, 28 of 47 quick pinches play or pause, and 4 did before. Most of the others are the first of two pinches less than a quarter of a second apart: those two count as one.

**A mistake in the measuring.** While this was built, the false clicks were counted with stored answers of the pose model of 1.3.1, not of the one in the app: for the strangers' hands, 28% of the pictures were named differently. "Fist means pinch" alone then seemed to click six times as often as before, so the rule also asks for a folded index and a calm hand. Counted again with the right model, those two conditions make no difference (0.06 a minute with and without). They cost no pinch either, and stay. The table is from the second count.

**What isn't known, or not solved.**
- The limits were found on this recording, of one person, and the same recording gives the numbers above. The people who only point say something about false clicks, but nothing about real pinches from the front.
- With 15 pictures a second, as in dim light, 16 to 19 of the 25 are found, because a quick pinch then lasts one or two pictures. Before, it was 3 or 4.
- Pinches so quick that the finger is hardly lifted in between still count as one.
- Play or pause that nobody asked for: 6 in 37 minutes of strangers who do all sorts of gestures, 3 before. Looked at one by one, thumb and index met each time. In 41 minutes of the own recordings, 4, two of them where pinches were asked for; 1 before.
- The pose model still doesn't know this pinch. Recordings of it, from more people, would be better than the rule.

## 2026-12-26 · Is 1.4.0 better than 1.3.1?

Both versions, each with its own models, on the same hands:

| | 1.3.1 | 1.4.0 |
|---|---|---|
| Quick pinches that click (third recording, of 48) | 2 | 44 |
| "Next" found in time (first two recordings, of 37) | 6 | 33 |
| "Previous" found in time (second recording, of 42) | 3 | 29 |
| Swipes nobody made, those two recordings | 43 | 1 |
| Swipes on cue, of 419 | 412 | 411 |
| Swipes nobody made, cued recordings | 36 | 18 |
| False swipes a minute, 20 people who only point (11 minutes) | 6.1 | 0.18 |
| False clicks a minute, left and right, the same people (45 minutes) | 21 | 0.15 |
| Play or pause nobody asked for, the same people (37 minutes) | 0 | 6 |
| Work per picture in swipe mode, without the hand tracker | 4.7 ms | 4.1 ms |

In the third recording, 1.3.1 pressed the button once and held it for 8.6 seconds, then for 11.8: it never saw the fingers open.

**What got worse.** More quick pinches count, so more unasked ones do too. A flick down on cue is found 50 times of 54 instead of 53, and the slowest tenth of those come 0.4 s later, because Yeddin waits when it isn't sure which way is meant. The right button can't be held any more, and a pinch in the middle of a fast move doesn't click.

**What the table can't say.** The rules of 1.4.0 were built on the three recordings of its first four rows, all of one person. The rows about strangers weren't used to build the rules, but strangers only show what shouldn't count. How well other people's own flicks and pinches are found is not known.

## 2026-12-26 · A keyboard for the hand (1.6.0)

**Why not the system's own.** I found no documented way for an app to bring up Windows' touch keyboard, and people report that the known tricks often fail on Windows 11. GNOME's isn't meant to be called from outside. Qt's own keyboard is under the GPL or a paid licence, which doesn't fit Yeddin's. So the keyboard is Yeddin's: large keys, and a key counts for the place where the fingers met, not where they came apart.

**Typing isn't pressing keys.** The computer may have a French layout while Yeddin's keyboard shows Arabic. Windows and macOS take characters as they are. X11 doesn't: a character that the layout lacks is lent an unused key for the moment. On Wayland only the characters of the desktop's own layout can be typed.

**Was that a text field?** Only the program itself knows, and it says so to the system's accessibility service. Asked after a click in real programs, on GitHub's computers:

| | Fields noticed | Rightly left alone |
|---|---|---|
| Windows: Chrome, Edge | Inputs, text areas, editors in a page | Read-only fields, buttons, the page |
| Windows: Firefox | Inputs, text areas (nothing else was tried) | Read-only fields, buttons |
| Windows: Notepad, console, Windows Forms | Text fields, also in a combo box | Read-only fields, lists, buttons, Explorer |
| macOS: TextEdit, Safari, Chrome, Edge | Inputs, text areas, editors in a page | Read-only fields, buttons |
| macOS: Firefox | Inputs, text areas, except the very first field after it starts | Buttons, but **not** read-only fields |
| Linux: Firefox | Inputs, text areas, editors in a page | Read-only fields, buttons, links |
| Linux: Chrome | **None**: it tells the service nothing | |

For the rest there is **Show the keyboard** in the menu beside the clock.

**Mistakes on the way.**
- Browsers tell nothing until somebody has asked for the first time, and need up to some seconds then. The first text field clicked was missed. Now Yeddin asks the program in front something as soon as it is in front.
- On a Mac, pressing a key of the keyboard brought Yeddin to the front, and the letters went nowhere. AppKit has a style for windows that don't do this, but ignores it in a window that was made without it, as Qt's are. It takes a message that Apple doesn't document; Wine uses the same one.
- On a Mac, the question "what has the focus?" put to the whole system fails with error -25204. Put to the program in front, it works.
- An editor in a web page is, for Windows, only a group with a text in it. Whether the text can be written in had to be asked of the text itself.
- The question can take long when a program hangs, so it is asked on a thread of its own. As a Qt thread, one that was still waiting when Yeddin quit crashed it.

**After the first trial.** Two things went wrong:
- **It opened behind Windows' search.** Windows stacks windows in layers. The search window lies in one above "always on top" (number 13; those of ordinary apps are in number 1), and only a signed program that Windows trusts as an assistive technology may go higher. So Yeddin doesn't cover it: it makes it less high while the keyboard is there, so that it ends where the keyboard begins (`infrastructure/win_layers.py`). Tried on Windows Server 2025: the search window ends above the keyboard, takes what is typed, and is as before afterwards.
- **It came back after sleep, with no text field clicked.** Only its picture was hidden while asleep, not the reason for it. Now it is gone when mouse mode ends or when the text field loses the focus, and only another click brings it back.

## 2026-12-26 · A touch can't be measured, it has to be seen

"Either detecting false pinches, like my fingers didn't touch at all, even though I am sideways, (…) and also it is not detecting pinches, even though I am pinching multiple times." Two screen recordings show both. Every touch in them was marked by hand, picture by picture: 131, of which 81 with a folded index, as from the front. The app's drawing was painted out of their camera pictures. Then both versions of the app were played on them, from the picture to the click.

**Why no limit can be right.** The app went by the distance between two points on the hand. In the recordings, touching tips measured 0.16 to 0.30 palm lengths, tips with a gap between them 0.21 to 0.39. To be sure of the gap, a 3-D hand was drawn before real rooms and shown to MediaPipe: touching 0.14 to 0.28, 3 to 5 mm apart 0.16 to 0.32. The two overlap, so every limit misses pinches or invents some, and each earlier fix only moved it.

**What changed.** The gap is in the picture, only not in the points. So a small network now looks at the picture (`infrastructure/touch_model.py`):
- It gets the two fingertips, cut out upright and always as large, and the hand's points. It says how surely they touch.
- It learned from the 3-D hand alone (docs/DATASET.md), because only there the truth is known to the millimetre. The recordings above, and all other people, only test it.
- One picture's answer doesn't click. It moves a belief, which has to be sure enough (`application/pinch.py`).
- A click is also a movement. How far apart two points measure depends on the view, but how much nearer they come within a third of a second doesn't: the view is the same meanwhile. Before the real pinches of the first recording it was 0.23 palm lengths or more, before the clicks without a touch 0.15 at most. So a click needs 0.17, and with that, the picture is trusted a little more. The fingers of all 48 pinches of an older recording came nearer by at least 0.22 within half a second. Slow pinches count too: with the recordings played three times slower, 121 of 131.
- Fingers that open let go, by the same reasoning, however sure the picture looks.
- No click begins while the hand flies, while the pose model rules a pinch out, or while the palm's length jumps from picture to picture: then MediaPipe has put the points on a sleeve or a wall.
- Play and pause in swipe mode, and the gesture that is shown, go by the same answer.

| | 1.5.0 | Now |
|---|---|---|
| Pinches that clicked, first recording | 20 of 31 | 31 of 31 |
| Pinches that clicked, second recording | 42 of 100 | 93 of 100 |
| Clicks without a touch, both recordings | 11, held for 9 s | 1, held for 0.9 s |
| From the touch to the click: half of them / nine in ten within | 33 / 70 ms | 33 / 63 ms |
| Clicks of 10 people of IPN Hand who only point, in 21 minutes | 0 | 11 |
| Quick pinches with play or pause after them, both recordings | 39 of 131 | 61 of 131 |
| Swipes found in the test recordings | 411 of 419 | 411 of 419 |

Quick pinches in a row count as one for play and pause, and many of these are, so no 131 can be reached there. The four networks, whose answers are averaged, need 2.2 ms a picture.

**What didn't help.**
- A larger network, and training twice as long: no better on either recording.
- Pictures of 30 real people, pointing and zooming: hardly better on others, a little worse on these recordings.
- Training on one recording to test on the other: better one way, worse the other. One person's hand and camera are too few.
- For every touch, a gap whose points measure the same, so that only the picture can tell them apart. It sounded right, and found only half as many pinches: the distance does carry something.
- The fingertips always turned side by side, and a deeper network: hardly better on the 3-D hand, worse on the recordings.
- Counting a touch as more likely than the networks say: more hits, but also clicks with clearly open fingers. It helped only together with the movement.
- Doing without the pose model's veto, now that the movement is asked for: 31 instead of 11 clicks by people who only point.
- Pictures without any fingertips in them, as "no": no fewer clicks on sleeves, and more missed pinches. The palm's length did that.

**Mistakes on the way.**
- A third of the videos of IPN Hand (75 of 200) have a few pictures fewer than hand points. The points then lie beside the hand, and the first networks learned from that. Only the videos that fit are used now, also for the test.
- Two "false" clicks were real touches that had been overlooked when marking. They were looked at again, picture by picture, and count as touches in both columns.
- The first numbers came from a shortcut, with the hands found once and the pictures' answers added later. From the picture to the click, there were still clicks with clearly open fingers. Only that led to the movement.
- It looked as if a hand darker than the room was the trouble: brightened, a misread picture was read right. On drawn hands the network had never seen, dark ones are read as well as bright ones. So nothing was changed for that.

**What isn't known, or not solved.**
- The one click without a touch: the thumb is right under a hooked index and nearly meets it. Of the seven missed pinches, at least two ran into the one before, because the fingers hardly opened between them.
- The eleven clicks of people who only point: in three the fingertips do meet, in one it can't be told, in seven they are apart or the points lie beside the hand, on a sleeve or a wall. 1.5.0 made none.
- An older recording shows the app's own window, with its dots painted over the fingertips. There, 24 of 48 pinches click instead of 29. The app itself never sees those dots.
- The strictness of the belief and the limits for the movement and the palm were set on these recordings and on the people who only point, so the table flatters them a little. The network never saw either.
- Both recordings are of one person with one camera.
- Dragging is hardly tested: the recordings hold only one pinch of more than 0.6 s. It lasted 1.6 s and stayed whole.
- The right click still goes by distance and movement.

## 2026-12-27 · Speaking instead of typing (1.6.0)

**Which model.** Whisper runs on the computer itself and may be used by everyone (MIT). Forty sentences read aloud per language, from Google's FLEURS, for Arabic the Egyptian set, which is in standard Arabic; words wrong / letters wrong:

| | Size | English | French | Arabic (standard) |
|---|---|---|---|---|
| base | 82 MB | 10% / 5% | 28% / 12% | 48% / 15% |
| small | 264 MB | 6% / 3% | 16% / 6% | 23% / 6% |

So it is "small". A sentence of 10 seconds takes it 3.5 s on three of four cores, and the hand is followed as fast as before meanwhile (9 ms a picture). On two cores it takes 5.3 s; on all four 3.2 s, but then the hand takes 15 ms. With 5 bits a number instead of 8, the file is 190 MB and as accurate in French, but takes a fifth longer. Read sentences are easier than somebody thinking aloud into a cheap microphone, so in daily use expect more errors than these.

**Tunisian isn't Arabic to it.** Of everyday Tunisian, which mixes in French, "small" gets 83% of the words wrong: it writes a standard Arabic sentence that sounds similar and means something else. It isn't offered for Tunisian.

**Mistakes on the way, and what helped.**
- **Whisper hears sentences in noise.** From two seconds of plain noise it wrote "I'm going to put the other one in the middle." So it only gets what a small detector (Silero VAD) takes for speech. That one is part of Yeddin, runs in NumPy like the gesture models, and needs 0.2 ms for 32 ms of sound.
- **A shorter window** than Whisper's 30 seconds halves the time for short sentences. But "base" then repeated some sentences over and over: 25% of the words wrong instead of 11%, on the same 12 sentences. So it always gets its 30 seconds.
- **"Um"s.** Whisper leaves out most of them by itself. The rest goes by lists for each language, with words said twice and commas left over. The first lists also took "3 mm", the second "nous" of "nous nous voyons" and the second "her" of "gave her her book". Of the 120 sentences above, which hold no fillers, the lists now change none. Words that may also mean something ("like", "genre", "يعني") stay, since leaving out a word that was meant is worse.
- **A pinch was lost** when it came just after "Not now": the question took it while it faded away.
- **On a Mac there was no microphone key.** whisper.cpp's package for Intel and AMD needs features that very old processors lack, so Yeddin asks NumPy for them. On Apple's chips, NumPy answers "not there", and rightly so. Now only Intel and AMD are asked.
- **On X11,** a letter that the layout lacks is lent a spare key. Eight of them were enough for the keys of a keyboard, but a sentence in Arabic lends more, each one anew. Now all spare keys take turns.

**What isn't known.** All of this is measured on clean recordings of others. How well it understands somebody in front of a laptop, with fillers and half sentences, still has to be tried.

## 2026-12-27 · A sentence in one second instead of four (1.6.0)

The first try in front of a laptop: understood well, but slow. Whisper works on 30 seconds of sound, however short the sentence is, so each one took 3.4 s, after a pause of a second.

**Another model for English and French.** Parakeet TDT 0.6b v3 (NVIDIA, CC BY 4.0, also for commercial use) only works on what was said. The same 40 sentences per language, on three cores:

| | English | French | 10 s of speech | Download | Memory while in use |
|---|---|---|---|---|---|
| Whisper small | 6.2% | 15.8% | 3.4 s | 264 MB | 470 MB |
| Parakeet, 8 bits | **4.9%** | **6.6%** | **0.5 s** | 672 MB | 850 MB |

With the special instructions of newer processors hidden from it, as on an ordinary laptop, 10 seconds take it 0.6 s, a short sentence 0.2 s. It doesn't know Arabic, which stays with Whisper.

**The rest of the wait.** The pause that ends a phrase is 0.7 s instead of 1 s, which costs read sentences no accuracy. The model reads as soon as 0.35 s of silence hint at an end, and what it read is used if nothing else is said. The microphone opens at once, while the model is still being loaded. Measured in the whole app, from the last sound to the text in another program's field: 0.7 to 1.3 s. The hand is followed at the same speed meanwhile (11 ms a picture alone, 11 to 17 ms while it reads).

**What was tried and left.**
- **Whisper with a shorter window** takes half the time, but gets 21 to 26% of the French words wrong, and 40% of the Arabic ones. A Whisper trained for short windows (FUTO's) was no better here.
- **Nemotron 3.5** (NVIDIA) writes while one is still speaking, but gets 9% of the English and 14% of the French words wrong. In standard Arabic it is far better than Whisper: 9% against 23%.
- **The graphics card.** Others measured whisper.cpp three to four times faster on built-in graphics. It would need an own build for each system, and helps only where the graphics driver plays along. The other model gives more on every computer.

**Mistakes on the way, and what helped.**
- **"стоп".** Parakeet knows 25 languages and works out by itself which one it hears. With one or two words it is sometimes wrong, and "stop" came out in Cyrillic, "L'île de" as "Лі думку". The last step of the model adds a number to the score of each syllable, so Yeddin lowers it for the 2813 of 8192 syllables that hold letters neither English nor French has. Sentences are written as before.
- **Short phrases stayed empty,** up to a third of pieces cut out of sentences. The model decides too easily that nothing was said. With half a point less for that decision it is half as many, and none of 120 single words. With 3 points, "yes" becomes "yeah yeah".
- **Single words are its weak side.** Of 50 one-word recordings (Speech Commands, cheap microphones), Parakeet gets 41 right and Whisper 46: "up" turns into "uh", "on" into "um". Saying them louder, slower, twice in a row or with less silence around them changed nothing beyond chance (91 to 99 of 120). In whole sentences it is the better one, and seven times as fast, so it stays.
- **It writes every "um",** where Whisper left most of them out. So the lists had to learn more: doubled beginnings ("can we can we meet"), broken off words ("I th I think"), a capital letter for what is now the first word. Tried on 125,000 sentences from books per language, the first version changed words in 157 English and 90 French ones: it joined "I looked at it. It was" and halved "again and again". Now it is 22 and 43, nearly all of them true repeats, printing errors or stammering.
- **The licence of the engine.** sherpa-onnx is under Apache 2.0, but up to 1.13 its packages contained eSpeak NG, which is under the GPL. 2.0 is without it; checked in the files for all three systems.
- **Reports.** Microsoft's own ONNX Runtime for Windows reports its use through Windows. The one in sherpa-onnx is built without that, and the build now stops if a file that does it gets in.
- **A damaged file ends the program,** without a word: the engine calls exit. So the files are checked before each loading. The same would happen if Windows' own, older ONNX Runtime was in the program first; then voice typing says that it doesn't start.
- **A press of the key was lost** when it came in the moment after the last phrase: the thread had said that it was off, but was still there. A busy computer showed it in a test.
- **672 MB don't always arrive in one go.** A broken download now goes on where it stopped.

**What isn't known.** Single words from people with an accent, and French spoken freely, are not measured. The times are from this project's test computer.

## 2026-12-27 · Arabic while it is still being said (1.6.0)

**Standard Arabic, with Nemotron 3.5.** NVIDIA's model may be used by everyone, also commercially (OpenMDW 1.1), and makes a third of Whisper's mistakes. It takes speech in steps of 0.56 s, each 0.12 s of work (0.16 s with the special instructions of newer processors hidden). So Yeddin gives it the phrase while it is still being said, and after the pause only 0.12 s are left to do. The text is the same as when it gets the phrase as a whole.

| Words wrong | Whisper small | Nemotron 3.5 |
|---|---|---|
| 40 sentences from FLEURS | 23.4% | **8.3%** |
| 24 sentences from an audiobook in classical Arabic (ClArTTS) | 25.5% | **9.5%** |
| Download | 264 MB | 682 MB |
| Memory while in use | 470 MB | 970 MB |

FLEURS is among the data that NVIDIA trained it with, so the second line counts more. In the whole app, the text is there 1.0 s after the last sound, and 1.3 s for the first phrase, while the model is still being loaded. The hand is followed as fast as before (10 ms a picture, 16 ms at most in 19 of 20). With that, whisper.cpp and the six packages it needs are out of the app.

**It doesn't translate Tunisian.** Speaking Tunisian and getting standard Arabic would be a translation, and none of these models does that: each writes the words that sound most like what it heard. In one recording of everyday Tunisian, Nemotron gets 92% of the words wrong, in a public collection 82%. A Whisper that somebody trained on Tunisian gets 52% and 27%, and what it writes can be read; but whose recordings it was trained with, and whether they may be used, isn't clear.

**Mistakes on the way, and what helped.**
- **Letters from India.** Once in 64 sentences it began in Hindi. As with Parakeet, the scores of all syllables with letters other than Arabic and Latin ones are lowered.
- **It wants half a second of quiet first.** Without it, 11.5% of the words were wrong instead of 9%.
- **Single words are its weak side too.** Of 40 words cut out of sentences (Spoken Words, one second each), 17 are right and 12 stay empty. Of the first 12 of them, it gets 5 and Whisper 2.
- **"آه".** It writes down every hesitation. In 1,702 written sentences this never appears, but in Egypt it also means "yes". So it goes only between two words.
- **On X11, letters came out wrong:** "الأيام" arrived as "القيام". A letter that the layout lacks is lent a key that nobody uses, and a usual keyboard has 19 of those, not the 60 I had thought. In a longer sentence, keys got another letter while the program was still reading the last one: 13 to 20 of 141 letters were wrong. Now two letters share a key, all are lent before the first is typed, and none is taken back within half a second. All 141 are right, and a sentence takes 0.03 s to type instead of 0.5 s. Two more mistakes showed up in the new test: with Caps Lock on, everything came in capitals, and after a change of the layout, letters were missing.
- **On Wayland,** what the desktop's layout lacks can't be typed at all, and nothing said so. Now the keyboard does.

**Does anything leave the computer?** Yeddin was run with every connection watched (`strace`), from the microphone to the text in another program. There was none to the internet. But the run from the source showed one to Google: only the packaged app had the silenced MediaPipe. Now both do, and GitHub watches the packaged app in the same way each time it is built.

**What isn't known.** How well it understands Arabic spoken freely in front of a laptop, and how it does with other accents.

## 2026-12-27 · The microphone that kept the first language, and a gigabyte that didn't come back (1.6.0)

Found by using it: with the Arabic keyboard and an open microphone, a change to English went on writing Arabic. **Show the keyboard** in the icon's menu did nothing. And how much memory voice typing takes had never been looked at in the whole app.

**The language** was fixed when the microphone opened. Now the change goes into the queue of sound itself, so what was said before the key is still written in the old language, and what comes after it in the new one. A model is loaded only when somebody speaks, because the globe goes through all three languages. Tried with the real models, the microphone open all the time: Arabic, English, French, Arabic, each written 0.6 to 0.9 s after its last word.

**The menu's line** only worked while the hand was in mouse mode, and even then the keyboard was gone after half a second: the click on the menu made Yeddin ask whether that was a text field. The test had called the line instead of clicking it, and so had never seen it. Now it clicks, by hand and by mouse. Qt's menus on Linux ignore a pointer that jumps, so the test's mouse has to travel.

**The memory** that only Yeddin uses, in MB. Linux is the test computer, the others are GitHub's, without a graphics card:

| | Windows | macOS | Linux |
|---|---|---|---|
| The window, camera off | 279 | 108 | 195 |
| With the hand tracker | 408 | 176 | 334 |
| Voice typing, English and French | 1368 | 1054 | 1435 |
| Voice typing, Arabic | 1193 | 430 to 639 | 1258 |
| After voice typing | 425 to 434 | 210 to 213 | 341 |

- **On Linux, 600 MB stayed with the program** (961 after voice typing): its C library keeps what a model has freed for later. One call gives it back. Windows and macOS do that by themselves. A test measures it on all three.
- **A model leaves the memory one minute after its last use,** not five, and there is never more than one. Coming back takes 2 to 3 s, during which the microphone already listens.
- **A smaller model was tried and left.** Canary 180M flash (NVIDIA, CC BY 4.0, 207 MB to download) takes half the memory, 520 to 605 MB. But it gets 8.7% of the English and 9.2% of the French words wrong, where Parakeet gets 4.9% and 6.9%, and it has to be told the language: told English while French is spoken, it translates.
- **Finding out the language by itself was tried and left,** since it needs both models at once: 1.6 GB, and a download that many would never use. In read sentences it was right after two seconds, in accented English in 4 of 9.

**The first try on a laptop** found what the tests hadn't:
- **During a download, the camera didn't start,** and Stop didn't stop it: 3 min 12 s, until Arabic had arrived. All downloads and the check of the hand model shared one lock, so that nobody who gives up and starts again meets the first attempt in the same file. Now each file has its own. A test downloads one file that never arrives while another is asked for.
- **Stop now works while Yeddin is getting ready.** It was only looked at once the camera ran.
- **The window was higher than the screen.** With its title bar it takes 750 lines, and a laptop with 768 has 720 above the taskbar. It now opens in the middle of the free space, and smaller if it has to. GitHub's screens are small too, so a test there looks at where the window really is.

**The other hand blocked the mouse hand.** Yeddin looked for one hand and stuck to it. With the other hand in the picture first, the one that moves the mouse wasn't found. The author's settings file hid this: it still said "two hands", from an early interface. Always looking for two takes twice the time. So a second tracker, looking for two, now steps in when the only hand found has been the wrong one for 0.4 s, and goes when the picture has been empty for 2 s. It takes 15 ms to start and 30 MB.

| 15 clips of 5 s from public videos (IPN Hand) | One hand | Always two | Now |
|---|---|---|---|
| Other hand first (the same hand, mirrored beside it): mouse hand found | 17 % | 80 % | 78 % |
| One hand alone: mouse hand found | 89 % | 89 % | 89 % |
| One hand alone: time a picture | 9 ms | 18 ms | 10 ms |

- **Why 0.4 s:** a lone hand is sometimes taken for the other one, in 2.7 % of the pictures and in half of 52 other clips. In 63 of 64 cases that was over sooner.
- **Why 2 s:** hands that are hard to see come and go. Giving up after one empty picture meant waiting again each time, and an empty picture costs the same either way.
- The setting is gone, so the author now sees what everyone sees.

## 2026-12-27 · Zoom with both hands (1.7.0)

Pinch with both hands and pull them apart, as two fingers do on a phone. The difficulty isn't the zoom but the click: the mouse hand's pinch clicks, and a click can't be taken back. So the rule had to be: nothing about one hand may change.

**Seeing the second hand without slowing down the first.** MediaPipe looking for two hands takes 18 ms a picture instead of 9. Now the mouse hand is painted over in a copy of every tenth picture, and a second tracker looks there. Once it has found a hand, it looks in every picture. The mouse hand's points stay the same to the last bit, which a test checks. The other hand was found in 97 to 99 % of the pictures it was in, 0.2 s after it came (median).

**When is it a zoom?** Both hands' fingertips have to touch, since about the same moment, and at least one of them has to be seen closing. The click only waits while the other hand is about to close, for 0.2 s at most.
- In the first version, 25 of 25 zooms began with a click. A click now also gives way when the zoom begins in the same picture.
- **How far apart may the two pinches begin?** Two strangers were put side by side (48 pairs, 34 minutes, IPN Hand), both gesturing all the time and neither zooming. It is the worst case, not daily use:

| Within | Accidental zooms a minute | Real zooms found |
|---|---|---|
| 0.7 s | 0.45 | 61 of 70 |
| 0.5 s (chosen) | 0.33 | 61 of 70 |
| 0.4 s | 0.27 | 60 of 70, and one click |

Of the 11 accidental ones at 0.5 s, one passed a whole notch of the wheel. In these pairs 20 of 237 clicks became part of a zoom, and 33 came later, by four pictures (median).

**Real zooms** were put together from public clips: one person's pinching hand and its mirror image, moving apart or together (IPN Hand). Where the fingers are seen to close, 61 of 70 zoomed (87 %), none the wrong way and none with a click. An ordinary click works in 58 of the same 70 (83 %). What fails is hands that sunlight has washed out, for both.

**With one hand, nothing changed.** 1.6.0 and this version were played the same hands:
- 55 public videos of 37 people, in both modes (153 minutes): every click, key and turn of the wheel is the same.
- The test recordings: 411 of 419 swipes found by both, and the same 18 that nobody asked for.
- The author's 131 pinches: 124 click in both, and one click comes without a touch.

What it costs is 7 to 10 % more processor time while one hand is there, and 22 MB. One picture in ten takes 18 to 20 ms instead of 11.

**On a Mac** there is no public way to zoom as the trackpad does. The event's private fields are known from open-source programs (Mac Mouse Fix). The first try arrived as a zoom by 0 %: the amount has to be written after the event has been made a gesture, or it is lost. A test on GitHub's Mac opens a window and adds up what it receives.

## 2026-12-27 · A resting arm, and a dark room (1.8.0)

One part of the camera's picture is the whole screen. It was set on 2026-12-05 from where one person's hand went at one desk, and it never moved.

**Strangers hold their hand lower.** 35 people pointed at a screen in public videos (IPN Hand, 23 minutes; they saw no cursor of Yeddin's). In 67% of the pictures their hand was outside that part, mostly below it. There the cursor was pulled back to the edge of the screen, and only 54% of the hand's movement reached it, against 79% inside. A first estimate said worse, that the cursor stands still in 24% of the movements. It came from a simplified cursor and was wrong: in the app itself it is 11 to 12%, before and after.

**Now a hand that stays outside for 0.15 s takes the part along,** as a finger pushes a sheet of paper. Inside, nothing moves. The part stops at 8% from the edges of the picture, or a corner of the screen would need a hand that the camera doesn't see.

**What it brings** was measured with the app itself and a simulated person who aims at targets all over the screen, sees the cursor 0.13 s late, trembles, and lets go with a fist to put the hand back when stuck. About 3,500 targets a line:

| | 1.7.0 | 1.8.0 |
|---|---|---|
| At a desk, hand held up: time to a target | 0.82 s | 0.82 s |
| In bed, hand kept low | 1.76 s | 1.06 s |
| In bed, the slowest tenth | 3.07 s | 1.62 s |
| At a desk, with short scrolls and fists in between | 0.96 s, 98% reached | 0.98 s, 98% reached |
| The same with very wide ones | 0.93 s, 92% reached | 0.96 s, 91% reached |

So wide scrolls cost 2 to 3%, because the hand comes back in another place and pushes. On real hands:
- The strangers: 70% of the movement outside reaches the cursor instead of 54%. All 14,957 clicks, keys and turns of the wheel are the same.
- The author's four screen recordings: every click is the same. In two the hand never left the part, and the cursor's path is the same too. In one it was outside in 42% of the pictures; there the cursor is at an edge of the screen in 3% of them instead of 19%.

**Tried and left out:**
- *Going on from where the hand is put down,* as a lifted mouse does. The part wanders off with every scroll and fist: 59 to 67 of 80 targets were reached instead of 76 to 79, and the hand ended up very high in the picture for up to 44% of the time.
- *Pushing at once.* One picture in which the tracker misplaces the hand moved the part for good.

**The dark room.** Public clips of 20 people were darkened as a camera would see them, with less light and its own noise:

| Mean brightness of the picture (0 to 255) | 114 | 44 | 32 | 23 | 17 |
|---|---|---|---|---|---|
| Pictures in which the hand is found | 90% | 76% | 64% | 47% | 16% |

Webcams also take fewer pictures in dim light, so that each gets more of it ([Microsoft](https://learn.microsoft.com/en-us/windows-hardware/drivers/stream/ksproperty-cameracontrol-auto-exposure-priority)), and at 15 a second fast gestures get lost. So Yeddin says **More light helps** when the picture stays below 35 for three seconds, or when the camera gives fewer than 18 pictures a second though it offers 24 or more and Yeddin is waiting for it. Of 50 people's rooms one is below 35, and it is a dark one.

**Not known yet:** how a real webcam in a real dark room behaves with this, and whether people in bed find the cursor as good as the simulation does.

## 2026-12-27 · Three languages, one of them from right to left (1.9.0)

About 210 texts in the window, the practice, the panel on the desktop, the keyboard, the icon's menu and the notifications. The English text in the code is the key, and each language is one file.

**Not with Qt's own way of translating.** Its translators are objects that Qt may ask from any of its threads, and one written in Python then waits for Python's lock. That kind of waiting has frozen the app before. Now a text is looked up by the main thread only.

**Sentences with a number in them** come finished from other layers ("Camera 2 could not be opened. …"). They are found by their shape, so those layers don't have to know that there are languages.

**Arabic:**
- **The typeface has no Arabic letters.** Those come from IBM Plex Sans Arabic, 240 KB for four weights. The small space that the interface puts between letters has to go, because Arabic ones touch.
- **A line takes its direction from its first letter,** which may be the Y of Yeddin. An invisible mark in front puts that right. The icon's menu and the notifications belong to the system and need a stronger one, and Qt draws a menu's texts in the direction of the whole program, whatever the menu says. So the program changes direction while the menu is open.
- **Not everything is mirrored.** Left stays left where the user chooses a hand, and the camera's picture, the player in the practice and the keys stay as they are. The window's buttons stay on the right, where Qt looks for the click.

**A Mac can have a language for one app alone** (System Settings, Language & Region). Qt's list of the user's languages leaves that out: with French set for Yeddin only, the window came up in English. Found by GitHub's Mac, which installs the app and sets it to French. The list comes from macOS itself now, and a test says when Qt no longer needs that.

**Found by looking at every screen, and by the tests written for it:** in Arabic, the practice's dots ran into its Skip button. And French needs up to 60 pixels more for a line of the gestures list, so the list is wider in French.

**Not known yet:** what people whose first language is Arabic or French think of the wording.

## 2026-12-27 · A friend's computer that froze (1.9.0)

A friend of the author tried Yeddin on Windows. When the download of the English and French speech model began, the computer froze or lost the internet, while a phone in the same place was fine. After a restart all was well. Was it Yeddin? There is no log of that moment, so the question became: what in Yeddin could do that?

**Not the download, as far as GitHub's computers can tell.**
- The real app on Windows Server 2025 downloaded the real model (671 MB) three times. Another program's clock was never more than 25 ms late meanwhile, and the desktop answered within 19 ms.
- On an artificial slow line, small pages of two websites were opened meanwhile. Curl, a common download program, slows them down just as much:

| Line | Nothing else | While Yeddin downloads | While curl downloads |
|---|---|---|---|
| 2 Mbit/s | 0.33 s | 0.71 s | 0.71 s |
| 10 Mbit/s | 0.29 s | 0.41 s | 0.42 s |
| 50 Mbit/s | 0.24 s | 0.27 s | 0.25 s |

- It is one plain connection, and Yeddin changes no setting of the network. What a Wi-Fi driver does under a long download can't be tried there.

**But the search for text fields could.** To bring its keyboard, Yeddin asked Windows' UI Automation each second what has the keyboard. From the first question on, Chromium keeps a second description of the whole page for that, and it goes on doing so when nobody asks any more. A page with 6,000 rows, the longest time that it stood still:

| | Not asked | Through UI Automation | For the text cursor |
|---|---|---|---|
| Chrome | 16 ms | 3.0 s, 2.8 s | 16 ms |
| Edge | 16 ms | 2.5 s, 2.3 s | 16 ms |

With 1,500 rows it was 0.3 s. When the page changed all the time, Chrome then showed 75 pictures in two seconds instead of 128, also 90 s after the last question. On a slower computer all of this takes longer. To somebody who watches a web page, that looks like a frozen computer or a lost connection, only on this computer. Whether it is what the friend saw, nobody can say.

**What changed.** Chrome, Edge and every other program made with Chromium (window class `Chrome_WidgetWin_…`) are now asked for their text cursor only (`infrastructure/win_caret.py`). It exists only where something can be written. Clicks on 15 kinds of things on a page, in Chrome, Edge, Electron and WebView2: it knew the text fields as UI Automation did, and the number fields too, which that had missed. An answer takes 2 to 15 ms.

**Only Chromium on Windows.** The same page with Yeddin asking and without, after the first click: Firefox on all three systems, and Safari and Chrome on a Mac, showed as many pictures either way, and the longest gap was 0.21 s with the questions and 0.22 s without. Chrome on Linux tells the service nothing, and isn't slowed. So nothing changed there.

**What it doesn't tell is how large the field is,** and so whether the click went into it or on a button beside it. That comes from the shape of the mouse, which is another one over text, and from whether the text cursor has moved. GitHub's computers have no mouse to be seen, so only the second is tested there.

**A full disk** was the other thing found. The download went on until the disk was full, and only then took its file away. Now 1 GB has to stay free, or it doesn't begin.

**The log, a day later.** The computer hadn't frozen, the friend then said: it had lost the internet, which had happened to it before without Yeddin. The log (1.7.0) agrees:

| Time | |
|---|---|
| 21:03:47 | The large file begins |
| about 21:04:12 | Nothing arrives any more, after 404 MB, so about 130 Mbit/s until then |
| 21:04:34 | The camera is turned off |
| 21:04:42 | Yeddin has waited 30 s and tries again |
| 21:04:44 | Windows can't look up names. The log ends |

So the pages that stood still in Chrome and Edge were a real fault, but not this one. Whether a fast download is what makes this computer lose its connection, the log can't say.

**Did Yeddin hang when it was quit?** The log would look the same: whatever hangs is ended after 10 s, and it ends 9.6 s after the camera. So this was tried on Linux, with 1.7.0 and with today's code: quitting while a download stands still, 24 times each, and once each while a name is looked up. It ended by itself every time. `test_a_download_that_stands_still_cannot_keep_it` now tries the first on all three systems.

**What the download does then** was right, played again with the same errors: after three more tries it says that there is no connection, keeps what has arrived, and the next download goes on from there.

**Now it waits.** But the user had to press the button again, and until then the number just stood still, for more than half a minute. Now a download that is under way goes on by itself when the internet is back, however long that takes, trying every 15 s at the latest. After 5 s without a byte the settings, the keyboard and the icon's menu say that it waits. Whoever begins a download without internet still hears so at once, and a server that refuses the file is asked three times, not for ever. Stop and quit work while it waits.

**Found in the pictures:** "62 %, no connection" beside the languages ran into the stop button, in French out of the panel. The note is one word now, and the test of all languages looks at a download too, so a note that is too long fails it.

## 2026-12-29 · Three people who flick with the finger (1.9.2)

Three people recorded themselves at home, on their own computers, with a small program that keeps only the points of the hand. Two of them had never used Yeddin. Waking it up worked for all three, three times out of three. Of their 171 quick flicks, Yeddin 1.9.1 understood 20. Their recordings were used for testing only: nothing of them is in the model.

**Why.** Everyone who had recorded swipes for the model moves the wrist or the arm. These three weren't told how, and flick with the finger alone while the palm hardly moves. The model took that for nothing. Two more things came on top:

- Whoever flicks in a row without ever resting has no place that the hand comes back to, and that place was all that told left from right. So the slow swing back counted as a swipe.
- One of the three doesn't flick at all, but swings the whole arm to and fro, and the way back is the faster one. In half of the pictures of that step no hand is found. No model can read that; only showing how to flick helps.

**What changed.**

- The model has been trained further, with 34,000 drawn flicks of the finger alone, on the hands of the 30 strangers it already knew (`tools/finger_flicks.py`). What looks close to them counts as much as the flicks do: the finger coming back, swinging out, going slowly.
- To the left and to the right, a stroke with less than 0.6 times the speed of the one the other way just before it isn't a swipe. Up and down had such a rule already.
- Up and down, the same movement again counts without the model, and each one kept that going for the next. In one stranger's video a single doubtful swipe became eight in a minute. Now it ends 30 seconds after the last one that the model saw.
- When the tracker lost the hand for one picture during a flick, the flick could count twice.

| | 1.9.1 | Now |
|---|---|---|
| Quick flicks understood, three new people | 20 of 171 | 39 of 171 |
| The same, the author's three recordings | 70 of 110 | 87 of 110 |
| Read as the opposite, all six | 15 | 14 |
| Counted without a flick in those steps, all six | 7 | 10 |
| While they only point, all six | 1 | 0 |
| Swipes made one at a time (419): found | 411 | 412 |
| Read as the opposite | 1 | 3 |
| Others that nobody asked for | 17 | 19 |
| Quick flicks in the two screen recordings, 79 | 62 | 62 |
| Swipes nobody made, 20 strangers, 44.6 minutes | 9 | 6 |

**What it costs.** In the recordings made one swipe at a time there are a few more swipes that nobody asked for. In the two that are opposite, the hand went down slowly and came back up faster. A rule for that helped twice and hurt twice, so it isn't there.

**It isn't solved.** Three in four quick flicks of the three people are still missed. Downwards, none of 47 was understood: these flicks are often only half a palm long, and the model gives most of them a chance under 0.1, so a lower bar wouldn't help. The author's recordings helped to find what to draw, and the three people's to choose among eleven trainings, so other new people may do a little worse than this table.

**Tried and dropped:** training from scratch with the drawings (17 swipes nobody made in 11 minutes of strangers; 1.9.1 has 2, this one 1), a stricter bar for the model, drawings without the waving arm (then real flicks down were lost), and counting strangers' other movements once instead of five times (13 instead of 1). The new networks alone understood more (59 of 171), but saw 14 swipes nobody made in the 44.6 minutes. So each weight goes only 80% of the way to them.

## 2026-12-30 · Left counted by itself after a swipe to the right (1.9.2)

**What was reported.** Swiping felt worse, and to the left it was too sensitive.

**Why.** While a hand points or moves freely, the older recordings hold 5 unasked swipes to the left, the same 5 in both versions, and no pattern in them; the six new files hold none. In all of the new ones, though, the hand comes back within 0.7 seconds (one flick of 136 stayed longer, 1.6 s). In use, people look at what the swipe did before they bring the hand back. So the same real flicks were played with a rest added where the hand is furthest: the last picture repeated for 2.5 seconds, trembling a little. Then nearly every way back counted as a swipe. After 2 seconds out there, the hand was taken to live there, so the way back began from home. For flicks to the left it was the same, to the right. Whoever swipes mostly to the right sees swipes to the left.

This was known since 2026-12-25 and left open, because "movement alone can't tell that from a hand that moved on and swipes on purpose". Its speed can, for most people: the author's ways back have about 0.6 times the speed of the flick before them, 48 of 52 less than 0.8.

**What changed.** After a swipe to the side, home stays where it was until the hand has come back, for up to 30 seconds. If the hand has rested out there, a stroke back counts only with 0.7 times the speed of the swipe that took it there. Then home is out there. So everyone is measured by their own last swipe, and nothing waits.

| Real flicks to the side, a rest of 2.5 s added at the far end | 1.9.1 | Before | Now |
|---|---|---|---|
| The author, 53 flicks: ways back that counted | 50 | 46 | 7 |
| Two of the three new people, 66 flicks: ways back that counted | 24 | 40 | 24 |
| Flicks that counted, of all 119 | 83 | 99 | 97 |
| A flick back on purpose from out there, 94: counted | | 79 | 68 |

On everything else (the six files as they are, the 419 swipes made one at a time, the screen recordings, the strangers) not one swipe changed.

**What it costs.** Someone who swipes one way, stays there for 2 seconds and then flicks back on purpose, slowly, is taken to be coming back: 11 of 94, four of them the author's.

**It isn't solved** for people who bring the hand back as fast as they flick. Neither speed, length nor the model tells the two apart there. And the rest is made up: no recording of someone just using Yeddin exists yet.

**Tried and dropped:** a pace learned for each side as up and down have it (it found more small flicks, but counted 17 to the left in the steps where the three people flick to the right, instead of 6), a line at 0.8 (in an earlier form: 18 flicks back on purpose lost instead of 11), and home staying without looking at the speed (it lost half of the new people's flicks to the right, because one wrong swipe left home on the wrong side).

## 2026-12-30 · The capsule vanished from the desktop (1.9.2)

**What was reported.** The capsule in the corner of the desktop was gone while the camera ran, perhaps after the computer had stood still for a moment. The log had no error. Stopping and starting the camera didn't bring it back.

**What was tried,** on GitHub's Windows Server 2025, with Yeddin's real windows and pictures of the real screen:

| What happened | The capsule before | Now |
|---|---|---|
| The graphics driver starts again, then the mode changes | an old picture that never changes | there |
| … and the camera stops and starts | not there | there |
| Another program's window that stays on top lies over it, then the mode changes or the camera starts again | stays covered | there |
| It loses "always on top", then the mode changes | behind the other windows | there, and on top again |
| The desktop is shown | there | there |
| Another resolution, the taskbar starts again, Yeddin doesn't answer for 14 seconds | there | not tried again |

**The graphics driver.** Windows starts it again when it hangs, and when it is updated. Since 6.9, Qt asks the graphics card when to draw next (`QDxgiVSyncService`). After the restart it waits for a card that is no longer there. It says so only in a warning that nobody sees ("Failed to find adapter"), and from then on each window draws one picture at most: 0 or 1 where there were 59. Yeddin's own window can stop in the same way. With `QT_D3D_NO_VBLANK_THREAD=1`, a timer says when to draw, as in older versions of Qt, and every window goes on. It is as smooth: 62 pictures against 59 while the capsule opens, 213 and 172 against 205 and 160 with both windows moving, on a computer without a graphics card.

**Other windows.** Of the windows that stay on top, the last one to come up is the highest. The keyboard already looked after itself, the capsule didn't. Now it comes up whenever it appears and with each new mode, and the keyboard comes up over it. It doesn't do so every second as the keyboard does: it takes no clicks, and it would lie over the menus of the taskbar, which open in the same corner.

**What isn't known:** which of the two it was on the author's computer. The coloured edges are drawn without the graphics card, so they stay when the driver was the reason. The log now says when the capsule comes and goes, and when the main screen changes.

**A test that said nothing.** The first run saw the capsule after every step. It had drawn on Qt's own invisible screen, as the other tests do. The test now fails unless the window that is meant to cover the capsule really does.

## 2026-12-30 · Voice typing with 32 MB a language (1.9.2)

**The idea.** Telegram published TinyASR in December: small speech models, and an engine for them in Rust that needs nothing else, both under Apache 2.0. The question was whether they can replace the two models of 672 and 682 MB, and whether they understand Tunisian.

**Measured in the whole app,** from the microphone's sound to the written text. In percent of the words that are wrong, except for the single words:

| | Before | TinyASR |
|---|---|---|
| English, 200 sentences (FLEURS) | **6.5%** | 8.5% |
| French, 200 sentences (FLEURS) | **6.3%** | 8.6% |
| Standard Arabic, 40 sentences (FLEURS) | 8.3% | **5.2%** |
| Classical Arabic, 24 sentences (ClArTTS) | 9.5% | **3.0%** |
| Tunisian, 40 sentences (AmenyKH) | 72% | **39%** |
| Tunisian mixed with French, 40 sentences (TunSwitch) | 82% | **54%** |
| 500 single English words (Speech Commands): right | 412 | **425** |
| 200 single French words cut out of sentences (Spoken Words): right | 38 | 40 |
| Download for one language | 672 or 682 MB | 31 to 33 MB |
| Memory while in use, on top of the hand tracker: Windows | 785 to 960 MB | 52 to 68 MB |
| 10 s of speech | 0.5 s on three cores | 0.2 s on two |

The Arabic figures of the old model are the earlier ones, for the model alone. The text is there 0.7 to 1.1 s after the last sound, much as before, because most of that is the pause that ends a phrase. The hand is followed as fast while somebody speaks.

**What it costs** is about two more wrong words in a hundred in English and French. The author decided for the small models all the same: more people will download 33 MB than 672, and more computers have the memory.

**Mistakes on the way, and what helped.**
- **"Stop" gave nothing.** The first version had been measured with sentences only, and there it was fine. Of 200 single words, 113 came out empty; the engine's makers note that the model "goes blank on some short sentences". A very quiet sentence stayed empty too. Half a second of silence before each phrase brings most of them back, and if nothing comes at all, the model hears the phrase twice in a row. Chosen on 200 words, tried on 300 others: 137 right with neither, 227 with the silence, 256 with both. On sentences the silence changes nothing beyond chance. None of 200 recordings of noise gets as far as the model.
- **The engine looks for speech by itself,** after Yeddin has done so already, and sometimes dropped a phrase. It can't run without a detector, so it gets one that always says yes.
- **"..."** The English model writes it where a sentence goes on after a pause. It is taken out, and if the next phrase begins with a small word, that loses its capital.
- **A microphone that is set very low** made most words wrong. Each phrase is brought to the same loudness first. At ordinary loudness that changes nothing.
- **Four packs know English.** `en-ru-uk` understood it best: 6.6% of the words wrong in the first 40 sentences against 8.4% (`en-es-it-pt`), 8.3% in the other 160 against 9.9% (`en-fa`) and 10.7% (`en-km`), all with the engine alone. Arabic is told to expect Tunisian (`ar-TN`), which was never worse with standard Arabic. Other dialects weren't measured.

**The engine is a library built from source.** There is no official one to download. `installer/speech_engine.py` builds it for all three systems on Linux, always the same to the last byte: the date in Windows' file and the random number in the Mac's are replaced. GitHub builds it again whenever it changes and compares, so that anybody can see that what lies in the repository is what the source gives. It has no code for the network. With it, sherpa-onnx and ONNX Runtime are out of the app.

**Tried and left:** the engine's way of writing while one is still speaking. It takes ten times the work, and in natural speech its text is final only after up to 20 s. A wider search (8 instead of 4) brought nothing.

**What isn't known:** English spoken with an accent, and French spoken freely. Both test sets are read sentences.

## 2026-12-30 · Asleep in the middle of a sentence (1.9.2)

**What went wrong.** In mouse mode, Yeddin sleeps when no hand has been in the picture for 2.5 s. Whoever dictates lowers the hand: after 2.5 s the keyboard went, and with it the microphone and the sentence being said. The author noticed it in use. No test had, because they all spoke to the keyboard without a hand to lower.

**A second way to the same loss.** A hand that comes to rest open and still, but in the picture, changes to swipe mode after 1.2 s, where there is no keyboard either.

**Now:** while the microphone is open or the last phrase is being written, neither counts. The end was there already: after 20 s without speech the microphone closes by itself, and then the usual 2.5 s begin. A hand that still rests open at that moment doesn't act until it has moved.

**Checked** with everything real but the hand and the voice: sentences 10 s apart, with no hand or with one resting open, were all written. Without the change, the same tests lose all of them.

## 2027-01-01 · From the sofa, and in front of an audience (1.10.0)

**Far away, the hand is too small.** The hand tracker first looks at the whole picture at 192x192. Two metres away, a hand is a few points there, and it is often missed.

**What helps** is to give the tracker a part of the picture, and a face tells which: it is easier to find than a hand, and its size says how far away somebody is. YuNet (230 KB) finds faces. Near the camera that costs at most 1.5 ms per picture on average, because it looks about three times a second while something moves, every 2 s otherwise, and never while a hand is in use. Within about 1.3 m, nothing is zoomed. While a hand is in use, its own size takes over (below, "The first trial").

**Measured** with the app's real code on videos of strangers (IPN Hand), 30 s each, **made to look far away**: smaller, in a wider room, with noise and JPEG. No real camera at 3 m has been tried here. The rules were set with 12 people, and the numbers are from 20 others. "First" is the version the author tried first. "Now" has what came out of that trial (below). After a first look at these 20, three things were still changed: how large the view around a hand is (chosen with the 12), how small a face may be in a wide picture, and when a pull begins to skip.

| 20 people | Without the zoom | First | Now |
|---|---|---|---|
| Hand followed at 2 m | 66% of the pictures | 95% | **96%** |
| 3 m | 16% | 92% | **93%** |
| 4 m | 5% | 83% | **87%** |
| The same clicks as up close (54), at 2 m | 33, and 9 others | 44, and 9 others | **45**, and 7 others |
| 3 m | 2, and 4 others | 42, and 18 others | **43**, and 11 others |
| 4 m | 0 | 37, and 19 others | **40**, and 19 others |
| Swipe mode: the same gestures as up close (44), at 3 m | 2, and 4 others | 30, and 17 others | 28, and 17 others |
| Woken by the same open hand as up close (15), at 3 m | 0, and 1 other | 9, and 2 others | 9, and 2 others |

**Up close nothing changed:** for all 32 people, in mouse mode, in swipe mode and asleep, every action and every step of the cursor was the same with the zoom as without it. **Far away it is good, not perfect:** at 3 m, 11 of 54 clicks were none up close, and at 4 m one person's hand was followed only 51% of the time. A scroll goes about half as far at 3 m as up close. Part of that is the simulation: a film made smaller keeps the hand much nearer to the camera than the face, which isn't so for somebody who really sits 3 m away. In these measurements the camera already gave its large pictures when the hand came up.

**What it costs the computer:** 11.1 ms of processor time per picture up close instead of 10.4, and 11.4 zoomed in with large pictures, on the development machine (measured with the first version). What the camera's driver needs for larger pictures is not in this.

**What else came out.**
- **Small pictures aren't enough.** At 3 m a hand is 20 pixels wide at 640x480, and the fingertips can't be told apart. So the camera gives 1280x720 once somebody is far away, and goes back if it is slow with them. Up close they do no harm: of 76 clicks of the 32 people, 71 came out the same with them, and 3 others; with small pictures and the same noise, 68 and 9.
- **Without a face** (under a blanket, from behind), searching parts of the picture in turn finds an open hand in 93% of photos from beyond 3.2 m (HaGRID), against 7% in the whole picture. In video it helped hardly at all: with the 12 people's faces covered, at 3 m the hand was there 16.7% of the time instead of 14.6%. It stays, because it does no harm.
- **Two people side by side:** the right one's hand is followed in 96% of the pictures, against 62% before. Up close, where nothing is zoomed, another person's hand can still take over.

**Tried and left: seeing in the dark.** Smoothing and brightening a dark picture finds the hand more often (simulated at a 32nd of the light: 66% of the time instead of 36%). But of 57 clicks made in the light, 24 came out instead of 16, and 12 that nobody made instead of 6; in swipe mode 9 of 27 actions instead of 8, and 14 that nobody made instead of 2. A hand that is found but badly seen does the wrong thing. Instead there is a lamp: if wanted, the screen's edge turns white. What it brings with a real camera hasn't been measured.

**Which window is a presentation?** LibreOffice's slide show was run for real, and a page named like Google Slides in Chrome. PowerPoint's window names are those that others have reported. Keynote, PowerPoint and the readers of PDF files haven't been tried. What isn't noticed is left to the setting "Slides".

**Skipping in a video** was a pinch held for 0.4 s and then pulled sideways slowly, one skip for each third of a palm. It was replaced the same day (below).

### The first trial on the author's PC, the same day
"It is not zooming by distance, but zooming when it can't detect a hand", skipping in a video "is not accurate enough", and then Yeddin stopped. All three were true.

**It stopped when the camera was asked for larger pictures.** The log shows an OpenCV error while the next picture was read, `_step >= minstep`. OpenCV's source for Windows cameras (`cap_msmf.cpp`, 5.1.0) says why: it writes down the new size before it asks for it. Windows refuses, because the camera is always busy with the next picture (Microsoft documents that `SetCurrentMediaType` fails then), and the small picture is read as a large one. So the size of a running camera can't be changed there at all. Now the camera is closed and opened again, which the same log shows to work, and a picture that can't be read is only one lost. The tests have a camera that behaves the same way.

**The zoom only looked for a distance while there was no hand.** Now the hand in use gives it, in every picture. The tracker knows the hand's points in the picture and in metres, and how the two fit together says how far away the hand is, however it is held. On 110 people near the camera it varies by 4.5% from one picture to the next; the palm's length, which halves when a hand only bends forward, by 8.7%. The view comes closer by at most 1.8 times a second, only as far as every picture of the last half second asks for, and around the hand: its place in the view stays the same, and so does the cursor. 3 of the 110 people would ever have been zoomed in on while they sat near, together for 0.02% of the time.

**Walking away, to 3 m, and back,** always with the hand up (the same 20 people):

| | Without the zoom | First | Now |
|---|---|---|---|
| Hand followed on the way there | 83% | 87% | **96%** |
| At 3 m | 31% | 84% | **94%** |
| On the way back | 57% | 84% | **93%** |
| The same clicks as up close (54) | 27, and 4 others | 39, and 11 others | **44**, and 12 others |

This is with a camera that was used from far away before and begins with large pictures. The first time, they come only when the hand is down for a second. Somebody who never lowers it on that first visit gets 41 of the 54 clicks, and 20 others, more than with the first version: fingertips are too small in small pictures. The camera could be opened again while the hand is in use, but then the cursor would stand still for three seconds.

**A face in a wide picture was made too small.** It was searched at 640x360. At 4 m, one person's face was found in none of 60 looks, and in 54 at 853x480, where a 640x480 picture always was.

**Skipping asked for too much care, and gave one skip for each pull.** The hand had to wait before the pull and then go slowly, or nothing happened. Now it works like the wheel of an old video recorder: pinch, pull to the side however fast, and as long as the pinch is held out there it skips, every half second, and up to five times a second farther out. In the middle it pauses, and on the other side it goes back. Fingers that only seem to open for less than 0.3 s don't end it.

What tells it from a flick to the next track is the end: a flick is let go while the hand flies, a pull stays. Tried on 58 pinches of strangers, whose hands were moved to the side by the computer and held there for 2.5 s: 615 of 696 such pulls skip, over and over, beginning 0.1 to 0.3 s after the pull ends (one that takes a second begins on the way). On the 20 pinches that the first version was tried on too, it skipped at all in 43 of 213 pulls, and now in 181. Flicks change the track as often as before (32 of 64). Nobody has been recorded doing it on purpose yet.

**A pull often went nowhere,** because nothing clicks while the hand flies: fingers that met just as the hand set off were a pinch only once it had stopped, and measured from there it hadn't moved. Now a pull counts from where the fingers met. Of 348 pulls that begin as the fingers meet, 308 skip instead of 256.

In the 248 minutes of 110 recordings in which nobody knew of it, it happens 23 times instead of 21, with 44 skips in all and 9 in a row at most. 3 of 57 flicks with a pinch are lost instead of 1; in one of them the hand did stay out there. Of the scrolling, 1.5% is lost, where a page was pulled more sideways than up or down. Play and pause, volume and mute are the same. Two rules were dropped on the way: one that let a pinch held for long skip at once took 10 more flicks, which begin slowly; and a page that was being scrolled first became a skip when the hand drifted aside.

### The second trial: a pinch that looks like a fist
The hand was often taken for a fist, above all when pinching and pulling to skip, and the author asked whether the camera was the reason. In the 33 seconds of the recording, the sound was muted six times, each time straight out of a pinch.

**It isn't the camera, it is the angle of the hand.** To the left the wrist bends, and the hand tracker draws the index finger curled in, although the picture shows it stretched out. To the right the pinch faces the camera and the index folds over the thumb: the pose model calls it a pinch and a fist by turns, several times a second, and is up to 99% sure of the fist. A recording of 26 December with the best light of all has the same mistake.

**A pinch lasts until the fingers open** (`application/lasting_pinch.py`). People don't seem to close a fist straight out of a pinch: of 8 fists that they were asked to make, 7 began without a picture of a pinch, and one with 0.13 s. So a "fist" that follows 0.3 s of pinching is still the pinch. It doesn't mute, a drag or a skip that is going on goes on, and nothing else begins with it.

| | Before | Now |
|---|---|---|
| The recording, replayed: muted | 2 times | never |
| Back, held to the left | 3.5 s | 14.9 s, until the hand leaves |
| Forward, held to the right | never | 5 s |
| 110 strangers (248 minutes), who weren't asked for a fist: muted | 173 times | 149 |
| Skips, in runs (single skips) | 23 (44) | 26 (70) |
| Previous track | 27 | 28 |
| Scrolled, in steps | 4792 | 4928 |
| The author's 179 labelled pinches | 148 click | the same 148 |

The strangers were played from start to end in swipe mode: 85 of the 110 recordings are the same in every action, and so are play and pause, the next track and the volume in all of them. In mouse mode, tried only around the moments where the rule does something, 395 clicks are left of 399. In the replay, the hand's points on the left were read back from the drawing in the recording and the pose from the status, because the tracker doesn't find the hand in the small picture there. So the replay isn't the day itself, on which it muted six times.

**What it costs.**
- The 3 new runs of skips are in 2 of the 110 recordings. Another 3 that had begun by mistake before now last longer, up to seven skips instead of one.
- A fist made straight out of a pinch, without opening the fingers, no longer mutes. Of recorded fists joined by the computer to an open or pointing hand, 212 still mute of 214, and of those shortly after a pinch, 976 of 998.
- A pinch that is bent like this from the start, before it was ever seen as one, can still be taken for a fist.

**Tried and left.** Taking every such "fist" for a full pinch gave the strangers 14 new runs of skips instead of 3: a hand that rests half closed drifts a little, and that is a pull. Now a pull made while the hand looks like a fist counts only from a whole palm's length. Counting every picture of a pointing hand as open fingers brings back 9 of the 998 fists, but ends the skip to the right after 0.2 s.
