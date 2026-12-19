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
            old, self._rows = self._rows, rows
            for i, (a, b) in enumerate(zip(old, rows)):     # only what changed is drawn again
                roles = [r for r, k in self._roles.items() if a.get(k.decode()) != b.get(k.decode())]
                if roles:
                    self.dataChanged.emit(self.index(i), self.index(i), roles)
            return
        self.beginResetModel()
        self._rows = rows
        self.endResetModel()
        self.countChanged.emit()

    def update_rows(self, rows: list[dict[str, Any]], key: str) -> None:
        """Like set_rows, but when rows only go (the same `key` stays the same row) just those are
        removed, so a screen of cards does not jump or reload after one answer. With a row that
        is new (Undo, another book) or moved, the list starts afresh.

        Never by beginInsertRows / endInsertRows: PySide keeps Python's lock during them, and a
        new row makes its picture there. While Qt is still starting its picture thread it waits
        for that thread, which needs the lock (our PageProvider is Python): the window froze for
        good (12 Dec 2026, tests/test_listmodel_freeze.py). A reset lets go of the lock."""
        new = [r[key] for r in rows]
        have = {r[key] for r in self._rows}
        kept = [r[key] for r in self._rows if r[key] in set(new)]
        if len(set(new)) != len(new) or not have.issuperset(new) or kept != new:
            self.beginResetModel()      # not set_rows: a new row never takes over an old card
            self._rows = list(rows)
            self.endResetModel()
            self.countChanged.emit()
            return
        before = len(self._rows)
        for i in range(len(self._rows) - 1, -1, -1):
            if self._rows[i][key] not in new:
                self.beginRemoveRows(QModelIndex(), i, i)
                del self._rows[i]
                self.endRemoveRows()
        if self._rows != rows:
            self._rows = list(rows)
            self.dataChanged.emit(self.index(0), self.index(len(rows) - 1))
        if len(self._rows) != before:
            self.countChanged.emit()

    count = Property(int, lambda s: len(s._rows), notify=countChanged)

    @property
    def rows(self) -> list[dict[str, Any]]:
        return self._rows
