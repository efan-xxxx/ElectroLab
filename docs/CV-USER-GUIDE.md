# CV Analysis Center 与 Origin 工程导出中心 · 0.4.0

## 启动与数据映射

主窗口左侧点击“CV 分析”，打开独立工作站。也可从源码执行 `python -m electrolab cv`。Multi-Sample CV 与 Multi-Scan-Rate CV 共用同一 CVSession，分别记住各自勾选圈数。工作站在当前会话内保留导入数据，导出产生可复现文件。

选择“导入 CV”，支持矩形 TXT/CSV 及 Excel 首个工作表。每份文件在预览中确认 Potential、Current、Scan Rate、Cycle Index 和 Sample 列。列号由控件显示，允许任意顺序。样品或扫速无对应列时，必须手动填写。电位可用 V/mV，扫速可用 V/s 或 mV/s，电流可用 A/mA/uA、A/cm² 或 A/g 及相应 mA 单位。内部电位统一为 V，扫速统一为 V/s，电流前缀统一为 A 并保留面积或质量归一化含义。

优先采用已映射的 Cycle、Segment、Step、Direction 字段；Cycle 定义仪器分组，不能仅凭一个圈标签就认定整个组是完整往返。没有段字段时，按电位趋势、累积反转跨度、最小段点数和反转间距检测。可选中值平滑仅用于检测，测量数组保持不变。检测参数和完整圈配对起始方向可以在导入时设置，也可在“选择与管理 → 重新识别参数”中调整；重算影响该次导入的全部对象，基于内存原始表，不重新替换源文件。

获准保存的真实 CorrTest 输入为 `tests/fixtures/corrtest_real_cv.txt`，原表 320902 点。0.4.0 显示 3 个完整往返和起始、末尾各一个未配对半圈，仪器 Cycle 1/3 的额外分支不再并入完整圈。随附 `cv_synthetic_multicycle.csv` 是独立标注的合成演示，不能当作实验结果。

## 圈数与多样品比较

左侧树按 Sample → Scan Rate → Cycle/Segment 展开，显示完整、起始半圈、末尾半圈、不完整及手动修正状态。“选择与管理”提供全选、取消、排除和恢复。点击曲线会独选相应对象；“框选对象 → 应用框选”选择与矩形相交的已显示对象，不截取或修改测量数据。树复选框决定分析与导出范围，高亮行用于定位详情和手动标峰。局部预览用淡色区分升降扫描段，当前对象加粗；Origin 样式继续由所选模板及明确的样品配色决定。

“圈数与稳定性”页比较同一样品和扫速下相邻选中圈的正负峰电流变化、峰位漂移及支路插值后的 RMS 差异。阈值可修改。超出阈值会显示“异常提示”，数据仍保留。排除圈需要填写原因，可在选中该行后恢复。平均限定同一样品、扫速和单位，按升电位、降电位两个支路分别在共同电位区间做线性插值。重复电位的电流取均值，网格点数和参与圈 ID 均记录。完整导出包含平均数值及其独立图页。

## Apparent Tafel

在 Multi-Sample CV 勾选各样品要比较的圈，在 Tafel 页指定峰名和扫描方向，拖动中央电位阴影区或填写区间。原曲线高亮参与点，下方显示转换后点和拟合直线。每次调整保留操作记录，同一圈、峰和方向的当前结果由新拟合替换，汇总表可比较多个样品。

使用 `E = intercept + slope × log10(abs(I − baseline))`。基线电流由用户明确设置，默认零表示直接使用测量电流。结果保存有符号的 apparent Tafel slope（mV/dec）、截距、R²、点数、标准误差、95% 置信区间、电位窗口、点索引及电流单位。若需要排除点，用圈内从 0 开始的索引输入并填写原因。跨电流零点的区间会报错。当前使用电位 E，未经平衡电位转换为过电位。CV 的扫描速率、传质和电容贡献可能影响斜率，稳态动力学含义需另外验证。

## 多扫速峰提取与匹配

在 Multi-Scan-Rate CV 中，每个扫速勾选适用圈。峰识别页指定名称、升降电位方向、正负峰极性和搜索电位窗口。可启用窗口两端点的线性基线。自动提取内部局部峰，窗口仅含单调数据时显示边缘候选提示，用户应确认或修改窗口。

跨扫速追踪按速率递增，在同一样品的命名窗口中选择距上一峰最近的局部峰。最大位移由界面显式设定。存在邻近峰、峰分裂或峰缺失时需人工确认。“手动标峰”允许在原曲线上点击，最近点限制在所选扫描支路和窗口内。双击峰表的 Ep/Ip 可修正，须填写原因。峰名、基线、原始电流、修正电流、源行及追踪来源随结果导出。

## b 值与表观扩散系数

b 值逐样品、逐峰计算 `log10(|Ip|) = log10(a) + b log10(v)`。至少三种不同扫速，每扫速一个确认峰。取消峰表勾选会排除对应点，拟合前须填写排除原因。结果含数据点、拟合线、斜率、截距、R²、标准误差与置信区间。

扩散页要求明确填写 n、有效面积、浓度和温度，并确认可逆、平面电极、半无限扩散的模型条件。298.15 K 使用
`|Ip| = 2.69e5 n^(3/2) A C sqrt(D) sqrt(v)`。
其他温度系数乘 `sqrt(298.15/T)`。电流用 A、面积用 cm²、浓度用 mol/cm³、D 用 cm²/s，面积 m²、浓度 mol/L 或 mol/m³ 会显式转换。电流密度按用户面积换算，质量归一化电流需要额外填写活性物质质量 g。输出统一标注 apparent D，模型条件需要用户根据真实体系判断。

## 导出

主窗口的“导出”在已完成的 Origin 绘图上打开工程导出中心。对原有工程副本另存，原模板与原数据均只读。

| OPJU 范围 | 内容 |
| --- | --- |
| 仅绘图 | 已完成的 Graph 及可编辑曲线所需支撑工作表 |
| 数据和绘图 | 额外保存原始数据与处理数据 |
| 完整工程 | 加入分析表、拟合点表、分析图页、参数表和 Notes 中的 JSON 运行记录 |

从 0.3.2 起，CV 工作站的“导出”默认只发布三个正式文件：`CV_Analysis.opju`、`Raw_Data.xlsx`、`Tafel_Fitting.xlsx`。导出窗口可选择保存位置、结果文件夹、三个文件名以及内置或库内 Origin 模板。勾选圈数决定绘图和分析范围；原始 Excel 保留本次会话全部导入数据及列映射、单位、圈数和来源。只有主动导出才写正式文件，内部 CSV、图片及运行记录在临时目录生成并清理，审计信息保存在工程和工作簿内部。

OPJU 保存原始表、选中圈表、可编辑 CV Graph、分析及拟合表、Tafel Graph，以及与 Excel 相同的 Tafel Summary 和 Tafel Fitting Data。Tafel Excel 的 Summary 保存区间、基线、斜率、标准误差和置信区间，Fitting_Data 保存实际参与点、源行、原电流、修正电流、预测值和残差。这里的原电流指单位换算后、基线扣除前的数据；仪器原数值和原单位在 Raw_Data.xlsx 中保留。无 Tafel 结果时仍生成含列名的空结果表。默认三文件导出需要真实可用的 Origin；连接失败不会生成伪 OPJU。

Python 的 `export_cv_advanced` 保留旧的逐项 CSV/TXT、PNG/TIFF、JSON 与无 Origin 数据导出，用于明确选择的高级或调试操作；GUI 默认关闭这些额外输出。当前 CV 将选中圈按顺序绑定第 1 图层，多图层绑定仍可通过通用 Binding API 配置。模板保留已有样式，样品颜色来自明确设置。

最终科研图以 Origin 结果为准，数据计算可在无 Origin 时运行。只有实际绘图成功才产生 OPJU。TXT/CSV 仪器元数据前言及 Excel 多工作表自动合并留待具体仪器接入时验证。

## 0.4.0 圈、半圈和扫描段

- full_cycle：合理闭合的相邻升降段；窗口中间起扫且闭合的一圈可以由三段构成。
- half_cycle：位于首尾、未能配对的有方向扫描段；可能只覆盖部分窗口，不声称测得完整半窗口。显示 Half-Cycle 及起始/末尾位置，完整性为 false。
- partial_segment：单独的单向扫描、中间不能合理配对的段或未知方向的恒电位段。

例如升—降—升可以得到 Cycle + trailing half；降—升—降若明确要求完整圈以升电位开始，则设置配对方向为升电位，得到 leading half + Cycle。仅方向序列不足以唯一确定分圈相位，不能从文件名或理想圈数强行决定。原始仪器 Cycle 标签保留在 instrument_cycle 中，不能自动当作每组均为完整圈的证明。

“修正圈数 / 参数”支持对象编号、原文件起止行、扫速、原单位重解释、拆分、相邻对象合并、类型、位置和方向标签。拆分后默认标记 partial，避免把每个半支路误标为完整圈。单位修正从原始快照计算，避免重复转换。多选合并只允许同次来源、样品、扫速及单位的相邻对象。

下方“扫描段”表展示每个对象的原始索引、源行和端点电位。双击方向列可修改该段方向，双击结束源行可移动与下一段共享的边界。最后一段的对象终点在“修正圈数 / 参数”中调整。边界修改不改变测量数组；每次修正产生新对象 ID，旧峰和拟合不能继续引用。选择“恢复自动识别”回到各来源最新成功的自动快照。

勾选对象是预览、峰提取、Tafel、多扫速和导出的共同来源。选中单个有方向半圈时，分析支路自动对齐；选择不存在的方向会明确报错，不会转用其他圈。不同对象的有效 Tafel 结果可分别选区后汇总，保存各自区间。同对象、峰名和方向重拟合替换当前结果，历史操作仍保留。

Raw_Data.xlsx 的 Cycle_Metadata、Segments 和原表 ProjectObjectIDs 记录对象与原点的对应。Tafel 的 Summary/Fitting_Data 和 OPJU 的 CV Object Metadata/处理工作表包含 sample、rate、object_type、object_name、direction、completeness、start_index、end_index；branch 字段与对象整体方向区分。start_index/end_index 为原始数值表的 0 起始索引，源行是文本中的 1 起始物理行号。

相邻扫描段或对象共享同一实测转折点，绘图和区间拟合保持连续。因此逐对象点数相加可能大于原始表行数；去重后的原始索引覆盖全部测量点，Raw_Data 原表只保存一次。没有插值补造边界点。

## Python API 与命令行

```python
from pathlib import Path
from electrolab.cv_data import CVSession, CVMapping
from electrolab.cv_analysis import PeakSpec, extract_peak, b_value
from electrolab.cv_export import export_cv

session = CVSession()
cycles = session.add(
    Path("tests/fixtures/cv_synthetic_multicycle.csv"),
    CVMapping(potential=3, current=4, rate=1, cycle=2, sample=0),
    sample="Synthetic",
)
selected = [c for c in cycles if c.sample == "Synthetic A" and c.number == 3]
peaks = [extract_peak(c, PeakSpec("Ox", 1, .1, .5)) for c in selected]
result = b_value(peaks)
export_cv(session, [c.id for c in selected],
          [dict(operation="b-value", **result)],
          Path("new-cv-export"))
```

Python 列号从 0 开始。工程中心也可执行 `python -m electrolab project-export existing-result new-result --mode full`。原有 XRD CLI 与模板 API 保持原入口。

参考公式与接口来自 [Gamry 的 CV 说明](https://www.gamry.com/electrochemistry-applications/cv-cyclic-voltammetry/)、[SciPy 线性拟合](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.linregress.html)、[Origin 工程接口](https://docs.originlab.com/originpro/namespaceoriginpro_1_1project.html) 与 [Origin Notes](https://docs.originlab.com/originpro/classoriginpro_1_1notes_1_1Notes.html)。

在 CV 列映射窗口，通用 TXT/CSV 可指定“读取起始行（含表头）”。修改后请核对列映射及预览左侧的原文件行号。点击确定后按当前预览进行分圈。Raw_Data.xlsx 的 Import_Metadata 记录 start_line 和 header。同一文件使用不同读取起始行导入时，各次读取的原始表和分圈引用独立保留。Excel 和 CorrTest 使用各自的解析规则。
