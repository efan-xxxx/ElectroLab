from pathlib import Path
import hashlib
import numpy as np
import pandas as pd
import pytest

from electrolab.cv_data import CVMapping,CVSession,read_cv_table,split_cv
from electrolab.model import DataError


def triangle():
    return np.r_[np.linspace(-1,1,41), np.linspace(1,-1,41)[1:]]


def test_auto_cycles_and_original(tmp_path):
    e=np.r_[triangle(),triangle()[1:],triangle()[1:20]]
    p=tmp_path/"cycles.csv"
    pd.DataFrame({"current":e*2,"voltage":e}).to_csv(p,index=False)
    before=hashlib.sha256(p.read_bytes()).hexdigest()
    session=CVSession()
    cycles=session.add(p,CVMapping(1,0,current_unit="mA"),"sample",.2)
    assert len(cycles)==3 and [c.complete for c in cycles]==[True,True,False]
    assert cycles[0].rate==.0002
    assert max(cycles[0].current)==.002
    assert len(cycles[0].potential)==81
    assert hashlib.sha256(p.read_bytes()).hexdigest()==before
    assert len(session.hierarchy()["sample"][.0002])==3


def test_excel_sample_rate_cycle_groups(tmp_path):
    records=[]
    for sample in ("A","B"):
        for speed in (.1,.2):
            for cycle in (1,2):
                records.extend((sample,speed,cycle,float(e),float(e*.01)) for e in triangle())
    frame=pd.DataFrame(records,columns=["sample","rate","cycle","e","i"])
    p=tmp_path/"grouped.xlsx"
    frame.to_excel(p,index=False)
    session=CVSession()
    result=session.add(p,CVMapping(3,4,1,2,0),"unused")
    assert len(result)==8
    assert set(session.hierarchy())=={"A","B"}
    assert all(c.complete for c in result)
    assert set(c.rate for c in result)=={.0001,.0002}


def test_missing_rate_bad_data(tmp_path):
    p=tmp_path/"bad.csv"
    p.write_text("e,i\n0,2\n1,3\n0,4")
    with pytest.raises(DataError,match="扫速"):
        CVSession().add(p,CVMapping(0,1),"A")
    p.write_text("e,i\n0,2\n1,nan\n0,4")
    with pytest.raises(DataError,match="原文件行 3"):
        CVSession().add(p,CVMapping(0,1),"A",1)


@pytest.mark.parametrize("reverse",[False,True])
def test_auto_scan_direction_and_boundaries(tmp_path,reverse):
    waveform=triangle()
    if reverse:
        waveform=-waveform
    e=np.r_[waveform,waveform[1:]]
    p=tmp_path/"direction.csv"
    pd.DataFrame({"E":e,"I":-abs(e)-1}).to_csv(p,index=False)
    cycles=CVSession().add(p,CVMapping(0,1),"test",1)
    assert len(cycles)==2 and all(c.complete for c in cycles)
    assert cycles[0].source_rows[-1]==cycles[1].source_rows[0]
