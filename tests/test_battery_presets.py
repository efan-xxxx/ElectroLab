from electrolab.battery_ui import BatteryImportDialog
from electrolab.battery_data import read_battery_tables
from PySide6 import QtWidgets
import pytest


def test_persistent_mapping_with_reordered_and_missing_columns(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "user"))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    def dialog(filename, content):
        path = tmp_path / filename
        path.write_text(content, encoding="utf8")
        return BatteryImportDialog(next(iter(read_battery_tables(path).values())), path.stem)
    first = dialog("合成一.csv", "N,Q,C\n1,0.1,1\n2,0.09,2")
    first.fields["cycle"].setCurrentIndex(first.fields["cycle"].findData("N"))
    first.fields["discharge"].setCurrentIndex(first.fields["discharge"].findData("Q"))
    first.fields["rate"].setCurrentIndex(first.fields["rate"].findData("C"))
    first.unit.setCurrentText("Ah")
    name = "仪器 循环统计"
    monkeypatch.setattr(QtWidgets.QInputDialog, "getText", lambda *args: (name, True))
    first.save_preset()
    assert first.presets.names() == [name]
    with pytest.raises(ValueError, match="已存在"):
        first.presets.save(name, first.preset_settings())
    first.close()
    second = dialog("合成二.csv", "C,Q,N\n1,0.1,1\n2,0.09,2")
    second.preset.setCurrentText(name)
    second.apply_preset(name)
    data, options = second.parameters()
    assert data.sample == "合成二" and data.cell == "Cell 1"
    assert data.history[-1]["name"] == name
    frame = data.cycles(**options)
    assert frame.discharge.tolist() == [100,90] and frame.cycle.tolist() == [1,2]
    assert frame.rate.tolist() == [1,2]
    broken = dialog("缺列.csv", "N,C\n1,1")
    before = [box.currentIndex() for box in broken.fields.values()]
    with pytest.raises(ValueError, match="Q"):
        broken.apply_preset(name)
    assert [box.currentIndex() for box in broken.fields.values()] == before
    assert broken.applied_preset is None
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: QtWidgets.QMessageBox.No)
    second.remove_preset()
    assert second.presets.names() == [name]
    monkeypatch.setattr(QtWidgets.QMessageBox, "question", lambda *args: QtWidgets.QMessageBox.Yes)
    second.remove_preset()
    assert not second.presets.names()
    assert second.parameters()[0].mapping == data.mapping
    second.close()
    broken.close()

def test_record_counter_protocol_survives_reload(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path/"local"))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    path = tmp_path/"synthetic-steps.csv"
    path.write_text("Cycle,Step,Status,Charge_Capacity(mAh),Discharge_Capacity(mAh)\n"
                    "1,1,CC_Chg,100,0\n1,2,CC_DChg,0,40\n1,3,CC_DChg,0,50\n")
    raw = next(iter(read_battery_tables(path).values()))
    first = BatteryImportDialog(raw, "A")
    first.mode.setCurrentIndex(1)
    with pytest.raises(ValueError, match="计数协议"):
        first.preset_settings()
    first.aggregation.setCurrentIndex(first.aggregation.findData("step_sum"))
    first.ce.setCurrentIndex(first.ce.findData("discharge/charge"))
    first.presets.save("独立工步", first.preset_settings())
    second = BatteryImportDialog(raw, "B")
    second.apply_preset("独立工步")
    data, opts = second.parameters()
    assert opts == {"mode":"records", "aggregation":"step_sum", "ce_ratio":"discharge/charge"}
    frame = data.cycles(**opts)
    assert frame.discharge.tolist() == [90] and frame.efficiency.tolist() == [90]
    first.close()
    second.close()
