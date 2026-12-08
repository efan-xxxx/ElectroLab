# XRD 模板工作站 · 0.2.0

## 第一次绘图

1. 打开顶部 **模板库 → 导入模板**。可一次加入多个 OTP、OTPU 或 OPJU。库中保存原文件的字节副本、路径和 SHA-256。可搜索名称或分类，修改名称与分类，收藏、移除库内副本或指定模块默认模板。单击 **选用** 后由 Origin 读取图页与图层结构，并生成第一页缩略图。
2. 拖入 TXT/CSV，或点击 **导入数据**。在右侧选择文件、X/Y 列和样品名。在“原始数据”中核对数值，在“本地快速预览”中通过滚轮缩放和拖动检查原始曲线。
3. 只有一条曲线时可直接 **应用模板**。需要叠加时，逐一选择文件和数据列，设置目标图层、曲线序号，再点击 **添加 / 更新曲线映射**。相同目标会替换清单中的旧条目。清单非空时，应用的是清单中已经确认的映射。高级设置可指定工作表分组，组内多个绑定依次占用一对 X/Y 列。
4. 点击 **应用模板**。Origin 完成后会自动打开“Origin 实际效果”，滚轮可缩放，拖动可平移。“运行结果”显示本次映射与完整运行记录。确认后点击顶部 **导出**，选择父目录。应用会复制刚刚预览的工程、图像与记录，关闭工作区前请导出所需结果。
5. 散点、线型、页面比例、图层位置、刻度、图例和注释由模板控制。高级面板中的本地曲线样式仅作用于快速预览及内置兼容模式。模板保存的坐标范围可能截去新数据，需要重算时可显式勾选“按数据重算轴范围”。

## 图形模板与工程模板

OTP/OTPU 使用 `op.new_graph(template=...)` 实例化，在指定图层中用 `add_plot(type="?")` 让 Origin 决定绘图类型。已有曲线通过 `change_data` 重新绑定。OPJU 在临时目录打开工程副本，保留源工程内的工作表、图形、布局与其他页面，创建新的数据表并将指定图页的曲线指向新数据。最终另存为新的 OPJU。

图页、图层及曲线编号均从 1 开始。每次实例化导出一个指定图页，其他图页仍随 OPJU 保存并保留原有数据。在所选图页中，每条已有曲线都须明确映射，包括 inset 图层中的曲线。要给放大图绑定同一样品，再增加一条针对该图层的映射即可。新增曲线必须连续编号。当前实现面向二维 XY 数据；矩阵、三维图、误差列、特殊仪器格式或依赖外部链接的工程需另行适配。复杂项目应使用受信任且可独立打开的模板。

位图可设置像素宽度及 300/600/1200 DPI，纵横比沿用模板。除用于预览的 PNG，还可选择 TIFF、PDF、SVG 或全部格式。矢量输出保留模板页面尺寸。Mock 模式产生带标识的测试记录。

## 批量与复现

选择一个代表性样品，配置模板和列映射，再点击顶部“批量处理”。选择同一列结构的文件，每个文件独立套用这组映射并产生一个结果目录。批次成功后一次性发布。同一张图中叠加多个文件请使用右侧映射清单。表头处理方式由代表性映射决定。批量样品的名称取自各文件名。

`run.json` 保存模板 ID、原路径与哈希，数据来源及哈希、处理步骤、列号基准、样品信息、工作表分组、图层与曲线目标、真实 Origin 工作表引用、版本与输出参数。文件中映射的原始数据列号从 0 开始，GUI 与下列 CLI 配方从 1 开始。

## CLI 与 Python API

```powershell
python -m electrolab template-import my-layout.otpu --category XRD
python -m electrolab template-list
python -m electrolab template-render recipe.json result-folder
```

将导入返回的模板 ID 填入配方。相对数据路径相对于配方文件。输出目录须为新目录。

```json
{
  "template": "填入模板ID",
  "bindings": [
    {"file": "sample.csv", "x": 1, "y": 2, "sample": "Sample A", "layer": 1, "slot": 1, "sheet": "Patterns"}
  ],
  "options": {"graph": 1, "formats": ["png", "pdf"], "width": 1800, "dpi": 600, "rescale": false}
}
```

Python 插件可复用 `TemplateLibrary`、`Binding`、`render_template`、`inspect_template` 和 `batch_templates`。用户库位于 `%LOCALAPPDATA%\ElectroLab Studio\templates\library.sqlite3`。项目名称、当前映射编辑区及未导出的预览仅在本次会话保留。

API 参考：[Origin 图页与工程](https://docs.originlab.com/originpro/namespaceoriginpro_1_1project.html)、[曲线数据替换](https://docs.originlab.com/originpro/classoriginpro_1_1graph_1_1Plot.html)、[Origin 图像导出](https://docs.originlab.com/labtalk/guide/exporting-graphs/)。
