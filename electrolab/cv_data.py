"""Read-only CV data, explicit units and sample/rate/cycle organization."""
from dataclasses import asdict, dataclass, field
from dataclasses import replace
import hashlib
import io
from pathlib import Path
from uuid import uuid4

import numpy as np
import pandas as pd

from .model import DataError, Source
from .text_import import RawTable, TextImporter
from .cv_segments import Segment, detect_segments, group_segments


@dataclass(frozen=True)
class CVMapping:
    potential: int
    current: int
    rate: int | None = None
    cycle: int | None = None
    sample: int | None = None
    potential_unit: str = "V"
    current_unit: str = "A"
    rate_unit: str = "mV/s"
    cycle_tolerance_V: float | None = None
    segment: int | None = None
    step: int | None = None
    direction: int | None = None
    direction_threshold: float = 1e-8
    min_segment_points: int = 3
    min_segment_span_V: float | None = None
    min_turn_distance: int = 3
    smooth_window: int = 1
    cycle_phase: int = 0


@dataclass(frozen=True)
class CVCycle:
    id: str
    sample: str
    rate: float
    number: int
    potential: tuple[float, ...]
    current: tuple[float, ...]
    source: Source
    source_rows: tuple[int, ...]
    current_unit: str
    complete: bool
    method: str
    segments: tuple[Segment, ...] = ()
    object_type: str = "full_cycle"
    position: str = ""
    direction_override: int | None = None
    source_indexes: tuple[int, ...] = ()
    instrument_cycle: str = ""

    @property
    def object_name(self):
        return f"{dict(full_cycle='Cycle',half_cycle='Half-Cycle',partial_segment='Segment')[self.object_type]} {self.number}"

    @property
    def direction(self):
        if self.direction_override is not None:
            return self.direction_override
        signs={s.direction for s in self.segments}
        return next(iter(signs)) if len(signs)==1 else 0


def object_metadata(c):
    return dict(sample=c.sample,rate=c.rate,object_type=c.object_type,object_name=c.object_name,
                direction=c.direction,completeness=c.complete,
                start_index=c.source_indexes[0] if c.source_indexes else 0,
                end_index=c.source_indexes[-1] if c.source_indexes else len(c.potential)-1,
                position=c.position,manually_corrected=c.method.startswith("manual"),instrument_cycle=c.instrument_cycle)


# Public semantic name; legacy CVCycle constructors and analysis APIs remain compatible.
CycleObject = CVCycle


@dataclass
class CVSession:
    cycles: dict = field(default_factory=dict)
    raw: dict = field(default_factory=dict)
    imports: list = field(default_factory=list)
    exclusions: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    automatic: dict = field(default_factory=dict)
    origins: dict = field(default_factory=dict)
    calibrations: dict = field(default_factory=dict)

    def add(self, path, mapping, sample, rate=None, *, header=None, start_line=1):
        table = read_cv_table(path, header=header, start_line=start_line)
        return self.add_table(table, mapping, sample, rate)

    def add_table(self, table, mapping, sample, rate=None):
        cycles = split_cv(table, mapping, sample, rate)
        return self.commit_import(table, mapping, sample, rate, cycles)

    def commit_import(self, table, mapping, sample, rate, cycles):
        self.raw[table.source] = table
        self.imports.append(dict(source=str(table.source.path), sha256=table.source.sha256,
                                 mapping=asdict(mapping), sample=sample, rate=rate,
                                 start_line=table.source.start_line, header=table.source.header,
                                 cycles=[c.id for c in cycles]))
        self.cycles.update((c.id,c) for c in cycles)
        self.automatic.update((c.id,c) for c in cycles)
        for c in cycles:
            self.origins[c.id]=len(self.imports)-1
            self.calibrations[c.id]=(mapping.potential_unit,mapping.current_unit)
        self.history.append(dict(operation="import", **self.imports[-1]))
        return cycles

    def revise(self, ids, *, number=None, start=None, end=None, rate_mV_s=None,
               complete=None, potential_unit=None, current_unit=None, split_at=None, merge=False,
               object_type=None, direction=None, position=None):
        ids=list(ids)
        if not ids:raise DataError("请选择要修正的扫描对象。")
        if number is not None and (number<0 or int(number)!=number):raise DataError("对象编号须为非负整数。")
        selected=[self.cycles[key] for key in ids]
        first=selected[0]
        if object_type not in (None,"full_cycle","half_cycle","partial_segment") or direction not in (None,-1,0,1):
            raise DataError("对象类型或扫描方向无效。")
        if len(ids)>1:
            ordered=sorted((c for c in self.cycles.values() if self.origins[c.id]==self.origins[first.id]
                            and c.sample==first.sample and c.rate==first.rate),key=lambda c:c.source_rows[0])
            positions=sorted(ordered.index(c) for c in selected)
            if positions!=list(range(positions[0],positions[-1]+1)):
                raise DataError("只能合并相邻对象，不能跳过中间对象。")
        if any((c.sample,c.source.sha256,c.rate,c.current_unit)!=(first.sample,first.source.sha256,first.rate,first.current_unit)
               for c in selected):
            raise DataError("合并仅支持同一来源、样品、扫速和电流单位。")
        if rate_mV_s is not None and (not np.isfinite(rate_mV_s) or rate_mV_s<=0):
            raise DataError("扫速须为正值，输入单位固定为 mV/s。")
        origin=self.origins[first.id]
        if any(self.origins[c.id]!=origin for c in selected):
            raise DataError("合并须来自同一次导入，请分别修正。")
        original_mapping=self.imports[origin]["mapping"]
        previous_e,previous_i=self.calibrations[first.id]
        potential_unit=potential_unit or previous_e
        current_unit=current_unit or previous_i
        if potential_unit not in ("V","mV"):
            raise DataError("电位单位无效。")
        factors={"A":(1,"A"),"mA":(.001,"A"),"uA":(1e-6,"A"),
                 "A/cm2":(1,"A/cm2"),"mA/cm2":(.001,"A/cm2"),"A/g":(1,"A/g"),"mA/g":(.001,"A/g")}
        if current_unit is not None and current_unit not in factors:
            raise DataError("电流单位无效。")
        # All revisions are rebuilt from the immutable automatic snapshot, never from a previous conversion.
        pool=[c for c in self.automatic.values() if self.origins[c.id]==origin and c.sample==first.sample]
        points={row:(e,i) for c in pool for row,e,i in zip(c.source_rows,c.potential,c.current)}
        lo=start if start is not None else min(c.source_rows[0] for c in selected)
        hi=end if end is not None else max(c.source_rows[-1] for c in selected)
        rows=sorted(row for row in points if lo<=row<=hi)
        if len(rows)<3 or lo not in points or hi not in points:
            raise DataError("请使用有效的原文件行号，范围至少三个点。")
        groups=[rows]
        if split_at is not None:
            if split_at not in points:raise DataError("拆分边界须为有效原始文件行。")
            groups=[[r for r in rows if r<=split_at],[r for r in rows if r>=split_at]]
            if min(map(len,groups))<3:
                raise DataError("拆分后每圈至少三个点。")
        revised=[]
        for offset,group in enumerate(groups):
            factor,unit=factors[current_unit]
            factor/=factors[original_mapping["current_unit"]][0]
            e_factor=(.001 if potential_unit=="mV" else 1)/(.001 if original_mapping["potential_unit"]=="mV" else 1)
            pe=tuple(points[r][0]*e_factor for r in group)
            kind=object_type or ("partial_segment" if split_at is not None else first.object_type)
            is_complete=(kind=="full_cycle" and complete is not False) if object_type is not None else (complete if complete is not None else kind=="full_cycle")
            if not is_complete and kind=="full_cycle":kind="partial_segment"
            if complete is True and object_type is None:kind="full_cycle"
            raw=self.raw[first.source]
            row_index={r:i for i,r in enumerate(raw.lines)}
            revised.append(replace(first,id=uuid4().hex,number=(number if number is not None else first.number)+offset,
                rate=rate_mV_s*.001 if rate_mV_s is not None else first.rate,
                source_rows=tuple(group),potential=pe,
                current=tuple(points[r][1]*factor for r in group),current_unit=unit,
                complete=is_complete,method="manual-source-range",object_type=kind,
                position=position if position is not None else first.position,
                direction_override=first.direction_override if direction is None else direction,source_indexes=tuple(row_index[r] for r in group),
                segments=tuple(detect_segments(pe))))
        for key in ids:
            del self.cycles[key]
            self.exclusions.pop(key,None)
        self.cycles.update((c.id,c) for c in revised)
        for c in revised:
            self.origins[c.id]=origin
            self.calibrations[c.id]=(potential_unit,current_unit)
        self.history.append(dict(operation="revise-cycles",previous=ids,created=[c.id for c in revised],
                                 number=number,start=lo,end=hi,split_at=split_at,rate_mV_s=rate_mV_s,
                                 potential_unit=potential_unit,current_unit=current_unit,complete=complete,merge=merge,
                                 object_type=object_type,direction=direction,position=position))
        return revised

    def restore_automatic(self):
        self.cycles=self.automatic.copy()
        self.exclusions.clear()
        self.history.append(dict(operation="restore-automatic"))

    def remove_sources(self,ids):
        origins={self.origins[key] for key in ids}
        keys={key for key,origin in self.origins.items() if origin in origins}
        for mapping in (self.cycles,self.automatic,self.exclusions,self.origins,self.calibrations):
            for key in keys:mapping.pop(key,None)
        for origin in origins:self.imports[origin]['removed']=True
        retained={c.source for c in self.cycles.values()}
        for sha in list(self.raw):
            if sha not in retained:self.raw.pop(sha)
        self.history.append(dict(operation='remove-sources',origins=sorted(origins),objects=sorted(keys)))
        return keys

    def resegment(self, ids, **changes):
        selected=[self.cycles[key] for key in ids]
        if not selected:raise DataError("请选择同一次导入的数据。")
        origin=self.origins[selected[0].id]
        if any(self.origins[c.id]!=origin for c in selected):raise DataError("重新识别每次限一个导入来源。")
        record=self.imports[origin]
        mapping=replace(CVMapping(**record["mapping"]),**changes)
        raw=self.raw[selected[0].source]
        # Work with the immutable in-memory measurement; a changed disk file is never substituted.
        fresh=split_cv(raw,mapping,record["sample"],record["rate"])
        old=[key for key in self.cycles if self.origins[key]==origin]
        for key in old:
            self.cycles.pop(key);self.exclusions.pop(key,None)
        self.automatic={key:c for key,c in self.automatic.items() if self.origins[key]!=origin}
        for c in fresh:
            self.cycles[c.id]=c;self.automatic[c.id]=c;self.origins[c.id]=origin
            self.calibrations[c.id]=(mapping.potential_unit,mapping.current_unit)
        record["mapping"]=asdict(mapping)
        record["cycles"]=[c.id for c in fresh]
        self.history.append(dict(operation="resegment",previous=old,created=record["cycles"],parameters=asdict(mapping)))
        return fresh

    def revise_segment(self, key, index, *, end_row=None, direction=None):
        c=self.cycles[key];segments=list(c.segments)
        if not 0<=index<len(segments) or direction not in (None,-1,0,1):
            raise DataError("扫描段索引或方向无效。")
        if end_row is not None:
            if index==len(segments)-1:raise DataError("最后一段的终点请通过对象范围修正。")
            if end_row not in c.source_rows:raise DataError("边界须为本对象的原始文件行。")
            boundary=c.source_rows.index(end_row)
            a,b=segments[index],segments[index+1]
            if not a.start_index+2<=boundary<=b.end_index-2:
                raise DataError("相邻扫描段至少各保留三个点。")
            segments[index]=replace(a,end_index=boundary,end_potential=c.potential[boundary],
                complete=abs(c.potential[boundary]-a.start_potential)>=np.ptp(c.potential)*.98)
            segments[index+1]=replace(b,start_index=boundary,start_potential=c.potential[boundary],
                complete=abs(b.end_potential-c.potential[boundary])>=np.ptp(c.potential)*.98)
        if direction is not None:segments[index]=replace(segments[index],direction=direction)
        fresh=replace(c,id=uuid4().hex,segments=tuple(segments),direction_override=None,method="manual-segment")
        self.cycles.pop(key);self.exclusions.pop(key,None);self.cycles[fresh.id]=fresh
        self.origins[fresh.id]=self.origins[key];self.calibrations[fresh.id]=self.calibrations[key]
        self.history.append(dict(operation="revise-segment",previous=key,created=fresh.id,
                                 segment=index,end_row=end_row,direction=direction))
        return fresh

    def exclude(self, ids, reason):
        ids=list(ids)
        if not reason.strip():
            raise DataError("排除圈数或数据点需要填写原因。")
        if any(key not in self.cycles for key in ids):
            raise DataError("圈数据已不存在。")
        for key in ids:
            self.exclusions[key] = reason.strip()
        self.history.append(dict(operation="exclude-cycles", ids=list(ids), reason=reason))

    def hierarchy(self):
        tree = {}
        for c in sorted(self.cycles.values(),key=lambda c:(self.origins.get(c.id,0),c.source_rows[0])):
            tree.setdefault(c.sample, {}).setdefault(c.rate, []).append(c)
        return tree


def read_cv_table(path, *, header=None, start_line=1):
    path = Path(path).resolve(strict=True)
    if path.suffix.lower() not in (".xlsx", ".xls"):
        return TextImporter().read(path, header=header, start_line=start_line)
    if start_line != 1:
        raise DataError("Excel 读取起始行目前固定为 1。")
    payload = path.read_bytes()
    frame = pd.read_excel(io.BytesIO(payload), header=0 if header is not False else None)
    frame = frame.astype(object).where(frame.notna(), "")
    source = Source(path, hashlib.sha256(payload).hexdigest(), "excel", "worksheet-1",
                    header is not False, "excel")
    return RawTable(source, frame, tuple(range(2 if header is not False else 1,
                                               len(frame)+(2 if header is not False else 1))))


def numeric(table, column, name):
    if column is None or not 0 <= column < table.frame.shape[1]:
        raise DataError(f"请选择 {name} 列。")
    values = pd.to_numeric(table.frame.iloc[:,column], errors="coerce").to_numpy(dtype=float)
    bad = np.flatnonzero(~np.isfinite(values))
    if len(bad):
        raise DataError(f"{name} 缺失或无效，原文件行 {', '.join(str(table.lines[i]) for i in bad[:8])}")
    return values


def direction_indices(potential):
    e = np.asarray(potential, dtype=float)
    if len(e) < 3 or np.ptp(e) == 0:
        raise DataError("CV 电位至少三个点且须有扫描范围。")
    differences = np.diff(e)
    signs = np.sign(differences)
    nonzero = np.flatnonzero(signs)
    if len(nonzero) == 0:
        raise DataError("电位没有扫描方向。")
    signs[:nonzero[0]] = signs[nonzero[0]]
    for i in range(1,len(signs)):
        if signs[i] == 0:
            signs[i] = signs[i-1]
    # Each turning point belongs to both neighboring branches.
    cuts = np.flatnonzero(np.diff(signs)) + 1
    boundaries = [0, *cuts, len(e)-1]
    return [(int(signs[a]), np.arange(a,b+1)) for a,b in zip(boundaries[:-1],boundaries[1:]) if b>a]


def automatic_cycles(potential, tolerance_V=None):
    segments=detect_segments(potential)
    return [(np.arange(a,b+1),kind=="full_cycle")
            for a,b,kind,_ in group_segments(potential,segments,tolerance=tolerance_V)]


def mapped_segments(e, mapping, table, original):
    options=dict(threshold=mapping.direction_threshold,min_points=mapping.min_segment_points,
                 min_span=mapping.min_segment_span_V,min_distance=mapping.min_turn_distance,
                 smooth_window=mapping.smooth_window)
    label_column=next((v for v in (mapping.segment,mapping.step,mapping.direction) if v is not None),None)
    if label_column is None:
        return detect_segments(e,**options)
    labels=table.frame.iloc[original,label_column].astype(str).str.strip().to_numpy()
    if any(not v or v.lower()=="nan" for v in labels):
        raise DataError("扫描段字段存在缺失值。")
    boundaries=[0,*list(np.flatnonzero(labels[1:]!=labels[:-1])+1),len(e)]
    result=[]
    for a,b in zip(boundaries[:-1],boundaries[1:]):
        if b-a<2:raise DataError("仪器扫描段少于两个点，请检查 Segment/Step 映射。")
        local=detect_segments(e[a:b],**options) if b-a>=3 else [Segment(0,b-a-1,1 if e[b-1]>e[a] else -1,float(e[a]),float(e[b-1]))]
        for seg in local:
            sign=seg.direction
            if mapping.direction is not None:
                text=str(table.frame.iloc[original[a],mapping.direction]).strip().lower()
                values={"1":1,"1.0":1,"+1":1,"up":1,"anodic":1,"oxidation":1,"升":1,
                        "-1":-1,"-1.0":-1,"down":-1,"cathodic":-1,"reduction":-1,"降":-1}
                if text not in values:raise DataError("扫描方向字段须为 +/-1 或 anodic/cathodic、oxidation/reduction。")
                sign=values[text]
            result.append(replace(seg,start_index=a+seg.start_index,end_index=a+seg.end_index,
                                  direction=sign,label=str(labels[a])))
    return result


def split_cv(table, mapping, sample, rate=None):
    columns = [mapping.potential, mapping.current, mapping.rate, mapping.cycle, mapping.sample, mapping.segment, mapping.step, mapping.direction]
    used = [v for v in columns if v is not None]
    if len(set(used)) != len(used):
        raise DataError("电位、电流、扫速、圈数和样品应映射到不同列。")
    scales = {"V":1., "mV":.001}
    current_scales = {"A":(1.,"A"), "mA":(.001,"A"), "uA":(1e-6,"A"),
                      "A/cm2":(1.,"A/cm2"),"mA/cm2":(.001,"A/cm2"),
                      "A/g":(1.,"A/g"),"mA/g":(.001,"A/g")}
    if mapping.potential_unit not in scales or mapping.current_unit not in current_scales or mapping.rate_unit not in ("V/s","mV/s"):
        raise DataError("请指定支持的电位、电流及扫速单位。")
    e = numeric(table,mapping.potential,"Potential") * scales[mapping.potential_unit]
    factor, current_unit = current_scales[mapping.current_unit]
    current = numeric(table,mapping.current,"Current") * factor
    rate_scale = .001 if mapping.rate_unit == "mV/s" else 1.
    if mapping.rate is None:
        if rate is None or not np.isfinite(rate):
            raise DataError("必须提供扫速列或明确的手动扫速。")
        rates = None
        fixed_rate = rate * rate_scale
        if fixed_rate <= 0:
            raise DataError("扫速必须大于零。")
    else:
        rates = numeric(table,mapping.rate,"Scan Rate") * rate_scale
        if np.any(rates <= 0):
            raise DataError("扫速必须大于零。")
    if mapping.sample is None:
        fixed_sample = sample.strip()
        if not fixed_sample or fixed_sample.lower() == "nan":
            raise DataError("样品名称不能为空。")
        samples = None
    else:
        if not 0 <= mapping.sample < table.frame.shape[1]:
            raise DataError("样品列无效。")
        samples = table.frame.iloc[:,mapping.sample].astype(str).str.strip().to_numpy()
        if any(not s or s.lower() == "nan" for s in samples):
            raise DataError("样品名称不能为空。")
    cycle_numbers = numeric(table,mapping.cycle,"Cycle Index") if mapping.cycle is not None else None
    if cycle_numbers is not None and (np.any(cycle_numbers < 0) or np.any(cycle_numbers % 1)):
        raise DataError("圈数标签应为非负整数。")
    groups = {}
    if samples is None and rates is None:
        groups[fixed_sample, fixed_rate] = np.arange(len(e))
    else:
        for index in range(len(e)):
            key = (fixed_sample if samples is None else samples[index],
                   fixed_rate if rates is None else rates[index])
            groups.setdefault(key, []).append(index)
    result = []
    for (name,speed), indexes in groups.items():
        indexes = np.asarray(indexes)
        labels=cycle_numbers[indexes] if cycle_numbers is not None else None
        chunks=[]
        if labels is None:
            chunks=[(None,np.arange(len(indexes)))]
        else:
            for number in dict.fromkeys(labels):
                idx=np.flatnonzero(labels==number)
                if len(idx)>1 and np.any(np.diff(idx)>1):
                    raise DataError(f"{name} 的圈标签 {number:g} 在同一扫速下不连续，请检查映射。")
                chunks.append((int(number),idx))
        full_number=0; half_number=0; partial_number=0
        for label,chunk in chunks:
            original=indexes[chunk]; local=e[original]
            segs=mapped_segments(local,mapping,table,original)
            if label is not None and len(segs)==2 and segs[0].direction==-segs[1].direction:
                objects=[(0,len(local)-1,"full_cycle","")] if abs(local[-1]-local[0])<=np.ptp(local)*.02 else group_segments(
                    local,segs,tolerance=mapping.cycle_tolerance_V,phase=mapping.cycle_phase)
            else:
                objects=group_segments(local,segs,tolerance=mapping.cycle_tolerance_V,phase=mapping.cycle_phase)
            if len(chunks)>1 and len(segs)==1:
                edge="leading" if chunk[0]==0 else "trailing" if chunk[-1]==len(indexes)-1 else "interior"
                objects=[(0,len(local)-1,"half_cycle" if edge!="interior" else "partial_segment",edge)]
            for a,b,kind,position in objects:
                chosen=original[a:b+1]
                if len(chosen)<3:raise DataError("扫描对象少于三个点，请检查映射或手动修正。")
                if kind=="full_cycle":
                    full_number+=1; number=label if label is not None else full_number
                elif kind=="half_cycle":
                    half_number+=1;number=half_number
                else:
                    partial_number+=1;number=partial_number
                own=[]
                for seg in segs:
                    left=max(a,seg.start_index);right=min(b,seg.end_index)
                    if right>left:
                        own.append(replace(seg,start_index=left-a,end_index=right-a,
                                           start_potential=float(local[left]),end_potential=float(local[right]),
                                           complete=abs(local[right]-local[left])>=np.ptp(local)*.98))
                result.append(CVCycle(uuid4().hex,name,float(speed),number,tuple(e[chosen]),tuple(current[chosen]),
                              table.source,tuple(table.lines[i] for i in chosen),current_unit,kind=="full_cycle",
                              "cycle-column" if labels is not None else "segment-pairing",tuple(own),kind,position,
                              None,tuple(int(i) for i in chosen),str(label) if label is not None else ""))
    return result
