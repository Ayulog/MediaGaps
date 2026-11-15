# MediaGaps

MoviePilot V3 的 Emby 库存核对插件，按 V0.10 规格开发。面向单个超级用户、单台 Emby，跨库合并 STRM 与本地视频，任一有效版本即拥有。无需 Premiere 或 Webhook。

**当前为 0.4.0 个人使用预览版。** 已提供 V3 仓库结构、预构建 Vue 全页、库存读取和领域计算、忽略与待办、计划与确认台账、轮询/对账、元数据缓存、疑点清单和旧报告代清理。本机 MoviePilot 3.2.6、Emby 4.10.2.0 已完成完整库存遍历、TMDB 队列、报告核验和双遍目标复查；普通补缺/洗版流程已按适配层合同开放，真实首次使用结果以 action 台账和诊断包为准。详见 [完整扫描与报告核验](docs/REPORT-VALIDATION.md) 和 [开发状态](docs/STATUS.md)。

本地开发（未发布）：0.4.0 前端重写为“媒体缺口 / 已忽略 / 扫描与设置”三 Tab，首屏直接展示缺口，支持实时搜索、状态/类型筛选、同剧多季聚合、网格/列表、Shift 多选、批量补缺/洗版/忽略、卡片快捷 MP 订阅/搜索/详情；125 项离线测试、Vue 类型检查、Vite 构建和 CSS 检查通过。前端产物已同步到本机安装目录；线上插件库尚未执行清理。

**订阅创建在用户明确确认后开放。** 普通电影补缺、电视剧季级补缺和洗版由适配层合同自动判定；`selected_only`、`frozen_current` 仍单独标记不可用，绝不静默扩大。确认、幂等、目标锁、UNKNOWN 核对和“已检测到匹配订阅≠本次创建”的归因规则已覆盖。

## 当前能力

- 侧栏全页入口、库存卡片、季集格、证据、诊断、待办、忽略规则、设置和任务控制。
- 显式启动只读基线扫描，复用 MP 配置的唯一 Emby 和宿主 TMDB 通道，不另填凭据。
- 增量轮询（MinDateLastSaved + 重叠窗口）生成脏目标；周期对账每 7 天执行完整两遍复查；静默时段和请求预算可配置。
- 持久元数据缓存（电影/合集/剧/季 TTL），失败不清空旧成功缓存；旧报告代清理保护规则、待办、计划、动作和 UNKNOWN。
- 只读疑点清单把身份/编号诊断按根因合并，提供 Item、季集、TMDB 和修正建议，不写回 Emby。
- STRM、跨库多版本、多个 Series Item、可靠跨集区间归并；身份、编号异常保守降级；IMDb/TVDB 仅通过宿主唯一投影转换为 TMDB，失败保留诊断。
- 插件专有数据库保存分项库存与同代报告；schema 1→2 迁移保留原数据，读取失败保留旧报告。
- “复查待核实目标”按全部相关库做两遍一致性读取，并核对权限和库拓扑；证据完整的目标可以判定确定缺口。见 [目标复查说明](docs/TARGET-RECHECK.md)。
- 订阅计划消费、固定授权、幂等、目标互斥、UNKNOWN 恢复、订阅覆盖 C 和目标级预检已接入；计划绑定 scope/policy 修订，离散选集与冻结当前范围仍标记不可用，不通过 note 伪造进度。
- 订阅核对可读取宿主完成历史，但历史存在本身不证明本次创建或取消。
- 设置 PUT、待办 PATCH、诊断类型忽略、版本数按需读取、action 取消未发/只读核对和运行健康页已接入。

尚未完成：真实订阅创建现场 POC 与可信创建归因、精确选集/冻结当前范围宿主合同，以及真实库的报告 P95、预检批次耗时和 Windows 中断恢复验收。合成 10 万 Item 基线见 [性能记录](docs/PERFORMANCE.md)。冷启动会按 25/50/75% 元数据进度发布部分报告；已有完整报告刷新时继续显示旧报告和任务进度。详见 [开发状态](docs/STATUS.md)。

## 仓库结构

```text
plugins.v3/mediagaps/    后端与预构建 dist/assets
frontend/mediagaps/     Vue / TypeScript 源码与锁文件
tests/v3/mediagaps/     冻结夹具、服务、权限边界与恢复测试
docs/                  规格文字、源码核对与开发状态
scripts/               检查、源码探测与可复现打包
package.v3.json        V3 插件索引（release=false）
```

## 上传 GitHub

本地分支为 main，尚未配置远程地址。先在本人 GitHub 创建空仓库，然后在本目录执行（替换实际地址）：

```powershell
git add .
git commit -m "feat: add MediaGaps development preview"
git remote add origin https://github.com/你的账号/你的仓库.git
git push -u origin main
```

若已存在初始提交，跳过重复提交。不要勾选 GitHub 的初始化 README。原始 Word、凭据、运行数据库、日志、依赖目录不入库。许可证尚未指定，发布前由项目所有者决定。

## MoviePilot 安装验证

索引暂限定 >=3.2.5,<3.2.7，表示适配目标，不代表完整现场认证。本机 v3.2.6 已通过宿主本地插件仓入口安装预览，未改动宿主源码。

1. 将上传后的 GitHub 仓库地址加入 MoviePilot 插件仓列表，刷新市场，找到 MediaGaps 安装。私有仓库需依宿主支持的访问方式处理。
2. 在配置页启用插件，刷新宿主页面，在订阅分组找到 MediaGaps。
3. 检查运行健康，再显式开始扫描。首次不自动扫库、不创建订阅。
4. 先用小规模媒体库验证 STRM、本地、多版本与跨集样本，再扩大规模。

本地仓流程已实测：设定 → 高级设置 → 实验室 → 本地插件仓库路径，填入本仓库绝对路径，再从插件市场安装。GitHub 远程仓安装流程仍待验证。失败时记录脱敏错误，不把凭据或 STRM 地址放进 GitHub Issue。

升级前停止插件并备份其专有数据；回滚仅还原插件代码及兼容数据，不能删除或撤销 MP 业务订阅。当前数据 schema 为 1；未知 schema 会保留数据并拒绝启动。未决 RUNNING 在恢复时转 UNKNOWN，不重发。

## 开发与验证

使用 MoviePilot 自带 Python 运行测试，无须为插件增加运行依赖。示例路径按本机环境填写：

```powershell
& 'C:/Apps/MoviePilot-V3/runtime/venv/Scripts/python.exe' -m unittest discover -s tests/v3/mediagaps -v
& 'C:/Apps/MoviePilot-V3/runtime/venv/Scripts/python.exe' scripts/check_release.py
& 'C:/Apps/MoviePilot-V3/runtime/venv/Scripts/python.exe' scripts/package.py
```

前端开发需要 Node 22+ 和 pnpm 11.25.0，在 frontend/mediagaps 中运行：

```powershell
pnpm install --frozen-lockfile --ignore-scripts
pnpm run build
pnpm run check:css
```

用户从插件仓安装时使用已提交的前端产物，无需 Node。打包脚本生成的是可上传 GitHub 的仓库归档，不是宿主已验证的 Release 安装包。

参考：[V3 开发指南](https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Plugin_Development.md)、[仓库指南](https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Repository_Guide.md)。
