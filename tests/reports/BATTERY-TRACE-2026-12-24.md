# 0.5.0 单圈充放电预览验收

环境为 Windows 10 x64 19045、Python 3.12.4、PyInstaller 6.16.0、NewareNDA 2026.6.11、Origin 2024、originpro 1.1.15。测试用户数据及仪器原件仅在本机使用。以下文件名均相对于 tests/artifacts/。

| 检查 | 结果 |
| --- | --- |
| 全量 pytest | 117 通过、18 跳过。两个 openpyxl 警告涉及 BTSDA 工作簿默认样式。见 battery-trace-final.txt |
| 原始 NDA | 61,812 条、1,000 圈。主图鼠标点选第 500 圈，充放电各 31 条，逐点核对容量、电压和记录号。插图点选第 3 圈，表格跳转第 1,000 圈。源文件 SHA-256 不变。第 500 圈 Windows 截图见 battery-trace.png |
| 两颗倍率电池 | 两份 33 圈 NDA，分别核对第 33 圈所有充放电点，质量 0.812 和 0.94 mg 的主图与各自数据对应 |
| 公开 NDAX | 108,563 条，保留仪器编号为 44 圈，充电起圈为 54 圈。逐圈核对工步最大值之和及仪器编号，含静置的总条数与解码结果一致。保留解析库插值提示 |
| BTSDA 对照 | 1,000 圈 NDA 和重新分圈的 54 圈 NDAX 逐圈核对容量及效率，沿用原测试容差。电压点与 NewareNDA 解码值对照，尚无独立 BTSDA 逐点电压对照 |
| 合成记录 | 电池交错、部分圈、容量回零、静置、缺失电压、mV 转 V、手动指定单位、切换来源和移除。长循环及倍率均验证自动恢复均值和手选均值的差异 |
| 真实 Origin | 3 项通过。长循环、倍率及仅容量工程重开、改轴标题、另存成功。退出工具实例时仍有 Windows RPC 0x800706be，pytest 返回码为 0。见 battery-trace-origin-final.txt |
| Windows 便携包 | 首次检测发现自动恢复重复电池均值后单颗电池无法画图。修正后重建，工作区外中文空格路径启动、模拟 Origin 不可用、真实 NDA、500 → 501 圈、CV、TXT/CSV 均通过，两次解压目录均已清理。见 battery-trace-portable-final.txt |

ZIP SHA-256 为 E773563F65C30D3B38299F6AA5E658342FE2EB5A5327C0DBBFFE71972C720149。构建日志 battery-trace-build.txt 中包含 OpenGL、jinja2、scipy.special._cdflib 的依赖警告。本轮未在 Windows 11 或便携包连接真实 Origin 的组合下重测。单圈详情仅在本地查看，尚未加入 OPJU。
