import os
import numpy as np
import pytest
from electrolab.battery_export import export_battery
from electrolab.template_library import TemplateLibrary
from electrolab.backends import _OriginSession
from test_battery_ui_export import prepared


def test_dual_preview_and_manual_stage_override(tmp_path,monkeypatch):
    app,w,d=prepared(tmp_path,monkeypatch)
    w.frames[d.identifier]['efficiency']=99.5
    w.dual_axis.setChecked(True);w.calculate()
    assert w.results is not None and len(w.ce_view.addedItems)==1
    w.activation.setText('3');w.inset.setChecked(True);w.calculate()
    assert w.results is not None and len(w.inset_plot.listDataItems())==1
    assert len(w.plot.listDataItems()[0].getData()[0])==6
    w.mode.setCurrentIndex(1);w.inset.setChecked(False);w.calculate()
    assert w.stage_table.rowCount()==3
    w.manual_stages.setChecked(True)
    w.stage_table.item(1,4).setText('2')
    w.frames[d.identifier]=w.frames[d.identifier].drop(columns='rate')
    w.calculate();assert w.results is not None and w.results.rate.iloc[1]==2
    assert w.datasets[d.identifier].history[-1]['manual_stages']
    w.close()


@pytest.mark.origin
@pytest.mark.skipif(os.getenv('ELECTROLAB_TEST_ORIGIN')!='1',reason='requires Origin')
@pytest.mark.parametrize('inset',[False,True])
def test_native_dual_or_inset(tmp_path,monkeypatch,inset):
    app,w,d=prepared(tmp_path,monkeypatch)
    w.frames[d.identifier]['efficiency']=99
    if inset:w.activation.setText('3')
    w.calculate()
    # A real official two-layer Origin template validates native data binding.
    with _OriginSession()._connection() as (op,_):
        from pathlib import Path
        template=Path(op.path('e'))/'DOUBLEY.OTP'
        if inset:
            op.new();graph=op.new_graph(template=str(template.with_suffix('.otp')))
            for prop,value in [('left',55),('top',10),('width',35),('height',35)]:
                graph[1].set_float(prop,value)
                assert graph[1].get_float(prop)==pytest.approx(value,abs=.05)
            template=tmp_path/'native-inset-template.opju'
            assert op.save(str(template))
            del graph  # Release the template's COM handle before closing/reconnecting Origin.
            op.new()
    library=TemplateLibrary(tmp_path/'library');key=library.import_file(template)
    out=export_battery([d],w.views,w.results,tmp_path/'result',library=library,template=key,
                        dual_axis=not inset,inset=inset,rescale=True)
    with _OriginSession()._connection() as (op,_):
        assert op.open(str(out/'Cycling_Analysis.opju'),readonly=True)
        graph=next(op.pages('g'));layers=list(graph)
        assert len(layers)==2 and all(len(layer.plot_list())==1 for layer in layers)
        assert layers[0].axis('x').title=='Cycle number'
        expected=[100,100,100] if inset else [99]*9
        plot=layers[1].plot_list()[0];op.lt_exec(f'range batteryCheck={plot.lt_range()};')
        assert op.lt_float('batteryCheck[2]')==expected[1]
        assert layers[1].axis('y').title==('Capacity (mAh)' if inset else 'Coulombic efficiency (%)')
        if inset:
            for prop,value in [('left',55),('top',10),('width',35),('height',35)]:
                assert layers[1].get_float(prop)==pytest.approx(value,abs=.05)
        assert op.save(str(tmp_path/'edited.opju'))
    w.close()
