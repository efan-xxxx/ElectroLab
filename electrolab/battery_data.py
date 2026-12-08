"""Shared battery data views over the existing immutable source/RawTable model."""
from dataclasses import dataclass,field,asdict
from pathlib import Path
from uuid import uuid4
import hashlib
import numpy as np
import pandas as pd
from .model import Source,DataError
from .text_import import RawTable,TextImporter


@dataclass(frozen=True)
class BatteryMapping:
    cycle: str
    discharge: str | None = None
    charge: str | None = None
    efficiency: str | None = None
    current: str | None = None
    rate: str | None = None
    status: str | None = None
    step: str | None = None
    sample_column: str | None = None
    cell_column: str | None = None
    capacity_unit: str = 'mAh'
    current_unit: str = 'mA'
    efficiency_unit: str = '%'
    charge_states: tuple = ('CC_Chg','CCCV_Chg','CV_Chg')
    discharge_states: tuple = ('CC_DChg','CCCV_DChg','CV_DChg')


@dataclass
class BatteryData:
    raw: RawTable
    mapping: BatteryMapping
    sample: str
    cell: str
    identifier: str = field(default_factory=lambda:uuid4().hex)
    history: list = field(default_factory=list)

    def cycles(self, *, mode='summary', aggregation=None, ce_ratio=None):
        """Records require an explicit capacity-counter protocol and CE ratio."""
        m=self.mapping;f=self.raw.frame
        if m.cycle is None:raise DataError('必须映射 Cycle 列。')
        for column in (m.cycle,m.discharge,m.charge,m.efficiency,m.current,m.rate,m.status,m.step,m.sample_column,m.cell_column):
            if column is not None and column not in f:raise DataError(f'缺少映射列：{column}')
        if mode not in ('summary','records'):raise DataError('请选择循环统计或原始记录模式。')
        if mode=='records' and aggregation not in ('cycle_max','step_sum'):
            raise DataError('原始记录须确认容量计数协议：圈内累计最大值或独立工步容量相加。')
        out=pd.DataFrame(index=f.index)
        out['sample']=f[m.sample_column].astype(str) if m.sample_column else self.sample
        out['cell']=f[m.cell_column].astype(str) if m.cell_column else self.cell
        fields={'cycle':m.cycle,'discharge':m.discharge,'charge':m.charge,
                'efficiency':m.efficiency,'current':m.current,'rate':m.rate}
        for name,column in fields.items():
            if column is None:continue
            if column not in f:raise DataError(f'缺少映射列：{column}')
            values=pd.to_numeric(f[column],errors='coerce')
            if values.isna().any() or not np.isfinite(values).all():raise DataError(f'{column} 存在缺失或非法值；未自动填充。')
            out[name]=values
        if (out.cycle<0).any() or (out.cycle%1!=0).any():raise DataError('Cycle 必须为非负整数，不能映射工步号代替。')
        out['source_index']=np.arange(len(f));out['source_row']=self.raw.lines
        if m.capacity_unit not in ('Ah','mAh','mAh/g','Ah/g'):raise DataError('容量单位需明确指定。')
        for name in ('charge','discharge'):
            if name in out and m.capacity_unit in ('Ah','Ah/g'):out[name]*=1000
        if m.current_unit not in ('A','mA','uA','A/g','mA/g'):raise DataError('电流单位无效。')
        if 'current' in out:out['current']*=dict(A=1000,mA=1,uA=.001,**{'A/g':1000,'mA/g':1})[m.current_unit]
        if m.efficiency_unit not in ('%','fraction'):raise DataError('库仑效率单位无效。')
        if 'efficiency' in out and m.efficiency_unit=='fraction':out['efficiency']*=100
        keys=['sample','cell','cycle']
        if mode=='summary':
            if out.duplicated(keys).any():raise DataError('同一电池存在重复循环统计行，请确认数据模式。')
        else:
            if not m.status:raise DataError('原始记录须映射充放电状态列。')
            states=f[m.status].astype(str)
            if not set(states)<=set(m.charge_states+m.discharge_states+('Rest',)):
                raise DataError('存在未确认的工步状态，需先明确协议映射。')
            rows=[]
            for key,group in out.groupby(keys,sort=False):
                row=dict(zip(keys,key));row['source_index']=int(group.source_index.iloc[0]);row['source_row']=int(group.source_row.iloc[0])
                for name,accepted in (('charge',m.charge_states),('discharge',m.discharge_states)):
                    if name not in group:continue
                    chosen=group.loc[states.loc[group.index].isin(accepted)]
                    if chosen.empty:row[name]=np.nan;continue
                    if aggregation=='step_sum':
                        if not m.step:raise DataError('工步容量相加须映射工步标识。')
                        row[name]=chosen.groupby(f.loc[chosen.index,m.step],sort=False)[name].max().sum()
                    else:row[name]=chosen[name].max()
                for name in ('current','rate','efficiency'):
                    if name in group:
                        active=group.loc[states.loc[group.index].isin(m.discharge_states)]
                        if name=='current':
                            cc=group.loc[states.loc[group.index].eq('CC_DChg')]
                            if not cc.empty:active=cc
                        row[name]=active[name].median() if not active.empty else np.nan
                rows.append(row)
            out=pd.DataFrame(rows)
        if ce_ratio is not None:
            if ce_ratio not in ('discharge/charge','charge/discharge'):raise DataError('须确认库仑效率分子和分母。')
            if 'efficiency' not in out and {'charge','discharge'}<=set(out):
                num,den=ce_ratio.split('/')
                out['efficiency']=out[num]/out[den].where(out[den]!=0)*100
        out['capacity_unit']='mAh/g' if '/g' in m.capacity_unit else 'mAh'
        out['current_unit']='mA/g' if '/g' in m.current_unit else 'mA'
        out['dataset_id']=self.identifier
        self.history.append(dict(operation='cycle_statistics',mode=mode,aggregation=aggregation,
                                 ce_ratio=ce_ratio,mapping=asdict(m),sha256=self.raw.source.sha256))
        return out.reset_index(drop=True)


def read_battery_tables(path):
    path=Path(path).resolve(strict=True);digest=hashlib.sha256(path.read_bytes()).hexdigest()
    ext=path.suffix.lower()
    if ext in ('.nda','.ndax'):
        try:import NewareNDA
        except ImportError as error:raise DataError('需要安装 electrolab-studio[battery] 才能读取 NDA。') from error
        frames={'Records':NewareNDA.read(str(path),software_cycle_number=False)}
    elif ext in ('.xlsx','.xls'):frames=pd.read_excel(path,sheet_name=None)
    else:return {path.stem:TextImporter().read(path)}
    return {name:RawTable(Source(path,digest,'binary' if ext in ('.nda','.ndax') else 'excel',
              name,True,'neware-nda' if ext in ('.nda','.ndax') else 'excel'),frame,
              tuple(range(1 if ext in ('.nda','.ndax') else 2,len(frame)+(1 if ext in ('.nda','.ndax') else 2))),metadata={'cycle_policy':'original instrument field','sheet':name})
            for name,frame in frames.items()}
