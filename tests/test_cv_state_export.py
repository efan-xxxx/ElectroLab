
import os
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from PySide6 import QtWidgets as W, QtCore as C
from electrolab.cv_ui import CVWindow
from electrolab.cv_data import CVMapping
from electrolab.cv_analysis import tafel
from electrolab.cv_export import export_cv
from electrolab.template_library import TemplateLibrary

REAL=Path(__file__).parent/"fixtures/corrtest_real_cv.txt"

def make_window(tmp_path,monkeypatch):
    if not (Path(__file__).parent/"fixtures/corrtest_real_cv.txt").is_file():
        pytest.skip("Local instrument fixture required: corrtest_real_cv.txt")
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow()
    cycles=w.session.add(REAL,CVMapping(0,1,cycle=3,current_unit="A/cm2"),"NVPF",.1)
    return app,w,[c for c in cycles if c.object_type=="full_cycle"]

def test_real_second_cycle_sync(tmp_path,monkeypatch):
    app,w,cycles=make_window(tmp_path,monkeypatch)
    assert len(cycles)==3 and all(c.complete for c in cycles)
    for c in cycles:
        w.rebuild_tree([c.id])
        plotted=w.plot.listDataItems()
        assert len(plotted)==1
        x,y=plotted[0].getData()
        assert np.array_equal(x,c.potential) and np.array_equal(y,c.current)
    w.rebuild_tree([cycles[1].id])
    curves=w.plot.listDataItems()
    assert len(curves)==1 and len(curves[0].getData()[0])==92027
    assert not curves[0].opts["clipToView"]
    assert w.selected_cycles()[0].number==2
    w.peak_low.setText("3.4");w.peak_high.setText("4.3")
    w.find_peaks()
    assert all(p["cycle"]==2 for p in w.peaks)
    w.low.setText("3.5");w.high.setText("3.6")
    w.fit_tafel()
    assert w.analyses[-1]["cycle"]==2
    w.rebuild_tree([cycles[2].id])
    assert not w.peaks and not w.analyses and w.summary.rowCount()==0
    first=w.session.revise([cycles[0].id],number=9,rate_mV_s=.2,complete=False)
    assert first[0].rate==.0002 and not first[0].complete
    split=w.session.revise([first[0].id],split_at=50000)
    assert len(split)==2
    merged=w.session.revise([c.id for c in split],number=1,merge=True)
    assert len(merged)==1
    w.session.restore_automatic()
    assert len(w.session.cycles)==5 and all(c.rate==.0001 for c in w.session.cycles.values())
    w.close()


def test_independent_samples_keep_their_own_fits(tmp_path,monkeypatch):
    app,w,cycles=make_window(tmp_path,monkeypatch)
    other=[c for c in w.session.add(REAL,CVMapping(0,1,cycle=3,current_unit="A/cm2"),"Other sample",.1) if c.object_type=="full_cycle"]
    selected=[cycles[1],other[1]]
    for c in selected:
        w.rebuild_tree([c.id])
        w.low.setText("3.5");w.high.setText("3.6")
        w.fit_tafel()
        assert len(w.analyses)==1 and w.analyses[0]["cycle_id"]==c.id
    w.rebuild_tree([c.id for c in selected])
    assert {a["cycle_id"] for a in w.analyses}=={c.id for c in selected}
    assert {a["sample"] for a in w.analyses}=={"NVPF","Other sample"}
    assert w.summary.rowCount()==2
    w.close()

@pytest.mark.origin
@pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN")!="1",reason="requires Origin")
def test_three_file_export_actual(tmp_path,monkeypatch):
    app,w,cycles=make_window(tmp_path,monkeypatch)
    c=cycles[1]
    result=tafel(c,1,3.5,3.6,peak_name="Ox")
    half=list(w.session.cycles.values())[-1]
    half_fit=tafel(half,-1,3.5,3.6,peak_name="Red")
    out=export_cv(w.session,[c.id,half.id],[dict(operation="apparent-tafel",**result),
                  dict(operation="apparent-tafel",**half_fit)],tmp_path/"result",
                  template="builtin-cv",library=w.library,width=600)
    assert {p.name for p in out.iterdir()}=={"CV_Analysis.opju","Raw_Data.xlsx","Tafel_Fitting.xlsx"}
    summary=pd.read_excel(out/"Tafel_Fitting.xlsx",sheet_name="Summary")
    points=pd.read_excel(out/"Tafel_Fitting.xlsx",sheet_name="Fitting_Data")
    assert list(summary["object_type"])==["full_cycle","half_cycle"]
    metadata=pd.read_excel(out/"Raw_Data.xlsx",sheet_name="Cycle_Metadata")
    assert list(metadata["object_type"])==["half_cycle","full_cycle","full_cycle","full_cycle","half_cycle"]
    assert "Segments" in pd.ExcelFile(out/"Raw_Data.xlsx").sheet_names
    assert set(points.loc[points["CycleID"]==half.id,"SourceRow"])<=set(half.source_rows)
    assert all(points.loc[points["CycleID"]==half.id,"direction"]==-1)
    points=points.loc[points["CycleID"]==c.id]
    assert summary.iloc[0]["Cycle"]==2
    assert summary.iloc[0]["Apparent_Tafel_Slope_mV_dec"]==pytest.approx(result["apparent_tafel_mV_dec"])
    assert np.allclose(points["PredictedPotential_V"],result["fitted"])
    assert np.allclose(points["Residual_V"],np.array(result["y"])-result["fitted"])
    import subprocess,sys
    code = '''
import sys
from electrolab.backends import _OriginSession
with _OriginSession()._connection() as (op,_):
    assert op.open(sys.argv[1],readonly=True)
    books=list(op.pages("w"))
    metadata=next(s for b in books for s in b if s.lname=="CV Object Metadata").to_df()
    assert set(metadata["object_type"])=={"full_cycle","half_cycle"}
    summary=next(s for b in books for s in b if s.lname=="Tafel Summary")
    frame=summary.to_df()
    assert abs(float(frame["Apparent_Tafel_Slope_mV_dec"].iloc[0])-float(sys.argv[2]))<1e-8
    graph=next(op.pages("g"))
    graph[0].axis("x").title="Edited CV potential"
    summary.from_list(0,["Editable sample"])
    assert op.save(sys.argv[3])
'''
    checked=subprocess.run([sys.executable,"-c",code,str(out/"CV_Analysis.opju"),
                str(result["apparent_tafel_mV_dec"]),str(tmp_path/"edited.opju")],
                capture_output=True,text=True,timeout=90)
    assert checked.returncode==0,checked.stderr

    w.close()

def test_revision_does_not_convert_twice(tmp_path):
    from electrolab.cv_data import CVSession
    path=tmp_path/"units.csv"
    path.write_text("E,I,Cycle\n0,1,1\n1,2,1\n0,1,1")
    session=CVSession()
    c=session.add(path,CVMapping(0,1,cycle=2,current_unit="mA"),"unit",.1)[0]
    revised=session.revise([c.id],current_unit="A",rate_mV_s=.1)[0]
    assert revised.current[0]==1 and revised.rate==.0001
    again=session.revise([revised.id],rate_mV_s=.1)[0]
    assert again.current[0]==1 and again.rate==.0001
