<p align="center">
  <img src="src/yeddin/ui/assets/icon.png" width="112" alt="">
</p>
<h1 align="center">Yeddin</h1>
<p align="center">Control your computer with your hand. All it needs is a webcam.</p>
<p align="center">
  <a href="https://apps.microsoft.com/detail/9PJ6KGBGJ5QS"><b>Microsoft Store</b></a>
  &nbsp;·&nbsp; <a href="https://github.com/DalyChouikh/yeddin/releases/latest">Download for Windows</a>
  &nbsp;·&nbsp; <a href="#linux-and-macos">Linux and macOS</a>
  &nbsp;·&nbsp; <a href="#your-first-minute">Your first minute</a>
  &nbsp;·&nbsp; <a href="#how-well-it-works">How well it works</a>
</p>

![A glass hand points, pinches, scrolls and turns a slide, and the screen beside it follows](docs/images/demo.gif)

One cold evening I wanted to use my computer without taking my hands out from under the blanket. In VR you move your hand and the cursor follows. Yeddin does that with the webcam you already have.

*Yeddin* (يدين) is Tunisian for *hands*. Up to version 1.1.1 the app was called Gestura.

<p align="center">
  <a href="https://youtu.be/NmZJOB8DdZM"><img src="docs/images/trailer.jpg" alt="The trailer: somebody wrapped in a yellow quilt, one hand out"></a>
  <br><a href="https://youtu.be/NmZJOB8DdZM"><b>Watch the trailer</b></a> (53 seconds, with sound)
</p>

## What your hand can do

| | Your hand | In mouse mode | In swipe mode |
|:-:|---|---|---|
| <img src="docs/images/hands/point.png" width="56" alt=""> | **Point** | Moves the cursor | **Flick** up or down: next, previous video<br>**Flick** left or right: changes the track |
| <img src="docs/images/hands/pinch_index.png" width="56" alt=""> | **Pinch** with the index finger | Clicks. Twice for a double click, hold on to drag | Quickly: plays or pauses<br>And pull: scrolls. Throw the page to keep it rolling<br>Pull sideways and hold it there: forward and back in a video |
| <img src="docs/images/hands/pinch_both.png" width="56" alt=""> | **Pinch** with both hands | Pull them apart or bring them together: zooms | The same |
| <img src="docs/images/hands/pinch_middle.png" width="56" alt=""> | **Tap** the middle finger with the thumb | Right-clicks |  |
| <img src="docs/images/hands/two_fingers.png" width="56" alt=""> | **V sign**, up or down | Scrolls |  |
| <img src="docs/images/hands/thumbs_up.png" width="56" alt=""> | **Thumb** up or down | Volume | Volume |
| <img src="docs/images/hands/open_palm.png" width="56" alt=""> | **Open hand**, held | Changes to swipe mode<br>Kept up: sleeps, so you can talk with your hands | Changes to mouse mode<br>Kept up: sleeps |
| <img src="docs/images/hands/fist.png" width="56" alt=""> | **Fist**, held | Mutes, or brings the sound back | The same |

Yeddin starts asleep. Holding up an open hand wakes it.

**Presenting?** Yeddin notices a slide show that fills the screen, and every flick turns one slide. Point in mouse mode, and the screen goes darker except around your finger. It knows PowerPoint, LibreOffice, Google Slides and others. If yours isn't noticed, or to read a score, choose **Slides** under Swipe mode in the settings.

## Who it is for

- **Presenters and teachers.** Turn slides from anywhere in the room, with nothing to hold.
- **People for whom a mouse is hard to hold.** Moving the arm and pinching replaces gripping and pressing. It takes one hand that can point and pinch. I haven't yet tested it with people who have a disability, so if you try it, [tell me](https://github.com/DalyChouikh/yeddin/issues) what got in the way.
- **Busy, wet or dirty hands.** A recipe while you knead, a manual while you repair, a protocol while you work in the lab.
- **The sofa and the bed.** The computer plays a film over there, and you are over here.
- **Musicians.** Turn the page of a score with a flick, without reaching for a key.
- **Screens nobody should have to touch.** Exhibitions, waiting rooms, shop windows.

## Your first minute

1. Get Yeddin from the [Microsoft Store](https://apps.microsoft.com/detail/9PJ6KGBGJ5QS), or [download](https://github.com/DalyChouikh/yeddin/releases/latest) the setup and run it. It needs Windows 10 or 11 and no administrator rights. There is also a zip that runs without installing.
2. Press **Start**. A short practice goes through the gestures, inside Yeddin's window. Until it is over, nothing else moves.
3. Hold up an **open hand** until the ring closes. A green light runs along the edge of your screen: now it's for real.
4. **Point**, and move your whole hand.

To practise again, press **Practice** in the list of gestures. Yeddin speaks English, French and Arabic, and takes your computer's language by itself; the first line of the settings changes it.

The setup isn't signed with a paid certificate, so Windows may say *Windows protected your PC*. Choose **More info**, then **Run anyway**. The Store's Yeddin starts without that. To check first that the file was built by this repository, run `gh attestation verify Yeddin-1.10.0-setup.exe --repo DalyChouikh/yeddin`.

**Ctrl+Alt+G** switches control off and on from any app. **Closing the window** leaves Yeddin running beside the clock: click its icon to open it, right-click it to quit. If you'd rather have the X quit, choose that in the settings, under Close button.

**To type,** click into a text field with your hand. A keyboard appears, in English, French or Arabic: pinch its keys, and hold a letter for its accents. Or pinch the microphone and speak: Yeddin writes it without the "um"s, you can lower your hand meanwhile, and your voice never leaves the computer. You choose which languages to download for that, there or in the settings. Some programs don't say when a text field was clicked; for those, right-click Yeddin's icon beside the clock and choose **Show the keyboard**.

**When a new version is out,** Yeddin tells you. You can also right-click its icon beside the clock and choose **Check for updates**. Run the new setup without removing anything: it takes the old version's place, and your settings stay.

**It works best** with light on your hand rather than behind it, and your whole hand in the picture. When you sit far from the camera, Yeddin comes closer by itself. In a dark room, **Light in the dark** in the settings lights your hand with the edge of the screen. Rest your arm wherever you like, the cursor adapts to where your hand is. If it still gets tired, lower **Reach**, and smaller movements will cross the screen.

| ![The start screen: a hand of glass over the ridges of a palm print](docs/images/start.jpg) | ![The practice: two fingers move up, and a page inside the window scrolls](docs/images/practice.jpg) |
|---|---|

## Linux and macOS

Both are new in 1.1.0. If something doesn't work, [tell me](https://github.com/DalyChouikh/yeddin/issues). The files are on the [release page](https://github.com/DalyChouikh/yeddin/releases/latest).

**Macs with an Apple chip, macOS 15 or newer.** Open the `.dmg` and drag Yeddin into Applications. The app isn't signed with a paid certificate, so macOS refuses to open it at first: go to System Settings, **Privacy & Security**, scroll down and choose **Open Anyway**. When you press Start, macOS asks for the camera, then for **Accessibility**, which is what lets an app move the mouse. To update, quit Yeddin, drag the new one into Applications and choose **Replace**; macOS then asks for both again.

**Ubuntu, Debian, Mint.** Install the `.deb` with a double click, or with `sudo apt install ./Yeddin-*.deb`. A newer one takes its place the same way.

**Arch, Fedora and other Linux systems (x64).** Unpack the `.tar.gz` and start `Yeddin` in it. To update, quit Yeddin and delete its folder before you unpack the new one. On Arch, first make sure that the libraries it uses are there:

```bash
sudo pacman -S --needed mesa libglvnd libxtst libxrandr libxi libxrender wayland xorg-xwayland fontconfig freetype2 dbus glib2
```

On a Wayland desktop, Yeddin asks for an administrator's password once, so that it may move the mouse. If no question appears, as on Hyprland or Sway without a polkit agent, run these two and restart the computer:

```bash
echo 'KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"' | sudo tee /etc/udev/rules.d/70-yeddin.rules
```

```bash
echo uinput | sudo tee /etc/modules-load.d/yeddin.conf
```

On Linux, Ctrl+Alt+G works on X11 only, and where the desktop has no place for the icon (GNOME without its AppIndicator extension), closing the window quits.

## Private by design

The camera's picture is read in memory and thrown away. Nothing is recorded, nothing is uploaded, and there is no account. Once a day, Yeddin asks GitHub for the number of its newest version, without saying anything about you; **Check for updates** in the settings switches that off. If you want to type by voice, it downloads the speech model once, after asking you; your voice stays on your computer. It uses the internet for nothing else: **Send feedback** only opens a page in your browser. Until 1.1.0, Google's MediaPipe inside it reported to Google that it had been used, without any picture; since 1.1.1 it can't. More in the [privacy page](docs/PRIVACY.md).

## How well it works

| | Result | Measured on |
|---|---|---|
| Hand shapes named correctly | 96.3%; the weakest, a relaxed hand, 90.9% | Recordings the models never trained on |
| Swipes found, made one at a time | 98.3% of 419 | The same |
| Swipes counted that were really meant | 94.9% | The same |
| Quick flicks in a row, up or down, found at once | 62 of 79 | Two screen recordings of one person |
| Quick flicks of people nobody had shown how | 39 of 171 | Three people, at home |
| Swipes counted while only pointing | About one every seven minutes | 20 people of [IPN Hand](https://gibranbenitez.github.io/IPN_Hand/) the models never saw |
| Pinches that clicked | 124 of 131, and 1 click without a touch | Two screen recordings of one person |
| Clicks while only pointing | 11 in 21 minutes; in 3 of them the fingertips did meet | 10 people of IPN Hand |
| Spoken words written wrong | 5% in English, 7% in French, 8% in standard Arabic | 40 sentences each, read aloud, from [FLEURS](https://huggingface.co/datasets/google/fleurs) |
| Time to find the hand in a picture | 11 ms, at 30 pictures a second | A 4-core laptop without a graphics card |

The recorded swipes come from only two people, and helped to choose the swipe rule and the model. The pinches helped to set how sure Yeddin must be before it clicks. The first flick after you change direction is the one most often missed. Other hands, cameras and rooms may do worse, and flicks of the finger alone still do: a flick of the wrist works best.

**What it can't do yet:** control apps that run as administrator (Windows forbids it), work without light, or tell a deliberate open hand from one that happens to rest in view. The cursor suits buttons and links better than pixel-precise drawing.

## How it works

The webcam's picture goes to Google's [MediaPipe](https://ai.google.dev/edge/mediapipe/solutions/vision/hand_landmarker), which finds 21 points on the hand. Two small neural networks read those points: one names the hand's shape, one recognises swipes. I trained them on recordings made for this project, on the hands of 30 other people, from the public dataset IPN Hand, and on flicks drawn with those hands. A third one looks at the picture itself, only at the tips of your thumb and index finger, to see whether they touch. It learned that from a 3-D hand, where the gap is known exactly. Ordinary geometry and filters turn them into a steady cursor and clicks that land where you aimed.

Every decision came from a measurement, including the ones that failed: read the [project log](docs/DIFFICULTIES.md), the [specification](docs/SPEC.md), how the [dataset](docs/DATASET.md) was made, or how to [run and change the code](docs/DEVELOPMENT.md).

## Licence

Using Yeddin is free for everyone, at home and at work. You may also read the code, change it and pass it on for any noncommercial use.

To sell Yeddin, or to put it or its code into something people pay for, [ask me first](https://github.com/DalyChouikh/yeddin/issues). The [licence](LICENSE.md) says all this in full, and it covers every version so far. If you send me a change to the code, you agree that I may also offer it under other terms.

## Made by

Mohamed Ali CHOUIKH. Built on [MediaPipe](https://github.com/google-ai-edge/mediapipe), [Qt for Python](https://doc.qt.io/qtforpython-6/), [OpenCV](https://opencv.org/), [NumPy](https://numpy.org/) and the [Inter](https://rsms.me/inter/) typeface. The hands in the pictures of the app are MediaPipe's sample photos. The 3-D hand is from [WebXR Input Profiles](https://github.com/immersive-web/webxr-input-profiles) (MIT licence).
