# MediaGaps 0.4.0 交接说明

- 日期：2026-11-15
- 版本：0.4.0（个人使用预览版，`release=false`）
- 目标环境：Windows MoviePilot 3.2.6，Emby 4.10.2.0
- 前端：`frontend/mediagaps/src/AppPage.vue` 已按 `docs/TASK-SPEC-0.4.0.md` 重写
- 后端：125 项测试通过；新增 catalog / quick-subscribe / 批量忽略接口保持不变

## 1. 交付物

- `dist/MediaGaps-0.4.0-plugin.zip`：MoviePilot 手动安装包（含预构建前端）
- `dist/MediaGaps-0.4.0-repository.zip`：完整源码、测试、脚本和文档
- `dist/*.sha256`：对应 SHA256
- `docs/PROGRESS-0.4.0.md`：本轮实现与验证记录

## 2. 前端已实现

### 三 Tab
1. **媒体缺口**（默认首屏）：统计条 + 搜索/筛选/排序/视图 + 卡片或紧凑列表 + 浮动批量栏。
2. **已忽略**：搜索、类型筛选、多选、单条/批量恢复。
3. **扫描与设置**：扫描任务进度与控制、插件设置、底部折叠的高级诊断/报告核验/疑点/清理/诊断包。

已删除旧的 9 Tab、计划确认弹窗、风险复选框、审计横幅和“订阅创建关闭”等主流程干扰。

### 媒体缺口工作台
- 基于 `GET /v1/reports/catalog` 全量轻量数据做前端实时过滤。
- 搜索：片名、TMDB ID、年份、子电影标题。
- 状态胶囊：待补缺（默认）、全部缺口、已订阅中、含待核实、已完整/可洗版、全部，并显示实时数量。
- 类型筛选、同剧多季合并（默认开）、缺失最多/完整率/年份/标题排序、网格/列表切换。
- 卡片/列表外层复选框、Shift 连选、全选当前筛选、反选、清空。
- 底部浮动批量栏：批量补缺、批量洗版、批量忽略、取消选择。
- 卡片直接展示缺失电影名或缺失集号（连续集号格式化为 `E05-E08`），并提供：
  - 一键补缺 → `POST /v1/quick-subscribe`
  - MP 订阅 → 宿主 `nativeSubscribe`，失败回退 quick-subscribe
  - MP 搜索 → `sdk.resources.search`，回退 `sdk.navigation.push` / `#/resource`
  - 管理订阅 / 立即搜索 → 宿主 `subscriptionManager`
  - 详情、忽略
- 操作完成原地刷新 + Toast，不切换 Tab、不重置筛选或滚动位置。

### 详情弹窗
- 电影合集：逐部电影状态、勾选、批量补缺/洗版、单部一键订阅/MP 订阅/MP 搜索/MP 详情/忽略。
- 电视剧单季：单集状态、日期门槛、按需读取 Emby 版本；顶部一键订阅本季/洗版/MP 订阅/MP 搜索/MP 详情。
- 同剧多季卡片：季标签，可进入单季详情或整剧补缺。

### 设置与诊断
- 扫描任务：刷新缺口、全库复查、轮询、暂停/继续/取消。
- 插件参数：订阅开关、包含特别篇、时区、缓冲、分页/RPM、轮询、静默时段、证据时效、缓存/保留代、计划 TTL、幂等保留。
- 高级折叠：导出诊断包、清理旧报告代、报告核验、疑点清单。

## 3. 构建与验证

```powershell
$env:PYTHONPATH="."
& "C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe" -m unittest discover -s tests/v3/mediagaps -p "test_*.py"
# 125 tests OK

$env:ELECTRON_RUN_AS_NODE="1"
& "C:\Apps\DeepSeek Harness\DeepSeek Harness.exe" node_modules/vue-tsc/bin/vue-tsc.js --noEmit
& "C:\Apps\DeepSeek Harness\DeepSeek Harness.exe" node_modules/vite/bin/vite.js build
& "C:\Apps\DeepSeek Harness\DeepSeek Harness.exe" scripts/check-css.mjs
# TSC / Vite / Federation CSS scope 全部通过

& "C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe" scripts/check_release.py
```

实机接口验证（宿主 API token）：

- 插件 `health` 版本 **0.4.0**，`startup_error` 为空。
- `GET /v1/reports/catalog`：2,590 个分组，actionable 323。
- 页面 `/api/v1/plugin/page/MediaGaps` 200。
- quick-subscribe 幂等路径已验证；`create_quick` 已传入 `exist_ok=True`，避免重复创建。

## 4. 当前本机状态说明

- 当前活动报告：`2dd2885a330841308a11204acbbe602b`
- 已有真实订阅：
  - `伊丽莎白：黄金时代`：MP 订阅 ID 117
  - `外星+人2`：MP 订阅 ID 118
- 旧 action 仍保留 `UNKNOWN/RECONCILING` 审计状态；这是宿主没有可靠创建回执的保守记录，不代表订阅不存在。
- `角斗士2` 的旧 action 仍是 UNKNOWN；需要用户自行在 MP 订阅页确认，插件不会自动重发。

## 5. 安装/升级

1. 解压 `MediaGaps-0.4.0-plugin.zip`。
2. 将 `mediagaps/` 覆盖到：
   `C:\Apps\MoviePilot-V3\server\MoviePilot-V3\app\plugins\mediagaps`
3. 插件管理重载 MediaGaps。
4. 打开 `http://127.0.0.1:3000/#/plugin-app/MediaGaps/main?` 后按 `Ctrl+Shift+R` 强制刷新。

本机安装目录已同步，通常只需刷新页面。

## 6. 已知限制

- `selected_only` / `frozen_current` 仍不可用；普通补缺、`follow_season` 和洗版可用。
- 原生详情依赖宿主 SDK；没有 SDK 时回退 TMDB 页面。
- `quick-subscribe` 是用户点击即创建（不再走计划确认），这是 0.4.0 明确的功能改变。
- 真实订阅归因仍由宿主回执能力决定；UNKNOWN 不会自动重试。
- GitHub 远端仍未配置，未推送。

## 7. 出问题

运行健康 → 导出诊断包；或在设置页底部“高级诊断与报告核验”导出。日志位置：
`C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\logs\plugins\mediagaps.log`
