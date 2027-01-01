# Privacy

Yeddin uses your camera to see your hand. It collects nothing about you and sends nothing about you.

- **The camera's picture** is read in memory, only while the camera is on, to find your hand. It is thrown away right after. No picture and no video is ever saved or sent.
- **Your face.** To come closer when you are far away, Yeddin looks for where a face is in the picture. It doesn't know whose it is, and keeps nothing of it. Switching off **Automatic zoom** in the settings ends this.
- **Looking for a new version.** Once a day, Yeddin asks GitHub for the number of its newest version. If it gets no answer, it tries again an hour later. The question holds nothing about you or your computer, not even which version you have. GitHub sees the internet address it comes from, as every website does. **Check for updates** in the settings switches it off. The version from the Microsoft Store never asks, because the Store updates it.
- **Voice typing.** The microphone is open only while you dictate: after you pinch the microphone key, until you pinch it again, the keyboard closes, or you have said nothing for 20 seconds. Your voice becomes text on your computer. Neither the sound nor the text is saved or sent, and neither is in the log. For each language it needs a speech model, one file from the website Hugging Face, which then sees your internet address. Yeddin downloads it only if you say so, on the keyboard or in the settings. There you can also remove it.
- **Nothing else uses the internet.** Yeddin has no account, no advertising and no statistics. Before every release, GitHub runs the Linux version with each of its connections watched, while it looks for a hand and uses its speech models. A single one to the internet stops the release.
- **Before version 1.1.1**, when Yeddin was still called Gestura, this wasn't quite true. Google's MediaPipe, the library that finds the hand, told Google each time the camera had been used: its version, the system, for how long, how many pictures, and how fast. No picture and no hand position was in it, but Google sees the internet address that such a message comes from. Please update. For those who run Yeddin from its source code, it went on until 27 December 2026.
- **Send feedback**, in the settings, opens a page on GitHub in your browser, with Yeddin's version and the name of your system already written there. Nothing is sent unless you send it.
- **What it saves on your computer:** your settings, and a log with technical messages, such as which camera was opened and which errors came up. The log holds no pictures and stays with you, unless you decide to send it to me with a report.
- **What it controls:** the mouse, a few keys, the volume and what you write with its keyboard, only while control is on. It doesn't read what you type, and of what is on your screen only what the next two points say.
- **Presentations.** While the camera is on, Yeddin asks the system which program's window is in front, what its title is, and whether it fills the screen, to notice a slide show. Neither the program nor the title is kept, sent or written into the log. It doesn't ask when **Swipe mode** is on Videos or Slides and **Spotlight** is off.
- **The keyboard on the screen.** When your hand clicks, Yeddin asks the system whether that was a text field and where it is, never what is in it. What you type on Yeddin's keyboard goes straight to the program you are in. It isn't kept, and it isn't in the log. **Keyboard on the screen** in the settings switches this off.
- **Nothing is shared or sold.** Yeddin has nothing to share.

You can turn the camera off at any time with the stop button, or by quitting Yeddin. Removing the version from the Microsoft Store removes its settings and log too, unless another version was on that computer before. The other versions leave them in a folder you can delete: `%LOCALAPPDATA%\Yeddin` on Windows, `~/Library/Application Support/Yeddin` on a Mac, `~/.local/share/Yeddin` on Linux.

Questions? [Ask me on GitHub](https://github.com/DalyChouikh/yeddin/issues).

Mohamed Ali CHOUIKH, 1 January 2027
