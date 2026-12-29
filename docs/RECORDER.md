# The recorder

A small Windows program, separate from Yeddin, for people who lend it their hands. They open one file, follow the screen
for about four minutes, and send back the one file it leaves on their desktop. It installs nothing.

**What is in that file:** the 21 points of each hand in every picture, the answers to two questions (which hand, and
whether they have used Yeddin before), when each step began and ended, and the names and sizes of the camera, the
picture and the system. No picture and no sound. The recorder has no code that sends anything, moves the mouse or
presses a key.

**How the file gets to its reader:** the user sends it, or puts it on the page that the last screen opens in the browser.
Its address is `UPLOAD` in `src/yeddin_recorder/__init__.py`, now a Google Form: who uploads there signs in with Google,
which tells the form's owner their name, and nobody else sees the file. Without an address, the screen only asks to send
the file. The address is public, like this repository, so the page must not show anybody what others have sent.

**What it asks for:** an open hand three times, pointing at a moving dot, and flicks up, down, left and right, in another
order for each person. Then, only if they like, ten minutes of whatever they usually do at the computer, and two minutes
lying down.

After each step it asks whether to do it again. The new attempt takes the place of the old one, and `attempts` in the
notes says how many there were. Lying down, with the computer out of reach, it goes on by itself after six seconds.

It never shows whether Yeddin understood a gesture, because people would change what they do. It only checks what a
helper beside them would: whether the hand is in the picture, whether it is the right one, and whether there is enough
light. Whoever holds up a hand that Yeddin doesn't see can say so and go on; that is written down too.

## Reading the files

```bash
python tools/read_recorder.py FOLDER
```

It plays every file through the Yeddin it is run with, and says per person and in total how often it woke, how many of
the flicks it understood, and what it did when nothing was asked of it. To compare two versions, run it with each.

Keep the files off GitHub: they belong to the people who made them.

## What is decided with them

Written down before the first file came. New people and those who had used Yeddin before are counted apart, and the
maker's own file is in neither, because the models were trained on that hand.

| Idea | Comes in if, for the new people | Stays out if |
|---|---|---|
| Wake only with an upright hand | it wakes less often by itself in the ten minutes | one person's hand wakes it less often than before, sitting or lying |
| Understand the first swipe of a new hand | more people have their first flicks understood | one person has fewer flicks understood, or more happens that nobody asked for |
| A second look while asleep | more open hands wake it | it wakes more often by itself in the ten minutes |

No difference means it stays out. Eight to ten people show what goes wrong, not how often: even if it works for all ten,
it could still fail for up to 31 % of everybody. Whoever's flicks teach the models later can't judge them any more.

## Building

```bash
python installer/recorder.py
```

GitHub does it on every change (`.github/workflows/recorder.yml`), and tries the file the way people open it.
