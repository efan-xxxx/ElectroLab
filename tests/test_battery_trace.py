"""Synthetic record tables. Values are chosen to expose accidental cross-cell joins."""
import numpy as np
import pytest
from PySide6 import QtWidgets as W
from PySide6.QtCore import Qt

from electrolab.battery_data import BatteryData, BatteryMapping, read_battery_tables
from electrolab.battery_trace import cycle_trace, voltage_mapping
from electrolab.battery_ui import BatteryWindow
from electrolab.model import DataError


def records(tmp_path, voltage="电压(mV)"):
    path = tmp_path / "合成 单圈.csv"
    path.write_text(
        f"Record,Cycle,Cell,Step,Status,Charge,Discharge,{voltage}\n"
        "1,8,A,1,恒流放电,,0,3500\n"
        "2,8,B,1,恒流放电,,0,2100\n"
        "3,8,A,1,恒流放电,,0.001,3200\n"
        "4,8,B,1,恒流放电,,0.002,1800\n"
        "5,8,A,2,静置,,,3300\n"
        "6,8,A,3,恒流充电,0,,3300\n"
        "7,8,A,3,恒流充电,0.001,,bad\n"
        "8,8,A,3,恒流充电,0.002,,3700\n"
        "9,9,A,4,恒流放电,,0,3400\n"
        "10,9,A,4,恒流放电,,0.0015,3100\n"
        "11,9,A,4,恒流放电,,0,3090\n"
        "12,9,A,4,恒流放电,,0.0001,3080\n", encoding="utf-8")
    raw, = read_battery_tables(path).values()
    mapping = BatteryMapping("Cycle", charge="Charge", discharge="Discharge", status="Status",
                             step="Step", cell_column="Cell", capacity_unit="Ah")
    return BatteryData(raw, mapping, "synthetic", "")


def test_interleaved_records_rebin_and_discontinuities(tmp_path):
    data = records(tmp_path)
    original = data.raw.frame.copy()
    frame = data.cycles(mode="records", aggregation="cycle_max")
    a, b, tail = [cycle_trace(data, row) for _, row in frame.iterrows()]
    assert a.parts[0].lines == (2, 4) and b.parts[0].lines == (3, 5)
    assert a.rest_count == 1 and a.parts[1].valid.tolist() == [True, False, True]
    assert "1 条" in a.notices[0]
    assert a.capacity_unit == "Ah" and a.parts[0].capacity[-1] == .001
    assert frame.discharge.iloc[0] == 1
    np.testing.assert_allclose(b.parts[0].voltage_v, [2.1, 1.8])
    assert [part.lines for part in tail.parts] == [(10, 11), (12, 13)]
    assert "没有充电" in tail.notices[0]
    regrouped = data.cycles(mode="records", aggregation="cycle_max", cycle_rule="charge_first")
    trace = cycle_trace(data, regrouped.iloc[-1])
    assert trace.cycle == 2 and trace.instrument_cycles == (8, 9)
    assert trace.parts[0].lines == (7, 8, 9)
    with pytest.raises(DataError, match="来源已变更"):
        cycle_trace(data, frame.iloc[0])
    assert data.raw.frame.equals(original)


def test_inspector_manual_voltage_and_sample_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "settings"))
    app = W.QApplication.instance() or W.QApplication([])
    w = BatteryWindow()
    data = records(tmp_path, "Voltage")
    assert voltage_mapping(data.raw) == ("Voltage", None)
    opts = dict(mode="records", aggregation="cycle_max")
    w.add(data, data.cycles(**opts), opts)
    w.calculate()
    assert len(w.calculated_ids) == 2
    w.data_table.cellDoubleClicked.emit(0, 2)
    a = w.trace_dialog
    assert a.trace is None and "确认" in a.notice.text() and not a.plot.isVisible()
    a.unit.setCurrentText("mV")
    assert a.trace.parts[0].voltage_v[0] == 3.5
    a.next.click()
    assert a.trace.cycle == 9 and len(a.plot.listDataItems()) == 2
    w.data_table.cellDoubleClicked.emit(2, 2)
    b = w.trace_dialog
    assert not a.isVisible() and b.data.cell == "B" and b.trace is None
    b.unit.setCurrentText("mV")
    assert b.trace.parts[0].lines == (3, 5)
    monkeypatch.setattr(W.QMessageBox, "question", lambda *_: W.QMessageBox.StandardButton.Yes)
    w.remove_selected()
    assert not w.datasets and not b.isVisible() and w.trace_dialog is None
    w.close()
    app.processEvents()


@pytest.mark.parametrize("mode,mean", [(0, "replicate"), (1, "stage_replicate")])
def test_last_mean_does_not_block_next_single_cell(tmp_path, monkeypatch, mode, mean):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "settings"))
    app = W.QApplication.instance() or W.QApplication([])
    files = []
    for cell, q in [("A", 10), ("B", 20)]:
        path = tmp_path / f"{cell}.csv"
        path.write_text("Sample,Cell,Cycle,Discharge_Capacity(mAh),Rate\n"
                        f"S,{cell},1,{q},1\nS,{cell},2,{q},1\n")
        files.append(path)
    first = BatteryWindow()
    first.mode.setCurrentIndex(mode)
    first.load(files)
    first.plot_mode.setCurrentIndex(first.plot_mode.findData(mean))
    first.calculate()
    assert first.plot_plan.table.y.tolist() == ([15,15] if not mode else [15])
    first.close()
    w = BatteryWindow()
    w.mode.setCurrentIndex(mode)
    assert w.plot_mode.currentData() == mean
    w.load(files[:1])
    assert w.plot_mode.currentData() == "capacity"
    assert "先显示各电池容量" in w.statusBar().currentMessage()
    assert w.plot_plan.table.y.tolist() == [10,10]
    assert w.workflows.optional(f"@last:{mode}")["options"]["plot_mode"] == mean
    w.load(files[1:])
    assert w.plot_mode.currentData() == mean
    assert w.plot_plan.table.y.tolist() == ([15,15] if not mode else [15])
    # An explicit selection still requires actual replicates.
    w.tree.topLevelItem(1).child(0).child(0).setCheckState(0, Qt.CheckState.Unchecked)
    w.calculate()
    assert w.plot_mode.currentData() == "capacity"
    w.plot_mode.setCurrentIndex(w.plot_mode.findData(mean))
    w.calculate()
    assert w.plot_plan is None and "至少需要" in w.statusBar().currentMessage()
    w.close()
    app.processEvents()
