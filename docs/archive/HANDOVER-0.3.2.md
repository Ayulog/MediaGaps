# MediaGaps 0.3.2 交接说明

- 交接日期：2026-11-15
- 插件版本：0.3.2（个人使用预览版，`package.v3.json` 中 `release=false`）
- 需求基线：V0.10
- 目标环境：Windows MoviePilot 3.2.6，单台 Emby 4.10.2.0
- 代码状态：本版有本地 Git 提交和 tag `v0.3.2`；真正的 GitHub 远端仍未配置，**尚未推送**；原因见第 10 节

## 1. 交付物

| 文件 | 说明 |
|---|---|
| `dist/MediaGaps-0.3.2-plugin.zip` | MoviePilot 手动安装包，含预构建前端 `dist` |
| `dist/MediaGaps-0.3.2-repository.zip` | 完整源码、测试、脚本、文档和交接说明 |
| `dist/*.sha256` | 两个包的 SHA256 |
| `docs/HANDOVER-0.3.2.md` | 本文档 |
| `plugins.v3/mediagaps/` | 插件源码与预构建前端 |

安装包 SHA256 以 `dist/MediaGaps-0.3.2-plugin.zip.sha256` 为准；仓库包同理。

## 2. 当前本机运行状态

- 插件已加载并验证为 **0.3.2**，`startup_error` 为空。
- 当前活动报告：`2dd2885a330841308a11204acbbe602b`。
- 全局两遍复查证据完成时间：`2026-11-15 22:48:10 +08:00`，在 3 天有效窗口内。
- 当前没有 QUEUED/RUNNING/PAUSED 扫描任务。
- 当前没有排队/待发送的订阅动作。
- 已创建一个真实订阅，属于用户明确在页面确认后的测试：
  - 动作 ID：`96be4fb5d486443d86476ddcd2f301db`
  - 目标：电影 `外星+人2`，TMDB `626412`
  - MP 宿主订阅 ID：**117**
  - 动作状态：`RECONCILING / UNKNOWN`
  - 原因：MoviePilot 3.2.6 新增订阅没有可靠的“本次创建”回执；插件检测到匹配订阅后保守保留 UNKNOWN 和目标锁，不自动重发。
  - 结论：**订阅 117 已创建**；`UNKNOWN` 是归因状态，不是失败。
- `外星+人2` 的另一部目标 `伊丽莎白：黄金时代` 未确认，因此没有为它创建动作。

## 3. 安装/升级

### 已有安装

1. 将 `MediaGaps-0.3.2-plugin.zip` 解压。
2. 把其中的 `mediagaps/` 目录覆盖到 MoviePilot 的插件目录：
   `C:\Apps\MoviePilot-V3\server\MoviePilot-V3\app\plugins\mediagaps`
3. 在 MoviePilot 插件管理页重载 MediaGaps。
4. 打开插件页面按 `Ctrl+Shift+R` 强制刷新，确保浏览器拉取 `?v=0.3.2` 的新 remoteEntry。

### 本机现状

本机安装目录已经同步到 0.3.2，并已通过宿主 API 重载；通常只需刷新页面。

### 配置

当前关键配置：

```json
{
  "enabled": true,
  "subscription_enabled": true,
  "emby_page_size": 500,
  "recheck_evidence_minutes": 4320,
  "poll_incremental": true
}
```

`subscription_enabled` 为 true 只表示“允许在用户确认后创建订阅”，不会自动订阅。

## 4. 数据位置与备份

- 插件专有库：
  `C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\plugins\MediaGaps\plugin.db`
- 宿主库：
  `C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\user.db`
- 插件日志：
  `C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\logs\plugins\mediagaps.log`
  宿主会自动轮转为 `mediagaps.log.1` 等，当前单个文件约 3.5 MB。
- 本机备份（不进入 Git/压缩包）：
  - `.test-data/live-backup/20261113/before-0.2.0.db`
  - `.test-data/live-backup/user-before-0.3.0.db`

不要直接编辑 `plugin.db`、`user.db` 或 `subscribe` 表。订阅只能由页面确认后通过适配器创建。

## 5. 日常使用流程

1. 打开 `http://127.0.0.1:3000/#/plugin-app/MediaGaps/main`。
2. 总览看统计；电影与剧集查看分组。
3. 打开分组，勾选目标；点击“准备订阅”。
4. 确认页查看范围、`best_version`、跳过原因；勾选风险后确认。
5. 到“待办与操作”看队列和结果。
6. 结果不明时点“只读核对”；不要自行重复提交同一目标。

## 6. 诊断与日志

- 日志：启动阶段、数据库打开、恢复、扫描阶段、API 耗时、计划/动作关联 ID。
- 页面：运行健康 → **导出诊断包**。
- 接口：`GET /api/v1/plugin/MediaGaps/v1/diagnostics/bundle`（需登录态）。
- 诊断包包含：版本、宿主指纹、脱敏配置、能力、活动报告、任务摘要、计划、动作、最近 200 行插件日志。
- 不含：凭据、STRM 播放地址、完整敏感载荷、宿主业务表内容。
- 常见错误：
  - `STALE_EVIDENCE`：全局复查证据超过 3 天；等待自动复查或点“复查待核实目标”。
  - `QUEUED`：已确认，等待 worker 发送；此时“取消未发项”有效。
  - `UNKNOWN/RECONCILING`：已发送但无法证明创建归因；保留目标锁，不自动重发。
  - `SCOPE_CHANGED`：配置/范围/规则已变化，旧计划或动作需重新确认。
  - 页面 404：先强刷；仍 404 时检查 `remoteEntry.js` 是否请求了已删除的旧 hash，保留 compat 分块可避免。

## 7. 已实现并自动验证

- 库存读取、报告发布、目标两遍复查、否定证据、报告核验。
- 自动发现新 TitleKey/季/集；最后副本消失/重现切换历史跟踪。
- 轮询、周期对账、脏目标复查、增量窗口重复/漂移检测。
- 覆盖 C 活动状态/季/集号范围校验；半季补缺。
- 目标预检、计划授权、确认、幂等、目标锁、并发核对、UNKNOWN 不重发。
- 自动能力判定（已审计宿主合同）；`selected_only`/`frozen_current` 仍不可用。
- 设置、待办、忽略、诊断包、清理。
- 121 项离线测试通过；Vue 类型检查、Vite 构建、CSS、发布结构检查通过。

## 8. 已确认缺陷修复

- 报告发布保留服务器、库、库存出处；刷新前校验来源代和上下文。
- 任务/计划/动作全量分页，不再截断前 1000/200。
- reconcile 重读最新记录，取消不复活、revision 不倒退。
- 清理只保留实际报告代及库存/索引/诊断依赖；poll 不占保留名额。
- 身份转换覆盖基线、复查、重试；未知工作类型不再空跑。
- 缓存过期保留回退值，刷新失败标陈旧。
- 修复复查成功后 poll 标记未清导致的后台重复全量复查循环。
- 首次启动/API/扫描日志已落地；首屏 API 独立并行加载，health 使用缓存统计。

## 9. 已知限制与下一阶段

- `selected_only`：宿主 MoviePilot 3.2.6 的公开新增接口只有季、`start_episode`、`total_episode`、`lack_episode`，没有离散选集集合；当前保持不可用，避免静默扩大。
- `frozen_current`：虽有 `manual_total_episode`，但没有已验证的冻结合同；当前保持不可用。
- 原生详情导航：插件页面只收到 `api/pluginId/navKey`，没有宿主 native actions 合同；未硬编码内部路由。
- 用户体验：当前页面偏审计/验收，缺少搜索、筛选、一键补缺/洗版和 MP 搜索入口。下一阶段应改为“列表 + 搜索筛选 + 一键操作 + 精简确认 + MP 搜索入口”，把证据/修订/能力表收进折叠诊断区。
- 真实媒体库 P95、Windows 中断恢复、GitHub 发布尚未完成。

## 10. GitHub 发布

当前仓库没有配置 remote。宿主 GitHub 账号 `Ayulog` 下没有现成的 MediaGaps 仓库；为避免擅自创建/推送错误目标，本次未推送。需要提供目标仓库 URL 后，使用：

```powershell
git remote add origin <your-repo-url>
git push -u origin main --tags
```

本地提交/tag 将在打包前创建。压缩包本身已包含完整源码和预构建前端，可独立使用。

## 11. 交接检查清单

- [x] 安装目录同步到 0.3.2
- [x] 插件重载成功，无 startup_error
- [x] 当前报告证据新鲜，无活动扫描
- [x] 真实订阅 117 已创建并记录
- [x] 121 项测试和构建检查
- [x] 诊断包接口可用
- [x] 仓库包/安装包/交接说明
- [ ] 目标 GitHub 仓库推送（缺 URL）
- [ ] 搜索/筛选/一键补缺/洗版/MP 搜索 UX 重做
