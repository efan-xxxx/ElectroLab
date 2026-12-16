import os
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from PySide6 import QtWidgets as W
from electrolab.battery_ui import BatteryWindow
from electrolab.battery_data import BatteryMapping,BatteryData,read_battery_tables
from electrolab.battery_export import export_battery


def prepared(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'userdata'))
    app=W.QApplication.instance() or W.QApplication([])
    p=tmp_path/'synthetic-battery.csv'
    pd.DataFrame(dict(Cycle=range(1,10),Q=[100,100,100,50,50,50,90,90,90],
                      Rate=[.1]*3+[1]*3+[.1]*3)).to_csv(p,index=False)
    raw=next(iter(read_battery_tables(p).values()))
    d=BatteryData(raw,BatteryMapping('Cycle',discharge='Q',rate='Rate'),'Synthetic','Cell 1')
    w=BatteryWindow();w.add(d,d.cycles(),dict(mode='summary',aggregation=None,ce_ratio=None))
    return app,w,d


def test_ui_cycling_rate_and_invalidation(tmp_path,monkeypatch):
    app,w,d=prepared(tmp_path,monkeypatch)
    w.end.setText('9');w.calculate()
    assert w.results.retention_percent.iloc[0]==90
    assert len(w.plot.listDataItems())==1
    w.activation.setText('2');assert w.results is None
    w.calculate();assert list(w.views[0].phase[:3])==['activation','activation','formal']
    w.mode.setCurrentIndex(1);w.recovery.setText('3');w.calculate()
    assert len(w.results)==3 and w.results.recovery_percent.iloc[0]==90
    assert w.results.dataset_id.iloc[0]==d.identifier
    w.close();w.show();assert not w.closed;w.close()


def test_confirmed_mass_conversion_preserves_input(tmp_path,monkeypatch):
    app,w,d=prepared(tmp_path,monkeypatch)
    original=w.frames[d.identifier].copy(deep=True)
    w.specific_capacity.setChecked(True);w.calculate();assert w.results is None
    w.mass.setText('10');w.calculate()
    assert w.results is not None and w.views[0].discharge.iloc[0]==10000
    assert w.results.capacity_unit.iloc[0]=='mAh/g'
    assert w.frames[d.identifier].equals(original)
    w.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
@pytest.mark.parametrize('mode,kind',[(0,'Cycling'),(1,'Rate')])
def test_real_origin_battery_export(tmp_path,monkeypatch,mode,kind):
    app,w,d=prepared(tmp_path,monkeypatch)
    w.mode.setCurrentIndex(mode);w.end.setText('9');w.calculate()
    result=export_battery([d],w.views,w.results,tmp_path/'result',kind=kind,library=w.library)
    assert {p.name for p in result.iterdir()}=={f'{kind}_Analysis.opju','Raw_Data.xlsx',f'{kind}_Results.xlsx'}
    summary=pd.read_excel(result/f'{kind}_Results.xlsx',sheet_name='Summary')
    assert len(summary)==len(w.results)
    from electrolab.backends import _OriginSession
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(result/f'{kind}_Analysis.opju'),readonly=True)
        graphs=list(op.pages('g'));assert len(graphs)==1
        assert graphs[0][0].axis('x').title=='Cycle number'
        assert 'Capacity' in graphs[0][0].axis('y').title
        assert len(graphs[0][0].plot_list())==1
        assert any((b.lname or b.name)=='Raw_Battery' for b in op.pages('w'))
        graphs[0][0].axis('x').title='Editable battery cycle'
        assert op.save(str(tmp_path/'edited.opju'))
    w.close()

def test_cancel_second_sheet_discards_pending_file(tmp_path, monkeypatch):
    from threading import Event, get_ident
    from PySide6 import QtCore
    from electrolab.battery_ui import BatteryImportDialog
    app, window, existing = prepared(tmp_path, monkeypatch)
    path = tmp_path / "两个工作表.xlsx"
    with pd.ExcelWriter(path) as writer:
        for sheet in ("First", "Second"):
            pd.DataFrame({"Cycle":[1,2], "放电容量(mAh)":[100,90]}).to_excel(
                writer, sheet_name=sheet, index=False)
    monkeypatch.setattr(BatteryImportDialog, "exec", lambda dialog: True)
    original = BatteryData.cycles
    gui_thread = get_ident()
    started, release = Event(), Event()
    processed = []
    def calculate(data, **options):
        assert get_ident() != gui_thread
        processed.append(data.raw.source.delimiter)
        if len(processed) == 2:
            started.set()
            release.wait(5)
        return original(data, **options)
    monkeypatch.setattr(BatteryData, "cycles", calculate)
    timer = QtCore.QTimer()
    def cancel():
        dialog = app.activeModalWidget()
        if started.is_set() and dialog and dialog.windowTitle() == "正在计算循环统计":
            dialog.reject()
    timer.timeout.connect(cancel)
    timer.start(10)
    try:
        window.load([path])
        assert processed == ["First", "Second"]
        assert list(window.datasets) == [existing.identifier]
        assert list(window.frames) == list(window.import_options) == list(window.datasets)
        assert window.tree.topLevelItemCount() == 1
    finally:
        release.set()
        timer.stop()
        window.close()

def test_rate_bar_preview_keeps_recovery_stage(tmp_path, monkeypatch):
    import pyqtgraph as pg
    app,w,d=prepared(tmp_path,monkeypatch)
    w.mode.setCurrentIndex(1)
    w.plot_mode.setCurrentIndex(w.plot_mode.findData("stage_bar"))
    w.calculate()
    bars=[item for item in w.plot.items() if isinstance(item,pg.BarGraphItem)]
    assert len(bars)==1
    np.testing.assert_allclose(bars[0].opts["height"],[100,50,90])
    np.testing.assert_allclose(bars[0].opts["x"],[1,2,3])
    assert w.plot_plan.table.rate.tolist()==[.1,1,.1]
    w.close()
