"""Shared, functional cycling/rate workspace using the battery API and common Origin bridge."""
from pathlib import Path
from uuid import uuid4
from concurrent.futures import CancelledError, ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace
from math import isfinite
import json
import pandas as pd
import pyqtgraph as pg
from PySide6 import QtCore as C,QtWidgets as W
from .battery_data import BatteryMapping,BatteryData,read_battery_tables
from .battery_trace_ui import CycleInspector
from .battery_analysis import cycling_view,cycling_statistics,current_to_rate,rate_stages,rate_statistics,recovery_percent
from .battery_export import export_battery
from .battery_presets import BatteryPresets,BatteryWorkflows,read_figure_settings
from .neware_adapter import infer,unit
from sqlite3 import Error as DatabaseError
from .battery_plot import battery_plot_plan
from .export_control import ExportControl
from .import_task import run_import_task
from .template_library import TemplateLibrary
from .workspace_view import LIGHT,button
from .analysis_widgets import ResultsDrawer,configure_splitter,polish_workspace,SectionedForm


class BatteryImportDialog(W.QDialog):
    def __init__(self,raw,name,parent=None):
        super().__init__(parent);self.raw=raw;self.setWindowTitle('电池数据映射 · '+name)
        self.resize(680,780);layout=W.QVBoxLayout(self);scroll=W.QScrollArea();scroll.setWidgetResizable(True)
        page=W.QWidget();form=W.QFormLayout(page);scroll.setWidget(page);layout.addWidget(scroll)
        instrument=raw.metadata.get('instrument',{})
        self.sample=W.QLineEdit(str(instrument.get('remarks') or name));self.cell=W.QLineEdit(str(instrument.get('channel') or 'Cell 1'))
        form.addRow('样品显示名',self.sample);form.addRow('电池编号',self.cell)
        self.file_mass=W.QLineEdit(str(instrument.get('active_mass_mg') or ''))
        form.addRow(f"活性质量 mg（原文件：{instrument.get('active_mass_mg','未提供')}）",self.file_mass)
        self.nominal=W.QLineEdit(str(instrument.get('nominal_mAh') or ''))
        form.addRow(f"标称容量 mAh（原文件：{instrument.get('nominal_mAh','未提供')}）",self.nominal)
        self.fields={}
        titles={'cycle':'原始循环编号','charge':'充电容量','discharge':'放电容量','status':'工步状态',
                'step':'工步标识','current':'电流','rate':'倍率 C','efficiency':'库仑效率 %',
                'sample_column':'样品名称列','cell_column':'电池编号列'}
        detected=infer(raw.frame.columns)
        if raw.source.importer=='neware-nda' and 'Step' in raw.frame:
            detected['step']='Step'
        for key in titles:
            box=W.QComboBox();box.addItem('无 / 手动指定',None)
            for col in raw.frame:box.addItem(str(col),col)
            if detected.get(key):box.setCurrentIndex(box.findData(detected[key]))
            self.fields[key]=box;form.addRow(titles[key],box)
        self.mode=W.QComboBox();self.mode.addItems(['循环统计','原始/工步记录'])
        self.mode.setCurrentIndex(int(raw.metadata.get('layer') in ('records','steps') or bool(detected.get('status'))))
        self.aggregation=W.QComboBox()
        self.rule=W.QComboBox()
        for label,value in [('保留仪器原始圈号','instrument'),('充电开始新圈','charge_first'),('放电开始新圈','discharge_first')]:self.rule.addItem(label,value)
        form.addRow('循环统计方式',self.rule)
        for text,value in [('记录模式必须确认容量计数协议',None),('圈内累计容量取最大值','cycle_max'),('独立工步容量相加','step_sum')]:self.aggregation.addItem(text,value)
        self.ce=W.QComboBox()
        for text,value in [('仅使用已有 CE，不自动推算',None),('放电容量 / 充电容量','discharge/charge'),('充电容量 / 放电容量','charge/discharge')]:self.ce.addItem(text,value)
        self.unit=W.QComboBox();self.unit.addItems(['mAh','Ah','mAh/g','Ah/g'])
        self.current_unit=W.QComboBox();self.current_unit.addItems(['mA','A','uA','mA/g','A/g'])
        capacities=[unit(detected[k],True) for k in ('charge','discharge') if detected.get(k)]
        current_unit=unit(detected.get('current',''),False)
        self.auto_ready=bool(detected.get('cycle') and capacities and all(capacities) and len(set(capacities))==1
                             and (not detected.get('current') or current_unit)
                             and (not detected.get('efficiency') or '%' in str(detected['efficiency'])))
        if capacities and capacities[0]:self.unit.setCurrentText(capacities[0])
        if current_unit:self.current_unit.setCurrentText(current_unit)
        if self.mode.currentIndex():
            protocol=raw.metadata.get('aggregation')
            self.aggregation.setCurrentIndex(max(0,self.aggregation.findData(protocol)))
            self.auto_ready &= bool(protocol)
        self.mapping_note=W.QLabel(f'已读取 {len(raw.frame):,} 行 · 表头识别结果可修改。')
        if raw.warnings:
            note=W.QLabel('\n'.join(raw.warnings));note.setWordWrap(True);form.insertRow(0,note)
        form.insertRow(0,self.mapping_note)
        for title,widget in [('数据模式',self.mode),('容量计数协议',self.aggregation),('CE 口径',self.ce),('容量单位',self.unit),('电流单位',self.current_unit)]:form.addRow(title,widget)
        self.presets = BatteryPresets()
        self.applied_preset = None
        self.preset = W.QComboBox()
        self.preset.addItem("选择已存模板", None)
        try:
            self.preset.addItems(self.presets.names())
        except (OSError, DatabaseError) as error:
            self.preset.setToolTip(str(error))
        actions = W.QHBoxLayout()
        actions.addWidget(self.preset, 1)
        for title, action in (("应用", self.apply_selected_preset), ("另存模板", self.save_preset), ("删除", self.remove_preset)):
            control = W.QPushButton(title)
            control.clicked.connect(action)
            actions.addWidget(control)
        form.insertRow(0, "列映射模板", actions)
        preview=W.QPlainTextEdit(readOnly=True);preview.setPlainText(raw.frame.head(8).to_string(index=False));preview.setMaximumHeight(150);form.addRow(preview)
        buttons=W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok|W.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept);buttons.rejected.connect(self.reject);layout.addWidget(buttons)

    def preset_settings(self):
        data, options = self.parameters()
        if options["mode"] == "records":
            if not data.mapping.status or not options["aggregation"]:
                raise ValueError("记录模式需要映射状态列并确认容量计数协议。")
            if options["aggregation"] == "step_sum" and not data.mapping.step:
                raise ValueError("按工步累计须指定工步列。")
        return dict(columns={name: box.currentData() for name, box in self.fields.items()},
                    capacity_unit=data.mapping.capacity_unit, current_unit=data.mapping.current_unit,
                    **options)

    def save_preset(self):
        name, ok = W.QInputDialog.getText(self, "保存列映射模板", "模板名称")
        if not ok:
            return
        try:
            name = name.strip()
            self.presets.save(name, self.preset_settings())
            self.preset.addItem(name)
            self.preset.setCurrentIndex(self.preset.count()-1)
        except (OSError, ValueError, DatabaseError) as error:
            W.QMessageBox.warning(self, "无法保存模板", str(error))

    def remove_preset(self):
        index = self.preset.currentIndex()
        if index <= 0:
            return
        name = self.preset.currentText()
        if W.QMessageBox.question(self, "删除列映射模板", f"从模板库删除「{name}」？",
                                  W.QMessageBox.Yes | W.QMessageBox.No,
                                  W.QMessageBox.No) != W.QMessageBox.Yes:
            return
        try:
            self.presets.remove(name)
            self.preset.removeItem(index)
            self.preset.setCurrentIndex(0)
        except (OSError, DatabaseError) as error:
            W.QMessageBox.warning(self, "无法删除模板", str(error))

    def apply_selected_preset(self):
        if self.preset.currentIndex() <= 0:
            return
        try:
            self.apply_preset(self.preset.currentText())
        except (OSError, ValueError, DatabaseError) as error:
            W.QMessageBox.warning(self, "无法应用模板", str(error))

    def apply_preset(self, name):
        settings = self.presets.read(name)
        self.apply_settings(settings,name)

    def apply_settings(self,settings,name):
        controls = []
        for field, box in self.fields.items():
            column = settings["columns"][field]
            matches = [i for i in range(box.count()) if box.itemData(i) == column]
            if len(matches) != 1:
                raise ValueError(f"模板列「{column}」缺失或不唯一，请核对当前文件。")
            controls.append((box, matches[0]))
        controls.extend(((self.unit, self.unit.findText(settings["capacity_unit"])),
                         (self.current_unit, self.current_unit.findText(settings["current_unit"])),
                         (self.mode, ["summary", "records"].index(settings["mode"])),
                         (self.rule,self.rule.findData(settings.get('cycle_rule','instrument'))),
                         (self.aggregation, self.aggregation.findData(settings["aggregation"])),
                         (self.ce, self.ce.findData(settings["ce_ratio"]))))
        if any(index < 0 for _, index in controls):
            raise ValueError("模板中的单位或协议与当前工作区不兼容。")
        for box, index in controls:
            box.setCurrentIndex(index)
        self.applied_preset = name

    def parameters(self):
        if not self.sample.text().strip() or not self.cell.text().strip():raise ValueError('样品和电池编号必填。')
        if self.fields['cycle'].currentData() is None:raise ValueError('必须明确映射原始循环编号，不能用工步号代替。')
        mapping=BatteryMapping(**{key:box.currentData() for key,box in self.fields.items()},
                               capacity_unit=self.unit.currentText(),current_unit=self.current_unit.currentText())
        data=BatteryData(self.raw,mapping,self.sample.text().strip(),self.cell.text().strip())
        mass=float(self.file_mass.text()) if self.file_mass.text().strip() else None
        if mass is not None and (not isfinite(mass) or mass<=0):raise ValueError('活性质量必须为正且有限。')
        data.mass_mg=mass
        nominal=float(self.nominal.text()) if self.nominal.text().strip() else None
        if nominal is not None and (not isfinite(nominal) or nominal<=0):raise ValueError('标称容量须为正且有限的 mAh。')
        data.nominal_mAh=nominal
        data.history.append(dict(operation='column_mapping',detected=infer(self.raw.frame.columns),
                                 selected={k:v.currentData() for k,v in self.fields.items()},parser_warnings=list(self.raw.warnings),
                                 instrument={k:v for k,v in self.raw.metadata.get('instrument',{}).items() if not isinstance(v,dict)},mass_mg=mass,nominal_mAh=nominal,
                                 mass_source='instrument' if mass==self.raw.metadata.get('instrument',{}).get('active_mass_mg') else 'manual'))
        options=dict(mode='records' if self.mode.currentIndex() else 'summary',
                     aggregation=self.aggregation.currentData(),ce_ratio=self.ce.currentData())
        if self.rule.currentData()!='instrument':options['cycle_rule']=self.rule.currentData()
        if self.applied_preset:
            data.history.append(dict(operation="apply_import_preset", name=self.applied_preset))
        return data, options


class BatteryWindow(W.QMainWindow):
    finished=C.Signal(object)
    stage=C.Signal(str)
    def __init__(self,parent=None):
        super().__init__(parent);self.setWindowTitle('ElectroLab Studio · Battery Analysis Center')
        self.resize(1450,950);self.setStyleSheet(LIGHT);self.setAcceptDrops(True)
        self.datasets={};self.frames={};self.import_options={};self.results=None;self.views=[]
        self.trace_dialog=None
        self.queue=ThreadPoolExecutor(max_workers=1);self.job=None;self.closed=False;self.library=TemplateLibrary()
        self.finished.connect(self.finish)
        top=self.addToolBar('Battery');top.setMovable(False)
        for name,action in [('导入电池数据',self.import_files),('编辑映射',self.edit_mapping),('计算 / 刷新',self.calculate),('导出',self.export)]:top.addAction(name,action)
        top.addAction('移除选中数据',self.remove_selected)
        top.addAction('重置分析参数',self.reset_parameters)
        top.addAction('用新数据复作',self.repeat_figure)
        split=W.QSplitter();self.setCentralWidget(split)
        self.tree=W.QTreeWidget();self.tree.setHeaderLabels(['样品 → 电池 → 数据来源'])
        self.tree.itemDoubleClicked.connect(self.edit_source)
        self.tree.itemChanged.connect(self.selection_changed);split.addWidget(self.tree)
        middle=W.QSplitter(C.Qt.Orientation.Vertical)
        self.plot=pg.PlotWidget(background='w');self.plot.addLegend();self.plot.setLabel('bottom','Cycle number')
        self.ce_view=pg.ViewBox();self.plot.scene().addItem(self.ce_view)
        self.plot.getAxis('right').linkToView(self.ce_view);self.ce_view.setXLink(self.plot.plotItem.vb)
        self.plot.plotItem.vb.sigResized.connect(self.sync_ce)
        self.inset_plot=pg.PlotWidget(parent=self.plot,background='w');self.inset_plot.hide()
        self.inset_plot.setTitle('活化阶段 · 本地预览',size='8pt')
        middle.addWidget(self.plot)
        self.bottom=W.QTabWidget();self.result_table=W.QTableWidget();self.data_table=W.QTableWidget()
        self.data_table.cellDoubleClicked.connect(self.inspect_table_cycle)
        self.data_table.setToolTip('双击任意行查看该圈充放电记录')
        self.log=W.QPlainTextEdit(readOnly=True)
        self.bottom.addTab(self.result_table,'结果');self.bottom.addTab(self.data_table,'循环统计 / 标记');self.bottom.addTab(self.log,'日志 / 导出记录')
        self.plot_table=W.QTableWidget();self.bottom.addTab(self.plot_table,'绘图数据 / 重复电池统计')
        self.stage_table=W.QTableWidget(0,8)
        self.stage_table.setHorizontalHeaderLabels(['dataset_id','sample','cell','stage','rate','start_cycle','end_cycle','note'])
        self.stage_table.setColumnHidden(0,True)
        self.stage_table.itemChanged.connect(self.invalidate)
        self.bottom.addTab(self.stage_table,'倍率阶段（可编辑）')
        self.drawer=ResultsDrawer(self.bottom);middle.addWidget(self.drawer);middle.setSizes([650,220]);split.addWidget(middle)
        scroll=W.QScrollArea();scroll.setWidgetResizable(True);page=W.QWidget();form=W.QFormLayout(page)
        self.form=form
        form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapAllRows);scroll.setWidget(page);split.addWidget(scroll);split.setSizes([260,850,340])
        self.mode=W.QComboBox();self.mode.addItems(['长循环','倍率性能']);form.addRow('工作区',self.mode)
        self.capacity=W.QComboBox();self.capacity.addItem('放电容量','discharge');self.capacity.addItem('充电容量','charge');form.addRow('容量类型',self.capacity)
        self.plot_mode=W.QComboBox();form.addRow('绘图内容',self.plot_mode)
        self._remembered_mean=None
        self.plot_mode.currentIndexChanged.connect(self.forget_automatic_mean)
        self.plot_mode.activated.connect(self.forget_automatic_mean)
        self.plot_mode.currentIndexChanged.connect(self.invalidate)
        self.activation=W.QLineEdit();form.addRow('活化终止原始圈（可留空）',self.activation)
        self.reference=W.QLineEdit('1');form.addRow('保持率参考原始圈',self.reference)
        self.end=W.QLineEdit();form.addRow('终止原始圈（留空为各电池末圈）',self.end)
        self.exclude=W.QLineEdit();form.addRow('排除圈（逗号分隔，不删除原数据）',self.exclude)
        self.reason=W.QLineEdit();form.addRow('排除原因',self.reason)
        self.mass=W.QLineEdit();form.addRow('活性物质质量 mg（换算倍率时确认）',self.mass)
        self.specific_capacity=W.QCheckBox('确认质量并换算比容量')
        self.specific_capacity.setToolTip('使用当前统一输入的活性质量；不同质量的电池请分别选择处理。原始容量不变。')
        self.specific_capacity.toggled.connect(self.invalidate);form.addRow(self.specific_capacity)
        self.baseline=W.QLineEdit();form.addRow('1 C 基准 mA/g（不默认猜测）',self.baseline)
        self.last_n=W.QLineEdit();form.addRow('倍率统计末 N 圈（空为全阶段）',self.last_n)
        self.rate_tolerance=W.QLineEdit('0.05');form.addRow('倍率相对波动容差',self.rate_tolerance)
        self.rate_absolute=W.QLineEdit('0.005');form.addRow('倍率绝对波动容差 C',self.rate_absolute)
        self.rate_tolerance.textChanged.connect(self.invalidate);self.rate_absolute.textChanged.connect(self.invalidate)
        self.manual_stages=W.QCheckBox('使用下方人工倍率阶段表')
        form.addRow(self.manual_stages);self.manual_stages.toggled.connect(self.invalidate)
        self.stage_add_button=button('添加人工阶段',self.add_stage);form.addRow(self.stage_add_button)
        self.initial=W.QLineEdit('1');form.addRow('恢复率初始阶段编号',self.initial)
        self.recovery=W.QLineEdit();form.addRow('恢复阶段编号（可留空）',self.recovery)
        self.templates=W.QComboBox();self.templates.addItem('Origin 内置图（随绘图内容）','line')
        for t in self.library.list():self.templates.addItem(f'{t.name} · {t.category}',t.id)
        form.addRow('Origin 模板',self.templates)
        self.workflows=BatteryWorkflows()
        self.workflow=W.QComboBox();self.workflow.addItem('当前设置',None)
        for name in self.workflows.names():
            if not name.startswith('@'):self.workflow.addItem(name,name)
        self.workflow.activated.connect(lambda _:self.workflow_action('应用'))
        form.addRow('工作流预设',self.workflow)
        manage=W.QToolButton();manage.setText('管理工作流');manage.setPopupMode(W.QToolButton.InstantPopup)
        menu=W.QMenu(manage)
        for action in ('沿用上次','另存 / 复制','更新','设为默认','删除','导入','导出','恢复默认'):
            menu.addAction(action,lambda checked=False,a=action:self.workflow_action(a))
        manage.setMenu(menu);form.addRow(manage)
        self.rescale=W.QCheckBox('按数据重算 Origin 坐标范围');self.rescale.setChecked(True)
        self.templates.currentIndexChanged.connect(lambda *_:self.rescale.setChecked(self.templates.currentData()=='line'))
        form.addRow(self.rescale)
        self.dual_axis=W.QCheckBox('容量 + 库仑效率双 Y 轴')
        self.inset=W.QCheckBox('正式循环主图 + 活化数据原生 Inset')
        self.dual_axis.toggled.connect(self.invalidate);self.inset.toggled.connect(self.invalidate)
        form.addRow(self.dual_axis);form.addRow(self.inset)
        form.addRow(button('计算并绘图',self.calculate))
        hint=W.QLabel('本地预览与 Origin 模板效果独立。\n双轴需要 2 图层模板；Inset 使用第 2 图层，同时双轴时使用第 3 图层。模板决定图层尺寸与位置。');hint.setWordWrap(True);form.addRow(hint)
        for field in (self.activation,self.reference,self.end,self.exclude,self.reason,self.mass,self.baseline,self.last_n,self.initial,self.recovery):field.textChanged.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.invalidate);self.capacity.currentIndexChanged.connect(self.invalidate)
        self.mode.currentIndexChanged.connect(self.update_mode_fields);self.update_mode_fields()
        self.form=SectionedForm(scroll,form,[('绘图',set()),('高级设置',{self.activation,self.reference,self.end,self.exclude,self.reason,self.last_n,self.rate_tolerance,self.rate_absolute,self.manual_stages,self.stage_add_button,self.initial,self.recovery,self.dual_axis,self.inset,self.rescale,hint}),
            ('数据与单位',{self.mass,self.specific_capacity,self.baseline})])
        self.refresh_timer=C.QTimer(self);self.refresh_timer.setSingleShot(True)
        self.refresh_timer.timeout.connect(self.refresh_selection)
        self.update_mode_fields()
        configure_splitter(split)
        polish_workspace(self,'电池性能工作站')
        self.restore_workflow()
        self.mode.currentIndexChanged.connect(self.restore_workflow)

    workflow_text=('activation','reference','end','last_n','rate_tolerance','rate_absolute','initial','recovery')
    workflow_checks=('rescale','dual_axis','inset')
    workflow_choices=('capacity','plot_mode','templates')

    def settings_snapshot(self):
        settings={n:getattr(self,n).text() for n in self.workflow_text}
        settings.update({n:getattr(self,n).isChecked() for n in self.workflow_checks})
        settings.update({n:getattr(self,n).currentData() for n in self.workflow_choices})
        return dict(schema=1,task=self.mode.currentIndex(),options=settings,
                    mapping=getattr(self,'workflow_mapping',None))

    def apply_workflow(self,settings):
        if settings.get('schema')!=1 or settings.get('task')!=self.mode.currentIndex():raise ValueError('此预设与当前绘图任务不匹配。')
        options=settings['options']
        for name in self.workflow_choices:
            if name not in options:continue
            box=getattr(self,name)
            if box.findData(options[name])<0:raise ValueError(f'预设选项 {name} 不存在，请核对绘图任务或重新注册 Origin 模板。')
        self.forget_automatic_mean()
        for name in self.workflow_choices:
            if name in options:
                box=getattr(self,name);box.setCurrentIndex(box.findData(options[name]))
        for name in self.workflow_text:
            if name in options:getattr(self,name).setText(str(options[name]))
        for name in self.workflow_checks:
            if name in options:getattr(self,name).setChecked(options[name] is True)
        self.workflow_mapping=settings.get('mapping')
        self.invalidate()

    def forget_automatic_mean(self,*_):
        self._remembered_mean=None

    def restore_workflow(self,*_):
        self.forget_automatic_mean()
        self.workflow_mapping=None
        store=self.workflows;task=self.mode.currentIndex()
        default=store.optional(f'@default:{task}')
        settings=(store.optional(default) if default else None) or store.optional(f'@last:{task}')
        if settings:
            try:
                self.apply_workflow(settings)
                if not default and self.plot_mode.currentData() in ('replicate','stage_replicate'):
                    self._remembered_mean=self.plot_mode.currentData()
            except ValueError as error:self.statusBar().showMessage(str(error))

    def repeat_figure(self):
        path,_=W.QFileDialog.getOpenFileName(self,'选择历史导出的 Raw_Data.xlsx','','Excel (*.xlsx)')
        if not path:return
        child=None
        try:
            settings=read_figure_settings(path)
            if settings['task'] not in (0,1):raise ValueError('未知电池任务。')
            child=BatteryWindow(self)
            child.setAttribute(C.Qt.WidgetAttribute.WA_DeleteOnClose)
            child.mode.setCurrentIndex(settings['task'])
            child.reset_parameters()
            child.apply_workflow(settings)
            paths,_=W.QFileDialog.getOpenFileNames(self,'选择新一批电池数据','','Battery (*.nda *.ndax *.xlsx *.xls *.csv *.txt)')
            if not paths:
                child.close();return
            child.show();child.load(paths)
        except Exception as error:
            if child:child.close()
            W.QMessageBox.warning(self,'无法复作历史图形',str(error))

    def workflow_action(self,action):
        store=self.workflows;name=self.workflow.currentData();task=self.mode.currentIndex()
        try:
            if action=='恢复默认':
                self.reset_parameters();self.capacity.setCurrentIndex(0);self.templates.setCurrentIndex(0)
                self.rescale.setChecked(True);self.workflow_mapping=None;self.workflow.setCurrentIndex(0)
                store.put(f'@default:{task}',None);store.put(f'@last:{task}',self.settings_snapshot());return
            if action=='沿用上次':
                settings=store.optional(f'@last:{task}')
                if not settings:raise ValueError('此任务尚无成功记录。')
                self.apply_workflow(settings);return
            if action=='导入':
                path,_=W.QFileDialog.getOpenFileName(self,'导入工作流','','JSON (*.json)')
                if not path:return
                self.apply_workflow(json.loads(Path(path).read_text(encoding='utf-8-sig')))
                action='另存 / 复制'
            if action=='另存 / 复制':
                name,ok=W.QInputDialog.getText(self,'保存工作流','新预设名称')
                if not ok:return
                name=name.strip()
                if not name or name.startswith('@'):raise ValueError('请输入有效名称。')
                store.save(name,self.settings_snapshot());self.workflow.addItem(name,name);self.workflow.setCurrentText(name);return
            if not name:return
            if action=='应用':self.apply_workflow(store.read(name))
            elif action=='更新':store.put(name,self.settings_snapshot())
            elif action=='设为默认':
                self.apply_workflow(store.read(name));store.put(f'@default:{task}',name)
            elif action=='删除' and W.QMessageBox.question(self,'删除预设',name)==W.QMessageBox.Yes:
                store.remove(name);self.workflow.removeItem(self.workflow.currentIndex())
            elif action=='导出':
                path,_=W.QFileDialog.getSaveFileName(self,'导出工作流',name+'.json','JSON (*.json)')
                if path:Path(path).write_text(json.dumps(store.read(name),ensure_ascii=False,indent=2),encoding='utf-8')
        except (ValueError,KeyError,OSError,DatabaseError,TypeError) as error:W.QMessageBox.warning(self,'工作流预设',str(error))

    def update_mode_fields(self,*_):
        rate=bool(self.mode.currentIndex())
        previous=self.plot_mode.currentData()
        with C.QSignalBlocker(self.plot_mode):
            self.plot_mode.clear()
            choices=[('容量–原始圈号','capacity'),('容量保持率–原始圈号','retention'),('重复电池均值','replicate')]
            if rate:choices=[('容量–原始圈号','capacity'),('容量–原始圈号 · 标注倍率阶段','rate_labels'),('阶段统计容量 · 折线图','stage_mean'),('阶段统计容量 · 柱状图','stage_bar'),('阶段归一化容量保持率','stage_retention'),('重复电池阶段均值（按阶段序号对齐）','stage_replicate')]
            for title,value in choices:self.plot_mode.addItem(title,value)
            self.plot_mode.setCurrentIndex(max(0,self.plot_mode.findData(previous)))
        self.setWindowTitle('ElectroLab Studio · '+('Rate Capability Analysis Center' if rate else 'Cycling Analysis Center'))
        for field in (self.reference,self.end):self.form.setRowVisible(field,not rate)
        for field in (self.baseline,self.last_n,self.rate_tolerance,self.rate_absolute,self.manual_stages,self.stage_add_button,self.initial,self.recovery):self.form.setRowVisible(field,rate)
        self.bottom.setTabVisible(self.bottom.indexOf(self.stage_table),rate)

    def selection_changed(self,*_):
        # A one-off mass belongs only to the selection that received it.
        self.mass.clear()
        self.invalidate()

    def invalidate(self,*_):
        self.close_trace()
        self.calculated_ids=[]
        self.data_table.setRowCount(0)
        if hasattr(self,'manual_stages') and not self.manual_stages.isChecked():
            with C.QSignalBlocker(self.stage_table):
                self.stage_table.setRowCount(0)
        self.results=None;self.views=[];self.plot_plan=None;self.result_table.setRowCount(0);self.plot_table.setRowCount(0);self.plot.clear();self.ce_view.clear();self.inset_plot.clear();self.inset_plot.hide()
        self.statusBar().showMessage('数据或参数已改变，待重新计算')
        if hasattr(self,'refresh_timer'):self.refresh_timer.start(350)

    def refresh_selection(self):
        if not self.job and not self.closed and self.ids():self.calculate()

    def close_trace(self):
        if self.trace_dialog is not None:
            self.trace_dialog.close()
            self.trace_dialog.deleteLater()
            self.trace_dialog=None

    def inspect_table_cycle(self,row,column):
        item=self.data_table.item(row,0)
        if item is not None:
            self.show_cycle(*item.data(C.Qt.ItemDataRole.UserRole))

    def show_cycle(self,key,cycle):
        if key not in self.calculated_ids:return
        view=self.views[self.calculated_ids.index(key)]
        if not view.cycle.eq(cycle).any():return
        data=self.datasets[key]
        if not data.record_positions or data.raw.metadata.get('layer')=='steps':
            self.close_trace()
            self.statusBar().showMessage('当前只有循环或工步统计。请导入 NDA、NDAX 或含圈号、状态、容量和电压的逐点记录表。')
            return
        if self.trace_dialog is None or self.trace_dialog.data is not data:
            self.close_trace()
            self.trace_dialog=CycleInspector(self,data,view,cycle)
        else:
            self.trace_dialog.focus_cycle(cycle)
        self.trace_dialog.show()
        self.trace_dialog.raise_()

    def plot_cycles(self,plot,part,key,color,name=None):
        curve=plot.plot(part.cycle.to_numpy(),part[self.capacity.currentData()].to_numpy(),
                        pen=pg.mkPen(color,width=1.5),symbol='o',symbolSize=5,
                        symbolBrush=color,symbolPen=None,name=name,connect='finite')
        def clicked(item,points,event):
            if not len(points):return
            # Dense long-cycle plots can place several markers under one click.
            point=min(points,key=lambda p:(item.scatter.mapToScene(p.pos())-event.scenePos()).manhattanLength())
            self.show_cycle(key,int(point.pos().x()))
        curve.sigPointsClicked.connect(clicked)

    @staticmethod
    def fill(table,frame):
        labels={'sample':'样品','cell':'电池','reference_cycle':'参考圈','end_cycle':'终止圈',
                'reference_capacity':'参考容量','end_capacity':'终止容量','retention_percent':'保持率 %',
                'decay_percent_per_cycle':'衰减率 %/圈','capacity_change':'容量变化','max_capacity':'最大容量',
                'max_cycle':'最大容量圈','efficiency':'库仑效率 %','cycle':'原始圈号','phase':'测试阶段',
                'formal_cycle':'正式圈号','excluded':'是否排除','exclude_reason':'排除原因',
                'stage':'阶段','rate':'倍率 C','start_cycle':'起始圈','mean_capacity':'平均容量',
                'statistic':'选定统计容量','initial_statistic':'初始统计容量','recovery_statistic':'恢复统计容量','recovery_percent':'恢复率 %','note':'备注'}
        labels.update({'series':'曲线','x':'横坐标','y':'绘图值','std_capacity':'样本标准差','count':'有效电池/数据数',
            'total_count':'原始记录数','missing_count':'缺失数','cells':'参与电池','dataset_ids':'来源标识',
            'plot_mode':'绘图模式','alignment':'对齐方式','reference':'归一化参考','capacity_type':'容量类型'})
        table.setRowCount(len(frame));table.setColumnCount(len(frame.columns));table.setHorizontalHeaderLabels([labels.get(str(c),str(c)) for c in frame.columns])
        table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        for col,name in enumerate(frame.columns):table.setColumnHidden(col,str(name)=='dataset_id')
        for row,values in enumerate(frame.itertuples(index=False,name=None)):
            for col,value in enumerate(values):
                item=W.QTableWidgetItem(f'{value:.8g}' if isinstance(value,float) else str(value));item.setToolTip(str(value));table.setItem(row,col,item)

    def ids(self):
        it=W.QTreeWidgetItemIterator(self.tree);ids=[]
        while it.value():
            row=it.value();key=row.data(0,C.Qt.ItemDataRole.UserRole)
            if key and row.checkState(0)==C.Qt.CheckState.Checked:ids.append(key)
            it+=1
        return ids

    def add(self,data,frame,options):
        groups=list(frame.groupby(['sample','cell'],sort=False))
        if len(groups)>1:
            for (sample,cell),part in groups:
                group=replace(data,identifier=uuid4().hex,sample=str(sample),cell=str(cell),history=list(data.history))
                child=part.copy();child['dataset_id']=group.identifier
                self.add(group,child,{**options,'_group':(sample,cell)})
            return
        if groups:
            (sample,cell),_=groups[0];data.sample=str(sample);data.cell=str(cell)
            if data.mapping.sample_column or data.mapping.cell_column:options={**options,'_group':(sample,cell)}
        self.datasets[data.identifier]=data;self.frames[data.identifier]=frame;self.import_options[data.identifier]=options
        sample=W.QTreeWidgetItem(self.tree,[data.sample]);cell=W.QTreeWidgetItem(sample,[data.cell])
        leaf=W.QTreeWidgetItem(cell,[data.raw.source.path.name]);leaf.setData(0,C.Qt.ItemDataRole.UserRole,data.identifier)
        leaf.setCheckState(0,C.Qt.CheckState.Checked);leaf.setToolTip(0,str(data.raw.source.path));self.tree.expandAll()

    def prepare_sheet(self, dialog):
        data, options = dialog.parameters()
        frame = run_import_task(self, self.queue, "正在计算循环统计", data.cycles, **options)
        return data, frame, options

    def load(self,paths):
        if self.job:return
        for path in paths:
            try:
                start_line=1
                try:
                    tables = run_import_task(self,self.queue,f"正在读取 {Path(path).name}",read_battery_tables,path,for_plot=True)
                except ValueError as error:
                    if Path(path).suffix.lower() not in (".csv",".txt"):raise
                    start_line,ok=W.QInputDialog.getInt(self,"选择数据表头",f"{error}\n请输入表头所在原始行",1,1,2147483647)
                    if not ok:continue
                    tables=run_import_task(self,self.queue,"重新读取表头",read_battery_tables,path,start_line=start_line)
                summaries={n:r for n,r in tables.items() if r.metadata.get('layer')=='cycles' and
                           any(infer(r.frame.columns).get(k) for k in ('charge','discharge'))}
                if summaries:
                    self.log.appendPlainText('采用循环统计层：'+'、'.join(summaries))
                    tables=summaries
                elif all(r.metadata.get('layer') in ('steps','records') and not infer(r.frame.columns).get('cycle') for r in tables.values()):
                    counts='；'.join(f'{n} {len(r.frame)} 行' for n,r in tables.items())
                    raise ValueError(f'{counts}。缺少原始循环号。请在 BTSDA 勾选循环统计层或在记录层导出循环号。')
                prepared = []
                remembered=[]
                for name, raw in tables.items():
                    dialog = BatteryImportDialog(raw, f'{Path(path).stem} · {name}', self)
                    try:
                        schema=self.workflows.mapping_key(raw)
                        settings=self.workflows.optional(schema) or getattr(self,'workflow_mapping',None)
                        if settings:
                            try:
                                dialog.apply_settings(settings,'工作流列映射')
                                records=bool(dialog.mode.currentIndex())
                                # Matching headers establish the mapping, not the capacity-counter protocol.
                                same_source=settings.get('confirmed_source')==raw.source.sha256
                                protocol=raw.metadata.get('aggregation')
                                equivalent=((protocol=='cycle_max' or (protocol and settings.get('aggregation')==protocol))
                                            and settings.get('cycle_rule','instrument')=='instrument')
                                dialog.auto_ready=not records or same_source or equivalent
                                if not dialog.auto_ready:
                                    dialog.aggregation.setCurrentIndex(0)
                                    dialog.mapping_note.setText('列映射已恢复。请确认此文件的工步容量计数方式。')
                            except (ValueError,KeyError,TypeError):
                                dialog.mapping_note.setText('已存映射与当前表头不匹配，请检查自动识别结果。')
                        if (dialog.auto_ready and not raw.warnings) or dialog.exec():
                            prepared.append(self.prepare_sheet(dialog))
                            remembered.append((schema,dict(dialog.preset_settings(),confirmed_source=raw.source.sha256)))
                    finally:
                        dialog.deleteLater()
                for sheet in prepared:
                    self.add(*sheet)
                if prepared:
                    for schema,settings in remembered:self.workflows.put(schema,settings)
                    self.workflow_mapping=remembered[-1][1]
                    self.mass.clear()
                    if all('discharge' not in f and 'charge' in f for f in self.frames.values()):
                        self.capacity.setCurrentIndex(self.capacity.findData('charge'))
                    self.calculate()
            except CancelledError:
                self.statusBar().showMessage("已取消导入，当前文件未加入项目")
                break
            except Exception as error:self.log.appendPlainText(str(error));W.QMessageBox.warning(self,'电池数据导入',str(error))

    def import_files(self):
        paths,_=W.QFileDialog.getOpenFileNames(self,'电池数据','','Battery (*.nda *.ndax *.xlsx *.xls *.csv *.txt)')
        self.load(paths)

    def edit_mapping(self):
        ids=self.ids()
        if len(ids)!=1:
            self.statusBar().showMessage('双击左侧文件名，即可单独修改该电池的参数。')
            return
        self.edit_dataset(ids[0])

    def edit_source(self,item,column):
        key=item.data(0,C.Qt.ItemDataRole.UserRole)
        if key in self.datasets and not self.job:
            self.edit_dataset(key)

    def edit_dataset(self,key):
        dialog=BatteryImportDialog(self.datasets[key].raw,self.datasets[key].sample,self)
        old=self.datasets[key];dialog.cell.setText(old.cell);dialog.file_mass.setText(str(old.mass_mg or ''))
        dialog.sample.setText(old.sample)
        dialog.nominal.setText(str(old.nominal_mAh or ''))
        for name,box in dialog.fields.items():box.setCurrentIndex(max(0,box.findData(getattr(old.mapping,name))))
        dialog.unit.setCurrentText(old.mapping.capacity_unit);dialog.current_unit.setCurrentText(old.mapping.current_unit)
        previous=self.import_options[key]
        dialog.mode.setCurrentIndex(1 if previous['mode']=='records' else 0)
        dialog.rule.setCurrentIndex(dialog.rule.findData(previous.get('cycle_rule','instrument')))
        dialog.aggregation.setCurrentIndex(max(0,dialog.aggregation.findData(previous.get('aggregation'))))
        dialog.ce.setCurrentIndex(max(0,dialog.ce.findData(previous.get('ce_ratio'))))
        if dialog.exec():
            try:
                data,frame,options=self.prepare_sheet(dialog);data.identifier=key
                if '_group' in previous:
                    sample,cell=previous['_group'];frame=frame.loc[(frame['sample']==sample)&(frame.cell==cell)].copy()
                    if frame.empty:raise ValueError('新映射不再包含此电池，请重新导入并确认分组。')
                    options['_group']=(sample,cell)
                if frame.groupby(['sample','cell'],sort=False).ngroups>1:
                    raise ValueError('映射后包含多颗电池，请重新导入以分别管理。')
                frame['dataset_id']=key
                data.history=old.history+data.history
                self.datasets[key]=data;self.frames[key]=frame;self.import_options[key]=options
                it=W.QTreeWidgetItemIterator(self.tree)
                while it.value():
                    leaf=it.value()
                    if leaf.data(0,C.Qt.ItemDataRole.UserRole)==key:
                        leaf.parent().setText(0,data.cell);leaf.parent().parent().setText(0,data.sample)
                    it+=1
                self.calculate()
            except CancelledError:
                self.statusBar().showMessage("已取消重新计算，保留原映射")
            except ValueError as error:
                self.log.appendPlainText(str(error))
                self.statusBar().showMessage(str(error))
        dialog.deleteLater()

    def preview_sources(self,selected,exclusions):
        capacity=self.capacity.currentData()
        eligible=[]
        issues={}
        for key in selected:
            frame=self.frames[key]
            included=frame.loc[~frame.cycle.isin(exclusions)]
            if capacity not in included or not included[capacity].notna().any():
                issues[key]='缺少有效的所选容量'
            elif self.dual_axis.isChecked() and ('efficiency' not in included or not included.efficiency.notna().any()):
                issues[key]='请确认效率口径'
            elif (self.mode.currentIndex() and self.plot_mode.currentData()!='capacity'
                  and not self.last_n.text().strip() and not self.manual_stages.isChecked()
                  and included[capacity].isna().any()):
                issues[key]='阶段容量缺失，请核对统计区间'
            elif self.mode.currentIndex() and self.plot_mode.currentData()!='capacity' and not self.manual_stages.isChecked():
                if 'rate' in included:
                    if not included.rate.gt(0).all():issues[key]='请核对倍率'
                elif 'current' not in included or not included.current.abs().gt(0).all():
                    issues[key]='请核对放电电流'
                elif not self.baseline.text().strip() and not (
                        self.datasets[key].nominal_mAh and included.current_unit.iloc[0]=='mA'):
                    issues[key]='请确认倍率基准'
                elif self.baseline.text().strip() and included.current_unit.iloc[0]=='mA' and not (
                        self.datasets[key].mass_mg or self.mass.text().strip()):
                    issues[key]='请补充活性质量 mg'
            if key not in issues:
                eligible.append(key)
        specific=self.specific_capacity.isChecked() or any(
            self.datasets[key].mass_mg or self.frames[key].capacity_unit.iloc[0]=='mAh/g'
            for key in eligible)
        if specific:
            for key in eligible:
                if self.frames[key].capacity_unit.iloc[0]=='mAh/g':continue
                if not self.datasets[key].mass_mg and not (len(selected)==1 and self.mass.text().strip()):
                    issues[key]='请补充活性质量 mg'
        rules={'instrument':'仪器圈号','charge_first':'先充后放','discharge_first':'先放后充'}
        with C.QSignalBlocker(self.tree):
            for index in range(self.tree.topLevelItemCount()):
                cell=self.tree.topLevelItem(index).child(0)
                leaf=cell.child(0)
                key=leaf.data(0,C.Qt.ItemDataRole.UserRole)
                data=self.datasets[key]
                rule=rules[self.import_options[key].get('cycle_rule','instrument')]
                mass=f'{data.mass_mg:g} mg' if data.mass_mg else '质量未提供'
                if key in selected and len(selected)==1 and self.mass.text().strip():
                    mass=self.mass.text().strip()+' mg（手动）'
                cell.setText(0,f'{data.cell} · {len(self.frames[key])} 圈 · {rule}')
                status=issues.get(key,mass)
                leaf.setText(0,f'{status} · {data.raw.source.path.name}')
                leaf.setToolTip(0,f'{data.raw.source.path}\n{mass} · {rule}\n双击修改此电池的参数')
        return [key for key in eligible if key not in issues],issues

    def calculate(self):
        try:
            self.invalidate();self.refresh_timer.stop();ids=self.ids();notices=[]
            if not ids:raise ValueError('请勾选数据来源。')
            # A last-used mean is a convenience, not a request to average a
            # single cell. Restore it as soon as a replicate pair is available.
            single_preview=False
            if self._remembered_mean:
                pairs={(self.datasets[k].sample,self.datasets[k].cell) for k in ids}
                single_preview=len(pairs)==len({sample for sample,cell in pairs})
                with C.QSignalBlocker(self.plot_mode):
                    mode='capacity' if single_preview else self._remembered_mean
                    self.plot_mode.setCurrentIndex(self.plot_mode.findData(mode))
                if single_preview:
                    notices.append('上次使用重复电池均值，当前无同样品重复电池，先显示各电池容量')
            plot_mode=self.plot_mode.currentData()
            if plot_mode not in ('capacity','rate_labels') and (self.dual_axis.isChecked() or self.inset.isChecked()):
                raise ValueError('统计/保持率图请关闭双轴及活化 Inset。')
            exclusions={int(n):self.reason.text().strip() for n in self.exclude.text().split(',') if n.strip()}
            if len(ids)>1 and self.mass.text().strip():
                raise ValueError('请清空统一质量，双击左侧各文件分别填写质量。')
            ids,issues=self.preview_sources(ids,exclusions)
            if issues:
                notices.append(f'{len(issues)} 组待确认，双击左侧文件修正后可导出')
                if not ids:raise ValueError(notices[0]+' · '+next(iter(issues.values())))
            views=[];results=[];stage_frames=[];units=set()
            for key in ids:
                activation=int(self.activation.text()) if self.activation.text().strip() else None
                view=cycling_view(self.frames[key],activation_end=activation,exclude=exclusions)
                mass=self.datasets[key].mass_mg
                if self.mass.text().strip():
                    if len(ids)>1:raise ValueError('多电池比较请在各来源的「编辑映射」中分别确认质量。')
                    mass=float(self.mass.text())
                capacity=self.capacity.currentData()
                if capacity not in view or not view[capacity].notna().any():
                    raise ValueError(f'{self.datasets[key].sample}：{len(view)} 圈中没有有效的所选容量。请切换充/放电容量或编辑映射。')
                if (self.specific_capacity.isChecked() or self.datasets[key].mass_mg) and '/g' not in view.capacity_unit.iloc[0]:
                    if not mass or not isfinite(mass) or mass<=0:raise ValueError('比容量换算必须明确输入正且有限的活性质量 mg。')
                    for column in ('charge','discharge'):
                        if column in view:view[column]=view[column]/(mass/1000)
                    view['capacity_unit']='mAh/g'
                units.update(view.capacity_unit.unique())
                if len(units)>1:raise ValueError('容量与比容量单位不同，请先明确换算后比较。')
                if self.mode.currentIndex()==0:
                    try:result=pd.concat([cycling_statistics(part,int(self.reference.text()),
                        int(self.end.text()) if self.end.text().strip() else int(part.cycle.max()),
                        capacity=self.capacity.currentData(),exclude=exclusions,activation_end=activation)
                        for _,part in view.groupby(['sample','cell'],sort=False)],ignore_index=True)
                    except ValueError as error:
                        if plot_mode!='capacity':raise
                        notices.append('保持率未计算：'+str(error));result=pd.DataFrame()
                else:
                    view=view.loc[~view.excluded].copy()
                    nominal=self.datasets[key].nominal_mAh
                    from_nominal=nominal and 'current' in view and view.current_unit.iloc[0]=='mA' and not self.baseline.text().strip()
                    unknown=not from_nominal and not self.manual_stages.isChecked() and 'rate' not in view and (
                        'current' not in view or not self.baseline.text().strip() or
                        (not mass and '/g' not in str(view.current_unit.iloc[0])))
                    if plot_mode=='capacity' and not self.manual_stages.isChecked():
                        if 'rate' in view:
                            unknown=not view.rate.gt(0).all()
                        elif 'current' in view and not view.current.abs().gt(0).all():
                            unknown=True
                        if view[capacity].isna().any():
                            unknown=True
                            notices.append('存在缺失容量，保留曲线缺口，阶段统计待确认')
                    if unknown and plot_mode!='capacity':raise ValueError('倍率未确认，请补充倍率基准与所需质量，或选择容量–原始圈号。')
                    if 'rate' not in view and not unknown and not self.manual_stages.isChecked():
                        view['rate']=view.current.abs()/nominal if from_nominal else current_to_rate(view.current,str(view.current_unit.iloc[0]),
                            mass_mg=mass,
                            one_c_mA_g=float(self.baseline.text()) if self.baseline.text().strip() else None)
                    if unknown:
                        stages=pd.DataFrame();notices.append('倍率待确认，已显示原始圈号与容量。')
                    elif self.manual_stages.isChecked():
                        rows=[]
                        for r in range(self.stage_table.rowCount()):
                            values=[self.stage_table.item(r,c).text() if self.stage_table.item(r,c) else '' for c in range(8)]
                            if values[0]!=key:continue
                            row=dict(zip(['dataset_id','sample','cell','stage','rate','start_cycle','end_cycle','note'],values))
                            for name in ('stage','start_cycle','end_cycle'):row[name]=int(row[name])
                            row['rate']=float(row['rate']);rows.append(row)
                        if not rows:raise ValueError('该来源尚未填写人工倍率阶段。')
                        stages=pd.DataFrame(rows).drop(columns='dataset_id')
                    else:stages=rate_stages(view,relative_tolerance=float(self.rate_tolerance.text()),absolute_tolerance=float(self.rate_absolute.text()))
                    if not stages.empty:stage_frames.append(stages.assign(dataset_id=key))
                    result=pd.DataFrame() if unknown else rate_statistics(view,stages,capacity=self.capacity.currentData(),last_n=int(self.last_n.text()) if self.last_n.text().strip() else None)
                    if not unknown and self.recovery.text().strip():
                        recovered=recovery_percent(result,int(self.initial.text()),int(self.recovery.text()),
                            relative_tolerance=float(self.rate_tolerance.text()),absolute_tolerance=float(self.rate_absolute.text()))
                        result=result.merge(recovered,on=['sample','cell'],how='left')
                result['dataset_id']=key;result['capacity_unit']=str(view.capacity_unit.iloc[0]);results.append(result);views.append(view)
                self.datasets[key].history.append(dict(operation='battery-analysis',kind='Rate' if self.mode.currentIndex() else 'Cycling',
                    capacity=self.capacity.currentData(),plot_mode=plot_mode,activation_end=activation,reference=self.reference.text(),end=self.end.text(),
                    excluded=exclusions,mass_mg=mass,nominal_mAh=self.datasets[key].nominal_mAh,specific_capacity=view.capacity_unit.iloc[0]=='mAh/g',one_c_mA_g=self.baseline.text(),last_n=self.last_n.text(),
                    manual_stages=self.manual_stages.isChecked(),initial_stage=self.initial.text(),recovery_stage=self.recovery.text(),
                    rate_relative_tolerance=self.rate_tolerance.text(),rate_absolute_tolerance=self.rate_absolute.text(),
                    stages=stages.to_dict('records') if self.mode.currentIndex() else []))
                for (sample,cell),part in (view.loc[~view.excluded].groupby(['sample','cell'],sort=False) if plot_mode in ('capacity','rate_labels') else []):
                    color=['#197d89','#8563a1','#729553','#d1a340'][(len(views)-1)%4]
                    main=part.loc[part.phase!='activation'] if self.inset.isChecked() else part
                    self.plot_cycles(self.plot,main,key,color,f'{sample} · {cell}')
                    if self.inset.isChecked():
                        small=part.loc[part.phase=='activation']
                        if small.empty:raise ValueError('活化阶段为空，无法预览 Inset。')
                        self.inset_plot.show();self.plot_cycles(self.inset_plot,small,key,color)
                    if self.dual_axis.isChecked():
                        if 'efficiency' not in part:raise ValueError('缺少已确认口径的库仑效率。')
                        ce_line=pg.PlotCurveItem(main.cycle.to_numpy(),main.efficiency.to_numpy(),pen=pg.mkPen('#be6250',width=.7))
                        ce_line.setOpacity(.6);self.ce_view.addItem(ce_line)
                self.plot.setLabel('left',f'Capacity ({view.capacity_unit.iloc[0]})')
                self.plot.getAxis('left').enableAutoSIPrefix(False)
                self.plot.showAxis('right',self.dual_axis.isChecked());self.plot.setLabel('right','Coulombic efficiency (%)');self.sync_ce()
            self.results=pd.concat(results,ignore_index=True);self.views=views;self.calculated_ids=ids
            self.plot_plan=battery_plot_plan(views,self.results,mode=plot_mode,capacity=self.capacity.currentData(),
                reference=int(self.reference.text()),initial_stage=int(self.initial.text()),inset=self.inset.isChecked())
            for label in self.plot_plan.labels:
                item=pg.TextItem(label['text'],anchor=(.5,.5),color='#31575c')
                item.setPos(label['x'],label['y'])
                self.plot.addItem(item)
            if plot_mode not in ('capacity','rate_labels'):
                groups=self.plot_plan.table.groupby(['sample','cell'],sort=False)
                for i,(_,part) in enumerate(groups):
                    name=part.series.iloc[0]
                    color=['#197d89','#8563a1','#729553','#d1a340'][i%4]
                    if plot_mode=='stage_bar':
                        width=.8/groups.ngroups
                        centers=part.x.to_numpy()+(i-(groups.ngroups-1)/2)*width
                        bars=pg.BarGraphItem(x=centers,height=part.y.to_numpy(),width=width*.95,
                                             brush=color,pen=color,name=name)
                        self.plot.addItem(bars)
                        continue
                    self.plot.plot(part.x.to_numpy(),part.y.to_numpy(),pen=pg.mkPen(color,width=1.5),symbol='o',symbolSize=4,name=name)
            self.plot.setLabel('bottom',self.plot_plan.x_label);self.plot.setLabel('left',self.plot_plan.y_label)
            self.plot.showAxis('right',self.dual_axis.isChecked())
            self.fill(self.plot_table,self.plot_plan.table)
            if stage_frames and not self.manual_stages.isChecked():
                frame=pd.concat(stage_frames,ignore_index=True)[['dataset_id','sample','cell','stage','rate','start_cycle','end_cycle','note']]
                with C.QSignalBlocker(self.stage_table):self.fill(self.stage_table,frame)
            self.stage_table.setEditTriggers(W.QAbstractItemView.EditTrigger.DoubleClicked|W.QAbstractItemView.EditTrigger.EditKeyPressed)
            self.fill(self.result_table,self.results)
            visible=pd.concat(views).head(2000)
            self.fill(self.data_table,visible)
            for i,(key,cycle) in enumerate(zip(visible.dataset_id,visible.cycle)):
                self.data_table.item(i,0).setData(C.Qt.ItemDataRole.UserRole,(key,int(cycle)))
            if plot_mode in ('capacity','rate_labels') and any(self.datasets[k].record_positions for k in ids):
                notices.append('点击容量点或双击循环统计行查看单圈充放电')
            self.plot.enableAutoRange();self.plot.autoRange()
            if not issues and not single_preview:self.workflows.put(f'@last:{self.mode.currentIndex()}',self.settings_snapshot())
            self.statusBar().showMessage(f'已绘制 {len(self.plot_plan.table)} 个位置 · '+('；'.join(dict.fromkeys(notices)) or '计算完成'))
        except (ValueError,KeyError) as error:
            self.invalidate();self.refresh_timer.stop();self.log.appendPlainText(str(error));self.statusBar().showMessage(str(error))

    def add_stage(self):
        ids=self.ids()
        if len(ids)!=1:self.statusBar().showMessage('请仅勾选一个来源添加阶段');return
        self.manual_stages.setChecked(True)
        data=self.datasets[ids[0]];row=self.stage_table.rowCount();self.stage_table.insertRow(row)
        for col,value in enumerate([ids[0],data.sample,data.cell,row+1,'','','','人工设置']):
            self.stage_table.setItem(row,col,W.QTableWidgetItem(str(value)))
        self.manual_stages.setChecked(True);self.bottom.setCurrentWidget(self.stage_table)

    def remove_selected(self):
        if self.job:return
        ids=self.ids()
        if not ids:return
        names='\n'.join(f'{self.datasets[k].sample} · {self.datasets[k].cell} · {self.datasets[k].raw.source.path.name}' for k in ids)
        if W.QMessageBox.question(self,'移除项目数据','将清理这些数据的绘图与分析引用，保留原文件和历史导出：\n'+names)!=W.QMessageBox.StandardButton.Yes:return
        self.invalidate()
        for key in ids:
            self.datasets.pop(key);self.frames.pop(key);self.import_options.pop(key)
        with C.QSignalBlocker(self.stage_table):
            for row in reversed(range(self.stage_table.rowCount())):
                item=self.stage_table.item(row,0)
                if item and item.text() in ids:self.stage_table.removeRow(row)
        self.calculated_ids=[]
        with C.QSignalBlocker(self.tree):
            for row in reversed(range(self.tree.topLevelItemCount())):
                parent=self.tree.topLevelItem(row)
                leaf=parent.child(0).child(0)
                if leaf.data(0,C.Qt.ItemDataRole.UserRole) in ids:self.tree.takeTopLevelItem(row)
        self.data_table.setRowCount(0)

    def reset_parameters(self):
        if self.job:return
        self.forget_automatic_mean()
        defaults={'activation':'','reference':'1','end':'','exclude':'','reason':'','mass':'','baseline':'',
            'last_n':'','rate_tolerance':'0.05','rate_absolute':'0.005','initial':'1','recovery':''}
        before={name:getattr(self,name).text() for name in defaults}
        for data in self.datasets.values():data.history.append(dict(operation='reset-analysis-parameters',before=before,after=defaults))
        for name,value in defaults.items():getattr(self,name).setText(value)
        for widget in (self.specific_capacity,self.manual_stages,self.dual_axis,self.inset):widget.setChecked(False)
        self.plot_mode.setCurrentIndex(0);self.invalidate()

    def export(self):
        if self.job:return
        if self.results is None:self.statusBar().showMessage('请先计算有效结果');return
        if self.calculated_ids!=self.ids():
            self.statusBar().showMessage('部分勾选样品待确认，请先修正参数或取消勾选对应文件。')
            return
        if (self.dual_axis.isChecked() or self.inset.isChecked()) and self.templates.currentData()=='line':
            self.statusBar().showMessage('请先选择包含对应原生图层的 Origin 模板');return
        parent=W.QFileDialog.getExistingDirectory(self,'结果保存父目录')
        if not parent:return
        self.start_export(export_battery,deepcopy([self.datasets[k] for k in self.calculated_ids]),deepcopy(self.views),
            self.results.copy(),Path(parent)/('Battery-'+uuid4().hex[:8]),kind='Rate' if self.mode.currentIndex() else 'Cycling',
            template=self.templates.currentData(),library=self.library,capacity=self.capacity.currentData(),
            dual_axis=self.dual_axis.isChecked(),inset=self.inset.isChecked(),rescale=self.rescale.isChecked(),
            plot_mode=self.plot_mode.currentData(),reference=int(self.reference.text()),initial_stage=int(self.initial.text()),
            workflow=self.settings_snapshot())

    def export_trace(self,dialog):
        from .battery_trace_export import export_traces
        if self.job or dialog is not self.trace_dialog or dialog.selection is None:return
        parent=W.QFileDialog.getExistingDirectory(dialog,'保存充放电工程及所选圈记录')
        if not parent or dialog is not self.trace_dialog or dialog.selection is None:return
        self.start_export(export_traces,dialog.data,dialog.selection,Path(parent)/('GCD-'+uuid4().hex[:8]),
            template=dialog.template.currentData(),library=self.library,rescale=dialog.rescale.isChecked())

    def start_export(self,operation,*args,**kwargs):
        control=ExportControl(self.stage.emit)
        self.progress=W.QProgressDialog('正在准备导出','取消',0,0,self)
        self.progress.setMinimumDuration(0)
        self.progress.canceled.connect(control.cancelled.set);self.stage.connect(self.progress.setLabelText)
        self.centralWidget().setEnabled(False);self.findChild(W.QToolBar).setEnabled(False)
        if self.trace_dialog:self.trace_dialog.setEnabled(False)
        self.progress.show()
        self.job=self.queue.submit(operation,*args,control=control,**kwargs)
        self.job.add_done_callback(self.finished.emit)

    def finish(self,future):
        self.job=None;self.centralWidget().setEnabled(True);self.findChild(W.QToolBar).setEnabled(True);self.progress.close();self.progress.deleteLater()
        if self.trace_dialog:self.trace_dialog.setEnabled(True)
        try:message=f'导出完成：{future.result()}'
        except Exception as error:
            message=str(error);self.bottom.setCurrentWidget(self.log)
        self.log.appendPlainText(message);self.statusBar().showMessage(message)
        if self.trace_dialog:
            self.trace_dialog.notice.setText(message)
            self.trace_dialog.notice.show()

    def dragEnterEvent(self,event):
        if not self.job and event.mimeData().hasUrls():event.acceptProposedAction()

    def dropEvent(self,event):self.load([u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()])

    def closeEvent(self,event):
        if self.job:event.ignore();return
        self.close_trace()
        self.queue.shutdown(wait=False);self.closed=True;super().closeEvent(event)

    def showEvent(self,event):
        if self.closed:self.queue=ThreadPoolExecutor(max_workers=1);self.closed=False
        super().showEvent(event)

    def sync_ce(self):
        self.ce_view.setGeometry(self.plot.plotItem.vb.sceneBoundingRect())
        self.ce_view.linkedViewChanged(self.plot.plotItem.vb,self.ce_view.XAxis)
        if hasattr(self,'inset_plot'):self.inset_plot.setGeometry(int(self.plot.width()*.6),int(self.plot.height()*.08),int(self.plot.width()*.35),int(self.plot.height()*.35))

