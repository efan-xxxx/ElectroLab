from pathlib import Path
from uuid import uuid4
from concurrent.futures import CancelledError, ThreadPoolExecutor
import json

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore as C, QtGui as G, QtWidgets as W

from .import_task import run_import_task
from .cv_data import CVSession, object_metadata, read_cv_table, split_cv
from .cv_analysis import (PeakSpec, extract_peak, average_cycles, stability, tafel,
                          b_value, diffusion, branch)
from .cv_analysis import track_peaks
from .cv_export import export_cv
from .cv_import_dialog import CVImportDialog
from .template_library import TemplateLibrary
from .workspace_view import LIGHT, button, FigureView
from .userdata import data_dir
from .analysis_widgets import ResultsDrawer,configure_splitter,export_form,polish_workspace,FitMetrics


class CVWindow(W.QMainWindow):
    completed=C.Signal(object)
    export_stage=C.Signal(str)

    def __init__(self,parent=None):
        super().__init__(parent)
        self.setWindowTitle("ElectroLab Studio · CV Analysis Center")
        self.resize(1450,930)
        self.setStyleSheet(LIGHT)
        self.setAcceptDrops(True)
        self.session=CVSession()
        self.library=TemplateLibrary()
        self.analyses=[]
        self.tafel_cache={}
        self.peaks=[]
        self.peak_inclusions={}
        self.colors={}
        self.explicit_colors={}
        self.flags={}
        self.selection_signature=()
        self.workspace_selections={}
        self.previous_mode=0
        self.job=None
        self.closed=False
        self.tafel_markers=[]
        self.queue=ThreadPoolExecutor(max_workers=1)
        self.edit_undo=[]
        self.completed.connect(self.finish)
        self.timer=C.QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(250)
        self.timer.timeout.connect(self.live_tafel)
        self.kinetics_last=None
        self.kinetics_timer=C.QTimer(self);self.kinetics_timer.setSingleShot(True);self.kinetics_timer.setInterval(300)
        self.kinetics_timer.timeout.connect(self.recalculate_kinetics)
        top=self.addToolBar("CV")
        top.setMovable(False)
        top.addAction("导入 CV",self.import_files)
        selection=W.QToolButton();selection.setText("选择与管理 ▾")
        menu=W.QMenu(selection)
        for text,action in (("全选",lambda:self.check_all(True)),("取消全选",lambda:self.check_all(False)),
                            ("样品颜色",self.choose_color),("排除对象",self.exclude_cycles),
                            ("恢复对象",self.restore_cycles),("重新识别参数",self.resegment_dialog),
                            ("恢复自动识别",self.restore_cycles_auto)):
            menu.addAction(text,action)
        selection.setMenu(menu);selection.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup)
        top.addWidget(selection)
        top.addAction("修正圈数 / 参数",self.edit_cycles)
        top.addAction('撤销人工修正',self.undo_edit)
        top.addAction('移除数据来源',self.remove_sources)
        top.addAction('重置分析参数',self.reset_parameters)
        self.rect_action=top.addAction("框选对象")
        self.rect_action.setCheckable(True);self.rect_action.toggled.connect(self.toggle_box)
        top.addAction("应用框选",self.apply_box)
        top.addAction("CV Mapping",self.open_mapping)
        top.addAction("导出",self.export_selection)
        split=W.QSplitter()
        self.setCentralWidget(split)
        left=W.QWidget()
        controls=W.QVBoxLayout(left)
        self.mode=W.QComboBox()
        self.mode.addItems(["多样品 CV / Tafel","多扫速 CV / 动力学"])
        self.mode.setToolTip("Multi-Sample CV / Multi-Scan-Rate CV")
        self.mode.currentIndexChanged.connect(self.change_mode)
        controls.addWidget(self.mode)
        self.tree=W.QTreeWidget()
        self.tree.setHeaderLabels(["样品 / 扫速 / 对象","状态"])
        self.tree.setColumnWidth(0,172)
        self.tree.header().setSectionResizeMode(1,W.QHeaderView.ResizeMode.ResizeToContents)
        self.tree.itemChanged.connect(self.plot_selected)
        self.tree.currentItemChanged.connect(self.focus_object)
        controls.addWidget(self.tree)
        controls.addWidget(W.QLabel("勾选圈数用于叠加与导出。\n选中一行作为手动标峰的目标圈。"))
        split.addWidget(left)
        middle=W.QWidget()
        center=W.QVBoxLayout(middle)
        self.plot=pg.PlotWidget(background="w")
        self.plot.setDownsampling(auto=False)
        self.plot.setClipToView(False)
        self.plot.addLegend()
        self.plot.setLabel("bottom","Potential (V)")
        self.plot.setLabel("left","Current")
        self.plot.showGrid(x=True,y=True,alpha=.12)
        self.region=pg.LinearRegionItem(values=[0,.2])
        self.region.sigRegionChangeFinished.connect(self.region_changed)
        self.plot.scene().sigMouseClicked.connect(self.click_peak)
        self.center_split=W.QSplitter(C.Qt.Orientation.Vertical)
        center.addWidget(self.center_split)
        self.center_split.addWidget(self.plot)
        self.box=None
        self.plot.scene().sigMouseClicked.connect(self.pick_object)
        self.fit_plot=pg.PlotWidget(background="w")
        self.center_split.addWidget(self.fit_plot)
        self.fit_plot.hide()
        self.bottom=W.QTabWidget()
        self.raw=W.QPlainTextEdit(readOnly=True)
        self.output=W.QPlainTextEdit(readOnly=True)
        self.history=W.QPlainTextEdit(readOnly=True)
        self.actual=FigureView()
        self.curve_table=W.QTableWidget(0,3);self.curve_table.setHorizontalHeaderLabels(['Potential (V)','Current','源文件行号'])
        self.curve_table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.curve_table.horizontalHeader().setStretchLastSection(True)
        self.bottom.addTab(self.curve_table,"圈数据（前200点）")
        self.bottom.addTab(self.output,"拟合结果")
        self.bottom.addTab(self.history,"导出记录")
        self.bottom.addTab(self.actual,"Origin 实际图像")
        self.summary=W.QTableWidget(0,8)
        self.summary.setHorizontalHeaderLabels(["对象","数值","R²","点数","方法","样品","峰","区间 / 扫速"])
        self.summary.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.summary.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents)
        self.bottom.addTab(self.summary,"分析汇总")
        segment_page=W.QWidget();segment_layout=W.QVBoxLayout(segment_page)
        self.segment_table=W.QTableWidget(0,8)
        self.segment_table.setHorizontalHeaderLabels(["段","方向","起始索引","结束索引","起始源行","结束源行","起始电位 V","结束电位 V"])
        self.segment_table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.segment_table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.segment_table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents)
        self.segment_table.cellDoubleClicked.connect(self.edit_segment)
        segment_layout.addWidget(W.QLabel("双击方向列修改标签；双击结束源行调整与下一段的共享边界。"))
        segment_layout.addWidget(self.segment_table)
        self.bottom.addTab(segment_page,"扫描段")
        self.segment_object_id=None
        self.result_details=W.QTableWidget(0,2)
        self.result_details.setHorizontalHeaderLabels(["参数","值"])
        self.result_details.horizontalHeader().setStretchLastSection(True)
        self.result_details.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.bottom.addTab(self.result_details,"参数详情")
        self.bottom.setCurrentWidget(self.summary)
        self.drawer=ResultsDrawer(self.bottom);self.center_split.addWidget(self.drawer)
        self.center_split.setSizes([620,180,150])
        self.center_split.setStretchFactor(0,5)
        self.center_split.setStretchFactor(1,2)
        self.center_split.setStretchFactor(2,1)
        split.addWidget(middle)
        self.tabs=W.QTabWidget()
        self.tabs.currentChanged.connect(self.analysis_changed)
        self.build_tafel()
        self.build_peaks()
        self.build_kinetics()
        self.build_cycles()
        for field in (self.peak_name,self.peak_low,self.peak_high,self.max_shift):
            field.editingFinished.connect(lambda:self.invalidate_results(True))
        self.baseline_peak.toggled.connect(lambda *_:self.invalidate_results(True))
        self.peak_direction.currentIndexChanged.connect(lambda *_:self.invalidate_results(True))
        self.polarity.currentIndexChanged.connect(lambda *_:self.invalidate_results(True))
        right=W.QWidget();right_layout=W.QVBoxLayout(right)
        self.analysis_mode=W.QComboBox()
        self.analysis_mode.addItems(["Tafel 分析","峰识别与校正","多扫速动力学","对象与稳定性"])
        right_layout.addWidget(W.QLabel("分析控制"))
        self.workspace_switch=W.QTabBar();self.workspace_switch.setObjectName('workspaceSwitch');self.workspace_switch.setExpanding(True)
        for text in ('Tafel','寻峰','动力学','圈管理'):self.workspace_switch.addTab(text)
        self.workspace_switch.currentChanged.connect(self.analysis_mode.setCurrentIndex)
        self.analysis_mode.currentIndexChanged.connect(self.workspace_switch.setCurrentIndex)
        self.analysis_mode.hide();right_layout.addWidget(self.workspace_switch)
        self.tabs.tabBar().hide()
        self.analysis_mode.currentIndexChanged.connect(self.tabs.setCurrentIndex)
        self.tabs.currentChanged.connect(self.analysis_mode.setCurrentIndex)
        right_layout.addWidget(self.tabs)
        self.result_card=FitMetrics();right_layout.insertWidget(1,self.result_card)
        right.setMinimumWidth(280)
        split.addWidget(right)
        split.setSizes([260,850,340])
        split.setStretchFactor(1,1)
        configure_splitter(split)
        self.confirm_model.toggled.connect(lambda *_:self.invalidate_results())
        self.confirm_model.toggled.connect(self.schedule_kinetics)
        self.point_reason.textChanged.connect(lambda *_:self.invalidate_results())
        self.track.toggled.connect(lambda *_:self.invalidate_results(True))
        for field in (self.n,self.area,self.concentration,self.temperature,self.mass,self.baseline,self.excluded,self.reason):
            field.textChanged.connect(lambda *_:self.invalidate_results())
        for field in (self.n,self.area,self.concentration,self.temperature,self.mass):field.textChanged.connect(self.schedule_kinetics)
        for field in (self.tafel_name,self.baseline,self.excluded,self.reason,self.peak_name,self.peak_low,
                      self.peak_high,self.n,self.area,self.concentration,self.temperature,self.mass):
            field.editingFinished.connect(self.invalidate_results)
        for box in (self.tafel_dir,self.peak_direction,self.polarity,self.area_unit,self.concentration_unit):
            box.currentIndexChanged.connect(lambda *_:self.invalidate_results())

        self.statusBar().showMessage("导入 CV 后确认列、扫速和电流单位")
        polish_workspace(self,'CV 分析工作站')

    def form_page(self,title):
        page=W.QWidget()
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);scroll.setWidget(page)
        scroll.setFrameShape(W.QFrame.Shape.NoFrame)
        form=W.QFormLayout(page)
        form.setLabelAlignment(C.Qt.AlignmentFlag.AlignLeft)
        form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapAllRows)
        form.setVerticalSpacing(9)
        form.setFieldGrowthPolicy(W.QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.tabs.addTab(scroll,title)
        return form

    def field(self,form,title,default=""):
        item=W.QLineEdit(default)
        form.addRow(title,item)
        return item

    def build_tafel(self):
        form=self.form_page("Tafel")
        self.tafel_name=self.field(form,"峰名","Peak 1")
        self.tafel_polarity=W.QComboBox()
        self.tafel_polarity.addItems(["未确认","氧化峰","还原峰"])
        form.addRow("峰类型",self.tafel_polarity)
        self.tafel_polarity.currentIndexChanged.connect(lambda *_:self.invalidate_results())
        self.tafel_dir=W.QComboBox()
        self.tafel_dir.addItems(["升电位支路 (+1)","降电位支路 (-1)"])
        form.addRow("扫描方向",self.tafel_dir)
        self.low=self.field(form,"电位下限 (V)","0")
        self.high=self.field(form,"电位上限 (V)","0.2")
        self.baseline=self.field(form,"基线电流（圈数据单位）","0")
        self.excluded=self.field(form,"排除点索引（0 起始，逗号分隔）")
        self.reason=self.field(form,"排除原因")
        form.addRow(button("使用输入区间",self.set_region))
        form.addRow(button("拟合选中各圈",self.fit_tafel))
        note=W.QLabel("E 对 log10(|I − baseline|) 拟合\n输出 apparent Tafel slope (mV/dec)。\n拖动中央阴影区可重复拟合，结果保留方法和点索引。")
        note.setWordWrap(True)
        form.addRow(note)
        for item in (self.low,self.high):
            item.editingFinished.connect(self.set_region)

    def build_peaks(self):
        form=self.form_page("峰识别")
        self.peak_name=self.field(form,"峰名","Peak 1")
        self.peak_low=self.field(form,"搜索下限 (V)","-1")
        self.peak_high=self.field(form,"搜索上限 (V)","1")
        self.peak_direction=W.QComboBox();self.peak_direction.addItems(["升电位","降电位"])
        self.polarity=W.QComboBox();self.polarity.addItems(["氧化正峰","还原负峰"])
        form.addRow("支路",self.peak_direction)
        form.addRow("峰极性",self.polarity)
        self.baseline_peak=W.QCheckBox("局部窗口两端线性基线")
        form.addRow(self.baseline_peak)
        self.track=W.QCheckBox("按扫速递增追踪最近的对应峰")
        self.track.setChecked(True)
        form.addRow(self.track)
        self.max_shift=self.field(form,"最大对应峰偏移 (V)","0.2")
        form.addRow(button("提取选中圈对应峰",self.find_peaks))
        self.manual=W.QPushButton("手动标峰 · 点击原始曲线")
        self.manual.setCheckable(True)
        form.addRow(self.manual)
        self.peak_table=W.QTableWidget(0,7)
        self.peak_table.setHorizontalHeaderLabels(["使用","样品 / 峰","mV/s","圈","Ep (V)","Ip","单位"])
        self.peak_table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.peak_table.cellDoubleClicked.connect(self.correct_peak)
        self.peak_table.itemChanged.connect(self.peak_use_changed)
        self.peak_table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents)
        form.addRow(self.peak_table)
        form.addRow(W.QLabel("双击 Ep / Ip 可校正，须填写原因。\n取消勾选须填写下页的排除原因。"))

    def build_kinetics(self):
        form=self.form_page("多扫速拟合")
        self.kinetics_mode=W.QComboBox();self.kinetics_mode.addItems(['b 值拟合','表观扩散系数'])
        form.addRow('动力学分析',self.kinetics_mode)
        self.b_button=button("逐样品逐峰计算 b 值",self.fit_b);form.addRow(self.b_button)
        self.point_reason=self.field(form,"扫速点排除原因")
        self.n=self.field(form,"电子转移数 n")
        self.area=self.field(form,"有效电极面积")
        self.area_unit=W.QComboBox();self.area_unit.addItems(["cm2","m2"])
        form.addRow("面积单位",self.area_unit)
        self.concentration=self.field(form,"活性物质浓度")
        self.concentration_unit=W.QComboBox();self.concentration_unit.addItems(["mol/cm3","mol/L","mol/m3"])
        form.addRow("浓度单位",self.concentration_unit)
        self.temperature=self.field(form,"温度 T (K)")
        self.mass=self.field(form,"质量 (g)，质量归一化时必填")
        self.confirm_model=W.QCheckBox("已确认经典可逆、平面半无限扩散模型参数")
        form.addRow(self.confirm_model)
        self.diffusion_button=button("计算表观扩散系数",self.fit_diffusion);form.addRow(self.diffusion_button)
        formula=W.QLabel("Ip = 2.69×10⁵ n³ᐟ² A C √D √v\n298.15 K，电流 A，面积 cm²，浓度 mol/cm³，扫速 V/s。\n其他温度乘 √(298.15/T)。\n复杂电池转化体系输出 apparent D。")
        formula.setWordWrap(True)
        form.addRow(formula)
        b_hint=W.QLabel('拟合前确认\n\n在左侧勾选各扫速的分析圈，进入「寻峰」确认对应峰及峰电流，再返回此处拟合。\n\n分析记录会保存参与拟合的数据点及手动修正。')
        b_hint.setWordWrap(True);b_hint.setObjectName('analysisHint');form.addRow(b_hint)
        diffusion_widgets=[self.n,self.area,self.area_unit,self.concentration,self.concentration_unit,self.temperature,self.mass,self.confirm_model,formula,self.diffusion_button]
        # Keep calculation actions visible; show model parameters only for diffusion.
        self.kinetics_mode.currentIndexChanged.connect(lambda i:[form.setRowVisible(w,bool(i)) for w in diffusion_widgets])
        self.kinetics_mode.currentIndexChanged.connect(lambda i:form.setRowVisible(self.b_button,not i))
        self.kinetics_mode.currentIndexChanged.connect(lambda i:form.setRowVisible(b_hint,not i))
        for widget in diffusion_widgets:form.setRowVisible(widget,False)

    def build_cycles(self):
        form=self.form_page("圈数与稳定性")
        self.relative=self.field(form,"峰电流变化标记阈值","0.1")
        self.shift=self.field(form,"峰位偏移标记阈值 (V)","0.02")
        form.addRow(button("比较相邻选中圈",self.compare_cycles))
        self.grid=self.field(form,"每支路公共网格点数","401")
        form.addRow(button("平均选中圈",self.average))
        info=W.QLabel("平均限定同一样品、扫速和单位，按两个扫描方向分别插值。\n不完整圈和异常圈均保留。排除操作需填写原因。")
        info.setWordWrap(True)
        form.addRow(info)

    def checked_ids(self):
        ids=[]
        iterator=W.QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            item=iterator.value()
            key=item.data(0,C.Qt.ItemDataRole.UserRole)
            if key and item.checkState(0)==C.Qt.CheckState.Checked and key not in self.session.exclusions:
                ids.append(key)
            iterator+=1
        return ids

    def selected_cycles(self):
        ids=self.checked_ids()
        if not ids:
            raise ValueError("请勾选要分析的圈数。")
        return [self.session.cycles[key] for key in ids]

    def invalidate_results(self,clear_peaks=False):
        if hasattr(self,'result_card'):self.result_card.update_result()
        for marker in self.tafel_markers:self.plot.removeItem(marker)
        self.tafel_markers.clear()
        self.actual.setText('输入已改变，重新导出后显示对应的 Origin 图像')
        self.timer.stop()
        self.kinetics_timer.stop()
        if not clear_peaks:
            active=set(self.checked_ids())
            self.tafel_cache={key:value for key,value in self.tafel_cache.items()
                              if key[0] not in active or key[1]!=self.tafel_name.text()
                              or key[2]!=(1 if self.tafel_dir.currentIndex()==0 else -1)}
        self.analyses.clear()
        self.summary.setRowCount(0)
        self.fit_plot.clear()
        self.fit_plot.hide()
        self.result_details.setRowCount(0)
        self.output.setPlainText("对象或参数已改变，待重新计算。")
        if clear_peaks:
            self.kinetics_last=None
            self.peaks.clear()
            self.peak_table.setRowCount(0)
            self.peak_inclusions.clear()
        for item in list(self.tafel_cache.values()):
            if item["cycle_id"] in self.checked_ids():
                self.record(item["operation"],{key:value for key,value in item.items() if key!="operation"})

    def restore_cycles_auto(self):
        self.capture_edit()
        self.session.restore_automatic()
        self.rebuild_tree(list(self.session.cycles))

    def capture_edit(self):
        from copy import deepcopy
        self.edit_undo.append({name:getattr(self.session,name).copy() for name in
            ('cycles','automatic','exclusions','origins','calibrations')})
        self.edit_undo[-1]['imports']=deepcopy(self.session.imports)
        self.edit_undo=self.edit_undo[-20:]

    def reset_parameters(self):
        if self.job:return
        defaults={'tafel_name':'Peak 1','low':'0','high':'0.2','baseline':'0','excluded':'','reason':'',
            'peak_name':'Peak 1','peak_low':'-1','peak_high':'1','max_shift':'0.2','n':'','area':'',
            'concentration':'','temperature':'','mass':'','relative':'0.1','shift':'0.02','grid':'401'}
        before={name:getattr(self,name).text() for name in defaults}
        for name,value in defaults.items():getattr(self,name).setText(value)
        self.confirm_model.setChecked(False);self.invalidate_results(True)
        self.session.history.append(dict(operation='reset-analysis-parameters',before=before,after=defaults))
        self.set_region()

    def undo_edit(self):
        if self.job or not self.edit_undo:return
        state=self.edit_undo.pop()
        for name,value in state.items():setattr(self.session,name,value)
        self.session.history.append(dict(operation='undo-manual-edit',objects=list(self.session.cycles)))
        self.invalidate_results(True);self.rebuild_tree(list(self.session.cycles))

    def remove_sources(self):
        if self.job:return
        ids=self.checked_ids()
        if not ids:return
        origins={self.session.origins[key] for key in ids}
        affected=[c for c in self.session.cycles.values() if self.session.origins[c.id] in origins]
        text='移除以下来源的所有扫描对象及分析引用？原始文件和已导出成果保留。\n'+ '\n'.join(
            f'{c.sample} · {c.object_name}' for c in affected)
        if W.QMessageBox.question(self,'移除项目数据',text)!=W.QMessageBox.StandardButton.Yes:return
        self.session.remove_sources(ids);self.edit_undo.clear();self.tafel_cache.clear()
        self.workspace_selections.clear();self.flags.clear();self.invalidate_results(True)
        self.rebuild_tree(list(self.session.cycles))

    def edit_cycles(self):
        try:
            ids=self.checked_ids()
            if not ids:
                raise ValueError("请勾选要修正或合并的圈。")
            c=self.session.cycles[ids[0]]
            dialog=W.QDialog(self,windowTitle="修正圈数与参数 · 使用原文件行号")
            form=W.QFormLayout(dialog)
            controls=[]
            for label,value in (("圈编号",c.number),("起始源行",min(self.session.cycles[k].source_rows[0] for k in ids)),
                                ("结束源行",max(self.session.cycles[k].source_rows[-1] for k in ids)),
                                ("扫速 mV/s",c.rate*1000),("拆分源行（可留空）","")):
                control=W.QLineEdit(str(value));form.addRow(label,control);controls.append(control)
            complete=W.QCheckBox("完整圈（人工确认）");complete.setChecked(c.complete);form.addRow(complete)
            kind=W.QComboBox()
            for title,value in (("完整圈","full_cycle"),("半圈","half_cycle"),("部分扫描段","partial_segment")):
                kind.addItem(title,value)
            kind.setCurrentIndex(kind.findData(c.object_type));form.addRow("对象类型",kind)
            kind.currentIndexChanged.connect(lambda *_:complete.setChecked(kind.currentData()=="full_cycle"))
            direction=W.QComboBox()
            for title,value in (("沿用当前",None),("升电位 / anodic",1),("降电位 / cathodic",-1),("往返 / mixed",0)):
                direction.addItem(title,value)
            form.addRow("方向标签（参与支路分析）",direction)
            position=W.QComboBox()
            for title,value in (("无 / 圈内",""),("起始半圈","leading"),("末尾半圈","trailing"),("中间部分","interior")):
                position.addItem(title,value)
            position.setCurrentIndex(max(0,position.findData(c.position)));form.addRow("位置",position)
            eunit=W.QComboBox();eunit.addItems(["沿用","V","mV"]);form.addRow("原始电位单位重解释",eunit)
            iunit=W.QComboBox();iunit.addItems(["沿用","A","mA","uA","A/cm2","mA/cm2","A/g","mA/g"]);form.addRow("自动快照电流单位重解释",iunit)
            form.addRow(W.QLabel("多选时合并。所有单位重解释从自动快照计算，避免重复转换。"))
            form.addRow(button("应用",dialog.accept))
            if dialog.exec():
                number,start,end,rate,split=[v.text() for v in controls]
                self.capture_edit()
                cycles=self.session.revise(ids,number=int(number),start=int(start),end=int(end),
                    rate_mV_s=float(rate),complete=complete.isChecked(),potential_unit=None if eunit.currentIndex()==0 else eunit.currentText(),
                    current_unit=None if iunit.currentIndex()==0 else iunit.currentText(),
                    split_at=int(split) if split.strip() else None,merge=len(ids)>1,
                    object_type="partial_segment" if split.strip() and kind.currentData()=="full_cycle" else kind.currentData(),
                    direction=direction.currentData(),position=position.currentData())
                self.rebuild_tree([c.id for c in cycles])
        except ValueError as error:self.error(error)

    def current_cycle(self):
        row=self.tree.currentItem()
        key=row.data(0,C.Qt.ItemDataRole.UserRole) if row else None
        return self.session.cycles.get(key) if key in self.checked_ids() else None

    def resegment_dialog(self):
        try:
            ids=self.checked_ids()
            if not ids:raise ValueError("请勾选同一导入来源中的对象。")
            mapping=self.session.imports[self.session.origins[ids[0]]]["mapping"]
            dialog=W.QDialog(self,windowTitle="重新识别 · 影响该次导入的全部对象")
            form=W.QFormLayout(dialog);fields={}
            for key,label in (("direction_threshold","方向阈值 V/点"),("min_segment_points","最小段点数"),
                              ("min_segment_span_V","最小反转跨度 V（可留空）"),("min_turn_distance","反转最小间距"),
                              ("smooth_window","检测平滑窗口（奇数）"),("cycle_tolerance_V","闭合容差 V（可留空）")):
                value=mapping.get(key);fields[key]=W.QLineEdit("" if value is None else str(value));form.addRow(label,fields[key])
            phase=W.QComboBox()
            for name,value in (("自动",0),("升电位开始",1),("降电位开始",-1)):phase.addItem(name,value)
            phase.setCurrentIndex(max(0,phase.findData(mapping.get("cycle_phase",0))))
            form.addRow("完整圈配对方向",phase)
            form.addRow(W.QLabel("保留已映射的仪器字段；本次来源的手动修正及分析将失效。"))
            form.addRow(button("重新识别",dialog.accept))
            if dialog.exec():
                parameters={key:(int(f.text()) if key in ("min_segment_points","min_turn_distance","smooth_window")
                            else float(f.text()) if f.text().strip() else None) for key,f in fields.items()}
                self.capture_edit()
                fresh=self.session.resegment(ids,cycle_phase=phase.currentData(),**parameters)
                self.rebuild_tree([c.id for c in fresh])
        except ValueError as error:self.error(error)

    def change_mode(self,index):
        self.workspace_selections[self.previous_mode]=self.checked_ids()
        self.previous_mode=index
        selected=self.workspace_selections.get(index,list(self.session.cycles))
        self.rebuild_tree(selected)
        self.tabs.setCurrentIndex(0 if index==0 else 1)

    def rebuild_tree(self,selected=None):
        selected=set(self.checked_ids() if selected is None else selected)
        with C.QSignalBlocker(self.tree):
            self.tree.clear()
            for name,rates in self.session.hierarchy().items():
                sample=W.QTreeWidgetItem(self.tree,[name])
                sample.setFlags(sample.flags() | C.Qt.ItemFlag.ItemIsAutoTristate | C.Qt.ItemFlag.ItemIsUserCheckable)
                sample.setCheckState(0,C.Qt.CheckState.Unchecked)
                for rate,cycles in rates.items():
                    parent=W.QTreeWidgetItem(sample,[f"{rate*1000:g} mV/s"])
                    parent.setFlags(parent.flags() | C.Qt.ItemFlag.ItemIsAutoTristate | C.Qt.ItemFlag.ItemIsUserCheckable)
                    parent.setCheckState(0,C.Qt.CheckState.Unchecked)
                    for c in cycles:
                        excluded=self.session.exclusions.get(c.id)
                        label=c.object_name + (" · 已排除" if excluded else "")
                        status={"leading":"起始半圈","trailing":"末尾半圈","interior":"部分扫描段"}.get(c.position,"完整" if c.complete else "不完整")
                        if c.method.startswith("manual"):status+="\n手动修正"
                        if c.id in self.flags:
                            label+=" · 异常提示"
                        row=W.QTreeWidgetItem(parent,[label,status])
                        row.setData(0,C.Qt.ItemDataRole.UserRole,c.id)
                        row.setCheckState(0,C.Qt.CheckState.Checked if c.id in selected and not excluded else C.Qt.CheckState.Unchecked)
                        row.setToolTip(0,excluded or f"{c.source.path}\n{object_metadata(c)}")
            self.tree.expandAll()
        self.plot_selected()

    def check_all(self,value):
        self.rebuild_tree(list(self.session.cycles) if value else [])

    def import_files(self):
        files,_=W.QFileDialog.getOpenFileNames(self,"导入 CV 数据","","CV (*.csv *.txt *.xlsx *.xls)")
        self.load_files(files)

    def load_files(self,files):
        if self.job:return
        def read(path, **options):
            return run_import_task(self, self.queue, f"正在读取 {Path(path).name}", read_cv_table, path, **options)

        for path in files:
            try:
                dialog = CVImportDialog(Path(path), self, reader=read)
                if dialog.exec():
                    params = dialog.parameters()
                    table = dialog.table
                    cycles = run_import_task(self, self.queue, "正在识别 CV 扫描段", split_cv,
                                             table, **params)
                    self.session.commit_import(table, cycles=cycles, **params)
                    self.edit_undo.clear()
                    self.rebuild_tree(self.checked_ids()+[c.id for c in cycles])
            except CancelledError:
                self.statusBar().showMessage("已取消本次导入")
                break
            except Exception as error:
                self.error(error)
                W.QMessageBox.warning(self,"CV 导入失败",str(error))

    def dragEnterEvent(self,event):
        if not self.job and event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):
        self.load_files([url.toLocalFile() for url in event.mimeData().urls() if url.isLocalFile()])

    def plot_selected(self,*_):
        self.timer.stop()
        self.plot.clear()
        self.box=None
        with C.QSignalBlocker(self.rect_action):self.rect_action.setChecked(False)
        self.tafel_markers.clear()
        self.plot.addItem(self.region)
        self.region.setVisible(self.tabs.currentIndex()==0)
        ids=self.checked_ids()
        if len(ids)==1:
            c=self.session.cycles[ids[0]]
            if c.direction in (-1,1):
                for box in (self.tafel_dir,self.peak_direction):
                    with C.QSignalBlocker(box):box.setCurrentIndex(0 if c.direction==1 else 1)
        if tuple(ids)!=self.selection_signature:
            self.selection_signature=tuple(ids)
            self.invalidate_results(True)
        units={self.session.cycles[key].current_unit for key in ids}
        if len(units)>1:
            self.error(ValueError("叠加曲线的电流归一化方式不同，请分别选择。"))
            return
        self.plot.setLabel("left",f"Current ({next(iter(units),'A')})")
        palette=["#197d89","#be6250","#8563a1","#729553","#d1a340"]
        for key in ids:
            c=self.session.cycles[key]
            self.colors.setdefault(c.sample,palette[len(self.colors)%len(palette)])
            line=self.plot.plot(c.potential,c.current,pen=pg.mkPen(self.colors[c.sample],width=1.2),
                           name=f"{c.sample} {c.rate*1000:g} mV/s {c.object_name}")
            line.setProperty("object_id",c.id)
            line.setOpacity(.25)
            self.paint_segments(c)
        self.plot.enableAutoRange()
        if ids:
            curves=[self.session.cycles[key] for key in ids]
            self.plot.setXRange(min(min(c.potential) for c in curves),max(max(c.potential) for c in curves),padding=.03)
        self.statusBar().showMessage(f"{len(self.session.cycles)} 个扫描对象 · 勾选 {len(ids)} 个 · 本地数据预览")
        self.focus_object()

    def analysis_changed(self,index):
        self.region.setVisible(index==0)

    def paint_segments(self,c):
        # Graphics paths distinguish branch segments without introducing extra analysis curves.
        palette={1:"#70aeb6",-1:"#b6a0c5",0:"#c1ad88"}
        for n,s in enumerate(c.segments):
            path=pg.arrayToQPath(np.asarray(c.potential[s.start_index:s.end_index+1]),
                                np.asarray(c.current[s.start_index:s.end_index+1]))
            item=W.QGraphicsPathItem(path)
            pen=pg.mkPen(palette[s.direction],width=2)
            pen.setCosmetic(True);item.setPen(pen);item.setZValue(-1)
            self.plot.addItem(item,ignoreBounds=True)

    def focus_object(self,*_):
        self.show_raw()
        c=self.current_cycle()
        if c is None and len(self.checked_ids())==1:c=self.session.cycles[self.checked_ids()[0]]
        for curve in self.plot.listDataItems():
            active=bool(c and curve.property("object_id")==c.id)
            pen=G.QPen(curve.opts["pen"]) if curve.opts.get("pen") is not None else None
            if pen:
                pen.setWidthF(2.8 if active else 1.4);curve.setPen(pen)
                curve.setOpacity(1 if active else .25)
        if c:
            self.statusBar().showMessage(f"当前对象：{c.sample} · {c.object_name} · {c.object_type} · 原文件行 {c.source_rows[0]}–{c.source_rows[-1]}")

    def pick_object(self,event):
        if self.manual.isChecked() or self.box is not None or event.button()!=C.Qt.MouseButton.LeftButton:
            return
        point=self.plot.plotItem.vb.mapSceneToView(event.scenePos())
        ranges=self.plot.viewRange();width=max(self.plot.width(),1);height=max(self.plot.height(),1)
        sx=max(ranges[0][1]-ranges[0][0],1e-20)/width
        sy=max(ranges[1][1]-ranges[1][0],1e-20)/height
        closest=None;distance=144.
        for key in self.checked_ids():
            c=self.session.cycles[key];stride=max(1,len(c.potential)//5000)
            d=np.min(((np.asarray(c.potential)[::stride]-point.x())/sx)**2+
                     ((np.asarray(c.current)[::stride]-point.y())/sy)**2)
            if d<distance:closest=key;distance=d
        if closest:self.select_object(closest)

    def select_object(self,key):
        self.rebuild_tree([key])
        iterator=W.QTreeWidgetItemIterator(self.tree)
        while iterator.value():
            row=iterator.value()
            if row.data(0,C.Qt.ItemDataRole.UserRole)==key:
                self.tree.setCurrentItem(row);break
            iterator+=1
        c=self.session.cycles[key]
        if c.direction in (-1,1):
            index=0 if c.direction==1 else 1
            self.tafel_dir.setCurrentIndex(index);self.peak_direction.setCurrentIndex(index)

    def toggle_box(self,visible):
        if self.box is not None:
            self.plot.removeItem(self.box);self.box=None
        if visible:
            (a,b),(c,d)=self.plot.viewRange()
            self.box=pg.RectROI((a+(b-a)*.2,c+(d-c)*.2),((b-a)*.6,(d-c)*.6),pen="#197d89")
            self.box.setZValue(100);self.plot.addItem(self.box,ignoreBounds=True)
            self.statusBar().showMessage("拖动矩形后点击‘应用框选’选择相交对象；边界修正在‘修正圈数 / 参数’中完成。")

    def apply_box(self):
        if self.box is None:return
        x,y=self.box.pos();width,height=self.box.size()
        ids=[]
        for key in self.checked_ids():
            c=self.session.cycles[key];e=np.asarray(c.potential);i=np.asarray(c.current)
            if np.any((e>=x)&(e<=x+width)&(i>=y)&(i<=y+height)):ids.append(key)
        self.rect_action.setChecked(False)
        self.rebuild_tree(ids)

    def show_raw(self):
        c=self.current_cycle()
        if c is None and len(self.checked_ids())==1:c=self.session.cycles[self.checked_ids()[0]]
        self.segment_object_id=c.id if c else None
        self.segment_table.setRowCount(len(c.segments) if c else 0)
        if c:
            for row,s in enumerate(c.segments):
                values=[row+1,{1:"升电位",-1:"降电位",0:"未知"}[s.direction],
                        c.source_indexes[s.start_index],c.source_indexes[s.end_index],
                        c.source_rows[s.start_index],c.source_rows[s.end_index],s.start_potential,s.end_potential]
                for col,value in enumerate(values):self.segment_table.setItem(row,col,W.QTableWidgetItem(str(value)))
            import pandas as pd
            self.curve_table.setRowCount(min(len(c.potential),200))
            for row,values in enumerate(zip(c.potential[:200],c.current[:200],c.source_rows[:200])):
                for col,value in enumerate(values):self.curve_table.setItem(row,col,W.QTableWidgetItem(str(value)))
            self.raw.setPlainText(f"{c.sample} | {c.rate*1000:g} mV/s | {c.object_name} · {c.object_type}\n"
                + pd.DataFrame(dict(E_V=c.potential,I=c.current,source_row=c.source_rows)).head(100).to_string(index=False)+"\n（仅预览前 100 点，完整数据参与分析与导出）")
        else:
            self.curve_table.setRowCount(0)
            self.raw.setPlainText("请选中已勾选圈的行查看数值。绘图和分析仅使用勾选圈。")

    def edit_segment(self,row,column):
        try:
            key=self.segment_object_id
            if not key:return
            c=self.session.cycles[key]
            if column==1:
                value,ok=W.QInputDialog.getItem(self,"扫描段方向","人工方向标签",["升电位","降电位","未知"],editable=False)
                if not ok:return
                self.capture_edit()
                fresh=self.session.revise_segment(key,row,direction={"升电位":1,"降电位":-1,"未知":0}[value])
            elif column==5:
                value,ok=W.QInputDialog.getInt(self,"调整共享边界","原始文件行号",c.source_rows[c.segments[row].end_index],
                                              c.source_rows[0],c.source_rows[-1])
                if not ok:return
                self.capture_edit()
                fresh=self.session.revise_segment(key,row,end_row=value)
            else:return
            ids=[i for i in self.checked_ids() if i!=key]+[fresh.id]
            self.rebuild_tree(ids)
        except ValueError as error:self.error(error)

    def choose_color(self):
        c=self.current_cycle()
        if c:
            color=W.QColorDialog.getColor(G.QColor(self.colors.get(c.sample,"#197d89")),self)
            if color.isValid():
                self.colors[c.sample]=color.name()
                self.explicit_colors[c.sample]=color.name()
                self.session.history.append(dict(operation="sample-color",sample=c.sample,color=color.name()))
                self.plot_selected()

    def exclude_cycles(self):
        ids=self.checked_ids()
        reason,ok=W.QInputDialog.getText(self,"排除圈","请填写原因（保留原始数据）")
        if ok:
            try:
                self.session.exclude(ids,reason)
                self.rebuild_tree()
            except ValueError as error:self.error(error)

    def restore_cycles(self):
        row=self.tree.currentItem()
        key=row.data(0,C.Qt.ItemDataRole.UserRole) if row else None
        if key in self.session.exclusions:
            del self.session.exclusions[key]
            self.session.history.append(dict(operation="restore-cycle",id=key))
            self.rebuild_tree(self.checked_ids()+[key])

    def error(self,error):
        self.statusBar().showMessage(str(error))
        self.output.setPlainText(str(error))
        self.bottom.setCurrentIndex(1)

    def record(self,operation,result):
        result=dict(result)
        if result.get('peaks'):
            result.setdefault('sample',result['peaks'][0]['sample']);result.setdefault('peak',result['peaks'][0]['peak'])
        self.result_card.update_result(result)
        if result.get("cycle_id") in self.session.cycles:
            result.update({k:v for k,v in object_metadata(self.session.cycles[result["cycle_id"]]).items() if k not in ("sample","rate","direction")})
        item=dict(operation=operation,**result)
        if operation=="apparent-tafel":
            self.tafel_cache[(item["cycle_id"],item["peak"],item["direction"])]=item.copy()
        for i,old in reversed(list(enumerate(self.analyses))):
            if (old["operation"],old.get('sample'),old.get("cycle_id"),old.get("peak"),old.get("direction")) == (operation,item.get('sample'),item.get("cycle_id"),item.get("peak"),item.get("direction")):
                self.analyses.pop(i)
                self.summary.removeRow(i)
        self.analyses.append(item)
        self.session.history.append(dict(operation=operation,result=item))
        lines=[operation]
        if result.get("sample"):
            lines.append(f"样品  {result['sample']}   峰  {result.get('peak','')}")
        for key,label in (("apparent_tafel_mV_dec","Apparent Tafel slope (mV/dec)"),
                          ("b","b 值"),("apparent_D_cm2_s","Apparent D (cm²/s)"),
                          ("r2","R²"),("n","拟合点数"),("slope","拟合斜率"),
                          ("intercept","截距"),("stderr","斜率标准误差"),
                          ("slope_ci95","斜率 95% 置信区间"),("potential_range","电位区间 (V)"),
                          ("formula","公式")):
            if key in result:
                value=result[key]
                text=f"{value:.8g}" if isinstance(value,float) else str(value)
                lines.append(f"{label}  {text}")
        if operation=="cycle-stability":
            lines.extend(f"{r['previous'][:8]} → {r['current'][:8]}  " +
                         ("超出阈值，待用户确认" if any(b["flagged"] for b in r["branches"]) else "阈值内")
                         for r in result["comparisons"])
        if operation=="cycle-average":
            lines.append(f"参与平均 {len(result['cycles'])} 圈，每支路 {result['points_per_branch']} 个网格点")
        self.output.setPlainText("\n".join(lines))
        self.bottom.setCurrentWidget(self.summary)
        self.result_details.setRowCount(len(result))
        for i,(key,value) in enumerate(result.items()):
            for j,text in enumerate((key,str(value) if not isinstance(value,list) or len(value)<10 else f"{len(value)} 个值；完整点表随导出保存")):
                self.result_details.setItem(i,j,W.QTableWidgetItem(text))
        row=self.summary.rowCount()
        self.summary.insertRow(row)
        values=[operation,result.get("sample",result.get("peaks",[{}])[0].get("sample","") if result.get("peaks") else ""),
                result.get("peak",result.get("peaks",[{}])[0].get("peak","") if result.get("peaks") else ""),
                result.get("apparent_tafel_mV_dec",result.get("b",result.get("apparent_D_cm2_s",""))),
                result.get("r2",""),result.get("n",""),result.get("potential_range",result.get("x","")),result.get("object_name","")+" · "+result.get("object_type","")]
        values=[values[i] for i in (7,3,4,5,0,1,2,6)]
        values[0]=result.get("object_name",result.get('peak',''))
        for col,value in enumerate(values):
            display=(f'{len(value)} 个拟合点' if isinstance(value,list) and len(value)>2 else f"{value:.6g}" if isinstance(value,float) else str(value))
            cell=W.QTableWidgetItem(display)
            cell.setToolTip(str(value)+"\n"+result.get("object_type",""))
            self.summary.setItem(row,col,cell)
        if "fitted" in result:
            self.fit_plot.show()
            height=self.center_split.height()
            self.center_split.setSizes([int(height*.60),int(height*.24),int(height*.16)])
            self.fit_plot.clear()
            self.fit_plot.plot(result["x"],result["y"],pen=None,symbol="o",symbolSize=5)
            order=np.argsort(result["x"])
            self.fit_plot.plot(np.array(result["x"])[order],np.array(result["fitted"])[order],pen="#197d89")
            self.fit_plot.setLabel("bottom",result.get("x_label","x"))
            self.fit_plot.setLabel("left",result.get("y_label","y"))

    def set_region(self):
        try:
            low,high=float(self.low.text()),float(self.high.text())
            if not np.isfinite([low,high]).all() or low>=high:raise ValueError('拟合区间必须为有限数值，且下限小于上限。')
            self.region.setRegion([low,high])
        except ValueError as error:self.invalidate_results();self.error(error)

    def region_changed(self):
        self.invalidate_results()
        low,high=self.region.getRegion()
        self.low.setText(f"{low:.8g}")
        self.high.setText(f"{high:.8g}")
        if self.checked_ids():
            self.timer.start()

    def live_tafel(self):
        if self.tabs.currentIndex()==0:
            self.fit_tafel()

    def fit_tafel(self):
        try:
            for marker in self.tafel_markers:
                self.plot.removeItem(marker)
            self.tafel_markers.clear()
            excluded=[int(v.strip()) for v in self.excluded.text().split(",") if v.strip()]
            for c in self.selected_cycles():
                result=tafel(c,1 if self.tafel_dir.currentIndex()==0 else -1,
                              float(self.low.text()),float(self.high.text()),peak_name=self.tafel_name.text(),
                              baseline=float(self.baseline.text()),excluded=excluded,reason=self.reason.text())
                result.update(x_label=f"log10 |I| ({c.current_unit})",y_label="Potential (V)")
                result["peak_type"]=self.tafel_polarity.currentText()
                chosen=np.asarray(result["selected_indexes"],dtype=int)
                marker=self.plot.plot(np.asarray(c.potential)[chosen],np.asarray(c.current)[chosen],
                                      pen=None,symbol="o",symbolSize=5,symbolBrush="#cf8c3c")
                self.tafel_markers.append(marker)
                self.record("apparent-tafel",result)
        except ValueError as error:self.error(error)

    def peak_spec(self):
        return PeakSpec(self.peak_name.text().strip(),1 if self.peak_direction.currentIndex()==0 else -1,
                        float(self.peak_low.text()),float(self.peak_high.text()),
                        1 if self.polarity.currentIndex()==0 else -1,self.baseline_peak.isChecked())

    def store_peak(self,peak):
        self.invalidate_results()
        self.peaks=[p for p in self.peaks if (p["cycle_id"],p["peak"])!=(peak["cycle_id"],peak["peak"])]
        self.peaks.append(peak)
        self.session.history.append(dict(operation="peak",result=peak.copy()))
        self.refresh_peaks()

    def find_peaks(self):
        try:
            spec=self.peak_spec()
            cycles=self.selected_cycles()
            peaks=track_peaks(cycles,spec,float(self.max_shift.text())) if self.track.isChecked() else [
                extract_peak(c,spec) for c in cycles]
            for peak in peaks:
                self.store_peak(peak)
        except ValueError as error:self.error(error)

    def refresh_peaks(self):
        blocker=C.QSignalBlocker(self.peak_table)
        self.peak_table.setRowCount(len(self.peaks))
        for row,p in enumerate(self.peaks):
            values=["",f"{p['sample']} / {p['peak']}",f"{p['rate']*1000:g}",p.get("object_name",str(p["cycle"])),
                    f"{p['ep']:.8g}",f"{p['ip']:.8g}",p["current_unit"]]
            for col,value in enumerate(values):
                item=W.QTableWidgetItem(value)
                if col==0:
                    key=(p["cycle_id"],p["peak"])
                    item.setData(C.Qt.ItemDataRole.UserRole,key)
                    item.setCheckState(C.Qt.CheckState.Checked if self.peak_inclusions.get(key,True)
                                       else C.Qt.CheckState.Unchecked)
                self.peak_table.setItem(row,col,item)
        del blocker
        self.plot_selected()
        for p in self.peaks:
            if p["cycle_id"] in self.checked_ids():
                self.plot.plot([p["ep"]],[p["raw_ip"]],pen=None,symbol="o",symbolSize=9,symbolBrush="#d39b3d")
        if any(p["endpoint_warning"] for p in self.peaks):
            self.statusBar().showMessage("部分窗口未找到内部极值，候选点位于边缘，请调整窗口或手动标峰。")
        if self.kinetics_last:self.kinetics_timer.start()

    def peak_use_changed(self,item):
        if item.column()==0:
            self.peak_inclusions[tuple(item.data(C.Qt.ItemDataRole.UserRole))]=item.checkState()==C.Qt.CheckState.Checked
            self.invalidate_results()
            if self.kinetics_last:self.kinetics_timer.start()

    def click_peak(self,event):
        if not self.manual.isChecked() or not self.plot.sceneBoundingRect().contains(event.scenePos()):
            return
        try:
            c=self.current_cycle()
            if c is None:raise ValueError("先在左侧选中目标圈的一行。")
            spec=self.peak_spec()
            idx=branch(c,spec.direction)
            e=np.asarray(c.potential)
            idx=idx[(e[idx]>=spec.low)&(e[idx]<=spec.high)]
            if not len(idx):raise ValueError("手动窗口内没有点。")
            x=self.plot.plotItem.vb.mapSceneToView(event.scenePos()).x()
            chosen=int(idx[np.argmin(abs(e[idx]-x))])
            self.store_peak(extract_peak(c,spec,chosen))
            self.manual.setChecked(False)
        except ValueError as error:self.error(error)

    def correct_peak(self,row,col):
        if col not in (4,5):return
        p=self.peaks[row]
        field="ep" if col==4 else "ip"
        value,ok=W.QInputDialog.getDouble(self,"校正峰值",field,p[field],-1e12,1e12,9)
        if not ok:return
        reason,ok=W.QInputDialog.getText(self,"校正原因","原因")
        if not ok or not reason.strip():return
        before=p.copy()
        self.invalidate_results()
        p[field]=value
        if field=="ip":
            p["raw_ip"]=value+p["baseline"]
        p["manual"]=True
        self.session.history.append(dict(operation="correct-peak",before=before,after=p.copy(),reason=reason))
        self.refresh_peaks()

    def peak_groups(self):
        chosen,excluded=[],[]
        for row,p in enumerate(self.peaks):
            if p["cycle_id"] not in self.checked_ids():
                continue
            if self.peak_table.item(row,0).checkState()==C.Qt.CheckState.Checked and p["cycle_id"] not in self.session.exclusions:
                chosen.append(p.copy())
            else:excluded.append(p.copy())
        if any(p["cycle_id"] not in self.session.exclusions for p in excluded) and not self.point_reason.text().strip():
            raise ValueError("请填写扫速点排除原因。")
        if not chosen:raise ValueError("请先提取峰并勾选参与拟合的点。")
        self.session.history.append(dict(operation="fit-selection",included=chosen,excluded=excluded,
                                         reason=self.point_reason.text(),
                                         cycle_exclusion_reasons=self.session.exclusions.copy()))
        groups={}
        for p in chosen:groups.setdefault((p["sample"],p["peak"]),[]).append(p)
        return groups.values()

    def fit_b(self):
        try:
            self.kinetics_last='b'
            results=[b_value(peaks) for peaks in self.peak_groups()]
            for result in results:
                result.update(x_label="log10 v (V/s)",y_label="log10 |Ip|")
                self.record("b-value",result)
        except ValueError as error:self.invalidate_results();self.error(error)

    def fit_diffusion(self):
        try:
            self.kinetics_last='diffusion'
            for peaks in self.peak_groups():
                result=diffusion(peaks,n=float(self.n.text()),area=float(self.area.text()),
                    concentration=float(self.concentration.text()),temperature=float(self.temperature.text()),
                    area_unit=self.area_unit.currentText(),concentration_unit=self.concentration_unit.currentText(),
                    model_confirmed=self.confirm_model.isChecked(),
                    mass_g=float(self.mass.text()) if self.mass.text().strip() else None)
                result.update(x_label="sqrt(v) (V/s)^0.5",y_label="|Ip| (A)")
                self.record("apparent-diffusion",result)
        except ValueError as error:self.invalidate_results();self.error(error)

    def schedule_kinetics(self,*_):
        if self.kinetics_last and not self.job:self.kinetics_timer.start()

    def recalculate_kinetics(self):
        if self.job or not self.peaks:return
        if self.kinetics_last=='b':self.fit_b()
        elif self.kinetics_last=='diffusion':self.fit_diffusion()

    def compare_cycles(self):
        try:
            groups={}
            for c in self.selected_cycles():groups.setdefault((c.sample,c.rate),[]).append(c)
            result=[]
            for cycles in groups.values():
                result.extend(stability(sorted(cycles,key=lambda c:c.number),
                    relative_threshold=float(self.relative.text()),potential_threshold=float(self.shift.text())))
            for item in result:
                self.flags.pop(item["current"],None)
                if any(branch["flagged"] for branch in item["branches"]):
                    self.flags[item["current"]]="稳定性阈值超出，仅提示"
            self.rebuild_tree()
            self.record("cycle-stability",dict(comparisons=result,relative_threshold=float(self.relative.text()),
                                               potential_threshold_V=float(self.shift.text())))
        except ValueError as error:self.error(error)

    def average(self):
        try:
            cycles=self.selected_cycles()
            result=average_cycles(cycles,int(self.grid.text()))
            self.plot.plot(result["potential"],result["current"],pen=pg.mkPen("#d17835",width=2.5),name="Selected cycle mean")
            self.record("cycle-average",result)
        except ValueError as error:self.error(error)

    def open_mapping(self):
        if self.job:return
        try:
            from .cv_mapping_ui import CVMappingDialog
            CVMappingDialog(self.selected_cycles(),self).exec()
        except (ImportError, ValueError) as error:self.error(error)

    def export_selection(self):
        if self.job:return
        try:
            ids=[c.id for c in self.selected_cycles()]
            dialog=W.QDialog(self,windowTitle="CV 数据与 Origin 工程导出")
            form=export_form(dialog)
            templates=W.QComboBox()
            templates.addItem("选择 Origin 模板",None)
            templates.addItem("Origin 内置 CV 线图","builtin-cv")
            for t in self.library.list():templates.addItem(f"{t.name} · {t.category}",t.id)
            templates.setCurrentIndex(max(1,templates.findData(self.library.default("CV"))))
            form.addRow("Origin 模板",templates)
            rescale=W.QCheckBox("按数据重算坐标范围")
            rescale.setChecked(templates.currentData()=='builtin-cv')
            templates.currentIndexChanged.connect(lambda *_:rescale.setChecked(templates.currentData()=='builtin-cv'))
            form.addRow(rescale)
            mode=W.QComboBox();mode.addItems(["仅绘图","数据和绘图","完整工程"])
            mode.setCurrentIndex(2)
            mode.setEnabled(False)
            form.addRow("OPJU 范围",mode)
            folder_name=W.QLineEdit("CV-"+uuid4().hex[:10])
            form.addRow("结果目录名",folder_name)
            filenames=[W.QLineEdit(n) for n in ("CV_Analysis.opju","Raw_Data.xlsx","Tafel_Fitting.xlsx")]
            for label,field in zip(("工程文件","原始数据","Tafel结果"),filenames):
                form.addRow(label,field)
            width=W.QSpinBox();width.setRange(320,10000);width.setValue(1800)
            form.addRow("内部预览宽度",width)
            dpi=W.QComboBox();dpi.addItems(["300","600","1200"])
            form.addRow("DPI",dpi)
            form.addRow(W.QLabel("默认仅输出 OPJU、Raw_Data.xlsx 和 Tafel_Fitting.xlsx。\n临时绘图文件自动清理。当前勾选圈依次绑定第 1 图层。"))
            commit=button("选择位置并导出",dialog.accept)
            form.addRow(commit)
            if not dialog.exec():return
            folder=W.QFileDialog.getExistingDirectory(self,"CV 输出父目录")
            if not folder:return
            analysis=list(self.analyses)
            if self.peaks:
                analysis.append(dict(operation="peak-table",peaks=self.peaks))
            # Snapshot the session so subsequent UI changes cannot affect an in-flight export.
            from copy import deepcopy
            snapshot=deepcopy(self.session)
            if Path(folder_name.text()).name!=folder_name.text() or folder_name.text() in ("",".",".."):
                raise ValueError("结果目录名无效。")
            from .export_control import ExportControl
            self.export_control=ExportControl(self.export_stage.emit)
            self.export_progress=W.QProgressDialog("正在准备导出","取消",0,0,self)
            self.export_progress.setWindowTitle("Origin 导出")
            self.export_progress.setMinimumDuration(0)
            self.export_progress.setAutoClose(False)
            self.export_progress.canceled.connect(self.export_control.cancelled.set)
            self.export_stage.connect(self.export_progress.setLabelText)
            self.export_progress.show()
            self.job=self.queue.submit(export_cv,snapshot,ids,analysis,Path(folder)/folder_name.text(),
                library=self.library,template=templates.currentData(),origin=bool(templates.currentData()),
                mode=("plot","data","full")[mode.currentIndex()],width=width.value(),dpi=int(dpi.currentText()),
                colors=self.explicit_colors.copy(),rescale=rescale.isChecked(),filenames=tuple(f.text() for f in filenames),control=self.export_control)
            self.centralWidget().setEnabled(False)
            self.findChild(W.QToolBar).setEnabled(False)
            self.statusBar().showMessage("CV 导出中…")
            self.job.add_done_callback(self.completed.emit)
        except ValueError as error:self.error(error)

    def finish(self,future):
        self.job=None
        if hasattr(self,"export_progress"):
            self.export_progress.close();self.export_progress.deleteLater()
        self.centralWidget().setEnabled(True)
        self.findChild(W.QToolBar).setEnabled(True)
        try:
            path=future.result()
            self.history.appendPlainText(str(path))
            if (path/"xrd.png").exists():
                self.bottom.setCurrentWidget(self.actual)
                self.actual.setPixmap(G.QPixmap(str(path/"xrd.png")))
            self.statusBar().showMessage(f"导出完成 · {path}")
        except Exception as error:self.error(error)

    def closeEvent(self,event):
        if self.job:
            self.statusBar().showMessage("请等待导出完成后关闭。")
            event.ignore()
            return
        self.timer.stop()
        self.kinetics_timer.stop()
        self.queue.shutdown(wait=False)
        self.closed=True
        super().closeEvent(event)

    def showEvent(self,event):
        if self.closed:
            self.queue=ThreadPoolExecutor(max_workers=1)
            self.closed=False
        super().showEvent(event)
