"""What the page checks did, in plain words (12 Dec 2026: "quality control seems to do
nothing"). A book with searchable text gets few fixes on purpose, so the screen says what was
looked for, what was found, and why pages were left alone. Reads the report; changes nothing."""
from __future__ import annotations

from ..models import FixKind, PageFix
from .decide import PICTURE_ONLY_MAX_CHARS, scan_dirt

LABELS_LEAST = 0.3       # printed page numbers read on fewer pages than this: order not checked


def _pages(nums: list[int], most: int = 6) -> str:
    nums = sorted(set(nums))
    more = len(nums) - most
    return "p. " + ", ".join(str(p) for p in nums[:most]) + (f" and {more} more" if more > 0 else "")


def _n(n: int, one: str = "page") -> str:
    return f"{n} {one}" + ("" if n == 1 else "s")


def left_alone(report) -> tuple[int, list[int]]:
    """Scanned pages not cleaned because they carry searchable text: how many, and which of
    them look tilted, grey or dark-edged."""
    kept = [m for m in report.pages if not m.error and m.has_images and getattr(m, "scanned", True)
            and m.text_chars >= PICTURE_ONLY_MAX_CHARS]
    return len(kept), [m.page for m in kept if scan_dirt(m)]


def is_order(problem: str) -> bool:
    """A finding about the order of the pages (missing, double, swapped), not about one bad scan
    ("Part of this page seems missing from the scan")."""
    return not problem.startswith("Part of this page") and any(
        w in problem for w in ("missing", "second copy", "order", "twice", "swapped"))


def report_rest(report, broken: list[int], asked: int, add) -> None:
    if broken:
        add("Pages that could not be read", f"{_n(len(broken))}, so not checked: {_pages(broken)}", "look")
    if asked:
        add("Not sure", f"{_n(asked, 'question')} about pages waiting in Needs you.", "look")


def checked(report, fixes: list[PageFix], asked: int = 0) -> list[dict[str, str]]:
    """One line per check: {"title", "text", "tone"}; tone: "done" (something was fixed),
    "clean" (nothing found), "left" (seen but left alone, and why), "look" (for him to see).
    `fixes`: Split+'s own page fixes as they stand now; `asked`: questions open about pages."""
    if report is None or not report.pages:
        return []
    by = {k: [f.page for f in fixes if f.applied and f.kind == k] for k in FixKind}
    back = {k: [f.page for f in fixes if not f.applied and f.kind == k] for k in FixKind}

    def undone(kind, nothing: str) -> str:
        """The fixes of a kind he took back; `nothing` when there are none."""
        return f"{_n(len(back[kind]))} found, fix undone: {_pages(back[kind])}" if back[kind] else nothing

    broken = [m.page for m in report.pages if m.error]
    stopped = any("could not finish" in n for n in report.notes)       # the number and scan check stopped early
    out: list[dict[str, str]] = []

    def add(title: str, text: str, tone: str) -> None:
        out.append({"title": title, "text": text, "tone": tone})

    blank = by[FixKind.DROP_BLANK]
    many = next((n for n in report.notes if "look blank" in n), "")
    add("Blank pages", f"{_n(len(blank))} left out: {_pages(blank)}" if blank
        else undone(FixKind.DROP_BLANK, many or "None found."), "done" if blank else "look" if many else "clean")

    turned = by[FixKind.ROTATE]
    add("Sideways or upside-down pages", f"{_n(len(turned))} turned: {_pages(turned)}" if turned
        else undone(FixKind.ROTATE, "None turned by Split+."),
        "done" if turned else "clean")

    cleaned = by[FixKind.CLEAN]
    kept, dirty = left_alone(report)
    if cleaned:
        add("Tilted or dirty scans", f"{_n(len(cleaned))} straightened or cleaned: {_pages(cleaned)}", "done")
    if kept:
        text = (f"{_n(kept)} left exactly as scanned: they carry searchable text, "
                "and cleaning a page would remove its text.")
        if dirty:
            text += f" {len(dirty)} of them look a little tilted, grey or dark-edged: {_pages(dirty)}."
        else:
            text += " None of them looks tilted, grey or dark-edged."
        add("Scans with searchable text" if cleaned else "Tilted or dirty scans", text, "left")
    elif not cleaned:
        add("Tilted or dirty scans", undone(FixKind.CLEAN, "None found."), "clean")

    if stopped:
        add("Blurred, faint or cut-off pages", "Not checked: this check stopped early.", "look")
        add("Missing or double pages", "Not checked: this check stopped early.", "look")
        report_rest(report, broken, asked, add)
        return out
    order = [r for r in report.rescan if is_order(r.problem)]
    bad = [r for r in report.rescan if r not in order]
    add("Blurred, faint or cut-off pages", f"{_n(len({r.page for r in bad}))} worth scanning again: "
        f"{_pages([r.page for r in bad])}" if bad else "None found.", "look" if bad else "clean")
    read = sum(1 for x in report.page_labels if x)
    if order:
        add("Missing or double pages", f"{_n(len(order), 'place')} to look at: {_pages([r.page for r in order])}", "look")
    elif read < LABELS_LEAST * len(report.pages):
        add("Missing or double pages", "Double pages: none. Missing pages could not be checked, because "
            f"printed page numbers were readable on only {read} of {len(report.pages)} pages.", "left")
    else:
        add("Missing or double pages", "None found.", "clean")
    report_rest(report, broken, asked, add)
    return out
