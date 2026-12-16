"""Regression checks for analysis state, deletion safety and workstation controls."""
import hashlib
import os
from PySide6 import QtCore as C,QtWidgets as W,QtTest
import pytest
from electrolab.cv_ui import CVWindow
from electrolab.cv_analysis import PeakSpec,extract_peak
from test_cv_export_ui import prepared
from test_battery_plot import two_cell_window


def test_multisample_results_and_peak_recalculation(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();session,cycles=prepared(tmp_path);w.session=session
    other=session.add(cycles[0].source.path,session_mapping(),'Synthetic B')
    chosen=[c for c in cycles+other if c.number==2]
    w.rebuild_tree([c.id for c in chosen])
    for cycle in chosen:w.store_peak(extract_peak(cycle,PeakSpec('Ox',1,.1,.5)))
    w.fit_b()
    assert {(a['sample'],a['peak']) for a in w.analyses}=={('Synthetic A','Ox'),('Synthetic B','Ox')}
    assert all(a['b']==pytest.approx(.5) for a in w.analyses)
    assert w.result_card.values[0][0].text()=='0.5'
    # Explicit manual input correction, never editing the final fitted value.
    monkeypatch.setattr(W.QInputDialog,'getDouble',lambda *a,**k:(w.peaks[0]['ip']*2,True))
    monkeypatch.setattr(W.QInputDialog,'getText',lambda *a,**k:('synthetic correction',True))
    w.correct_peak(0,5);QtTest.QTest.qWait(450)
    assert len(w.analyses)==2
    assert next(a for a in w.analyses if a['sample']=='Synthetic A')['b']!=pytest.approx(.5)
    w.confirm_model.setChecked(True);assert not w.analyses
    assert w.result_card.values[0][0].text()=='—'
    w.reset_parameters();assert not w.n.text() and not w.confirm_model.isChecked()
    region=w.region.getRegion();w.high.setText('nan');w.set_region()
    assert w.region.getRegion()==region and not w.analyses
    w.drawer.toggle.setChecked(False);assert w.drawer.content.isHidden()
    w.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_removed_cv_source_not_exported(tmp_path):
    from electrolab.cv_data import CVMapping
    from electrolab.cv_export import export_cv
    from electrolab.backends import _OriginSession
    import pandas as pd
    session,cycles=prepared(tmp_path)
    b=session.add(cycles[0].source.path,CVMapping(0,1,2,3,current_unit='mA'),'B')
    session.remove_sources([cycles[0].id]);session.restore_automatic()
    out=export_cv(session,[b[0].id],[],tmp_path/'result')
    metadata=pd.read_excel(out/'Raw_Data.xlsx',sheet_name='Import_Metadata')
    assert metadata['sample'].tolist()==['B']
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(out/'CV_Analysis.opju'),readonly=True)
        graph=next(op.pages('g'));plot=graph[0].plot_list()[0]
        assert op.lt_float(plot.obj.GetDatasetName()+'[10]')==pytest.approx(b[0].current[9])
        graph[0].axis('x').title='Editable after source removal'
        assert op.save(str(tmp_path/'edited.opju'))


def session_mapping():
    from electrolab.cv_data import CVMapping
    return CVMapping(0,1,2,3)


def test_cv_undo_and_source_removal(tmp_path,monkeypatch):
    monkeypatch.setenv('LOCALAPPDATA',str(tmp_path/'user'))
    app=W.QApplication.instance() or W.QApplication([])
    w=CVWindow();session,cycles=prepared(tmp_path);w.session=session
    other=session.add(cycles[0].source.path,session_mapping(),'B')
    w.rebuild_tree([cycles[0].id]);before=hashlib.sha256(cycles[0].source.path.read_bytes()).hexdigest()
    w.capture_edit();session.revise([cycles[0].id],number=88);w.undo_edit()
    assert session.cycles[cycles[0].id].number==cycles[0].number
    w.rebuild_tree([cycles[0].id])
    monkeypatch.setattr(W.QMessageBox,'question',lambda *a:W.QMessageBox.StandardButton.No)
    w.remove_sources();assert len(session.cycles)==len(cycles+other)
    monkeypatch.setattr(W.QMessageBox,'question',lambda *a:W.QMessageBox.StandardButton.Yes)
    w.remove_sources();session.restore_automatic()
    assert set(session.cycles)=={c.id for c in other}
    assert session.raw and not w.peaks and not w.analyses
    assert hashlib.sha256(cycles[0].source.path.read_bytes()).hexdigest()==before
    w.close()


def test_battery_cancel_delete_and_other_mapping(tmp_path,monkeypatch):
    app,w,ds=two_cell_window(tmp_path,monkeypatch)
    w.calculate();original=ds[0].raw.source.path.read_bytes()
    monkeypatch.setattr(w,'ids',lambda:[ds[0].identifier])
    monkeypatch.setattr(W.QMessageBox,'question',lambda *a:W.QMessageBox.StandardButton.No)
    w.remove_selected();assert w.results is not None and len(w.datasets)==2
    monkeypatch.setattr(W.QMessageBox,'question',lambda *a:W.QMessageBox.StandardButton.Yes)
    w.remove_selected();assert w.results is None and len(w.datasets)==1
    monkeypatch.setattr(w,'ids',lambda:[ds[1].identifier])
    w.calculate();assert w.results is not None and w.views[0].discharge.iloc[0]==120
    assert ds[0].raw.source.path.read_bytes()==original
    w.mass.setText('10');w.reset_parameters();assert not w.mass.text() and w.results is None
    w.close()
