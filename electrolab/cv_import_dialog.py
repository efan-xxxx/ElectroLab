from concurrent.futures import CancelledError
from PySide6 import QtWidgets as W
from .cv_data import CVMapping, read_cv_table


class CVImportDialog(W.QDialog):
    def __init__(self,path,parent=None, *, reader=read_cv_table):
        super().__init__(parent)
        self.setWindowTitle("CV 列映射 · " + path.name)
        self.path=path
        self.reader=reader
        self.table=None
        self.resize(760,780)
        layout=W.QVBoxLayout(self)
        form=W.QFormLayout()
        layout.addLayout(form)
        self.columns={}
        self.start_line=W.QSpinBox()
        self.start_line.setRange(1,2147483647)
        self.start_line.setKeyboardTracking(False)
        form.addRow("读取起始行（含表头）",self.start_line)
        for name in ("Potential","Current","Scan Rate","Cycle Index","Sample","Segment","Step","Direction"):
            self.columns[name]=W.QComboBox()
            form.addRow(name,self.columns[name])
        self.sample=W.QLineEdit(path.stem)
        self.rate=W.QLineEdit(placeholderText="无扫速列时必填")
        self.e_unit=W.QComboBox(); self.e_unit.addItems(["V","mV"])
        self.i_unit=W.QComboBox(); self.i_unit.addItems(["A","mA","uA","A/cm2","mA/cm2","A/g","mA/g"])
        self.v_unit=W.QComboBox(); self.v_unit.addItems(["mV/s","V/s"])
        self.previous_rate_unit="mV/s"
        self.v_unit.currentTextChanged.connect(self.change_rate_unit)
        self.tolerance=W.QLineEdit(placeholderText="留空使用自动电位容差")
        for label,item in (("手动样品名",self.sample),("手动扫速",self.rate),("电位单位",self.e_unit),
                            ("电流单位",self.i_unit),("扫速单位",self.v_unit)):
            form.addRow(label,item)
        form.addRow("自动分圈容差 (V)",self.tolerance)
        self.segment_options={}
        group=W.QGroupBox("扫描段检测参数（只影响识别，不修改测量数据）")
        settings=W.QFormLayout(group)
        for name,label,value in (("direction_threshold","方向阈值 (V/点)","1e-8"),
                ("min_segment_points","最小段点数","3"),("min_segment_span_V","最小反转跨度 (V)，空为自动",""),
                ("min_turn_distance","反转点最小间距","3"),("smooth_window","检测平滑窗口（奇数，1=关闭）","1")):
            field=W.QLineEdit(value);settings.addRow(label,field);self.segment_options[name]=field
        self.phase=W.QComboBox();self.phase.addItem("自动：第一个完整窗口扫描",0)
        self.phase.addItem("完整圈以升电位开始",1);self.phase.addItem("完整圈以降电位开始",-1)
        settings.addRow("段配对起始方向",self.phase)
        layout.addWidget(group)
        layout.addWidget(W.QLabel("请核对列映射和单位。缺少圈数列时保留自动识别的全部圈，包括不完整圈。"))
        self.preview=W.QPlainTextEdit(readOnly=True)
        layout.addWidget(self.preview)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept); buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.ok=buttons.button(W.QDialogButtonBox.StandardButton.Ok)
        self.start_line.valueChanged.connect(self.change_start_line)
        self.read_preview()

    def change_start_line(self):
        try:
            self.read_preview()
        except CancelledError:
            self.preview.setPlainText("已取消读取，可更改起始行后重试。")

    def read_preview(self):
        for box in self.columns.values():
            box.clear()
        self.table=None
        self.ok.setEnabled(False)
        try:
            table=self.reader(self.path,start_line=self.start_line.value())
        except (ValueError,OSError) as error:
            self.preview.setPlainText(str(error))
            self.start_line.setEnabled(self.path.suffix.lower() in (".txt",".csv"))
            return
        self.table=table
        self.start_line.setEnabled(table.source.importer=="delimited-text")
        for box in self.columns.values():
            box.addItem("手动指定 / 无此列",None)
            for i,column in enumerate(table.frame.columns):
                box.addItem(f"{i+1} · {column}",i)
        self.columns["Potential"].setCurrentIndex(1)
        self.columns["Current"].setCurrentIndex(2)
        aliases={"Cycle Index":("cycle","cycleindex"),"Segment":("segment","segmentindex"),
                 "Step":("step","stepindex"),"Direction":("direction","scandirection")}
        for name,words in aliases.items():
            for i,column in enumerate(self.table.frame.columns):
                if str(column).lower().replace(" ","").replace("_","") in words:
                    self.columns[name].setCurrentIndex(i+1);break
        if self.table.source.importer == "corrtest-cv":
            self.columns["Cycle Index"].setCurrentIndex(4)
            unit=str(self.table.frame.columns[1])[2:-1].replace("²","2").replace("μ","u")
            if self.i_unit.findText(unit)<0:
                raise ValueError(f"电流单位 {unit} 需要额外转换，请先确认单位。")
            self.i_unit.setCurrentText(unit)
            if "scan_rate_mV_s" in self.table.metadata:
                self.rate.setText(str(self.table.metadata["scan_rate_mV_s"]))
        frame=table.frame.head(10).copy()
        frame.index=table.lines[:len(frame)]
        frame.index.name="原文件行"
        self.preview.setPlainText(frame.to_string())
        self.ok.setEnabled(True)

    def mapping(self):
        options={name:(int(f.text()) if name in ("min_segment_points","min_turn_distance","smooth_window")
                       else float(f.text()) if f.text().strip() else None) for name,f in self.segment_options.items()}
        return CVMapping(*(self.columns[name].currentData() for name in
                           ("Potential","Current","Scan Rate","Cycle Index","Sample")),
                         self.e_unit.currentText(),self.i_unit.currentText(),self.v_unit.currentText(),
                         float(self.tolerance.text()) if self.tolerance.text().strip() else None,
                         **{name.lower():self.columns[name].currentData() for name in ("Segment","Step","Direction")},
                         cycle_phase=self.phase.currentData(),**options)

    def change_rate_unit(self,unit):
        try:
            value=float(self.rate.text())
            volts=value*(.001 if self.previous_rate_unit=="mV/s" else 1)
            self.rate.setText(f"{volts*(1000 if unit=='mV/s' else 1):.12g}")
        except ValueError:
            pass
        self.previous_rate_unit=unit

    def parameters(self):
        return dict(mapping=self.mapping(),sample=self.sample.text().strip(),
                    rate=float(self.rate.text()) if self.rate.text().strip() else None)
