# The recorder

A small Windows program, separate from Yeddin, for people who lend it their hands. They open one file, follow the screen
for about four minutes, and send back the one file it leaves on their desktop. It installs nothing.

**What is in that file:** the 21 points of each hand in every picture, the answers to two questions (which hand, and
whether they have used Yeddin before), when each step began and ended, and the names and sizes of the camera, the
picture and the system. No picture and no sound. The recorder has no code that sends anything, moves the mouse or
presses a key.

**What it asks for:** an open hand three times, pointing at a moving dot, and flicks up, down, left and right, in another
order for each person. Then, only if they like, ten minutes of whatever they usually do at the computer, and two minutes
lying down.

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

## Building

```bash
python installer/recorder.py
```

GitHub does it on every change (`.github/workflows/recorder.yml`), and tries the file the way people open it.
