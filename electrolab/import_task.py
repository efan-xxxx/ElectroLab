"""Run pure import work outside the Qt thread, with cancellable publication."""
from concurrent.futures import CancelledError
from PySide6 import QtCore, QtWidgets


def run_import_task(parent, executor, title, function, *args, **kwargs):
    dialog = QtWidgets.QDialog(parent)
    dialog.setWindowTitle(title)
    layout = QtWidgets.QVBoxLayout(dialog)
    layout.addWidget(QtWidgets.QLabel(title))
    progress = QtWidgets.QProgressBar()
    progress.setRange(0, 0)
    layout.addWidget(progress)
    cancel = QtWidgets.QPushButton("取消")
    cancel.clicked.connect(dialog.reject)
    layout.addWidget(cancel)
    future = executor.submit(function, *args, **kwargs)
    timer = QtCore.QTimer(dialog)
    timer.setInterval(25)
    timer.timeout.connect(lambda: dialog.accept() if future.done() else None)
    timer.start()
    try:
        if not dialog.exec():
            future.cancel()
            raise CancelledError()
        return future.result()
    finally:
        timer.stop()
        dialog.deleteLater()
