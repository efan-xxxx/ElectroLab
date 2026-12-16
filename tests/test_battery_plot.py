"""Known-result independent-cell statistics; all input data here are synthetic."""
import os
import numpy as np
import pandas as pd
import pytest
from electrolab.battery_plot import battery_plot_plan
from electrolab.battery_data import BatteryData,BatteryMapping,read_battery_tables
from electrolab.battery_export import export_battery
from test_battery_ui_export import prepared


def frames():
    return [pd.DataFrame(dict(sample=['S']*3,cell=[cell]*3,cycle=[1,2,3],
             discharge=q,capacity_unit=['mAh']*3,dataset_id=[cell]*3))
            for cell,q in [('A',[100,80,60]),('B',[120,100,80])]]


def test_exact_cycles_and_sample_sd():
    source=frames();before=[f.copy(deep=True) for f in source]
    plan=battery_plot_plan(source,None,mode='replicate')
    np.testing.assert_allclose(plan.table.y,[110,90,70])
    np.testing.assert_allclose(plan.table.std_capacity,[np.sqrt(200)]*3)
    assert plan.table['count'].tolist()==[2]*3
    short=source[1].iloc[[0,2]]
    plan=battery_plot_plan([source[0],short],None,mode='replicate')
    assert plan.table['count'].tolist()==[2,1,2] and np.isnan(plan.table.std_capacity.iloc[1])
    assert all(a.equals(b) for a,b in zip(source,before))
    with pytest.raises(ValueError,match='两颗'):battery_plot_plan([source[0]],None,mode='replicate')
    with pytest.raises(ValueError,match='重复圈'):battery_plot_plan([source[0],source[0]],None)


def test_retention_and_stage_statistics():
    plan=battery_plot_plan(frames(),None,mode='retention',reference=2)
    np.testing.assert_allclose(plan.table.y,[125,100,75,120,100,80])
    rows=[]
    for cell,values in [('A',[100,50,90]),('B',[120,60,108])]:
        for stage,(rate,value) in enumerate(zip([.1,1,.1],values),1):
            rows.append(dict(sample='S',cell=cell,stage=stage,rate=rate,statistic=value,last_n=3,
                             start_cycle=stage*10,end_cycle=stage*10+2,dataset_id=cell))
    result=pd.DataFrame(rows)
    plan=battery_plot_plan(frames(),result,mode='stage_retention')
    np.testing.assert_allclose(plan.table.y,[100,50,90]*2)
    assert plan.table.x.tolist()==[1,2,3]*2  # repeated 0.1 C remains a separate stage
    plan=battery_plot_plan(frames(),result,mode='stage_replicate')
    np.testing.assert_allclose(plan.table.y,[110,55,99])
    assert plan.table.alignment.eq('stage_order').all()
    result.loc[4,'rate']=2
    with pytest.raises(ValueError,match='倍率不一致'):battery_plot_plan(frames(),result,mode='stage_replicate')


def two_cell_window(tmp_path,monkeypatch):
    app,w,d=prepared(tmp_path,monkeypatch)
    raw=d.raw
    second=BatteryData(raw,d.mapping,d.sample,'Cell 2')
    f=second.cycles();f['discharge']*=1.2
    w.add(second,f,dict(mode='summary',aggregation=None,ce_ratio=None))
    return app,w,[d,second]


def test_preview_plan_and_invalidation(tmp_path,monkeypatch):
    app,w,ds=two_cell_window(tmp_path,monkeypatch)
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('replicate'));w.calculate()
    assert w.results is not None and w.plot_plan.table.y.iloc[0]==110
    assert w.plot_table.rowCount()==9
    assert len(w.plot.listDataItems())==1
    assert not any(type(item).__name__=='ErrorBarItem' for item in w.plot.items())
    assert all('标准差' not in w.plot_mode.itemText(i) for i in range(w.plot_mode.count()))
    w.mode.setCurrentIndex(1);w.plot_mode.setCurrentIndex(w.plot_mode.findData('stage_replicate'));w.calculate()
    assert w.plot_plan.table.y.tolist()==[110,55,99]
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('stage_retention'));assert w.results is None
    w.calculate();assert w.plot_plan.table.y.tolist()==[100,50,90]*2
    w.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
def test_origin_no_errorbars_and_excel(tmp_path,monkeypatch):
    app,w,ds=two_cell_window(tmp_path,monkeypatch)
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('replicate'));w.calculate()
    out=export_battery(ds,w.views,w.results,tmp_path/'result',library=w.library,plot_mode='replicate')
    assert len(list(out.iterdir()))==3
    data=pd.read_excel(out/'Cycling_Results.xlsx',sheet_name='Plot_Data')
    np.testing.assert_allclose(data.std_capacity,w.plot_plan.table.std_capacity)
    from electrolab.backends import _OriginSession
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(out/'Cycling_Analysis.opju'),readonly=True)
        graph=next(op.pages('g'));plots=graph[0].plot_list()
        assert plots
        books=list(op.pages('w'))
        sheet=next(s for b in books if b.lname=='Battery_Plot_Data' for s in b)
        assert len(plots)==1 and graph[0].get_int('plot1.pid')!=231
        assert graph.save_fig(str(tmp_path/'native-no-errorbars.png'),width=1400)
        graph=op.find_graph(graph.name)
        # A user-provided template may itself contain error bars. Remove those
        # only from its new instance, preserving the source and main styles.
        sheet.from_list(2,[99]*9,axis='E')
        graph[0].add_plot(sheet,coly=1,colx=0,colyerr=2,type=231)
        graph[0].set_int('plot1.color',op.ocolor('#197d89'));graph[0].set_float('plot1.line.width',2.5)
        assert op.save(str(tmp_path/'edited.opju'))
        graph[0].remove_plot(1);assert op.save(str(tmp_path/'bare.opju'))
        del graph,plots,books,sheet
        op.new()
    # Both template variants must produce ordinary editable mean curves.
    from electrolab.template_library import TemplateLibrary
    library=TemplateLibrary(tmp_path/'templates')
    w.frames[ds[1].identifier]['discharge']*=7/6
    w.calculate()
    assert w.plot_plan.table.y.iloc[0]==120
    for name in ('edited','bare'):
        key=library.import_file(tmp_path/f'{name}.opju')
        out=export_battery(ds,w.views,w.results,tmp_path/f'reused-{name}',library=library,template=key,plot_mode='replicate')
        with _OriginSession()._connection() as (op,_):
            assert op.open(str(out/'Cycling_Analysis.opju'),readonly=True)
            graph=next(op.pages('g'));plots=graph[0].plot_list()
            assert len(plots)==1 and graph[0].get_int('plot1.pid')!=231
            assert op.lt_float(plots[0].obj.GetDatasetName()+'[1]')==pytest.approx(120)
            assert graph[0].get_int('plot1.color')==op.ocolor('#197d89')
            assert graph[0].get_float('plot1.line.width')==pytest.approx(2.5)
            assert graph[0].axis('y').title=='Capacity (mAh)'
            del graph,plots
            op.new()
    w.close()

def test_rate_annotations_preserve_original_intervals(tmp_path,monkeypatch):
    app,w,ds=two_cell_window(tmp_path,monkeypatch)
    w.mode.setCurrentIndex(1)
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('rate_labels'))
    w.calculate()
    labels=w.plot_plan.labels
    assert [s['text'] for s in labels]==['0.1 C','1 C','0.1 C']
    assert [s['x'] for s in labels]==[2,5,8]
    assert w.plot_plan.table.x.tolist()==list(range(1,10))*2
    w.frames[ds[1].identifier].loc[3,'rate']=.1
    w.calculate()
    assert w.plot_plan is None and '阶段边界不同' in w.log.toPlainText()
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('capacity'));w.calculate()
    assert w.plot_plan.labels==[]
    w.close()
