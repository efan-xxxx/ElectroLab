from pathlib import Path
from uuid import uuid4
from PySide6 import QtWidgets as W

from .project_export import export_project
from .analysis_widgets import export_form


def choose_export(window):
    if not window.last_result:
        window.report("请先完成 Origin 绘图后再导出工程。")
        return
    dialog = W.QDialog(window, windowTitle="Origin 工程导出中心")
    layout = export_form(dialog)
    mode = W.QComboBox()
    mode.addItems(["仅绘图（含可编辑支撑数据）", "数据和绘图", "完整工程（含分析与记录）"])
    mode.setCurrentIndex(2)
    layout.addRow("导出范围", mode)
    layout.addRow(W.QLabel("保存当前已完成的 Graph 和图片，另存为新 OPJU。"))
    commit = W.QPushButton("选择保存位置并导出")
    commit.clicked.connect(dialog.accept)
    layout.addRow(commit)
    if dialog.exec():
        folder = W.QFileDialog.getExistingDirectory(window, "选择输出父目录")
        if folder:
            destination = Path(folder) / ("Project-" + uuid4().hex[:10])
            window.start_job(export_project, window.last_result, destination,
                             ("plot", "data", "full")[mode.currentIndex()])
