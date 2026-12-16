import csv
from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import __version__
from .contracts import PlotBackend
from .model import ColumnMapping, Curve, PlotStyle, Sample
from .text_import import TextImporter
from .xrd import XrdAnalysis


def load_xrd(path: Path, mapping: ColumnMapping, *, sample: Sample | None = None,
             header: bool | None = None, start_line: int = 1) -> Curve:
    table = TextImporter().read(path, header=header, start_line=start_line)
    name = table.source.path.stem
    return XrdAnalysis().run(table, mapping=mapping, sample=sample or Sample(name, name))


def export_xrd(curve: Curve, style: PlotStyle, directory: Path,
               backend: PlotBackend[Curve]) -> Path:
    directory = Path(directory).resolve()
    if directory.exists():
        raise FileExistsError(f"请选择尚不存在的结果目录。{directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".electrolab-", dir=directory.parent) as scratch:
        stage = Path(scratch) / "output"
        stage.mkdir()
        with (stage / "curve.csv").open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["x", "y"])
            writer.writerows(zip(curve.x, curve.y))
        result = backend.export(curve, style, stage)
        record = {
            "schema": 1,
            "software_version": __version__,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "source": {**asdict(curve.source), "path": str(curve.source.path)},
            "sample": asdict(curve.sample),
            "mapping": {**asdict(curve.mapping), "index_base": 0},
            "style": asdict(style),
            "history": [asdict(step) for step in curve.history],
            "point_count": len(curve.x),
            "backend": backend.id,
            "result": result,
        }
        (stage / "run.json").write_text(
            json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
        if directory.exists():
            raise FileExistsError(f"结果目录已存在。{directory}")
        stage.rename(directory)
    return directory
