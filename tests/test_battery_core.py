import os
from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
import pytest
from electrolab.battery_data import BatteryMapping,BatteryData,read_battery_tables
from electrolab.battery_analysis import (cycling_statistics,current_to_rate,rate_stages,
    rate_statistics,recovery_percent,replicate_statistics,cycling_view)


def test_summary_cycles_growth_and_reference(tmp_path):
    p=tmp_path/'statistics.xlsx'
    f=pd.DataFrame(dict(Cycle=[1,2,3],Q=[100,110,120],CE=[.9,.95,.96]))
    with pd.ExcelWriter(p) as w:
        f.to_excel(w,sheet_name='A',index=False);f.to_excel(w,sheet_name='B',index=False)
    tables=read_battery_tables(p);assert set(tables)=={'A','B'}
    data=BatteryData(tables['A'],BatteryMapping('Cycle',discharge='Q',efficiency='CE',efficiency_unit='fraction'),'A','1')
    cycles=data.cycles();assert cycles.efficiency.iloc[0]==90
    result=cycling_statistics(cycles,2,3,query_cycle=1)
    assert result.retention_percent.iloc[0]==pytest.approx(120/110*100)
    assert result.decay_percent_per_cycle.iloc[0]<0
    assert result.query_capacity.iloc[0]==100
    with pytest.raises(ValueError):cycling_statistics(cycles,2,3,exclude={2:''})


def test_protocol_and_capacity_units(tmp_path):
    p=tmp_path/'records.csv'
    pd.DataFrame(dict(Cycle=[1]*6,Status=['CC_DChg']*3+['CC_Chg']*3,
                      Qd=[0,.05,.1,0,0,0],Qc=[0,0,0,0,.05,.08],Step=[1]*3+[2]*3)).to_csv(p,index=False)
    raw=next(iter(read_battery_tables(p).values()))
    data=BatteryData(raw,BatteryMapping('Cycle',discharge='Qd',charge='Qc',status='Status',step='Step',capacity_unit='Ah'),'A','1')
    with pytest.raises(ValueError):data.cycles(mode='records')
    cycles=data.cycles(mode='records',aggregation='cycle_max',ce_ratio='charge/discharge')
    assert cycles.discharge.iloc[0]==100 and cycles.charge.iloc[0]==80
    assert cycles.efficiency.iloc[0]==80
    assert data.raw.frame.equals(raw.frame)


def test_rate_stages_and_recovery():
    f=pd.DataFrame(dict(sample=['A']*9,cell=['1']*9,cycle=range(1,10),
                        rate=[.1,.101,.099,1,1.01,.99,.1,.101,.1],
                        discharge=[100,100,100,50,50,50,90,90,90]))
    stages=rate_stages(f);assert list(stages.stage)==[1,2,3]
    stats=rate_statistics(f,stages,last_n=2)
    assert list(stats.statistic)==[100,50,90]
    assert recovery_percent(stats,1,3).recovery_percent.iloc[0]==90
    with pytest.raises(ValueError):recovery_percent(stats,3,1)
    with pytest.raises(ValueError):current_to_rate([1],'mA')
    assert current_to_rate([-.82],'mA',mass_mg=.82,one_c_mA_g=1000)[0]==pytest.approx(1)
    assert current_to_rate([-1],'A/g',one_c_mA_g=1000)[0]==1
    shuffled=f.iloc[::-1]
    with pytest.raises(ValueError):rate_stages(shuffled)


def test_replicates_and_duplicate_rejection():
    f=pd.DataFrame(dict(sample=['A','A'],cell=['1','2'],cycle=[1,1],discharge=[90,110]))
    result=replicate_statistics(f)
    assert result['mean'].iloc[0]==100 and result['std'].iloc[0]==pytest.approx(np.sqrt(200))
    with pytest.raises(ValueError):replicate_statistics(pd.concat([f,f]))


def test_activation_is_a_view_and_does_not_remove_outliers():
    f=pd.DataFrame(dict(sample=['A']*4,cell=['1']*4,cycle=[1,2,3,4],discharge=[80,100,30,90]))
    original=f.copy(deep=True)
    view=cycling_view(f,activation_end=2,exclude={3:'manual review'})
    assert list(view.phase)==['activation','activation','formal','formal']
    assert list(view.formal_cycle.iloc[2:])==[1,2]
    assert view.excluded.iloc[2] and view.capacity_change_flag.iloc[2]
    assert len(view)==4 and f.equals(original)


def test_real_neware_original_1000_cycles():
    p=Path(os.getenv('ELECTROLAB_BATTERY_TEST_FILE',
        "tests/fixtures/local-private.nda"))
    if not p.exists():pytest.skip('actual instrument file unavailable')
    pytest.importorskip('NewareNDA')
    before=hashlib.sha256(p.read_bytes()).hexdigest()
    raw=read_battery_tables(p)['Records']
    assert len(raw.frame)==61812 and raw.frame.Cycle.max()==1000
    data=BatteryData(raw,BatteryMapping('Cycle',charge='Charge_Capacity(mAh)',
        discharge='Discharge_Capacity(mAh)',status='Status',step='Step',current='Current(mA)'),
        'Real','Cell1')
    cycles=data.cycles(mode='records',aggregation='cycle_max',ce_ratio='charge/discharge')
    assert len(cycles)==1000 and list(cycles.cycle)==list(range(1,1001))
    result=cycling_statistics(cycles,2,1000)
    expected=cycles.discharge.iloc[-1]/cycles.discharge.iloc[1]*100
    assert result.retention_percent.iloc[0]==pytest.approx(expected)
    assert before==hashlib.sha256(p.read_bytes()).hexdigest()

def test_battery_text_preamble_cycles_and_rate(tmp_path):
    path = tmp_path/"仪器 统计.csv"
    original = b"report\nCycle,Q,Rate\n1,100,0.1\n2,90,1\n"
    path.write_bytes(original)
    raw = next(iter(read_battery_tables(path,start_line=2).values()))
    data = BatteryData(raw,BatteryMapping("Cycle",discharge="Q",rate="Rate"),"synthetic","A")
    cycles = data.cycles()
    assert raw.lines == (3,4) and raw.source.start_line == 2
    assert cycles.rate.tolist() == [0.1,1] and cycles.discharge.tolist() == [100,90]
    assert path.read_bytes() == original

def test_rate_stages_matches_prefix_median_and_strict_threshold():
    values=np.r_[.5,.625,.6875,2.,.5,np.random.default_rng(7).uniform(.42,.58,500)]
    cycles=np.arange(9, 9+2*len(values), 2)
    frame=pd.DataFrame(dict(sample="Synthetic",cell="A",cycle=cycles,rate=values))
    start=0
    expected=[]
    for i in range(1,len(values)+1):
        center=np.median(values[start:i])
        if i==len(values) or abs(values[i]-center)>max(.125,center*.05):
            expected.append((cycles[start],cycles[i-1],center))
            start=i
    result=rate_stages(frame,relative_tolerance=.05,absolute_tolerance=.125)
    assert list(result[['start_cycle','end_cycle','rate']].itertuples(index=False,name=None))==expected

def test_rate_statistics_sparse_cycles_and_recovery_validation():
    frame=pd.DataFrame(dict(sample="S",cell="A",cycle=[1,3,7,8,12,15],
                            rate=[.1,.1,1,1,.104,.104],discharge=[98,100,60,55,88,90]))
    stages=rate_stages(frame)
    stats=rate_statistics(frame,stages,last_n=1)
    assert stats.statistic.tolist()==[100,55,90]
    recovered=recovery_percent(stats,1,3,relative_tolerance=0,absolute_tolerance=.005).iloc[0]
    assert (recovered.initial_statistic,recovered.recovery_statistic,recovered.recovery_percent)==(100,90,90)
    with pytest.raises(ValueError,match="设定容差"):
        recovery_percent(stats,1,3,relative_tolerance=.001,absolute_tolerance=0)
    with pytest.raises(ValueError,match="缺少阶段 4"):
        recovery_percent(stats,1,4)
    with pytest.raises(ValueError,match="只有 2 圈"):
        rate_statistics(frame,stages,last_n=3)
    with pytest.raises(ValueError,match="重叠"):
        rate_statistics(frame,pd.concat([stages,stages.iloc[[0]].assign(stage=4)]))
