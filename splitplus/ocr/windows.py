"""Windows' built-in OCR (Windows.Media.Ocr) through the pywinrt bindings.

Why this engine: on his books a 15% top strip reads in about 0.1 s with the
same text RapidOCR gave in 3-4 s (CLAUDE.md, Measurements), and it ships with
Windows, so nothing big goes into the installer.

How it works, and the traps:
- The pixels go straight from the numpy array into a SoftwareBitmap
  (create_copy_from_buffer accepts Python bytes). No temp file, no PNG
  encode; the PowerShell recipe's StorageFile trap does not arise.
- RecognizeAsync is awaited with the async operation's blocking .get(). That
  is correct ONLY off the UI thread: a Qt UI thread is a single-threaded COM
  apartment, where a blocking wait is not allowed. Call from a worker thread
  (QThreadPool / ThreadPoolExecutor). The wait releases the GIL, so threads
  run in parallel.
- Engines are created once per (thread, language) and reused. The language is
  chosen once per process: the user's profile languages, else English.
- Images larger than OcrEngine.MaxImageDimension (10000 px on Windows 11) are
  shrunk to fit; boxes are scaled back to the caller's pixels.
"""
from __future__ import annotations

import threading
import time

import numpy as np

from ..log import get_logger
from .types import OcrLine, OcrResult, OcrWord

log = get_logger(__name__)


class OcrUnavailable(RuntimeError):
    """Windows OCR cannot run on this PC; the message says why in plain words."""


_lock = threading.Lock()
_default_lang: str | None = None     # chosen once per process
_local = threading.local()           # per-thread engine cache: {lang: OcrEngine}
_winrt = None                        # the imported pywinrt namespaces, once


def _api():
    """Import pywinrt once. Raises OcrUnavailable if it is missing."""
    global _winrt
    if _winrt is None:
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
            from winrt.windows.media.ocr import OcrEngine
        except Exception as ex:  # ImportError, or an old Windows without the API
            log.error("windows ocr import failed", exc_info=True)
            raise OcrUnavailable(
                "Windows text recognition is not available: the Windows OCR "
                "component could not be loaded on this PC."
            ) from ex
        _winrt = (OcrEngine, SoftwareBitmap, BitmapPixelFormat, Language)
    return _winrt


def max_image_dimension() -> int:
    OcrEngine = _api()[0]
    return int(OcrEngine.max_image_dimension)


def _pick_default_language() -> str:
    """Once per process: the user's profile language if OCR supports it, else English."""
    global _default_lang
    with _lock:
        if _default_lang is not None:
            return _default_lang
        OcrEngine, _, _, Language = _api()
        eng = OcrEngine.try_create_from_user_profile_languages()
        tag = eng.recognizer_language.language_tag if eng is not None else ""
        if not tag:
            for cand in ("en-US", "en-GB", "en-IN", "en"):
                if OcrEngine.is_language_supported(Language(cand)):
                    tag = cand
                    break
        if not tag:
            installed = [l.language_tag for l in OcrEngine.available_recognizer_languages]
            log.error("no windows ocr language", extra={"installed": installed})
            raise OcrUnavailable(
                "Windows text recognition has no language pack for your languages "
                "or for English. Add English in Settings > Time & language > "
                "Language & region, including its optical character recognition part."
            )
        _default_lang = tag
        log.info("windows ocr ready", extra={"language": tag,
                                             "max_dim": int(OcrEngine.max_image_dimension)})
        return tag


def engine_language() -> str:
    """The language tag the default engine reads (for logs and diagnostics)."""
    return _pick_default_language()


def _engine(lang: str | None):
    tag = lang or _pick_default_language()
    cache = getattr(_local, "engines", None)
    if cache is None:
        cache = _local.engines = {}
    eng = cache.get(tag)
    if eng is None:
        OcrEngine, _, _, Language = _api()
        language = Language(tag)
        if not OcrEngine.is_language_supported(language):
            raise OcrUnavailable(
                f"Windows text recognition has no language pack for '{tag}'. "
                "Add it in Settings > Time & language > Language & region."
            )
        eng = OcrEngine.try_create_from_language(language)
        if eng is None:
            raise OcrUnavailable(f"Windows text recognition could not start for '{tag}'.")
        cache[tag] = eng
    return eng, tag


def _to_bitmap(img: np.ndarray):
    """numpy uint8 gray (H,W), BGR (H,W,3) or BGRA (H,W,4) -> SoftwareBitmap."""
    _, SoftwareBitmap, BitmapPixelFormat, _ = _api()
    h, w = img.shape[:2]
    if img.ndim == 2:
        fmt, data = BitmapPixelFormat.GRAY8, img
    elif img.ndim == 3 and img.shape[2] == 3:
        data = np.empty((h, w, 4), np.uint8)
        data[..., :3] = img
        data[..., 3] = 255
        fmt = BitmapPixelFormat.BGRA8
    elif img.ndim == 3 and img.shape[2] == 4:
        fmt, data = BitmapPixelFormat.BGRA8, img
    else:
        raise ValueError(f"ocr_image needs a gray, BGR or BGRA image, got shape {img.shape}")
    data = np.ascontiguousarray(data)
    return SoftwareBitmap.create_copy_from_buffer(data.tobytes(), fmt, w, h)


def _shrink_to_fit(img: np.ndarray, limit: int) -> tuple[np.ndarray, float]:
    h, w = img.shape[:2]
    big = max(h, w)
    if big <= limit:
        return img, 1.0
    import cv2

    f = limit / big
    small = cv2.resize(img, (max(1, int(w * f)), max(1, int(h * f))), interpolation=cv2.INTER_AREA)
    return small, f


AGAIN = (0.1, 0.5)      # seconds to wait before the second and the third try


def _recognize(eng, img: np.ndarray):
    """Windows can fail to read a picture it reads well a moment later (a busy PC):
    tried three times before the failure counts."""
    for wait in AGAIN:
        try:
            return eng.recognize_async(_to_bitmap(img)).get()
        except Exception as ex:
            log.warning("ocr failed; trying again", extra={"error": f"{type(ex).__name__}: {ex}"})
            time.sleep(wait)
    return eng.recognize_async(_to_bitmap(img)).get()


def ocr_image(img: np.ndarray, lang: str | None = None) -> OcrResult:
    """Read the text in a uint8 gray or BGR image. Boxes are in img's pixels.

    lang: a BCP-47 tag such as "en-US"; None means the process default.
    Raises OcrUnavailable when Windows OCR or the language pack is missing.
    """
    if not isinstance(img, np.ndarray) or img.dtype != np.uint8:
        raise ValueError("ocr_image needs a numpy uint8 image")
    h, w = img.shape[:2]
    eng, tag = _engine(lang)
    if h < 1 or w < 1:
        return OcrResult(width=w, height=h, language=tag)

    work, f = _shrink_to_fit(img, max_image_dimension())
    t0 = time.perf_counter()
    res = _recognize(eng, work)
    back = 1.0 / f

    lines = []
    for ln in res.lines:
        words = []
        for wd in ln.words:
            r = wd.bounding_rect
            words.append(OcrWord(wd.text, r.x * back, r.y * back, r.width * back, r.height * back))
        if not words:
            continue
        x0 = min(wd.x for wd in words)
        y0 = min(wd.y for wd in words)
        x1 = max(wd.x + wd.w for wd in words)
        y1 = max(wd.y + wd.h for wd in words)
        lines.append(OcrLine(ln.text, tuple(words), x0, y0, x1 - x0, y1 - y0))

    angle = res.text_angle
    out = OcrResult(tuple(lines), w, h, float(angle) if angle is not None else None, tag)
    if f != 1.0:
        log.info("ocr image shrunk", extra={"w": w, "h": h, "factor": round(f, 3),
                                             "ms": round((time.perf_counter() - t0) * 1000)})
    return out


def ocr_page_strip(page, top_fraction: float = 0.15, dpi: int = 150,
                   lang: str | None = None) -> OcrResult:
    """OCR the top `top_fraction` of a PyMuPDF page rendered in gray at `dpi`.

    Boxes are in the strip's pixels; divide by dpi/72 for PDF points from the
    page's top-left. result.dpi carries the dpi used.
    """
    import pymupdf

    if not 0 < top_fraction <= 1:
        raise ValueError("top_fraction must be in (0, 1]")
    r = page.rect
    clip = pymupdf.Rect(r.x0, r.y0, r.x1, r.y0 + r.height * top_fraction)
    pix = page.get_pixmap(dpi=dpi, clip=clip, colorspace=pymupdf.csGRAY, alpha=False)
    img = np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.stride)[:, : pix.width]
    res = ocr_image(img, lang)
    return OcrResult(res.lines, res.width, res.height, res.angle, res.language, float(dpi))
