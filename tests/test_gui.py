import os
from pathlib import Path
from time import monotonic

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")
pytest.importorskip("pyqtgraph")

from electrolab.backends import MockBackend
from electrolab.gui import Workbench
from electrolab.workflow import export_xrd


def test_workbench_import_map_preview_and_export(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = Workbench()
    source = tmp_path / "spectrum.txt"
    source.write_text("Angle Count Blank\n20 2 10\n25 5 22\n30 3 11")
    window.load(source)
    window.y.setCurrentIndex(2)
    window.color.setText("#113355")
    window.refresh()
    x, y = window.line.getData()
    assert list(x) == [20, 25, 30]
    assert list(y) == [10, 22, 11]
    assert window.raw.rowCount() == 3
    output = tmp_path / "mock"
    window.start_job(export_xrd, window.curve, window.style, output, MockBackend())
    deadline = monotonic() + 5
    while window.job is not None and monotonic() < deadline:
        app.processEvents()
        window.thread().msleep(5)
    assert window.job is None
    assert (output / "mock-plot.json").exists()
    assert "任务完成" in window.log.toPlainText()
    window.close()


def test_template_workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = Workbench()
    assert window.stack.currentIndex() == 0 and not window.log.isVisible()
    path = tmp_path / "mock.otpu"
    path.write_bytes(b"synthetic mock only")
    key = window.library.import_file(path)
    window.library.set_default("XRD", key)
    window.reload_templates()
    assert window.templates.currentData() == key
    data = tmp_path / "two.csv"
    data.write_text("angle,a,b\n20,4,8\n30,6,9")
    window.load(data)
    window.add_binding()
    window.y.setCurrentIndex(2)
    window.add_binding()
    window.backend.setCurrentIndex(1)
    window.apply_template()
    deadline = monotonic() + 10
    while window.job and monotonic() < deadline:
        app.processEvents()
        window.thread().msleep(5)
    assert window.last_result and (window.last_result / "mock-plot.json").is_file()
    assert len(window.bindings) == 2 and window.tabs.currentIndex() == 3
    window.close()

def test_manual_start_line_recovers_generic_file(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = Workbench()
    path = tmp_path / "仪器 前言.csv"
    original = b'note\r\n"broken preamble\r\nAngle,Count\r\n10,20\r\n\r\n11,22\r\n'
    path.write_bytes(original)
    window.load(path)
    assert window.curve is None
    window.start_line.setValue(3)
    assert window.curve.y == (20, 22)
    assert window.table.lines == (4, 6)
    assert window.curve.source.start_line == 3
    window.add_binding()
    window.start_line.setValue(5)
    assert window.curve is None and not window.bindings
    assert path.read_bytes() == original
    window.close()
