"""Frozen-executable battery verification, no pytest/runtime source dependency."""
import os,hashlib
from pathlib import Path
import pandas as pd
import numpy as np
from electrolab.battery_ui import BatteryWindow
from electrolab.battery_data import BatteryData,BatteryMapping,read_battery_tables
from electrolab.battery_export import export_battery
from electrolab.template_library import TemplateLibrary


def verify_battery(app,root,origin):
    source=root/'synthetic-battery.csv'
    pd.DataFrame(dict(Cycle=range(1,10),Q=[100]*3+[50]*3+[90]*3,Rate=[.1]*3+[1]*3+[.1]*3)).to_csv(source,index=False)
    raw=next(iter(read_battery_tables(source).values()))
    d=BatteryData(raw,BatteryMapping('Cycle',discharge='Q',rate='Rate'),'Synthetic Battery','Cell 1')
    w=BatteryWindow();w.library=TemplateLibrary(root/'battery-library');w.add(d,d.cycles(),dict(mode='summary',aggregation=None,ce_ratio=None))
    w.calculate();assert w.results.retention_percent.iloc[0]==90
    report={'cycling':True}
    # Exercise the same mapping controls in two dialogs with isolated user storage.
    from electrolab.battery_ui import BatteryImportDialog
    previous_local = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(root/"preset-test-user")
    try:
        first = BatteryImportDialog(raw, "Synthetic A")
        first.fields["discharge"].setCurrentIndex(first.fields["discharge"].findData("Q"))
        first.presets.save("Synthetic mapping", first.preset_settings())
        first.close()
        restored = BatteryImportDialog(raw, "Synthetic B")
        restored.apply_preset("Synthetic mapping")
        mapped, settings = restored.parameters()
        assert mapped.sample == "Synthetic B"
        assert mapped.cycles(**settings).discharge.tolist() == [100]*3+[50]*3+[90]*3
        report["persistent_import_preset"] = True
        restored.close()
    finally:
        if previous_local is None:
            os.environ.pop("LOCALAPPDATA", None)
        else:
            os.environ["LOCALAPPDATA"] = previous_local
    second_source=root/'synthetic-battery-cell2.csv'
    pd.DataFrame(dict(Cycle=range(1,10),Q=[120]*3+[60]*3+[108]*3,Rate=[.1]*3+[1]*3+[.1]*3)).to_csv(second_source,index=False)
    second_raw=next(iter(read_battery_tables(second_source).values()))
    second=BatteryData(second_raw,d.mapping,'Synthetic Battery','Cell 2')
    w.add(second,second.cycles(),dict(mode='summary',aggregation=None,ce_ratio=None))
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('replicate'));w.calculate()
    assert w.plot_plan.table.y.iloc[0]==110 and w.plot_plan.table['count'].iloc[0]==2
    report['replicate_mean_without_errorbars']=True
    if origin:
        result=export_battery([d,second],w.views,w.results,root/'Cycling Origin',library=w.library,plot_mode='replicate')
        assert len(list(result.iterdir()))==3;report['cycling_origin']=True
        from electrolab.backends import _OriginSession
        import math
        with _OriginSession()._connection() as (op,_):
            assert op.open(str(result/'Cycling_Analysis.opju'),readonly=True)
            graph=next(op.pages('g'));plots=graph[0].plot_list()
            assert len(plots)==1 and graph[0].get_int('plot1.pid')!=231
            assert math.isclose(op.lt_float(plots[0].obj.GetDatasetName()+'[1]'),110)
            del graph,plots
            op.new()
        report['origin_without_errorbars']=True
    w.mode.setCurrentIndex(1);w.recovery.setText('3');w.calculate()
    assert w.results.recovery_percent.iloc[0]==90
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('stage_retention'));w.calculate()
    np.testing.assert_allclose(w.plot_plan.table.y,[100,50,90]*2,rtol=1e-12,atol=1e-12)
    report['stage_retention']=True
    w.show();app.processEvents();w.grab().save(str(root/'battery-workspace.png'))
    report['rate']=True
    if origin:
        result=export_battery([d,second],w.views,w.results,root/'Rate Origin',kind='Rate',library=w.library,plot_mode='stage_retention')
        assert len(list(result.iterdir()))==3;report['rate_origin']=True
    w.plot_mode.setCurrentIndex(w.plot_mode.findData('stage_bar'))
    w.calculate()
    assert w.plot_plan.table.rate.tolist()==[.1,1,.1]*2
    app.processEvents()
    w.grab().save(str(root/"rate-stage-columns.png"))
    if origin:
        out=export_battery([d,second],w.views,w.results,root/"Rate Columns",kind="Rate",
                           library=w.library,plot_mode="stage_bar")
        values=pd.read_excel(out/"Rate_Results.xlsx",sheet_name="Plot_Data")
        np.testing.assert_allclose(values.y,[100,50,90,120,60,108])
        with _OriginSession()._connection() as (op,_):
            assert op.open(str(out/"Rate_Analysis.opju"),readonly=True)
            layer=next(op.pages("g"))[0]
            columns=layer.plot_list()
            assert len(columns)==2 and all(layer.get_int(f"plot{i}.pid")==203 for i in (1,2))
            for plot,expected in zip(columns,([100,50,90],[120,60,108])):
                dataset=plot.obj.GetDatasetName()
                np.testing.assert_allclose([op.lt_float(f"{dataset}[{i}]") for i in (1,2,3)],expected)
            layer.axis("y").title="Edited capacity"
            assert op.save(str(root/"edited-rate-columns.opju"))
        report["native_editable_stage_columns"]=True
    w.plot_mode.setCurrentIndex(w.plot_mode.findData("rate_labels"))
    w.calculate()
    assert [v["text"] for v in w.plot_plan.labels]==["0.1 C","1 C","0.1 C"]
    app.processEvents()
    w.grab().save(str(root/"rate-stage-labels.png"))
    if origin:
        result=export_battery([d,second],w.views,w.results,root/"Rate Labels",kind="Rate",
                              library=w.library,plot_mode="rate_labels")
        expected=pd.read_excel(result/"Rate_Results.xlsx",sheet_name="Stage_Labels")
        np.testing.assert_allclose(expected.x,[2,5,8])
        with _OriginSession()._connection() as (op,_):
            assert op.open(str(result/"Rate_Analysis.opju"),readonly=True)
            layer=next(op.pages("g"))[0]
            objects=[layer.label(obj.Name) for obj in layer.obj.GraphObjects]
            labels=sorted((obj for obj in objects if obj.text in ("0.1 C","1 C")),
                          key=lambda obj:obj.get_float("x"))
            assert [obj.text for obj in labels]==expected.text.tolist()
            np.testing.assert_allclose([obj.get_float("x") for obj in labels],expected.x,atol=.015)
            assert all(obj.get_int("attach")==2 for obj in labels)
            labels[-1].text="Recovery"
            assert op.save(str(root/"edited-rate-labels.opju"))
        report["editable_rate_labels"]=True
    w.close()
    if os.getenv('ELECTROLAB_BATTERY_TEST_FILE'):
        source=Path(os.environ['ELECTROLAB_BATTERY_TEST_FILE']);before=hashlib.sha256(source.read_bytes()).hexdigest()
        from PySide6 import QtCore, QtWidgets
        from electrolab.battery_ui import BatteryImportDialog
        from time import perf_counter
        real=BatteryWindow()
        beats=[]
        def handle_dialog():
            beats.append(perf_counter())
            dialog=app.activeModalWidget()
            if isinstance(dialog,BatteryImportDialog):
                dialog.aggregation.setCurrentIndex(dialog.aggregation.findData("cycle_max"))
                dialog.accept()
            elif isinstance(dialog,QtWidgets.QMessageBox):
                dialog.accept()
        timer=QtCore.QTimer()
        timer.timeout.connect(handle_dialog)
        timer.start(25)
        start=perf_counter()
        try:
            real.load([source])
            data,=real.datasets.values()
            frame=real.frames[data.identifier]
            rows=len(data.raw.frame)
            assert rows==61812 and frame.cycle.tolist()==list(range(1,1001))
            assert real.plot_mode.currentData()=="capacity" and real.data_table.rowCount()==1000, real.statusBar().currentMessage()
            real.data_table.cellDoubleClicked.emit(499,2)
            inspector=real.trace_dialog
            assert inspector.isVisible() and inspector.trace.instrument_cycles==(500,)
            assert len(inspector.plot.listDataItems())==2
            for part in inspector.trace.parts:
                expected=data.raw.frame.loc[(data.raw.frame.Cycle==500)&(data.raw.frame.Status==part.state)]
                np.testing.assert_array_equal(part.voltage_v,expected.Voltage)
                np.testing.assert_array_equal(part.capacity,expected[getattr(data.mapping,part.direction)])
            inspector.next.click()
            assert inspector.trace.cycle==501
            report["cycle_inspector"]={"original_cycle":500,"charge_discharge":True,"next_cycle":501}
            inspector.numbers.setText("1, 500, 1000")
            inspector.overlay.click()
            assert [t.cycle for t in inspector.selection.traces]==[1,500,1000]
            assert len(inspector.plot.listDataItems())==6 and inspector.publish.isEnabled()
            report["gcd_overlay"]={"cycles":[1,500,1000],"branches":6}
            assert hashlib.sha256(source.read_bytes()).hexdigest()==before
            assert len(beats)>1
            report["actual_nda"]=dict(records=rows,original_cycles=len(frame),source_unchanged=True,
                                      seconds=perf_counter()-start,event_ticks=len(beats))
        finally:
            timer.stop()
            real.close()
    return report
