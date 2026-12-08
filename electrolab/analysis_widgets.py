"""Shared analysis layout components, independent of scientific state."""
from PySide6 import QtCore as C, QtWidgets as W

ANALYSIS_THEME='''
QMainWindow {background:#edf2f5;}
QToolBar {background:#ffffff; padding:12px 18px; spacing:10px; border-bottom:1px solid #e1e8ed;}
QLabel#analysisTitle {font-size:19px;font-weight:600;color:#173f4b;}
QLabel#analysisSubtitle {font-size:11px;color:#7b8d99;}
QWidget#workSurface {background:#ffffff;border-radius:10px;}
QLabel#panelTitle {font-size:13px;font-weight:600;color:#284a58;}
QLabel#analysisHint {font-size:11px;color:#7b8e99;}
QLabel#countBadge {background:#e7f3f4;color:#247480;border-radius:7px;padding:3px 7px;font-size:11px;}
QTabBar#workspaceSwitch::tab {background:#edf3f6;color:#65808d;border:0;border-radius:6px;padding:8px 7px;margin:2px;}
QTabBar#workspaceSwitch::tab:selected {background:#197d89;color:white;}
QToolButton {border:0;background:transparent;padding:8px 12px;border-radius:7px;}
QToolButton:hover {background:#e8f3f3;}
QToolButton::menu-indicator {subcontrol-position:right center;subcontrol-origin:padding;right:1px;}
QSplitter::handle {background:#edf2f5;}
QSplitter::handle:hover {background:#bdd9de;}
QTreeWidget {background:#ffffff;border:0;padding:10px;outline:0;}
QTreeWidget::item {padding:7px 2px;border:0;}
QTreeWidget::item:selected {background:#e3f2f2;color:#155e6a;border-radius:5px;}
QHeaderView::section {background:#f2f6f8;color:#69808d;border:0;padding:7px;font-weight:500;}
QTableWidget {border:0;gridline-color:transparent;selection-background-color:#e1f1f1;selection-color:#174e59;}
QTableWidget::item {padding:6px 8px;}
QFrame#metrics {background:#eef7f7;border:0;border-radius:10px;}
QLabel#metricValue {font-size:23px;color:#146d78;font-weight:600;}
QLabel#metricCaption {font-size:11px;color:#708892;}
QTabWidget::pane {border:0;background:#ffffff;}
QTabBar::tab {background:transparent;color:#738692;padding:10px 12px;border:0;}
QTabBar::tab:selected {color:#197d89;background:#ffffff;border-bottom:2px solid #197d89;}
QFormLayout QLabel {color:#627c89;}
QLineEdit,QComboBox,QSpinBox,QDoubleSpinBox {border:1px solid #dce5eb;border-radius:6px;padding:6px;background:#fbfcfd;}
QLineEdit:focus,QComboBox:focus {border:1px solid #4c9ca4;background:#ffffff;}
QPushButton {border:1px solid #dbe6eb;padding:8px 12px;border-radius:7px;}
QPushButton#primary {background:#197d89;color:white;border:0;font-weight:600;}
QStatusBar {background:#edf2f5;color:#718491;border:0;padding:3px;}
QScrollBar:vertical {background:transparent;width:8px;}
QScrollBar::handle:vertical {background:#cad8df;min-height:30px;border-radius:4px;}
QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {height:0;}
'''


class FitMetrics(W.QFrame):
    def __init__(self):
        super().__init__();self.setObjectName('metrics')
        layout=W.QVBoxLayout(self);layout.setContentsMargins(14,12,14,14)
        self.caption=W.QLabel('当前分析结果');self.caption.setObjectName('metricCaption');self.caption.setWordWrap(True);layout.addWidget(self.caption)
        row=W.QHBoxLayout();self.values=[]
        for title in ('结果','R²','点数'):
            cell=W.QVBoxLayout();value=W.QLabel('—');value.setObjectName('metricValue')
            label=W.QLabel(title);label.setObjectName('metricCaption');cell.addWidget(value);cell.addWidget(label);row.addLayout(cell)
            self.values.append((value,label))
        layout.addLayout(row)

    def update_result(self,result=None):
        result=result or {}
        title,value=next(((title,result[key]) for key,title in [('b','b 值'),('apparent_tafel_mV_dec','mV/dec'),('apparent_D_cm2_s','D / cm²·s⁻¹')] if key in result),('结果',None))
        self.caption.setText(' · '.join(filter(None,[result.get('sample'),result.get('peak')])) or '当前分析结果 · 待计算')
        for (field,label),(name,number) in zip(self.values,[(title,value),('R²',result.get('r2')),('点数',result.get('n'))]):
            field.setText('—' if number is None else f'{number:.4g}');label.setText(name)


class InitialBalance(C.QObject):
    def __init__(self,window,splitter):
        super().__init__(window);self.splitter=splitter;self.done=False;window.installEventFilter(self)
        import os
        from .userdata import data_dir
        self.settings=None;self.ready=False;self.key='analysis-layout/'+type(window).__name__
        if os.getenv('ELECTROLAB_DISABLE_LAYOUT_PERSISTENCE')!='1':
            self.settings=C.QSettings(str(data_dir()/'settings.ini'),C.QSettings.Format.IniFormat)

    def eventFilter(self,obj,event):
        if event.type()==C.QEvent.Type.Show and not self.done:
            self.done=True;C.QTimer.singleShot(0,self.balance)
        elif event.type()==C.QEvent.Type.Close and self.ready and not getattr(obj,'job',None):self.save()
        return False

    def balance(self):
        window=self.parent()
        if not window.isVisible():self.done=False;return
        width=self.splitter.width();left=280;right=340
        self.splitter.setSizes([left,max(400,width-left-right-12),right])
        if hasattr(window,'center_split'):
            split=window.center_split;height=split.height()
            if not window.fit_plot.isHidden():split.setSizes([int(height*.62),int(height*.22),int(height*.16)])
        if self.settings:
            try:
                geometry=self.settings.value(self.key+'/geometry')
                if geometry:window.restoreGeometry(geometry)
                state=self.settings.value(self.key+'/splitter')
                if state:self.splitter.restoreState(state)
                for name,widget in self.pages(window).items():
                    index=int(self.settings.value(self.key+'/'+name,widget.currentIndex()))
                    if 0<=index<widget.count() and (not isinstance(widget,W.QTabWidget) or widget.isTabVisible(index)):widget.setCurrentIndex(index)
                window.drawer.toggle.setChecked(self.settings.value(self.key+'/drawer',True,type=bool))
            except (TypeError,ValueError):pass
        self.ready=True

    @staticmethod
    def pages(window):
        pages={'results-page':window.bottom}
        if hasattr(window,'analysis_mode'):pages.update(analysis=window.analysis_mode,kinetics=window.kinetics_mode)
        elif hasattr(window.form,'tabs'):pages['parameter-page']=window.form.tabs
        return pages

    def save(self):
        if not self.settings:return
        window=self.parent()
        self.settings.setValue(self.key+'/geometry',window.saveGeometry())
        self.settings.setValue(self.key+'/splitter',self.splitter.saveState())
        self.settings.setValue(self.key+'/drawer',window.drawer.toggle.isChecked())
        for name,widget in self.pages(window).items():self.settings.setValue(self.key+'/'+name,widget.currentIndex())
        self.settings.sync()

    def reset(self):
        if self.settings:self.settings.remove(self.key);self.settings.sync()
        window=self.parent();window.drawer.toggle.setChecked(True)
        for widget in self.pages(window).values():widget.setCurrentIndex(0)
        self.splitter.setSizes([280,max(400,self.splitter.width()-632),340])


def polish_workspace(window,title):
    from .workspace_view import tool_icon
    toolbar=window.findChild(W.QToolBar);toolbar.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    toolbar.setIconSize(C.QSize(18,18))
    actions=list(toolbar.actions());more=W.QMenu('更多操作',toolbar)
    for action in actions:
        text=action.text()
        if isinstance(action,W.QWidgetAction):
            widget=toolbar.widgetForAction(action)
            if isinstance(widget,W.QToolButton):widget.setText('数据管理');widget.setIcon(tool_icon('library'));widget.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            continue
        if '导入' in text:action.setIcon(tool_icon('import'))
        elif '导出' in text:action.setIcon(tool_icon('export'))
        elif '计算' in text:action.setIcon(tool_icon('settings'))
        else:
            toolbar.removeAction(action);more.addAction(action)
    brand=W.QWidget();layout=W.QVBoxLayout(brand);layout.setContentsMargins(0,0,24,0);layout.setSpacing(3)
    label=W.QLabel(title);label.setObjectName('analysisTitle');layout.addWidget(label)
    subtitle=W.QLabel('ElectroLab Studio  /  本地预览 · Origin 模板驱动');subtitle.setObjectName('analysisSubtitle');layout.addWidget(subtitle)
    toolbar.insertWidget(toolbar.actions()[0],brand)
    spacer=W.QWidget();spacer.setSizePolicy(W.QSizePolicy.Policy.Expanding,W.QSizePolicy.Policy.Preferred)
    toolbar.addWidget(spacer)
    options=W.QToolButton(text='更多操作');options.setIcon(tool_icon('settings'));options.setMenu(more)
    options.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    options.setPopupMode(W.QToolButton.ToolButtonPopupMode.InstantPopup);toolbar.addWidget(options)
    more.addSeparator();more.addAction('重置工作区布局',lambda:window._initial_balance.reset())
    for table in window.findChildren(W.QTableWidget):
        table.setShowGrid(False);table.verticalHeader().hide();table.verticalHeader().setDefaultSectionSize(30)
        table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
    for tree in window.findChildren(W.QTreeWidget):
        tree.setIndentation(16);tree.header().setStretchLastSection(False);tree.header().setMinimumSectionSize(36)
        tree.header().setSectionResizeMode(0,W.QHeaderView.ResizeMode.Stretch)
        if tree.columnCount()>1:
            tree.header().setSectionResizeMode(1,W.QHeaderView.ResizeMode.Fixed);tree.setColumnWidth(1,72)
    root=window.centralWidget()
    if isinstance(root,W.QSplitter):
        sizes=root.sizes()
        for index,heading in ((0,'数据资源'),(1,'曲线工作区')):
            surface=root.widget(index)
            if isinstance(surface,(W.QTreeWidget,W.QSplitter)):
                holder=W.QWidget();box=W.QVBoxLayout(holder);box.addWidget(surface);root.insertWidget(index,holder);surface=holder
            box=surface.layout()
            if box is not None:
                surface.setObjectName('workSurface');box.setContentsMargins(12,12,12,12);box.setSpacing(9)
                for label in surface.findChildren(W.QLabel):
                    if label.text().startswith('勾选圈数'):label.setWordWrap(True);label.setObjectName('analysisHint')
                header=W.QWidget();line=W.QHBoxLayout(header);line.setContentsMargins(0,0,0,2)
                label=W.QLabel(heading);label.setObjectName('panelTitle');line.addWidget(label);line.addStretch()
                badge=W.QLabel('本地预览' if index==1 else '0 个对象');badge.setObjectName('countBadge');line.addWidget(badge)
                box.insertWidget(0,header)
                if index==0:
                    def update_count(*_,badge=badge):
                        count=len(window.session.cycles) if hasattr(window,'session') else len(window.datasets)
                        badge.setText(f'{count} 个对象')
                    window.tree.model().rowsInserted.connect(update_count);window.tree.model().rowsRemoved.connect(update_count)
                    update_count()
        root.setSizes(sizes)
        root.widget(2).setMinimumWidth(300)
        window._initial_balance=InitialBalance(window,root)
    for btn in window.findChildren(W.QPushButton):
        if btn.text().startswith(('拟合','提取','逐样品','计算','选择位置','选择保存')):btn.setObjectName('primary')
    window.setStyleSheet(window.styleSheet()+ANALYSIS_THEME)


class ResultsDrawer(W.QWidget):
    def __init__(self,content,parent=None):
        super().__init__(parent)
        layout=W.QVBoxLayout(self);layout.setContentsMargins(0,0,0,0);layout.setSpacing(4)
        self.toggle=W.QToolButton(text='数据、结果与运行记录');self.toggle.setCheckable(True);self.toggle.setChecked(True)
        self.toggle.setToolButtonStyle(C.Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        layout.addWidget(self.toggle);layout.addWidget(content);self.content=content
        self.toggle.toggled.connect(self.set_expanded);self.set_expanded(True)

    def set_expanded(self,expanded):
        parent=self.parentWidget()
        if not expanded and isinstance(parent,W.QSplitter):self._previous_sizes=parent.sizes()
        self.content.setVisible(expanded)
        self.toggle.setArrowType(C.Qt.ArrowType.DownArrow if expanded else C.Qt.ArrowType.RightArrow)
        self.setMaximumHeight(16777215 if expanded else self.toggle.sizeHint().height()+8)
        if expanded and isinstance(parent,W.QSplitter) and hasattr(self,'_previous_sizes'):parent.setSizes(self._previous_sizes)


class SectionedForm:
    """Move existing form controls without changing bindings or visibility rules."""
    def __init__(self,scroll,source,sections):
        self.forms={};self.tabs=W.QTabWidget();self.tabs.setDocumentMode(True)
        page=W.QWidget();outer=W.QVBoxLayout(page);outer.setContentsMargins(8,10,8,10);outer.addWidget(self.tabs)
        targets=[]
        for title,widgets in sections:
            child=W.QWidget();form=W.QFormLayout(child);form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapAllRows);form.setVerticalSpacing(9)
            inner=W.QScrollArea();inner.setWidgetResizable(True);inner.setFrameShape(W.QFrame.Shape.NoFrame);inner.setWidget(child)
            self.tabs.addTab(inner,title);targets.append((form,widgets))
        while source.rowCount():
            row=source.takeRow(0);field=row.fieldItem.widget() if row.fieldItem else None
            label=row.labelItem.widget() if row.labelItem else None
            if field is None:continue
            if isinstance(field,W.QPushButton) and field.text()=='计算并绘图':
                field.setObjectName('primary');field.setParent(page);outer.addWidget(field);continue
            target=next((form for form,widgets in targets if field in widgets),targets[0][0])
            if label:target.addRow(label,field)
            else:target.addRow(field)
            self.forms[field]=target
        scroll.setWidget(page)

    def setRowVisible(self,field,visible):self.forms[field].setRowVisible(field,visible)


def configure_splitter(splitter):
    splitter.setHandleWidth(6);splitter.setChildrenCollapsible(False)
    splitter.setStretchFactor(1,5)
    for i in range(splitter.count()):splitter.widget(i).setMinimumWidth(180 if i!=1 else 300)


def export_form(dialog):
    dialog.resize(560,660)
    outer=W.QVBoxLayout(dialog);scroll=W.QScrollArea();scroll.setWidgetResizable(True)
    scroll.setFrameShape(W.QFrame.Shape.NoFrame)
    page=W.QWidget();form=W.QFormLayout(page);form.setRowWrapPolicy(W.QFormLayout.RowWrapPolicy.WrapAllRows)
    form.setVerticalSpacing(10);scroll.setWidget(page);outer.addWidget(scroll)
    return form
