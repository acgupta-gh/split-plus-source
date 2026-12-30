"""A book kept open is looked at again for parts when Split+ has learnt to find more of them (30 Dec 2026).

An open book keeps the answer of the part search with it, so it opens in a moment. It also kept what an
older Split+ had missed: his book still lacked "Missing Value Questions" after the update that finds them.
Now the book says which finder answered (BookEntry.parts_by); an older one's answer is asked again, once.

What he did stays: where the chapters begin (hold_starts), his own lines and names, what he left out or
removed. What is new is marked "new" and has to be looked at again (Before.news).

Plain functions (no Qt), called on the screen's thread.
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from splitplus.export.exporter import chapter_parts
from splitplus.models import BookPlan, Section, SectionKind
from splitplus.ui.partrows import _place

if TYPE_CHECKING:
    from splitplus.ui.books import BookEntry

SAME = 0.05             # of a page: the finder may put the same cut a little higher or lower than before
Place = tuple[int, float]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def files(plan: BookPlan) -> dict[int, list[Place]]:
    """{a chapter's place in the plan: where each of its files begins} (one piece: where it begins itself)."""
    return {i: [(p[0], p[1]) for p in chapter_parts(s)] or [(s.start_page, s.start_y)]
            for i, s in enumerate(plan.sections) if s.kind == SectionKind.CHAPTER and s.included and not s.whole}


def hold_starts(found: list[Section], searched: list[Section]) -> None:
    """Only the parts are asked for again: a chapter begins and ends where it did when he left the book."""
    for new, was in zip(found, searched):
        new.start_page, new.start_y, new.end_page, new.end_y = was.start_page, was.start_y, was.end_page, was.end_y
        new.why, new.certainty = was.why, was.certainty
        new.subsections = [x for x in new.subsections
                           if (was.start_page, was.start_y) <= (x.start_page, x.start_y) < (was.end_page, was.end_y)]


def _near(at: Place, places: list[Place]) -> Place | None:
    return next((p for p in places if p[0] == at[0] and abs(p[1] - at[1]) < SAME), None)


def news(e: "BookEntry", before: dict[int, list[Place]]) -> list[int]:
    """What has a file now and had none is "new": it is not looked at, also where he had ticked it as a
    bookmark. A part that only stands a little elsewhere keeps its tick. Returns the chapters with something new."""
    out, seen = [], e.parts_seen
    for i, now in files(e.plan).items():
        was = before.get(i, [])
        new = [at for at in now if _near(at, was) is None]
        for at in now:
            old = _near(at, was)
            if old is not None and old != at and _place(*old) in seen and _place(*at) not in seen:
                seen.append(_place(*at))
        if new:
            out += [i] * len(new)
            fresh = [_place(*at) for at in new]
            e.parts_new += [p for p in fresh if p not in e.parts_new]
            seen[:] = [p for p in seen if p not in fresh]
    return out


def chapter_words(names: list[str]) -> str:
    """"chapters 1 and 2", or their names where one has no number."""
    if all(x.isdigit() for x in names):
        names = [("chapter " if len(names) == 1 else "chapters ") + names[0], *names[1:]]
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def words(looked: list[tuple[str, list[str], bool]], checked: bool = True) -> str:
    """Said once, when every open book was looked at: (book, the chapters with something new, one for each
    new part; were its files written before?). checked = parts are saved as files, so there is a parts check."""
    some = [x for x in looked if x[1]]
    if not some:
        return ""
    said = []
    for name, chapters, _old in some:
        said.append(f"{_plural(len(chapters), 'part')} in '{name}' ({chapter_words(list(dict.fromkeys(chapters)))})")
    text = f"Split+ finds more parts now. New: {'; '.join(said)}."
    if checked:
        text += f" {'It is' if sum(len(x[1]) for x in some) == 1 else 'They are'} marked “new” where you check the parts."
    if any(old for *_x, old in some):
        text += " Files exported before do not have them: export again when you are ready."
    return text


__all__ = ["files", "hold_starts", "news", "words", "SAME"]
