"""The earlier split behind the "Seen this book before" card (audit 2.9, T10).

Backend has no property for the folder of that split, so this small object reads it from the
selected book and opens it with the same opener the History screen uses.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, Slot


class HeldBook(QObject):
    def __init__(self, backend) -> None:
        super().__init__(backend)
        self._b = backend

    def _folder(self) -> str:
        e = self._b._entry()
        info = getattr(e, "duplicate", None) if e else None
        return str(getattr(info, "output_folder", "") or "") if info is not None else ""

    @Slot(result=str)
    def folder(self) -> str:
        """The folder of the earlier split, or "" when this book was not split before."""
        return self._folder()

    @Slot()
    def openFolder(self) -> None:
        folder = self._folder()
        if folder and os.path.isdir(folder):
            self._b._open_folder(folder)
        else:
            self._b.message.emit("That folder is not there any more.")
