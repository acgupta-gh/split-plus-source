"""Rows whose pictures are the window's first must not freeze it (found 12 Dec 2026).

PySide holds Python's lock during endInsertRows; Qt, starting its picture thread there, waits for
that thread, and the thread needs the lock for our Python picture provider. A frozen process cannot
report on itself, so each case runs in a process of its own with a time limit. Off-screen."""
import subprocess
import sys
import textwrap

import pytest

SCRIPT = textwrap.dedent('''
    import os, sys
    os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software", QT_QPA_FONTDIR="C:/Windows/Fonts")
    from PySide6.QtCore import QCoreApplication, QUrl
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtQuick import QQuickImageProvider, QQuickView
    from splitplus.ui.listmodel import DictListModel

    class Pictures(QQuickImageProvider):
        def __init__(self):
            super().__init__(QQuickImageProvider.ImageType.Image)
        def requestImage(self, id, size, wanted):
            img = QImage(20, 20, QImage.Format.Format_RGB32)
            img.fill(1)
            return img

    app = QGuiApplication([])
    case, qml = sys.argv[1], sys.argv[2]
    for n in range(15):                      # each round is a new window: its first pictures
        view, pictures, model = QQuickView(), Pictures(), DictListModel(("k", "src"))
        view.engine().addImageProvider("pages", pictures)
        view.setInitialProperties({"m": model})
        view.setSource(QUrl.fromLocalFile(qml))
        assert view.rootObject() is not None
        view.show()
        rows = [{"k": str(i), "src": f"image://pages/{n}/{i}"} for i in range(12)]
        if case == "first":                  # into an empty list
            model.update_rows(rows, "k")
        elif case == "more":                 # more rows straight after the first ones
            model.update_rows(rows[:4], "k")
            model.update_rows(rows, "k")
        elif case == "other":                # another book's rows
            model.update_rows(rows, "k")
            model.update_rows([{**r, "k": "b" + r["k"]} for r in rows[:7]], "k")
        else:                                # an answer: one row goes
            model.update_rows(rows, "k")
            model.update_rows(rows[:3] + rows[4:], "k")
        assert len(model.rows) == model.rowCount()
        for _ in range(5):
            QCoreApplication.processEvents()
        view.close()
    print("done")
    sys.stdout.flush()
    os._exit(0)
''')
QML = ('import QtQuick\nColumn { property var m; Repeater { model: m; Image { required property string src; '
       'source: src; asynchronous: true; cache: false; width: 5; height: 5 } } }')


@pytest.mark.parametrize("case", ["first", "more", "other", "answer"])
def test_the_first_pictures_never_freeze_the_window(case, tmp_path):
    (tmp_path / "rows.qml").write_text(QML, encoding="utf-8")
    (tmp_path / "run.py").write_text(SCRIPT, encoding="utf-8")
    import os
    from pathlib import Path
    env = {**os.environ, "PYTHONPATH": str(Path(__file__).resolve().parents[1])}
    try:
        r = subprocess.run([sys.executable, str(tmp_path / "run.py"), case, str(tmp_path / "rows.qml")],
                           capture_output=True, text=True, timeout=60, env=env)
    except subprocess.TimeoutExpired:
        pytest.fail("the window froze")
    assert r.stdout.strip() == "done", r.stderr[-800:]


def test_rows_that_stay_are_kept_when_others_go():
    from splitplus.ui.listmodel import DictListModel
    m, seen = DictListModel(["k", "v"]), []
    m.modelReset.connect(lambda: seen.append("reset"))
    m.rowsRemoved.connect(lambda *_: seen.append("removed"))
    m.rowsInserted.connect(lambda *_: seen.append("inserted"))
    rows = [{"k": i, "v": 0} for i in range(4)]
    m.update_rows(rows, "k")
    assert seen == ["reset"]
    seen.clear()
    m.update_rows([rows[0], {"k": 2, "v": 9}], "k")                       # two answered; one row's words changed
    assert seen == ["removed", "removed"] and m.rows == [rows[0], {"k": 2, "v": 9}]
    seen.clear()
    m.update_rows(rows, "k")                                              # Undo brings them back
    assert seen == ["reset"] and m.rows == rows
    m.update_rows([], "k")
    assert m.rows == [] and m.rowCount() == 0
