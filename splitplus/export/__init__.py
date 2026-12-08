"""Export stage: one PDF per chapter / paper / marking scheme, written safely.

    from splitplus.export import export_book, ExportOptions
    result = export_book(plan, source_pdf, out_dir, ExportOptions(), progress, cancel, cleaner)
"""
from .exporter import (MANIFEST_NAME, ExportedFile, ExportResult, ExportStatus,
                       export_book)
from .options import PRESETS, ExportOptions, PaperLayout, Preset, PresetSpec

__all__ = ["export_book", "ExportOptions", "ExportResult", "ExportStatus", "ExportedFile",
           "PaperLayout", "Preset", "PresetSpec", "PRESETS", "MANIFEST_NAME"]
