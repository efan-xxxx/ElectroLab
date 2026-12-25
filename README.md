# ElectroLab Studio

**面向材料与电化学科研的 Windows 数据分析与 Origin 模板自动绘图工作站。**

**简体中文** · [English](README.en.md)

源码开发版本：**0.5.0** · 已验收的便携版：**0.5.0** · Python / PySide6 / NumPy / Pandas / SciPy / PyQtGraph / originpro

[0.5.0 真实 CV 导入性能记录](tests/reports/CV-IMPORT-PERFORMANCE.md)

ElectroLab Studio 将原始数据导入、列映射、分析、交互预览和可编辑 Origin 工程导出连接起来。软件以用户已有的 Origin 模板为绘图基础，保留科研人员熟悉的绘图与后续编辑方式。

## 当前功能

| 工作区 | 已实现能力 |
| --- | --- |
| XRD | TXT/CSV 导入、SmartLab RAS_RAW 识别、列映射、多曲线预览、模板绑定与 Origin 导出 |
| CV | 多样品/多扫速组织、完整圈/首尾半圈/部分扫描段、人工边界与单位修正、撤销、圈叠加与平均 |
| 动力学 | 峰提取与手动校正、表观 Tafel 拟合、b 值及表观扩散系数计算 |
| 长循环 | 电池表格与 NDA/NDAX 导入、可复用的列映射与统计协议模板、活化阶段、参考圈、容量保持率/衰减率、库仑效率、多样品比较及[单圈充放电预览](docs/BATTERY-CORE.md#单圈充放电预览) |
| 充放电曲线 | 从长循环或倍率图点击容量点，输入指定圈号进行[多圈叠加](docs/BATTERY-CORE.md#多圈叠加与导出)，导出可编辑的 Origin 工程及所选圈记录 |
| 倍率性能 | 自动或手动阶段划分、阶段容量折线图和柱状图、阶段统计、恢复率、归一化和重复电池均值曲线 |
| 模板与工作区 | OTP/OTPU/OPJU 模板库、多图层绑定、结果摘要、可折叠明细、布局记忆与重置 |

XPS、Raman、EIS、GITT 和论文组图等完整工作区尚未交付；模板分类名称不代表对应分析模块已经实现。当前电池预览与导出不绘制误差棒，标准差可作为统计表字段保留。

<details>
<summary>界面预览（使用明确标注的合成数据）</summary>

![CV 与动力学工作区](docs/images/cv-workspace.png)

![电池倍率工作区](docs/images/battery-workspace.png)

</details>

## 使用 Windows 便携版

如果本仓库已发布便携版，可从 **Releases** 下载 `ElectroLabStudio-0.4.0-win64.zip`。

1. 解压整个压缩包。
2. 打开 `ElectroLabStudio` 文件夹，双击 `ElectroLabStudio.exe`。
3. 保留同目录的 `_internal` 文件夹，移动软件时复制整个文件夹。

便携版包含 Python 与 Qt 运行环境，不需要另装 Python 或激活虚拟环境。目标平台为 Windows 10/11 64 位；当前已在 Windows 10 上实际验证，Windows 11 未单独验收。

**Origin 要求：**真实模板绘图和 OPJU 导出需要本机安装、授权可用的 Origin。软件不包含 Origin 本体。没有 Origin 时，数据导入、本地预览和科学计算仍可使用；Mock 输出会明确标注，不能作为真实 Origin 图形。

配置、日志、模板库和外部插件目录位于 `%LOCALAPPDATA%\ElectroLab Studio`，科研结果导出到用户选择的位置。

## 从源码运行

建议使用 **Windows x64 + Python 3.12**，在项目根目录执行：

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[gui,origin,battery,test]"
.\.venv\Scripts\python.exe -m electrolab gui
```

不使用 Origin 时，可以安装 `.[gui,battery,test]`。`battery` 可选依赖提供 NDA/NDAX 读取接口；当前真实文件验证以 NDA 为主，不代表所有仪器固件与协议均已兼容。

CLI 示例：

```powershell
# 诊断本机 Origin
.\.venv\Scripts\python.exe -m electrolab diagnose

# 兼容 XRD 导出；列号从 1 开始，输出目录必须不存在
.\.venv\Scripts\python.exe -m electrolab export examples/synthetic_xrd.csv results --x 1 --y 2

# 无 Origin 的模拟输出
.\.venv\Scripts\python.exe -m electrolab export examples/synthetic_xrd.csv mock-results --x 1 --y 2 --backend mock
```

Python API 和插件接口见 [插件开发说明](docs/PLUGINS.md)。

## 分析与导出

典型流程：**导入 → 确认列映射和单位 → 选择对象/分析区间 → 选择 Origin 模板 → 分析与预览 → 导出**。

本地 PyQtGraph 预览与 Origin 实际图像分别标识。论文图形以 Origin 生成结果为准；模板控制字体、线型、图层与页面布局，坐标范围仅在明确选择时重算。原始模板按二进制副本实例化。

CV 和电池工作区默认输出三个正式文件：

| 模块 | Origin 工程 | 原始数据 | 分析结果 |
| --- | --- | --- | --- |
| CV / Tafel | `CV_Analysis.opju` | `Raw_Data.xlsx` | `Tafel_Fitting.xlsx` |
| 长循环 | `Cycling_Analysis.opju` | `Raw_Data.xlsx` | `Cycling_Results.xlsx` |
| 倍率 | `Rate_Analysis.opju` | `Raw_Data.xlsx` | `Rate_Results.xlsx` |

XRD 兼容 CLI 及部分旧导出路径仍使用 OPJU、PNG、CSV 和 JSON 结果包，尚未全部统一为三文件输出。Origin 调用在工具自己的实例中串行执行，提供实际阶段进度、取消与错误信息。

## 数据与科学计算原则

- 原始实验文件只读，项目移除仅清理引用，保留源文件和历史导出。
- 保存源文件 SHA-256、映射、单位、处理参数和人工修正记录；不静默填补、排序或删除实验数据。
- 电子转移数、面积、浓度、温度、质量及 1 C 基准等未知参数需要明确输入；不根据文件名猜测绝对扩散系数或倍率。
- CV 区间拟合标注 **Apparent Tafel Slope**；扩散分析记录模型与单位，不按最小斜率或最高 R² 自动挑选区间。
- 软件记住界面布局和页面，布局记忆不等于科研项目或科学参数的跨会话恢复。

## 测试与构建

```powershell
# 默认回归；真实 Origin 专项默认跳过
.\.venv\Scripts\python.exe -m pytest

# 启用本机真实 Origin 专项
$env:ELECTROLAB_TEST_ORIGIN = '1'
.\.venv\Scripts\python.exe -m pytest -p no:faulthandler

# 使用固定版本构建依赖生成 EXE 和 ZIP
.\build.ps1 -InstallDependencies

# 在工作区外验证便携包，包括真实 Origin
.\tests\verify-release.ps1 -Zip release/ElectroLabStudio-0.5.0-win64.zip -Origin
```

构建配置为 `ElectroLabStudio.spec`，固定依赖在 `packaging/requirements-win64.txt`。构建产物位于 `dist/<版本>/` 和 `release/`；这些目录不属于源码仓库内容。

完整仪器回归需要相应的 `tests/fixtures/` 样例及本机测试路径。若公开仓库未包含未公开的真实实验数据，就不能直接复现实测验收；请勿用合成数据冒充真实测量验证。测试脚本、截图和报告统一位于 `tests/`，运行产物在 `tests/artifacts/`。

最近本机完整回归：**105 项通过**，含真实 Origin 专项；环境为 Windows 10、Python 3.12、Origin 2024、originpro 1.1.15。便携包也已验证独立启动、工程回读编辑、布局恢复及无 Origin 降级。详见 [验证记录与边界](tests/reports/WORKSPACE-STABILITY-2026-12-08.md)。这些结果不等于所有仪器、模板和 Windows 版本均已通过验证。

## 当前限制

- XRD 和 CV 的通用 TXT/CSV 已支持手动指定读取起始行。长循环和倍率工作区也支持指定通用文本起始行。其他仪器格式的起始行编辑、统一属性编辑器及完整多峰管理仍需完善。
- 大文件读取/自动分割可能阻塞界面，尚未实现所有计算与读取任务后台化。
- 真实倍率和重复电池工作流仍缺充分的仪器数据验收；对应数值与界面目前主要使用已知结果的合成数据验证。
- 双轴和单独 inset 已分别验证；同时包含双轴与 inset 的三图层组合、跨文件独立 inset 编辑仍未完整验收。
- 当前版本未生成新的安装程序；以已验证便携包为交付方式。

完整规划见 [ROADMAP](ROADMAP.md)，问题清单见 [分析工作区排查记录](tests/reports/ANALYSIS-UI-AUDIT-2026-12-07.md)。

## 项目结构与文档

```text
electrolab/       程序源码、GUI、分析与 Origin 适配
docs/             操作说明、架构补充与界面图片
examples/         合成演示数据与最小插件
packaging/        桌面入口、依赖与安装构建辅助
tests/            测试脚本、样例及验收报告
```

[项目需求](PROJECT_SPEC.md) · [架构](ARCHITECTURE.md) · [模板操作](docs/TEMPLATE-WORKSTATION.md) · [数据管理](docs/DATA-MANAGEMENT.md) · [CV 操作](docs/CV-USER-GUIDE.md) · [电池分析](docs/BATTERY-CORE.md) · [插件开发](docs/PLUGINS.md)

## 许可证

项目当前采用 **CC BY-NC 4.0**，以 [LICENSE](LICENSE) 文件为准。第三方依赖及资源遵循各自的许可证。
