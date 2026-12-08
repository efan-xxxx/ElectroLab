"""CS Studio tabular CV exports. Instrument text is parsed as data only."""
import base64
import gzip
import hashlib
import io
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
    rows,numbers,markers,annotations=[],[],[],[]
    cycle=1
    for n,line in enumerate(lines[start+1:],start+2):
        if not line.strip():
            raise DataError(f"CS Studio 数据区第 {n} 行为空行，请核对原文件。")
        parts=line.split("\t")
        if len(parts)!=3:
            raise DataError(f"CS Studio 第 {n} 行应为三列。")
        match=re.fullmatch(r"\s*([^\s]+)(?:\s+(\d+)\s+CYCLE)?\s*",parts[2],re.IGNORECASE)
        if not match:
            raise DataError(f"CS Studio 第 {n} 行时间或圈标记无效。")
        values=[parts[0],parts[1],match[1]]
        try:
            import math
            if not all(math.isfinite(float(v)) for v in values):
                raise ValueError()
        except ValueError:
            raise DataError(f"CS Studio 第 {n} 行有无效数值。") from None
        annotation=f"{match[2]} CYCLE" if match[2] else ""
        rows.append([*values,cycle,annotation])
        numbers.append(n)
        if match[2]:
            if int(match[2])!=cycle:
                raise DataError(f"第 {n} 行圈标记不连续，请人工核对。")
            markers.append((n,cycle))
            cycle+=1
    if not rows:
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
    actual_cycle=rows[-1][3]
    if markers and metadata.get("declared_cycles",actual_cycle)!=actual_cycle:
        raise DataError("仪器声明圈数与数据区 CYCLE 标记不符。")
    frame=pd.DataFrame(rows,columns=[*headings,"CycleIndex","CycleAnnotation"])
    return RawTable(source,frame,tuple(numbers),tuple(warnings),metadata)

