"""Native analysis-mode screenshots, with synthetic kinetic input explicitly labelled."""
from pathlib import Path
import os
os.environ['ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE']='1'
from PySide6 import QtWidgets as W
from electrolab.cv_ui import CVWindow
from electrolab.cv_analysis import PeakSpec,extract_peak
from test_cv_export_ui import prepared

root=Path(__file__).parent/'artifacts'/'analysis-ui';root.mkdir(parents=True,exist_ok=True)
app=W.QApplication.instance() or W.QApplication([])
w=CVWindow();session,cycles=prepared(root);w.session=session
chosen=[c for c in cycles if c.number==2];w.rebuild_tree([c.id for c in chosen])
for c in chosen:w.store_peak(extract_peak(c,PeakSpec('Synthetic Peak',1,.1,.5)))
w.analysis_mode.setCurrentIndex(2);w.fit_b();w.resize(1600,1000);w.show();app.processEvents()
assert len(w.analyses)==1 and abs(w.analyses[0]['b']-.5)<1e-8
w.grab().save(str(root/'b-value-after.png'))
w.kinetics_mode.setCurrentIndex(1)
for field,value in ((w.n,'1'),(w.area,'1'),(w.concentration,'0.001'),(w.temperature,'298.15')):field.setText(value)
w.confirm_model.setChecked(True);w.fit_diffusion();app.processEvents()
assert w.analyses[-1]['operation']=='apparent-diffusion'
w.grab().save(str(root/'diffusion-after.png'))
w.drawer.toggle.setChecked(False);app.processEvents();w.grab().save(str(root/'collapsed-after.png'));w.close()
print('Native b, diffusion and collapsed workspace checks passed')
