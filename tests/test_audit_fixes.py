"""Outsider audit fixes (a), 10 Dec 2026 (docs/AUDIT-outsider-2026-12.md rows 4, 7, 8, 10, 11).

#4  the Export button counts the files the export really writes (front matter off,
    paper + scheme in one file), checked against the real exporter's output;
#7  the update feed is his releases repo only: a saved address elsewhere is ignored,
    and the "Update source…" button is gone;
#8  no on-screen words name him or COC;
#10 a page shared by two chapters (cut half-way down) is marked on both rows;
#11 a damaged PDF that was repaired on opening says so (row + notice).
Off-screen; books are made in tmp_path; nothing touches his data.
"""
import re
import threading
from pathlib import Path

import pymupdf
import pytest

from splitplus import update
from splitplus.models import Section, SectionKind
from splitplus.ui import settings as ui_settings
from tests.test_ui_wiring import (PER, _export, _sure_book, make_backend, make_book,  # noqa: F401
                                  own_appdata, qapp, ready, wait_until)

ROOT = Path(__file__).resolve().parents[1]


def _with_front_matter(b, e):
    """Page 1 becomes a front-matter section (ticked, as the engine leaves it)."""
    first = e.plan.sections[0]
    first.start_page = 2
    e.plan.sections.insert(0, Section(1, 1, SectionKind.FRONT_MATTER, "Front matter"))
    assert not e.plan.check()
    b._refresh_plan()


def _written(folder: Path) -> list[Path]:
    return sorted(p for p in folder.glob("**/*.pdf") if not p.stem.endswith(" - Index"))


# ---------------------------------------------------------------- #4

def test_export_button_counts_what_is_written_front_matter_off(make_backend, tmp_path):
    b = make_backend()
    b.settings.output_dir = str(tmp_path / "out")
    e = _sure_book(b, tmp_path / "Physics Part One.pdf")
    _with_front_matter(b, e)
    assert not b.settings.include_front_matter              # the default
    assert b.exportLabel == "Export 3 PDFs"                 # was "Export 4 PDFs"
    assert b.planSummary.startswith("3 files from") and "front matter not written" in b.planSummary
    text, _ok = _export(b)
    assert len(_written(tmp_path / "out" / "Physics Part One")) == 3
    assert text.startswith("3 files written")
    b.setIncludeFrontMatter(True)
    assert b.exportLabel == "Export 4 PDFs" and "front matter" not in b.planSummary


def test_export_button_counts_paper_and_scheme_as_one_file(make_backend, tmp_path):
    b = make_backend()
    b.settings.output_dir = str(tmp_path / "out")
    e = _sure_book(b, tmp_path / "Sample Papers.pdf")
    p, m = e.plan.sections[1], e.plan.sections[2]
    p.kind, p.paired_with = SectionKind.SAMPLE_PAPER, 2
    m.kind, m.paired_with = SectionKind.MARKING_SCHEME, 1
    b._refresh_plan()
    assert b.exportLabel == "Export 3 PDFs"
    combined = [i for i, (_, v) in enumerate(ui_settings.LAYOUT_CHOICES) if v.value == "combined"][0]
    b.setLayout(combined)
    assert b.exportLabel == "Export 2 PDFs"
    _export(b)
    assert len(_written(tmp_path / "out" / "Sample Papers")) == 2


def test_only_front_matter_ticked_is_refused_with_the_reason(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "Thin.pdf")
    _with_front_matter(b, e)
    for s in e.plan.sections[1:]:
        s.included = False
    b._refresh_plan()
    assert b.exportLabel == "Export"
    assert "front matter is not written" in b._export_blocker()


# ---------------------------------------------------------------- #10

def test_a_page_shared_by_two_chapters_is_marked_on_both_rows(make_backend, tmp_path):
    b = make_backend()
    e = _sure_book(b, tmp_path / "Shared.pdf")
    a, c = e.plan.sections[0], e.plan.sections[1]
    a.end_page, a.end_y, c.start_page, c.start_y = PER, 0.4, PER, 0.4
    assert not e.plan.check()
    b._refresh_plan()
    rows = b._sections.rows
    assert f"p. {PER} shared" in rows[0]["subtitle"]
    assert f"p. {PER} shared" in rows[1]["subtitle"]
    assert "shared" not in rows[2]["subtitle"]


# ---------------------------------------------------------------- #11

def test_a_damaged_pdf_says_it_was_repaired(make_backend, tmp_path):
    good = make_book(tmp_path / "Good.pdf")
    (tmp_path / "src").mkdir()
    # a different book from Good.pdf, so no "duplicate?" question holds it
    raw = make_book(tmp_path / "src" / "Other.pdf", ["Light", "Sound", "Heat"]).read_bytes()
    bad = tmp_path / "Cut short.pdf"
    bad.write_bytes(raw[: int(len(raw) * 0.85)])
    with pymupdf.open(bad) as d:
        assert d.is_repaired and d.page_count > 0         # the case the audit saw
    b = make_backend()
    notices = []
    b.message.connect(notices.append)
    e_bad, e_good = b.add_paths([bad, good])
    assert wait_until(lambda: ready(b, e_bad) and ready(b, e_good))
    rows = {r["name"]: r for r in b._books.rows}
    assert "damaged file, repaired" in rows[e_bad.name]["pagesText"]
    assert "damaged" not in rows[e_good.name]["pagesText"]
    assert any("Cut short" in n and "damaged" in n for n in notices)
    assert bad.read_bytes() == raw[: int(len(raw) * 0.85)]   # the file itself is not changed


# ---------------------------------------------------------------- #7

def test_a_saved_feed_outside_his_releases_is_ignored(tmp_path, monkeypatch):
    monkeypatch.delenv(update.config.ENV_VAR, raising=False)
    s = tmp_path / "settings.json"
    for evil in ("https://x.test/feed/latest.json", "C:/feeds/latest.json",
                 "https://raw.githubusercontent.com/acgupta-gh/split-plus-releases-copy/main/latest.json",
                 "https://raw.githubusercontent.com/acgupta-gh/split-plus-releases/../x/latest.json"):
        s.write_text('{"%s": "%s"}' % (update.CONFIG_KEY, evil), encoding="utf-8")
        assert update.feed_url(s) == update.DEFAULT_FEED_URL, evil
    mine = "https://github.com/acgupta-gh/split-plus-releases/releases/latest/download/latest.json"
    s.write_text('{"%s": "%s"}' % (update.CONFIG_KEY, mine), encoding="utf-8")
    assert update.feed_url(s) == mine


def test_the_app_never_checks_a_feed_outside_his_releases(make_backend, monkeypatch):
    seen, done = [], threading.Event()

    def fake_check(feed=None, **_kw):
        seen.append(feed)
        done.set()
        return update.CheckResult(update.CheckStatus.NO_INFO, "2.5.0", why="test")
    monkeypatch.setattr(update, "check", fake_check)
    b = make_backend()
    b.settings.update_feed_url = "https://x.test/latest.json"
    b.checkForUpdates(quiet=True)
    assert done.wait(10) and seen == [None]                 # None = config's order: his repo
    assert not hasattr(b, "setUpdateFeed")


def test_update_source_button_is_gone():
    for name in ("Ribbon.qml", "Main.qml"):
        text = (ROOT / "splitplus" / "ui" / "qml" / name).read_text(encoding="utf-8")
        assert "Update source" not in text and "updateSource" not in text, name


# ---------------------------------------------------------------- #8

_STR = re.compile(r'"((?:[^"\\]|\\.)*)"')
_HIS = re.compile(r"\bCOC\b|\bhis\b|\bhim\b")


@pytest.mark.parametrize("qml", sorted((ROOT / "splitplus" / "ui" / "qml").glob("*.qml")),
                         ids=lambda p: p.name)
def test_no_screen_words_name_him_or_coc(qml):
    bad = []
    for n, line in enumerate(qml.read_text(encoding="utf-8").splitlines(), 1):
        code = line.split(" //")[0]
        if code.strip().startswith("//"):
            continue
        bad += [(n, s) for s in _STR.findall(code) if _HIS.search(s)]
    assert bad == []


def test_naming_choices_name_no_coc():
    assert not [lab for lab, _ in ui_settings.NAMING_CHOICES if _HIS.search(lab)]
