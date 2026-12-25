"""Shared battery data views over the existing immutable source/RawTable model."""
from dataclasses import dataclass,field,asdict
from pathlib import Path
from uuid import uuid4
import hashlib
import logging
from threading import get_ident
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


def record_states(values):
    """Use the same branch definitions for cycle statistics and record previews."""
    return values.astype(str).replace({
        '恒流充电':'CC_Chg','恒流放电':'CC_DChg','恒流恒压充电':'CCCV_Chg',
        '恒压充电':'CV_Chg','恒压放电':'CV_DChg','搁置':'Rest','静置':'Rest'})


@dataclass
class BatteryData:
    raw: RawTable
    mapping: BatteryMapping
    sample: str
    cell: str
    identifier: str = field(default_factory=lambda:uuid4().hex)
    history: list = field(default_factory=list)
    mass_mg: float | None = None
    nominal_mAh: float | None = None
    # Positional indices into raw.frame, never spreadsheet line ranges. Samples
    # can be interleaved, and a regrouped cycle may span several instrument IDs.
    record_positions: dict = field(default_factory=dict, repr=False, compare=False)

    def cycles(self, *, mode='summary', aggregation=None, ce_ratio=None, cycle_rule='instrument'):
        """Records require an explicit capacity-counter protocol and CE ratio."""
        m=self.mapping;f=self.raw.frame
        if m.cycle is None:raise DataError('必须映射 Cycle 列。')
        for column in (m.cycle,m.discharge,m.charge,m.efficiency,m.current,m.rate,m.status,m.step,m.sample_column,m.cell_column):
            if column is not None and column not in f:raise DataError(f'缺少映射列：{column}')
        if mode not in ('summary','records'):raise DataError('请选择循环统计或原始记录模式。')
        if cycle_rule not in ('instrument','charge_first','discharge_first') or (mode=='summary' and cycle_rule!='instrument'):
            raise DataError('按方向重组循环仅适用于已映射充放电状态的工步或记录层。')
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
            missing=f[column].isna() | f[column].astype(str).str.strip().eq('')
            invalid=(values.isna() & ~missing) | np.isinf(values)
            if name=='cycle':invalid |= values.isna()
            if invalid.any():
                position=int(np.flatnonzero(invalid)[0])
                raise DataError(f'{column} 在来源行 {self.raw.lines[position]} 存在缺失或非法值（读取 {len(f)} 行）。请检查映射及单位。')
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
        positions={}
        if mode=='summary':
            if out.duplicated(keys).any():raise DataError('同一电池存在重复循环统计行，请确认数据模式。')
        else:
            if not m.status:raise DataError('原始记录须映射充放电状态列。')
            states=record_states(f[m.status])
            if not set(states)<=set(m.charge_states+m.discharge_states+('Rest',)):
                raise DataError('存在未确认的工步状态，需先明确协议映射。')
            if cycle_rule!='instrument':
                first_states=m.charge_states if cycle_rule=='charge_first' else m.discharge_states
                for _,part in out.groupby(['sample','cell'],sort=False):
                    branch=states.loc[part.index]
                    active=branch[branch!='Rest'].isin(first_states)
                    boundaries=(active & active.shift().eq(False)).reindex(part.index,fill_value=False)
                    out.loc[part.index,'cycle']=1+boundaries.cumsum()
            rows=[]
            for key,group in out.groupby(keys,sort=False):
                positions[key]=group.source_index.to_numpy(copy=True)
                row=dict(zip(keys,key));row['source_index']=int(group.source_index.iloc[0]);row['source_row']=int(group.source_row.iloc[0])
                row['source_end_row']=int(group.source_row.iloc[-1])
                if cycle_rule!='instrument':row['instrument_cycles']=','.join(map(str,f.loc[group.index,m.cycle].unique()))
                for name,accepted in (('charge',m.charge_states),('discharge',m.discharge_states)):
                    if name not in group:continue
                    chosen=group.loc[states.loc[group.index].isin(accepted)]
                    if chosen.empty:row[name]=np.nan;continue
                    if aggregation=='step_sum':
                        if not m.step:raise DataError('工步容量相加须映射工步标识。')
                        indexes=group.index
                        blocks=(states.loc[indexes].ne(states.loc[indexes].shift()) |
                                f.loc[indexes,m.step].ne(f.loc[indexes,m.step].shift())).cumsum()
                        maxima=chosen.groupby(blocks.loc[chosen.index],sort=False)[name].max()
                        row[name]=maxima.sum(skipna=False)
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
        self.record_positions=positions
        self.history.append(dict(operation='cycle_statistics',mode=mode,aggregation=aggregation,
                                 ce_ratio=ce_ratio,cycle_rule=cycle_rule,mapping=asdict(m),sha256=self.raw.source.sha256))
        return out.reset_index(drop=True)


def read_battery_tables(path, *, start_line=1, for_plot=False):
    path=Path(path).resolve(strict=True)
    if path.suffix.lower() in (".txt",".csv"):
        from .neware_adapter import text_tables
        return text_tables(path,start_line)
    if start_line != 1:
        raise DataError("仅通用文本支持修改读取起始行。")
    with path.open('rb') as source:digest=hashlib.file_digest(source,'sha256').hexdigest()
    ext=path.suffix.lower()
    if ext in ('.nda','.ndax'):
        try:import NewareNDA
        except ImportError as error:raise DataError('需要安装 electrolab-studio[battery] 才能读取 NDA。') from error
        notices=[]
        reader_thread=get_ident()
        class ParserDiagnostics(logging.Handler):
            def emit(self,record):
                if record.thread==reader_thread and 'interpolated data' in record.getMessage().lower():
                    notices.append('NewareNDA 提示部分时间、时间戳、容量及能量经过插值。导出数据包含解析库重建值。')
        logger=logging.getLogger('newarenda')
        handler=ParserDiagnostics()
        logger.addHandler(handler)
        try:
            frame=NewareNDA.read(str(path),software_cycle_number=False)
        except Exception as error:
            raise DataError(f'{path.name} 无法解码仪器记录：{error}。请用 BTSDA 检查文件并导出循环统计。') from error
        finally:logger.removeHandler(handler)
        if frame.empty:raise DataError(f'{path.name} 读取到 0 行，请检查文件是否完整。')
        try:metadata=NewareNDA.read_metadata(str(path)) or {}
        except (NotImplementedError,ValueError,KeyError,AttributeError):metadata={}
        info=metadata.get('TestInfo',{}).get('TestInfo',{})
        if info.get('Remark'):metadata.setdefault('remarks',info['Remark'])
        if info.get('DevID') and info.get('ChlID'):metadata['channel']=f"{info['DevID']}-{info['ChlID']}"
        frames={'Records':frame}
        protocol=None
        if {'Cycle','Status','Step'} <= set(frame):
            # A single contiguous active step in each direction gives the same
            # capacity under both supported counter conventions.
            starts=frame[['Cycle','Status','Step']].ne(frame[['Cycle','Status','Step']].shift()).any(axis=1)
            runs=frame.loc[starts,['Cycle','Status']].copy()
            directions={s:k for k,states in [('charge',BatteryMapping.charge_states),('discharge',BatteryMapping.discharge_states)] for s in states}
            if set(runs.Status.dropna()) <= set(directions)|{'Rest'}:
                active=runs[runs.Status!='Rest'].assign(direction=lambda t:t.Status.astype(str).map(directions))
                if not active.empty and not active.duplicated(['Cycle','direction']).any():protocol='cycle_max'
                elif not active.empty:
                    # Repeated branches can have independent counters. Require
                    # measured zero starts and positive progress in every block.
                    resets=[]
                    blocks=starts.cumsum()
                    for direction,column in [('charge','Charge_Capacity(mAh)'),('discharge','Discharge_Capacity(mAh)')]:
                        mask=frame.Status.astype(str).map(directions).eq(direction)
                        if mask.any() and column in frame:
                            counters=frame.loc[mask,column].groupby(blocks.loc[mask],sort=False)
                            resets.append(counters.nth(0).eq(0).all() and counters.max().gt(0).all())
                    if len(resets)==2 and all(resets):protocol='step_sum'
    elif ext in ('.xlsx','.xls'):
        from .neware_adapter import workbook_tables
        return workbook_tables(path,digest,for_plot=for_plot)
    else:raise DataError(f'不支持的电池文件格式：{ext}')
    return {name:RawTable(Source(path,digest,'binary' if ext in ('.nda','.ndax') else 'excel',
              name,True,'neware-nda' if ext in ('.nda','.ndax') else 'excel'),frame,
              tuple(range(1,len(frame)+1)),warnings=tuple(notices),metadata={'cycle_policy':'original instrument field','sheet':name,'layer':'records','instrument':metadata,'aggregation':protocol})
            for name,frame in frames.items()}


