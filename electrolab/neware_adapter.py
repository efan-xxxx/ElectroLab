"""Identify Neware report columns and tiers without assigning cycles from row order."""
import re
import unicodedata
from functools import lru_cache

import pandas as pd
from .model import DataError, Source
from .text_import import RawTable


def normalized(value):
    return unicodedata.normalize("NFKC", str(value)).strip().casefold().replace("μ", "u").replace("µ", "u")


@lru_cache(maxsize=2048)
def field(label):
    text = normalized(label)
    head = re.split(r"[(/\[]", text)[0]
    head = re.sub(r"[\s_-]", "", head)
    for key, names in {
        "cycle": ("cycle", "cycleindex", "cycleno.", "cyclenumber", "循环", "循环序号", "循环号", "循环编号"),
        "step": ("step", "stepindex", "stepid", "工步号", "工步序号", "工步编号"),
        "record": ("record", "recordid", "recordindex", "记录序号", "数据序号", "记录号", "数据点"),
        "charge": ("chargecapacity", "chg.cap.", "chgcap", "充电容量", "充电比容量", "specificchargecapacity", "chargespecificcapacity"),
        "discharge": ("dischargecapacity", "dchg.cap.", "dchgcap", "放电容量", "放电比容量", "specificdischargecapacity", "dischargespecificcapacity"),
        "current": ("current", "电流", "电流密度", "currentdensity"),
        "status": ("status", "steptype", "工步类型", "状态"),
        "rate": ("crate", "rate", "倍率"), "efficiency": ("ce", "效率", "库仑效率", "充放电效率", "coulombicefficiency", "efficiency"),
        "sample_column": ("sample", "样品名称"), "cell_column": ("cell", "电池编号"),
    }.items():
        if head in names:
            return key


def unit(label, capacity):
    text = normalized(label).replace(" ", "").replace("·", "").replace("g^-1", "/g").replace("g-1", "/g")
    choices = ("mAh/g", "Ah/g", "mAh", "Ah") if capacity else ("mA/g", "A/g", "uA", "mA", "A")
    for choice in choices:
        if re.search(r"(?:^|[/\[(])" + re.escape(choice.lower()) + r"(?=$|[)\]])", text):
            return choice


def infer(columns):
    mapped = {}
    for col in columns:
        if not isinstance(col, str):
            continue
        key = field(col)
        if not key or key == "record":
            continue
        if key in mapped:
            if key not in ("charge", "discharge"):
                mapped[key] = None
                continue
            old = unit(mapped[key], True) if mapped[key] else None
            new = unit(col, True)
            if old and new and ("/g" in old) != ("/g" in new):
                if "/g" in old:
                    continue
            else:
                mapped[key] = None
                continue
        mapped[key] = col
    return mapped


def split_report(sheet,rows_with_numbers,source):
    tables={}
    groups = {}
    columns = None
    instrument={}
    parent_cycle=None
    parent_step=None
    for number,row in rows_with_numbers:
        labels = [str(v).strip() if pd.notna(v) else "" for v in row]
        if not any(labels):
            continue
        if columns is None:
            for pos,label in enumerate(labels[:-1]):
                key=normalized(label)
                if re.fullmatch(r"(?:活性物质质量|活性质量|active mass)\s*[(（/]\s*(?:mg|g)\)?",key):
                    mass=pd.to_numeric(labels[pos+1],errors='coerce')
                    if pd.notna(mass) and mass>0:
                        instrument['active_mass_mg']=float(mass)*(1 if 'mg' in key else 1000)
                if re.fullmatch(r'(?:标称容量|额定容量|nominal capacity|rated capacity)\s*[( /]\s*(?:mah|ah)\)?',key):
                    value=pd.to_numeric(labels[pos+1],errors='coerce')
                    if pd.notna(value) and value>0:instrument['nominal_mAh']=float(value)*(1 if 'mah' in key else 1000)
                if key in ('样品名称','sample name') and labels[pos+1]:instrument['remarks']=labels[pos+1]
                if key in ('电池编号','cell id') and labels[pos+1]:instrument['channel']=labels[pos+1]
        keys = {field(v) for v in labels if v and not v[0].isdigit()}
        if {"cycle", "step", "record"} & keys:
            columns = tuple(value or f"Column {i+1}" for i,value in enumerate(labels))
            tier = "records" if "record" in keys else "steps" if "step" in keys else "cycles"
            header_fields=infer(columns)
            groups.setdefault((tier, columns), ([], []))
            continue
        if columns:
            if all(not v or unit(v,True) or unit(v,False) or v in ('%','V','s','C','-') for v in labels):
                old=(tier,columns)
                if not groups[old][0]:
                    del groups[old]
                    columns=tuple(f'{c}({u})' if u else c for c,u in zip(columns,labels))
                    header_fields=infer(columns)
                    groups.setdefault((tier,columns),([],[]))
                    continue
            values, lines = groups[tier, columns]
            if any(labels[len(columns):]):
                raise DataError(f'{sheet} 第 {number} 行超出表头列数，请检查分隔符或重新选择表头。')
            record={c:row[i] if i<len(row) else None for i,c in enumerate(columns)}
            fields=header_fields
            if tier=='cycles':
                parent_cycle=record.get(fields.get('cycle'))
                parent_step=None
            if tier=='steps':parent_step=record.get(fields.get('step'))
            if tier!='cycles' and not fields.get('cycle') and parent_cycle is not None:record['Cycle']=parent_cycle
            if tier=='records' and not fields.get('step') and parent_step is not None:record['Step']=parent_step
            values.append(record)
            lines.append(number)
    for (tier, headers), (rows, lines) in groups.items():
        if not rows:
            continue
        name = sheet if len(groups)==1 else f"{sheet} · {tier}"
        if name in tables:
            raise DataError(f"{name} 存在多个不同表头，请分别导出后导入。")
        if len(set(headers))!=len(headers):raise DataError(f'{name} 表头有重名列，请在 BTSDA 导出唯一列名。')
        frame = pd.DataFrame(rows) if isinstance(rows[0],dict) else pd.DataFrame(rows,columns=headers)
        tables[name] = RawTable(source, frame, tuple(lines),
            metadata={"sheet":sheet, "layer":tier, "cycle_policy":"original instrument field","instrument":instrument})
    return tables

def workbook_tables(path,digest,*,for_plot=False):
    tables={}
    deferred=[]
    with pd.ExcelFile(path) as book:
        # Recognized dedicated record tabs can be deferred. Mixed and unknown tabs
        # still need inspection; their names alone never establish a data layer.
        def read(sheet):
            grid=book.parse(sheet,header=None,dtype=object)
            source=Source(path,digest,"excel",sheet,True,"excel")
            found=split_report(sheet,enumerate(grid.itertuples(index=False,name=None),1),source)
            if not found and len(grid)>1:
                frame=grid.iloc[1:].copy()
                frame.columns=[str(v) for v in grid.iloc[0]]
                found[sheet]=RawTable(source,frame.reset_index(drop=True),tuple(range(2,len(grid)+1)),
                                      metadata={"sheet":sheet,"layer":"generic"})
            tables.update(found)
        for sheet in book.sheet_names:
            if for_plot and normalized(sheet) in ("record","records","记录","记录层","记录数据"):
                deferred.append(sheet)
            else:read(sheet)
        for sheet in deferred:
            if any(r.metadata.get("layer")=="cycles" and any(infer(r.frame).get(k) for k in ("discharge","charge")) for r in tables.values()):
                # Confirm the deferred tab is a record table using its header.
                head=book.parse(sheet,header=None,nrows=20)
                if any(field(str(v))=="record" for v in head.to_numpy().flat):continue
            read(sheet)
    if not tables:raise DataError("工作簿读取到 0 行，请核对工作表及表头。")
    return tables


def text_tables(path,start_line):
    import csv
    import hashlib
    import io
    from .text_import import _decode,TextImporter
    payload=path.read_bytes()
    content,encoding=_decode(payload)
    lines=content.splitlines()
    for number in range(start_line-1,len(lines)):
        line=lines[number]
        for delimiter in (",","\t",";"):
            if delimiter not in line:continue
            labels=next(csv.reader([line],delimiter=delimiter))
            if not any(field(v) in ("cycle","record","step") for v in labels):continue
            source=Source(path,hashlib.sha256(payload).hexdigest(),encoding,delimiter,True,"delimited-text",start_line=number+1)
            reader=csv.reader(io.StringIO("\n".join(lines[start_line-1:])),delimiter=delimiter)
            found=split_report(path.stem,((reader.line_num+start_line-1,row) for row in reader),source)
            if found:return found
        if start_line!=1:break
    return {path.stem:TextImporter().read(path,start_line=start_line)}

