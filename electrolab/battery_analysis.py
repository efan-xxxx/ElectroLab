"""Cycling and rate calculations on shared cycle statistics; no file writes."""
import numpy as np
import pandas as pd
from .model import DataError


def cycling_statistics(frame, reference, end, *, capacity='discharge', activation_end=None,
                       exclude=None, query_cycle=None):
    exclude=exclude or {}
    if any(not str(reason).strip() for reason in exclude.values()):raise DataError('排除循环须说明原因。')
    result=[]
    for (sample,cell),data in frame.groupby(['sample','cell'],sort=False):
        if (data.cycle.diff().dropna()<0).any():raise DataError('循环编号倒退，未自动排序。')
        if data.cycle.duplicated().any():raise DataError('重复循环编号，先检查原始数据。')
        selected=data.loc[~data.cycle.isin(exclude)]
        lookup=selected.set_index('cycle')
        if reference not in lookup.index or end not in lookup.index:raise DataError('参考圈/终止圈缺失或被排除。')
        if end<=reference:raise DataError('终止圈必须大于参考圈。')
        qref=float(lookup.loc[reference,capacity]);qend=float(lookup.loc[end,capacity])
        if not np.isfinite([qref,qend]).all() or qref<=0:raise DataError('参考容量须为正值，端点容量须有限。')
        interval=selected.loc[selected.cycle.between(reference,end)]
        valid=interval.loc[interval[capacity].notna()]
        if valid.empty:raise DataError('区间内无有效容量。')
        peak=valid.loc[valid[capacity].idxmax()]
        first=data.iloc[0]
        row=dict(sample=sample,cell=cell,reference_cycle=reference,end_cycle=end,
                 reference_capacity=qref,end_capacity=qend,retention_percent=qend/qref*100,
                 decay_percent_per_cycle=(1-qend/qref)*100/(end-reference),
                 capacity_change=qend-qref,max_capacity=float(peak[capacity]),max_cycle=int(peak.cycle),
                 first_cycle=int(first.cycle),first_charge=first.get('charge',None),first_discharge=first.get('discharge',None),
                 first_efficiency=first.get('efficiency',None),
                 average_efficiency=interval.efficiency.mean() if 'efficiency' in interval else None,
                 capacity_count=int(interval[capacity].notna().sum()),missing_capacity_count=int(interval[capacity].isna().sum()),
                 efficiency_count=int(interval.efficiency.notna().sum()) if 'efficiency' in interval else 0,
                 activation_end=activation_end,excluded=dict(exclude))
        if query_cycle is not None:
            if query_cycle not in lookup.index:raise DataError('指定查询圈不存在。')
            row['query_cycle']=query_cycle;row['query_capacity']=lookup.loc[query_cycle,capacity]
        result.append(row)
    return pd.DataFrame(result)


def current_to_rate(values,unit,*,mass_mg=None,one_c_mA_g=None):
    if one_c_mA_g is None or not np.isfinite(one_c_mA_g) or one_c_mA_g<=0:
        raise DataError('须确认 1 C 对应的 mA/g 基准。')
    factors={'A':1000,'mA':1,'uA':.001,'A/g':1000,'mA/g':1}
    if unit not in factors:raise DataError('电流单位无效。')
    values=np.abs(np.asarray(values,dtype=float))*factors[unit]
    if not np.isfinite(values).all():raise DataError('电流存在非法值。')
    if '/g' not in unit:
        if mass_mg is None or not np.isfinite(mass_mg) or mass_mg<=0:raise DataError('绝对电流换算倍率须确认活性质量 mg。')
        values/=mass_mg/1000
    return values/one_c_mA_g


def rate_stages(frame, *, relative_tolerance=.05,absolute_tolerance=.005):
    if not np.isfinite([relative_tolerance,absolute_tolerance]).all() or min(relative_tolerance,absolute_tolerance)<0:raise DataError('倍率容差须为有限非负值。')
    rows=[]
    for (sample,cell),data in frame.groupby(['sample','cell'],sort=False):
        if (data.cycle.diff().dropna()<=0).any():raise DataError('圈数顺序不连续递增；未自动排序。')
        values=data.rate.to_numpy(dtype=float)
        if not np.isfinite(values).all() or (values<=0).any():raise DataError('需要已确认的正倍率字段。')
        start=0;stage=0
        for i in range(1,len(data)+1):
            center=float(np.median(values[start:i])) if i<len(data) else float(np.median(values[start:i]))
            if i==len(data) or abs(values[i]-center)>max(absolute_tolerance,abs(center)*relative_tolerance):
                stage+=1;part=data.iloc[start:i]
                rows.append(dict(sample=sample,cell=cell,stage=stage,rate=float(np.median(values[start:i])),
                                 start_cycle=int(part.cycle.iloc[0]),end_cycle=int(part.cycle.iloc[-1]),note='automatic'))
                start=i
    return pd.DataFrame(rows)


def rate_statistics(frame,stages, *, capacity='discharge',last_n=None):
    if last_n is not None and last_n<1:raise DataError('末 N 圈参数须为正整数。')
    rows=[];used=set()
    if stages.duplicated(['sample','cell','stage']).any():raise DataError('同一电池的阶段编号重复。')
    for stage in stages.to_dict('records'):
        if stage['start_cycle']>stage['end_cycle'] or not np.isfinite(stage['rate']) or stage['rate']<=0:
            raise DataError('阶段边界或倍率无效。')
        part=frame.loc[(frame['sample']==stage['sample'])&(frame.cell==stage['cell'])&
                       frame.cycle.between(stage['start_cycle'],stage['end_cycle'])]
        if part.empty:raise DataError('倍率阶段没有对应循环。')
        keys={(stage['sample'],stage['cell'],int(c)) for c in part.cycle}
        if used & keys:raise DataError('倍率阶段重叠。')
        used|=keys
        values=part[capacity];chosen=values.tail(last_n) if last_n else values
        if chosen.isna().any():raise DataError('统计区间容量缺失，未填充。')
        rows.append(dict(**stage,count=len(part),capacity_type=capacity,first_capacity=values.iloc[0],last_capacity=values.iloc[-1],
                         mean_capacity=values.mean(),max_capacity=values.max(),min_capacity=values.min(),
                         std_capacity=values.std(ddof=1),statistic=chosen.mean(),last_n=last_n))
    return pd.DataFrame(rows)


def recovery_percent(statistics,initial_stage,recovery_stage):
    output=[]
    for (sample,cell),part in statistics.groupby(['sample','cell'],sort=False):
        indexed=part.set_index('stage')
        a=indexed.loc[initial_stage];b=indexed.loc[recovery_stage]
        if b.start_cycle<=a.end_cycle:raise DataError('恢复阶段必须位于初始阶段之后。')
        if not ((pd.isna(a.last_n) and pd.isna(b.last_n)) or a.last_n==b.last_n):raise DataError('初始与恢复阶段的统计口径不一致。')
        if a.get('capacity_type')!=b.get('capacity_type'):raise DataError('初始与恢复阶段容量类型不同。')
        if not np.isclose(a.rate,b.rate,rtol=.05):raise DataError('恢复阶段与初始倍率不一致。')
        if a.statistic<=0:raise DataError('初始统计容量须为正。')
        output.append(dict(sample=sample,cell=cell,initial_stage=initial_stage,recovery_stage=recovery_stage,
                           recovery_percent=b.statistic/a.statistic*100))
    return pd.DataFrame(output)


def replicate_statistics(frame,*,capacity='discharge'):
    if frame.duplicated(['sample','cell','cycle']).any():raise DataError('重复电池循环记录重复。')
    return frame.groupby(['sample','cycle'],sort=False)[capacity].agg(['mean','std','count']).reset_index()


def cycling_view(frame,*,activation_end=None,exclude=None,change_threshold=.2):
    if change_threshold<0:raise DataError('异常标记阈值须非负。')
    exclude=exclude or {}
    if any(not str(r).strip() for r in exclude.values()):raise DataError('排除循环须说明原因。')
    view=frame.copy()
    view['phase']=np.where(view.cycle<=activation_end,'activation','formal') if activation_end is not None else 'unconfirmed'
    view['formal_cycle']=view.cycle-activation_end if activation_end is not None else view.cycle
    view.loc[view.phase=='activation','formal_cycle']=np.nan
    view['excluded']=view.cycle.isin(exclude)
    view['exclude_reason']=view.cycle.map(exclude).fillna('')
    if 'discharge' in view:
        previous=view.groupby(['sample','cell'],sort=False).discharge.shift()
        view['capacity_change_flag']=((view.discharge-previous).abs()/previous.abs())>change_threshold
    return view
