"""Synthetic trace comparison and opt-in native Origin round trip."""
import hashlib
import os
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PySide6 import QtWidgets as W

from electrolab.battery_data import BatteryData, BatteryMapping, read_battery_tables
from electrolab.battery_trace import select_traces
from electrolab.battery_trace_export import export_traces, trace_export_plan
from electrolab.battery_ui import BatteryWindow
from electrolab.model import DataError


def synthetic(tmp_path):
    path = tmp_path/"循环 数据.csv"
    path.write_text("Record,Cycle,Step,Status,Qc,Qd,Voltage(mV)\n"
                    "1,1,1,CC_Chg,0,,2100\n2,1,1,CC_Chg,1,,2300\n"
                    "3,1,2,Rest,,,2200\n4,1,3,CC_DChg,,0,2200\n5,1,3,CC_DChg,,1,1900\n"
                    "6,3,4,CC_Chg,0,,2150\n7,3,4,CC_Chg,1,,2350\n"
                    "8,3,4,CC_Chg,1.5,,\n9,3,4,CC_Chg,2,,2500\n")
    raw, = read_battery_tables(path).values()
    data = BatteryData(raw, BatteryMapping("Cycle", charge="Qc", discharge="Qd", step="Step", status="Status"),
                       "Synthetic", "A")
    return data, data.cycles(mode="records", aggregation="cycle_max")


def test_selected_records_keep_gaps_and_order(tmp_path):
    data, frame = synthetic(tmp_path)
    selection = select_traces(data, frame, "3，1")
    bindings, colors, raw, points, cycles = trace_export_plan(data, selection)
    assert cycles.cycle.tolist() == [3,1] and cycles.rests.tolist() == [0,1]
    assert raw.ElectroLab_Source_Row.tolist() == list(range(2,11))
    assert len(points) == 8 and points.valid.sum() == 7
    assert len(set(colors.values())) == 2
    assert [b.curve.x for b in bindings] == [(0.,1.), (2.,), (0.,1.), (0.,1.)]
    assert bindings[-1].curve.y == (2.2,1.9)
    assert pd.isna(points.loc[~points.valid, "plot_slot"].iloc[0])
    for bad in ("1,1", "1,2", "-2", "1-3", "", "1.5"):
        with pytest.raises(DataError):
            select_traces(data, frame, bad)
    frame["excluded"] = [False,True]
    with pytest.raises(DataError, match="排除"):
        trace_export_plan(data, select_traces(data, frame, "1 3"))
    data.raw.source.path.write_text("synthetic fixture changed")
    with pytest.raises(DataError, match="源文件已变化"):
        export_traces(data, selection, tmp_path/"unpublished", _reuse_origin=False)
    assert not (tmp_path/"unpublished").exists()


def test_multi_cycle_inspector_invalidates_and_retries(tmp_path, monkeypatch):
    from PySide6 import QtCore
    from electrolab import battery_trace_export
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path/"local"))
    app = W.QApplication.instance() or W.QApplication([])
    data, frame = synthetic(tmp_path)
    window = BatteryWindow()
    window.add(data, frame, dict(mode="records", aggregation="cycle_max"))
    window.capacity.setCurrentIndex(window.capacity.findData("charge"))
    window.calculate()
    window.show_cycle(data.identifier, 1)
    d = window.trace_dialog
    d.numbers.setText("3,1")
    assert d.selection is None and not d.publish.isEnabled()
    d.overlay.click()
    assert d.table.rowCount() == 3 and len(d.plot.listDataItems()) == 3
    assert d.table.item(0,0).text() == "3" and "没有放电" in d.notice.text()
    assert d.publish.isEnabled() and d.trace is None
    d.numbers.setText("3,2")
    d.overlay.click()
    assert not d.publish.isEnabled() and not d.plot.listDataItems()
    window.show_cycle(data.identifier, 1)
    assert d.trace.cycle == 1 and d.publish.isEnabled()
    d.numbers.setText("1, 3")
    d.overlay.click()
    calls = []
    def attempt(data, selection, destination, **kw):
        calls.append([t.cycle for t in selection.traces])
        if len(calls) == 1:
            raise ValueError("synthetic failure")
        return destination
    monkeypatch.setattr(battery_trace_export, "export_traces", attempt)
    monkeypatch.setattr(W.QFileDialog, "getExistingDirectory", lambda *_: str(tmp_path))
    for result in ("synthetic failure", "导出完成"):
        d.publish.click()
        deadline = QtCore.QDeadlineTimer(3000)
        while window.job and not deadline.hasExpired():
            app.processEvents()
        assert result in d.notice.text() and d.publish.isEnabled()
    assert calls == [[1,3],[1,3]]
    window.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv("ELECTROLAB_TEST_ORIGIN") != "1", reason="requires Origin")
def test_origin_selected_records(tmp_path, monkeypatch):
    from electrolab.backends import _OriginSession
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path/"settings"))
    path = Path(os.getenv("ELECTROLAB_BATTERY_TEST_FILE", "tests/artifacts/reference-1000-original.nda"))
    if not path.is_file():
        pytest.skip("requires the 1000-cycle NDA fixture")
    raw = read_battery_tables(path)["Records"]
    data = BatteryData(raw, BatteryMapping("Cycle", charge="Charge_Capacity(mAh)",
        discharge="Discharge_Capacity(mAh)", step="Step", status="Status"), "Battery", "A")
    frame = data.cycles(mode="records", aggregation="cycle_max")
    selection = select_traces(data, frame, "1,500,1000")
    out = export_traces(data, selection, tmp_path/"GCD 测试")
    assert {p.name for p in out.iterdir()} == {"GCD_Analysis.opju", "Raw_Data.xlsx"}
    records = pd.read_excel(out/"Raw_Data.xlsx", sheet_name="Records")
    points = pd.read_excel(out/"Raw_Data.xlsx", sheet_name="Plot_Data")
    expected = raw.frame[raw.frame.Cycle.isin([1,500,1000])]
    np.testing.assert_array_equal(records.ElectroLab_Source_Row, expected.Index)
    np.testing.assert_allclose(records.Voltage, expected.Voltage)
    assert hashlib.sha256(path.read_bytes()).hexdigest() == raw.source.sha256
    with _OriginSession()._connection() as (op, _):
        assert op.open(str(out/"GCD_Analysis.opju"), readonly=True)
        graph, = list(op.pages("g"))
        layer = graph[0]
        assert layer.axis("x").title == "Capacity (mAh)"
        assert layer.axis("y").title == "Voltage (V)"
        plots = layer.plot_list()
        assert len(plots) == 6
        books = {b.lname or b.name:b for b in op.pages("w")}
        assert {"Raw_Battery","Metadata","Battery_GCD_Data"} <= books.keys()
        for i, trace in enumerate(selection.traces):
            sheet = books["Battery_GCD_Data"][i]
            for j, part in enumerate(trace.parts):
                slot = 2*i+j+1
                rows = points[points.plot_slot == slot]
                np.testing.assert_allclose(rows.capacity, part.capacity)
                np.testing.assert_allclose(rows.voltage_V, part.voltage_v)
                np.testing.assert_allclose(sheet.to_list(2*j)[:len(rows)], part.capacity)
                np.testing.assert_allclose(sheet.to_list(2*j+1)[:len(rows)], part.voltage_v)
                dataset = plots[slot-1].obj.GetDatasetName()
                assert op.lt_float(dataset+"[1]") == pytest.approx(part.voltage_v[0])
        layer.axis("x").title = "Editable capacity"
        assert op.save(str(tmp_path/"edited.opju"))
