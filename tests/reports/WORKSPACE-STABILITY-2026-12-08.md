# 工作区状态恢复与导出恢复收尾

保持版本0.4.0及无误差棒要求。此轮继续处理既有UI的使用状态与失败恢复，不增加分析算法。

## 修改文件及行为

- `electrolab/analysis_widgets.py`：在现有用户 settings.ini 中按CV/电池窗口分别保存窗口位置/尺寸、水平三栏比例、分析页/参数页、结果页及折叠状态；新增“更多操作 → 重置工作区布局”。原始数据、n/面积/质量等科学参数不写入此布局设置。损坏配置安全回退。
- `electrolab/cv_ui.py`：输入改变使结果失效时，同时清理旧Tafel拟合高亮点及旧Origin实际图像，提示重新导出。
- `electrolab/battery_ui.py`：导出期间拒绝拖入/程序化导入，避免任务运行时修改当前项目。
- `electrolab/origin_worker.py`：串行工作进程处理请求失败后，先用专属实例 op.new 释放临时项目，再返回原始错误。清理失败信息单独保留，不把失败当成成功，也不操作用户的其他Origin实例。
- `tests/test_workspace_state.py`、`test_origin_retry.py`：布局/损坏设置/预览失效/失败按钮恢复、原始文件不变，以及工作进程失败清理顺序和真实Origin重试。
- `tests/workspace_state_probe.py`：实际Windows屏幕恢复验证与截图；截图/测试入口隔离个人布局设置，避免污染研究者使用偏好。普通pytest用例通过autouse fixture关闭个人布局读写，专门的布局测试明确启用并使用独立测试目录。

## 已定位问题

第一版布局测试失败并非直接说明真实屏幕无法恢复：离屏Qt显示为800×800，原窗口1450×930被restoreGeometry正常约束到800×776，原始310/768/360像素栏宽无法在新屏幕同时成立。

保留等尺寸精确恢复断言，并在该用例中明确约束客户端尺寸；另增加小屏幕适配测试验证三栏最小可用宽度、无数据误恢复。实际Windows屏幕再独立验证完整几何和栏宽恢复。没有删除失败断言或通过放宽像素容差规避问题。

## 验证

布局、失效及错误恢复专项5 passed；加上模拟工作进程清理顺序专项，6 passed（1个真实Origin用例在该批未启用）。Windows实际窗口验证通过：窗口尺寸、三栏、当前分析页和折叠状态恢复，重开不载入旧实验或未知科学参数。日志 `../artifacts/workspace-state-native.log`，截图 `../artifacts/workspace-state-native/restored.png`。

完整回归和最终便携验证完成后追加。真实Origin重试测试使用工具自己的合成工程：错误图页请求后删除模板副本，再在同一连接中成功写入新的工程，错误与成功都按真实API返回检查。

完整回归 **105 passed，659.35秒**（含真实Origin），日志 `../artifacts/workspace-final-full.log`。编译包验收另加入 workspace_release_probe：在隔离的用户设置目录里，真实保存/重开CV窗口并核对分析页、折叠状态及科学参数不沿用，最后重置布局；不会更改使用者个人设置。

最终便携版验收通过：EXE中布局保存/恢复与重置、真实NDA/CV、长循环/倍率三文件输出、原生可编辑OPJU回读、无误差棒及Origin不可用降级均通过。日志 `../artifacts/workspace-state-portable.log`，归档 `../artifacts/release-11653fc4-b540-4ed6-821a-98e1b7735a7f`，临时中文空格路径副本已清理。EXE位于dist/0.4.0/ElectroLabStudio/ElectroLabStudio.exe；ZIP位于release/ElectroLabStudio-0.4.0-win64.zip，97,976,331字节。构建日志build/workspace-state-final-build.log。版本仍为0.4.0，本轮未生成新安装包。

## 边界

当前保存的是窗口及水平三栏布局、页面和折叠状态，不是跨会话科研项目保存/恢复；垂直绘图区分隔线跨进程记忆仍未加入。本轮GUI失败分支用完成的异常Future验证按钮恢复，另有真实Origin错误后重试验证；未宣称覆盖所有崩溃/断电情况。原有全局人工修正、所有导入后台化、XRD GUI三文件导出统一等待办继续保留。
