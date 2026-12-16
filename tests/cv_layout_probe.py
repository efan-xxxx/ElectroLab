"""Native Windows 1920x1080 viewport probes at common Qt DPI scale factors."""
import json
import os
from pathlib import Path
import sys

scale=float(sys.argv[1])
os.environ['ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE']='1'
os.environ["QT_QPA_PLATFORM"]="windows"
os.environ["QT_SCALE_FACTOR"]=str(scale)
os.environ["QT_SCALE_FACTOR_ROUNDING_POLICY"]="PassThrough"
root=Path(__file__).resolve().parent
os.environ["LOCALAPPDATA"]=str(root/"artifacts/layout-userdata")

from PySide6 import QtWidgets as W
from electrolab.cv_ui import CVWindow
from electrolab.cv_data import CVMapping

app=W.QApplication([]);w=CVWindow()
cs=w.session.add(root/"fixtures/corrtest_real_cv.txt",CVMapping(0,1,cycle=3,current_unit="A/cm2"),"NVPF-5CNT-1AF",.1)
w.rebuild_tree([c.id for c in cs])
w.resize(round(1920/scale),round(1080/scale));w.show()
for _ in range(10):app.processEvents()
w.grab().save(str(root/f"artifacts/cv-segments-layout-{scale:g}.png"))
half=cs[-1];w.select_object(half.id)
w.peak_low.setText("3.4");w.peak_high.setText("4.25");w.polarity.setCurrentIndex(1);w.find_peaks()
w.low.setText("3.5");w.high.setText("3.6");w.fit_tafel()
for _ in range(10):app.processEvents()
assert w.analyses[-1]["cycle_id"]==half.id
assert w.plot.width()>450 and w.plot.height()>250
assert w.plot.viewRange()[1][1]-w.plot.viewRange()[1][0]<.01
assert w.width()==round(1920/scale) and w.height()==round(1080/scale)
for page in (w.tabs.widget(i) for i in range(w.tabs.count())):
    assert page.horizontalScrollBar().maximum()==0
image=w.grab()
assert image.save(str(root/f"artifacts/cv-half-analysis-{scale:g}.png"))
report=dict(scale=scale,logical_window=[w.width(),w.height()],pixels=[image.width(),image.height()],
    main_plot=[w.plot.width(),w.plot.height()],selected=half.object_name,object_type=half.object_type,
    direction=half.direction,fit_object=w.analyses[-1]["cycle_id"],object_id=half.id)
(root/f"artifacts/cv-layout-{scale:g}.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report));w.close()
