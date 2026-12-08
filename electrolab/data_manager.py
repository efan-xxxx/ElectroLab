from PySide6 import QtCore as C, QtWidgets as W
from .model import ColumnMapping


def build_manager(w):
    panel = W.QWidget()
    layout = W.QVBoxLayout(panel)
    toolbar = W.QHBoxLayout()
    for title, action in (("导入数据", w.choose_file), ("进入绘图", w.plot_selected),
                           ("全选", lambda: w.data_grid.selectAll()),
                           ("取消全选", lambda: w.data_grid.clearSelection()),
                           ("移除选中", w.delete_selected)):
        b = W.QPushButton(title)
        b.clicked.connect(action)
        if title == "移除选中":
            b.setStyleSheet("color:#b73434;border-color:#dcbcbc")
        toolbar.addWidget(b)
    layout.addLayout(toolbar)
    split = W.QSplitter(C.Qt.Orientation.Vertical)
    w.data_grid = W.QTableWidget(0, 6)
    w.data_grid.setHorizontalHeaderLabels(["数据名称", "文件格式", "数据类型", "数据点数", "导入时间", "状态"])
    w.data_grid.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
    w.data_grid.setSelectionMode(W.QAbstractItemView.SelectionMode.ExtendedSelection)
    w.data_grid.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
    w.data_grid.setStyleSheet("QTableWidget::item:selected {background:#197d89;color:white;}")
    w.data_grid.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents)
    w.data_grid.itemSelectionChanged.connect(w.show_detail)
    w.data_grid.cellDoubleClicked.connect(lambda *_: w.plot_selected())
    split.addWidget(w.data_grid)
    lower = W.QWidget()
    info = W.QVBoxLayout(lower)
    row = W.QHBoxLayout()
    row.addWidget(W.QLabel("数据类型"))
    w.data_kind = W.QComboBox(editable=True)
    w.data_kind.addItems(["XRD", "XPS", "Raman", "CV", "EIS", "GITT"])
    row.addWidget(w.data_kind)
    save = W.QPushButton("保存类型")
    save.clicked.connect(w.save_kind)
    row.addWidget(save)
    row.addStretch()
    info.addLayout(row)
    w.data_detail = W.QPlainTextEdit(readOnly=True)
    info.addWidget(w.data_detail)
    split.addWidget(lower)
    layout.addWidget(split)
    w.manager_index = w.tabs.addTab(panel, "数据管理")
    w.exports = W.QPlainTextEdit(readOnly=True)
    w.tabs.addTab(w.exports, "导出记录")


class DataManagerActions:
    def refresh_data_list(self):
        selected = self.selected_ids()
        with C.QSignalBlocker(self.data_grid):
            self.data_grid.setRowCount(0)
            for entry in self.project.datasets.values():
                row = self.data_grid.rowCount()
                self.data_grid.insertRow(row)
                values = [entry.path.name, entry.format, entry.kind,
                          str(len(entry.table.frame)) if entry.table else "—", entry.imported_at,
                          entry.status]
                for col, value in enumerate(values):
                    cell = W.QTableWidgetItem(value)
                    cell.setData(C.Qt.ItemDataRole.UserRole, entry.id)
                    cell.setToolTip(str(entry.path))
                    self.data_grid.setItem(row, col, cell)
                if entry.id in selected:
                    for col in range(6):
                        self.data_grid.item(row, col).setSelected(True)
        self.show_detail()

    def selected_ids(self):
        return [self.data_grid.item(i.row(), 0).data(C.Qt.ItemDataRole.UserRole)
                for i in self.data_grid.selectionModel().selectedRows()]

    def show_detail(self):
        ids = self.selected_ids()
        if not ids:
            self.data_detail.clear()
            return
        e = self.project.datasets[ids[0]]
        self.data_kind.setCurrentText(e.kind)
        text = [f"名称  {e.path.name}", f"路径  {e.path}", f"格式  {e.format}",
                f"状态  {e.status}", f"导入时间  {e.imported_at}",
                f"X / Y 列  {e.mapping.x+1} / {e.mapping.y+1}", f"信息  {e.error or '读取正常'}"]
        if e.table:
            text += [f"数据点数  {len(e.table.frame)}", f"首个数据行  {e.table.lines[0]}"]
        if e.curve:
            text += [f"X 范围  {min(e.curve.x):g} ～ {max(e.curve.x):g} {e.mapping.x_unit}",
                     f"Y 范围  {min(e.curve.y):g} ～ {max(e.curve.y):g} {e.mapping.y_unit}"]
        if e.table:
            text += list(e.table.warnings)
            text += ["数据区预览（前 20 行）", e.table.frame.head(20).to_string(index=False)]
        self.data_detail.setPlainText("\n".join(text))

    def save_kind(self):
        for key in self.selected_ids():
            e = self.project.datasets[key]
            e.kind = self.data_kind.currentText().strip() or "XRD"
            if e.table:
                try:
                    self.project.map(e)
                except ValueError:
                    pass
        self.refresh_data_list()

    def plot_selected(self):
        ids = self.selected_ids()
        if ids:
            if self.project.datasets[ids[0]].kind == "CV":
                self.open_cv()
                self.report("已打开 CV Analysis Center，可导入原文件并确认电位、电流、扫速及圈数列。")
                return
            self.activate_dataset(ids[0])
            if self.project.datasets[ids[0]].kind != "XRD":
                self.report("当前开放 XRD 绘图，其他类型仅支持数据管理与快速预览。")
            self.tabs.setCurrentIndex(0)

    def delete_selected(self):
        ids = self.selected_ids()
        if not ids:
            return
        used = [key for key in ids if key == self.project.active_id or
                any(b.curve.sample.identifier == key for b in self.bindings.values())]
        names = "\n".join(str(self.project.datasets[key].path) for key in ids)
        message = f"从当前项目移除 {len(ids)} 份数据？\n{names}\n原始文件及历史导出保留。"
        if used:
            message += f"\n其中 {len(used)} 份正在预览或用于绘图，相关映射与预览会清除。"
        if self.job is not None:
            message += "\n绘图任务仍在运行，请完成后再移除。"
        answer = W.QMessageBox.question(self, "确认移除数据", message,
                                        W.QMessageBox.StandardButton.Yes | W.QMessageBox.StandardButton.No,
                                        W.QMessageBox.StandardButton.No)
        if answer != W.QMessageBox.StandardButton.Yes or self.job is not None:
            return
        active_removed = self.project.active_id in ids
        self.project.remove(ids)
        self.bindings = self.project.bindings
        self.show_bindings()
        self.rebuild_files()
        if active_removed:
            if self.project.active_id:
                self.activate_dataset(self.project.active_id)
            else:
                self.clear_active()
        self.refresh_data_list()
        self.update_buttons()

    def rebuild_files(self):
        with C.QSignalBlocker(self.files):
            self.files.clear()
            for e in self.project.datasets.values():
                self.files.addItem(e.path.name, e.id)
            self.files.setCurrentIndex(self.files.findData(self.project.active_id))

    def clear_active(self):
        self.table = self.curve = self.style = None
        self.source.setText("未导入数据")
        self.raw.setRowCount(0)
        self.raw.setColumnCount(0)
        for combo in (self.x, self.y):
            with C.QSignalBlocker(combo):
                combo.clear()
        self.sample.clear()
        self.line.setData([], [])
        self.stack.setCurrentIndex(0)
        self.invalidate()
