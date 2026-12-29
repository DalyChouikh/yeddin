"""The recorder: a small program of its own, for people who lend Yeddin their hands.

It asks for a few gestures and writes the points of the hand into one file, which its user sends or deletes. It uses
the hand tracking of Yeddin (the package ``yeddin``), so what is in the file is what Yeddin would have seen. It moves no
mouse, presses no key and sends nothing. See docs/RECORDER.md.
"""

__version__ = "1.1.1"
NAME = "Yeddin recorder"
MAKER = "Mohamed Ali Chouikh"  # who gets the file, as its user is told
#: The page in the browser that takes the file. Everybody who reads this can open it, so it must not show what others
#: have sent. Without one, the user is asked to send the file.
UPLOAD = "https://docs.google.com/forms/d/e/1FAIpQLSd9SqIUeExspdAgZPwWpOKKCpwKamngei33u6BwEJOnoJFj9g/viewform"
