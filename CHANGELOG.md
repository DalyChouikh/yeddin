# Changelog

What changed in each version, for the people who use Yeddin. The section of a version becomes its release page.

## 1.10.0

**Use it from the sofa.** The farther away you are, the closer Yeddin comes, also while you use it. Up close, nothing changes. It is **Automatic zoom** in the settings. If you had set the zoom by hand, yours stays until you switch this on.

- **The first time you are far away,** lower your hand for a second. The camera pauses for about three seconds, then gives sharper pictures, and starts with them from then on.
- **Other people's hands** rarely take over while it is closer, because it looks at you.
- **Slides by themselves.** Yeddin notices when a presentation fills the screen, and a flick turns one slide. Afterwards, flicks are for videos again. If yours isn't noticed, choose **Slides** in the settings.
- **Spotlight.** During a presentation, point in mouse mode, and the screen goes darker except around your finger.
- **Forward and back in a video.** In swipe mode, pinch, pull it to one side, and hold it there. The video goes on, or back, until you let go, and faster the farther out you pull.
- **A pinch stays a pinch** when you turn it to the camera or bend your wrist. It was often taken for a fist, which muted the sound and ended a drag.
- **Light in the dark.** If you switch it on in the settings, the edge of the screen turns white when the camera sees too little, and lights your hand.

## 1.9.2

**Voice typing is 20 times smaller.** It now uses TinyASR, the open speech model that Telegram published in December. Each language is a download of 31 to 33 MB instead of 672 or 682, and needs under 100 MB of memory while you speak, instead of about 1 GB.

- **Lower your hand while you speak.** Yeddin fell asleep after 2.5 seconds without a hand, the keyboard went, and what you were saying was lost. Now it stays until you close the microphone, or say nothing for 20 seconds.
- **Arabic is much better.** In Tunisian, about half of the words are right now, instead of one in four.
- **English and French get a little worse:** in sentences read aloud, 8 to 9 of 100 words are wrong instead of 6 to 7. Single words are as good as before.
- **Your old speech models go by themselves** and free up to 1.4 GB. Pinch the microphone, or open the settings, to download the new ones.

**Flicks of the finger count more often.** Yeddin knew swipes of the wrist and the arm, and missed most flicks of the finger alone. From people it had never seen, it now understands twice as many. It still misses many, above all downwards: a flick of the wrist works best.

- **Coming back doesn't count:** a hand that comes back slowly after "next" no longer goes to the previous one, also when it rested there for a while.
- **One mistake stays one.** A swipe that nobody made could be followed by more, for up to a minute.
- **Downloads go on by themselves** when the internet comes back, and say so while they wait.
- **The status in the corner stays.** On Windows, it could vanish until Yeddin was started again: when the graphics driver had hung for a moment, or under another program's window.
- **A tooltip** no longer stays when you close the settings.

## 1.9.1

**The practice shows how long to hold.** To put Yeddin to sleep, hold an open hand for 3 seconds. A ring around the hand fills up to the end, also while the mode changes on the way, and if you lower your hand too early, it says so.

## 1.9.0

**In your language.** Yeddin now speaks French and Arabic too: the window, the practice, the keyboard, the messages and the menu. It takes your computer's language by itself. To choose another, open the settings: it is the first line.

- **In Arabic, everything runs from right to left.**
- **Browsers stay fast.** On Windows, a large page in Chrome or Edge could stand still for seconds because Yeddin looked for text fields, and stay slower afterwards. That is over, also for the many programs built like them.
- **The keyboard comes for more fields:** in those programs also for numbers, and in an editor wherever you click.
- **The practice shows both ways:** zoom in and out, next and previous, louder and quieter.
- **A download needs room.** Voice typing isn't downloaded onto a disk that it would fill, and Yeddin says how much has to be free.
- **Clearer messages** when a camera stops or a download fails.

## 1.8.0

**Rest your arm.** The cursor now adapts to where your hand is: elbow on the desk or the armrest, or lying in bed. Until now your hand had to be held up in one place to reach the whole screen, and further down the cursor stuck to the edge.

- **At your usual place nothing changes.**
- **More light helps:** Yeddin says so, once, when the room is too dark for the camera.

## 1.7.0

**Zoom with both hands.** Pinch with both, and pull them apart to zoom in, or bring them together to zoom out. It works in both modes, in every program that zooms with Ctrl and the mouse wheel: browsers, maps, documents, pictures. On a Mac it is the trackpad's zoom.

- **Pinch with both hands at about the same time.** A hand that holds a cup or a pen doesn't zoom, and the other one goes on clicking.
- **Your clicks don't get slower.** One only waits, for a fifth of a second at most, while a second hand in the picture is about to pinch too.
- **Try it in the practice:** press **Practice** in the list of gestures.

The rows of the gestures list no longer touch when two light up, in the window and in the corner of the screen.

## 1.6.0

**A keyboard for your hand.** Click into a text field with your hand, and a keyboard appears. Pinch its keys to type into whatever program you are in.

- **English, French and Arabic.** The globe goes from one to the next, and Yeddin remembers your choice. Your computer's own languages come first.
- **Hold a letter** for its relatives: e for é, è, ê and ë. Hold Backspace to go on deleting. Shift twice keeps capitals on.
- **It stays out of the way:** at the bottom of the screen, or at the top if you clicked down there. Hold its upper edge to move it. It closes when you click something else, or with its ×.
- **Some programs don't say when a text field was clicked.** For those, choose **Show the keyboard** from the icon beside the clock. It then stays until you hide it, and your mouse can press its keys too.
- To switch it off, use **Keyboard on the screen** in the settings.

**Or speak.** Pinch the keyboard's microphone, talk, and Yeddin writes it, in the keyboard's language.

- **Without the "um"s:** hesitations and words said twice are left out.
- **About a second after you stop,** the sentence is there.
- **Arabic is standard Arabic.** Tunisian and other dialects come out mostly wrong.
- **The globe changes what you speak too,** also while the microphone is open.
- **Your voice stays on your computer.** It becomes text there, and nothing is saved or sent.
- **Download only the languages you speak:** 672 MB for English and French, 682 MB for Arabic, once. The microphone asks you first, or get them in the settings, where you can also remove them. The menu beside the clock and the settings button show how far a download is, and a notification tells you when it is done.
- **It needs about 1 GB of memory while you speak,** and gives it back a minute after you stop.
- The microphone is open only while its key is lit. It closes when you pinch the key again, when the keyboard goes, or after 20 seconds without a word.

**Yeddin now looks at your fingertips.** Until now it measured how far apart two points on your hand were, and that can't tell touching fingers from nearly touching ones. A small network now sees it in the camera's picture. In two recordings with 131 pinches, 124 click instead of 62, and 1 click comes without a touch instead of 11. The same goes for play and pause.

- With both hands in the picture, the one that moves the mouse is found, whichever came first.
- On a small laptop screen, the window opens above the taskbar instead of reaching under it.
- Yeddin started from its source no longer lets Google's MediaPipe report that it was used. The installed versions haven't since 1.1.1.
- When GitHub gives no answer about the newest version, Yeddin asks again after an hour instead of the next day. That can happen where many people share one internet address, as in an office.

## 1.5.0

**Yeddin tells you when there is a new version.** A notification leads to the download, once for each version and never while the camera is on. After that, a green dot on the settings button reminds you, and the link is at the bottom of the settings. Yeddin downloads nothing by itself.

**To look yourself,** right-click the icon beside the clock and choose **Check for updates**.

- **For this, Yeddin now uses the internet.** Once a day it asks GitHub for the number of the newest version. Nothing about you, your camera or your computer is in the question; GitHub sees the internet address it comes from, as every website does. To switch it off, use **Check for updates** in the settings.
- **This is the last version you have to hear about yourself.** Older ones can't tell you about new ones.

## 1.4.0

- **Far fewer clicks you didn't make.** Pointing with the thumb near your other fingers, or moving your hand fast, hardly ever clicks now. On 20 people Yeddin had never seen, who only point, false clicks fell from about 20 a minute to one in six minutes. Pinch once your hand has slowed down.
- **Pinching with your palm to the camera clicks.** Until now that worked mostly from the side. Quick pinches in a row each count, and the click comes sooner. The same goes for play and pause in swipe mode.
- **The right click is a tap:** touch your middle finger with your thumb and let go.
- **"Next" and "previous" both work, without a wait.** To flick up, a finger first swings down, and Yeddin took the swing for the flick. Now it learns within a few flicks which of the two you mean, and counts it while your finger is still moving. When you change from one to the other, the first flick can still be missed.
- **A pinch counts only when the fingertips meet.** A finger that points down over the thumb no longer holds the page or shows as a pinch.
- **A finger that has just flicked down** is no longer taken for a fist, which mutes.
- **Flicks to the side** no longer count the wrong way when the hand swings back first.
- **Moving a pointing hand about is rarely taken for a flick.** On the same 20 people, false flicks fell from about five a minute to one every six minutes. Yeddin now also learned from the hands of 30 other people.
- **Bringing your hand back too far after a flick** is less often taken for a flick the other way.
- **A thumb that brushes the index after a quick move** no longer plays or pauses.
- **Fixed:** a hand that left the picture during a click and came back no longer clicks again by itself.

## 1.3.1

- **Flicks count when your wrist is below the picture,** as it often is in front of a laptop. Until now many of them were ignored.
- **Bringing your hand back after a flick** is less often taken for a flick the other way.
- **Pointing no longer plays or pauses by accident.** Thumb and index finger must really touch, and Yeddin waits a quarter of a second to see that you aren't starting a flick.
- **More flicks count.** One that began with the thumb against the index finger used to be lost.

## 1.3.0

**The fist now mutes.** To put Yeddin to sleep, keep your open hand up: after about a second it changes the mode, and two seconds later it sleeps.

- **A one-minute practice.** The first time you press Start, Yeddin goes through the gestures with you, inside its window. The list of gestures has a button to do it again.
- **Play and pause.** In swipe mode, pinch once, quickly.
- **Mute.** Hold a fist still for a second, in either mode. The same brings the sound back.
- **Videos or slides.** Under Swipe mode in the settings, say what your flicks are for. *Videos* is chosen: up or down goes to the next or previous one, sideways changes the track. **If you present, choose *Slides***: every flick then turns one slide, also sideways. This takes the place of the setting "Flick up or down".
- **Every setting explains itself** when the mouse rests on it.
- **Send feedback**, at the bottom of the settings, opens a page in your browser where you can write to me.
- **Easier on the battery.** While no hand is in view, Yeddin looks for one a third as often.
- **Fixed:** every change of mode left a little work behind that never ended, so Yeddin slowly got heavier the longer it ran.
- **Free at work too.** Everyone may use Yeddin, companies included. Selling it, or building it into something that is sold, still needs [my permission](https://github.com/DalyChouikh/yeddin#licence).

## 1.2.1

- **The capsule at the bottom right stays as long as the camera is on.** Until now it made way for Yeddin's own window, and could stay away after that window was closed. It also shows when control is paused.
- **Windows.** The window's title and buttons are sharp, and the buttons no longer miss a very short click.

## 1.2.0

**Gestura is now called Yeddin**, which is Tunisian for *hands* (يدين). Another app already has the old name in the Microsoft Store. Nothing else has changed, and your settings come along.

- **Windows.** The setup puts Yeddin in Gestura's place. If you use the zip, quit Gestura and delete its folder.
- **Ubuntu, Debian, Mint.** The `.deb` takes the place of the old package.
- **Arch, Fedora and other Linux systems.** Quit Gestura and delete its folder.
- **macOS.** Quit Gestura and move it from Applications to the Bin. As after every update, macOS asks for the camera and for Accessibility again.

## 1.1.1

**Nothing is sent to anyone any more.** MediaPipe, the library by Google that finds the hand, told Google each time the camera had been used: its version, the system, for how long, how many pictures, and how fast. No picture, no hand position and no name was ever in it. That still broke what I promise here, and every version before this one does it, so please update. In 1.1.1 MediaPipe has no address to report to, and every new version is checked for that before it is published.

- **A licence.** Gestura is free for every [noncommercial use](https://github.com/DalyChouikh/yeddin#licence).

## 1.1.0

Gestura now runs on Linux and on Macs too. If you have 1.0.0 or 1.0.1, please update: closed with the X, they keep the camera on.

- **Closing the window now really ends Gestura, if you want it to.** Until now the process stayed after a click on the X, and so did the camera if it was on. The setup ends any 1.0.0 or 1.0.1 left behind that way.
- **Or it keeps running beside the clock.** By default the X hides the window and Gestura stays reachable by its icon at the bottom right (the menu bar on a Mac): click it to open the window, right-click it to turn the camera off or to quit. Choose what the X does in the settings, under Close button. Windows 11 puts new icons behind the small arrow; drag it out to keep it in view.
- **The title and the window's buttons** can be read when Windows is set to light colours.
- **A rare crash** when the camera was turned off, or couldn't be turned on, is fixed.
- **Starting Gestura twice** shows the one that already runs.
- **Linux.** The `.deb` for Ubuntu, Debian and Mint; the `.tar.gz` for Arch, Fedora and everything else. [How to install it](https://github.com/DalyChouikh/yeddin#linux-and-macos). The shortcut Ctrl+Alt+G works on X11 only.
- **macOS.** For Macs with an Apple chip and macOS 15 or newer. The app isn't signed with a paid certificate: after the first try to open it, go to System Settings, Privacy & Security, and choose **Open Anyway**. It then asks for the camera, and for Accessibility, which lets it move the mouse. It asks again after an update, because macOS takes each version for a new app.

**Something goes wrong?** [Tell me](https://github.com/DalyChouikh/yeddin/issues) which system you have, and add the file `gestura.log`. It holds no pictures, and lies in

- Windows: `%LOCALAPPDATA%\Gestura\logs`
- macOS: `~/Library/Application Support/Gestura/logs`
- Linux: `~/.local/share/Gestura/logs`

## 1.0.1

The setup and the app's details in Windows now show the publisher correctly: Mohamed Ali CHOUIKH. The app itself works exactly like 1.0.0, and the setup replaces it in place.

First time here? See [what your hand can do](https://github.com/DalyChouikh/yeddin#what-your-hand-can-do).

## 1.0.0

The first version to download.

- **Mouse.** Point to move, pinch to click, keep the pinch to drag, pinch the middle finger to right-click, move a V sign to scroll. The cursor glides at 144 steps a second, slows down for small targets and holds still while you click.
- **Swipe mode.** Pinch and pull to scroll, let go to let the page run on, flick up or down for the next or the previous slide or page, flick sideways to change track.
- **Volume** with a thumb up or down, in both modes.
- **From across the room.** A digital zoom of up to 4× for a hand far from the camera.
- **On the desktop.** A thin edge around the screens shows the mode, and a small capsule names what your hand just did.
- **Private.** Everything runs on your computer: no account, no upload, no recording.
