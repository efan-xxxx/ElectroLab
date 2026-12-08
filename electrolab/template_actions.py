from pathlib import Path
import json
import shutil
from tempfile import TemporaryDirectory
from uuid import uuid4

from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from .library_dialog import LibraryDialog
from .template_workflow import Binding, render_template, batch_templates, inspect_template
from .backends import OriginBackend, MockBackend
from .workflow import export_xrd


class TemplateActions:
    def new_project(self):
        name, ok = W.QInputDialog.getText(self, "新建工作区", "项目名称", text="XRD 工作区")
        if ok and name.strip():
            self.project_title.setText(name.strip())
            self.project.datasets.clear()
            self.project.bindings.clear()
            self.project.active_id = None
            self.bindings = self.project.bindings
            self.mapping_list.clear()
            self.rebuild_files()
            self.clear_active()
            self.refresh_data_list()
            self.tabs.setCurrentIndex(0)
            self.update_buttons()

    def invalidate(self, *_):
        self.last_result = None
        self.actual.setText("应用模板后显示 Origin 实际图像")
        self.results.clear()

    def choose_file(self):
        files, _ = W.QFileDialog.getOpenFileNames(self, "导入数据", "", "TXT / CSV (*.txt *.csv)")
        self.import_paths(files)

    def import_paths(self, files):
        for file in files:
            self.load(Path(file))
        if len(files) > 1:
            self.report(f"已加入 {len(files)} 个文件，可逐一选择并添加曲线映射。")

    def manage_templates(self):
        dlg = LibraryDialog(self.library, self)
        accepted = dlg.exec()
        key = dlg.key() if accepted else self.templates.currentData()
        self.reload_templates(key)
        if accepted and key:
            self.read_layout()

    def reload_templates(self, key=None):
        with C.QSignalBlocker(self.templates):
            self.templates.clear()
            self.templates.addItem("选择 Origin 模板…", None)
            for item in self.library.list():
                self.templates.addItem(f"{item.name}  ·  {item.category}", item.id)
            self.templates.addItem("内置单曲线（兼容模式）", "legacy")
            self.templates.setCurrentIndex(max(0, self.templates.findData(key or self.library.default("XRD"))))
        self.template_changed()

    def template_changed(self, *_):
        self.invalidate()
        self.thumb.clear()
        key = self.templates.currentData()
        preview = self.library.thumbnail(key) if key and key != "legacy" else None
        if preview:
            pix = G.QPixmap()
            pix.loadFromData(preview)
            self.thumb.setPixmap(pix.scaled(220, 94, C.Qt.AspectRatioMode.KeepAspectRatio,
                                            C.Qt.TransformationMode.SmoothTransformation))
            self.thumb.setToolTip("Origin 模板预览")
        else:
            self.thumb.setText("选择模板后可读取 Origin 布局预览")
        self.update_buttons()

    def read_layout(self):
        key = self.templates.currentData()
        if key and key != "legacy" and self.job is None:
            self.start_job(inspect_template, self.library, key)

    def current_binding(self):
        if self.curve is None:
            raise ValueError("请先导入并映射有效的曲线。")
        return Binding(self.curve, self.layer.value(), self.slot.value(),
                       self.sheet.text().strip() or self.curve.sample.name)

    def add_binding(self):
        try:
            binding = self.current_binding()
        except ValueError as error:
            self.report(str(error))
            return
        self.bindings[(binding.layer, binding.slot)] = binding
        self.show_bindings()
        self.slot.setValue(binding.slot + 1)

    def remove_binding(self):
        row = self.mapping_list.currentRow()
        if row >= 0:
            del self.bindings[list(self.bindings)[row]]
            self.show_bindings()

    def show_bindings(self):
        self.invalidate()
        self.mapping_list.clear()
        for (layer, slot), b in self.bindings.items():
            self.mapping_list.addItem(f"L{layer} / {slot}   {b.curve.sample.name}   ·   Y{b.curve.mapping.y+1} → {b.sheet}")
        self.update_buttons()

    def render_options(self):
        formats = [(), ("tif",), ("pdf",), ("svg",), ("tif", "pdf", "svg")][self.format.currentIndex()]
        return dict(graph=self.graph.value(), width=self.pixels.value(), dpi=int(self.dpi.currentText()),
                    formats=formats, mock=bool(self.backend.currentIndex()), rescale=self.rescale.isChecked())

    def apply_template(self):
        key = self.templates.currentData()
        if not key:
            self.manage_templates()
            return
        output = Path(self.session_cache.name) / uuid4().hex
        self.invalidate()
        if key == "legacy":
            self.start_job(export_xrd, self.curve, self.style, output,
                           MockBackend() if self.backend.currentIndex() else OriginBackend())
        else:
            bindings = list(self.bindings.values()) or [self.current_binding()]
            self.start_job(render_template, self.library, key, bindings, output, **self.render_options())

    def save_result(self):
        if self.last_result and list(self.last_result.glob("*.opju")):
            from .export_dialog import choose_export
            choose_export(self)
            return
        if not self.last_result:
            self.report("请先应用模板，确认 Origin 实际效果后再导出。")
            return
        folder = W.QFileDialog.getExistingDirectory(self, "选择导出父目录")
        if folder:
            output = Path(folder) / ("XRD-" + uuid4().hex[:10])
            try:
                with TemporaryDirectory(dir=folder) as tmp:
                    stage = Path(tmp) / "result"
                    shutil.copytree(self.last_result, stage)
                    stage.rename(output)
                from datetime import datetime
                self.exports.appendPlainText(f"{datetime.now().astimezone().isoformat(timespec='seconds')}  {output}")
                self.report(f"已导出：{output}")
            except OSError as error:
                self.report(str(error))

    def batch(self):
        key = self.templates.currentData()
        if not key or key == "legacy" or self.curve is None:
            self.report("请选择 Origin 模板并先映射一个代表性样品。")
            return
        files, _ = W.QFileDialog.getOpenFileNames(self, "选择相同列结构的样品（每文件生成一个工程）", "", "数据 (*.csv *.txt)")
        if not files:
            return
        folder = W.QFileDialog.getExistingDirectory(self, "批量结果父目录")
        if folder:
            targets = list(self.bindings.values()) or [self.current_binding()]
            self.start_job(batch_templates, self.library, key, targets, files,
                           Path(folder) / ("XRD-batch-" + uuid4().hex[:10]), **self.render_options())

    def settings_dialog(self):
        from .workspace_view import set_theme, spin
        dialog = W.QDialog(self, windowTitle="工作站设置")
        form = W.QFormLayout(dialog)
        width = spin(320, 10000, self.pixels.value())
        theme = W.QComboBox()
        theme.addItems(["浅色", "深色"])
        theme.setCurrentIndex(int(self.preferences.value("dark", 0)))
        form.addRow("界面主题", theme)
        form.addRow("默认位图宽度（px）", width)
        save = W.QPushButton("保存")
        save.clicked.connect(dialog.accept)
        form.addRow(save)
        if dialog.exec():
            self.pixels.setValue(width.value())
            self.preferences.setValue("raster_width", width.value())
            self.preferences.setValue("dark", theme.currentIndex())
            set_theme(self, bool(theme.currentIndex()))

    def handle_result(self, result):
        if isinstance(result, Path) and (result / "project-export.json").exists():
            self.exports.appendPlainText(str(result))
        if isinstance(result, dict) and "layout" in result:
            self.template_changed()
            self.results.setPlainText(result["layout"])
            self.results.setToolTip("Origin 模板结构")
            self.report(result["layout"])
            return True
        if isinstance(result, Path) and (result / "run.json").exists():
            self.last_result = result
            self.results.setPlainText((result / "run.json").read_text(encoding="utf-8"))
            if (result / "xrd.png").exists():
                pix = G.QPixmap(str(result / "xrd.png"))
                self.tabs.setCurrentIndex(1)
                self.actual.setPixmap(pix)
                record = json.loads(self.results.toPlainText())
                if record.get("template"):
                    small = pix.scaled(220, 94, C.Qt.AspectRatioMode.KeepAspectRatio,
                                       C.Qt.TransformationMode.SmoothTransformation)
                    buffer = C.QBuffer()
                    buffer.open(C.QIODevice.OpenModeFlag.WriteOnly)
                    small.save(buffer, "PNG")
                    self.library.thumbnail(record["template"]["id"], bytes(buffer.data()))
                    self.thumb.setPixmap(small)
                    self.thumb.setToolTip("最近一次 Origin 实例预览")
                status = record.get("origin") or record.get("result", {})
                if "origin_version" in status:
                    self.origin_status = f"Origin {status['origin_version']}"
            else:
                self.actual.setText("Mock 测试记录 · 未运行 Origin")
                self.tabs.setCurrentIndex(3)
        if isinstance(result, Path) and self.last_result == result:
            self.report("任务完成 · 结果已就绪，可从顶部导出")
            return True
        return False
