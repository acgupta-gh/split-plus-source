"""Alt key tips for the ribbon, the Office way (borrowed from PDFrig's PR-173).

Press and release Alt on its own: a letter shows on each ribbon tab (level 1).
Press one: that tab comes to the front with a letter on each of its controls
(level 2). Press one of those and it is pressed. Esc steps back a level; a
click anywhere, or Alt again, puts them away.

Bare Alt cannot be caught by a QML Shortcut, so this watches the window's key
events. It only decides the LEVEL and which letter was pressed; the ribbon
(QML) owns which control a letter belongs to.
"""
from __future__ import annotations

from PySide6.QtCore import Property, QEvent, QObject, Qt, Signal, Slot

_TIP_KEYS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789")


class KeyTips(QObject):
    levelChanged = Signal()
    tipPressed = Signal(str)     # one upper-case letter or digit, while tips show

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self._level = 0
        self._alt_alone = False
        self._off = False            # the new screen is in front: there is no ribbon to put letters on

    def _get_level(self) -> int:
        return self._level

    @Slot(int)
    def setLevel(self, level: int) -> None:
        level = max(0, min(2, int(level)))
        if level != self._level:
            self._level = level
            self.levelChanged.emit()

    level = Property(int, _get_level, setLevel, notify=levelChanged)

    @Slot()
    def toggle(self) -> None:
        """What a lone Alt does (also for tests)."""
        self.setLevel(0 if self._level else 1)

    @Slot(bool)
    def setOff(self, off: bool) -> None:
        self._off, self._alt_alone = bool(off), False
        self.setLevel(0)

    def eventFilter(self, obj, ev) -> bool:  # noqa: N802  Qt's name
        if self._off:
            return False
        t = ev.type()
        if t == QEvent.Type.KeyPress:
            key = ev.key()
            if key == Qt.Key.Key_Alt:
                if not ev.isAutoRepeat():
                    self._alt_alone = True
                return False
            self._alt_alone = False
            if not self._level:
                return False
            if key == Qt.Key.Key_Escape:
                self.setLevel(self._level - 1)
                return True
            text = (ev.text() or "").upper()
            if len(text) == 1 and text in _TIP_KEYS and not (ev.modifiers() & Qt.KeyboardModifier.ControlModifier):
                self.tipPressed.emit(text)
                return True
            self.setLevel(0)     # any other key puts the tips away and does its own job
            return False
        if t == QEvent.Type.KeyRelease:
            if ev.key() == Qt.Key.Key_Alt and self._alt_alone and not ev.isAutoRepeat():
                self._alt_alone = False
                self.toggle()
                return True
            return False
        if t in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusOut, QEvent.Type.WindowDeactivate):
            self._alt_alone = False
            if self._level:
                self.setLevel(0)
        return False
