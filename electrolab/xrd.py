import numpy as np
import pandas as pd

from .model import ColumnMapping, Curve, DataError, ProcessingStep, Sample
from .text_import import RawTable


class XrdAnalysis:
    id = "xrd"

    def run(self, data: RawTable, *, mapping: ColumnMapping, sample: Sample) -> Curve:
        width = data.frame.shape[1]
        if mapping.x == mapping.y or not all(0 <= i < width for i in (mapping.x, mapping.y)):
            raise DataError("请选择两列不同且有效的 X/Y 数据。")
        values = []
        for name, index in (("X", mapping.x), ("Y", mapping.y)):
            numeric = pd.to_numeric(data.frame.iloc[:, index], errors="coerce")
            array = numeric.to_numpy(dtype=float)
            invalid = np.flatnonzero(~np.isfinite(array))
            if invalid.size:
                lines = "、".join(str(data.lines[i]) for i in invalid[:8])
                raise DataError(f"{name} 列有 {invalid.size} 个缺失或无效值。源文件行：{lines}。")
            values.append(tuple(array.tolist()))
        if len(values[0]) < 2:
            raise DataError("XRD 曲线至少需要两个点。")
        return Curve(sample, data.source, mapping, *values, (
            ProcessingStep(data.source.importer, (("first_source_line", str(data.lines[0])),
                           ("warnings", " | ".join(data.warnings)))),
            ProcessingStep("select-numeric-columns", (("formula", "x = X; y = Y"),)),
        ))
