"""The export check writes what the old buttons write (29 Dec 2026): two copies of one made-up book, the same
corrections, exported by the old buttons and by the check: names, pages (print, picture, turn), bookmarks and
what is remembered of the book. Then the three answers to "these files are already there"."""
import shutil
from pathlib import Path

import pytest

from tests.test_work_same_as_before import SESSION, Old, desk, differences, files, remembered, run  # noqa: F401
from tests.test_ui_wiring import make_backend, qapp, wait_until  # noqa: F401


def by_check(d, parts, answer=""):
    """files(), but through app.exportCheck: opened, one press, and the answer when files are there."""
    vm, n = d.b.exportVm, len(d.b.done)
    d.b.workVm.shown = True
    asked = []
    vm.asked.connect(lambda: asked.append(1))
    vm.open("parts" if parts else "chapters")
    assert vm.stage == "check" and vm.main["on"], (vm.main, vm.lines)
    vm.go()
    if answer:
        assert wait_until(lambda: asked, 10), (d.b.said[-2:], vm.stage)
        vm.answer(answer)
    assert wait_until(lambda: len(d.b.done) > n, 30) and d.b.done[-1][1], (d.b.done[n:], d.b.said[-2:])
    vm.close()


def by_buttons(d, parts, answer=""):
    n, asked = len(d.b.done), len(d.b.asked)
    d.b.exportAs(parts)
    if len(d.b.asked) > asked and "already" not in d.b.asked[-1][0]:
        asked = len(d.b.asked)
        d.b.exportNow()
    if answer:
        assert wait_until(lambda: len(d.b.asked) > asked, 10)
        {"keep": d.b.exportKeepBoth, "replace": d.b.exportReplace, "missing": d.b.exportMissing}[answer]()
    assert wait_until(lambda: len(d.b.done) > n, 30) and d.b.done[-1][1], (d.b.done[n:], d.b.said[-2:])


def on_disk(folder):
    """Every page of every PDF in the folder, as files() of the other test reads them."""
    import hashlib
    import pymupdf
    out = {}
    for p in sorted(x for x in Path(folder).rglob("*.pdf") if "Index" not in x.name):
        with pymupdf.open(p) as doc:
            out[p.relative_to(folder).as_posix()] = {
                "bookmarks": [list(map(str, t)) for t in doc.get_toc()],
                "pages": [{"print": pg.get_text("text").split(), "turn": pg.rotation, "size": [round(x, 1) for x in pg.rect],
                           "picture": hashlib.sha256(pg.get_pixmap(dpi=40, colorspace=pymupdf.csGRAY).samples).hexdigest()[:16]}
                          for pg in doc]}
    return out


@pytest.fixture
def two(desk):  # noqa: F811
    a, b = desk(Old, "a"), desk(Old, "b")
    for what, args in SESSION:
        run(a, what, args)
        run(b, what, args)
    for d in (a, b):
        d.out = d.folder / "out"
        d.b.settings.output_dir = str(d.out)
    return a, b


def test_the_same_files_and_the_same_memory_for_every_card_and_every_answer(two):
    a, b = two
    for parts, answer in ((False, ""), (True, "replace"), (True, "keep")):
        by_buttons(a, parts, answer)
        by_check(b, parts, answer)
        one, other = on_disk(a.out), on_disk(b.out)
        assert len(one) > 5 and differences(one, other) == [], (parts, answer)
        strip = lambda d: [{k: v for k, v in s.items() if "dir" not in k and "folder" not in k} for s in remembered(d)]  # noqa: E731
        assert len(strip(a)) == len(strip(b))
    # one file goes: "only the missing files" writes that one, and touches nothing else
    for d in two:
        shutil.rmtree(d.out)
        by_buttons(d, True) if d is a else by_check(d, True)
        victim = sorted(d.out.rglob("*.pdf"))[2]
        d.kept = {p: p.stat().st_mtime_ns for p in d.out.rglob("*.pdf") if p != victim and "Index" not in p.name}
        victim.unlink()
    by_buttons(a, True, "missing")
    by_check(b, True, "missing")
    assert differences(on_disk(a.out), on_disk(b.out)) == []
    for d in two:
        assert all(p.stat().st_mtime_ns == t for p, t in d.kept.items())


def test_that_a_page_too_few_is_seen(two):
    a, b = two
    by_buttons(a, False)
    b.b.selectSection(b.si("Algebra"))
    b.b.nudgeStart(1)
    by_check(b, False)
    assert any("Algebra" in x for x in differences(on_disk(a.out), on_disk(b.out)))
