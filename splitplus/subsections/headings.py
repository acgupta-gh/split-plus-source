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

from ..models import SubKind


@dataclass(frozen=True)
class Heading:
    kind: SubKind
    title: str          # shown in bookmarks
    short: str          # used in file names
    forms: tuple[str, ...]   # compact spellings (capital letters only)


def _c(*words: str) -> tuple[str, ...]:
    return tuple(re.sub(r"[^A-Z]", "", w.upper()) for w in words)


HEADINGS: tuple[Heading, ...] = (
    # --- objective
    Heading(SubKind.OBJECTIVE, "Multiple Choice Questions", "MCQs",
            _c("Multiple Choice Questions", "Multiple Choice Type Questions", "Multiple Choice",
               "MCQs", "MCQ Questions", "Multiple Choice Objective Questions")),
    Heading(SubKind.OBJECTIVE, "Objective Type Questions", "Objective",
            _c("Objective Type Questions", "Objective Questions", "Objective Type")),
    Heading(SubKind.OBJECTIVE, "Assertion-Reason Questions", "Assertion-Reason",
            _c("Assertion Reason Questions", "Assertion Reason Type Questions", "Assertion and Reason",
               "Assertion and Reason Questions", "Assertion Reason")),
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
               "Passage Based Questions", "Competency Based Questions")),
    # --- exercises
    Heading(SubKind.EXERCISES, "Very Short Answer Questions", "Very Short Answer",
            _c("Very Short Answer Questions", "Very Short Answer Type Questions", "Very Short Answer")),
    Heading(SubKind.EXERCISES, "Short Answer Questions", "Short Answer",
            _c("Short Answer Questions", "Short Answer Type Questions", "Short Answer Type I Questions",
               "Short Answer Type II Questions", "Short Answer")),
    Heading(SubKind.EXERCISES, "Long Answer Questions", "Long Answer",
            _c("Long Answer Questions", "Long Answer Type Questions", "Long Answer",
               "Essay Type Questions")),
    Heading(SubKind.EXERCISES, "Practical Problems", "Practical Problems",
            _c("Practical Problems", "Numerical Questions", "Numerical Problems", "Practical Questions")),
    Heading(SubKind.EXERCISES, "Solved Problems", "Solved Problems",
            _c("Solved Problems", "Solved Examples", "Solved Questions", "Solved Numericals")),
    Heading(SubKind.EXERCISES, "Problems for Revision", "Revision Problems",
            _c("Problems for Revision", "Questions for Revision", "Revision Problems")),
    Heading(SubKind.EXERCISES, "Practical Exercises", "Practicals",
            _c("Practical Exercises", "Practicals", "Practical Work")),
    Heading(SubKind.EXERCISES, "Previous Years' Questions", "Previous Years",
            _c("Previous Years Questions", "Previous Year Questions", "Previous Years Board Questions",
               "Questions from Previous Years", "Previous Years Examination Questions", "PYQs")),
    Heading(SubKind.EXERCISES, "Exercises", "Exercises",
            _c("Exercises", "Exercise", "Unsolved Questions", "Unsolved Problems", "Test Yourself",
               "Chapter Test", "Practice Questions", "Questions for Practice", "Self Assessment",
               "Higher Order Thinking Skills", "HOTS Questions", "Value Based Questions",
               "Revision Exercise", "Review Questions")),
    # --- revision / NCERT
    Heading(SubKind.REVISION, "NCERT Questions", "NCERT",
            _c("NCERT Questions", "NCERT Textbook Questions", "NCERT Exercises", "NCERT Solutions",
               "NCERT Corner", "NCERT Exemplar", "NCERT Exemplar Questions", "Questions from NCERT",
               "Textbook Questions", "NCERT Textbook Exercises")),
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

_OCR_FIX = str.maketrans({"0": "O", "1": "I", "5": "S", "|": "I", "$": "S"})


def compact(text: str) -> str:
    """Capital letters only; digits OCR confuses with letters are read as letters."""
    return re.sub(r"[^A-Z]", "", (text or "").translate(_OCR_FIX).upper())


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


def match_heading(text: str) -> Match | None:
    """The sub-section heading this line is, or None. Prefers the longest
    (most specific) wording: "Very Short Answer" over "Short Answer"."""
    line = compact(text)
    if len(line) < 3 or len(line) > 70:
        return None
    best: Match | None = None
    best_key = None
    for h in HEADINGS:
        for form in h.forms:
            if abs(len(line) - len(form)) > max(8, len(form)):
                continue
            score, extra = contained(form, line)
            if score < _needed(form):
                continue
            if extra > max(5, int(0.6 * len(form))):
                continue   # the line says much more than the heading: a sentence
            matched = score * len(form)
            # letters of the heading read, less a penalty for letters missing or extra
            key = matched - 0.5 * (len(form) - matched) - 0.3 * extra
            if best_key is None or key > best_key:
                best, best_key = Match(h, score, extra, text.strip()), key
    return best


def starts_like(text: str, forms: tuple[str, ...], max_extra: int = 40) -> float:
    """How well a line begins with one of forms ("CHAPTER 3 ..."): 0-1."""
    line = compact(text)
    best = 0.0
    for form in forms:
        head = line[: len(form) + 3]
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
