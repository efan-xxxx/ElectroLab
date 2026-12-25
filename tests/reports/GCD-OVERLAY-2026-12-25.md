# 0.5.0 多圈充放电对比与导出

测试环境为 Windows 10 x64、Python 3.12.4、PyInstaller 6.16.0、Origin 2024、originpro 1.1.15、NewareNDA 2026.6.11。真实文件、导出工程、界面截图和日志仅在本机 tests/artifacts/ 中保存。

| 检查 | 结果 |
| --- | --- |
| 本地自动化回归 | 119 通过、19 跳过，另有两条 BTSDA 工作簿样式警告。见 gcd-regression.txt |
| 公开副本 | 95 通过、43 跳过。未携带私有文件和本地验收产物，未启用真实 Origin 测试 |
| 真实新威 NDA | 61,812 条记录、1,000 圈。选取第 1、500、1000 圈，得到六条充放电曲线，源文件 SHA-256 不变。预览见 gcd-overlay.png |
| 真实 Origin | 4 项通过。检查多圈 OPJU 重开、图层六条曲线、工作表的容量及电压、各曲线关联数据集首点、图轴编辑另存和 Excel 点表。另复测原有长循环、倍率和仅容量导出。见 gcd-origin-final.txt |
| 合成数据 | 验证非连续圈号、用户输入顺序、缺失电压断点、静置、单支路、排除圈、源文件变化、界面失效和导出失败重试 |
| Windows 便携版 | 在临时中文空格路径启动，模拟 Origin 不可用。核对三圈六条曲线、CV、TXT、CSV 与只读校验。见 gcd-portable.txt |

已知限制

- 真实 Origin 通过源码环境调用。退出实例时有 0x800706be 和 0x800706ba 诊断，调用位置均为 originpro 的 Exit，pytest 进程正常返回。此次未重测 Windows 11、便携版真实 Origin 联动或用户的自定义模板。
- 多圈原生导出用 NDA 验证。NDAX 已覆盖记录分圈和预览，未验证完整的多圈 OPJU 导出。没有逐点电压的统计表不能生成充放电曲线。
- Windows 构建报告可选依赖 OpenGL、jinja2 与 scipy.special._cdflib 的警告。已验收的便携 ZIP SHA-256 为 325AE9A5A868AE14A461DB499E69547A30DBEE85E6AA17D301580AF5B7F7DF9D。

合成测试可用 `python -m pytest tests/test_trace_overlay.py` 运行。真实用例需设置 ELECTROLAB_TEST_ORIGIN=1 和 ELECTROLAB_BATTERY_TEST_FILE，后者指向带上述采集结构的本地 NDA。测试会在独立 Origin 实例内创建、重开并另存工程。
