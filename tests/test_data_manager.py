from pathlib import Path
import hashlib
from concurrent.futures import Future
import pytest
from PySide6 import QtWidgets as W
from electrolab.gui import Workbench
from electrolab.backends import MockBackend, OriginBackend
from electrolab.workflow import export_xrd


def select(window, *ids):
    window.data_grid.clearSelection()
    for row in range(window.data_grid.rowCount()):
        if window.data_grid.item(row,0).data(256) in ids:
            for col in range(6):
                window.data_grid.item(row,col).setSelected(True)


@pytest.fixture
def workstation(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    app = W.QApplication.instance() or W.QApplication([])
    window = Workbench()
    yield window
    window.close()


def test_remove_and_keep_other_mapping(workstation, tmp_path, monkeypatch):
    w = workstation
    paths=[]
    for folder in ("A", "B"):
        path=tmp_path / folder / "same.csv"
        path.parent.mkdir()
        path.write_text("angle,a,b\n20,4,10\n30,6,12")
        paths.append(path)
        w.load(path)
        w.y.setCurrentIndex(2)
        w.add_binding()
    a,b = list(w.project.datasets)
    original = [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]
    assert len(w.bindings) == 2
    history = export_xrd(w.curve,w.style,tmp_path/"history",MockBackend())
    w.last_result = history
    select(w,a)
    captured=[]
    def cancel(*args):
        captured.append(args[2])
        return W.QMessageBox.StandardButton.No
    monkeypatch.setattr(W.QMessageBox,"question",cancel)
    w.delete_selected()
    assert a in w.project.datasets and len(w.bindings)==2 and w.last_result==history
    assert "用于绘图" in captured[0]
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args: W.QMessageBox.StandardButton.Yes)
    w.delete_selected()
    assert list(w.project.datasets)==[b] and len(w.bindings)==1
    assert all(bind.curve.sample.identifier==b for bind in w.bindings.values())
    assert w.last_result is None and (history/"run.json").exists()
    w.activate_dataset(b)
    assert w.y.currentIndex()==2 and w.curve.y==(10,12)
    w.project.datasets[b].status = "已处理"
    w.activate_dataset(b)
    assert w.project.datasets[b].status == "已处理"
    out=export_xrd(w.curve,w.style,tmp_path/"B-out",MockBackend())
    assert (out/"run.json").exists()
    select(w,b)
    w.delete_selected()
    assert not w.project.datasets and not w.bindings and w.curve is None
    assert w.files.count()==0 and w.raw.rowCount()==0
    assert [hashlib.sha256(p.read_bytes()).hexdigest() for p in paths]==original


def test_batch_errors_details_and_running(workstation,tmp_path,monkeypatch):
    if not (Path(__file__).parent/"fixtures/smartlab_2.txt").is_file():
        pytest.skip("Local instrument fixture required: smartlab_2.txt")
    w=workstation
    w.load(Path(__file__).parent/"fixtures/smartlab_2.txt")
    a=w.project.active_id
    w.load(tmp_path/"missing.txt")
    b=w.project.active_id
    assert w.data_grid.rowCount()==2 and w.project.datasets[b].status=="异常"
    select(w,a)
    assert "3501" in w.data_detail.toPlainText() and "751" in w.data_detail.toPlainText()
    w.data_kind.setCurrentText("Raman")
    w.save_kind()
    assert w.project.datasets[a].kind=="Raman"
    w.data_grid.selectAll()
    assert len(w.selected_ids())==2
    w.job=Future()
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args: W.QMessageBox.StandardButton.Yes)
    w.delete_selected()
    assert len(w.project.datasets)==2
    w.job=None
    w.delete_selected()
    assert not w.project.datasets


@pytest.mark.origin
@pytest.mark.skipif(__import__("os").getenv("ELECTROLAB_TEST_ORIGIN")!="1",reason="requires Origin")
def test_real_import_and_export_after_removal(workstation,tmp_path,monkeypatch):
    if not (Path(__file__).parent/"fixtures/smartlab_2.txt").is_file():
        pytest.skip("Local instrument fixture required: smartlab_2.txt")
    w=workstation
    path=Path(__file__).parent/"fixtures/smartlab_2.txt"
    w.load(path)
    a=w.project.active_id
    w.add_binding()
    w.load(path)
    b=w.project.active_id
    w.add_binding()
    select(w,a)
    monkeypatch.setattr(W.QMessageBox,"question",lambda *args: W.QMessageBox.StandardButton.Yes)
    w.delete_selected()
    assert w.project.active_id==b
    export_xrd(w.curve,w.style,tmp_path/"smartlab-origin",OriginBackend())
    assert (tmp_path/"smartlab-origin/xrd.opju").stat().st_size>0
    assert (tmp_path/"smartlab-origin/xrd.png").read_bytes().startswith(b"\x89PNG")
