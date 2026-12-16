# 分析工作区 UI 与状态排查

版本保持 0.4.0。本轮修改现有 CV、Tafel、多扫速动力学、长循环、倍率和导出对话框，不引入新分析模块，不恢复误差棒。

## 排查与修复

| 问题 | 修改与验证 |
| --- | --- |
| 不同样品的 b/D 结果没有顶层样品/峰标识，record 去重时会覆盖其他样品 | 从输入峰表补全标识，去重键包含 sample；合成双样品均保留理论 b=0.5 |
| 重新提取/手动添加峰后旧拟合仍可能保留 | 峰输入更新立即使旧分析失效；已执行的动力学分析在峰修正/参与点变更后延迟重算 |
| 模型确认、追踪开关、排除原因及部分输入未使旧结果失效 | 补齐信号，参数改变清理旧结果和待执行 Tafel 任务，未知模型参数保持为空 |
| 多组 b 拟合中途失败可能留下部分新结果 | 先计算全部组，再提交结果；失败清理旧分析，不将失败作为成功输出 |
| Tafel 范围输入 NaN/Infinity/反向范围可能污染图形区间或保留旧结果 | 更新图形前校验有限性与顺序，拒绝非法范围并使旧拟合失效；最后追加专项3 passed，日志 ui-final-input.log |
| 缺少扫描对象人工修正撤销 | 保留最近20次对象/自动快照/映射/单位/排除状态，撤销写历史；数据移除后清空撤销，不能恢复已移除来源 |
| CV 没有拖入文件入口 | 拖入与文件选择共用 load_files，仍经原有列映射确认 |
| CV/电池缺少来源移除及完整关联清理 | 带来源/对象列表确认，只移除项目引用；取消保持状态；清理预览、峰、拟合、阶段表和自动识别快照 |
| 移除来源仍出现在 Raw_Data 的活跃导入元数据 | 过滤已移除条目，历史仍保留移除记录；真实 Origin 验证 B 的原单位映射与数值 |

本轮未发现需要改变 Tafel 的 E–log10|I|、mV/dec 换算或 Randles–Sevcik 公式的证据，保持科学计算内核及现有理论测试。没有自动按 R² 选择区间，没有静默去除首尾半圈。

## UI 修改

修改文件清单：`electrolab/analysis_widgets.py`（新增共享组件）、`cv_ui.py`、`cv_data.py`、`cv_export.py`、`battery_ui.py`、`export_dialog.py`；测试新增 `tests/test_ui_audit.py`、`tests/analysis_ui_probe.py`，截图/日志在 tests/artifacts。同步更新 README、ROADMAP、ARCHITECTURE 及本报告。

验收脚本 `tests/verify-release.ps1` 增加可配置 ProbeTimeoutSeconds（默认420秒），只增加实际任务等待时间，不改科学数据断言。第一次便携验收在并行真实 Origin 回归期间超过旧240秒限制，记录在 `../artifacts/ui-final-portable.log` 的首次运行及 `../artifacts/release-14f1755f-aa84-489c-b07d-be79d6a350b2/Timed-out Origin test`，该次临时副本在归档后已清理；最终便携验收将单独重跑。

CV 和电池工作区共用可折叠 ResultsDrawer、统一可拖动分隔线与最小宽度。CV 底部将原先文本点预览改为前200点结构化表，完整点列仍参与计算/导出。动力学面板切换 b 值/扩散参数，不再同时占满右栏。增加重置分析参数入口，n、面积、浓度、温度等未知科学参数重置为空，不猜测。

CV 与主窗口工程导出对话框使用可滚动表单；长循环和倍率沿用已有三文件后台导出与真实阶段进度。此处没有将所有模块迁移到新的导出存储架构。

优化前后截图：

- `../artifacts/ui-cv-before.png` → `../artifacts/cv-half-analysis-1.png`：真实 CV 半圈/Tafel。
- `../artifacts/ui-battery-before.png` → `../artifacts/battery-replicate-workspace.png`：合成双电池工作区，无误差棒。
- `../artifacts/analysis-ui/b-value-after.png`、`diffusion-after.png`、`collapsed-after.png`：合成多扫速动力学及折叠结果区。

## 实际验证

新增 `test_ui_audit.py` 覆盖：多样品结果并存、峰输入修正后重算、确认项失效、参数重置、折叠操作、撤销人工修正、同一源文件不同导入视图的移除、取消移除、原始哈希保留和真实 Origin 导出回读。专项最初4 passed，日志 `../artifacts/ui-audit-additional.log`；之后增加重置断言的非 Origin 专项3 passed（1 deselected），日志 `../artifacts/ui-audit-new.log`。

`cv_layout_probe.py` 使用真实 CorrTest 文件，在1920×1080物理像素下100%/125%/150%缩放均运行通过，主图逻辑尺寸分别1290×563、906×407、650×304，参数页无水平溢出，选中末尾半圈与 Tafel 分析对象一致。日志 `../artifacts/ui-audit-layout.log`。`analysis_ui_probe.py` 实际运行合成 b 值和扩散分析并保存截图，日志 `../artifacts/analysis-ui-probe.log`。

完整回归、最终构建与工作区外便携验收结果完成后追加；不以历史通过数代替当前验证。

较早完整回归95 passed（943.22秒），`../artifacts/ui-audit-full.log`。最终代码另跑全量，包括新增删除后导出用例，日志为 `../artifacts/ui-final-full.log`；最后的非法区间修复另以 `../artifacts/ui-final-input.log` 验证。

完整回归结果：**96 passed，952.35秒**，含真实 Origin 集成。最后追加非法范围校验后的专项 **3 passed，1 deselected**。最终 Windows Qt 三种缩放复验日志 `../artifacts/ui-final-layout.log`。构建成功，版本仍为0.4.0：`dist/0.4.0/ElectroLabStudio/ElectroLabStudio.exe`、`release/ElectroLabStudio-0.4.0-win64.zip`（97,963,291字节），日志 `build/ui-final-build.log`。本轮未生成新安装包。

现有真实数据验证覆盖 SmartLab XRD 3501点、CorrTest CV 320902点（3个完整圈及首尾半圈）、NEWARE NDA 61812条记录/原始1–1000圈。多扫速 b/D 专项使用明确标注的合成数据，不能冒充真实多扫速或真实倍率验收。

## 未完成及下一步

本轮没有完成用户提出的全部全局人工修正与 UI 范围，以下保留明确限制：

- 含仪器前言的起始行依然依赖现有格式解析；缺少跨所有导入器通用的起始行编辑器及 CV 多 Sheet 选择流程。
- CV 改样品名/峰匹配身份的统一属性编辑器、原始电位曲线上直接拖动“分割边界”的交互仍需完善；当前共享边界通过扫描段表双击修改。
- 多峰参数定义仍使用当前峰表单；切换搜索参数会使峰结果失效，尚缺独立保存和编辑多套峰定义的界面。现有多峰 API 与结果记录可用，但不能把它当成完整多峰编辑工作台。
- 大文件读取和自动分割仍可能阻塞主线程；Origin 导出在独立工作进程，但不能将其等同于全部耗时操作异步。
- XRD 旧兼容导出仍保留历史 CSV/PNG/JSON 产物，本轮未强行改变其 CLI/Python API 输出约定；默认三文件规范已用于 CV 和电池模块，尚未统一全部 XRD GUI 导出。
- 主窗口工程导出仍使用原有后台任务方式；完整受控冷/热 Origin 性能测量未补齐。
- 长循环/倍率尚缺真实多电池和已确认倍率基准的真实倍率数据；统一的逐电池参数编辑器、真实复杂协议与全部图形变体仍未完成。
- 没有覆盖所有仪器型号、所有用户模板及 Windows 11 原生机器；当前本机为 Windows 10、Origin 2024、originpro1.1.15。
- 工具栏仍沿用现有文字操作和主题，尚未完成所有分析按钮的统一图标体系。
- 用户随后指出美感仍不足，本轮继续将 CV/电池顶部改为品牌标题、少量主要操作与更多菜单，复用统一线性图标；加入真实结果摘要卡，统一表格留白/表头/选中样式及控件视觉层级。未另换技术栈或修改 Origin 模板样式。

## 后续视觉改进及最终验收

功能修复后的单独便携验收已通过，记录 `../artifacts/release-c38d75f0-1502-4742-951b-483e03a81f38`、日志 `../artifacts/ui-final-portable-rerun.log`，临时副本清理完成。

用户继续反馈美感后，新增视觉层改动位于 analysis_widgets.polish_workspace / FitMetrics，CV/电池共用；工具栏次要命令仍可从“更多操作”调用，未删除功能。b/Tafel/D 的摘要值直接来自核心结果，无结果时显示破折号，修改输入后清空。长数组从汇总单元格移至 tooltip/详情，完整导出数据不截断。

视觉改版后非 Origin 回归81 passed、15 deselected（`../artifacts/ui-visual-unit.log`）；125%/150%缩放的真实半圈/Tafel界面验证通过（`../artifacts/ui-visual-layout.log`），主图分别906×392和650×290逻辑像素。`../artifacts/analysis-ui/b-value-after.png` 为最新界面实拍截图。最终视觉构建与便携验收随后追加。

最终视觉版构建成功，版本0.4.0，便携 ZIP 97,964,615字节，日志 `build/ui-visual-build.log`。工作区外中文路径独立启动、真实 Origin 导出/回读、真实 CV/NDA、三文件结果、无误差棒及 Origin 不可用降级均通过；日志 `../artifacts/ui-visual-portable.log`，归档 `../artifacts/release-f584f0fa-5073-40be-bb34-476bfaf5adac`，临时解压目录已清理。摘要卡显示与输入失效清空的新增断言专项3 passed（`../artifacts/ui-visual-card.log`）。科学功能全量96通过与最后视觉81通过为不同批次，未将其相加冒充新的测试数量。

下一步先补通用导入/人工属性编辑和大文件后台读取，再统一 XRD GUI 三文件发布，继续以真实仪器数据逐格式验收。
