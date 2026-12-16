"""CS Studio tabular CV exports. Instrument text is parsed as data only."""
import base64
import gzip
import hashlib
import io
import math
import re

import pandas as pd

from .model import DataError, Source


def read_corrtest(path,payload,content,encoding):
    from .text_import import RawTable
    lines=content.splitlines()
    start=next((i for i,line in enumerate(lines) if line.startswith("E(V)\t") and "T(s)" in line),None)
    if start is None:
        raise DataError("CS Studio 未找到 E(V)、电流及 T(s) 表头。")
    headings=lines[start].split("\t")
    if len(headings)!=3 or not headings[1].startswith("i("):
        raise DataError("当前 CS Studio CV 导入需要电位、电流及时间三列。")
    potentials, currents, times, labels, annotations = [], [], [], [], []
    markers = []
    cycle = 1
    marker_pattern = re.compile(r"(\S+)\s+(\d+)\s+CYCLE", re.IGNORECASE)
    for n in range(start + 2, len(lines) + 1):
        line = lines[n - 1]
        fields = line.split("\t")
        if not line.strip():
            raise DataError(f"CS Studio 数据区第 {n} 行为空行，请核对原文件。")
        if len(fields) != 3:
            raise DataError(f"CS Studio 第 {n} 行应为三列。")
        potential, current, time_field = fields
        time_field = time_field.strip()
        marker = None
        if len(time_field.split(None, 1)) != 1:
            match = marker_pattern.fullmatch(time_field)
            if not match:
                raise DataError(f"CS Studio 第 {n} 行时间或圈标记无效。")
            time_field, marker = match.groups()
        try:
            if not (math.isfinite(float(potential)) and math.isfinite(float(current))
                    and math.isfinite(float(time_field))):
                raise ValueError()
        except ValueError:
            raise DataError(f"CS Studio 第 {n} 行有无效数值。") from None
        potentials.append(potential)
        currents.append(current)
        times.append(time_field)
        labels.append(cycle)
        annotations.append(f"{marker} CYCLE" if marker else "")
        if marker:
            if int(marker) != cycle:
                raise DataError(f"第 {n} 行圈标记不连续，请人工核对。")
            markers.append((n,cycle))
            cycle += 1
    if not labels:
        raise DataError("CS Studio 文件没有数据。")
    source=Source(path,hashlib.sha256(payload).hexdigest(),encoding,"\t",True,"corrtest-cv")
    warnings=[f"CS Studio 参数行与数据表分开解析。圈结束标记保留在 CycleAnnotation 列：{markers}。"]
    # Small, bounded decode of the vendor's compressed text metadata.
    metadata={}
    try:
        encoded=lines[0].split(",",2)[2]
        with gzip.GzipFile(fileobj=io.BytesIO(base64.b64decode(encoded,validate=True))) as stream:
            text=stream.read(65537)
        if len(text)>65536:
            raise ValueError("metadata too large")
        text=text.decode("utf-8")
        rate=re.search(r"Scan Rate\(mV/s\):([\d.eE+-]+)",text)
        if rate:
            metadata["scan_rate_mV_s"]=float(rate[1])
        declared=re.search(r"(?:^|[,\r\n])Cycles:(\d+)",text)
        if declared:
            metadata["declared_cycles"]=int(declared[1])
    except (ValueError,OSError,IndexError,UnicodeError,EOFError):
        warnings.append("仪器配置无法解码，扫速需手动确认。")
    actual_cycle=labels[-1]
    if markers and metadata.get("declared_cycles",actual_cycle)!=actual_cycle:
        raise DataError("仪器声明圈数与数据区 CYCLE 标记不符。")
    frame=pd.DataFrame({0: potentials, 1: currents, 2: times, 3: labels, 4: annotations})
    frame.columns=[*headings,"CycleIndex","CycleAnnotation"]
    return RawTable(source,frame,tuple(range(start+2,len(lines)+1)),tuple(warnings),metadata)

