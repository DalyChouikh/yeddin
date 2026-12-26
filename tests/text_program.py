"""A program with a text field, for keyboard_desktop.py: python text_program.py REPORT. It writes into REPORT, as JSON,
what is in the field, whether it has the keyboard, and where its parts are on the screen. Return in the field gives the
keyboard to the button."""

import json
import sys
from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QLineEdit, QPushButton, QWidget

app = QApplication(sys.argv[:1])
window = QWidget()
window.setWindowTitle("Text")
window.setGeometry(60, 60, 420, 200)
field, fixed, button = QLineEdit(window), QLineEdit("fixed", window), QPushButton("Button", window)
fixed.setReadOnly(True)
field.returnPressed.connect(button.setFocus)
for part, y in ((field, 20), (fixed, 70), (button, 120)):
    part.setGeometry(20, y, 380, 36)
window.show()
window.raise_()
window.activateWindow()
button.setFocus()
report = Path(sys.argv[1])


def tell():
    places = {name: part.mapToGlobal(part.rect().center()).toTuple() for name, part in PARTS.items()}
    new = report.with_suffix(".new")
    new.write_text(
        json.dumps({"text": field.text(), "keyboard": field.hasFocus() and window.isActiveWindow(), **places})
    )
    new.replace(report)


PARTS = {"field": field, "fixed": fixed, "button": button}
timer = QTimer(interval=50)
timer.timeout.connect(tell)
timer.start()
app.exec()
