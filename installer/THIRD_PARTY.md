# What Yeddin is built on

Yeddin itself is free to use for everyone, and under the PolyForm Noncommercial License 1.0.0 for everything else (`Yeddin.md`). These parts keep their own licences:

| Part | Used for | Licence |
|---|---|---|
| [MediaPipe](https://github.com/google-ai-edge/mediapipe) and its Hand Landmarker model, Google | Finding the hand's 21 points | Apache 2.0 |
| [OpenCV](https://opencv.org) | Reading the camera, running YuNet | Apache 2.0 |
| [YuNet](https://huggingface.co/opencv/face_detection_yunet), Shiqi Yu and others | Finding where a face is, for the automatic zoom | MIT; `hand/yunet.txt` |
| [Qt 6 / PySide6](https://doc.qt.io/qtforpython-6/), The Qt Company | The interface | LGPL 3.0 |
| [IPN Hand](https://gibranbenitez.github.io/IPN_Hand/), Gibran Benitez-Garcia and others | Hand points of 30 people, changed and used to train both gesture models. Pictures from its videos, changed, are the backgrounds that the model for touching fingertips learned from. Some of both are in the models' files, to check them | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| [generic-hand](https://github.com/immersive-web/webxr-input-profiles) of the WebXR Input Profiles, Amazon | The 3-D hand in the pictures that the model for touching fingertips learned from. Some of them are in the model's file | MIT; `hand/generic-hand.txt` |
| [TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), Telegram: [its engine](https://github.com/dkaraush/tinyasr) | Writing what is said | Apache 2.0; `voice-typing/tinyasr.txt` |
| TinyASR's speech models, Telegram, trained on [YODAS v3](https://huggingface.co/datasets/espnet/yodas3) ([CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)) | The same. Their files aren't part of the app: Yeddin downloads them when you ask for it | Apache 2.0 |
| [Rust](https://www.rust-lang.org)'s standard library, The Rust Project | Is inside TinyASR's engine | Apache 2.0 or MIT |
| [MinGW-w64](https://www.mingw-w64.org)'s runtime, its developers (Windows only) | Is inside TinyASR's engine | Zope Public License 2.1 and others; `voice-typing/mingw-w64.txt` |
| [Silero VAD](https://github.com/snakers4/silero-vad), Silero Team | Telling speech from other sounds; the file is changed to another format | MIT |
| [miniaudio](https://miniaud.io), David Reid, through [pyminiaudio](https://github.com/irmen/pyminiaudio), Irmen de Jong | Reading the microphone | MIT-0, MIT |
| [NumPy](https://numpy.org) | Running the gesture models | BSD 3-Clause |
| cffi, pycparser | Needed by pyminiaudio | MIT-0, BSD |
| [sounddevice](https://github.com/spatialaudio/python-sounddevice), Matthias Geier, with [PortAudio](https://www.portaudio.com), Ross Bencina and Phil Burk, and certifi (unchanged) | Come with MediaPipe | MIT, MIT, MPL 2.0 |
| [Inter](https://rsms.me/inter/), Rasmus Andersson | The typeface (a subset) | SIL Open Font License 1.1 |
| [IBM Plex Sans Arabic](https://github.com/IBM/plex), IBM | The typeface for Arabic (its Arabic letters, under another name) | SIL Open Font License 1.1 |
| [Python](https://www.python.org) | Everything | PSF License |

MediaPipe's library (`_internal/mediapipe/tasks/c`) is changed in one place: the address it would send usage reports to
leads nowhere.

Qt comes as separate, unmodified libraries in the app's folder (`_internal/PySide6`), which can be replaced by another
build of the same version, as the LGPL asks. Its source is at <https://download.qt.io/official_releases/qt/>.
