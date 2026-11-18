# MediaGaps 0.4.1 交接与升级

- 日期：2026-11-16
- 状态：已开发、已构建、离线验证通过；个人使用预览版，`release=false`
- 适配目标：Windows MoviePilot 3.2.6、Emby 4.10.2.0
- 本轮没有访问用户本机，不要沿用旧交接中“安装目录已同步”的表述。

## 安装

直接使用 `MediaGaps-0.4.1-plugin.zip`，已包含生产前端。

1. 停止/重载前保留当前插件专有数据库及配置备份。
2. 解压，把 `mediagaps/` 覆盖到当前 MoviePilot 的 `app/plugins/mediagaps`。
3. 上一版提供的目录是 `C:/Apps/MoviePilot-V3/server/MoviePilot-V3/app/plugins/mediagaps`，如安装位置变更，以实际路径为准。
4. 重载 MediaGaps 并刷新页面。若仍显示 0.4.0，使用 `Ctrl+Shift+R`。
5. 已有报告直接继续使用；本版会建立并复用新的本地目录快照。尚无报告时点击“首次扫描”。

无需 Node、pnpm、Python 安装命令或重新运行开发测试。升级不要求清理旧库或重新建立库存基线。代码包不包含运行数据库、真实诊断包或用户截图。

首次升级还没有 0.4.1 目录快照时会进行一次本地构建；后续重启可直接恢复。全库首次扫描及两遍缺失确认仍在后台进行，不承诺扫描瞬间完成。

## 页面约定

插件内部不做常驻侧栏。顶部搜索/常用筛选/双向排序，更多筛选向下展开；保留“媒体缺口 / 已忽略 / 扫描与设置”三个横向 Tab。宿主菜单中 MediaGaps 的导航入口继续保留。

默认展示待补缺，同剧多季合并；首批 48 项，继续加载每次 48 项。计数、全选与当前合并方式一致。电影单片使用真实电影行。完整率未知不能以 0 参与区间筛选。

预览缓存只在明确用户身份下启用，有容量/数量/时效边界且禁用业务操作；完整报告读成功才可选择、订阅和忽略。不要将预览数量当作完整筛选数量。

## 订阅约定

用户点击即执行，无额外计划确认弹窗。批量每批 20 个目标串行发送，每批幂等键；逐项结果保留。读取旧请求未结束时，动作完成后的刷新排到旧读之后，保证取得新状态。

来源、类型、媒体 ID、季号共同确定目标。电视剧仍按季订阅/追更；`selected_only/frozen_current` 不可用。不要用 note 或缺集显示伪装宿主的选集语义。

已有范围/模式不一致时明确返回冲突，保留现有订阅。UNKNOWN 不自动重发，需从宿主事实核对；最近结果可通过 quick-actions 接口或诊断查看。`exist_ok=True` 是宿主失败通知控制，不是幂等实现。普通补缺/洗版显式区分 `best_version=0/1`。

## 后台约定

- 初始化不发上游读取；catalog worker 独立后台同步订阅。读报告失败保留最后成功数据。
- runtime token 对停用、重载与迟到结果隔离；不要让旧 worker 用旧锁执行新实例服务。
- baseline 显式开始；成功后衔接一次两遍目标复查，失败退避。浏览页面不会启动新的 baseline 或创建订阅。
- 元数据 TTL 在下一次手动/周期复查检查，不能为了到期检查再增加频繁全库扫描。
- 缓存容量增量维护，避免每写一条读取全部缓存。
- 默认失败退避 15 分钟至 6 小时；只有元数据失败时优先只重试失败元数据。
- 空待公布季、旧任务错误和进度不得重新带入新任务。轮询保留完整复查时间，消费 dirty 时保留扫描期间新 revision。

## 关键文件

| 范围 | 文件 |
|---|---|
| 生命周期与调度接线 | `plugins.v3/mediagaps/__init__.py` |
| 持久目录和快速订阅 API | `plugins.v3/mediagaps/api.py` |
| 订阅快照/覆盖 | `services/coverage.py` |
| 幂等、目标锁、逐项记录 | `services/quick_actions.py` |
| 扫描、复查、退避、缓存 | `services/scanning.py`、`recheck.py`、`schedule.py`、`cache.py` |
| 页面/过滤与排序/预览/刷新时序 | `frontend/mediagaps/src/AppPage.vue`、`catalog.ts`、`catalog-cache.ts`、`refresh-coordinator.ts` |
| 前端 API 解包和超时 | `frontend/mediagaps/src/api.ts` |
| 版本与打包 | `package.v3.json`、前端 package.json、`scripts/package*.py` |

后端新增回归：`test_scan_performance.py`、`test_api_v041.py`、`test_startup_v041.py`。前端回归：`test-catalog.mjs`、`test-component.mjs`、`test-app-dom.mjs`。

## 验证与发布状态

后端 170 项、前端逻辑/组件 23 项、挂载 DOM 5 个场景通过；类型、构建、CSS、发布结构和当前资源依赖图通过。目录性能对照及局限见 `PERFORMANCE-0.4.1.md`。

历史 hashed chunks 为缓存入口兼容而保留，不能用 dist 中所有文件总量计算首次下载量。当前入口的全部本地依赖通过存在性检查。最终版本号在插件类、仓库索引、前端包和页面中为 0.4.1。

GitHub Actions 的检查与打包工作流已更新但未远程运行。未配置/推送远端，不宣称已发布。交付的源码包可用于个人仓库后续维护。

如常规使用仍慢，可直接导出“扫描与设置 → 高级诊断与报告核验 → 诊断包”。新诊断包含 startup_timings、目录缓存来源、后台订阅读取、scan_retry 与 quick 结果；不要依据缺少 startup 的旧日志估算本次重启时间。
