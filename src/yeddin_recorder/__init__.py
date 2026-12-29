"""The recorder: a small program of its own, for people who lend Yeddin their hands.

It asks for a few gestures and writes the points of the hand into one file, which its user sends or deletes. It uses
the hand tracking of Yeddin (the package ``yeddin``), so what is in the file is what Yeddin would have seen. It moves no
mouse, presses no key and sends nothing. See docs/RECORDER.md.
"""

__version__ = "1.0.0"
NAME = "Yeddin recorder"
MAKER = "Mohamed Ali Chouikh"  # who gets the file, as its user is told
