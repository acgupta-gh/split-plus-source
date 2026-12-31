"""The heading wording of Indian textbooks and question banks, and a matcher
that tolerates OCR noise ("MULTIPLE- CHOICE Q0ESTIONS", "f ASSERTION-REASON
QUESTIONS WL").

Every line is reduced to its capital letters ("compact" form) and compared
with each known heading. A line counts only if it is MOSTLY the heading: a
sentence that merely contains "short answer" is not a heading.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache

from ..models import SubKind


@dataclass(frozen=True)
class Heading:
    kind: SubKind
    title: str          # shown in bookmarks
    short: str          # used in file names
    forms: tuple[str, ...]   # compact spellings (capital letters only)


# the length of each word of a compact form: "CHAPTERTEST" -> (7, 4)
_WORDS: dict[str, tuple[int, ...]] = {}
# the same form as a person writes it: "CASESTUDIES" -> "Case Studies"
SAID: dict[str, str] = {}


def _c(*words: str) -> tuple[str, ...]:
    out = []
    for w in words:
        parts = [re.sub(r"[^A-Z]", "", x) for x in w.upper().split()]
        out.append("".join(parts))
        _WORDS[out[-1]] = tuple(len(x) for x in parts if x)
        SAID.setdefault(out[-1], w)
    return tuple(out)


HEADINGS: tuple[Heading, ...] = (
    # --- objective
    Heading(SubKind.OBJECTIVE, "Multiple Choice Questions", "MCQs",
            _c("Multiple Choice Questions", "Multiple Choice Type Questions", "Multiple Choice",
               "MCQs", "MCQ Questions", "Multiple Choice Objective Questions")),
    Heading(SubKind.OBJECTIVE, "Objective Type Questions", "Objective",
            _c("Objective Type Questions", "Objective Questions", "Objective Type")),
    Heading(SubKind.OBJECTIVE, "Assertion-Reason Questions", "Assertion-Reason",
            _c("Assertion Reason Questions", "Assertion Reason Type Questions", "Assertion and Reason",
               "Assertion and Reason Questions", "Assertion Reason", "Assertion Reason Based MCQs",
               "Assertion Reason Based Questions")),
    Heading(SubKind.OBJECTIVE, "Statement Based Questions", "Statements",
            _c("Statement Questions", "Statement Based Questions", "Statement Type Questions")),
    Heading(SubKind.OBJECTIVE, "Fill in the Blanks", "Fill in the Blanks",
            _c("Fill in the Blanks", "Fill in the Blanks Questions")),
    Heading(SubKind.OBJECTIVE, "True or False", "True or False",
            _c("True or False", "True False Questions", "State True or False")),
    Heading(SubKind.OBJECTIVE, "Match the Following", "Matching",
            _c("Match the Following", "Matching Type Questions", "Match the Columns")),
    Heading(SubKind.OBJECTIVE, "Picture Based Questions", "Picture Based",
            _c("Picture Based Questions", "Picture Based")),
    Heading(SubKind.OBJECTIVE, "One Word Questions", "One Word",
            _c("One Word Questions", "One Word Answer Questions", "One Mark Questions")),
    # --- case studies
    Heading(SubKind.CASE_STUDY, "Case Based Questions", "Case-Based",
            _c("Case Based Questions", "Case Based Integrated Questions", "Case Study Based Questions",
               "Case Study Questions", "Case Studies", "Case Based", "Source Based Questions",
               "Passage Based Questions", "Contextual Questions",
               "Case Study Based Multiple Choice Questions", "Case Study Based MCQs", "Case Based MCQs")),
    # a part of its own since 30 Dec 2026 (his word): his books print both in one chapter
    Heading(SubKind.CASE_STUDY, "Competency Based Questions", "Competency-Based",
            _c("Competency Based Questions")),
    # --- exercises
    Heading(SubKind.EXERCISES, "Very Short Answer Questions", "Very Short Answer",
            _c("Very Short Answer Questions", "Very Short Answer Type Questions", "Very Short Answer",
               "Very Short Answer Type", "Very Short Question Answers")),
    Heading(SubKind.EXERCISES, "Short Answer Questions", "Short Answer",
            _c("Short Answer Questions", "Short Answer Type Questions", "Short Answer Type I Questions",
               "Short Answer Type II Questions", "Short Answer", "Short Answer Type",
               "Short Question Answers")),
    Heading(SubKind.EXERCISES, "Long Answer Questions", "Long Answer",
            _c("Long Answer Questions", "Long Answer Type Questions", "Long Answer", "Long Answer Type",
               "Essay Type Questions", "Long Question Answers")),
    Heading(SubKind.EXERCISES, "Practical Problems", "Practical Problems",
            _c("Practical Problems", "Numerical Questions", "Numerical Problems", "Practical Questions")),
    Heading(SubKind.EXERCISES, "Missing Value Questions", "Missing Value",
            _c("Missing Value Questions", "Missing Values Questions", "Missing Figure Questions",
               "Missing Figures Questions")),
    Heading(SubKind.EXERCISES, "Solved Problems", "Solved Problems",
            _c("Solved Problems", "Solved Examples", "Solved Questions", "Solved Numericals",
               "Solved Practicals")),
    Heading(SubKind.EXERCISES, "Problems for Revision", "Revision Problems",
            _c("Problems for Revision", "Questions for Revision", "Revision Problems")),
    Heading(SubKind.EXERCISES, "Practical Exercises", "Practicals",
            _c("Practical Exercises", "Practicals", "Practical Work")),
    Heading(SubKind.EXERCISES, "Previous Years' Questions", "Previous Years",
            _c("Previous Years Questions", "Previous Year Questions", "Previous Years Board Questions",
               "Questions from Previous Years", "Previous Years Examination Questions", "PYQs", "Board Examination Questions")),
    Heading(SubKind.EXERCISES, "Exercises", "Exercises",
            _c("Exercises", "Exercise", "Unsolved Questions", "Unsolved Problems", "Test Yourself",
               "Practice Questions", "Questions for Practice", "Self Assessment",
               "Unsolved Practicals", "Self Practice Questions",
               "Value Based Questions", "Revision Exercise", "Review Questions")),
    Heading(SubKind.EXERCISES, "HOTS Questions", "HOTS",
            _c("HOTS Questions", "Higher Order Thinking Skills", "Higher Order Thinking Skills Questions",
               "HOTS Higher Order Thinking Skills", "HOTS Higher Order Thinking Skills Questions",
               "HOTS and Application Based Questions")),
    Heading(SubKind.EXERCISES, "Chapter Test", "Test",
            _c("Chapter Test", "Revision Test", "Revision Test Paper", "Revision Test Papers",
               "Chapter Test Paper", "Test Your Knowledge", "Self Evaluation Test", "Self Assessment Test")),
    # --- revision / NCERT
    Heading(SubKind.REVISION, "NCERT Questions", "NCERT",
            _c("NCERT Questions", "NCERT Textbook Questions", "NCERT Textbook Questions Solved", "NCERT Exercises", "NCERT Solutions",
               "NCERT Corner", "NCERT Exemplar", "NCERT Exemplar Questions", "Questions from NCERT",
               "Textbook Questions", "NCERT Textbook Exercises", "Guidelines to NCERT Questions",
               "Textual Questions")),
    Heading(SubKind.REVISION, "Chapter at a Glance", "Revision",
            _c("Chapter at a Glance", "Quick Revision", "Revision Notes", "Key Points",
               "Points to Remember", "Summary", "Key Terms", "Revision of Key Points", "Quick Review",
               "Mind Map", "Concept Map", "Chapter Summary")),
    # --- theory
    Heading(SubKind.THEORY, "Theory", "Theory",
            _c("Theory", "Key Concepts", "Basic Concepts", "Chapter Overview")),
    # --- answers
    Heading(SubKind.ANSWERS, "Hints & Solutions", "Solutions",
            _c("Hints and Solutions", "Hints Solutions", "Answers and Solutions", "Answers Solutions",
               "Solutions", "Detailed Solutions", "Answers with Explanations")),
    Heading(SubKind.ANSWERS, "Answers", "Answers",
            _c("Answers", "Answer Key", "Answers to Objective Questions", "Answers to MCQs")),
    # --- project
    Heading(SubKind.PROJECT, "Project Work", "Project",
            _c("Project Work", "Project", "Projects", "Project Report")),
)

# Top-level headings: where a chapter / paper / marking scheme begins.
CHAPTER_WORDS = _c("Chapter", "Unit", "Lesson")
PAPER_WORDS = _c("Sample Question Paper", "Sample Paper", "Model Practice Paper", "Model Paper",
                 "Practice Paper", "Question Paper", "Mock Test", "Model Test Paper")
SCHEME_WORDS = _c("Marking Scheme", "Hints and Solutions", "Solutions", "Answers", "Answer Key")

_YEAR = re.compile(r"[0-9]{3}")   # a year or a sum on the line: a sentence, when the heading is only nearly read
_OCR_FIX = str.maketrans({"0": "O", "1": "I", "5": "S", "|": "I", "$": "S"})


def compact(text: str) -> str:
    """Capital letters only; digits OCR confuses with letters are read as letters."""
    return re.sub(r"[^A-Z]", "", (text or "").translate(_OCR_FIX).upper())


@lru_cache(maxsize=None)
def _letters(form: str) -> tuple[tuple[str, int], ...]:
    return tuple((c, form.count(c)) for c in dict.fromkeys(form))


def _at_most(form: str, line: str) -> int:
    """No more of form's letters than this can be found in line, in any order. Costs next to
    nothing beside contained(), which most lines of a page need not go through."""
    return sum(min(n, line.count(c)) for c, n in _letters(form))


def contained(form: str, line: str) -> tuple[float, int]:
    """(share of form's letters found in order in line, letters of line left over)."""
    if not form or not line:
        return 0.0, len(line)
    m = sum(b.size for b in SequenceMatcher(None, line, form, autojunk=False).get_matching_blocks())
    return m / len(form), len(line) - m


@dataclass(frozen=True)
class Match:
    heading: Heading
    score: float        # 0-1, how much of the heading was read
    extra: int          # letters on the line that are not the heading
    text: str           # the line as read

    form: int = 0       # letters in the heading's wording that was matched
    wording: str = ""   # that wording, letters only (SAID has it as words)

    @property
    def sure(self) -> bool:
        """Read well enough not to be asked about."""
        if self.extra > 4:
            return False
        return self.score >= 0.95 or (self.form >= LONG_FORM and self.score >= 0.85 and self.extra <= 3)

    @property
    def exact(self) -> bool:
        return self.score >= 0.999 and self.extra <= 2


def _needed(form: str) -> float:
    # short words must be read almost exactly; long ones tolerate OCR slips
    if len(form) <= 6:
        return 1.0
    if len(form) <= 10:
        return 0.9
    return 0.8


def _words_read(form: str, line: str) -> bool:
    """Every real word of the form was read, not only most of its letters.

    "Chapter 3 > Demand" holds the CHAPTER of "Chapter Test" and nothing of TEST;
    "Important Questions" holds the QUESTIONS of "Practice Questions" (12 Dec 2026:
    running heads and other headings became parts on the letters of one shared word)."""
    words = _WORDS.get(form, ())
    if len(words) < 2:
        return True
    got = [False] * len(form)
    for b in SequenceMatcher(None, line, form, autojunk=False).get_matching_blocks():
        for i in range(b.b, b.b + b.size):
            got[i] = True
    at, poor = 0, []
    for n in words:
        share = sum(got[at:at + n]) / n
        if n >= 4 and share < WORD_READ:
            poor.append((n, share))
        at += n
    if not poor:
        return True
    # "MULTIPLE Ctto~cB QUESTIONS": one long word smudged between two well-read ones
    n, share = poor[0]
    others = sum(got) - round(n * share)
    return (len(poor) == 1 and n >= 6 and share >= 0.5 and len(words) >= 3
            and others >= 0.95 * (len(form) - n))


WORD_READ = 0.65     # share of a word's letters that must have been read (TYPE as "Tlpe" is 0.75)
ONE_WORD_EXTRA = 3   # letters allowed beside a one-word or short heading: "Practicals on PPF" is not "Practicals"
POOR_EXTRA = 3       # letters allowed beside a heading that was itself badly read
SHORT_FORM = 11      # "Chapter Test" and shorter
LONG_FORM = 14       # a heading this long with a slip or two ("THINKING SKltts") is read, not doubtful

# the book's own short name after a heading, "(MCQs)", "(VSAQS)", "(SBQsl", "IMCQs)": not extra words
_ABBREVIATION = re.compile(r"[\s(\[{Il|]+[A-Za-z0-9$]{0,3}[A-Z0-9$][QUO][Ss5$][)\]}Il|]?(?!\w)")


_MARKS = re.compile(r"[(\[]\s*[0-9]{1,2}(?:\s*[x×X*]\s*[0-9]+\s*=?\s*[0-9]*)?\s*marks?(?:\s+each)?\s*[)\]]", re.I)  # "(1 mark each)"
_NUMBERED = re.compile(r"^\W*[0-9]{1,2}\s?[.·]\s?[0-9]{1,2}\s+|\s*[-–—]*\s*[0-9]{1,2}\s*$")  # "7.4 SOLVED...", "... PAPER - 1"


_ASIDE = re.compile(r"\s*[(\[][^()\[\]]{3,45}[)\]]?[\s.:;,]*$")     # "TEXTUAL QUESTIONS (Solved)", "... (3-4 marks, 60-100 words)"
_ANSWERS_OF = re.compile(r"\W*(answers?|answer key|solutions?|hints (?:and|&) solutions|hints)\s+(?:of|to|for)\s+(?:the\s+)?[^\w\s]?(.+)$", re.I)
_ASKED = re.compile(r"questions?|problems?|exercises?|MCQs?|tests?|papers?", re.I)


def answers_of(text: str) -> Match | None:
    """"ANSWERS OF COMPETENCY-BASED QUESTIONS", "Solutions for Practice Questions (Topic-1)": the
    answers to those questions, not the questions themselves (30 Dec 2026)."""
    m = _ANSWERS_OF.match(text)
    if m is None or len(text) > 60 or not (text.isupper() or m[2][:1].isupper()):
        return None
    rest = _ASIDE.sub("", _ABBREVIATION.sub(" ", m[2])).strip(" .:-")
    words = re.findall(r"[A-Za-z]+", rest)
    if re.search(r"[0-9]", rest) or not 1 <= len(words) <= 6 or not _ASKED.fullmatch(words[-1]) or not all(w[0].isupper() or len(w) <= 3 for w in words):
        return None             # "Solutions to the Problem of unemployment", "answers to these questions"
    title = "Hints & Solutions" if re.match(r"\W*(?:solutions?|hints)", text, re.I) else "Answers"
    h = next(x for x in HEADINGS if x.title == title)
    said = compact(text)
    return Match(h, 1.0, 0, text.strip(), len(said), said)


_BOARD = re.compile(r"\W*C\.?\s?B\.?\s?S\.?\s?E\.?\s+(?:board\s+|exam(?:ination)?\s+)?questions?\W*", re.I)


def _board_questions(text: str) -> Match | None:
    """"CBSE QUESTIONS", as it stands: with slips allowed, a badly read "Competency Based Questions" is one too."""
    if not _BOARD.fullmatch(text):
        return None
    h = next(x for x in HEADINGS if x.short == "Previous Years")
    return Match(h, 1.0, 0, text.strip(), len(compact(text)), compact(text))


@lru_cache(maxsize=8192)
def match_heading(text: str) -> Match | None:
    """The sub-section heading this line is, or None. Prefers the longest
    (most specific) wording: "Very Short Answer" over "Short Answer"."""
    text = text or ""
    if re.match(r"\W*(?:\S\W+)?scan\b", text, re.I):
        return None             # "Scan for Very Short Answer Questions": the line beside a QR code
    of = answers_of(text) or _board_questions(text)
    if of is not None:
        return of
    plain = _NUMBERED.sub("", _MARKS.sub("", text))
    best: Match | None = None
    for t in dict.fromkeys((plain, _ABBREVIATION.sub(" ", plain, count=1))):
        m = _match(compact(t), text.strip())
        if m is not None and (best is None or m.sure and not best.sure):
            best = m
    if best is None or not best.sure:   # what it says in brackets after a heading is not the heading
        short = _ASIDE.sub("", plain)
        if short != plain:
            m = _match(compact(short), text.strip())
            if m is not None and m.exact and m.form > SHORT_FORM:     # "Exercise (see page 12)" is a sentence
                best = m
    return best


def _match(line: str, text: str) -> Match | None:
    if len(line) < 3 or len(line) > 70 or "SUBJECTIVE" in line:     # not "objective"
        return None
    best: Match | None = None
    best_key = None
    for h in HEADINGS:
        for form in h.forms:
            if abs(len(line) - len(form)) > max(8, len(form)):
                continue
            most = _at_most(form, line)
            if most / len(form) < _needed(form) or len(line) - most > max(5, int(0.6 * len(form))):
                continue   # the same two refusals as below, before the slow comparison
            score, extra = contained(form, line)
            if score < _needed(form):
                continue
            if extra > max(5, int(0.6 * len(form))):
                continue   # the line says much more than the heading: a sentence
            if extra > ONE_WORD_EXTRA and (len(_WORDS.get(form, ())) == 1 or len(form) <= SHORT_FORM):
                continue
            if score < 0.9 and extra > POOR_EXTRA:
                continue   # "asset in real sense" is not "Assertion Reason"
            if score < 0.95 and extra > POOR_EXTRA and _YEAR.search(text):
                continue   # "March, 2026 on the following terms:" is not "Match the Following"
            if not _words_read(form, line):
                continue
            matched = score * len(form)
            # letters of the heading read, less a penalty for letters missing or extra
            key = matched - 0.5 * (len(form) - matched) - 0.3 * extra
            if best_key is None or key > best_key:
                best, best_key = Match(h, score, extra, text, len(form), form), key
    return best


def over_questions(text: str | None) -> bool:
    """The banner "QUESTIONS" that a book prints over the first of its question parts: no part of
    its own, but it goes with the heading under it."""
    return bool(text) and text.strip(" .:-–—").isupper() and compact(text) == "QUESTIONS"


NEARLY = 0.5         # of a long heading's letters, in order, in a line about as long


@lru_cache(maxsize=8192)
def nearly_heading(text: str) -> bool:
    """May this badly read line be one of the long headings (LONG_FORM)? A question to put to the
    page's picture, never an answer."""
    line = compact(text)
    for h in HEADINGS:
        for form in h.forms:
            if len(form) >= LONG_FORM and abs(len(line) - len(form)) <= 4 and _at_most(form, line) / len(form) >= NEARLY \
                    and contained(form, line)[0] >= NEARLY:
                return True
    return False


def starts_like(text: str, forms: tuple[str, ...], max_extra: int = 40) -> float:
    """How well a line begins with one of forms ("CHAPTER 3 ..."): 0-1."""
    line = compact(text)
    best = 0.0
    for form in forms:
        head = line[: len(form) + 3]
        if _at_most(form, head) / len(form) < _needed(form):
            continue
        score, _ = contained(form, head)
        if score >= _needed(form) and len(line) - len(form) <= max_extra:
            best = max(best, score)
    return best


def title_score(text: str, title: str) -> float:
    """How much of a section's title (at least its first 20 letters) the line holds."""
    t = compact(title)[:20]
    if len(t) < 6:
        return 0.0
    line = compact(text)
    if not line:
        return 0.0
    score, extra = contained(t, line)
    return score if extra <= len(t) + 30 else 0.0
