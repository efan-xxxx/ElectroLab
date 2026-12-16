from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import platform
import logging
from logging.handlers import RotatingFileHandler
import json

from tempfile import TemporaryDirectory

from .project_data import ProjectData
from .data_manager import DataManagerActions, build_manager
from .template_actions import TemplateActions
from .workspace_view import build_view, set_theme
from .template_library import TemplateLibrary
import pyqtgraph as pg
from PySide6 import QtCore, QtWidgets, QtGui
from . import __version__
from .userdata import data_dir
from .contracts import load_plugins

from .backends import MockBackend, OriginBackend
from .model import ColumnMapping, DataError, PlotStyle, Sample
from .text_import import TextImporter
from .workflow import export_xrd
from .xrd import XrdAnalysis


class Workbench(DataManagerActions, TemplateActions, QtWidgets.QMainWindow):
    completed = QtCore.Signal(object)

    def open_cv(self):
        if not hasattr(self, "cv_window"):
            from .cv_ui import CVWindow
            self.cv_window = CVWindow(self)
        self.cv_window.show()
        self.cv_window.raise_()

    def open_battery(self,mode=0):
        if not hasattr(self,'battery_window'):
            from .battery_ui import BatteryWindow
            self.battery_window=BatteryWindow(self)
        self.battery_window.mode.setCurrentIndex(mode)
        self.battery_window.show();self.battery_window.raise_()

    def __init__(self):
        super().__init__()
        self.setWindowTitle("ElectroLab Studio")
        self.origin_status = "尚未诊断"
        self.analysis_menu = self.menuBar().addMenu("分析插件")
        self.analysis_menu.aboutToShow.connect(self.populate_plugins)
        self.menuBar().addMenu("帮助").addAction("关于 ElectroLab Studio", self.about)
        self.resize(1250, 790)
        self.setAcceptDrops(True)
        self.table = None
        self.curve = None
        self.style = None
        self.job = None
        self.queue = ThreadPoolExecutor(max_workers=1, thread_name_prefix="electrolab-export")
        self.completed.connect(self.finish_job)

        self.library = TemplateLibrary()
        self.project = ProjectData()
        self.bindings = self.project.bindings
        self.last_result = None
        cache = data_dir() / "cache"
        cache.mkdir(parents=True, exist_ok=True)
        self.session_cache = TemporaryDirectory(dir=cache)
        self.preferences = QtCore.QSettings(str(data_dir() / "settings.ini"), QtCore.QSettings.Format.IniFormat)
        build_view(self)
        build_manager(self)
        set_theme(self, bool(int(self.preferences.value("dark", 0))))
        self.pixels.setValue(int(self.preferences.value("raster_width", 1800)))
        self.templates.currentIndexChanged.connect(self.template_changed)
        self.templates.activated.connect(lambda _: self.read_layout())
        self.files.currentIndexChanged.connect(self.switch_file)
        self.start_line.valueChanged.connect(self.reload_source)
        self.header.currentIndexChanged.connect(self.reload_source)
        for combo in (self.backend, self.dpi, self.format):
            combo.currentIndexChanged.connect(self.invalidate)
        for spin in (self.graph, self.layer, self.slot):
            spin.valueChanged.connect(self.invalidate)
        self.sheet.editingFinished.connect(self.invalidate)
        self.rescale.toggled.connect(self.invalidate)
        self.reload_templates()

        for combo in (self.x, self.y):
            combo.currentIndexChanged.connect(self.refresh)
        for field in (self.sample, self.x_label, self.y_label, self.x_unit, self.y_unit, self.color):
            field.editingFinished.connect(self.refresh)
        for spin in (self.width, self.pixels):
            spin.valueChanged.connect(self.refresh)

    def text_field(self, form, label, value):
        field = QtWidgets.QLineEdit(value)
        form.addRow(label, field)
        return field

    def report(self, message):
        logging.getLogger("electrolab").info(message)
        self.statusBar().showMessage(message)
        self.log.appendPlainText(message)

    def about(self):
        QtWidgets.QMessageBox.about(self, "关于 ElectroLab Studio",
            f"ElectroLab Studio {__version__}\n{platform.platform()} · Python {platform.python_version()}"
            f" · Qt {QtCore.qVersion()}\nOrigin 最近诊断：{self.origin_status}")

    def populate_plugins(self):
        self.analysis_menu.clear()
        try:
            for name, plugin in load_plugins("analysis").items():
                action = self.analysis_menu.addAction(name)
                action.setEnabled(self.curve is not None)
                action.triggered.connect(lambda checked=False, p=plugin: self.run_plugin(p))
        except Exception as error:
            self.report(str(error))
        if not self.analysis_menu.actions():
            self.analysis_menu.addAction("暂无分析插件").setEnabled(False)

    def run_plugin(self, plugin):
        try:
            result = json.dumps(plugin.run(self.curve), ensure_ascii=False, indent=2)
            self.results.setPlainText(result)
            self.tabs.setCurrentIndex(3)
            self.report(result)
        except Exception as error:
            self.report(str(error))

    def dragEnterEvent(self, event):
        files = event.mimeData().urls()
        if files and all(f.isLocalFile() and TextImporter().matches(Path(f.toLocalFile())) for f in files):
            event.acceptProposedAction()

    def dropEvent(self, event):
        if self.job is None and event.mimeData().hasUrls():
            self.import_paths([u.toLocalFile() for u in event.mimeData().urls()])
            event.acceptProposedAction()

    def switch_file(self, index):
        if index >= 0:
            self.activate_dataset(self.files.itemData(index))

    def reload_source(self):
        key = self.project.active_id
        if key:
            entry = self.project.datasets[key]
            entry.start_line = self.start_line.value()
            entry.curve = None
            for target, binding in list(self.bindings.items()):
                if binding.curve.sample.identifier == key:
                    del self.bindings[target]
            self.show_bindings()
            try:
                entry.header = (None, True, False)[self.header.currentIndex()]
                entry.table = TextImporter().read(entry.path, header=entry.header, start_line=entry.start_line)
                entry.error = ""
            except (OSError, ValueError) as error:
                entry.table = None
                entry.error, entry.status = str(error), "异常"
            self.activate_dataset(key)

    def load(self, path, *, preserve_mapping=False):
        if self.job is not None:
            self.report("请等待当前任务完成后导入。")
            return
        entry = self.project.import_file(path, header=(None, True, False)[self.header.currentIndex()])
        self.rebuild_files()
        self.activate_dataset(entry.id)

    def activate_dataset(self, key):
        self.invalidate()
        self.project.active_id = key
        entry = self.project.datasets[key]
        if entry.table and entry.table.source.importer == "corrtest-cv":
            self.x_label.setText("Potential")
            self.y_label.setText("Current density" if "/cm" in entry.mapping.y_unit else "Current")
        elif self.x_label.text() == "Potential":
            self.x_label.setText("2θ")
            self.y_label.setText("Intensity")
        self.rebuild_files()
        self.table = entry.table
        self.curve = None
        self.raw.clear()
        self.raw.setRowCount(0)
        self.raw.setColumnCount(0)
        self.source.setText(entry.path.name)
        self.source.setToolTip(str(entry.path))
        with QtCore.QSignalBlocker(self.start_line):
            self.start_line.setValue(entry.start_line)
        self.start_line.setEnabled(entry.table is None or entry.table.source.importer == TextImporter.id)
        with QtCore.QSignalBlocker(self.header):
            self.header.setCurrentIndex({None: 0, True: 1, False: 2}[entry.header])
        self.sample.setText(entry.sample_name)
        for field, value in ((self.x_unit, entry.mapping.x_unit), (self.y_unit, entry.mapping.y_unit)):
            field.setText(value)
        if self.table is None:
            for combo in (self.x, self.y):
                with QtCore.QSignalBlocker(combo):
                    combo.clear()
            self.line.setData([], [])
            self.stack.setCurrentIndex(0)
            self.refresh_data_list()
            self.update_buttons()
            self.report(entry.error)
            return
        frame = self.table.frame
        columns = [f"{i + 1} · {name}" for i, name in enumerate(frame.columns)]
        for combo, default in ((self.x, entry.mapping.x), (self.y, entry.mapping.y)):
            with QtCore.QSignalBlocker(combo):
                combo.clear()
                combo.addItems(columns)
                combo.setCurrentIndex(default)
        shown = frame.head(500)
        self.raw.setColumnCount(len(columns))
        self.raw.setHorizontalHeaderLabels(columns)
        self.raw.setRowCount(len(shown))
        self.raw.setVerticalHeaderLabels([str(n) for n in self.table.lines[:len(shown)]])
        for i, row in enumerate(shown.itertuples(index=False, name=None)):
            for j, value in enumerate(row):
                self.raw.setItem(i, j, QtWidgets.QTableWidgetItem(value))
        self.report(self.tr("已读取 %1 行，表格显示前 %2 行。").replace(
            "%1", str(len(frame))).replace("%2", str(len(shown))))
        for warning in self.table.warnings:
            self.report(warning)
        self.refresh(reset_view=True)

    def refresh(self, *_, reset_view=False):
        self.invalidate()
        self.curve = self.style = None
        if self.table is None:
            return
        try:
            mapping = ColumnMapping(self.x.currentIndex(), self.y.currentIndex(),
                                    self.x_unit.text().strip(), self.y_unit.text().strip())
            name = self.sample.text().strip()
            if not name:
                raise DataError(self.tr("请输入样品名称。"))
            style = PlotStyle(self.x_label.text().strip(), self.y_label.text().strip(),
                              self.color.text().strip(), self.width.value(), self.pixels.value())
            entry = self.project.datasets[self.project.active_id]
            entry.mapping, entry.sample_name = mapping, name
            curve = self.project.map(entry)
        except (ValueError, OSError) as error:
            self.line.setData([], [])
            entry = self.project.datasets[self.project.active_id]
            entry.error, entry.status, entry.curve = str(error), "异常", None
            self.report(str(error))
        else:
            self.stack.setCurrentIndex(1)
            self.curve, self.style = curve, style
            self.line.setData(curve.x, curve.y, pen=pg.mkPen(style.color, width=style.line_width))
            x_title, y_title = style.titles(mapping)
            self.preview.setLabel("bottom", x_title, color="#233344")
            self.preview.setLabel("left", y_title, color="#233344")
            if reset_view:
                self.preview.enableAutoRange()
            self.statusBar().showMessage(self.tr("曲线已更新"))
        self.refresh_data_list()
        self.update_buttons()

    def update_buttons(self):
        idle = self.job is None
        self.export_button.setEnabled(idle and self.curve is not None)
        self.diagnose.setEnabled(idle)
        self.export_button.setText("生成 Mock 记录" if self.backend.currentIndex() else "应用模板")
        self.centralWidget().setEnabled(idle)
        self.findChild(QtWidgets.QToolBar).setEnabled(idle)
        self.progress.setRange(0, 0)
        self.progress.setVisible(not idle)
        self.project_status.setText(f"{self.files.count()} 个文件 · {len(self.bindings)} 条已排映射")
        self.diagnose.setText("Origin · " + ("已连接" if self.origin_status.startswith("Origin ") else
                                            self.origin_status[:12]))
        self.diagnose.setToolTip(self.origin_status)

    def start_diagnosis(self):
        self.origin_status = "正在诊断"
        self.start_job(OriginBackend().diagnose)

    def start_job(self, operation, *args, **kwargs):
        self.report(self.tr("后台任务运行中"))
        self.job = self.queue.submit(operation, *args, **kwargs)
        self.job.add_done_callback(self.completed.emit)
        self.update_buttons()

    def finish_job(self, future):
        self.job = None
        try:
            result = future.result()
        except Exception as error:
            if self.origin_status == "正在诊断":
                self.origin_status = str(error)
            self.report(self.tr("任务失败") + f" · {error}")
        else:
            if isinstance(result, Path) and (result / "run.json").exists():
                record = json.loads((result / "run.json").read_text(encoding="utf-8"))
                samples = [record.get("sample", {})] + [b["sample"] for b in record.get("bindings", [])]
                for sample in samples:
                    entry = self.project.datasets.get(sample.get("identifier"))
                    if entry:
                        entry.status = "已处理"
                self.refresh_data_list()
            if self.handle_result(result):
                self.update_buttons()
                return
            if isinstance(result, dict):
                result = f"Origin {result['origin_version']} · originpro {result['originpro_version']}"
                self.origin_status = result
            self.report(self.tr("任务完成") + f" · {result}")
        self.update_buttons()

    def closeEvent(self, event):
        if hasattr(self,'battery_window') and self.battery_window.job:
            self.report('电池工程正在导出，完成后可关闭。');event.ignore();return
        if hasattr(self, "cv_window") and self.cv_window.job:
            self.report("CV 工程正在导出，完成后可关闭。")
            event.ignore()
            return
        if self.job is not None:
            self.report(self.tr("后台任务运行中，完成后可关闭窗口。"))
            event.ignore()
            return
        self.queue.shutdown(wait=False)
        self.session_cache.cleanup()
        super().closeEvent(event)


def run() -> int:
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ElectroLab.Studio")
    root = data_dir()
    for name in ("logs", "plugins", "cache"):
        (root / name).mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("electrolab")
    handler = RotatingFileHandler(root / "logs" / "studio.log", maxBytes=1000000,
                                  backupCount=2, encoding="utf-8", delay=True)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    app = QtWidgets.QApplication(sys.argv[:1])
    app.setWindowIcon(QtGui.QIcon(str(Path(__file__).parent / "assets" / "ElectroLabStudio.ico")))
    settings = QtCore.QSettings(str(root / "settings.ini"), QtCore.QSettings.Format.IniFormat)
    app.setStyle("Fusion")
    window = Workbench()
    geometry = settings.value("window/geometry")
    if geometry:
        window.restoreGeometry(geometry)
    app.aboutToQuit.connect(lambda: settings.setValue("window/geometry", window.saveGeometry()))
    window.show()
    return app.exec()
