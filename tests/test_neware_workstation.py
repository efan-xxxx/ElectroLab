"""Synthetic report edge cases plus opt-in tests against unmodified instrument exports."""
from pathlib import Path
import hashlib
import os

import pandas as pd
import pytest
from PySide6 import QtWidgets as W

from electrolab.battery_data import read_battery_tables
from electrolab.battery_ui import BatteryWindow,BatteryImportDialog


def workspace(tmp_path,monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path/"user"))
    app=W.QApplication.instance() or W.QApplication([])
    window=BatteryWindow()
    window.mode.setCurrentIndex(1)
    def unexpected(*args):
        raise AssertionError(f"unexpected prompt: {args[1:]}")
    monkeypatch.setattr(BatteryImportDialog,"exec",unexpected)
    monkeypatch.setattr(W.QMessageBox,"warning",unexpected)
    return app,window


def test_mixed_report_auto_plot_without_rate(tmp_path,monkeypatch):
    path=tmp_path/"新威 报表.xlsx"
    with pd.ExcelWriter(path) as writer:
        pd.DataFrame([["测试信息","报告"]]).to_excel(writer,sheet_name="信息",header=False,index=False)
        pd.DataFrame([["报表"],["循环号","放电容量","放电比容量"],["","Ah","mAh/g"],
                      [4,.001,100],[5,.0009,90],["记录序号","电流/mA","电压/V"],
                      [1,-1,2.1]]).to_excel(writer,sheet_name="数据",header=False,index=False)
    app,w=workspace(tmp_path,monkeypatch)
    w.load([path])
    assert w.plot_plan.table.x.tolist()==[4,5]
    assert w.plot_plan.table.y.tolist()==[100,90]
    assert "倍率待确认" in w.statusBar().currentMessage()
    assert w.results.empty and len(w.plot.listDataItems())==1
    assert next(iter(w.datasets.values())).raw.lines==(4,5)
    w.data_table.cellDoubleClicked.emit(0,0)
    assert w.trace_dialog is None and "逐点记录" in w.statusBar().currentMessage()
    w.close()


def test_real_nda_auto_plot(tmp_path,monkeypatch):
    from PySide6 import QtCore, QtTest
    import numpy as np
    path=Path(os.environ.get("ELECTROLAB_BATTERY_TEST_FILE",
        "tests/fixtures/local-private.nda"))
    if not path.is_file():pytest.skip("real NDA unavailable")
    app,w=workspace(tmp_path,monkeypatch)
    w.load([path])
    data=next(iter(w.datasets.values()))
    assert data.mass_mg==pytest.approx(.82)
    assert data.raw.source.sha256==hashlib.sha256(path.read_bytes()).hexdigest()
    plotted=w.plot_plan.table
    assert plotted.x.tolist()==list(range(1,1001))
    assert plotted.y.iloc[0]==pytest.approx(data.raw.frame.loc[data.raw.frame.Cycle==1,"Discharge_Capacity(mAh)"].max()/.00082)
    assert len(w.plot.listDataItems())==1 and w.plot_plan.y_unit=="mAh/g"
    w.show();app.processEvents()
    w.grab().save(str(Path(__file__).parent/"artifacts"/"neware-real-rate-preview.png"))
    # Zoom to unambiguously target a single scatter marker with an actual mouse click.
    w.plot.setXRange(492,508,padding=0)
    app.processEvents()
    point=w.plot.listDataItems()[0].scatter.points()[499]
    pixel=w.plot.mapFromScene(w.plot.listDataItems()[0].scatter.mapToScene(point.pos()))
    QtTest.QTest.mouseClick(w.plot.viewport(),QtCore.Qt.MouseButton.LeftButton,pos=pixel)
    app.processEvents()
    dialog=w.trace_dialog
    assert dialog.isVisible() and dialog.trace.cycle==500
    assert dialog.trace.capacity_unit=="mAh"
    raw=data.raw.frame
    assert [part.direction for part in dialog.trace.parts]==["discharge","charge"]
    for part,column in zip(dialog.trace.parts,["Discharge_Capacity(mAh)","Charge_Capacity(mAh)"]):
        expected=raw.loc[(raw.Cycle==500)&(raw.Status==part.state)]
        np.testing.assert_array_equal(part.capacity,expected[column])
        np.testing.assert_array_equal(part.voltage_v,expected.Voltage)
        assert part.lines==tuple(expected["Index"])
    dialog.next.click()
    assert dialog.trace.instrument_cycles==(501,)
    w.data_table.cellDoubleClicked.emit(999,2)
    assert dialog.trace.cycle==1000 and not dialog.next.isEnabled()
    w.invalidate()
    assert w.trace_dialog is None and not dialog.isVisible()
    w.activation.setText("5")
    w.inset.setChecked(True)
    w.calculate()
    app.processEvents()
    inset=w.inset_plot
    scatter=inset.listDataItems()[0].scatter
    marker=scatter.points()[2]
    pixel=inset.mapFromScene(scatter.mapToScene(marker.pos()))
    QtTest.QTest.mouseClick(inset.viewport(),QtCore.Qt.MouseButton.LeftButton,pos=pixel)
    app.processEvents()
    assert w.trace_dialog.trace.instrument_cycles==(3,)
    assert hashlib.sha256(path.read_bytes()).hexdigest()==data.raw.source.sha256
    w.close()


def test_real_mixed_xlsx_preserves_record_rows():
    directory=Path(os.getenv("ELECTROLAB_BATTERY_REPORT_DIR","tests/fixtures/local-reports"))
    paths=list(directory.glob("*.xlsx"))
    if not paths:pytest.skip("real mixed-layer workbooks unavailable")
    import openpyxl
    for path in paths:
        layers=read_battery_tables(path)
        records=next(raw for raw in layers.values() if raw.metadata["layer"]=="records")
        assert "Cycle" not in records.frame and "Step" in records.frame
        book=openpyxl.load_workbook(path,read_only=True,data_only=True)
        try:
            sheet=book[records.metadata["sheet"]]
            for (_,record),line in zip(records.frame.head(3).iterrows(),records.lines):
                assert record["电压/V"]==sheet.cell(line,4).value
        finally:book.close()

def test_same_columns_different_step_protocols(tmp_path,monkeypatch):
    app,w=workspace(tmp_path,monkeypatch)
    header="Cycle,Step,Status,Charge_Capacity(mAh),Discharge_Capacity(mAh)\n"
    first=tmp_path/"A.csv"
    first.write_text(header+"1,1,CC_DChg,0,4\n1,2,CC_Chg,5,0\n")
    second=tmp_path/"B.csv"
    second.write_text(header+"1,1,CC_DChg,0,3\n1,2,Rest,0,0\n1,1,CC_DChg,0,2\n1,3,CC_Chg,6,0\n2,1,CC_DChg,0,1\n")
    calls=[]
    def confirm(dialog):
        assert dialog.aggregation.currentData() is None
        rule="step_sum" if calls else "cycle_max"
        calls.append(rule)
        dialog.aggregation.setCurrentIndex(dialog.aggregation.findData(rule))
        return True
    monkeypatch.setattr(BatteryImportDialog,"exec",confirm)
    w.load([first,second])
    assert calls==["cycle_max","step_sum"]
    frame=list(w.frames.values())[1]
    assert frame.discharge.tolist()==[5,1] and pd.isna(frame.charge.iloc[-1])
    assert len(w.plot.listDataItems())==2
    w.close()


def test_public_ndax_plot_after_protocol_confirmation(tmp_path,monkeypatch):
    path=Path(__file__).parent/"artifacts"/"neware-issue5.ndax"
    if not path.exists():pytest.skip("upstream fixture unavailable")
    app,w=workspace(tmp_path,monkeypatch)
    def confirm(dialog):
        dialog.aggregation.setCurrentIndex(dialog.aggregation.findData("step_sum"))
        return True
    monkeypatch.setattr(BatteryImportDialog,"exec",confirm)
    w.load([path])
    data=next(iter(w.datasets.values()))
    assert len(data.raw.frame)==108563 and len(w.plot.listDataItems())==1
    assert w.plot_plan.table.x.tolist()==list(range(1,45))
    w.show_cycle(data.identifier,44)
    trace=w.trace_dialog.trace
    assert trace.instrument_cycles==(44,) and trace.parts[-1].lines[-1]==108563
    assert data.raw.warnings and set(data.raw.warnings)<=set(trace.notices)
    w.close()

@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_origin_capacity_only_two_files(tmp_path,monkeypatch):
    from electrolab.battery_export import export_battery
    from electrolab.backends import _OriginSession
    app,w=workspace(tmp_path,monkeypatch)
    source=tmp_path/"容量.csv"
    source.write_text("Cycle,Discharge_Capacity(mAh)\n1,8\n2,7\n",encoding="utf8")
    w.load([source])
    from electrolab.battery_presets import read_figure_settings
    snapshot=w.settings_snapshot()
    out=export_battery(list(w.datasets.values()),w.views,w.results,tmp_path/"export",kind="Rate",workflow=snapshot)
    assert read_figure_settings(out/"Raw_Data.xlsx")==snapshot
    assert {p.name for p in out.iterdir()}=={"Rate_Analysis.opju","Raw_Data.xlsx"}
    assert pd.read_excel(out/"Raw_Data.xlsx",sheet_name="Plot_Data").y.tolist()==[8,7]
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(out/"Rate_Analysis.opju"),readonly=True)
        graph=next(op.pages('g'))
        assert len(graph[0].plot_list())==1
        graph[0].axis('y').title='Capacity verified'
        assert op.save(str(tmp_path/'editable.opju'))
        del graph
    w.close()

def test_real_rate_two_masses(tmp_path,monkeypatch):
    directory=Path(os.getenv("ELECTROLAB_BATTERY_RATE_DIR","tests/fixtures/local-rates"))
    paths=[next(directory.glob(pattern),None) for pattern in ("*rate-A.nda","*rate-B.nda")]
    if not all(paths):pytest.skip("paired real rate files unavailable")
    app,w=workspace(tmp_path,monkeypatch)
    w.load(paths)
    assert len(w.plot.listDataItems())==2
    for (key,data),mass in zip(w.datasets.items(),(.812,.94)):
        assert data.mass_mg==pytest.approx(mass)
        part=w.plot_plan.table.query("dataset_id == @key")
        assert len(part)==33
        expected=w.frames[key].discharge.to_numpy()/(mass/1000)
        import numpy as np
        np.testing.assert_allclose(part.y,expected,equal_nan=True)
        w.show_cycle(key,33)
        assert w.trace_dialog.data.raw.source.path==data.raw.source.path
        trace=w.trace_dialog.trace
        assert trace.instrument_cycles==(33,)
        raw=data.raw.frame
        for segment in trace.parts:
            expected=raw.loc[(raw.Cycle==33)&(raw.Status==segment.state)]
            np.testing.assert_array_equal(segment.voltage_v,expected.Voltage)
            np.testing.assert_array_equal(segment.capacity,expected[getattr(data.mapping,segment.direction)])
        assert sum(len(segment.lines) for segment in trace.parts)==int((raw.Cycle==33).sum())
    w.close()

@pytest.mark.parametrize("source,report,rule,ratio,count",[
    ("reference-1000-original.nda","btsda-reference-1000.xlsx","instrument","charge/discharge",1000),
    ("neware-issue5.ndax","btsda-reference-issue5.xlsx","charge_first","discharge/charge",54),
])
def test_matched_btsda_cycle_report(source,report,rule,ratio,count):
    from electrolab.battery_data import BatteryData,BatteryMapping
    from electrolab.neware_adapter import infer
    import numpy as np
    root=Path(__file__).parent/"artifacts"
    if not all((root/name).exists() for name in (source,report)):
        pytest.skip("matching local instrument and BTSDA report required")
    raw=read_battery_tables(root/source)["Records"]
    reference=pd.read_excel(root/report,sheet_name="cycle")
    assert infer(reference.columns)["efficiency"]=="充放电效率(%)"
    mapping=BatteryMapping("Cycle",charge="Charge_Capacity(mAh)",discharge="Discharge_Capacity(mAh)",step="Step",status="Status")
    data=BatteryData(raw,mapping,"sample","cell")
    result=data.cycles(mode="records",aggregation="step_sum",cycle_rule=rule,ce_ratio=ratio)
    if rule=="charge_first":
        from electrolab.battery_trace import cycle_trace
        traced=[cycle_trace(data,row) for _,row in result.iterrows()]
        assert sum(t.rest_count+sum(len(p.lines) for p in t.parts) for t in traced)==len(raw.frame)
        assert [t.cycle for t in traced]==list(range(1,55))
        assert traced[-1].parts[-1].lines[-1]==len(raw.frame)
        for trace,(_,row) in zip(traced,result.iterrows()):
            assert ",".join(map(str,trace.instrument_cycles))==row.instrument_cycles
            for direction in ("charge","discharge"):
                parts=[p for p in trace.parts if p.direction==direction]
                if parts:
                    assert sum(p.capacity.max() for p in parts)==pytest.approx(row[direction])
    assert len(result)==len(reference)==count
    np.testing.assert_array_equal(result.cycle,reference["循环号"])
    for key,label in (("charge","充电容量(Ah)"),("discharge","放电容量(Ah)")):
        np.testing.assert_allclose(result[key],reference[label]*1000,rtol=0,atol=.000051)
    np.testing.assert_allclose(result.efficiency,reference["充放电效率(%)"],rtol=0,atol=.0051)

def test_repeat_figure_new_batch_is_independent(tmp_path,monkeypatch):
    import json
    from electrolab.battery_ui import BatteryWindow
    app,w=workspace(tmp_path,monkeypatch)
    previous=tmp_path/"Raw_Data.xlsx"
    record=dict(plot=dict(capacity="discharge",plot_mode="capacity",template="line",reference=1),
                history=[dict(operation="battery-analysis",kind="Rate",mass_mg=200)])
    pd.DataFrame({"record":[json.dumps(record)]}).to_excel(previous,sheet_name="Metadata",index=False)
    new=tmp_path/"新样品.csv"
    new.write_text("Cycle,Discharge_Capacity(mAh)\n1,6\n2,5\n",encoding="utf-8")
    monkeypatch.setattr(W.QFileDialog,"getOpenFileName",lambda *args:(str(previous),""))
    monkeypatch.setattr(W.QFileDialog,"getOpenFileNames",lambda *args:([str(new)],""))
    w.repeat_figure()
    child=w.findChild(BatteryWindow)
    assert child is not None and not w.datasets
    assert child.plot_plan.table.y.tolist()==[6,5]
    assert child.mass.text()=="" and child.mode.currentIndex()==1
    child.close();w.close()

@pytest.mark.parametrize("reverse",[True,False])
def test_mixed_units_repair_without_deselecting(tmp_path,monkeypatch,reverse):
    app,w=workspace(tmp_path,monkeypatch)
    first=tmp_path/"specific.csv"
    second=tmp_path/"absolute.csv"
    first.write_text("Cycle,Discharge_Capacity(mAh/g)\n1,90\n2,80\n")
    second.write_text("Cycle,Discharge_Capacity(mAh)\n1,0.2\n2,0.1\n")
    w.load([second,first] if reverse else [first,second])
    assert len(w.ids())==2 and len(w.calculated_ids)==1
    assert w.plot_plan.table.y.tolist()==[90,80]
    w.export()
    assert "部分勾选" in w.statusBar().currentMessage()
    leaf=w.tree.topLevelItem(0 if reverse else 1).child(0).child(0)
    assert "活性质量" in leaf.text(0)
    def correct(dialog):
        assert dialog.raw.source.path==second
        dialog.file_mass.setText("2")
        return True
    monkeypatch.setattr(BatteryImportDialog,"exec",correct)
    w.tree.itemDoubleClicked.emit(leaf,0)
    assert len(w.ids())==len(w.calculated_ids)==2
    assert sorted(w.plot_plan.table.y.tolist())==[50,80,90,100]
    assert len(w.plot.listDataItems())==2
    w.close()

def test_rate_preview_keeps_valid_sample_and_incomplete_cycle(tmp_path,monkeypatch):
    app,w=workspace(tmp_path,monkeypatch)
    complete=tmp_path/"complete.csv"
    incomplete=tmp_path/"partial.csv"
    complete.write_text("Cycle,Discharge_Capacity(mAh),C-rate\n1,8,1\n2,7,1\n")
    incomplete.write_text("Cycle,Discharge_Capacity(mAh),C-rate\n1,6,1\n2,,\n")
    w.load([complete,incomplete])
    assert len(w.plot.listDataItems())==2
    assert w.plot_plan.table.y.isna().sum()==1
    w.plot_mode.setCurrentIndex(w.plot_mode.findData("stage_mean"))
    w.calculate()
    assert w.plot_plan.table.y.tolist()==[7.5]
    assert len(w.calculated_ids)==1
    w.close()
