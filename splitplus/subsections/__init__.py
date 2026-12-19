"""Parts inside chapters (MCQs, Short Answer, Answers...) and part-page starts.

    from splitplus.subsections import find_subsections
    plan = find_subsections(pdf_path, plan, progress, cancel)   # worker thread only

scan_subsections() does the same and also returns timings and counts.
"""
from .apart import find_subsections_apart
from .finder import CANCEL_NOTE, SubsectionScan, find_subsections, scan_subsections
from .headings import HEADINGS, Heading, match_heading

__all__ = ["find_subsections", "find_subsections_apart", "scan_subsections", "SubsectionScan", "CANCEL_NOTE",
           "HEADINGS", "Heading", "match_heading"]
