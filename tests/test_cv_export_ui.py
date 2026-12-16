import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from PySide6 import QtWidgets as W

from electrolab.cv_data import CVSession,CVMapping
from electrolab.cv_analysis import PeakSpec,extract_peak,b_value
from electrolab.cv_export import export_cv_advanced as export_cv
from electrolab.cv_ui import CVWindow
from electrolab.template_library import TemplateLibrary


def synthetic_file(path):
    rows=[]
    for speed in (.1,.2,.4,.8):
        for cycle in (1,2):
            e=np.r_[np.linspace(-1,1,101),np.linspace(1,-1,101)[1:]]
            i=np.r_[np.exp(-((e[:101]-.3)/.15)**2),
                    -np.exp(-((e[101:]+.3)/.15)**2)] * (speed*.001)**.5
            rows.extend((float(x),float(y),speed,cycle) for x,y in zip(e,i))
    pd.DataFrame(rows,columns=["E","I","speed","cycle"]).to_csv(path,index=False)


def prepared(tmp_path):
    path=tmp_path/"synthetic-cv.csv"
    synthetic_file(path)
    session=CVSession()
    cycles=session.add(path,CVMapping(0,1,2,3),"Synthetic A")
    return session,cycles


def test_export_excel_and_csv(tmp_path):
    session,cycles=prepared(tmp_path)
    peaks=[extract_peak(c,PeakSpec("Ox",1,.1,.5)) for c in cycles if c.number==2]
    result=b_value(peaks)
    output=export_cv(session,[c.id for c in cycles if c.number==2],
                     [dict(operation="b-value",**result),dict(operation="peak-table",peaks=peaks)],
                     tmp_path/"export")
    workbook=pd.ExcelFile(output/"cv-data.xlsx")
    assert "Raw1" in workbook.sheet_names and "Peaks" in workbook.sheet_names
    assert len(list(output.glob("cycle-*.txt")))==4
    assert len(pd.read_csv(output/"peaks.csv"))==4
    assert json.loads((output/"cv-session.json").read_text(encoding="utf-8"))["analyses"][0]["b"]==pytest.approx(.5)
    assert list(output.glob("*.opju"))==[]


def test_ui_peak_tafel_and_average(tmp_path,monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow()
    session,cycles=prepared(tmp_path)
    w.session=session
    ids=[c.id for c in cycles if c.number==2]
    w.rebuild_tree(ids)
    w.peak_low.setText(".1");w.peak_high.setText(".5")
    w.find_peaks()
    assert len(w.peaks)==4
    w.fit_b()
    assert w.analyses[-1]["b"]==pytest.approx(.5)
    from PySide6 import QtCore
    w.peak_table.item(0,0).setCheckState(QtCore.Qt.CheckState.Unchecked)
    w.refresh_peaks()
    assert w.peak_table.item(0,0).checkState()==QtCore.Qt.CheckState.Unchecked
    w.rebuild_tree([cycles[0].id,cycles[1].id])
    w.average()
    assert w.analyses[-1]["operation"]=="cycle-average"
    w.compare_cycles()
    assert w.analyses[-1]["comparisons"]
    w.low.setText(".0");w.high.setText(".15")
    w.fit_tafel()
    assert w.analyses[-1]["operation"]=="apparent-tafel"
    assert w.summary.rowCount()>=4
    w.mode.setCurrentIndex(1)
    w.check_all(False)
    w.mode.setCurrentIndex(0)
    assert w.checked_ids()==[cycles[0].id,cycles[1].id]
    w.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN")!="1",reason="requires Origin")
def test_cv_origin_complete(tmp_path):
    session,cycles=prepared(tmp_path)
    ids=[c.id for c in cycles if c.number==2]
    peaks=[extract_peak(session.cycles[key],PeakSpec("Ox",1,.1,.5)) for key in ids]
    results=[dict(operation="b-value",**b_value(peaks)),dict(operation="peak-table",peaks=peaks)]
    output=export_cv(session,ids,results,tmp_path/"CV 原生工程",library=TemplateLibrary(tmp_path/"library"),
                      template="builtin-cv",origin=True,width=700,dpi=300)
    assert (output/"xrd.png").read_bytes().startswith(b"\x89PNG")
    assert (output/"xrd.tif").stat().st_size>0 and (output/"fit-1.png").stat().st_size>0
    script="""
import sys
from electrolab.backends import _OriginSession
with _OriginSession()._connection() as (op,_):
    assert op.open(sys.argv[1])
    books=list(op.pages('w'))
    assert any('Raw CV' in b.lname for b in books)
    assert any('Processed' in b.lname for b in books)
    assert any('Fit Points' in b.lname for b in books)
    assert len(list(op.pages('g')))>=2
    g=next(op.pages('g'))
    assert len(g[0].plot_list())==4
    assert g[0].axis('x').title=='Potential (V)'
    g[0].axis('y').title='Editable CV current'
    assert g[0].axis('y').title=='Editable CV current'
    sheet=next(b[0] for b in books if 'Processed' in b.lname)
    assert abs(sheet.to_list(0)[0]+1)<1e-10
    sheet.from_list(1,[1,2,3])
    assert sheet.to_list(1)[:3]==[1,2,3]
    assert op.save(sys.argv[2])
"""
    completed=subprocess.run([sys.executable,"-c",script,str(output/"xrd.opju"),
                              str(tmp_path/"edited.opju")],capture_output=True,text=True,timeout=60)
    assert completed.returncode==0,completed.stderr
