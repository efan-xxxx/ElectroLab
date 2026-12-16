from pathlib import Path
import pyqtgraph as pg
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

LIGHT = """
QMainWindow,QDialog {background:#f2f5f6;color:#18323b;font-family:'Microsoft YaHei UI';}
QWidget {font-size:13px;} QToolBar {background:white;border:0;padding:8px;spacing:5px;}
QToolButton,QPushButton {border:1px solid #d5e0e2;border-radius:6px;padding:7px 10px;background:white;color:#21434b;}
QToolButton:hover,QPushButton:hover {background:#e3f3f2;} QPushButton:disabled {color:#9aa8ab;}
QPushButton#primary {background:#197d89;color:white;font-weight:600;border:0;padding:10px;}
QFrame#rail {background:#133b46;} QLabel#railTitle {color:#a7c9cb;font-weight:600;}
QFrame#rail QPushButton {text-align:left;background:transparent;color:#e3f1f1;border:0;padding:8px;}
QFrame#rail QPushButton:disabled {color:#92acb2;} QFrame#rail QPushButton#active {background:#286473;}
QFrame#card,QScrollArea,QScrollArea>QWidget>QWidget {background:white;border:0;}
QLabel#heading {font-size:20px;font-weight:600;color:#173d47;} QLabel#muted {color:#607b82;}
QComboBox,QLineEdit,QSpinBox,QDoubleSpinBox,QListWidget {padding:4px;border:1px solid #cddbdd;border-radius:4px;background:white;color:#193941;}
QTabWidget::pane {background:white;border:1px solid #dce6e7;} QTabBar::tab {padding:9px 14px;background:#edf2f3;}
QTabBar::tab:selected {background:white;color:#197d89;border-bottom:2px solid #197d89;}
QStatusBar {background:#e7eeef;} QTableWidget {background:white;gridline-color:#e6ecee;}
"""


def label(text, kind="muted"):
    widget = W.QLabel(text)
    widget.setObjectName(kind)
    widget.setWordWrap(True)
    return widget


def set_theme(window, dark):
    extra = """
    QMainWindow,QDialog,QWidget {background-color:#202b31;color:#dfebed;}
    QToolBar,QScrollArea,QScrollArea>QWidget>QWidget,QTabWidget::pane {background:#26343b;}
    QFrame#rail,QFrame#rail QWidget {background:#123944;}
    QLabel#heading,QLabel#muted {color:#cbdfe2;}
    QPushButton,QToolButton,QComboBox,QLineEdit,QSpinBox,QDoubleSpinBox,QListWidget,
    QTableWidget,QPlainTextEdit {background:#304149;color:#e7f1f2;border-color:#53656b;}
    QTabBar::tab {background:#26343b;color:#cfdee1;} QTabBar::tab:selected {background:#38515a;color:white;}
    QStatusBar {background:#27373d;}
    """ if dark else ""
    window.setStyleSheet(LIGHT + extra)


def spin(low, high, value):
    box = W.QSpinBox()
    box.setRange(low, high)
    box.setValue(value)
    return box


def button(title, action):
    item = W.QPushButton(title)
    item.clicked.connect(action)
    return item


def tool_icon(name):
    """Render the toolbar's small outline symbols at double device resolution."""
    pixmap = G.QPixmap(44, 44)
    pixmap.fill(C.Qt.GlobalColor.transparent)
    pixmap.setDevicePixelRatio(2)
    p = G.QPainter(pixmap)
    p.setRenderHint(G.QPainter.RenderHint.Antialiasing)
    pen = G.QPen(G.QColor("#197D89"))
    pen.setWidthF(1.5)
    pen.setCapStyle(C.Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(C.Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    def stroke(*points):
        p.drawPolyline(G.QPolygonF([C.QPointF(x, y) for x, y in points]))
    if name == "new":
        p.drawRoundedRect(C.QRectF(3, 3, 16, 16), 3, 3)
        p.drawLine(7, 11, 15, 11)
        p.drawLine(11, 7, 11, 15)
    elif name == "import":
        stroke((3, 13), (3, 18), (19, 18), (19, 13))
        stroke((7, 10), (11, 14), (15, 10))
        p.drawLine(11, 3, 11, 14)
    elif name == "library":
        for x in (3, 8, 13):
            p.drawRoundedRect(C.QRectF(x, 4, 3.5, 14), 1, 1)
        stroke((17, 6), (20, 18))
    elif name == "batch":
        for x in (3, 12):
            for y in (3, 12):
                p.drawRoundedRect(C.QRectF(x, y, 7, 7), 1.5, 1.5)
    elif name == "export":
        stroke((3, 12), (3, 18), (19, 18), (19, 12))
        stroke((7, 8), (11, 4), (15, 8))
        p.drawLine(11, 4, 11, 14)
    else:
        for y, x in ((5, 8), (11, 15), (17, 7)):
            p.drawLine(3, y, x-2, y)
            p.drawLine(x+2, y, 19, y)
            p.drawEllipse(C.QPointF(x, y), 2, 2)
    p.end()
    return G.QIcon(pixmap)


class FigureView(W.QGraphicsView):
    def __init__(self):
        super().__init__()
        self.setScene(W.QGraphicsScene(self))
        self.setBackgroundBrush(G.QColor("white"))
        self.setDragMode(W.QGraphicsView.DragMode.ScrollHandDrag)
        self.setTransformationAnchor(W.QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setText("应用模板后显示 Origin 实际图像")

    def clear(self):
        self.scene().clear()
        self.resetTransform()

    def setText(self, text):
        self.clear()
        self.scene().addSimpleText(text)
        self.setSceneRect(self.scene().itemsBoundingRect())

    def setPixmap(self, pixmap):
        self.clear()
        item = self.scene().addPixmap(pixmap)
        item.setTransformationMode(C.Qt.TransformationMode.SmoothTransformation)
        self.setSceneRect(item.boundingRect())
        self.fitInView(item, C.Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event):
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        if .02 < self.transform().m11() * factor < 12:
            self.scale(factor, factor)
        event.accept()


def build_view(w):
    w.setStyleSheet(LIGHT)
    bar = w.addToolBar("项目")
    bar.setMovable(False)
    bar.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    icon = G.QIcon(str(Path(__file__).parent / "assets/ElectroLabStudio.ico"))
    brand = W.QLabel()
    brand.setPixmap(icon.pixmap(34, 34))
    bar.addWidget(brand)
    bar.addWidget(label("ElectroLab Studio   ", "heading"))
    for name, action, symbol in (
        ("新建", w.new_project, "new"), ("导入数据", w.choose_file, "import"),
        ("数据管理", lambda: w.tabs.setCurrentIndex(w.manager_index), "batch"),
        ("数据绘图", lambda: w.tabs.setCurrentIndex(0), "export"),
        ("导出记录", lambda: w.tabs.setCurrentWidget(w.exports), "library"),
        ("模板库", w.manage_templates, "library"), ("批量处理", w.batch, "batch"),
        ("导出", w.save_result, "export"), ("设置", w.settings_dialog, "settings")):
        bar.addAction(tool_icon(symbol), name, action)
    splitter = W.QSplitter()
    w.setCentralWidget(splitter)
    rail = W.QFrame(objectName="rail")
    rail.setMaximumWidth(174)
    nav = W.QVBoxLayout(rail)
    nav.setContentsMargins(12, 22, 12, 14)
    nav.addWidget(label("分析模块", "railTitle"))
    for name in ("XRD", "XPS", "Raman", "倍率性能", "长循环", "CV 分析", "EIS 分析", "GITT 分析", "组图工具"):
        b = W.QPushButton(name if name in ("XRD","CV 分析","长循环","倍率性能") else name + "   · 未开放")
        b.setEnabled(name in ("XRD","CV 分析","长循环","倍率性能"))
        if name=='长循环':b.clicked.connect(lambda: w.open_battery(0))
        if name=='倍率性能':b.clicked.connect(lambda: w.open_battery(1))
        if name == "CV 分析":
            b.clicked.connect(w.open_cv)
        if name == "XRD":
            b.setObjectName("active")
            b.clicked.connect(lambda: w.tabs.setCurrentIndex(0))
        nav.addWidget(b)
    nav.addStretch()
    nav.addWidget(button("我的模板", w.manage_templates))
    splitter.addWidget(rail)
    center = W.QWidget()
    area = W.QVBoxLayout(center)
    area.setContentsMargins(16, 18, 16, 12)
    w.project_title = label("XRD 工作区", "heading")
    area.addWidget(w.project_title)
    w.source = label("未导入数据")
    w.source.setTextFormat(C.Qt.TextFormat.PlainText)
    area.addWidget(w.source)
    w.tabs = W.QTabWidget()
    area.addWidget(w.tabs)
    w.stack = W.QStackedWidget()
    empty = W.QWidget()
    intro = W.QVBoxLayout(empty)
    intro.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
    mark = W.QLabel(alignment=C.Qt.AlignmentFlag.AlignCenter)
    mark.setPixmap(icon.pixmap(62, 62))
    intro.addWidget(mark)
    intro.addWidget(label("导入第一组衍射数据", "heading"))
    intro.addWidget(label("拖入 TXT 或 CSV，映射数据列后即可应用 Origin 模板。"))
    intro.addWidget(button("选择数据文件", w.choose_file))
    w.stack.addWidget(empty)
    w.preview = pg.PlotWidget(background="white")
    w.preview.showGrid(x=True, y=True, alpha=.12)
    w.line = w.preview.plot()
    w.stack.addWidget(w.preview)
    w.tabs.addTab(w.stack, "本地快速预览")
    w.actual = FigureView()
    w.tabs.addTab(w.actual, "Origin 实际效果")
    w.raw = W.QTableWidget()
    w.raw.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
    w.tabs.addTab(w.raw, "原始数据")
    w.results = W.QPlainTextEdit(readOnly=True)
    w.tabs.addTab(w.results, "运行结果")
    splitter.addWidget(center)
    panel = W.QWidget()
    side = W.QVBoxLayout(panel)
    side.setContentsMargins(14, 18, 14, 12)
    side.addWidget(label("模板与映射", "heading"))
    w.templates = W.QComboBox()
    side.addWidget(w.templates)
    w.thumb = label("尚无模板预览")
    w.thumb.setAlignment(C.Qt.AlignmentFlag.AlignCenter)
    w.thumb.setMinimumHeight(64)
    side.addWidget(w.thumb)
    library_actions = W.QHBoxLayout()
    library_actions.addWidget(button("管理模板", w.manage_templates))
    library_actions.addWidget(button("查看模板布局", w.read_layout))
    side.addLayout(library_actions)
    side.addWidget(label("数据与曲线", "heading"))
    form = W.QFormLayout()
    side.addLayout(form)
    w.files = W.QComboBox()
    w.header = W.QComboBox()
    w.header.addItems(["自动识别", "有表头", "无表头"])
    w.x, w.y = W.QComboBox(), W.QComboBox()
    w.sample = W.QLineEdit()
    w.graph, w.layer, w.slot = spin(1, 99, 1), spin(1, 99, 1), spin(1, 999, 1)
    w.sheet = W.QLineEdit("Sample")
    for name, control in (("数据文件", w.files), ("X 列", w.x), ("Y 列", w.y), ("样品名", w.sample)):
        form.addRow(name, control)
    target = W.QWidget()
    grid = W.QGridLayout(target)
    grid.setContentsMargins(0, 0, 0, 0)
    for col, (name, widget) in enumerate((("图页", w.graph), ("图层", w.layer), ("曲线", w.slot))):
        grid.addWidget(label(name), 0, col)
        grid.addWidget(widget, 1, col)
    side.addWidget(target)
    side.addWidget(button("添加 / 更新曲线映射", w.add_binding))
    w.mapping_list = W.QListWidget()
    w.mapping_list.setMaximumHeight(84)
    side.addWidget(w.mapping_list)
    side.addWidget(button("移除选中映射", w.remove_binding))
    toggle = W.QToolButton(text="▸  高级设置", checkable=True)
    side.addWidget(toggle)
    advanced = W.QWidget()
    options = W.QFormLayout(advanced)
    w.start_line = W.QSpinBox()
    w.start_line.setRange(1, 2147483647)
    w.start_line.setKeyboardTracking(False)
    w.start_line.setToolTip("当前通用 TXT/CSV：从此原文件行开始读取，可包括表头。")
    options.addRow("读取起始行", w.start_line)
    options.addRow("源文件表头", w.header)
    options.addRow("工作表分组", w.sheet)
    w.rescale = W.QCheckBox("按数据重算轴范围")
    options.addRow(w.rescale)
    w.x_label = w.text_field(options, "本地 X 轴", "2θ")
    w.y_label = w.text_field(options, "本地 Y 轴", "Intensity")
    w.x_unit = w.text_field(options, "X 单位", "deg")
    w.y_unit = w.text_field(options, "Y 单位", "")
    w.color = w.text_field(options, "本地线色", "#197D89")
    w.width = W.QDoubleSpinBox()
    w.width.setRange(.1, 12)
    w.width.setValue(1.6)
    options.addRow("本地线宽", w.width)
    w.pixels = spin(320, 10000, 1800)
    options.addRow("位图宽度 px", w.pixels)
    w.dpi = W.QComboBox()
    w.dpi.addItems(["300", "600", "1200"])
    options.addRow("位图 DPI", w.dpi)
    w.format = W.QComboBox()
    w.format.addItems(["PNG", "PNG + TIFF", "PNG + PDF", "PNG + SVG", "全部格式"])
    options.addRow("导出格式", w.format)
    w.backend = W.QComboBox()
    w.backend.addItems(["Origin", "Mock（测试记录）"])
    options.addRow("后端", w.backend)
    side.addWidget(advanced)
    advanced.hide()
    toggle.toggled.connect(advanced.setVisible)
    w.export_button = button("应用模板", w.apply_template)
    w.export_button.setObjectName("primary")
    side.addStretch()
    scroll = W.QScrollArea(widgetResizable=True)
    scroll.setWidget(panel)
    inspector = W.QWidget()
    right = W.QVBoxLayout(inspector)
    right.setContentsMargins(0, 0, 0, 6)
    right.addWidget(scroll)
    right.addWidget(w.export_button)
    splitter.addWidget(inspector)
    splitter.setSizes([165, 730, 312])
    splitter.setStretchFactor(1, 1)
    dock = W.QDockWidget("运行日志", w)
    w.log = W.QPlainTextEdit(readOnly=True)
    w.log.setMaximumBlockCount(500)
    dock.setWidget(w.log)
    w.addDockWidget(C.Qt.DockWidgetArea.BottomDockWidgetArea, dock)
    dock.hide()
    w.diagnose = button("Origin · 尚未诊断", w.start_diagnosis)
    w.statusBar().addPermanentWidget(w.diagnose)
    w.project_status = label("未导入数据")
    w.statusBar().addPermanentWidget(w.project_status)
    w.progress = W.QProgressBar()
    w.progress.setFixedWidth(80)
    w.progress.hide()
    w.statusBar().addPermanentWidget(w.progress)
    w.statusBar().addPermanentWidget(button("日志", lambda: dock.setVisible(not dock.isVisible())))

