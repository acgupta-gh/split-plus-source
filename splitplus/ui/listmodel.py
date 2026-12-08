"""A read-only list model whose rows are dicts; the dict keys become QML roles."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import Property, QAbstractListModel, QModelIndex, QObject, Qt, Signal


class DictListModel(QAbstractListModel):
    """Rows are dicts with the same keys. `count` lets QML (and tests) read the length."""

    countChanged = Signal()

    def __init__(self, keys: list[str], parent: QObject | None = None):
        super().__init__(parent)
        self._keys = keys
        self._roles = {Qt.ItemDataRole.UserRole + 1 + i: k.encode() for i, k in enumerate(keys)}
        self._rows: list[dict[str, Any]] = []

    def roleNames(self):
        return self._roles

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._rows)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or role not in self._roles:
            return None
        return self._rows[index.row()].get(self._roles[role].decode())

    def set_rows(self, rows: list[dict[str, Any]]) -> None:
        if len(rows) == len(self._rows):  # same shape: refresh in place, keep scroll position
            if rows != self._rows:
                self._rows = rows
                if rows:
                    self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
        self.countChanged.emit()

    count = Property(int, lambda s: len(s._rows), notify=countChanged)

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self._rows
