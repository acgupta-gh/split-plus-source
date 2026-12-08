"""Text recognition for Split+ through Windows' built-in OCR (Windows.Media.Ocr).

    from splitplus.ocr import ocr_image, ocr_page_strip, OcrUnavailable
    result = ocr_page_strip(page)          # top 15% of a PyMuPDF page, 150 dpi
    for line in result.lines:
        print(line.height, line.text)

Call from a worker thread, never the UI thread (see windows.py).
"""
from .types import OcrLine, OcrResult, OcrWord
from .windows import OcrUnavailable, engine_language, max_image_dimension, ocr_image, ocr_page_strip

__all__ = [
    "OcrLine",
    "OcrResult",
    "OcrUnavailable",
    "OcrWord",
    "engine_language",
    "max_image_dimension",
    "ocr_image",
    "ocr_page_strip",
]
