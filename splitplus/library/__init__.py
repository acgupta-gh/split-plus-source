"""Book library: split history, duplicate-book warning, whole-folder scan, COC names.

No Qt here; the screens call these (from a worker thread for scan_folder):

    from splitplus.library import (check_book, scan_folder, parse_coc_name,
                                   coc_export_target, default_library)

    info = check_book(path, current_list)          # DuplicateInfo | None; .message is the line to show
    result = scan_folder(folder, cancel=..., progress=...)   # ScanResult; iterate for ScanEntry
    out_dir, opts = coc_export_target(pdf, out_root, mirror_tree=True, options=opts)
    export_book(plan, pdf, out_dir, opts, ...)
    default_library().record_split(pdf, result.book_dir, len(result.files), plan.fingerprint)

Chapter folders (the same chapter from several books): see chapters.py.
"""
from .chapters import (BookChapter, BookReadError, ChapterGroup, ChapterMap,
                       ChapterMaps, CollectResult, GroupMember, MergeResult,
                       SplitBook, book_subject, collect_chapter_folders,
                       merge_chapter, normalise_title, read_split_book,
                       suggest_groups, title_similarity)
from .coc import (TYPE_NAMES, CocInfo, coc_export_target, coc_output_dir,
                  parse_coc_name, sort_key)
from .duplicates import DuplicateInfo, DupKind, check_book
from .history import Library, SplitRecord, default_library
from .identity import Signature, identify, is_cloud_only
from .scan import NOT_DOWNLOADED, ScanEntry, ScanResult, scan_folder

__all__ = [
    "CocInfo", "parse_coc_name", "sort_key", "coc_output_dir", "coc_export_target", "TYPE_NAMES",
    "DuplicateInfo", "DupKind", "check_book",
    "Library", "SplitRecord", "default_library",
    "Signature", "identify", "is_cloud_only",
    "ScanEntry", "ScanResult", "scan_folder", "NOT_DOWNLOADED",
    "SplitBook", "BookChapter", "BookReadError", "read_split_book", "book_subject",
    "ChapterGroup", "GroupMember", "suggest_groups", "normalise_title", "title_similarity",
    "ChapterMap", "ChapterMaps", "CollectResult", "collect_chapter_folders",
    "MergeResult", "merge_chapter",
]
