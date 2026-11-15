# MediaGaps 0.4.0 改造任务说明书（供后续 Agent 直接执行）

> **目标概述**：解决 0.3.2 版本“流程反人类、全是审计与限制、缺少搜索/筛选、缺少调用 MoviePilot 搜索与原生订阅、无法在外层多选批量订阅、以及每次加载和操作响应慢”的问题。

---

## 一、工作区环境与关键路径（必读）

- **源码仓库根目录**：`C:\Users\Administrator\Desktop\MediaGaps`
- **插件后端源码目录**：`C:\Users\Administrator\Desktop\MediaGaps\plugins.v3\mediagaps`
- **插件前端源码目录**：`C:\Users\Administrator\Desktop\MediaGaps\frontend\mediagaps`
- **前端构建产物目录**：`C:\Users\Administrator\Desktop\MediaGaps\plugins.v3\mediagaps\dist`（`vite.config.ts` 的 `build.outDir` 已直接指向此处）
- **本机 MoviePilot 3.2.6 运行目录**：
  - 插件安装目录：`C:\Apps\MoviePilot-V3\server\MoviePilot-V3\app\plugins\mediagaps`
  - 宿主前端 SDK 定义文件：`C:\Apps\MoviePilot-V3\mp-web\plugin-sdk\v1\index.d.ts`
  - 宿主 Python 虚拟环境：`C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe`
  - 插件专有数据库：`C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\plugins\MediaGaps\plugin.db`
  - 插件日志：`C:\Apps\MoviePilot-V3\server\MoviePilot-V3\config\logs\plugins\mediagaps.log`

### 常用验证命令（PowerShell）

```powershell
# 1. 运行后端单元测试（必须设置 PYTHONPATH="."）
$env:PYTHONPATH="."
& "C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe" -m unittest discover -s tests/v3/mediagaps -p "test_*.py"

# 2. 运行前端类型检查、构建与 CSS 隔离检查
pnpm --dir frontend/mediagaps run build
pnpm --dir frontend/mediagaps run check:css
```

> **注意 CSS 隔离硬性检查（`frontend/mediagaps/scripts/check-css.mjs`）**：
> `AppPage.vue` 的 `<style scoped>` 编译出的 CSS **绝对不能**出现顶层 `html`、`body`、`:root`、`*`、`.v-`、`.mdi-` 选择器，且必须带 `<style scoped>`（确保生成 `[data-v-xxx]`），否则 `check:css` 会报错。所有自定义样式类统一使用 `.mg-` 前缀。

---

## 二、当前代码库进度说明（重要！）

在前序会话中，**后端改造代码与单元测试已经编写完成并通过测试**，具体已修改文件如下：

1. `plugins.v3/mediagaps/__init__.py`：
   - `init_plugin()` 初始化了 `self._catalog_cache = None`、`self._raw_groups_cache = None`、`self._quick_sub_rev = 0`。
   - `bump_ignore_revision()` 会同时清空 `_summary_cache`、`_catalog_cache`、`_raw_groups_cache`。
   - `_next_delay()` 增加了对 `actions` 表中 `QUEUED` 状态的检查（有待执行动作时 1 秒调度一次，修复了原先等待 30 秒的 Bug）。
   - 新增 `quick_subscribe_add(options, media_type, username)` 封装方法。
2. `plugins.v3/mediagaps/adapters/host.py`：
   - 在 `SubscriptionCreateAdapter` 上新增了 `create_quick(options, media_type, username)`，直接同步调用 `SubscribeChain().add(**options, username=username, mtype=...)`，绕过繁琐的 `action/plan` 审批状态校验。
3. `plugins.v3/mediagaps/api.py`：
   - 优化了 `_groups()`：引入 `self.plugin._raw_groups_cache` 按 `generation` 缓存 SQLite 反序列化后的分组数据，避免每次 API 调用重复解析全表大 JSON。
   - `_prepare_groups()` 支持整组忽略规则（`kind in ('collection', 'season')` 且 `target == group['key']`）。
   - 新增路由 **`GET /v1/reports/catalog`**（`self.report_catalog`）。
   - 新增路由 **`POST /v1/quick-subscribe`**（`self.quick_subscribe`）。
   - 新增路由 **`POST /v1/ignore-rules/batch`**（`self.rule_add_batch`）。
   - 保持了原有全部路由 100% 向后兼容。
4. `tests/v3/mediagaps/test_api.py`：
   - 已补充 `reports/catalog`、`quick-subscribe`、`ignore-rules/batch` 的单元测试。

**待完成的核心工作**：
- **重写前端 `frontend/mediagaps/src/AppPage.vue`**（目前仍是 0.3.2 的旧版反人类界面）。
- 构建前端产物、清理旧的无用 chunk（或保留最新产物）、同步到本机 MoviePilot 插件目录并重载验证。

---

## 三、后端新增 API 契约详解（供前端对接与核验）

前端通过 `client(props.api, props.pluginId)(method, path, body, idempotencyKey)` 调用后端接口（会自动加上 `/v1/` 前缀并解包 `data.result`）。

### 1. `GET /v1/reports/catalog`（首屏秒开与全量搜索/筛选数据源）
一次性返回当前活动报告的全局统计与全部分组的轻量卡片数据（已剔除庞大的 `evidence_refs` 等审计字段，并在后端内存缓存，二次命中耗时 < 5ms）。

**返回值结构（解包 `result` 后）**：
```ts
interface CatalogResponse {
  generation: string | null
  report: {
    generation: string
    coverage: 'complete' | 'partial'
    metadata_complete: boolean
    observed_at: string
    inventory_observed_at?: string
    scope_id?: string
    scope_revision?: number
    policy_revision?: number
  } | null
  summary: {
    expected?: number
    owned?: number
    missing?: number
    unverified?: number
    actionable?: number
    covered?: number
    future?: number
    unknown_date?: number
    completion?: number | null
  }
  coverage: {
    error: string | null
    subscriptions: number
  } | null
  items: CatalogItem[]
}

interface CatalogItem {
  key: string                    // 例如 "collection:123" 或 "tv:456:1"
  media_source: string           // 默认 "themoviedb"
  media_type: 'movie' | 'tv'
  media_id: string               // TMDB ID（字符串）
  title: string                  // 电影系列名 或 剧集名
  year: number | null
  poster: string | null          // TMDB 海报相对路径，如 "/xxx.jpg"
  season: number | null          // 电视剧季号；电影合集为 null
  historical: boolean
  ignored: boolean               // 是否整组已忽略
  summary: {
    expected: number
    owned: number
    missing: number
    unverified: number
    actionable: number
    covered: number
    future: number
    unknown_date: number
    completion: number | null
  }
  covered: boolean               // 缺失/待核实项是否已全部被 MP 活动订阅覆盖
  subscription_ids: number[]     // 匹配到的 MP 活动订阅 ID 列表（可用于调用宿主管理订阅）
  missing_episodes: number[]     // 电视剧：确认缺失的集号列表，如 [5, 6, 7]
  unverified_episodes: number[]  // 电视剧：待核实的集号列表
  owned_episodes: number[]       // 电视剧：已拥有的集号列表
  movies: Array<{                // 电影合集：合集内各部电影的轻量明细
    key: string
    media_source: string
    media_type: 'movie'
    media_id: string
    title: string
    year: number | null
    poster: string | null
    inventory_state: 'owned' | 'missing' | 'unverified'
    eligibility: 'eligible' | 'future' | 'unknown_date'
    ignored: boolean
    covered: boolean
    subscription_ids: number[]
  }>
  actionable_targets: Array<{    // 点击“一键补缺”或外层勾选批量补缺时直接提交的目标数组
    key: string
    media_source: string
    media_type: 'movie' | 'tv'
    media_id: string
    title: string
    year: number | null
    season: number | null
  }>
}
```

### 2. `POST /v1/quick-subscribe`（同步一键订阅 / 批量多选订阅）
不再走预检（Preflight）、计划（Plan）、风险复选框（Risk IDs）和异步队列（Action Queue），直接同步调用 MoviePilot `SubscribeChain().add` 创建订阅，哪怕目标是 `unverified` 状态也允许用户直接订阅。

**请求体**：
```ts
interface QuickSubscribePayload {
  intent: 'fill_gap' | 'upgrade' // 'fill_gap' 补缺（默认），'upgrade' 洗版（best_version=1）
  targets: Array<{
    key?: string
    media_source?: string        // 默认 'themoviedb'
    media_type: 'movie' | 'tv'
    media_id: string | number    // TMDB ID
    title: string
    year?: number | string | null
    season?: number | null       // 电视剧必填季号，电影传 null
    best_version?: boolean
  }>
}
```

**返回值结构（解包 `result` 后）**：
```ts
interface QuickSubscribeResult {
  created: number
  skipped: number
  failed: number
  items: Array<{
    target: Record<string, any>
    status: 'CREATED' | 'SKIPPED_EXISTING' | 'FAILED'
    subscription_id: number | null
    message: string
  }>
}
```

### 3. `POST /v1/ignore-rules/batch`（批量忽略）
支持外层多选卡片或弹窗内多选后一键批量忽略。

**请求体**：
```ts
interface BatchIgnorePayload {
  items: Array<{
    kind: 'collection' | 'season' | 'unit' | 'title' | 'diagnostic'
    target: string // 对卡片：电影合集传 item.key (kind='collection')；剧集季传 item.key (kind='season')；单部电影/单集传 row.key (kind='unit')
    reason?: string
  }>
}
```

**返回值结构（解包 `result` 后）**：
```ts
interface BatchIgnoreResult {
  added: number
  items: Array<{ id: string; kind: string; target: string; reason: string; active: boolean; created_at: string }>
}
```

---

## 四、前端 `frontend/mediagaps/src/AppPage.vue` 重写详细规格

请彻底重写 `frontend/mediagaps/src/AppPage.vue`，严格实现以下全部要求：

### 1. 接入 MoviePilot 3.2.6 宿主原生能力（Props & Inject）
参考宿主 SDK 定义 `C:\Apps\MoviePilot-V3\mp-web\plugin-sdk\v1\index.d.ts`：

```ts
import { ref, computed, watch, onMounted, onUnmounted, nextTick, inject } from 'vue'
import { client } from './api'

const props = defineProps<{
  api: any
  pluginId: string
  navKey?: string
  hostSdk?: any
  nativeSubscribe?: (media: Record<string, unknown>) => Promise<any>
  subscriptionManager?: (req: Record<string, unknown>) => Promise<any>
}>()

const sdk = inject<any>('moviepilot:sdk', props.hostSdk || null)
const hostToast = inject<any>('moviepilot:toast', null) || sdk?.ui?.toast || null
const nativeSubscribeFn =
  inject<any>('moviepilot:nativeSubscribe', props.nativeSubscribe || null) ||
  sdk?.subscriptions?.create ||
  null
const subscriptionManagerFn =
  inject<any>('moviepilot:subscriptionManager', props.subscriptionManager || null) ||
  sdk?.subscriptions?.manage ||
  null
```

实现以下 4 个宿主联动动作函数（并提供优雅降级）：
1. **调用 MP 搜索 (`openMpSearch(target)`)**：
   - 构造媒体身份：
     ```ts
     const mediaTypeLabel = target.media_type === 'movie' ? '电影' : '电视剧'
     const mediaIdentity = {
       media_source: 'themoviedb',
       media_id: String(target.media_id),
       type: mediaTypeLabel,
       title: target.title,
       year: target.year ?? undefined,
       season: target.media_type === 'tv' && target.season !== null && target.season !== undefined ? Number(target.season) : undefined,
     }
     ```
   - 优先调用 `if (sdk?.resources?.search) { const r = await sdk.resources.search({ keyword: target.title, media: mediaIdentity }); if (r?.success) return }`。
   - 次选调用 `if (sdk?.navigation?.push) { const r = await sdk.navigation.push({ path: '/resource', query: { keyword: target.title, type: mediaTypeLabel, media_source: 'themoviedb', media_id: String(target.media_id), season: mediaIdentity.season } }); if (r?.success) return }`。
   - 兜底跳转：`window.location.hash = '#/resource?keyword=' + encodeURIComponent(target.title)`。
2. **调用 MP 原生订阅弹窗 (`openNativeSubscribe(target)`)**：
   - 若 `nativeSubscribeFn` 存在，调用：
     ```ts
     const res = await nativeSubscribeFn({
       media_source: 'themoviedb',
       media_id: String(target.media_id),
       type: target.media_type === 'movie' ? '电影' : '电视剧',
       title: target.title,
       year: target.year ?? undefined,
       season: target.media_type === 'tv' && target.season !== null ? Number(target.season) : undefined,
       poster_path: target.poster ?? undefined,
     })
     ```
   - 若宿主不支持或返回失败，则自动回退调用插件的同步一键订阅 `quickSubscribe([target], 'fill_gap')`。
3. **打开 MP 原生媒体详情 (`openMpDetail(target)`)**：
   - 优先调用 `sdk?.media?.detail?.({ media_source: 'themoviedb', media_id: String(target.media_id), type: target.media_type === 'movie' ? '电影' : '电视剧', title: target.title, year: target.year ?? undefined, season: target.season ?? undefined })`。
   - 若不可用，则在详情弹窗中展示或打开 TMDB 链接 `https://www.themoviedb.org/${target.media_type}/${target.media_id}`。
4. **管理已存在的 MP 订阅 (`manageMpSubscription(subId, action = 'edit')`)**：
   - 支持 `action: 'edit' | 'search'`（编辑订阅弹窗 / 立即触发 MP 订阅搜索）。
   - 调用 `await subscriptionManagerFn?.({ action, subscriptionId: Number(subId), onChanged: () => refreshCatalog(true) })`。

### 2. 页面导航与首屏结构（砍掉繁琐的 9 个 Tab，精简为 3 个）
- **默认选中 Tab：`gaps`（媒体缺口）**——打开插件第一眼直接看到缺口列表，**不要**再停留在“总览”看审计文字！
- **删除误导文案**：彻底删除原页面顶部的 `"订阅创建关闭；已入库不代表 STRM 可播放"` 横幅。
- **3 个顶层 Tab**：
  1. `gaps`：**媒体缺口**（主工作台：统计概览条 + 搜索/筛选/排序/视图切换栏 + 卡片/列表 + 浮动批量操作栏）
  2. `ignore`：**已忽略**（支持关键词搜索已忽略规则、按类型过滤、单条恢复、多选批量恢复）
  3. `settings`：**扫描与设置**（包含扫描任务进度与控制、插件参数设置表单，以及底部用 `<details>` 折叠收起的“高级诊断与报告核验”区域，内含导出诊断包、清理旧代缓存、疑点清单按需加载）

### 3. 主工作台（`gaps` Tab）的搜索、筛选、排序与同剧多季聚合
基于 `GET /v1/reports/catalog` 返回的全量 `catalogItems` 在前端计算属性中实时过滤（0 网络延迟）：
1. **搜索框 (`searchQuery`)**：
   - 支持按 `title`（忽略大小写）、`media_id`（TMDB ID）、或 `movies` 里的子电影标题、`year` 实时匹配，带一键清空按钮。
2. **状态筛选胶囊按钮 (`statusFilter`)**：
   - `actionable`（**待补缺**，**默认值**）：显示未忽略（`!item.ignored` 且 `!item.historical`）且存在未订阅覆盖的缺口/待核实项（即 `item.actionable_targets.length > 0`）。
   - `all_gaps`（**全部缺口**）：显示所有 `summary.missing + summary.unverified > 0` 且未忽略的项（包含已在 MP 订阅中的项）。
   - `covered`（**已订阅中**）：显示 `item.covered || item.subscription_ids.length > 0` 的项。
   - `unverified`（**含待核实**）：显示 `item.summary.unverified > 0` 的项。
   - `owned`（**已完整/可洗版**）：显示 `item.summary.expected > 0 && item.summary.owned === item.summary.expected` 的项。
   - `all`（**全部**）：显示所有未忽略项。
   - 每个胶囊按钮旁显示对应分类的实时数量角标！
3. **媒体类型筛选 (`typeFilter`)**：
   - `all`（全部） / `movie`（电影合集） / `tv`（电视剧）
4. **同剧多季聚合开关 (`groupTvSeasons`，默认开启 `true`)**：
   - 当开启时，如果同一部电视剧（相同 `media_type === 'tv'` 且相同 `media_id`）有多个季满足当前筛选条件（例如同时缺 S02、S03、S04），将它们在展示层聚合为一张电视剧卡片（或主卡下内嵌 S02 / S03 / S04 季标签按钮），合并其 `actionable_targets`、`missing_episodes` 摘要和统计数据：
     - 勾选该聚合卡片 = 一次性选中该剧所有待补缺的季！
     - 点卡片上的「一键补缺」= 一次性把该剧所有待补缺的季全部提交给 `POST /v1/quick-subscribe`！
     - 同时卡片上展示各个季的小标签（如 `S02 (缺3集)`、`S03 (缺8集)`），点击某个季标签可单独订阅该季或打开该季的单集详情弹窗。
5. **排序下拉框 (`sortBy`)**：
   - `missing_desc`（缺失数从多到少，默认）
   - `completion_asc`（完整率从低到高）
   - `year_desc`（年份从新到旧）
   - `title_asc`（标题排序）
6. **视图切换 (`viewMode`)**：
   - `grid`（海报卡片网格视图，默认）
   - `list`（高密度紧凑列表视图，适合快速扫视和批量勾选）

### 4. 外层多选机制与底部浮动批量操作栏（解决“只能一个一个点”的问题）
1. **外层直接勾选**：
   - 每张卡片左上角（及列表视图每行最左侧）放置醒目的复选框 `<input type="checkbox">`。
   - 点击复选框（或按住 `Shift` 点击复选框进行区间连选）只切换选中状态，**不触发**打开详情弹窗。
   - 筛选栏右侧提供：**「全选当前结果 (N)」**、**「反选」**、**「清空选择」** 按钮。
2. **底部浮动批量操作栏（当 `selectedGroupKeys.length > 0` 时固定在视口底部）**：
   - 展示：`已选 X 个项目（包含 Y 个待订阅目标）`
   - 按钮：
     - **「一键批量补缺 (Y)」**：收集所选卡片的全部 `actionable_targets`（若某张选中卡片没有 `actionable_targets`，比如在“全部”视图下勾选了无缺口项，则对剧集构造其季目标、对合集构造其缺失电影目标），调用 `POST /v1/quick-subscribe`（`intent: 'fill_gap'`）。
     - **「一键批量洗版」**：收集所选卡片的目标，调用 `POST /v1/quick-subscribe`（`intent: 'upgrade'`）。
     - **「批量忽略」**：收集所选卡片的 `key`（电影合集 `kind: 'collection'`，剧集季 `kind: 'season'`），调用 `POST /v1/ignore-rules/batch`。
     - **「取消选择」**：清空选中状态。
3. **原地刷新，绝不跳走**：
   - 批量或单卡操作完成后，弹出 Toast 通知（优先调用 `hostToast?.success(msg)`，同时在页面顶部显示 3 秒自动消失的轻量成功条），并静默调用 `refreshCatalog(true)` 更新列表数据，**严禁切换 Tab、严禁重置搜索筛选条件或滚动条位置**！

### 5. 卡片与列表行的直观信息展示与单卡一键操作（无需进弹窗）
- **直观展示缺口明细**：
  - **电影合集卡**：直接在卡片内容区用胶囊标签列出缺失/待核实的电影名及年份（例如：`缺：《外星+人2》(2024)`）；已拥有的显示绿色小字或统计 `已拥有 1 / 应有 2`。
  - **电视剧卡**：直接在卡片内容区写出缺失集号摘要（例如：`缺 4 集：E05, E06, E07, E08`，超过 8 集时显示前 8 个 + `等 N 集`；连续集号可格式化为 `E05-E08`）。
  - **状态徽章**：
    - 若 `covered` 或 `subscription_ids.length > 0`，显示绿色徽章 `已订阅`。
    - 若含 `unverified`，显示琥珀色温和提示徽章 `含待核实`（**绝不禁用订阅按钮**）。
- **卡片底部直接操作按钮栏**：
  1. **「一键补缺」**（主色按钮，当有未订阅缺口时显示）：点击直接调用 `POST /v1/quick-subscribe` 订阅该卡的所有 `actionable_targets`，1 次点击完成订阅！
  2. **「MP 订阅」**：点击调用 `openNativeSubscribe`，拉起 MoviePilot 原生订阅弹窗/选季抽屉。
  3. **「MP 搜索」**：点击调用 `openMpSearch`，直接调用 MoviePilot 资源搜索。
  4. **「管理订阅」 / 「立即搜索」**（当 `subscription_ids.length > 0` 时显示）：分别调用 `manageMpSubscription(subId, 'edit')` 和 `manageMpSubscription(subId, 'search')`。
  5. **「详情」**：点击打开单集/合集明细弹窗（`detailDialog`）。
  6. **「忽略」**：点击直接忽略该卡片（调用 `POST /v1/ignore-rules/batch`）。

### 6. 精简后的详情弹窗 (`detailDialog`)
- 仅在用户点击卡片海报/标题或「详情」按钮时打开。
- 彻底移除原有的第二个弹窗（`planDialog` 确认计划 + 风险复选框）！
- 弹窗内：
  - **电影合集**：展示合集内每部电影的海报/标题/年份/状态（已拥有、缺失、待核实、已订阅），每部电影右侧直接提供 **「一键订阅」**、**「MP 原生订阅」**、**「MP 搜索」**、**「MP 详情」**、**「忽略」** 按钮；支持勾选多部电影后点弹窗底部的「批量订阅选中项」或「批量洗版选中项」。
  - **电视剧单季**：展示该季所有单集的状态（`E01` ~ `En`）、播出日期门槛、可选展开查看 Emby 媒体源版本信息（调用 `GET /v1/units/{key}/versions`），顶部和底部直接提供 **「一键订阅本季」**、**「本季洗版」**、**「MP 原生订阅」**、**「MP 搜索本季」**、**「MP 详情」**。

---

## 五、构建、部署与实机验收步骤

完成 `frontend/mediagaps/src/AppPage.vue` 编写后，按顺序执行以下步骤：

### 1. 检查 `frontend/mediagaps/package.json` 并执行构建与校验
```powershell
pnpm --dir frontend/mediagaps run build
pnpm --dir frontend/mediagaps run check:css
```
确认：
- `vue-tsc --noEmit` 零报错。
- `vite build` 成功生成 `plugins.v3/mediagaps/dist/assets/remoteEntry.js` 及对应分块。
- `check-css.mjs` 输出 `Federation CSS scope check passed`。

### 2. 运行后端单元测试确认零回归
```powershell
$env:PYTHONPATH="."
& "C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe" -m unittest discover -s tests/v3/mediagaps -p "test_*.py"
```

### 3. 同步到本机 MoviePilot 插件目录并重新打包
```powershell
# 同步最新后端与前端 dist 到 MoviePilot 运行目录
Copy-Item -Path "plugins.v3\mediagaps\*" -Destination "C:\Apps\MoviePilot-V3\server\MoviePilot-V3\app\plugins\mediagaps" -Recurse -Force

# 重新生成 dist/MediaGaps-0.3.2-plugin.zip 安装包（如有需要）
& "C:\Apps\MoviePilot-V3\runtime\venv\Scripts\python.exe" scripts/package_plugin.py
```

### 4. 触发 MoviePilot 重载插件并验证
- 在 MoviePilot 插件管理页重载 `MediaGaps`（或调用宿主重载接口），并在浏览器打开 `http://127.0.0.1:3000/#/plugin-app/MediaGaps/main` 按 `Ctrl+Shift+R` 强制刷新。
- 验证清单：
  - [ ] 打开页面默认直接进入「媒体缺口」列表，无“订阅创建关闭”横幅，首屏秒开。
  - [ ] 顶部搜索框输入片名或 TMDB ID 能实时过滤；状态胶囊（默认“待补缺”）、类型筛选、排序、同剧多季聚合、网格/列表切换均正常工作。
  - [ ] 卡片上直接显示缺失的电影名或缺失集号（如 `E05-E08`），无需点开弹窗即可一目了然。
  - [ ] 卡片左上角可多选（支持 Shift 连选和全选当前筛选结果），底部弹出浮动批量操作栏，点击「一键批量补缺」或「批量忽略」后原地更新状态并弹出 Toast，不跳转页面、不丢滚动位置。
  - [ ] 单张卡片上的「一键补缺」、「MP 订阅」、「MP 搜索」、「详情」、「忽略」按钮均可直接点击生效。
