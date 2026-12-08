import os
from pathlib import Path


def data_dir():
    return Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share")) / "ElectroLab Studio"
