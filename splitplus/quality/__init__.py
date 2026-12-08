"""Page quality for Split+ 2.0: find blank, turned, tilted and dirty pages.

Public API:
    inspect_book(pdf_path, progress=None, cancel=None, workers=None,
                 orientation_hint=None) -> QualityReport
        Runs in the background after the chapter plan shows. Returns per-page
        measurements, the safe fixes to apply automatically (PageFix list:
        ROTATE / DROP_BLANK / CLEAN, each undoable) and the short "Needs you"
        list. Cancelling returns a partial report with cancelled=True.
        With audit=True (default) it also reads the printed page numbers
        (report.page_labels, label_of, pdf_page_of), finds missing /
        duplicate / wrong-order pages and bad scans (cut off, blurry, faint,
        half-scanned, shadowed), and fills report.rescan (RescanItem list).
        A password-protected PDF returns locked=True and one note.
    write_rescan_list(report, path) -> Path
        The rescan list as .csv or a short text file (temp then rename).
    clean_page(img) -> img
        The CLEAN fix, for the export stage's `cleaner` hook: uint8 gray or BGR
        in, same shape and type out; straightens small tilts, whitens black
        scanner borders, evens out grey paper/ink. Never crops.

Rotation fixes are CLOCKWISE degrees to add to the page (PyMuPDF's
page.set_rotation((page.rotation + deg) % 360)).
"""
from .clean import clean_page
from .book import NeedsYou, QualityReport, RescanItem, default_workers, inspect_book
from .audit import write_rescan_list
from .page import PageMetrics

__all__ = ["inspect_book", "clean_page", "QualityReport", "NeedsYou", "RescanItem", "PageMetrics",
           "default_workers", "write_rescan_list"]
