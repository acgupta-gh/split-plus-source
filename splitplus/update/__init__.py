"""Split+ updater: check the feed, download and verify, hand over to the installer.

No Qt in this package; the screens call it through `Job` (a worker thread).
"""
from .client import (CheckResult, CheckStatus, DownloadResult, DownloadStatus, InstallResult,
                     InstallStatus, Job, check, download, install, installer_args, launch_report,
                     prune_downloads, verify_file)
from .config import CONFIG_KEY, DEFAULT_FEED_URL, ENV_VAR, feed_url
from .manifest import BadManifest, Manifest, is_newer, parse_manifest, parse_version

__all__ = [
    "CheckResult", "CheckStatus", "DownloadResult", "DownloadStatus", "InstallResult", "InstallStatus",
    "Job", "check", "download", "install", "installer_args", "launch_report", "prune_downloads",
    "verify_file", "CONFIG_KEY", "DEFAULT_FEED_URL", "ENV_VAR", "feed_url", "BadManifest", "Manifest",
    "is_newer", "parse_manifest", "parse_version",
]
