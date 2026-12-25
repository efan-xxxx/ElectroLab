"""Non-modal, read-only inspection of the active battery preview."""
import pyqtgraph as pg
from PySide6 import QtCore as C, QtWidgets as W

from .battery_trace import select_traces, trace_color, voltage_mapping
from .model import DataError
from .workspace_view import label


class CycleInspector(W.QDialog):
    BRANCHES = {"charge": ("充电", "#137e89"), "discharge": ("放电", "#ca6b3c")}

    def __init__(self, parent, data, frame, cycle):
        super().__init__(parent)
        self.setWindowTitle("充放电曲线对比 · 本地预览")
        self.resize(940, 710)
        self.data, self.frame = data, frame
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        nav = W.QHBoxLayout()
        title = label(f"{data.sample}  /  {data.cell}", "heading")
        title.setTextFormat(C.Qt.TextFormat.PlainText)
        title.setMinimumWidth(100)
        nav.addWidget(title, 1)
        self.previous = W.QPushButton("上一圈")
        self.next = W.QPushButton("下一圈")
        self.selector = W.QComboBox()
        self.selector.setMinimumWidth(116)
        self.selector.addItems([str(int(n)) for n in frame.cycle])
        self.selector.setToolTip("按当前分析顺序浏览，也可直接键入圈号定位")
        for widget in (self.previous, W.QLabel("单圈"), self.selector, self.next):
            nav.addWidget(widget)
        layout.addLayout(nav)
        compare = W.QHBoxLayout()
        self.numbers = W.QLineEdit()
        self.numbers.setPlaceholderText("输入圈号，例如 1, 50, 100，按回车叠加")
        self.overlay = W.QPushButton("叠加对比")
        self.single = W.QPushButton("返回单圈")
        compare.addWidget(W.QLabel("对比圈号"))
        compare.addWidget(self.numbers, 1)
        compare.addWidget(self.overlay)
        compare.addWidget(self.single)
        layout.addLayout(compare)
        self.key = label("")
        self.key.setTextFormat(C.Qt.TextFormat.RichText)
        layout.addWidget(self.key)
        self.context = label("")
        self.context.setTextFormat(C.Qt.TextFormat.PlainText)
        self.context.setToolTip(str(data.raw.source.path))
        info = W.QHBoxLayout()
        info.addWidget(self.context, 1)
        self.legend = {}
        for key, (name, color) in self.BRANCHES.items():
            entry = W.QLabel("●  " + name)
            entry.setStyleSheet(f"color:{color}; font-weight:600; padding-left:12px")
            info.addWidget(entry)
            self.legend[key] = entry
        layout.addLayout(info)
        self.plot = pg.PlotWidget(background="white")
        self.plot.showGrid(x=True, y=True, alpha=.12)
        self.plot.setLabel("left", "Voltage (V)")
        for side in ("left", "bottom"):
            self.plot.getAxis(side).enableAutoSIPrefix(False)
            self.plot.getAxis(side).setTextPen("#415c65")
        layout.addWidget(self.plot, 1)
        self.notice = label("")
        self.notice.setTextFormat(C.Qt.TextFormat.PlainText)
        self.notice.setStyleSheet("color:#965316")
        layout.addWidget(self.notice)
        self.table = W.QTableWidget(0, 8)
        self.table.setHorizontalHeaderLabels(["圈号", "仪器圈号", "方向", "工步", "状态", "首条记录", "末条记录", "有效 / 全部"])
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().hide()
        self.table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setShowGrid(False)
        self.table.setMaximumHeight(120)
        layout.addWidget(self.table)
        footer = W.QHBoxLayout()
        footer.addWidget(label("按采集顺序显示原始容量计数，各工步独立绘制。"), 1)
        self.column = W.QComboBox()
        self.column.setMaximumWidth(220)
        self.column.addItem("选择电压列", None)
        for col in data.raw.frame:
            self.column.addItem(str(col), col)
        self.unit = W.QComboBox()
        self.unit.addItems(["确认单位", "V", "mV"])
        col, unit = voltage_mapping(data.raw)
        if col is not None:
            self.column.setCurrentIndex(self.column.findData(col))
        if unit:
            self.unit.setCurrentText(unit)
        footer.addWidget(W.QLabel("电压"))
        footer.addWidget(self.column)
        footer.addWidget(self.unit)
        layout.addLayout(footer)
        actions = W.QHBoxLayout()
        self.template = W.QComboBox()
        self.template.addItem("Origin 内置折线图", "line")
        for item in parent.library.list():
            self.template.addItem(f"{item.name} · {item.category}", item.id)
        self.template.setSizeAdjustPolicy(W.QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.rescale = W.QCheckBox("按数据重算坐标")
        self.rescale.setChecked(True)
        self.template.currentIndexChanged.connect(lambda: self.rescale.setChecked(self.template.currentData()=="line"))
        self.publish = W.QPushButton("导出 Origin 工程")
        self.publish.setObjectName("primary")
        self.publish.clicked.connect(lambda: parent.export_trace(self))
        actions.addWidget(W.QLabel("绘图模板"))
        actions.addWidget(self.template, 1)
        actions.addWidget(self.rescale)
        actions.addWidget(self.publish)
        layout.addLayout(actions)
        for button in self.findChildren(W.QPushButton):
            button.setAutoDefault(False)
        self.overlay.clicked.connect(self.compare_cycles)
        self.numbers.returnPressed.connect(self.compare_cycles)
        self.numbers.textChanged.connect(self.pending)
        self.single.clicked.connect(self.single_cycle)
        self.comparing = False
        self.previous.clicked.connect(lambda: self.selector.setCurrentIndex(self.selector.currentIndex()-1))
        self.next.clicked.connect(lambda: self.selector.setCurrentIndex(self.selector.currentIndex()+1))
        self.column.currentIndexChanged.connect(self.change_column)
        self.unit.currentIndexChanged.connect(self.render)
        self.selector.setCurrentText(str(int(cycle)))
        self.selector.currentIndexChanged.connect(self.single_cycle)
        self.render()

    def pending(self):
        self.single.setEnabled(True)
        self.comparing = True
        self.publish.setEnabled(False)
        self.selection = None
        self.notice.setText("圈号已编辑，请按回车更新对比图，或返回单圈。")
        self.notice.show()

    def compare_cycles(self):
        self.comparing = True
        self.render()

    def single_cycle(self):
        self.numbers.clear()
        self.comparing = False
        self.render()

    def focus_cycle(self, cycle):
        with C.QSignalBlocker(self.selector):
            self.selector.setCurrentText(str(int(cycle)))
        self.single_cycle()

    def change_column(self):
        col, unit = voltage_mapping(self.data.raw)
        with C.QSignalBlocker(self.unit):
            self.unit.setCurrentIndex(self.unit.findText(unit) if unit and self.column.currentData() == col else 0)
        self.render()

    def render(self):
        self.plot.clear()
        self.table.setRowCount(0)
        self.trace = None
        self.selection = None
        self.publish.setEnabled(False)
        self.key.hide()
        for entry in self.legend.values():
            entry.hide()
        index = self.selector.currentIndex()
        self.previous.setEnabled(index > 0)
        self.next.setEnabled(index + 1 < len(self.frame))
        self.single.setEnabled(self.comparing or bool(self.numbers.text()))
        source = self.data.raw.source.path.name
        self.context.setText(source)
        try:
            numbers = self.numbers.text() if self.comparing else self.selector.currentText()
            self.selection = select_traces(self.data, self.frame, numbers,
                voltage_column=self.column.currentData(), voltage_unit=self.unit.currentText())
        except DataError as error:
            self.notice.setText(str(error))
            self.notice.show()
            self.plot.hide()
            self.table.hide()
            return
        traces = self.selection.traces
        multi = len(traces) > 1
        self.trace = None if multi else traces[0]
        if multi:
            self.key.setText(" &nbsp; ".join(
                f'<b style="color:{trace_color(i)}">● 第 {t.cycle} 圈</b>' for i,t in enumerate(traces)))
            self.key.show()
        summary = f"对比 {len(traces)} 圈" if multi else "仪器圈号 " + ", ".join(map(str, traces[0].instrument_cycles))
        self.context.setText(f"{summary}    ·    静置 {sum(t.rest_count for t in traces)} 条    ·    {source}")
        self.plot.setLabel("bottom", f"Capacity ({traces[0].capacity_unit})")
        self.table.setRowCount(sum(len(t.parts) for t in traces))
        for direction, entry in self.legend.items():
            name, color = self.BRANCHES[direction]
            entry.setText((("实线  " if direction=="charge" else "虚线  ") if multi else "●  ") + name)
            entry.setStyleSheet(f"color:{'#31575c' if multi else color}; font-weight:600; padding-left:12px")
        messages = list(self.data.raw.warnings)
        ready, offset = True, 0
        for i, trace in enumerate(traces):
            messages.extend(f"第 {trace.cycle} 圈 · {msg}" for msg in trace.notices if msg not in self.data.raw.warnings)
            if trace.cycle in self.selection.excluded:
                reason = self.frame.loc[self.frame.cycle.eq(trace.cycle), "exclude_reason"].iloc[0]
                messages.append(f"第 {trace.cycle} 圈已排除：{reason}，恢复后可导出")
                ready = False
            if not self.draw_trace(trace, offset, trace_color(i) if multi else None):
                messages.append(f"第 {trace.cycle} 圈没有可绘制的容量与电压配对，请核对映射。")
                ready = False
            offset += len(trace.parts)
        self.publish.setEnabled(ready)
        self.notice.setText("  ·  ".join(messages))
        self.notice.setVisible(bool(messages))
        drawn = bool(self.plot.listDataItems())
        self.plot.setVisible(drawn)
        self.table.setVisible(bool(offset))
        if drawn:
            self.plot.autoRange()

    def draw_trace(self, trace, offset, cycle_color):
        drawn = set()
        for i, part in enumerate(trace.parts):
            name, color = self.BRANCHES[part.direction]
            color = cycle_color or color
            count = int(part.valid.sum())
            values = [trace.cycle, ", ".join(map(str,trace.instrument_cycles)), name, part.step,
                      part.state, part.lines[0], part.lines[-1], f"{count} / {len(part.lines)}"]
            for j, value in enumerate(values):
                self.table.setItem(i+offset, j, W.QTableWidgetItem(str(value)))
            if count:
                self.legend[part.direction].show()
                pen = pg.mkPen(color, width=2)
                if cycle_color and part.direction == "discharge":
                    pen.setStyle(C.Qt.PenStyle.DashLine)
                self.plot.plot(part.capacity, part.voltage_v, connect="finite",
                               name=name if name not in drawn else None, pen=pen,
                               symbol="o" if count <= 100 or count < len(part.lines) else None,
                               symbolBrush=color, symbolPen=None, symbolSize=4)
                drawn.add(name)
        return bool(drawn)
