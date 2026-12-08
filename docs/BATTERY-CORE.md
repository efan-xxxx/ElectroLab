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
