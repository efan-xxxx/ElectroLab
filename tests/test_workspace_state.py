"""Real Qt settings, stale-preview cleanup and failed-export recovery."""
from concurrent.futures import Future
from PySide6 import QtWidgets as W,QtTest
from electrolab.cv_ui import CVWindow
from test_battery_ui_export import prepared


def test_layout_restores_without_scientific_inputs(tmp_path,monkeypatch):
    monkeypatch.delenv('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE',raising=False)
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();w.show();QtTest.QTest.qWait(30)
    w.analysis_mode.setCurrentIndex(2);w.kinetics_mode.setCurrentIndex(1)
    w.n.setText('7');w.drawer.toggle.setChecked(False)
    w.centralWidget().setSizes([310,700,360]);sizes=w.centralWidget().sizes();w.close()
    # The offscreen test display can be only 800x800. Hold the client size
    # constant here to test exact splitter restoration, independently of Qt's
    # intentional screen-clamping behaviour (covered separately below).
    v=CVWindow();v.setMinimumSize(w.size());v.show();QtTest.QTest.qWait(30)
    assert v.analysis_mode.currentIndex()==2 and v.kinetics_mode.currentIndex()==1
    assert not v.drawer.toggle.isChecked()
    assert all(abs(a-b)<5 for a,b in zip(v.centralWidget().sizes(),sizes)), (sizes,v.centralWidget().sizes(),w.size(),v.size(),app.primaryScreen().availableGeometry())
    assert not v.n.text() and not v.session.cycles
    v._initial_balance.reset();assert v.drawer.toggle.isChecked() and v.analysis_mode.currentIndex()==0
    v.close()
    assert (tmp_path/'user'/'ElectroLab Studio'/'settings.ini').is_file()


def test_layout_adapts_to_smaller_display(tmp_path,monkeypatch):
    monkeypatch.delenv('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE',raising=False)
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();w.show();QtTest.QTest.qWait(30);w.close()
    v=CVWindow();v.show();QtTest.QTest.qWait(30)
    sizes=v.centralWidget().sizes()
    assert sizes[0]>=180 and sizes[1]>=300 and sizes[2]>=300
    assert sum(sizes)<=v.width() and v._initial_balance.ready
    assert not v.session.cycles
    v.close()


def test_invalid_layout_data_falls_back(tmp_path,monkeypatch):
    monkeypatch.delenv('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE',raising=False)
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();p=w._initial_balance
    p.settings.setValue(p.key+'/geometry','invalid bytes');p.settings.sync()
    w.show();QtTest.QTest.qWait(30)
    assert w.centralWidget().widget(2).width()>=300
    assert w.analysis_mode.currentIndex()==0
    w.close()


def test_cv_stale_graphs_clear_and_export_error_unlocks(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();marker=w.plot.plot([0,1],[0,1]);w.tafel_markers.append(marker)
    w.actual.setText('old Origin preview');w.invalidate_results()
    assert not w.tafel_markers and marker not in w.plot.listDataItems()
    assert any('重新导出' in item.text() for item in w.actual.scene().items() if hasattr(item,'text'))
    f=Future();f.set_exception(RuntimeError('synthetic export failure'));w.job=f
    w.centralWidget().setEnabled(False);w.findChild(W.QToolBar).setEnabled(False)
    w.export_progress=W.QProgressDialog();w.finish(f)
    assert w.job is None and w.centralWidget().isEnabled() and w.findChild(W.QToolBar).isEnabled()
    w.close()


def test_battery_export_error_keeps_dataset_usable(tmp_path,monkeypatch):
    app,w,data=prepared(tmp_path,monkeypatch);w.calculate()
    original=data.raw.source.path.read_bytes()
    f=Future();f.set_exception(RuntimeError('synthetic export failure'));w.job=f
    w.centralWidget().setEnabled(False);w.findChild(W.QToolBar).setEnabled(False);w.progress=W.QProgressDialog()
    w.finish(f)
    assert w.job is None and w.centralWidget().isEnabled() and w.findChild(W.QToolBar).isEnabled()
    w.calculate();assert w.results.retention_percent.iloc[0]==90
    assert data.raw.source.path.read_bytes()==original
    w.close()
