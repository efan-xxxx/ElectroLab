"""Export the selected voltage traces using the shared Origin project pipeline."""
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from . import __version__
from .backends import OriginBackend
from .battery_export import _publish_graph
from .battery_trace import trace_color
from .cv_export import origin_task
from .model import ColumnMapping, Curve, DataError, ProcessingStep, Sample
from .project_export import table_payload
from .template_workflow import Binding, render_template


def trace_export_plan(data, selection):
    if selection.dataset_id != data.identifier:
        raise DataError("数据来源已改变，请重新选择圈号。")
    if selection.excluded:
        raise DataError("选中圈已排除，请先恢复或取消选择。")
    raw = data.raw
    mapping = data.mapping
    bindings, colors, points, info = [], {}, [], []
    # Select only this cell's rows, including rests, in original acquisition order.
    selected = np.full(len(raw.frame), -1, dtype=np.int64)
    for index, trace in enumerate(selection.traces):
        key = (selection.sample, selection.cell, trace.cycle)
        positions = data.record_positions[key]
        selected[positions] = trace.cycle
        info.append(dict(cycle=trace.cycle, instrument_cycles=",".join(map(str, trace.instrument_cycles)),
                         records=len(positions), rests=trace.rest_count, notices=" | ".join(trace.notices)))
        before = len(bindings)
        for segment, part in enumerate(trace.parts, 1):
            column = getattr(mapping, part.direction)
            slots = np.zeros(len(part.lines), dtype=int)
            valid = part.valid
            # One native XY pair per unbroken run. A template's "connect missing
            # data" option must never bridge a voltage gap or a counter reset.
            edges = np.flatnonzero(np.diff(np.r_[False, valid, False]))
            for run, (a, b) in enumerate(edges.reshape(-1, 2), 1):
                slot = len(bindings) + 1
                slots[a:b] = slot
                name = f"Cycle {trace.cycle} {part.direction.title()} {segment}"
                if run > 1:
                    name += f".{run}"
                identifier = f"{data.identifier}-{slot}"
                colors[identifier] = (trace_color(index) if len(selection.traces) > 1
                                      else trace_color(int(part.direction == "discharge")))
                curve = Curve(Sample(identifier, name, "GCD"), raw.source,
                    ColumnMapping(raw.frame.columns.get_loc(column), raw.frame.columns.get_loc(selection.voltage_column),
                                  trace.capacity_unit, "V"),
                    tuple(map(float, part.capacity[a:b])), tuple(map(float, part.voltage_v[a:b])),
                    (ProcessingStep("charge-discharge-records", (("source_voltage_unit", selection.voltage_unit),
                                                               ("step", part.step), ("state", part.state))),))
                bindings.append(Binding(curve, 1, slot, f"Cycle_{trace.cycle}"))
            points.append(pd.DataFrame(dict(cycle=trace.cycle, direction=part.direction, step=part.step,
                state=part.state, segment=segment, source_row=part.lines, capacity=part.capacity,
                capacity_unit=trace.capacity_unit, voltage_V=part.voltage_v, valid=valid,
                plot_slot=pd.array([int(s) if s else None for s in slots], dtype="Int64"))))
        if len(bindings) == before:
            raise DataError(f"第 {trace.cycle} 圈没有有效的容量与电压配对，请核对映射或调整选择。")
    positions = np.flatnonzero(selected >= 0)
    records = raw.frame.iloc[positions].copy()
    for name in records.select_dtypes(include=["datetimetz"]):
        # Excel cannot hold timezone-aware datetime cells. Retain the offset.
        records[name] = records[name].map(lambda t: t.isoformat() if pd.notna(t) else None)
    records.insert(0, "ElectroLab_Cycle", selected[positions])
    records.insert(0, "ElectroLab_Source_Row", [raw.lines[i] for i in positions])
    return bindings, colors, records, pd.concat(points, ignore_index=True), pd.DataFrame(info)


@origin_task
def export_traces(data, selection, destination, *, template="line", library=None, rescale=None, control=None):
    from .template_library import TemplateLibrary
    destination = Path(destination).resolve()
    if destination.exists():
        raise FileExistsError(destination)
    control = getattr(OriginBackend._task, "control", None)
    source = data.raw.source
    with source.path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != source.sha256:
            raise DataError("导入后源文件已变化，请重新导入后导出。")
    bindings, colors, records, points, cycles = trace_export_plan(data, selection)
    unit = bindings[0].curve.mapping.x_unit
    builtin = template == "line"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=destination.parent) as temp:
        root = Path(temp)
        stage = root/"published"
        stage.mkdir()
        bundle = render_template(library or TemplateLibrary(), "builtin-battery" if builtin else template,
            bindings, root/"graph", plot_book="Battery_GCD_Data", omit_y_errors=True,
            colors=colors if builtin else None, rescale=builtin if rescale is None else rescale,
            layer_axis_labels={"1": [f"Capacity ({unit})", "Voltage (V)"]} if builtin else None)
        run = json.loads((bundle/"run.json").read_text(encoding="utf-8"))
        metadata = dict(version=__version__, sample=selection.sample, cell=selection.cell,
            dataset_id=data.identifier, source=str(source.path), sha256=source.sha256,
            sheet=data.raw.metadata.get("sheet"), start_line=source.start_line,
            mapping=asdict(data.mapping), voltage_column=selection.voltage_column,
            voltage_unit=selection.voltage_unit, cycle_statistics=next(
                (h for h in reversed(data.history) if h.get("operation")=="cycle_statistics"), None),
            template=run["template"], rescale=run["rescale"], scope="selected cycles including rest")
        meta = pd.DataFrame([(k, json.dumps(v, ensure_ascii=False) if isinstance(v, dict) else v)
                             for k, v in metadata.items()], columns=["parameter", "value"])
        tables = [table_payload("Raw Battery GCD", records), table_payload("Metadata GCD", meta),
                  table_payload("Selected Records", cycles)]
        _publish_graph(bundle, root, tables, stage/"GCD_Analysis.opju")
        if control:
            control.checkpoint("正在保存所选圈记录与绘图数据")
        with pd.ExcelWriter(stage/"Raw_Data.xlsx", engine="openpyxl") as writer:
            for name, frame in (("Records", records), ("Plot_Data", points), ("Cycles", cycles), ("Metadata", meta)):
                frame.to_excel(writer, sheet_name=name, index=False)
        if control:
            control.checkpoint("正在发布充放电曲线")
        stage.rename(destination)
    return destination
