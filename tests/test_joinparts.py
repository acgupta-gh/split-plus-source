"""Joining a book scanned in parts (_P1, _P2...) into one PDF."""

import os
from pathlib import Path

import pymupdf
import pytest

from splitplus.library import joinparts as jp
from splitplus.library.joinparts import JoinError


# ---------------------------------------------------------------- helpers

def body_lines(seed: str, n: int = 25) -> list[str]:
    return [f"{seed} line {i}: the partnership deed and the capital accounts {i * 7}"
            for i in range(n)]


def text_page(doc, heading: str, lines: list[str]):
    page = doc.new_page(width=595, height=842)
    page.insert_text((72, 80), heading, fontsize=20)
    y = 120
    for ln in lines:
        page.insert_text((72, y), ln, fontsize=10)
        y += 26
    return page


def make_pdf(path: Path, pages: list[tuple[str, list[str]]], toc=None) -> Path:
    doc = pymupdf.open()
    for heading, lines in pages:
        text_page(doc, heading, lines)
    if toc:
        doc.set_toc(toc)
    doc.save(str(path))
    doc.close()
    return path


def raster_of(heading: str, lines: list[str]) -> pymupdf.Pixmap:
    """A picture of a text page (like a scan), with no text layer."""
    src = pymupdf.open()
    text_page(src, heading, lines)
    pix = src[0].get_pixmap(dpi=100, colorspace=pymupdf.csGRAY)
    src.close()
    return pix


def image_pdf(path: Path, pixmaps: list, jpeg=None) -> Path:
    doc = pymupdf.open()
    for i, pix in enumerate(pixmaps):
        page = doc.new_page(width=595, height=842)
        if jpeg is not None and i in jpeg:
            page.insert_image(page.rect, stream=pix.tobytes("jpg", jpg_quality=70))
        else:
            page.insert_image(page.rect, pixmap=pix)
    doc.save(str(path))
    doc.close()
    return path


def simple(path: Path, prefix: str, n: int) -> Path:
    return make_pdf(path, [(f"{prefix} page {i + 1}", body_lines(f"{prefix}{i + 1}", 3))
                           for i in range(n)])


def page_texts(path: Path) -> list[str]:
    with pymupdf.open(str(path)) as d:
        return [pg.get_text("text") for pg in d]


# ---------------------------------------------------------------- names

@pytest.mark.parametrize("stem,expected", [
    ("11A_WB_TB_ABC_2025-26_P1", ("11A_WB_TB_ABC_2025-26", 1)),
    ("11A_WB_TB_ABC_2025-26_p2", ("11A_WB_TB_ABC_2025-26", 2)),
    ("Book-P3", ("Book", 3)),
    ("Book P4", ("Book", 4)),
    ("Book Part 2", ("Book", 2)),
    ("Book_Part2", ("Book", 2)),
    ("Book PART 10", ("Book", 10)),
    ("Book Vol 1", ("Book", 1)),
    ("Book Volume 2", ("Book", 2)),
    ("Book - Part 2", ("Book", 2)),
])
def test_part_number_reads_part_suffixes(stem, expected):
    assert jp.part_number(f"C:/x/{stem}.pdf") == expected


@pytest.mark.parametrize("stem", [
    "11A_WB_QB_PQR_2",          # a bare _2 is another book / edition, never a part
    "11A_WB_TB_ABC_2025-26_3",
    "Book_1", "Book 2", "PQR_SP2", "TOP2", "Book", "Book_Partner",
])
def test_part_number_refuses_non_parts(stem):
    assert jp.part_number(f"{stem}.pdf") is None


def test_suggest_groups_same_folder_same_base_distinct_numbers(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    paths = [
        str(a / "Book_P2.pdf"), str(a / "Book_P1.pdf"), str(a / "book p3.pdf"),
        str(b / "Book_P4.pdf"),                       # other folder: not grouped
        str(a / "Other_P1.pdf"),                      # alone
        str(a / "Book_1.pdf"), str(a / "Book_2.pdf"),  # bare numbers: never
        str(a / "Dup_P1.pdf"), str(a / "Dup Part 1.pdf"),  # same number twice
    ]
    groups = jp.suggest_groups(paths)
    assert groups == [[str(a / "Book_P1.pdf"), str(a / "Book_P2.pdf"), str(a / "book p3.pdf")]]


def test_order_parts_numeric_not_text():
    assert jp.order_parts(["X_P10.pdf", "X_P2.pdf", "X_P1.pdf"]) == \
        ["X_P1.pdf", "X_P2.pdf", "X_P10.pdf"]
    # one without a part number: natural filename order
    assert jp.order_parts(["b10.pdf", "b2.pdf", "X_P1.pdf"]) == \
        ["b2.pdf", "b10.pdf", "X_P1.pdf"]


def test_joined_name():
    assert jp.joined_name(["d/11A_WB_TB_ABC_2025-26_P1.pdf",
                           "d/11A_WB_TB_ABC_2025-26_P2.pdf"]) == "11A_WB_TB_ABC_2025-26"
    assert jp.joined_name(["Accounts first.pdf", "Accounts second.pdf"]) == "Accounts"
    assert jp.joined_name(["abc.pdf", "xyz.pdf"]) == "abc (joined)"


# ---------------------------------------------------------------- joining

def test_join_keeps_order_pages_and_text(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 3)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 2)
    before = (p1.read_bytes(), p2.read_bytes())
    out = tmp_path / "out" / "B.pdf"
    seen = []
    book = jp.join_parts([p1, p2], out, progress=lambda f, t: seen.append((f, t)))
    assert out.is_file() and book.total_pages == 5 and book.page_counts == [3, 2]
    texts = page_texts(out)
    assert [t.splitlines()[0] for t in texts] == \
        ["one page 1", "one page 2", "one page 3", "two page 1", "two page 2"]
    assert (p1.read_bytes(), p2.read_bytes()) == before     # parts untouched
    assert seen[-1][0] == 1.0 and all(0 <= f <= 1 for f, _ in seen)
    assert [x.name for x in out.parent.iterdir()] == ["B.pdf"]   # no temp left
    with pymupdf.open(str(out)) as d:
        assert d.metadata["title"] == "B"


def test_dropped_pages_and_where_label(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 3)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 3)
    book = jp.join_parts([p1, p2], tmp_path / "B.pdf", drop=[(1, 1), (0, 2)])
    assert book.total_pages == 4
    texts = [t.splitlines()[0] for t in page_texts(book.path)]
    assert texts == ["one page 1", "one page 3", "two page 2", "two page 3"]
    assert [book.where(i) for i in range(1, 5)] == [(1, 1), (1, 3), (2, 2), (2, 3)]
    assert book.label(3) == "Part 2, page 2"
    with pytest.raises(ValueError):
        book.where(5)
    again = jp.JoinedBook.from_dict(book.to_dict())
    assert again == book and again.where(2) == (1, 3)


def test_bookmarks_one_per_part_with_own_outline_nested(tmp_path):
    p1 = make_pdf(tmp_path / "B_P1.pdf",
                  [(f"one {i}", ["x"]) for i in range(4)],
                  toc=[[1, "Ch 1", 1], [2, "1.1", 2], [1, "Ch 2", 3]])
    p2 = make_pdf(tmp_path / "B_P2.pdf",
                  [(f"two {i}", ["x"]) for i in range(3)],
                  toc=[[1, "Ch 3", 1], [2, "3.1", 2], [1, "Ch 4", 3]])
    book = jp.join_parts([p1, p2], tmp_path / "B.pdf", drop=[(1, 1)])
    with pymupdf.open(str(book.path)) as d:
        toc = d.get_toc(simple=True)
    # Part 2's page 1 was dropped: its "Ch 3" entry goes, Part 2 starts at its
    # first kept page, and the orphaned 3.1 is lifted to sit under "Part 2".
    assert toc == [
        [1, "Part 1", 1], [2, "Ch 1", 1], [3, "1.1", 2], [2, "Ch 2", 3],
        [1, "Part 2", 5], [2, "3.1", 5], [2, "Ch 4", 6],
    ]


def test_same_inputs_give_byte_identical_output(tmp_path):
    p1 = make_pdf(tmp_path / "B_P1.pdf", [("one", body_lines("a"))], toc=[[1, "Ch 1", 1]])
    p2 = image_pdf(tmp_path / "B_P2.pdf", [raster_of("two", body_lines("b"))])
    a = jp.join_parts([p1, p2], tmp_path / "x" / "B.pdf")
    b = jp.join_parts([p1, p2], tmp_path / "y" / "B.pdf")
    assert a.path.read_bytes() == b.path.read_bytes()
    # and a different drop gives a different file
    c = jp.join_parts([p1, simple(tmp_path / "B_P3.pdf", "c", 2)], tmp_path / "z" / "B.pdf",
                      drop=[(1, 2)])
    assert c.path.read_bytes() != a.path.read_bytes()


def test_cancel_removes_temp_and_writes_nothing(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 2)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 2)
    out_dir = tmp_path / "out"
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 5          # let it get as far as the save, then stop

    with pytest.raises(JoinError, match="Stopped"):
        jp.join_parts([p1, p2], out_dir / "B.pdf", cancel=cancel)
    assert list(out_dir.iterdir()) == []    # neither a temp nor a half file


def test_join_refusals(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 2)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 1)
    out = tmp_path / "o.pdf"
    with pytest.raises(JoinError, match="at least two"):
        jp.join_parts([p1], out)
    with pytest.raises(JoinError, match="not found"):
        jp.join_parts([p1, tmp_path / "gone.pdf"], out)
    with pytest.raises(JoinError, match="chosen twice"):
        jp.join_parts([p1, Path(str(p1).upper())], out)
    with pytest.raises(JoinError, match="written over"):
        jp.join_parts([p1, p2], p2)
    with pytest.raises(JoinError, match="Every page"):
        jp.join_parts([p1, p2], out, drop=[(1, 1)])
    with pytest.raises(JoinError, match="does not exist"):
        jp.join_parts([p1, p2], out, drop=[(0, 9)])

    notpdf = tmp_path / "n.pdf"
    notpdf.write_bytes(b"this is not a pdf at all")
    with pytest.raises(JoinError, match="not a PDF"):
        jp.join_parts([p1, notpdf], out)

    locked = tmp_path / "L.pdf"
    d = pymupdf.open()
    d.new_page()
    d.save(str(locked), encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o")
    d.close()
    with pytest.raises(JoinError, match="'L.pdf' is password-protected"):
        jp.join_parts([p1, locked], out)

    assert not out.exists()
    assert p2.is_file() and page_texts(p2)          # never written over


# ---------------------------------------------------------------- seams

def test_seam_same_text_page(tmp_path):
    dup = ("Chapter 5 Admission", body_lines("dup"))
    p1 = make_pdf(tmp_path / "B_P1.pdf", [("a", body_lines("a")), dup])
    p2 = make_pdf(tmp_path / "B_P2.pdf", [dup, ("c", body_lines("c"))])
    found = jp.check_seams([p1, p2])
    assert found == [jp.SeamRepeat(part=1, prev_page=2, page=1, how="same text")]
    assert found[0].text(["B_P1.pdf", "B_P2.pdf"]) == \
        "Part 2, page 1 is the same as Part 1, page 2 (scanned twice)"


def test_seam_same_picture_page(tmp_path):
    shot = raster_of("Chapter 5 Admission", body_lines("dup"))
    other = raster_of("Chapter 4 Goodwill", body_lines("other"))
    p1 = image_pdf(tmp_path / "B_P1.pdf", [shot, other])
    # The repeat is page 2 of part 2, and re-saved as JPEG (not the same bytes).
    p2 = image_pdf(tmp_path / "B_P2.pdf", [raster_of("x", body_lines("x")), shot], jpeg={1})
    assert jp.check_seams([p1, p2]) == \
        [jp.SeamRepeat(part=1, prev_page=1, page=2, how="same picture")]


def test_seam_not_found_for_different_page_with_same_layout(tmp_path):
    # Same heading, same line layout, different body text: a different page.
    a = raster_of("Chapter 5 Admission", body_lines("first"))
    b = raster_of("Chapter 5 Admission", body_lines("second"))
    p1 = image_pdf(tmp_path / "B_P1.pdf", [a])
    p2 = image_pdf(tmp_path / "B_P2.pdf", [b])
    assert jp.check_seams([p1, p2]) == []
    # A picture page where only ONE line differs (page mean tiny, one block not).
    one = raster_of("Chapter 5 Admission",
                    body_lines("first")[:-1] + ["a different last line on this page entirely"])
    p3 = image_pdf(tmp_path / "C_P2.pdf", [one])
    assert jp.check_seams([p1, p3]) == []
    # Same for text pages that differ in one line only.
    lines = body_lines("same")
    changed = lines[:-1] + ["a different last line on this page entirely"]
    t1 = make_pdf(tmp_path / "T_P1.pdf", [("Chapter 5", lines)])
    t2 = make_pdf(tmp_path / "T_P2.pdf", [("Chapter 5", changed)])
    assert jp.check_seams([t1, t2]) == []


def test_seam_blank_pages_are_not_repeats(tmp_path):
    p1 = tmp_path / "B_P1.pdf"
    p2 = tmp_path / "B_P2.pdf"
    for p in (p1, p2):
        d = pymupdf.open()
        d.new_page(width=595, height=842)
        d.save(str(p))
        d.close()
    assert jp.check_seams([p1, p2]) == []


def test_seam_cancel(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 2)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 2)
    with pytest.raises(JoinError, match="Stopped"):
        jp.check_seams([p1, p2], cancel=lambda: True)


# ---------------------------------------------------------------- cache and saving

def test_cache_path_stable_and_changes_with_drop(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 2)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 2)
    base = tmp_path / "cache"
    a = jp.cache_path_for([p1, p2], base=base)
    assert a == jp.cache_path_for([str(p1), str(p2)], base=base)
    assert a.parent.parent == base and len(a.parent.name) == 16 and a.name == "B.pdf"
    assert jp.cache_path_for([p1, p2], drop=[(1, 1)], base=base) != a
    assert jp.cache_path_for([p1, p2], drop=[(1, 1), (0, 2)], base=base) == \
        jp.cache_path_for([p1, p2], drop=[(0, 2), (1, 1)], base=base)
    assert jp.cache_path_for([p2, p1], base=base) != a          # order matters
    assert jp.cache_dir() == jp.cache_dir(None)
    assert jp.cache_dir().parts[-2:] == ("SplitPlus", "joined")


def test_clear_cache_keeps_listed_and_touches_nothing_outside(tmp_path):
    p1 = simple(tmp_path / "B_P1.pdf", "one", 2)
    p2 = simple(tmp_path / "B_P2.pdf", "two", 2)
    base = tmp_path / "cache"
    keep = jp.cache_path_for([p1, p2], base=base)
    gone = jp.cache_path_for([p1, p2], drop=[(0, 1)], base=base)
    jp.join_parts([p1, p2], keep)
    jp.join_parts([p1, p2], gone, drop=[(0, 1)])
    loose = base / "note.txt"
    loose.write_text("x")
    assert jp.clear_cache(base=base, keep=[keep]) == 1
    assert keep.is_file() and not gone.parent.exists() and loose.is_file()
    assert p1.is_file() and p2.is_file()
    assert jp.clear_cache(base=tmp_path / "nowhere") == 0


def test_save_joined_never_overwrites(tmp_path):
    src = simple(tmp_path / "J.pdf", "j", 1)
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "Book.pdf").write_bytes(b"his own file")
    first = jp.save_joined(src, dest, name="Book")
    second = jp.save_joined(src, dest, name="Book.pdf")
    assert first.name == "Book (2).pdf" and second.name == "Book (3).pdf"
    assert (dest / "Book.pdf").read_bytes() == b"his own file"
    assert first.read_bytes() == src.read_bytes()
    third = jp.save_joined(src, dest)
    assert third.name == "J.pdf"
    assert sorted(x.name for x in dest.iterdir()) == \
        ["Book (2).pdf", "Book (3).pdf", "Book.pdf", "J.pdf"]     # no temp left
