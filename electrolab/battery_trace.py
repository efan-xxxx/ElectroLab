"""Read-only, per-cycle voltage traces over the records used for statistics."""
from dataclasses import dataclass
import re

import numpy as np
import pandas as pd

from .battery_data import BatteryData, record_states
from .model import DataError
from .neware_adapter import normalized


@dataclass(frozen=True)
class TracePart:
    direction: str
    step: str
    state: str
    lines: tuple[int, ...]
    capacity: np.ndarray
    voltage_v: np.ndarray

    @property
    def valid(self):
        return np.isfinite(self.capacity) & np.isfinite(self.voltage_v)


@dataclass(frozen=True)
class CycleTrace:
    cycle: int
    instrument_cycles: tuple
    capacity_unit: str
    parts: tuple[TracePart, ...]
    rest_count: int
    notices: tuple[str, ...]


@dataclass(frozen=True)
class TraceSelection:
    dataset_id: str
    sample: str
    cell: str
    voltage_column: str
    voltage_unit: str
    traces: tuple[CycleTrace, ...]
    excluded: tuple[int, ...]


def select_traces(data, frame, numbers, *, voltage_column=None, voltage_unit=None):
    """Resolve explicit analysis cycle IDs in input order for exactly one cell."""
    tokens = re.split(r"[,，、\s]+", numbers.strip())
    if not all(re.fullmatch(r"[0-9]{1,18}", token) for token in tokens):
        raise DataError("请输入圈号，用逗号或空格分隔，例如 1, 50, 100。")
    cycles = list(map(int, tokens))
    if len(set(cycles)) != len(cycles):
        raise DataError("圈号重复，请核对选择。")
    if len(cycles) > 20:
        raise DataError("单次最多对比 20 圈，请分批查看。")
    if (frame.empty or not frame.dataset_id.eq(data.identifier).all() or
            frame[['sample', 'cell']].drop_duplicates().shape[0] != 1 or frame.cycle.duplicated().any()):
        raise DataError("请选择同一样品、同一颗电池的循环记录。")
    lookup = frame.set_index("cycle", drop=False)
    missing = [str(n) for n in cycles if n not in lookup.index]
    if missing:
        raise DataError("当前视图找不到圈号 " + ", ".join(missing))
    if voltage_column is None and voltage_unit is None:
        voltage_column, voltage_unit = voltage_mapping(data.raw)
    rows = [lookup.loc[n] for n in cycles]
    traces = tuple(cycle_trace(data, row, voltage_column=voltage_column, voltage_unit=voltage_unit)
                   for row in rows)
    excluded = tuple(n for n, row in zip(cycles, rows) if row.get("excluded", False))
    return TraceSelection(data.identifier, rows[0]["sample"], rows[0]["cell"],
                          voltage_column, voltage_unit, traces, excluded)


def trace_color(index):
    return ("#137E89", "#CA6B3C", "#7451A0", "#3470B6", "#648931", "#BB4772",
            "#735A41", "#008CAA", "#A68B13", "#55617D", "#812F54", "#40865A",
            "#6242C2", "#0B4B72", "#A94217", "#37684E", "#A85396", "#8F630B",
            "#386DB4", "#492458")[index]


def voltage_mapping(raw):
    if raw.source.importer == "neware-nda" and "Voltage" in raw.frame:
        return "Voltage", "V"
    candidates = []
    for col in raw.frame:
        label = normalized(col).replace(" ", "")
        match = re.fullmatch(r"(?:电压|voltage|cellvoltage|电池电压)(?:/(mv|v)|\((mv|v)\)|\[(mv|v)\])?", label)
        if match:
            unit = next((u for u in match.groups() if u), None)
            candidates.append((col, {"mv": "mV", "v": "V"}.get(unit)))
    return candidates[0] if len(candidates) == 1 else (None, None)


def _numeric(series):
    values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float, na_value=np.nan, copy=True)
    values[~np.isfinite(values)] = np.nan
    return values


def cycle_trace(data: BatteryData, row, *, voltage_column=None, voltage_unit=None):
    """Use a statistics row, not a bare cycle number or the current plot's y values."""
    raw, mapping = data.raw, data.mapping
    if not data.record_positions or raw.metadata.get("layer") == "steps":
        raise DataError("当前为循环或工步统计。请导入 NDA、NDAX 或含圈号、状态、容量和电压的逐点记录表。")
    key = (row["sample"], row["cell"], int(row["cycle"]))
    pos = data.record_positions.get(key)
    if (row["dataset_id"] != data.identifier or pos is None or
            int(pos[0]) != row["source_index"] or raw.lines[pos[-1]] != row["source_end_row"]):
        raise DataError("循环来源已变更，请重新计算后再选择。")
    if voltage_column is None and voltage_unit is None:
        voltage_column, voltage_unit = voltage_mapping(raw)
    if voltage_column not in raw.frame or voltage_unit not in ("V", "mV"):
        raise DataError("请确认记录层电压列及单位（V 或 mV）。")

    frame = raw.frame.iloc[pos]
    states = record_states(frame[mapping.status])
    steps = frame[mapping.step].astype(str) if mapping.step else None
    boundary = states.ne(states.shift())
    if steps is not None:
        boundary |= steps.ne(steps.shift())
    voltage = _numeric(frame[voltage_column]) / (1000 if voltage_unit == "mV" else 1)
    starts = np.flatnonzero(boundary.to_numpy())
    parts, notices = [], list(raw.warnings)
    rests = 0
    for start, stop in zip(starts, [*starts[1:], len(pos)]):
        state = states.iloc[start]
        if state == "Rest":
            rests += stop - start
            continue
        direction = "charge" if state in mapping.charge_states else "discharge"
        column = getattr(mapping, direction)
        capacity = _numeric(frame[column].iloc[start:stop]) if column else np.full(stop-start, np.nan)
        # Never draw a line across a restart of an independent capacity counter.
        reset = np.flatnonzero((capacity[1:] == 0) & (capacity[:-1] > 0)) + 1
        for a, b in zip([0, *reset], [*reset, len(capacity)]):
            lines = tuple(raw.lines[i] for i in pos[start+a:start+b])
            parts.append(TracePart(direction, steps.iloc[start] if steps is not None else "—",
                                   state, lines, capacity[a:b], voltage[start+a:start+b]))
    for direction, label in (("charge", "充电"), ("discharge", "放电")):
        selected = [part for part in parts if part.direction == direction]
        if not selected:
            notices.append(f"此圈没有{label}记录")
        elif not getattr(mapping, direction):
            notices.append(f"未映射{label}容量，请编辑映射")
        else:
            missing = sum(int((~part.valid).sum()) for part in selected)
            if missing:
                notices.append(f"{label}有 {missing} 条容量或电压缺失或无效，保留断点")
    instrument_cycles = tuple(map(int, pd.to_numeric(frame[mapping.cycle]).unique()))
    return CycleTrace(key[2], instrument_cycles, mapping.capacity_unit,
                      tuple(parts), int(rests), tuple(notices))
