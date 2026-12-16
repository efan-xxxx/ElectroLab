"""One scientific plot plan shared by preview, Excel and Origin publication."""
from dataclasses import dataclass, field
import json
import numpy as np
import pandas as pd
from .model import DataError
from .battery_analysis import replicate_statistics


@dataclass
class BatteryPlotPlan:
    mode: str
    table: pd.DataFrame
    x_label: str
    y_label: str
    x_unit: str
    y_unit: str
    labels: list = field(default_factory=list)


def rate_stage_labels(table, results):
    """One label per shared interval, positioned from the actually displayed data."""
    if results is None or "stage" not in results:
        raise DataError("阶段标注需要已确认的倍率统计。")
    schedules = {}
    for key, part in results.groupby(["sample","cell"], sort=False):
        schedules[key] = list(part[["stage","start_cycle","end_cycle","rate"]].itertuples(index=False,name=None))
    keys = list(table.groupby(["sample","cell"],sort=False).groups)
    schedule = schedules.get(keys[0])
    if not schedule or any(schedules.get(key) != schedule for key in keys):
        raise DataError("所选电池的倍率或阶段边界不同。请单独标注，或选择普通容量曲线对比。")
    span = table.y.max() - table.y.min()
    padding = .04 * (span or abs(table.y.max()) or 1)
    labels = []
    for stage, start, end, rate in schedule:
        part = table.loc[table.x.between(start,end) & table.y.notna()]
        if not part.empty:
            labels.append(dict(stage=int(stage), start_cycle=int(start), end_cycle=int(end),
                               rate=float(rate), text=f"{rate:g} C",
                               x=float((part.x.min()+part.x.max())/2), y=float(part.y.max()+padding)))
    return labels


def battery_plot_plan(frames, results, *, mode='capacity', capacity='discharge', reference=1,
                      initial_stage=1, inset=False):
    """No interpolation or silent alignment: cycle means join exact original cycle IDs.

    Stage plots retain stage order, including repeated rates. Sample SD uses ddof=1;
    count=1 leaves SD undefined. SD is tabular metadata only; no error bars.
    """
    if mode not in ('capacity','rate_labels','retention','replicate','stage_mean','stage_bar','stage_retention','stage_replicate'):
        raise DataError('未知电池绘图模式。')
    if not frames:raise DataError('请选择绘图数据。')
    frame=pd.concat(frames,ignore_index=True)
    units=frame.capacity_unit.unique()
    if len(units)!=1:raise DataError('绘图容量单位必须一致。')
    unit=str(units[0]);rows=[]
    if frame.duplicated(['sample','cell','cycle']).any():
        raise DataError('同一样品/电池存在重复圈记录，请更正电池编号或来源选择。')
    active=frame.loc[~frame.get('excluded',pd.Series(False,index=frame.index))].copy()
    if inset and 'phase' in active:active=active.loc[active.phase!='activation']
    if active.empty:raise DataError('没有有效绘图数据。')
    stage_mode=mode.startswith('stage_')
    if stage_mode:
        if results is None or 'stage' not in results:raise DataError('阶段绘图需要倍率统计结果。')
        for (sample,cell),part in results.groupby(['sample','cell'],sort=False):
            baseline=None
            if mode=='stage_retention':
                found=part.loc[part.stage==initial_stage]
                if len(found)!=1 or not np.isfinite(found.statistic.iloc[0]) or found.statistic.iloc[0]<=0:
                    raise DataError('归一化初始阶段缺失或容量无效。')
                baseline=float(found.statistic.iloc[0])
            for row in part.to_dict('records'):
                value=float(row['statistic'])
                rows.append(dict(sample=sample,cell=cell,x=int(row['stage']),y=value/baseline*100 if baseline else value,
                    rate=row['rate'],start_cycle=row['start_cycle'],end_cycle=row['end_cycle'],
                    statistic_last_n=row.get('last_n'),dataset_id=row.get('dataset_id','')))
    else:
        for (sample,cell),part in active.groupby(['sample','cell'],sort=False):
            baseline=None
            if mode=='retention':
                found=part.loc[part.cycle==reference,capacity]
                if len(found)!=1 or not np.isfinite(found.iloc[0]) or found.iloc[0]<=0:
                    raise DataError('保持率参考圈缺失、被排除或容量无效。')
                baseline=float(found.iloc[0])
            for row in part.to_dict('records'):
                value=float(row[capacity])
                rows.append(dict(sample=sample,cell=cell,x=row['cycle'],y=value/baseline*100 if baseline else value,
                                 dataset_id=row.get('dataset_id','')))
    table=pd.DataFrame(rows)
    if np.isinf(table.y.to_numpy(dtype=float)).any():raise DataError('绘图容量存在无限值。')
    if mode in ('replicate','stage_replicate'):
        if mode=='stage_replicate':
            # Grouping by stage order is explicit; inconsistent rate schedules must not merge.
            for _,part in table.groupby(['sample','x'],sort=False):
                if not np.allclose(part.rate,part.rate.iloc[0],rtol=.05,atol=.005):
                    raise DataError('重复电池相同阶段的倍率不一致，不能合并统计。')
        grouped=table.groupby(['sample','x'],sort=False)
        summary=replicate_statistics(table.rename(columns={'x':'cycle','y':capacity}),capacity=capacity).rename(
            columns={'cycle':'x','mean':'y','std':'std_capacity'})
        summary['total_count']=grouped.size().to_numpy()
        summary['missing_count']=summary.total_count-summary['count']
        sources=grouped.agg(cells=('cell',lambda v:tuple(v)),dataset_ids=('dataset_id',lambda v:tuple(v))).reset_index()
        table=summary.merge(sources,on=['sample','x'],sort=False)
        for column in ('cells','dataset_ids'):table[column]=table[column].map(lambda v:json.dumps(v,ensure_ascii=False))
        if stage_mode:
            rates=grouped.rate.first().reset_index();table=table.merge(rates,on=['sample','x'],sort=False)
        table['cell']='Mean'
        if table['count'].max()<2:raise DataError('重复电池均值模式至少需要同一样品的两颗独立电池。')
    else:
        table['count']=table.y.notna().astype(int);table['total_count']=1;table['missing_count']=table.y.isna().astype(int)
    table['series']=table['sample'].astype(str)+' · '+table['cell'].astype(str)
    table['plot_mode']=mode
    table['reference']=initial_stage if mode=='stage_retention' else reference if mode=='retention' else np.nan
    table['capacity_type']=capacity
    table['y_unit']='%' if mode in ('retention','stage_retention') else unit
    table['alignment']='stage_order' if stage_mode else 'original_cycle'
    return BatteryPlotPlan(mode,table,'Rate stage number' if stage_mode else 'Cycle number',
        'Capacity retention (%)' if mode in ('retention','stage_retention') else f'Capacity ({unit})',
        'stage' if stage_mode else 'cycle','%' if mode in ('retention','stage_retention') else unit,
        rate_stage_labels(table,results) if mode=='rate_labels' else [])
