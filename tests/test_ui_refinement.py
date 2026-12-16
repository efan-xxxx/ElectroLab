"""Presentation-only navigation and parameter-page regression checks."""
from PySide6 import QtWidgets as W,QtTest
from test_cv_export_ui import prepared
from test_battery_ui_export import prepared as battery_prepared
from electrolab.cv_ui import CVWindow


def test_cv_segmented_navigation_and_drawer(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();w.session,cycles=prepared(tmp_path);w.rebuild_tree([cycles[0].id])
    w.show();QtTest.QTest.qWait(30)
    assert w.centralWidget().widget(2).width()>=300
    w.workspace_switch.setCurrentIndex(1)
    assert w.analysis_mode.currentIndex()==1 and w.tabs.currentIndex()==1
    w.analysis_mode.setCurrentIndex(2);assert w.workspace_switch.currentIndex()==2
    w.drawer.toggle.setChecked(False);app.processEvents();assert w.bottom.isHidden()
    w.drawer.toggle.setChecked(True);app.processEvents();assert not w.bottom.isHidden() and w.bottom.height()>30
    assert w.tree.columnWidth(0)+w.tree.columnWidth(1)<=w.tree.viewport().width()+2
    w.close()


def test_battery_parameter_sections_preserve_state(tmp_path,monkeypatch):
    app,w,d=battery_prepared(tmp_path,monkeypatch)
    w.mass.setText('12.5');w.reference.setText('2');template=w.templates.currentData()
    w.show();QtTest.QTest.qWait(30)
    assert w.form.tabs.count()==3
    for index in (2,1,0):w.form.tabs.setCurrentIndex(index);app.processEvents()
    assert w.mass.text()=='12.5' and w.reference.text()=='2' and w.templates.currentData()==template
    w.calculate();assert w.results is not None
    w.mode.setCurrentIndex(1);w.calculate();assert w.results is not None and len(w.results)==3
    assert w.form.tabs.count()==3
    w.close()
