# 共享电池数据、计算与工作区

版本保持 0.4.0。主窗口的“长循环”和“倍率性能”打开共享电池工作区，可导入、映射、计算、预览并导出三个正式文件。数据模型、计算 API 和 Origin 导出与界面分离。

`battery_data` 的 BatteryData 是现有 RawTable/Source 上的分析视图，没有另建文件数据库。每份视图有独立 UUID，保存映射、计算协议和源哈希。Excel 各工作表分别读取，TXT/CSV 复用 TextImporter。NDA 通过可选依赖 `.[battery]` 读取，固定 NewareNDA 2026.6.11，显式 `software_cycle_number=False` 保留仪器原始 Cycle。

```python
from electrolab.battery_data import read_battery_tables, BatteryData, BatteryMapping
from electrolab.battery_analysis import cycling_statistics, cycling_view

raw = read_battery_tables('your_file.nda')['Records']
data = BatteryData(raw, BatteryMapping(
    cycle='Cycle', charge='Charge_Capacity(mAh)', discharge='Discharge_Capacity(mAh)',
    current='Current(mA)', status='Status', step='Step'), sample='Sample A', cell='Cell 1')

# 必须由使用者确认容量计数协议及 CE 分子/分母，以下仅为示例。
cycles = data.cycles(mode='records', aggregation='cycle_max', ce_ratio='charge/discharge')
view = cycling_view(cycles, activation_end=5, exclude={23:'用户确认异常'})
results = cycling_statistics(cycles, reference=6, end=1000, exclude={23:'用户确认异常'})
```

原始记录支持圈内累计容量最大值 `cycle_max` 或独立工步容量相加 `step_sum`，不得不经协议确认直接汇总。库仑效率优先保留映射的统计值，需要计算时明确指定 `charge/discharge` 或 `discharge/charge`。所有分析保持源数组和原始 Cycle 不变，不自动剔除第一圈或异常圈。循环顺序错误或重复统计行会报错，不静默排序。

`cycling_statistics` 计算指定参考/终止圈保持率、带符号每圈衰减率、容量变化、首圈数据、区间最大值与平均 CE，并支持指定圈容量查询。`cycling_view` 独立提供活化阶段、正式圈编号与异常/排除标记，保留全部行。`replicate_statistics` 提供独立电池均值、样本标准差和数量。

`current_to_rate` 必须明确 1 C 的 mA/g 基准；绝对电流还须确认活性质量 mg，不默认套用 1675 mA/g。`rate_stages` 使用确认的倍率列与可设容差，保持时间上重复倍率阶段独立。`rate_statistics` 支持全阶段或末 N 圈统计，`recovery_percent` 比较明确指定且倍率一致的两个阶段，不能混用统计口径。

## 工作区操作

导入 NDA、Excel、CSV 或 TXT，确认样品、电池、列映射、容量单位及数据层级。原始记录须确认圈内累计最大值或独立工步求和协议，以及自行计算 CE 时的分子/分母。不同电池分别管理；编辑映射会保留数据集标识。

长循环支持活化结束圈、正式参考圈、终止圈、排除圈及原因。质量仅在用户勾选确认且输入有效 mg 数值后用于比容量换算，原始容量不变。多电池质量不同时应分别选择处理。

倍率支持已有倍率列，或经确认的电流、质量和 1 C 基准换算；也可启用手动阶段表。阶段表可编辑倍率、起止原始圈和备注。统计口径可选末 N 圈，恢复阶段必须在初始阶段之后且倍率、容量类型、统计口径一致。输入变化会使旧结果失效。

界面是本地快速预览。导出使用真实 Origin 模板，默认保留自定义模板样式；坐标范围只有明确勾选时重算。双轴需要至少两图层模板，单独 inset 使用第二层，同时双轴和 inset 使用第三层。模板决定各层位置及尺寸；内置单层模板不能用于多层导出。

默认只发布 `Cycling_Analysis.opju` / `Raw_Data.xlsx` / `Cycling_Results.xlsx`，或 `Rate_Analysis.opju` / `Raw_Data.xlsx` / `Rate_Results.xlsx`。运行参数、源哈希和映射写入工作簿/工程元数据，临时文件不进入结果目录。Origin 在专属后台任务中串行运行，提供真实阶段进度和协作取消。

## 重复电池与统计绘图

“绘图内容”可选择原始圈容量、保持率、重复电池均值；倍率工作区提供各阶段统计容量、阶段归一化保持率及重复电池阶段统计。按用户最新要求，预览和 Origin 均不绘制误差棒。预览、结果 Excel 的 `Plot_Data` 和 Origin 使用同一绘图计划。

重复电池以相同样品名、不同电池编号识别。循环图只合并相同原始圈号，不插值或补齐缺失圈；同一样品/电池/圈出现重复来源会报错。标准差采用样本标准差（ddof=1）；仅一颗电池时保留 NaN，不绘制零误差棒。表中记录有效数量、缺失数量、参与电池与来源 ID。

倍率统计图保留阶段序号和倍率，返回同一倍率仍是独立阶段。重复电池阶段图明确按阶段序号对齐，各电池同阶段倍率不一致时拒绝合并；不改变原始循环数据。归一化采用各电池自己的指定初始阶段容量及相同统计口径。统计/保持率图暂不与 CE 双轴或活化 inset 组合。

Origin 电池导出仅绑定普通曲线。用户模板本身含 Y 误差棒时，只在新建实例中去掉误差棒，保留主曲线样式和原始模板文件。标准差仅保留在统计表的 `std_capacity` 中，不作为绘图误差列传输。通用模板接口仍保持兼容，其他分析模块不受本次设置影响。

Python API 与界面使用相同入口，例如：

```python
from electrolab.battery_plot import battery_plot_plan
from electrolab.battery_export import export_battery

# data、view、results 沿用上文；输出目录须不存在。
plan = battery_plot_plan([view], results, mode='retention', reference=6)
export_battery([data], [view], results, 'new-cycling-results',
               plot_mode='retention', reference=6)
```

`replicate` 模式须传入至少两颗独立电池；倍率图使用 `stage_mean`、`stage_retention` 或 `stage_replicate`，并向导出传入 `kind='Rate'`。阶段图的 `initial_stage` 与 GUI 中初始阶段设置一致。

### 既有验证记录

真实 NDA 验证为 61,812 条记录、仪器原始 1–1000 圈；实际导出并重新打开 Origin 工程，核对末圈数据和可编辑性。使用明确选择的 cycle_max、CE=charge/discharge，无质量或 C-rate 推断。该协议不是其他实验文件的默认假设。原生双轴及 inset 分别通过两图层模板集成测试；三图层双轴与 inset 的组合尚未单独验收。

倍率恢复计算和工作区使用具有已知结果的合成数据验证，尚缺确认倍率基准的真实倍率文件；重复电池统计亦待真实多电池数据验收。尚未交付导入模板保存、倍率柱状图等剩余绘图变体，以及跨数据集独立主图/inset 编辑器。复杂工步协议与电流短时异常仍须逐仪器验证，不能宣称适配所有新威数据。

长循环与倍率的 TXT/CSV 导入先确认原文件读取起始行（含可选表头），再预览和映射列。起始行由 1 开始，写入导出元数据。同一文件从不同起始行读取时分别保留原始表。

导入文件和计算循环统计时会出现可取消的进度窗口。长循环与倍率共用此流程。多表 Excel 的映射窗口可逐表确认或跳过；当前文件的已选工作表在统计完成后一起加入项目。在进度窗口取消会放弃当前文件并结束本批次，之前已完成的文件仍保留。编辑已有映射时取消重新计算会保留原映射。底层读取器若已开始运行，将在后台结束。

## 复用列映射模板

第一次导入时，确认循环编号、容量、电流等列、单位、数据模式、容量计数协议和库仑效率口径，点击映射窗口顶部的“另存模板”并命名。下次导入同类型的表格，选择模板并点击“应用”，核对后确认导入。长循环与倍率工作区共用本机模板库。

映射按列名匹配，列顺序可以变化。已映射的列缺失或不唯一时，会提示对应列名并保留当前表单。样品名称和电池编号仍取自本次导入或当前输入。通用文本起始行在读取文件前单独确认。模板应用记录及实际使用的映射与统计协议随数据处理历史保存。

“删除”经确认后只移除模板库中的设置。模板保存在 Windows 用户数据目录的 battery-import.sqlite3，独立于 Origin 绘图模板。

## 倍率阶段柱状图

在倍率工作区选择“绘图内容 → 阶段统计容量 · 柱状图”，核对容量类型和阶段统计区间后点击“计算 / 刷新”。横轴为阶段序号，纵轴为该阶段所选循环的容量均值；设置末 N 圈时，柱高采用同一统计区间。绘图数据表列出倍率、起止圈及单位。返回初始倍率时，恢复阶段仍占独立位置。各样品/电池保留独立系列，仅在图上按阶段序号并列。

使用内置图即可导出原生可编辑的 Origin Column 图。自定义模板应提供对应的柱状图层和足够的曲线绑定位置。Excel 的 Plot_Data 与 Origin 共用阶段统计值。当前版本不绘制误差棒。

## 容量–原始圈号图上的倍率标注

在倍率工作区的“绘图内容”选择“容量–原始圈号 · 标注倍率阶段”，再点击“计算并绘图”。每个阶段显示倍率，恢复到初始倍率时仍有独立标注。标注的横坐标位于该阶段可见数据的原始圈号区间中点，纵坐标根据可见容量确定。

多电池叠加时仅在阶段编号、起止圈及倍率一致时共用标注。计划不同的电池可单独标注，或用普通容量曲线叠加。使用 Inset 时，标注依据主图中的可见容量点。导出的 Rate_Results.xlsx 增加 Stage_Labels 工作表，记录原始阶段边界、倍率、文字与绘图位置。Origin 中的标注为独立文字对象，可编辑及移动。固定范围的模板需要自行确认标注位置是否在视野内。

倍率恢复率使用界面确认的相对和绝对倍率容差，以初始阶段倍率为基准。结果表中的初始统计容量、恢复统计容量分别是恢复率计算的分母和分子。指定缺失的阶段时会列出该电池可选的阶段编号；某阶段有效循环少于指定末 N 圈时需调整统计口径。统计直接使用原始圈号区间内的有效记录，允许圈号有间隔。

## 新威文件的圈号和容量口径

导入时默认保留仪器圈号。在「编辑映射」可以修改圈的起点、每个工步的容量累计方式和效率分子分母。一个测量圈内可能包含重复充放电工步，同一文件按先充后放重组后，圈数可能与仪器圈号数量不同。与 BTSDA 对比时应同时核对这三项。已知当前文件的活性质量时，预览会显示比容量。倍率基准尚未提供时仍可查看容量随循环号的变化。

NDAX 导入对话框如果提示解析库发生插值，表示部分时间或容量来自库的重建。可以取消导入并改用 BTSDA 的循环统计工作表，也可确认后继续。提示会保存在导出历史。
