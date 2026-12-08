# 架构

## CV 与工程导出

0.4.0 使用 `cv_segments.Segment` 保存对象内的方向分段，`cv_data.CycleObject` 是向后兼容的 CVCycle 别名。对象增加类型、位置、原数据索引与仪器圈标签；UUID 仍是预览、分析和导出的共同主键。仪器 Cycle 定义分组边界，映射的 Segment/Step/Direction 优先定义段；缺少段信息时使用累积反转跨度和最小间距检测，再组合完整圈与未配对边缘段。`cv_analysis.branch` 读取同一份段定义和人工方向，避免科学计算重新使用另一套反转规则。手动修正或重算创建新 ID，使旧结果失效。

`project_export` 在既有绘图 OPJU 副本上添加工作表和运行记录，沿用单队列 OriginBackend。`export_dialog` 提供图形、数据与图形、完整工程三种范围。`cv_data` 使用 Source 和 RawTable 组织 CVSession、CVMapping 与 CVCycle，保留样品、扫速、圈标签和原始行号。`cv_analysis` 独立计算分支平均、稳定性、峰匹配、Tafel、b 值与 Randles–Sevcik。`cv_export` 将选中圈转换为已有 Curve/Binding，再复用模板实例化和工程导出。`cv_ui` 仅连接这些 API 与 PyQtGraph。

## 当前项目数据状态

### 电池工作区与统计绘图

分析工作区共用 analysis_widgets 的 ResultsDrawer、分隔线布局和滚动导出表单。CVSession 的 remove_sources 维护稳定导入索引及自动快照移除，GUI 再清理峰/拟合/选择；撤销仅保存科学对象与映射状态，不复制原始大数组。导出使用当前选中状态快照，已移除来源不进入活跃导入元数据。

InitialBalance 使用现有用户 settings.ini 的独立 analysis-layout 命名空间保存界面布局及页面，不保存实验数据或模型参数。普通测试隔离个人偏好，布局专项使用独立目录真实读写QSettings。Origin会话工作进程在失败请求返回前释放自己的临时项目，保留原始错误，便于调用方清理及重试。

用户明确取消电池误差棒后，电池 Binding 只绑定普通均值曲线，标准差仅留在统计表；电池导出通过 omit_y_errors 去除实例内原有 Y 误差棒。通用 Binding 的可选误差字段保留兼容，不改变其他模块默认模板行为。

`battery_data` 在 RawTable/Source 上建立具有独立 ID 的样品/电池视图，`battery_analysis` 负责无文件写入的循环及倍率统计。`battery_plot` 将选择的容量、参考圈/阶段和重复电池统计组织为 BatteryPlotPlan，直接复用既有 replicate_statistics；GUI、Excel 和 Origin 消费同一张绘图表。原始圈匹配与阶段序号对齐有明确标签，不插值或补齐实验值。

`battery_ui` 维护选择及结果失效状态，`battery_export` 在临时目录中复用 Binding/render_template/export_project，默认原子发布三个文件。Binding 可选 y_error 保持旧调用兼容；Origin worker 区分原生主曲线与 Y 误差棒，重绑定数值时保留模板图形属性。任务内复用专属 Origin 连接，阶段进度与协作取消沿用 ExportControl；Qt 主线程不调用 COM。

`project_data.ProjectData` 管理会话中的 Dataset（独立 ID、RawTable、列映射、Curve、导入状态与时间）及模板绑定。GUI 下拉框和数据管理表通过 ID 选择同一份对象。确认移除后由统一 remove 操作清理数据集和绑定，GUI 更新预览与控件。原有 workflow 和模板工作流继续接收 Curve，CLI 和 Python API 保持兼容。SmartLab 识别入口位于 TextImporter，返回现有 RawTable 并保留物理行号与空行提示。

## 原生模板工作流

- `template_library` 以 SQLite 事务保存模板副本、哈希、缩略图和模块默认值。界面、CLI 与插件共用库。
- `template_workflow` 将数据曲线、源列、工作表组、图层与曲线槽组织为绑定，校验重复目标并原子发布工程、图像和记录。批量处理在独立临时目录运行。
- `origin_templates` 位于 Origin worker 内部，读取模板、保留图层结构、重新绑定现有曲线、追加新曲线并执行真实图像导出。Qt 与科学分析层不直接调用 COM。
- `workspace_view` 定义工作区布局、交互图像视图与界面主题。`template_actions` 连接可复用工作流，`library_dialog` 管理模板。应用模板与最终导出使用同一份实际渲染结果。

- `model` 定义不可变来源、样品、处理记录、曲线和样式。
- `contracts` 定义 DataImporter、AnalysisPlugin、PlotTemplate、PlotBackend 与插件发现。
- `text_import` 负责文本读取与格式识别。Pandas 保存原始表格并转换显式映射的列。NumPy 校验有限性。SciPy 留给后续含拟合的模块。
- `xrd` 生成首个 XRD 曲线描述，GUI 用 PyQtGraph 预览，Origin 使用相同数据。
- `workflow` 在同级临时目录生成产物和可复现记录，完成后再发布结果目录。
- `gui` 管理单样品 XRD 工作区。Origin 与 Mock 任务通过单队列执行，Qt 主线程维护界面。
- `backends` 封装 Origin 与 Mock。每项 Origin 调用在独立 Python 进程中启动专属 Origin 实例，由该进程的主线程调用 COM。单个应用进程内的 Origin 请求串行执行，超过 60 秒返回超时错误。

Core 与 CLI 可独立于 Qt 及 Origin 安装。官方参考见 [External Python](https://docs.originlab.com/externalpython/) 和 [originpro API](https://docs.originlab.com/originpro/)。

Phase 1.1 的桌面入口位于 `packaging/desktop.py`。PyInstaller 以 Windows GUI 子系统构建 onedir，EXE 与相邻的 _internal 目录整体移动。冻结版调用自身的 worker 参数，在临时目录交换 UTF-8 JSON，GUI 线程与 COM 进程保持隔离。配置与运行日志写入当前用户的 LocalAppData。四组插件入口沿用原协议，桌面分析菜单可调用外部分析插件。
