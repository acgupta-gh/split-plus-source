"""Printed page numbers -> PDF pages, and what the mapping says is wrong.

Input: per PDF page, the page-number candidates scan.py found in its header
and footer ([kind, value, key]: kind 'a' arabic, 'r' roman, 'c<N>' for
chapter-page numbers like 15.30; key = strip + zone such as 'TC' = top
centre). OCR misreads, question numbers and years are mixed in.

How the mapping is made robust (no single read is trusted):
1. Only positions where numbers keep agreeing with their neighbours count
   (the book's page-number places, e.g. top centre, or top-left/top-right
   alternating on even/odd pages).
2. A piecewise-constant offset (printed - PDF page) is fitted to all reads at
   once: a read that disagrees costs 1, starting a new offset costs SWITCH.
   So a lone misread is outvoted, while a real jump (pages missing or
   repeated) is adopted once three or more pages carry it.
3. Pages without a read (blank pages, chapter openers, plates) cost nothing
   and never cause a finding.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

SWITCH = 2.5            # cost of a new offset: needs ~3 agreeing pages
WINDOW = 5              # neighbours that can confirm a read
MIN_SEG_READS = 3       # a segment must carry this many matching reads to report from it
MAX_GAP = 40            # bigger jumps are a different numbering, not missing pages


def label(kind: str, value: int) -> str:
    if kind == "r":
        return to_roman(value)
    if kind.startswith("c"):
        return f"{kind[1:]}.{value}"
    return str(value)


def to_roman(v: int) -> str:
    out = ""
    for n, s in ((100, "c"), (90, "xc"), (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while v >= n:
            out += s
            v -= n
    return out


def span_label(kind: str, a: int, b: int) -> str:
    return label(kind, a) if a == b else f"{label(kind, a)}-{label(kind, b)}"


@dataclass
class Segment:
    kind: str
    offset: int              # printed = PDF page + offset
    first: int               # first and last PDF page with a matching read
    last: int
    matched: list[int] = field(default_factory=list)
    clean: dict = field(default_factory=dict)   # pdf page -> its own clear printed value

    def printed(self, page: int) -> int:
        return page + self.offset


@dataclass
class Finding:
    what: str                # "missing" / "out_of_order" / "swap" / "duplicate"
    page: int                # PDF page the finding is shown on
    printed: str
    text: str                # one plain line
    pages: tuple = ()        # PDF pages involved
    # what he can do about it in the app (2.10), when he has looked and agrees:
    order: tuple = ()        # out of order: these PDF pages, in the order they belong (a span)
    after: int = 0           # missing: the rescanned page(s) go right after this PDF page
    before: int = 0          # ... or right before this one (a chapter's own first pages)


@dataclass
class Numbering:
    segments: list[Segment] = field(default_factory=list)
    labels: dict[int, str] = field(default_factory=dict)       # PDF page -> printed label
    reads: dict[int, set] = field(default_factory=dict)        # PDF page -> {(kind, value)} at number places
    keys: list[str] = field(default_factory=list)              # the book's page-number places


def fit(numbers_by_page: dict[int, list]) -> Numbering:
    """Fit the printed->PDF mapping from {pdf_page: [[kind, value, key], ...]}."""
    out = Numbering()
    cands = {p: [(str(c[0]), int(c[1]), str(c[2])) for c in cs] for p, cs in numbers_by_page.items() if cs}
    if not cands:
        return out
    # 1. which places carry page numbers
    by_state: dict[tuple, list[int]] = {}
    for p, cs in cands.items():
        for kind, v, _k in cs:
            by_state.setdefault((kind, v - p), []).append(p)
    for pl in by_state.values():
        pl.sort()

    def supported(kind, v, p) -> bool:
        pl = by_state.get((kind, v - p), [])
        return any(q != p and abs(q - p) <= WINDOW for q in pl)

    key_support: dict[str, int] = {}
    for p, cs in cands.items():
        for kind, v, k in cs:
            if supported(kind, v, p):
                key_support[k] = key_support.get(k, 0) + 1
    if not key_support:
        return out
    top = max(key_support.values())
    # a short run (four pages of roman front matter) still counts; stray
    # numbers in other places rarely agree with a neighbour more than a few times
    keys = sorted(k for k, c in key_support.items() if c >= max(4, 0.05 * top))
    out.keys = keys
    if not keys:
        return out
    reads: dict[int, set] = {}
    for p, cs in cands.items():
        s = {(kind, v) for kind, v, k in cs if k in keys}
        if s:
            reads[p] = s
    out.reads = reads
    if not reads:
        return out

    # 2. piecewise-constant offset by dynamic programming over read pages
    states = sorted({(kind, v - p) for p, s in reads.items() for kind, v in s
                     if supported(kind, v, p)})
    if not states:
        return out
    idx = {s: i for i, s in enumerate(states)}
    S = len(states)
    pages = sorted(reads)
    cost = np.zeros(S)
    back = np.zeros((len(pages), S), dtype=np.int32)
    for t, p in enumerate(pages):
        e = np.ones(S)
        for kind, v in reads[p]:
            i = idx.get((kind, v - p))
            if i is not None:
                e[i] = 0.0
        best = int(np.argmin(cost))
        switch = cost[best] + SWITCH
        stay = cost <= switch
        back[t] = np.where(stay, np.arange(S), best)
        cost = np.where(stay, cost, switch) + e
    path = np.zeros(len(pages), dtype=np.int32)
    path[-1] = int(np.argmin(cost))
    for t in range(len(pages) - 1, 0, -1):
        path[t - 1] = back[t, path[t]]

    # 3. segments: runs of one offset, trimmed to their matching reads
    segs: list[Segment] = []
    for t, p in enumerate(pages):
        kind, d = states[path[t]]
        match = (kind, p + d) in reads[p]
        if segs and segs[-1].kind == kind and segs[-1].offset == d and not getattr(segs[-1], "_closed", False):
            if match:
                segs[-1].matched.append(p)
        else:
            if segs:
                segs[-1]._closed = True
            segs.append(Segment(kind, d, p, p, [p] if match else []))
    segs = [s for s in segs if len(s.matched) >= 2]
    for s in segs:
        s.first, s.last = s.matched[0], s.matched[-1]
        s.__dict__.pop("_closed", None)
    out.segments = segs

    # 4. labels: the page's own clear read when it is close to the fit (pages
    # out of order keep their real number), else what the fit says
    for s in segs:
        s.clean = clean_reads(s, reads)
        own = {}
        for p in range(s.first, s.last + 1):
            own[p] = s.clean.get(p, p + s.offset)
        seen: dict[int, int] = {}
        for v in own.values():
            seen[v] = seen.get(v, 0) + 1
        for p in range(s.first, s.last + 1):
            v = own[p]
            if v != p + s.offset and seen[v] > 1:
                v = p + s.offset     # the read clashes with a neighbour: a misread
            out.labels[p] = label(s.kind, v)
    return out


NEAR = 3    # a read this close to the fitted number is taken as the page's own


def clean_reads(s: Segment, reads: dict[int, set]) -> dict[int, int]:
    """{pdf page: printed value} for pages in segment `s` with exactly one
    read of the segment's kind within NEAR of the fitted number."""
    out = {}
    for p in range(s.first, s.last + 1):
        vals = [v for kind, v in reads.get(p, ()) if kind == s.kind and abs(v - (p + s.offset)) <= NEAR]
        if len(vals) == 1:
            out[p] = vals[0]
    return out


def findings(num: Numbering, similar) -> list[Finding]:
    """Missing, out-of-order, swapped and duplicated pages from a fitted
    numbering. similar(p, q) -> True when PDF pages p and q are pictures of
    the same page (duplicates are only reported when the pictures agree)."""
    out: list[Finding] = []
    segs = num.segments
    covered: dict[tuple, list[int]] = {}
    for s in segs:
        for p in range(s.first, s.last + 1):
            covered.setdefault((s.kind, p + s.offset), []).append(p)

    for a, b in zip(segs, segs[1:]):
        if a.kind != b.kind or len(a.matched) < MIN_SEG_READS or len(b.matched) < MIN_SEG_READS:
            continue
        ea, sb = a.printed(a.last), b.printed(b.first)
        gap_pages = b.first - a.last - 1
        between = sb - ea - 1
        if between > gap_pages and between - gap_pages <= MAX_GAP:
            k = between - gap_pages
            nums = list(range(ea + 1, sb))
            elsewhere = [v for v in nums if (a.kind, v) in covered]
            if gap_pages == 0 and elsewhere and len(elsewhere) >= k:
                where = sorted(p for v in elsewhere for p in covered[(a.kind, v)])
                out.append(Finding(
                    "out_of_order", where[0], span_label(a.kind, elsewhere[0], elsewhere[-1]),
                    f"PDF pages {_pp(where)} (printed {span_label(a.kind, elsewhere[0], elsewhere[-1])}) are out of order: "
                    f"they belong between PDF pages {a.last} and {b.first}.", tuple(where),
                    order=move_between(where, a.last, b.first)))
                continue
            if elsewhere:
                continue        # partly found elsewhere: not sure enough to say
            if gap_pages == 0:
                txt = (f"Printed page{'s' if k > 1 else ''} {span_label(a.kind, nums[0], nums[-1])} "
                       f"{'are' if k > 1 else 'is'} missing between PDF pages {a.last} and {b.first}.")
                pr = span_label(a.kind, nums[0], nums[-1])
            else:
                pr = span_label(a.kind, nums[0], nums[-1])
                txt = (f"{k} printed page{'s' if k > 1 else ''} {'are' if k > 1 else 'is'} missing between PDF pages "
                       f"{a.last} and {b.first} (the printed numbers jump from {label(a.kind, ea)} to {label(a.kind, sb)}).")
            out.append(Finding("missing", a.last + 1 if a.last + 1 < b.first else b.first, pr, txt,
                               tuple(range(a.last, b.first + 1)), after=a.last))
        elif sb <= ea:
            # numbers repeat: duplicates only if the pictures agree
            for v in range(sb, min(ea, b.printed(b.last)) + 1):
                pa = [p for p in covered.get((a.kind, v), []) if a.first <= p <= a.last]
                pb = [p for p in covered.get((a.kind, v), []) if b.first <= p <= b.last]
                if pa and pb and similar(pa[0], pb[0]):
                    out.append(Finding("duplicate", pb[0], label(a.kind, v),
                                       f"PDF page {pb[0]} looks like a second copy of PDF page {pa[0]} "
                                       f"(printed page {label(a.kind, v)}).", (pa[0], pb[0])))

    out += _chapter_starts(num)

    for s in segs:
        if len(s.matched) >= MIN_SEG_READS:
            out += _inside(s, similar)
    return out


def _chapter_starts(num: Numbering) -> list[Finding]:
    """Chapter-page numbers (4.1, 4.2...) start again at 1 in each chapter, so the step
    from one chapter's numbers to the next is never a gap above, and a chapter whose
    FIRST page(s) are missing went unseen (audit L2, 2.9). The pages N.1 to N.(v-1)
    belong just before the first page read as N.v: when fewer pages are there, after
    the last page of the numbers before, some are missing. Unread pages there (an
    unnumbered opener) count as present, so only a sure shortfall is reported."""
    out: list[Finding] = []
    seen: set[str] = set()
    prev_last = 0
    for s in num.segments:
        first_of_kind = s.kind not in seen
        seen.add(s.kind)
        before, prev_last = prev_last, s.last
        if not (first_of_kind and s.kind.startswith("c") and len(s.matched) >= MIN_SEG_READS):
            continue
        v0 = s.printed(s.first)
        want = v0 - 1                      # pages N.1 .. N.(v0-1) come just before
        room = s.first - before - 1        # pages there, read or not
        k = want - room
        if not (0 < k and want <= MAX_GAP):
            continue
        if any((s.kind, v) in r for r in num.reads.values() for v in range(1, v0)):
            continue                       # read somewhere else: not sure enough to say
        pr = span_label(s.kind, 1, want)
        if room == 0:
            txt = (f"Printed page{'s' if k > 1 else ''} {pr} {'are' if k > 1 else 'is'} missing: the "
                   f"chapter starts at {label(s.kind, v0)} on PDF page {s.first}.")
        else:
            txt = (f"{k} printed page{'s' if k > 1 else ''} seem{'' if k > 1 else 's'} to be missing before "
                   f"PDF page {s.first} (the chapter starts at {label(s.kind, v0)}; not found: {pr}).")
        out.append(Finding("missing", s.first, pr, txt,
                           tuple(range(before, s.first + 1)) if before else (s.first,), before=s.first))
    return out


def _inside(s: Segment, similar) -> list[Finding]:
    """Disorder inside one numbering stretch: pages whose own clear numbers
    run backwards (wrong order), numbers read twice (duplicates when the
    pictures agree, else probably a misread), and numbers never seen."""
    out: list[Finding] = []
    clean = s.clean
    vals = list(clean.values())
    count: dict[int, list[int]] = {}
    for p, v in clean.items():
        count.setdefault(v, []).append(p)
    misread = 0
    for v, ps in count.items():
        if len(ps) < 2:
            continue
        if similar(ps[0], ps[1]):
            out.append(Finding("duplicate", ps[1], label(s.kind, v),
                               f"PDF page {ps[1]} looks like a second copy of PDF page {ps[0]} "
                               f"(printed page {label(s.kind, v)}).", (ps[0], ps[1])))
        else:
            misread += len(ps) - 1
    # backwards steps between neighbouring pages, both numbers read once only
    bad = [p for p in range(s.first, s.last) if p in clean and p + 1 in clean
           and clean[p] > clean[p + 1] and clean[p] - clean[p + 1] <= 2 * NEAR
           and len(count[clean[p]]) == 1 and len(count[clean[p + 1]]) == 1]
    blocks: list[list[int]] = []
    for p in bad:
        if blocks and p <= blocks[-1][-1]:
            blocks[-1].append(p + 1)
        else:
            blocks.append([p, p + 1])
    for b in blocks:
        nums = ", ".join(label(s.kind, clean[p]) for p in b)
        out.append(Finding("out_of_order", b[0], nums,
                           f"PDF pages {b[0]}-{b[-1]} are in the wrong order (their printed numbers run {nums}).",
                           tuple(b), order=tuple(sorted(b, key=lambda p: clean[p]))))
    if vals:
        lo, hi = min(vals), max(vals)
        missing = sorted(set(range(lo, hi + 1)) - set(vals))
        unread = sum(1 for p in range(s.first, s.last + 1) if p not in clean)
        k = len(missing) - unread - misread
        if 0 < k <= MAX_GAP and missing:
            # each run of missing numbers at its own place (2.10 review #8: printed 5 and 12
            # missing gave one finding, and "Insert rescanned page" put both before page 5's place)
            runs: list[list[int]] = []
            for v in missing:
                if runs and v == runs[-1][-1] + 1:
                    runs[-1].append(v)
                else:
                    runs.append([v])
            sure = unread == 0 and misread == 0
            if not sure:
                runs = [missing]             # only roughly placed: one finding, as before
            for run in runs:
                where = [p for p in range(s.first, s.last + 1) if p in clean and clean[p] > run[0]]
                at = where[0] if where else s.last
                n = len(run) if sure else k
                pr = ", ".join(label(s.kind, v) for v in run) if len(run) <= 6 else span_label(s.kind, run[0], run[-1])
                if sure:
                    txt = (f"Printed page{'s' if n > 1 else ''} {pr} {'are' if n > 1 else 'is'} missing "
                           f"(near PDF page {at}).")
                else:
                    txt = f"{k} printed page{'s' if k > 1 else ''} seem{'' if k > 1 else 's'} to be missing near PDF page {at} (not found: {pr})."
                # only a sure single run says where the pages go; a rough guess offers no insert place
                together = missing == list(range(missing[0], missing[-1] + 1))
                out.append(Finding("missing", at, pr, txt, (at,), before=at if sure or together else 0))
    return out


def move_between(run: list[int], after: int, before: int) -> tuple:
    """The span from the run to the gap it belongs in, in the right order: the run's
    pages put between PDF pages `after` and `before`, every other page kept in order."""
    run = sorted(run)
    lo, hi = min(run[0], after + 1), max(run[-1], before - 1)
    rest = [p for p in range(lo, hi + 1) if p not in run]
    at = next((i for i, p in enumerate(rest) if p >= before), len(rest))
    return tuple(rest[:at] + run + rest[at:])


def _pp(pages: list[int]) -> str:
    return str(pages[0]) if len(pages) == 1 or pages[0] == pages[-1] else f"{pages[0]}-{pages[-1]}"
