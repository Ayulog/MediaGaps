# MediaGaps

MoviePilot V3 的 Emby 库存与媒体缺口工作台插件。面向 MoviePilot 超级用户与 Emby 管理员，跨库合并 STRM 与本地视频；任一有效版本即视为拥有，无需 Premiere 或 Webhook。

**当前版本 0.5.7，支持 MoviePilot V3（`>=3.2.5`）与 Emby 4.8+ / 4.9+ / 4.10+。** 支持多 Emby 服务器选择与排除媒体库，支持中文拼音/多音字交叉组合/首字母、外文原名与 `-词` 排除搜索、Emby 媒体库筛选、TMDB 剧集组（Episode Groups）番剧自动对齐、即将上映与“差一步凑齐”视图、CSV 缺口清单导出、单卡“复核入库”、详情订阅明细、分集筛选/忽略、可读已忽略管理以及新增确定缺口 MoviePilot 通知推送。

## 从 MoviePilot 插件市场安装

1. 使用管理员账号打开 MoviePilot，在插件市场的仓库设置中添加下面的仓库地址并保存：

   ```text
   https://github.com/Ayulog/MediaGaps
   ```

2. 刷新插件市场，搜索 **MediaGaps 媒体缺口**，点击安装并启用插件。
3. 在 MoviePilot 中配置 Emby（若配置了多台 Emby，可在插件页面“扫描与设置”中指定目标服务器与排除库），并确认 MoviePilot 可以读取 TMDB 元数据。进入 **媒体缺口** 页面，点击 **首次扫描**。只想查看缺口时，在插件设置中关闭“允许点击补缺 / 洗版后创建订阅”。

仓库提供预构建前端，安装与更新均无需 Node 或 pnpm。

## MoviePilot-App 移动端（0.5.7）

在「更多 → 插件中心 → 已安装」中打开 MediaGaps。页面跟随宿主主题，左上角可返回。手机上默认双列海报，可切换横排列表。左右滑动统计条与状态栏，点「筛选」后可直接点选「电视剧」「电影合集」「电影单片」及具体媒体库。点「全部」取消类型限制，点「全部媒体库」取消库限制。选项即时生效，点「查看 N 项结果」收起面板。点卡片打开详情，从单季点「← 全部季」返回多季总览。

- Android 系统返回依次处理单季详情、多季总览或其他详情、展开的筛选、批量选择和次级标签页，最后退出插件。
- 「MP 搜索」会为电视剧附加季号，例如 `剧名 S02`。在多季总览中默认搜索首个待补季，点入某季可指定搜索该季。「立即搜索」向 MoviePilot 提交订阅搜索。打开原生订阅管理或媒体详情后，页面重新可见或获得焦点时刷新报告，订阅状态更新受宿主缓存周期影响。
- CSV 与诊断 JSON 在 App 内调用系统分享（文件须小于 15 MiB）。Android 需在分享面板中选择保存位置或接收应用。设备不支持文件分享时尝试复制文本，并提示复制结果。网页版仍直接下载。
- 适配以 Android 为主，iOS 与 HarmonyOS NEXT 按宿主提供的能力启用分享、确认框和触感反馈。无法识别服务器和用户时，虚拟源不展示本地目录预览。

## 使用方式

页面保留“媒体缺口 / 已忽略 / 扫描与设置”三个横向 Tab。**插件内部不设常驻筛选侧栏**：常用搜索、类型、媒体库和排序位于顶部，“更多筛选”按需展开；顶部统计卡片可直接点击切换对应状态视图。

| 功能 | 可选项 |
|---|---|
| 搜索 | 片名、外文原名、中文全拼/首字母、TMDB ID、年份；支持空格多词（AND）与 `-词` 排除 |
| 类型与库 | 全部（合集+剧集）、电影单片、电影合集、电视剧；按 Emby 媒体库筛选 |
| 状态 | 待补缺、全部缺口、已订阅中、含待核实、即将上映、已完整/可洗版、全部 |
| 高级筛选 | 有确定缺失、含/无待核实，未订阅/部分覆盖/全部覆盖，TMDB 评分/人数/未知评分，年份范围与近 5/10 年、“差一步凑齐”，完整率上下限，确定缺失下限，整季缺失/部分缺集 |
| 排序 | 确定缺失、全部缺口、待核实、完整率、TMDB 评分、年份、片名自然排序；支持主次双排序及双向排序 |
| 展示 | 海报/列表双视图，同剧多季合并，首批 48 项、自动/手动加载更多与回到顶部，海报共用 MoviePilot 图片缓存 |
| 操作 | 单项/批量补缺、洗版、单卡/详情“复核入库”、导出当前筛选 CSV 缺口清单、单集/整季/合集忽略与原子批量恢复；MP 订阅、搜索、详情与已有订阅管理 |

完整率未知时不会当作 0%，未知年份排在有年份项目之后。多季合并后，状态数量、显示数量和全选范围使用同一口径。筛选偏好防抖保存在浏览器本地。

### 打开与刷新

- 已有报告：先读取本地持久目录与上次成功的订阅状态，后台静默刷新支持 ETag 条件读取（未变更时不重传整份目录）；刷新保留现有卡片与筛选，初次目录读取超时后停止等待并提供重试。
- 首次使用：点击“首次扫描”。页面显示扫描阶段和进度，任务在后台继续，出现部分报告后即可浏览。baseline 成功后后台衔接一次完整缺失确认。
- 启用、重启或打开页面不会自行新建 baseline，不会自动创建订阅。
- 浏览器支持且有明确用户身份时，异步保留最多 80 个原始组、250 KB、6 小时有效的预览；预览明确标注并禁用写操作，完整报告读取成功后恢复。

### 订阅与详情

点击“一键补缺”即按当前目标创建 MP 订阅，每批最多 20 个目标串行提交，逐项展示创建、已存在、冲突、失败或结果待核对。结果不明确时停止后续批次并保留记录，不自动重发。

详情弹窗直接展示已匹配的 MoviePilot 订阅明细（订阅 ID、状态、普通/洗版模式、季与集号范围），便于快速定位范围或模式冲突。电视剧按季订阅；分集列表支持按状态筛选与单集独立忽略。

## 后台引擎与数据

- **通用兼容**：支持 Emby 4.8+ 语义化版本识别；运行时反射校验 MoviePilot 订阅与媒体服务契约，兼容 V3.2.5 及后续版本。
- **高效扫描**：本地缓存命中与分组重算零限流等待；`tmdb_concurrency` 并发拉取未缓存 TMDB 元数据；增量轮询优先触发局部 `dirty_refresh` 原位更新，全库两遍复查改为逐库两遍与每库最多 3 次局部重试。
- **新增确定缺口通知**：可在设置中开启 `notify_new_gaps`（默认关闭），仅在局部增量刷新/目标刷新发现新增确定缺口时推送 MoviePilot 通知；首次扫描不推送，尊重静默时段并自动去重。
- **平滑升级**：继续使用专有 SQLite 数据库 schema 2，保留既有库存、忽略规则与订阅记录，无需重扫即可升级。
- **诊断与清理**：设置页底部支持导出脱敏诊断包、查看疑点与报告核验、清理旧报告代。

## 安装 / 升级

交付物中的 `MediaGaps-0.5.7-plugin.zip` 包含 `mediagaps/` 和插件索引；`MediaGaps-0.5.7-repository.zip` 包含源码、测试、文档和预构建前端。

1. 重载前停止插件，保留插件专有数据库与配置备份。
2. 解压插件包，将 `mediagaps/` 覆盖到 MoviePilot 的 `app/plugins/mediagaps`（或通过插件市场直接更新）。
3. 重载插件并强制刷新 MediaGaps 页面（`Ctrl+Shift+R`）。
4. 已有旧报告可直接浏览，无需重新基线扫描；仅在更改目标 Emby 服务器或排除媒体库后建议重新扫描。

0.5.7 的离线测试覆盖后端、Vue 组件及模拟 App 宿主。真机验收时请检查系统返回、分享文件保存、切换深浅主题和从原生订阅页返回后的状态刷新。

## 仓库结构

- `plugins.v3/mediagaps/`：后端与预构建 `dist/assets`。
- `frontend/mediagaps/`：Vue / TypeScript 源码（含 `src/components/` 模块化组件）、锁文件与前端回归测试。
- `tests/v3/mediagaps/`：领域、存储、扫描、双遍复查、通知、API、恢复和启动回归测试。
- `docs/`：规格、历史证据和阶段记录。
- `scripts/`：发布检查、合成基准和可复现打包脚本。
- `package.v3.json`：V3 插件索引。

## 开发与验证

使用 MoviePilot 自带的 Python 环境（SQLAlchemy、FastAPI、httpx、tzdata）。前端开发使用 Node 22+ 和 pnpm 11.25.0。

```sh
python -m unittest discover -s tests/v3/mediagaps -p 'test_*.py'
cd frontend/mediagaps
pnpm install --frozen-lockfile --ignore-scripts
pnpm check:types
pnpm test
pnpm build
pnpm check:css
```

回到仓库根目录：

```sh
python scripts/check_release.py
python scripts/benchmark_catalog.py
python scripts/package_plugin.py
python scripts/package.py
```

MoviePilot 从 `main` 分支读取 `package.v3.json`，按索引安装 `plugins.v3/mediagaps/`。索引中的 `release=false` 表示按仓库文件分发。

参考：[自动订阅助手](https://github.com/Aqr-K/MoviePilot-Plugins/blob/main/plugins.v3/automaticsubscriptionassistant/README.md)、[MoviePilot V3 开发指南](https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Plugin_Development.md)。
