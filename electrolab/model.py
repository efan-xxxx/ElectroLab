from dataclasses import dataclass
from pathlib import Path
import math
import re


class DataError(ValueError):
    """An experiment input needs user attention."""


@dataclass(frozen=True)
class Sample:
    identifier: str
    name: str
    experiment: str = "XRD"
    parameters: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Source:
    path: Path
    sha256: str
    encoding: str
    delimiter: str
    header: bool
    importer: str
    version: int = 1
    start_line: int = 1


@dataclass(frozen=True)
class ColumnMapping:
    x: int
    y: int
    x_unit: str = "deg"
    y_unit: str = ""


@dataclass(frozen=True)
class ProcessingStep:
    operation: str
    parameters: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Curve:
    sample: Sample
    source: Source
    mapping: ColumnMapping
    x: tuple[float, ...]
    y: tuple[float, ...]
    history: tuple[ProcessingStep, ...]


@dataclass(frozen=True)
class PlotStyle:
    x_label: str = "2θ"
    y_label: str = "Intensity"
    color: str = "#197D89"
    line_width: float = 1.6
    export_width: int = 2400

    def __post_init__(self):
        if not self.x_label.strip() or not self.y_label.strip():
            raise DataError("请输入两个坐标轴名称。")
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", self.color):
            raise DataError("颜色应为 #RRGGBB。")
        if not math.isfinite(self.line_width) or not 0.1 <= self.line_width <= 12:
            raise DataError("线宽须在 0.1 至 12 之间。")
        if not 320 <= self.export_width <= 10000:
            raise DataError("图片宽度须在 320 至 10000 像素之间。")

    def titles(self, mapping: ColumnMapping) -> tuple[str, str]:
        return (
            f"{self.x_label} ({mapping.x_unit})" if mapping.x_unit else self.x_label,
            f"{self.y_label} ({mapping.y_unit})" if mapping.y_unit else self.y_label,
        )
