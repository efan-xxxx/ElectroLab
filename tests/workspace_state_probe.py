"""Native Windows layout restore on the actual screen, no scientific defaults saved."""
import os
from pathlib import Path
from PySide6 import QtWidgets as W,QtTest
from electrolab.cv_ui import CVWindow
root=Path(__file__).parent/'artifacts'/'workspace-state-native';root.mkdir(exist_ok=True)
os.environ['LOCALAPPDATA']=str(root/'user')
os.environ.pop('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE',None)
app=W.QApplication([]);screen=app.primaryScreen().availableGeometry()
w=CVWindow();w.show();QtTest.QTest.qWait(100)
w.resize(min(1400,screen.width()-40),min(880,screen.height()-80));app.processEvents()
w.centralWidget().setSizes([320,650,350]);w.analysis_mode.setCurrentIndex(2);w.drawer.toggle.setChecked(False)
before=w.centralWidget().sizes();size=w.size();w.close()
v=CVWindow();v.show();QtTest.QTest.qWait(100)
assert v.size()==size and all(abs(a-b)<5 for a,b in zip(v.centralWidget().sizes(),before))
assert v.analysis_mode.currentIndex()==2 and not v.drawer.toggle.isChecked() and not v.session.cycles
v.grab().save(str(root/'restored.png'));v._initial_balance.reset();v.close()
print('Native screen geometry, pane sizes, page and drawer restoration passed')
