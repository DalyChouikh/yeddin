# Yeddin — control your Windows PC with hand gestures

**Mohamed Ali CHOUIKH**
Status: milestones 1, 2 and 3 are done, 4, 6 and 7 partly (see section 6).

## 1. Goal

Yeddin uses a normal webcam to let anyone control their PC without touching it. It moves the mouse, clicks, scrolls reels, changes the volume, opens apps, switches windows, and runs the user's own custom gestures.
Everything runs locally. No video is stored or sent anywhere.

- **Input:** live webcam frames (RGB).
- **Output:** a gesture label per frame or sequence, turned into an operating-system action.

## 2. Features in version 1

### Activation and modes (avoids accidental triggers)
- **Wake gesture:** hold an open palm for 0.8 s to wake Yeddin into mouse mode.
- **Modes** (decided 2026-12-09): **mouse mode** and **swipe mode**. Moving the cursor quickly looks like a swipe (the swipe model found 2 swipes nobody made in 2.8 minutes of mouse use), so swipes only act in swipe mode. Holding an open palm **still** for 1.2 s switches between the two modes. The same palm, kept up 2 s longer, puts either mode to sleep (2026-12-25; until then a fist did). Mouse mode also sleeps when the hand is gone for 2.5 s; swipe mode doesn't (the hand rests between reels).
- Why the switch is longer and still: with a 0.8 s palm, the recordings switched mode by accident about 2 times a minute (DIFFICULTIES.md, 2026-12-09).
- **Global hotkey:** toggles Yeddin on and off at any time.
- **Status on screen** (2026-12-09): while the camera runs, a thin coloured edge around every screen shows the mode (green mouse, blue swipe, amber while a mode-changing pose is held, dim grey asleep), and a click-through capsule at the bottom right shows the mode and the last action; after a mode change it opens into that mode's gestures for 4 s. Both are there as long as the camera runs, whatever Yeddin's own window does (2026-12-24; until then the capsule stayed away while that window was in use, and could stay away after it was closed). It can be turned off in the settings.

### Mouse
| Gesture | Action |
|---|---|
| Index finger pointing, hand moving | Move the cursor (smoothed with the One-Euro filter). One part of the picture is the whole screen; a hand that stays outside takes that part along (2026-12-27) |
| Thumb + index pinch: the fingertips touch in the picture, on a hand that isn't flying (2026-12-27) | Left click |
| Thumb taps the middle finger (touches it and leaves it again within 1.5 s; 2026-12-26, until then a pinch) | Right click |
| Thumb + index pinch held, then move | Drag & drop |
| Double pinch | Double click |
| Both hands pinch within 0.5 s of each other, then move apart or together (both modes; 2026-12-27) | Zoom: Ctrl and the wheel, five notches when the distance doubles; on a Mac the trackpad's zoom |

### Scroll, reels, media and volume
| Gesture | Mode | Action |
|---|---|---|
| V sign (two fingers up), hand moving up/down | Mouse | Scroll, like a phone: hand up, page down |
| Index pinch, then pull | Swipe | Scroll with the hand; let go while moving and the page runs on; flick sideways: previous / next track |
| Index pinch pulled 0.35 palm lengths sideways and held there | Swipe, not for slides | Right arrow / left arrow key, again and again until it is let go: forward / back in a video (2027-01-01). Every 0.5 s, and up to every 0.2 s from 1.2 palm lengths on. Back in the middle it pauses. Let go while the hand flies, it is a flick |
| Quick index pinch, in one place, the fingertips touching in the picture | Swipe | Play / pause, 0.25 s later, in case it was the start of a swipe |
| Swipe up / swipe down, made pointing | Swipe | Next / previous video: 3 wheel notches. Of the two ways a finger goes for each, the faster one counts, as learned from the flicks before |
| Swipe left / right, made pointing | Swipe | Previous / next track |
| Thumb up / thumb down, held | Both | Volume up / down, repeating while held |
| Fist, held still for 0.8 s | Both | Mute, or the sound back. Not straight out of a pinch held for 0.3 s: until the fingers open, that is still the pinch (2027-01-01) |

**Swipe mode for slides** (a setting, 2026-12-25; since 2027-01-01 by itself during a presentation): every swipe turns one page with Page Down or Page Up. Right and left are next and previous, as on a keyboard; up and down follow natural scrolling. A quick pinch does nothing there, because people pinch the air while they talk.

Still to come: a dedicated gesture for the modes.

### Presentations (2027-01-01)
While the camera runs, Yeddin asks the system about the window in front, every 0.7 s: its program, its title, its kind, and whether it fills the screen. A slide show of PowerPoint, Keynote or LibreOffice, a full-screen reader with a document, or a full-screen page of Google Slides, Canva, Prezi or PowerPoint counts as a presentation. Then swipes turn slides, unless the setting says Videos. In mouse mode, 0.3 s of pointing darkens that screen except for a circle around the cursor; 0.7 s without pointing, and it is light again. Clicks go through. On Linux the spotlight needs a desktop that can show see-through windows.

### Far away, and in the dark (2027-01-01)
- **Automatic zoom** (a setting, on): while no hand is in use, from about 1.3 m, the tracker gets the part of the picture around the person's face. While one is, its size says in every picture how far away it is, and the view comes closer or goes back with it, around the hand, so that the cursor stays where it is. Two pinching hands hold the view still. Nearer, everything is as without it.
- **Larger pictures** (1280x720) from the camera come with the first moment without a hand (1 s, or 0.5 s asleep) while the view is at least 1.4 times closer, if the camera is fast enough with them. The camera is opened again for that. Once Yeddin was used like this for 3 s, the camera begins with them the next time.
- **One person is in control** while it is zoomed in: who woke Yeddin. Up close, the whole picture counts, with everybody's hands in it, as before.
- **Light in the dark** (a setting, off): when the camera sees too little, the edge of the screen turns white. A side steps back from the cursor. It goes out when the room gets bright, and after 30 s without a hand.

### Practice (2026-12-25)
On the first start from the window, and from the list of gestures at any time: one gesture after the other, answered by things inside the window (a cursor, a button, a page, a picture, a music player). A gesture with an opposite is followed by it: zoom in and out, next and previous track, more and less volume. It runs the real controller with the user's own settings, but nothing it does reaches the computer. The zoom needs both hands; who shows one for 20 s gets the gesture after it. Where a pose has to be held, a ring around the hand in the panel shows how far it has come. For the way to sleep it is one ring over the 3 s, though the mode changes on it.

### Keyboard on the screen (2026-12-26)
A click by hand into a text field brings it, in mouse mode only; a click on anything else takes it away. It never takes the focus. English (QWERTY), French (AZERTY) and Arabic, a page of signs, digits always there. A key acts for the place where the fingers met. A held letter offers its relatives, a held Backspace goes on. Opened from the icon's menu, it stays in every mode until it is closed or the camera is turned off.

**Voice typing** (2026-12-27): the microphone key opens the microphone, and pinching it again closes it, as does the keyboard when it goes, or 20 s without speech. A phrase is written after a pause of 0.7 s, without filler sounds and repeated words; its text is worked out during the pause. Each keyboard listens to its own language, the Arabic one also to Tunisian. While the microphone is open, a hand that is lowered or rests open does nothing, so Yeddin neither goes to sleep nor changes the mode (1.9.2). Words that can also mean something ("like", "genre") stay. When the keyboard's language changes, so does the one that is listened to; one that isn't downloaded is passed over, and the keyboard says so. Everything runs on the computer. The speech models are packs, one for each language, that the user downloads and removes, from the microphone key or the settings. At most one is in memory, and a minute after its last use none.

**Languages** (2026-12-27): everything shown is in English, French or Arabic: the system's language, or the one chosen in the settings, at once and without a restart. In Arabic the layout is mirrored. Not mirrored: the picture of the camera, the choice of the left or right hand, the things inside the practice, the keys of the keyboard, and the window's own buttons. The log stays English.

Whether a text field was clicked is asked of the system's accessibility service, on a thread of its own: UI Automation on Windows, the Accessibility API on a Mac, AT-SPI on Linux. On Windows, Chrome, Edge and all other programs made with Chromium are asked for their text cursor only, because UI Automation slows them down. Programs that don't take part need the icon's menu.

### App launcher and windows
| Gesture | Action |
|---|---|
| Launcher gesture | Shows an on-screen menu of favourite apps; point and pinch to open one |
| Swipe left / right (window mode) | Switch window (Alt+Tab) |
| Swipe down with open palm | Show desktop (Win+D) |
| Custom | Minimize, maximize, screenshot (Win+Shift+S) |

### Custom gestures and profiles
- **Record your own gesture** in the settings window: about 30 s of examples. A small model retrains on the PC in seconds, and the gesture can be mapped to any action (key combo, app, mouse action).
- **Per-app profiles:** the active profile follows the window in front. For example, the browser uses media gestures, and other apps use the mouse.
- Every mapping, sensitivity and timing can be edited in the settings window.

## 3. How it works

```
webcam ─► MediaPipe Hand Landmarker ─► 21 points × (x,y,z) per hand
          (pre-trained, Google)          │
                                         ├─► normalise (wrist = origin, scale by palm size, mirror left hand)
                                         │
                       ┌─────────────────┴──────────────────┐
                       ▼                                    ▼
        STATIC model (ours, Keras)            DYNAMIC model (ours, Keras)
        one frame: 63 values                  last 30 frames: 30 × 63
        → "pinch", "fist", "open palm"…       → "swipe up", "swipe left"…
                       └──────────────┬─────────────────────┘
                                      ▼
                  gesture state machine (wake/sleep, hold times, cooldowns, profiles)
                                      ▼
                  action layer (Windows SendInput: mouse, keys, scroll; volume; launch app)
```

- **Our models**, trained with TensorFlow/Keras and the categorical cross-entropy loss:
  - **Static:** 63 → Dense 128 → Dense 64 → softmax K, on normalised landmarks.
  - **Dynamic:** (30, 63) → Conv1D/GRU → softmax M.
- **Continuous controls** (cursor position, scroll speed) are computed geometrically from the landmarks, not classified.
- **Whether thumb and index touch** is seen in the camera's picture by a third small network, because the landmarks can't tell (2026-12-27).

## 4. Data and training

- **Our own recordings:** a recorder tool saves landmarks only (no images), labelled per gesture, from two people under several lighting conditions.
- **Public data:** none. HaGRID was considered for the static gestures and left out; its second version allows only non-commercial research.
- **Training:** extracting landmarks from dataset images and training run on **Kaggle or Colab** in a notebook kept in the repo. The laptop only runs inference.

## 5. Libraries (checked 2026-12-05: latest release, OSV database and pip-audit show no known vulnerabilities)

| Purpose | Library | Version | Released |
|---|---|---|---|
| Hand landmarks | mediapipe | 1.3.0 | 2026-12-03 ✅ tested on this laptop: up to ~31 fps in video mode |
| Camera / images | opencv (pulled in by mediapipe) | 5.1.0.95 | 2026-11-17 |
| Numbers | numpy | 2.5.5 | 2026-11-15 |
| Microphone | miniaudio | 1.73 | – |
| Speech to text | TinyASR (Telegram), its engine built from source (`installer/speech_engine.py`) | commit c2e03f2 | 2026-12-29 |
| Models | tensorflow / keras | 2.22 / 3.15.1 | already used in TP4 |
| UI (Qt Quick) | PySide6-Essentials | 6.12.1 | 2026-12-01 |
| Mouse / keyboard / hotkey | none: Windows `SendInput` and `RegisterHotKey` through `ctypes` (standard library) | – | ✅ checked on this laptop |
| Volume (absolute level) | pycaw (+ comtypes 1.5.0) | 20260927 | 2026-09-26 |
| Brightness (optional) | screen-brightness-control | 0.27.2 | 2026-06-01 |
| Windows .exe | pyinstaller | 6.22.3 | 2026-09-12 |

**Rejected:**
- pyautogui: last release 2023-05-24.
- pystray: last release 2023-09-17. PySide6 provides a tray icon anyway.
- pynput: maintained, but not needed. The two Windows calls we use are direct, so one dependency less.

## 6. Milestones

1. ✅ **Core loop:** camera → landmarks → live skeleton preview, with FPS measured on the real webcam.
2. ✅ **Mouse mode:** cursor, clicks, drag. Wake gesture and hotkey.
3. ✅ **Data recorder** ✅ (`tools/record_gestures.py`, format in DATASET.md), **dataset builder** ✅ (`tools/build_dataset.py`), **training notebook** ✅ (`notebooks/train_gestures.ipynb`), **NumPy model runner** ✅ (`yeddin/infrastructure/gesture_model.py`), **live recognition** ✅ (`yeddin/application/gesture_recognition.py`) and **evaluation on unseen recordings** ✅ (`tools/evaluate_models.py`). Round 15's models beat the rules on unseen recordings and are in the app since 2026-12-09, shipped in the package and checked by SHA-256 (`yeddin/models`, `infrastructure/bundled_models.py`).
4. ⏳ **Scroll, reels, media, volume:** mouse and swipe modes, V-sign scroll, swipe scroll and tracks, thumbs volume, play/pause and mute ✅ (`application/gesture_control.py`). A dedicated gesture for the modes is to come.
5. **App launcher and window actions.**
6. ⏳ **Settings UI:** interface in Qt Quick ✅ (2026-12-23); mappings, per-app profiles and recording your own gesture to come.
7. **Evaluation:** target 95% on recordings never trained on (each pose, swipes found, swipes detected that were real; see DATASET.md), accuracy and confusion matrix per gesture, latency, false triggers per minute. Then the `.exe` ✅, README ✅ and slides.

## 7. Known risks (to measure, not assumed)

- Accidental triggers. Mitigated by the wake gesture, hold times and cooldowns, and measured as false triggers per minute.
- Cursor jitter from landmark noise. Mitigated by the One-Euro filter.
- Poor lighting and backlight. Will be tested and reported in the results.
- Some apps run as administrator. Windows blocks input sent from a normal app to elevated windows (UIPI), so this needs testing.
- Brightness control works only on displays that support it. It needs testing on our screens.
