from threading import Event
from pathlib import Path

from PySide6 import QtCore, QtWidgets
from electrolab.cv_ui import CVImportDialog, CVWindow


def test_cancel_split_never_commits(tmp_path, monkeypatch):
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    window = CVWindow()
    path = tmp_path/"扫描.csv"
    path.write_text("E,I,Cycle\n0,1,1\n1,2,1\n0,1,1")
    def confirm(dialog):
        dialog.rate.setText("0.1")
        return True
    monkeypatch.setattr(CVImportDialog, "exec", confirm)
    started, release = Event(), Event()
    def delayed_split(*args, **kwargs):
        started.set()
        release.wait(timeout=5)
        return []
    monkeypatch.setattr("electrolab.cv_ui.split_cv", delayed_split)
    timer = QtCore.QTimer()
    def cancel_split():
        dialog = app.activeModalWidget()
        if started.is_set() and dialog and dialog.windowTitle()=="正在识别 CV 扫描段":
            dialog.reject()
    timer.timeout.connect(cancel_split)
    timer.start(10)
    try:
        window.load_files([path])
        assert started.is_set()
        assert not window.session.cycles and not window.session.raw and not window.session.imports
    finally:
        release.set()
        timer.stop()
        window.close()
