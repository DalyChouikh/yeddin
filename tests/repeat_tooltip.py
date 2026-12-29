"""Only for finding a rare failure: the tooltip's test again and again, and what the window looks like when it fails."""

import gc
import sys
import time

from PySide6.QtCore import QPointF
from PySide6.QtQuick import QQuickItem
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import test_interface as t
from yeddin.ui.app import Interface, prepare


def once(i):
    interface = Interface(t.ENGLISH, lambda _: None)
    window = interface.window
    log, began = [], time.perf_counter()

    def note(what):
        log.append(f"{(time.perf_counter() - began) * 1000:.0f} {what}")

    try:
        interface.open()
        window.setProperty("sheet", "settings")
        t.wait(900)
        rows = [r for r in t.items(window.contentItem()) if r.property("tip")]
        (row,) = (r for r in rows if r.property("name") == "Reach")
        tooltip, settings = window.findChild(QQuickItem, "tooltip"), window.findChild(QQuickItem, "settings")
        tooltip.openChanged.connect(lambda: note(f"tooltip open {tooltip.property('open')}"))
        tooltip.rowChanged.connect(lambda: note(f"tooltip row {tooltip.property('row')}"))
        settings.openChanged.connect(lambda: note(f"settings open {settings.property('open')}"))
        settings.pointedAtChanged.connect(lambda: note(f"pointed at {settings.property('pointedAt')}"))
        QTest.mouseMove(window, QPointF(5, 5 + i % 9).toPoint())
        QTest.mouseMove(window, row.mapToScene(QPointF(30, 20)).toPoint())
        t.wait(850)
        was = tooltip.property("open")
        note("closing")
        window.setProperty("sheet", "")
        t.wait(50)
        if was and not tooltip.property("open"):
            return True
        print("FAILED", i, "was open", was, "sheet", repr(window.property("sheet")), flush=True)
        for it, names in ((settings, ("open", "grown", "pointedAt")), (tooltip, ("open", "row", "text"))):
            print("  ", {n: str(it.property(n)) for n in names})
        print("  ", [r.property("name") for r in rows if r.property("pointedAt")], *log, sep="\n   ")
        for ms in (50, 200, 1000):
            t.wait(ms)
            print("   later", ms, tooltip.property("open"), settings.property("pointedAt"), flush=True)
        return False
    finally:
        interface.close()
        gc.collect()


prepare()
app = QApplication.instance() or QApplication(sys.argv[:1])
n = int(sys.argv[1])
print("failed", sum(not once(i) for i in range(n)), "of", n)
