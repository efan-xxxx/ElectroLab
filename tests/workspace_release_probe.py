"""Exercise real layout persistence in the frozen app with isolated preferences."""
import os
from PySide6 import QtTest
from electrolab.cv_ui import CVWindow


def verify_workspace_state(app,root):
    names=('LOCALAPPDATA','ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE')
    previous={name:os.environ.get(name) for name in names}
    windows=[]
    try:
        os.environ['LOCALAPPDATA']=str(root/'isolated-layout-user')
        os.environ.pop('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE',None)
        first=CVWindow();windows.append(first);first.show();QtTest.QTest.qWait(60)
        first.analysis_mode.setCurrentIndex(2);first.drawer.toggle.setChecked(False)
        first.n.setText('7');first.close()
        second=CVWindow();windows.append(second);second.show();QtTest.QTest.qWait(60)
        assert second.analysis_mode.currentIndex()==2 and not second.drawer.toggle.isChecked()
        assert not second.n.text() and not second.session.cycles
        second._initial_balance.reset();assert second.drawer.toggle.isChecked()
        second.grab().save(str(root/'restored-layout.png'));second.close()
        return dict(restored=True,reset=True,scientific_inputs_not_reused=True)
    finally:
        for window in windows:window.close()
        for name,value in previous.items():
            if value is None:os.environ.pop(name,None)
            else:os.environ[name]=value
