"""2.10 (found by the sweep of his books): a PDF whose outline has one entry pointing
BACK (a piece of a bigger book: 'Prelims' p2, 'NPO' p8, then 'Page 1' p1) made chapters
overlap: section 8-0 and 1-101, a plan that does not tile the book. Such an entry is
dropped; the plan always tiles."""
import pymupdf

from splitplus.engine import analyze
from splitplus.engine.evidence import bookmark_entries


def _book(tmp_path, toc):
    doc = pymupdf.open()
    for i in range(30):
        page = doc.new_page()
        page.insert_text((72, 100), f"Some body text on page {i + 1} of the made-up book.", fontsize=11)
    doc.set_toc(toc)
    path = tmp_path / "piece.pdf"
    doc.save(path)
    return path


def test_a_backward_bookmark_is_dropped(tmp_path):
    path = _book(tmp_path, [[1, "Prelims", 2], [1, "Chapter One", 8], [1, "Cover", 20], [2, "Page 1", 1]])
    with pymupdf.open(path) as d:
        leaves, why = bookmark_entries(d)
    assert [e["page"] for e in leaves] == sorted(e["page"] for e in leaves)
    assert 1 not in [e["page"] for e in leaves]


def test_the_plan_tiles_the_book(tmp_path):
    path = _book(tmp_path, [[1, "Prelims", 2], [1, "Chapter One", 8], [1, "Chapter Two", 16],
                            [1, "Cover", 25], [2, "Page 1", 1]])
    plan = analyze(path)
    assert plan.check() == []
    pages = [p for s in plan.sections for p in range(s.start_page, s.end_page + 1)]
    assert pages == list(range(1, 31))


def test_one_stray_entry_does_not_throw_away_the_rest(tmp_path):
    """2.10 review #6: 'Contents' p3, 'Answers' p29 listed second, then the chapters."""
    toc = [[1, "Contents", 3], [1, "Answers", 29]] + [[1, f"Chapter {i}", 4 + 3 * i] for i in range(1, 8)]
    path = _book(tmp_path, toc)
    with pymupdf.open(path) as d:
        leaves, why = bookmark_entries(d)
    pages = [e["page"] for e in leaves]
    assert pages == [3] + [4 + 3 * i for i in range(1, 8)], pages
