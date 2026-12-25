"""Branch-resolved CV matrices; no GUI, file writes, or kinetic claims."""
from dataclasses import dataclass

import numpy as np

from .cv_analysis import branch
from .model import DataError


@dataclass(frozen=True)
class CVMap:
    sample: str
    axis: str
    current_unit: str
    potential: np.ndarray
    rows: np.ndarray
    anodic: np.ndarray
    cathodic: np.ndarray
    anodic_counts: np.ndarray
    cathodic_counts: np.ndarray
    object_ids: tuple[tuple[str, ...], ...]

    @property
    def axis_label(self):
        return "Scan rate (mV/s)" if self.axis == "scan_rate" else "Cycle number"


def _segments(cycle, direction):
    """Use existing corrected branch selection; never bridge disconnected segments."""
    try:
        indices = branch(cycle, direction)
    except DataError:
        return []
    out = []
    for idx in np.split(indices, np.where(np.diff(indices) > 1)[0] + 1):
        e = np.asarray(cycle.potential, dtype=float)[idx]
        i = np.asarray(cycle.current, dtype=float)[idx]
        if not np.isfinite(e).all() or not np.isfinite(i).all():
            raise DataError("CV Mapping requires finite measured potential/current values.")
        x, inverse = np.unique(e, return_inverse=True)
        if len(x) >= 2:
            out.append((x, np.bincount(inverse, weights=i) / np.bincount(inverse)))
    return out


def _mean(values, points):
    if not values:
        return np.full(points, np.nan), np.zeros(points, dtype=int)
    matrix = np.asarray(values)
    counts = np.isfinite(matrix).sum(axis=0)
    result = np.full(points, np.nan)
    np.divide(np.nansum(matrix, axis=0), counts, out=result, where=counts > 0)
    return result, counts


def build_cv_maps(cycles, *, axis="scan_rate", points=401, average_replicates=False):
    """Return sample matrices on a shared E grid; unmeasured regions remain NaN.

    Values are signed and retain the canonical current unit. No interpolation
    along scan rate or cycle number is performed here. Duplicate E in a segment
    uses its mean; overlapping segments within one object also use their mean.
    Repeated objects per row require explicit opt-in to pointwise averaging.
    """
    cycles = list(cycles)
    if axis not in ("scan_rate", "cycle") or not 3 <= points <= 2001:
        raise DataError("Invalid CV mapping axis or grid size (3–2001).")
    if not cycles or len({c.current_unit for c in cycles}) != 1:
        raise DataError("Select CV objects with the same current unit/normalization.")
    if len({c.id for c in cycles}) != len(cycles):
        raise DataError("Duplicate object IDs in CV mapping selection.")
    if any(not np.isfinite(c.rate) or c.rate <= 0 for c in cycles):
        raise DataError("Scan rates must be finite and positive.")
    if axis == "cycle" and len({c.rate for c in cycles}) != 1:
        raise DataError("Cycle mapping requires one scan rate across the selected samples.")
    groups = {}
    prepared = {}
    for c in cycles:
        y = c.rate * 1000 if axis == "scan_rate" else c.number
        groups.setdefault(c.sample, {}).setdefault(y, []).append(c)
        prepared[c.id] = {d: _segments(c, d) for d in (1, -1)}
        if not any(prepared[c.id].values()):
            raise DataError(f"No usable directional segment: {c.sample}, {c.object_name}")
    for sample, rows in groups.items():
        if len(rows) < 2:
            raise DataError(f"At least two distinct rows are required for {sample}.")
        if not average_replicates and any(len(objects) > 1 for objects in rows.values()):
            raise DataError(f"{sample}: select one object per row or explicitly enable averaging.")
    all_segments = [seg for obj in prepared.values() for segments in obj.values() for seg in segments]
    grid = np.linspace(min(x[0] for x, _ in all_segments), max(x[-1] for x, _ in all_segments), points)
    maps = []
    for sample, rows in groups.items():
        values = {1: [], -1: []}
        counts = {1: [], -1: []}
        keys = sorted(rows)
        for y in keys:
            for d in (1, -1):
                objects = []
                for c in rows[y]:
                    segments = [np.interp(grid, x, i, left=np.nan, right=np.nan)
                                for x, i in prepared[c.id][d]]
                    objects.append(_mean(segments, points)[0])
                value, count = _mean(objects, points)
                values[d].append(value)
                counts[d].append(count)
        maps.append(CVMap(sample, axis, cycles[0].current_unit, grid.copy(), np.asarray(keys),
                          np.asarray(values[1]), np.asarray(values[-1]), np.asarray(counts[1]),
                          np.asarray(counts[-1]), tuple(tuple(c.id for c in rows[y]) for y in keys)))
    return maps


def shared_limits(maps, *, absolute=True):
    values = [z[np.isfinite(z)] for m in maps for z in (m.anodic, m.cathodic)]
    maximum = max((float(np.max(np.abs(z))) for z in values if z.size), default=0.) or 1.
    return (0., maximum) if absolute else (-maximum, maximum)
