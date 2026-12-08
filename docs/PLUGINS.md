# 插件开发

用常规 Python 包分发扩展。在接入前按 `electrolab.contracts` 的协议提供实现，并为每个插件分配稳定 ID。

| 入口点分组 | 协议 | 行为 |
| --- | --- | --- |
| electrolab.importers | DataImporter | `matches(path)` 判断文件类型，`read(path, **options)` 读取并返回带来源信息的数据 |
| electrolab.analysis | AnalysisPlugin | `run(data, **parameters)` 计算结果 |
| electrolab.templates | PlotTemplate | `build(**parameters)` 生成 PlotStyle |
| electrolab.backends | PlotBackend | `export(data, style, directory)` 向工作流提供的临时目录写入新产物并返回可序列化元数据 |

在扩展包中放置 `examples/plugins/peak_readout.py` 的内容作为 `peak_readout.py`，并在该包的 pyproject.toml 声明入口：

```toml
[project.entry-points."electrolab.analysis"]
observed-maximum = "peak_readout:PeakReadout"
```

入口应指向零参数工厂。安装后，可从 Python 发现并调用：

```python
from pathlib import Path
from electrolab.contracts import load_plugins
from electrolab.model import ColumnMapping
from electrolab.workflow import load_xrd

curve = load_xrd(Path("examples/synthetic_xrd.csv"), ColumnMapping(0, 1))
plugin = load_plugins("analysis")["observed-maximum"]
assert plugin.run(curve)["x"] == 28
```

桌面版从 `%LOCALAPPDATA%\ElectroLab Studio\plugins` 发现扩展。可直接将 `examples/plugins` 的内容复制到该目录，包括模块与配套的 `.dist-info` 文件夹。导入数据后打开“分析插件”菜单即可运行示例并在底部查看结果。扩展包也可以由开发者用 pip 的 `--target` 安装到该目录。纯 Python 扩展可直接复用内置依赖，额外的二进制扩展须匹配 CPython 3.12 和 Windows x64。插件在应用进程中运行，应仅安装受信任的包。分析插件应保存方法、单位、参数、处理历史及排除原因，使用合成已知结果做单元测试，避免直接操作 Origin。
