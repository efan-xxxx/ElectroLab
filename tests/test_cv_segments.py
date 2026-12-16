"""Real measured traces are cropped/repeated only for boundary regression, not new experiments."""
from pathlib import Path
from dataclasses import replace
import hashlib
import numpy as np
import pandas as pd
import pytest
from PySide6 import QtWidgets as W
from electrolab.cv_data import CVSession,CVMapping,object_metadata
from electrolab.cv_segments import detect_segments
from electrolab.cv_analysis import branch,tafel
from electrolab.cv_ui import CVWindow

REAL=Path(__file__).parent/"fixtures/corrtest_real_cv.txt"


@pytest.fixture(scope="module")
def measured():
    if not (Path(__file__).parent/"fixtures/corrtest_real_cv.txt").is_file():
        pytest.skip("Local instrument fixture required: corrtest_real_cv.txt")
    s=CVSession();objects=s.add(REAL,CVMapping(0,1,cycle=3,current_unit="A/cm2"),"Real",.1)
    full=next(c for c in objects if c.complete and c.number==2)
    return objects,np.asarray(full.potential),np.asarray(full.current)


def load_trace(tmp_path,e,i,**options):
    p=tmp_path/"derived_real_boundary_case.csv"
    pd.DataFrame(dict(E=e,I=i)).to_csv(p,index=False)
    s=CVSession();cs=s.add(p,CVMapping(0,1,current_unit="A/cm2",**options),"Derived real trace",.1)
    assert {n for c in cs for n in c.source_indexes}==set(range(len(e)))
    return s,cs


@pytest.mark.parametrize("case",["one","two","one_half","leading_full","middle_start","single_partial"])
def test_real_boundary_cases(tmp_path,measured,case):
    _,e,i=measured
    turn=int(np.argmin(e));down=e[:turn+1];di=i[:turn+1];up=e[turn:];ui=i[turn:]
    expected={"one":["full_cycle"],"two":["full_cycle","full_cycle"],
              "one_half":["full_cycle","half_cycle"],"leading_full":["half_cycle","full_cycle"],
              "middle_start":["half_cycle","full_cycle","half_cycle"],"single_partial":["partial_segment"]}
    if case=="one":x,y=e,i
    elif case=="two":x,y=np.r_[e,e[1:]],np.r_[i,i[1:]]
    elif case=="one_half":x,y=np.r_[e,down[1:]],np.r_[i,di[1:]]
    elif case=="leading_full":x,y=np.r_[down[len(down)//2:],up,down[1:]],np.r_[di[len(di)//2:],ui,di[1:]]
    elif case=="middle_start":x,y=np.r_[down[len(down)//2:],up,down[1:]],np.r_[di[len(di)//2:],ui,di[1:]];x,y=x[:-(len(down)//2)],y[:-(len(di)//2)]
    else:x,y=down[:1000],di[:1000]
    # middle-start validation uses 2 OCP-start repetitions, exposing both unmatched edge scans.
    if case=="middle_start":
        x=np.r_[down[len(down)//2:],up,down[1:],up[1:len(up)//2]]
        y=np.r_[di[len(di)//2:],ui,di[1:],ui[1:len(ui)//2]]
    s,cs=load_trace(tmp_path,x,y)
    assert [c.object_type for c in cs]==expected[case]
    assert all(c.complete==(c.object_type=="full_cycle") for c in cs)
    if case=="leading_full":assert cs[0].position=="leading"
    if case=="one_half":assert cs[-1].position=="trailing"


def test_noise_detection_keeps_measured_values(tmp_path,measured):
    _,e,i=measured
    noisy=e+np.random.default_rng(3).normal(0,.00012,len(e))
    s,cs=load_trace(tmp_path,noisy,i,min_segment_span_V=.01,smooth_window=5,min_turn_distance=5)
    assert len(cs)==1 and cs[0].complete and len(cs[0].segments)==2
    assert np.allclose(cs[0].potential,noisy,atol=1e-14)
    assert np.allclose(cs[0].current,i,atol=1e-14)


def test_instrument_segment_and_direction_priority(tmp_path):
    p=tmp_path/"steps.csv"
    e=np.r_[np.linspace(0,1,51),np.linspace(1,0,51)[1:],np.linspace(0,1,51)[1:]]
    pd.DataFrame(dict(E=e,I=np.exp(e),Segment=[1]*51+[2]*50+[3]*50,
                      Direction=["oxidation"]*51+["reduction"]*50+["oxidation"]*50)).to_csv(p,index=False)
    s=CVSession();cs=s.add(p,CVMapping(0,1,segment=2,direction=3),"Instrument",.1)
    assert [c.object_type for c in cs]==["full_cycle","half_cycle"]
    assert cs[-1].direction==1 and cs[-1].segments[0].label=="3"
    # The same three branches can be paired with an explicitly chosen cycle phase.
    s=CVSession();cs=s.add(p,CVMapping(0,1,cycle_phase=-1),"Instrument",.1)
    assert [c.object_type for c in cs]==["half_cycle","full_cycle"]


def test_manual_types_boundaries_direction_and_restore(tmp_path,measured):
    _,e,i=measured;s,cs=load_trace(tmp_path,np.r_[e,e[1:]],np.r_[i,i[1:]])
    split=s.revise([cs[0].id],split_at=cs[0].source_rows[int(np.argmin(e))],object_type="half_cycle",direction=-1)
    assert len(split)==2 and all(c.object_type=="half_cycle" and not c.complete for c in split)
    assert len(branch(split[0],-1))==len(split[0].potential)
    with pytest.raises(ValueError):branch(split[0],1)
    merged=s.revise([c.id for c in split],merge=True,object_type="full_cycle",direction=0,complete=True)
    assert len(merged)==1 and merged[0].complete
    corrected=s.revise([merged[0].id],start=merged[0].source_rows[10],object_type="partial_segment",position="leading")
    assert corrected[0].source_indexes[0]==10 and not corrected[0].complete
    s.restore_automatic();assert set(s.cycles)=={c.id for c in cs}


def test_half_ui_analysis_and_selection(tmp_path,monkeypatch,measured):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    app=W.QApplication.instance() or W.QApplication([]);w=CVWindow()
    before=hashlib.sha256(REAL.read_bytes()).hexdigest()
    cs=w.session.add(REAL,CVMapping(0,1,cycle=3,current_unit="A/cm2"),"Real",.1)
    assert [c.object_type for c in cs]==["half_cycle","full_cycle","full_cycle","full_cycle","half_cycle"]
    half=cs[-1];w.select_object(half.id)
    assert w.checked_ids()==[half.id] and w.current_cycle().id==half.id
    curve=w.plot.listDataItems()[0]
    assert np.array_equal(curve.getData()[0],half.potential)
    w.peak_low.setText("3.4");w.peak_high.setText("4.25");w.polarity.setCurrentIndex(1);w.find_peaks()
    assert w.peaks and all(p["cycle_id"]==half.id and p["object_type"]=="half_cycle" for p in w.peaks)
    w.low.setText("3.5");w.high.setText("3.6");w.fit_tafel()
    assert w.analyses[-1]["cycle_id"]==half.id and w.analyses[-1]["object_type"]=="half_cycle"
    assert w.summary.item(w.summary.rowCount()-1,0).text().startswith(half.object_name)
    assert w.plot.viewRange()[1][1]-w.plot.viewRange()[1][0]<.01
    w.select_object(cs[1].id);assert not w.peaks and not w.analyses
    assert hashlib.sha256(REAL.read_bytes()).hexdigest()==before
    w.close()


def test_resegment_parameters_and_rollback(tmp_path,measured):
    _,e,i=measured
    s,cs=load_trace(tmp_path,np.r_[e,e[:len(e)//2]],np.r_[i,i[:len(i)//2]])
    old=set(s.cycles)
    with pytest.raises(ValueError):s.resegment([cs[0].id],smooth_window=2)
    assert set(s.cycles)==old
    fresh=s.resegment([cs[0].id],cycle_phase=1,smooth_window=3,min_segment_span_V=.02)
    assert set(s.cycles).isdisjoint(old)
    assert [c.object_type for c in fresh]==["half_cycle","full_cycle"]
    s.revise([fresh[0].id],object_type="partial_segment",direction=1)
    s.restore_automatic();assert set(s.cycles)=={c.id for c in fresh}


def test_partial_segments_not_forced_into_cycles(tmp_path):
    e=np.concatenate([np.linspace(a,b,31)[int(k>0):] for k,(a,b) in enumerate(zip([0,.5,.3,.7],[.5,.3,.7,.4]))])
    _,cs=load_trace(tmp_path,e,np.exp(e))
    assert all(not c.complete for c in cs)
    assert any(c.object_type=="partial_segment" for c in cs)
    constant=tmp_path/"hold.csv";pd.DataFrame(dict(E=[.5]*20,I=np.arange(20))).to_csv(constant,index=False)
    cs=CVSession().add(constant,CVMapping(0,1),"Hold",.1)
    assert len(cs)==1 and cs[0].direction==0 and cs[0].object_type=="partial_segment"


def test_nonadjacent_merge_rejected(tmp_path,measured):
    _,e,i=measured;s,cs=load_trace(tmp_path,np.r_[e,e[1:],e[1:]],np.r_[i,i[1:],i[1:]])
    with pytest.raises(ValueError,match="相邻"):s.revise([cs[0].id,cs[2].id],merge=True)


def test_ocp_closed_loop_has_three_segments(tmp_path):
    e=np.r_[np.linspace(.4,1,61),np.linspace(1,0,101)[1:],np.linspace(0,.4,41)[1:]]
    _,cs=load_trace(tmp_path,e,np.exp(e))
    assert len(cs)==1 and cs[0].complete and len(cs[0].segments)==3


def test_shared_segment_boundary_is_editable(tmp_path,measured):
    _,e,i=measured;s,cs=load_trace(tmp_path,e,i);c=cs[0]
    turn=c.segments[0].end_index
    fresh=s.revise_segment(c.id,0,end_row=c.source_rows[turn-5],direction=1)
    assert fresh.id!=c.id and c.id not in s.cycles
    assert fresh.segments[0].end_index==fresh.segments[1].start_index==turn-5
    assert fresh.segments[0].direction==1 and fresh.method=="manual-segment"
    assert fresh.potential==c.potential and fresh.current==c.current
    assert s.automatic[c.id].segments[0].end_index==turn
    with pytest.raises(ValueError):s.revise_segment(fresh.id,1,end_row=fresh.source_rows[-1])
    s.restore_automatic();assert c.id in s.cycles


def test_rectangle_selects_same_objects_as_analysis(tmp_path,monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    app=W.QApplication.instance() or W.QApplication([]);w=CVWindow()
    e=np.r_[np.linspace(0,1,51),np.linspace(1,0,51)[1:]]
    for sample,factor in (("A",1),("B",10)):
        path=tmp_path/f"{sample}.csv";pd.DataFrame(dict(E=e,I=np.exp(e)*factor)).to_csv(path,index=False)
        w.session.add(path,CVMapping(0,1),sample,.1)
    w.rebuild_tree(list(w.session.cycles));w.show();app.processEvents()
    from PySide6 import QtCore as C,QtTest
    scene=w.plot.plotItem.vb.mapViewToScene(C.QPointF(.6,float(np.exp(.6))))
    QtTest.QTest.mouseClick(w.plot.viewport(),C.Qt.MouseButton.LeftButton,pos=w.plot.mapFromScene(scene))
    app.processEvents()
    assert [c.sample for c in w.selected_cycles()]==["A"]
    assert w.current_cycle().sample=="A"
    w.rebuild_tree(list(w.session.cycles));w.rect_action.setChecked(True)
    w.box.setPos((-.1,.8));w.box.setSize((1.2,2.5));w.apply_box()
    assert [c.sample for c in w.selected_cycles()]==["A"]
    assert w.box is None and not w.rect_action.isChecked()
    w.low.setText(".2");w.high.setText(".8");w.fit_tafel()
    assert w.analyses[-1]["sample"]=="A"
    w.close()
