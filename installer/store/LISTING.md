# The Microsoft Store page

What to enter in Partner Center for a submission. Fields not named here stay as they are. The pictures aren't in the repository, because of their size: PNG, 2080×1440, the same views as in `docs/images`.

## Before the first submission

1. Open the free account: <https://storedeveloper.microsoft.com>, *Individual developer*, with a personal Microsoft account. It asks for an identity document and a selfie.
2. In Partner Center: *Apps and games*, *New product*, *MSIX or PWA app*. Reserve the name **Yeddin**.
3. The values under *Product management*, *Product identity* are in [identity.json](identity.json). None of them is secret.
4. Push. The run under *Actions*, *Checks* then has a file **Microsoft-Store** at the bottom. Unpack it; the `.msix` inside is what the Store takes. It is unsigned, because the Store signs it.

## Pricing and availability

- Markets: all. Price: free. No trial.
- Discoverability, the first time: *available but not discoverable*, *direct link only*. Install it from that link, try it with a real webcam, then change this to discoverable.

## Properties

- Category: Utilities & tools
- Does it access, collect or transmit personal information? **Yes** (it uses the camera). Privacy policy: `https://github.com/DalyChouikh/yeddin/blob/main/docs/PRIVACY.md`
- Website: `https://github.com/DalyChouikh/yeddin`
- Support: `https://github.com/DalyChouikh/yeddin/issues`
- Product declarations: untick what isn't so. It depends on no drivers or services by others, and it hasn't been tested against the accessibility guidelines.
- System requirements: Webcam, minimum. Memory, 4 GB minimum.

## Age ratings

Kind of app: utility. Every question about violence, sex, drugs, gambling, bought items, contact with others and shared location: **no**.

## Submission options

Why it needs `runFullTrust`:

> Yeddin is a desktop (Win32) app that moves the mouse pointer, clicks, scrolls, types with its own on-screen keyboard and presses media and page keys in other apps, following the user's hand in front of the webcam. It uses SendInput, RegisterHotKey and UI Automation (to see that a text field was clicked) for this, which need a full-trust process. It doesn't run as administrator, installs no driver or service, and changes no system settings except the volume, on the user's gesture.

Notes for certification (the one connection is true of this package only: the one from GitHub also looks for new versions):

> A webcam is required. No account is needed, and there is nothing to buy.
> 1. Start Yeddin and press Start. Allow the camera if Windows asks. The first time, a short practice opens in the window; the X at its top right ends it.
> 2. Sit about 60 cm from the webcam with light on your hand. Hold up an open hand, fingers spread, for about a second. A green light appears along the edge of the screen: Yeddin is awake.
> 3. Point with your index finger and move your whole hand: the pointer follows. Pinch thumb and index finger to click.
> 4. Hold a closed fist still for about a second: the sound is muted, or comes back. Keep an open hand up for about three seconds, and Yeddin goes to sleep. Ctrl+Alt+G switches control off and on at any time.
> 5. In mouse mode, pinch while pointing at a text field: a keyboard appears, and pinching its keys types. It can also be shown from the menu of Yeddin's icon beside the clock. Its microphone key types what is said; the first time, it asks before it downloads the speech model (672 MB for English and French, 682 MB for Arabic).
> 6. Closing the window hides Yeddin beside the clock. Right-click its icon there and choose Quit to end it. Settings, Close button, Quit makes the window's close button end it.
> The app makes one network connection, and only if the user asks for voice typing and presses Download: to huggingface.co, for the speech model. It is data, checked against its SHA-256 before use, in a folder of the app's own data. The app starts no other programs. Settings, Send feedback, opens a page on GitHub in the default browser. The certification kit's optional test "Blocked executables" names Python's and Qt's standard libraries, which could start one, and chance letters in the model files.

## Store listing, English (United States)

**Short description**

> Control your computer with your hand. Point to move the cursor, pinch to click, flick to turn a slide or change the song. All it needs is a webcam, and nothing leaves your computer.

**Description**

> Control your computer with your hand. All it needs is a webcam. Yeddin (يدين) is Tunisian for hands.
>
> One cold evening I wanted to use my computer without taking my hands out from under the blanket. In VR you move your hand and the cursor follows. Yeddin does that with the webcam you already have.
>
> WHAT YOUR HAND CAN DO
> Point: the cursor follows.
> Pinch with the index finger: click. Twice for a double click, hold on to drag.
> Tap the middle finger with your thumb: right click.
> V sign, up or down: scroll.
> Pinch with both hands and pull them apart: zoom in. Together: zoom out.
> Click into a text field: a keyboard appears, in English, French or Arabic. Pinch its keys to type.
> Thumb up or down: volume.
> Open hand, held: change to swipe mode. There, flick up or down for the next video, flick left or right to change the track, and pinch quickly to pause. For a presentation, a setting makes every flick turn a slide.
> Fist, held: mute.
> Open hand, kept up: Yeddin sleeps, so you can talk with your hands.
>
> WHO IT IS FOR
> Presenters and teachers, who turn slides from anywhere in the room. Anyone with wet, dirty or busy hands: a recipe while you knead, a manual while you repair. Musicians, who turn the page of a score. The sofa and the bed.
>
> PRIVATE
> The camera's picture is read in memory and thrown away. Nothing is recorded or uploaded, there is no account, and your voice never leaves your computer either. The app uses the internet for one thing: if you want to type by voice, it downloads the speech model once, after asking you.
>
> GOOD TO KNOW
> Rest your arm wherever you like: the cursor adapts to where your hand is.
> It works best with light on your hand and your whole hand in the picture.
> The cursor suits buttons and links better than pixel-precise drawing.
> It can't control apps that run as administrator.
> Free for everyone, at home and at work.

**Product features**

- Move the cursor, click, right-click, drag and scroll with one hand
- Zoom with two
- Type on a keyboard that appears for text fields, in English, French and Arabic
- Or speak: it writes what you say, and your voice never leaves your computer
- Turn slides, change the track, and go to the next video with a flick
- Play, pause, volume and mute
- A one-minute practice for the gestures
- Works with the webcam you already have
- Runs on your computer only: no account, no upload, no recording
- Ctrl+Alt+G switches it off and on from any app

**Search terms**: hand gestures, gesture control, webcam mouse, hand tracking, presentation remote, touchless, air mouse

**Screenshots**, in this order, with their captions:

1. `1-start.png`: Press Start, and open your hand to begin
2. `2-point-to-move.png`: Point, and the cursor follows
3. `3-scroll-and-the-list-of-gestures.png`: Every gesture is one click away
4. `4-thumb-for-volume.png`: Thumb up for more volume
5. `5-settings.png`: Set it up for your hand and your room

**Store logos**: `poster-720x1080.png` as the 2:3 poster art, `square-1080x1080.png` as the 1:1 box art.

**Trailer**: leave it out. It shows a music player that looks like Spotify's, which a reviewer may take for the use of somebody else's brand.

- Copyright: © 2026 Mohamed Ali CHOUIKH
- Additional license terms: `https://github.com/DalyChouikh/yeddin/blob/main/LICENSE.md`
- Developed by: Mohamed Ali CHOUIKH
