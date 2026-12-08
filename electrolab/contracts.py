from importlib.metadata import entry_points
from pathlib import Path
import sys
from .userdata import data_dir
from typing import Protocol, TypeVar

from .model import PlotStyle


class DataImporter(Protocol):
    id: str

    def matches(self, path: Path) -> bool: ...

    def read(self, path: Path, **options): ...


Input = TypeVar("Input", contravariant=True)
Result = TypeVar("Result", covariant=True)
PlotInput = TypeVar("PlotInput", contravariant=True)


class AnalysisPlugin(Protocol[Input, Result]):
    id: str

    def run(self, data: Input, **parameters) -> Result: ...


class PlotTemplate(Protocol):
    id: str

    def build(self, **parameters) -> PlotStyle: ...


class PlotBackend(Protocol[PlotInput]):
    id: str

    def export(self, data: PlotInput, style: PlotStyle, directory: Path) -> dict: ...


def load_plugins(group: str) -> dict:
    if group not in {"importers", "analysis", "templates", "backends"}:
        raise ValueError(f"Unknown plugin group {group}")
    plugins = {}
    external = str(data_dir() / "plugins")
    if Path(external).is_dir() and external not in sys.path:
        sys.path.append(external)
    for entry in entry_points(group=f"electrolab.{group}"):
        if entry.name in plugins:
            raise ValueError(f"Duplicate plugin entry point: {entry.name}")
        plugins[entry.name] = entry.load()()
    return plugins
