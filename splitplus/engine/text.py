"""Text helpers and heading patterns shared by the chapter finder.

His scans carry noisy, often letter-spaced text ("S a m p l e  P a p e r"),
from a hidden OCR layer or from Windows OCR. Patterns therefore run on a
"dense" form: lower case with every space removed.
"""
from __future__ import annotations

import difflib
import re

DASH = "\\-\u2010\u2011\u2012\u2013\u2014\u2212~"


def dense(s: str) -> str:
    """Lower case, no whitespace: robust to letter-spaced text layers."""
    return re.sub(r"\s+", "", s).lower()


def letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def readable(s: str) -> str:
    """Undo letter spacing ('S a m p l e  P a p e r' -> 'Sample Paper')."""
    s = s.replace("\t", "  ").strip()
    toks = s.split()
    if not toks:
        return ""
    singles = sum(1 for t in toks if len(t) <= 2)
    if singles / len(toks) < 0.6:
        return re.sub(r"\s+", " ", s)
    pieces = re.split(r"\s{2,}", s)
    return " ".join(p.replace(" ", "") for p in pieces if p.strip())


def lead_strip(s: str) -> str:
    return re.sub(r"^[^0-9A-Za-z]+", "", s)


def clean_title(s: str, limit: int = 90) -> str:
    s = re.sub(r"\s+", " ", s)
    # a contents line's page range read into the next title ('20.1-20.32 Project Work')
    s = re.sub(r"^\W*\d{1,2}\s?[.,]\s?\d{1,3}\s*[" + DASH + r"]\s*\d{1,2}\s?[.,]\s?\d{1,3}\s+(?=[A-Za-z])", "", s)
    # ... and one after it, lettered, as a RANGE ('Past Examination Questions P.E.1-P.E.76',
    # 'A.1-A.12', cut short to 'P.E.1-P'): letters with dots, a page number, a dash, then the
    # range's end. Without a dash it stays: 'Depreciation as per A.S. 6', 'N.P.O. II' are names.
    s = re.sub(r"\s+(?:[A-Z]\.\s?){1,3}[0-9]{1,3}\s*[" + DASH + r"]\s*(?:[A-Z]\.?\s?){0,3}[0-9lI]{0,3}\s*$", "", s)
    s = re.sub(r"\s+(?:[A-Z]\.\s?){1,3}l\s*[" + DASH + r"]\s*(?:[A-Z]\.?\s?){1,3}[0-9]{0,3}\s*$", "", s)
    s = lead_strip(s).strip(" .:-_|~")
    return s[:limit]


def roman_appendix(title: str) -> str:
    """'Appendix ll: Answers' -> 'Appendix II: Answers': the capital I read as l."""
    return re.sub(r"^(Appendix\s+)([lI|]{1,3})(?=\s*(?:[:.\-]|$))", lambda m: m.group(1) + "I" * len(m.group(2)),
                  title, flags=re.IGNORECASE)


def similar(a: str, b: str, ratio: float = 0.8) -> bool:
    """Fuzzy equality of two dense / letter keys (OCR noise, truncation)."""
    if not a or not b:
        return False
    if a == b:
        return True
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    if len(short) >= 8 and long_.startswith(short[: max(8, int(len(short) * 0.9))]):
        return True
    if abs(len(a) - len(b)) > 0.35 * max(len(a), len(b)):
        return False
    sm = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sm.quick_ratio() >= ratio and sm.ratio() >= ratio


ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10,
         "xi": 11, "xii": 12, "xiii": 13, "xiv": 14, "xv": 15}


def to_int(tok: str) -> int | None:
    tok = tok.strip().lower().replace("o", "0").replace("l", "1") if re.fullmatch(r"[0-9ol]{1,3}", tok.strip().lower()) else tok.strip().lower()
    if tok.isdigit():
        return int(tok)
    return ROMAN.get(tok)


# ---------------------------------------------------------------------------
# heading patterns (on dense text)

RE_CHAPTER = re.compile(r"^.{0,3}?(?:chap[tl]er|chap\.|lesson)[-:.]?((?:\d|[ol](?=\d)){1,2}|[ivx]{1,4}(?![a-z]))?")
# "CH-2 PRINCIPLES OF MANAGEMENT", "Ch. IV Money": the word chapter cut to "Ch", always followed by
# its number (read on the readable text: in dense text the roman "I" runs into the title)
RE_CH_ABBR = re.compile(r"^\W{0,3}[Cc][Hh]\s?[-.:]\s?([1-9]\d?|[IVX]{1,4}|[Il1])(?!\s*[-:.]?\s*[Mm]arks?\b)(?=\s+[A-Za-z]{3}|\s*[-:.]\s*[A-Za-z]{3}|\s*$)")
RE_UNIT = re.compile(r"^.{0,2}?(?:unit|module)[-:.\u2010-\u2014\u2212]?(\d{1,2}|[ivx]{1,4})(?![a-z0-9])")
RE_PART = re.compile(r"^.{0,2}?part[-:.'\"‘’]*([a-f]|\d|[ivx]{1,3})(?![^\W\d_]{2})")
RE_PAPER = re.compile(
    r"^.{0,12}?(?:cbse|isc|icse|u-?like)?(?:sample|model|practice|mock|specimen|solved|unsolved|board|"
    r"annual|examination|exam|pre-?board|selfassessment|test|question)(?:question|test|exam|practice)?"
    r"papers?(?![a-z]{3})"
    # "Model Test 3", "Practice Test 2": a test is a paper only with one of these words
    r"|^.{0,12}?(?:model|mock|practice|pre-?board|board)tests?(?![a-z]{3})")
RE_EXAM_BODY = re.compile(
    r"^.{0,6}?(?:kendriya|navodaya|commonannual|annualexamination|halfyearly|half-yearly|pre-?board|"
    r"sessionending|term-?end|finalexamination|schoolexamination|cbseexamination|boardexamination|"
    r"examinationpaper|annualexam)")
RE_REGION_YEAR = re.compile(r"^.{0,3}?(?:delhi|allindia|foreign|outsidedelhi|abroad|compartment)"
                            r"(?:(?:set-?\d)?\(?\d{4}|-?set-?\d{1,2}$)")    # 'Delhi Set-1 2019', 'Delhi - Set-1'
RE_PAPER_START = re.compile(r"^.{0,4}?(?:timeallowed|time:\d|time-\d|maximummarks|max\.?marks|"
                            r"generalinstructions)")
# the cover block of a board-style question paper: "Series ARSP/02 Set ~ 2",
# "Roll No.", "Q.P. Code 15/2/2", "Code No. 67/1/1"
RE_COVER_WORD = re.compile(r"(?:^.{0,3}?series[a-z]{0,6}[/\-:]?[a-z]{0,6}[/\-:]?\d|^.{0,3}?series(?:[a-z]{2,6})?code|"
                           r"q\.?p\.?code|questionpapercode|rollno|codeno\.?\d|^.{0,3}?set[~\-:]?\d)")
# a numbered sub-section heading ("2.3 Presentation of Data"): it sits inside its chapter
RE_SUBNUM = re.compile(r"^\W{0,2}(\d{1,2})\s?\.\s?(\d{1,2})(?!\d)\s*[.:)\-]?\s*[A-Za-z]")
RE_SCHEME = re.compile(r"^.{0,6}?(?:markingscheme|markingschme|valuepoints|answerkey|"
                       r"(?:detailed)?(?:solutions?|a?nswers?|hints?|explanations?)"
                       r"(?:(?:of|to|for)(?:the)?(?:sample|model|practice|question|examination|cbse|paper|self)|$|[:\-]?$|\(|and))")
RE_SCHEME_WORD = re.compile(r"^.{0,6}?(?:markingscheme|markingschme|valuepoints|answerkey)")
RE_FRONT = re.compile(r"^.{0,4}?(?:contents|tableofcontents|syllabus|coursestructure|structure|preface|foreword|"
                      r"suggestedquestionpaperdesign|questionpaperdesign|designofquestionpaper|blueprint|"
                      r"latestsyllabus|copyright|acknowledg)")
RE_BACK = re.compile(r"^.{0,4}?(?:appendix|appendices|glossary|bibliography|logtables?|index$)")
RE_OPENER_MARK = re.compile(r"(?:learningobjectives|afterstudyingthischapter|cruxofthechapter|"
                            r"chapteroverview|inthischapter|thischapterwould|chapteratagl|chapterata|"
                            r"learningoutcomes|syllabus:|topicscovered|conceptmap|basicconcepts)")
RE_NUMTITLE = re.compile(r"^(?:(\d{1,2})|1\s?[oO0])\s*[.:)]?\s+([A-Z][A-Za-z&,'’ ]*(?:[-:][A-Za-z ][A-Za-z&,'’ ]*)*[A-Za-z])\W*$")
RE_NUM_ONLY = re.compile(r"^\W{0,2}(\d{1,2})\W{0,2}$")
RE_CONTENTS_WORD = re.compile(r"^.{0,4}?(?:contents|content|index|tableofcontents|syllabuscontents)(?![a-z]{3})")


def number_in(d: str) -> int | None:
    """The heading's own number ('samplequestionpaper-3' -> 3, 'solvedpaper-2021-22' -> None)."""
    m = re.search(r"(?:paper|chapter|chap\.|part|unit|test|set|no\.?|lesson)[-:.#]?(\d{1,2}|[ivx]{1,4})(?![0-9a-z])", d)
    if m:
        return int(m.group(1)) if m.group(1).isdigit() else ROMAN.get(m.group(1))
    for m in re.finditer(r"(?<![0-9])(\d{1,2})(?![0-9])", d):
        before = d[max(0, m.start() - 5):m.start()]
        if re.search(r"\d{4}[-/]$", before) or re.search(r"\d[-/]$", before):
            continue          # the "22" of "2021-22"
        return int(m.group(1))
    return None


def norm_heading(d: str) -> str:
    """A dense row made ready for the heading patterns: quotes gone, junk tail cut."""
    d = re.sub(r"['\"‘’`]", "", d)
    d = re.sub(r"[^a-z0-9)]+$", "", d)
    return lead_strip(d)


# headings that sit INSIDE a chapter: never a chapter start on their own
# (searched in letters only, so "solution" must not match inside "Dissolution")
RE_INNER = re.compile(r"(question|answer|exercise|mcq|hots|(?<!dis)(?<!^re)solution|illustration|example|summary|"
                      r"pointstoremember|keyterms|keypoints|activity|assessment|casebased|objective|"
                      r"numerical|worksheet|recap|doityourself|practice|revision|glance|important|"
                      r"formulae|checklist|testyourself|competency|assertion|sourcebased|valuebased|"
                      r"multiplechoice|fillin|trueorfalse|matchthe|project|viva|notes$|tips|map$|maps$)")
