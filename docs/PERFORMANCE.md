# 性能与 10 万 Item 基线

日期：2026-11-13。环境：本机 Windows，MoviePilot 虚拟环境 Python 3.14.7，SQLite 插件专有库。结果来自 `scripts/benchmark_100k.py` 的合成数据，不是用户媒体库或现场 POC 结论。

| 项目 | 结果 |
|---|---|
| Item 数 | 100,000 个 Movie |
| 单事务写入 | 70.0 s |
| 分页读取（1000/页） | 1.4 s |
| `build_inventory` | 3.1 s |
| 峰值内存 | 254.8 MiB |
| 数据库文件 | 24.4 MiB |
| 拥有单元 | 100,000 |

解释与边界：

- 峰值 254.8 MiB 接近规格建议的 256 MiB 上限，未包含宿主进程、TMDB 和报告分组构建；不能据此承诺现场内存预算。
- 写入使用单个 SQLite 事务，是测试夹具路径，不代表周期轮询的写放大。
- 报告列表 P95、Item 随机反查 P95、预检批次耗时和 Windows 中断恢复仍需在真实库上按 POC-10 记录。
- 增加副本、真实 Metadata JSON 和多个 Series Item 会增加内存；生产扫描没有把 10 万 Item 全部放入一个 JSON 文档。
