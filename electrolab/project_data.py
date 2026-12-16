"""Session data state shared by the data manager and plotting widgets."""
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from .model import ColumnMapping, Sample
from .text_import import TextImporter, RawTable
from .xrd import XrdAnalysis


@dataclass
class Dataset:
    path: Path
    id: str = field(default_factory=lambda: uuid4().hex)
    imported_at: str = field(default_factory=lambda: datetime.now().astimezone().isoformat(timespec="seconds"))
    kind: str = "XRD"
    table: RawTable | None = None
    curve: object = None
    mapping: ColumnMapping = field(default_factory=lambda: ColumnMapping(0, 1))
    sample_name: str = ""
    header: bool | None = None
    start_line: int = 1
    status: str = "已导入"
    error: str = ""

    @property
    def format(self):
        return "RAS_RAW" if self.table and self.table.source.importer == "rigaku-smartlab" else self.path.suffix[1:].upper()


class ProjectData:
    def __init__(self):
        self.datasets = {}
        self.bindings = {}
        self.active_id = None

    def import_file(self, path, header=None):
        entry = Dataset(Path(path).resolve(), header=header)
        entry.sample_name = entry.path.stem
        try:
            entry.table = TextImporter().read(entry.path, header=header)
            if entry.table.source.importer == "corrtest-cv":
                entry.kind = "CV"
                unit=str(entry.table.frame.columns[1])[2:-1].replace("²","2").replace("μ","u")
                entry.mapping = ColumnMapping(0,1,"V",unit)
            if entry.format == "RAS_RAW":
                entry.mapping = ColumnMapping(0, 1, "deg", "cps")
            self.map(entry)
        except (OSError, ValueError) as error:
            entry.error, entry.status = str(error), "异常"
        self.datasets[entry.id] = entry
        self.active_id = entry.id
        return entry

    def map(self, entry):
        previous_curve, previous_status = entry.curve, entry.status
        entry.curve = None
        try:
            entry.curve = XrdAnalysis().run(entry.table, mapping=entry.mapping,
                                          sample=Sample(entry.id, entry.sample_name, entry.kind))
        except ValueError as error:
            entry.error, entry.status = str(error), "异常"
            raise
        entry.error = ""
        entry.status = previous_status if entry.curve == previous_curve else "已导入"
        return entry.curve

    def remove(self, ids):
        ids = set(ids)
        self.bindings = {target: b for target, b in self.bindings.items() if b.curve.sample.identifier not in ids}
        for key in ids:
            self.datasets.pop(key, None)
        if self.active_id in ids:
            self.active_id = next(iter(self.datasets), None)
