import os
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[3]

SRC_DIR = PROJECT_ROOT / "src"

DATA_DIR = PROJECT_ROOT / "data"

REPORTS_DIR = PROJECT_ROOT / "reports"

DOCS_DIR = PROJECT_ROOT / "docs"

TESTS_DIR = PROJECT_ROOT / "tests"


def get_log_directory() -> Path:
    """Resolve the log directory without creating it."""
    custom = os.environ.get("BIST_RADAR_LOG_DIR")
    if custom is not None:
        directory = Path(custom).expanduser()
        if not directory.is_absolute():
            raise ValueError("Log directory must be an absolute path.")
        return directory

    if sys.platform == "win32":
        local = os.environ.get("LOCALAPPDATA")
        base = Path(local) if local else Path.home() / "AppData" / "Local"
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Logs"
    else:
        data_home = os.environ.get("XDG_DATA_HOME")
        base = Path(data_home) if data_home else Path.home() / ".local" / "share"

    if not base.is_absolute():
        raise ValueError("Application data directory must be an absolute path.")

    return base / "BistRadarAI" / "logs"
