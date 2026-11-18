# MediaGaps

MoviePilot V3 的 Emby 库存与媒体缺口插件。面向单个超级用户、单台 Emby，跨库合并 STRM 与本地视频；任一有效版本即视为拥有，无需 Premiere 或 Webhook。

**当前版本 0.4.4，支持 MoviePilot V3.2.5 至 V3.2.7。** 卡片显示 TMDB 评分，支持评分、人数、年份和片名筛选及组合排序。海报共用 MoviePilot 图片缓存。旧报告会优先补取当前卡片的元数据。

## 从 MoviePilot 插件市场安装

1. 使用管理员账号打开 MoviePilot，在插件市场的仓库设置中添加下面的仓库地址并保存。

   ```text
   https://github.com/Ayulog/MediaGaps
   ```

2. 刷新插件市场，搜索 **MediaGaps 媒体缺口**，点击安装并启用插件。
3. 在 MoviePilot 中配置自己的 Emby，并确认 MoviePilot 可以读取 TMDB 元数据。进入 **媒体缺口** 页面，点击 **首次扫描**。只想查看缺口时，在插件设置中关闭“允许点击补缺 / 洗版后创建订阅”。

仓库提供预构建前端。后续版本可在 MoviePilot 插件市场更新。

0.4.1 增加组合筛选、双向排序和顶部可展开的高级筛选，并优化重启读报告、订阅状态加载、缓存写入与后台扫描恢复。已完成离线回归、实际 Vue 组件的模拟 DOM 验证和前端构建；本轮未安装到用户的 Windows 宿主，也未执行真实订阅。完整记录见 [0.4.1 进度](docs/PROGRESS-0.4.1.md)、[交接与升级](docs/HANDOVER-0.4.1.md)、[性能记录](docs/PERFORMANCE-0.4.1.md)。旧版现场记录保留为历史证据。

## 使用方式

页面保留“媒体缺口 / 已忽略 / 扫描与设置”三个横向 Tab。**插件内部不设常驻筛选侧栏**：常用搜索、类型和排序位于顶部，“更多筛选”在顶部展开。MoviePilot 原有菜单中的 MediaGaps 入口继续保留。

| 功能 | 可选项 |
|---|---|
| 类型 | 合集与剧集、电影单片、电影合集、电视剧 |
| 状态 | 待补缺、全部缺口、已订阅中、含待核实、已完整/可洗版、全部 |
| 高级筛选 | 有确定缺失、含/无待核实，未订阅/部分覆盖/全部覆盖，年份范围，完整率上下限，确定缺失数量下限，整季缺失/部分缺集 |
| 排序 | 确定缺失、全部缺口、待核实、完整率、年份、片名自然排序；每项均支持升序与降序 |
| 展示 | 海报/列表，同剧多季合并，首批 48 项、按需继续加载 |
| 操作 | 单项/批量补缺、洗版、忽略、恢复忽略；MP 订阅、搜索、详情与已有订阅管理 |

完整率未知时不会当作 0%，未知年份排在有年份项目之后。多季合并后，状态数量、显示数量和全选范围使用同一口径。筛选偏好在浏览器中保留。

### 打开与刷新

- 已有报告：先读取本地持久目录和上次成功的订阅状态，宿主订阅查询放在后台。刷新保留现有卡片与筛选；初次目录读取超时后停止等待并提供重试。
- 首次使用：点击“首次扫描”。页面显示扫描阶段和进度，任务在后台继续，出现部分报告后即可浏览。baseline 成功后衔接一次目标复查任务，确认缺失；失败时按退避策略重试。
- 启用、重启或打开页面不会自行新建 baseline，不会自动订阅。已有报告的周期任务继续按设置运行。
- 浏览器支持且有明确用户身份时，异步保留最多 80 个原始组、250 KB、6 小时有效的预览；预览会明确标注并禁用业务操作，完整报告读取成功后恢复。

### 订阅

点击“一键补缺”即按当前目标创建 MP 订阅，无需额外填写媒体信息或进入计划确认页。批量操作每批最多 20 个目标，逐项展示创建、已存在、冲突、失败或结果待核对。结果不明确时停止后续批次并保留记录，不自动重发。

电视剧按季订阅；列出的缺集号用于说明缺口，不代表已实现任意选集下载。`selected_only` 和 `frozen_current` 仍不可用。已有订阅的范围或普通/洗版模式不符时给出明确结果，由用户进入 MP 管理；插件不会自动改写已有订阅。普通补缺显式使用 `best_version=0`，洗版使用 `best_version=1`。

## 后台与数据

- 显式基线扫描、跨库库存并集、季集和合集缺口、忽略规则、诊断、任务控制与旧报告代清理。
- 增量轮询使用重叠窗口；默认 7 天周期完整复查。暂停、静默时段、分页及请求预算继续生效。
- 复查时刷新已到期的 TMDB 标题、合集与季清单，即使 Emby 未变化也能发现新增内容。TTL 不会独立触发频繁全库扫描。
- 元数据失败保留最后成功值并优先单独重试；默认失败间隔从 15 分钟递增至 6 小时，避免同一错误持续驱动全库扫描。
- 专有数据库 schema 2；本版继续使用既有表，新增记录与索引状态，升级不清空库存、规则或订阅。
- 扫描、目录缓存、订阅覆盖和一键操作结果均有日志；设置页底部可导出诊断包。

## 安装 / 升级

交付物中的 `MediaGaps-0.4.4-plugin.zip` 包含 `mediagaps/` 和插件索引；`MediaGaps-0.4.4-repository.zip` 包含源码、测试、文档和预构建前端。安装时无需 Node 或 pnpm。

1. 重载前停止插件，保留插件专有数据库与配置备份。
2. 解压插件包，将 `mediagaps/` 覆盖到 MoviePilot 的 `app/plugins/mediagaps`。上一版交接中的路径为 `C:/Apps/MoviePilot-V3/server/MoviePilot-V3/app/plugins/mediagaps`，实际以当前安装位置为准。
3. 重载插件，刷新 MediaGaps 页面。若浏览器仍显示 0.4.0，按 `Ctrl+Shift+R` 重新读取前端。
4. 有旧报告时直接浏览，不需要重新建立基线。只有尚无报告时使用“首次扫描”。

插件市场声明的宿主范围为 `>=3.2.5,<3.2.8`。0.4.4 已在 Windows MoviePilot 3.2.7 加载，核对了目录读取和海报磁盘缓存。v3.2.6 订阅接口的核对记录见交接文档。

## 仓库结构

- `plugins.v3/mediagaps/`：后端与预构建 `dist/assets`。
- `frontend/mediagaps/`：Vue / TypeScript 源码、锁文件与组件回归。
- `tests/v3/mediagaps/`：领域、存储、扫描、API、恢复和启动回归。
- `docs/`：规格、历史证据、0.4.1 变更和验证记录。
- `scripts/`：发布检查、合成基准和可复现打包。
- `package.v3.json`：V3 插件索引。

## 开发与验证

使用 MoviePilot 自带的 Python 环境（SQLAlchemy、FastAPI 等）。前端开发使用 Node 22.18+ 和 pnpm 11.25.0。

```sh
python -m unittest discover -s tests/v3/mediagaps -p 'test_*.py'
cd frontend/mediagaps
pnpm install --frozen-lockfile --ignore-scripts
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

基准可以使用 `--plugin-root` 指向旧版后端，并用 `--emit-fixture` 输出虚构目录给前端 `test:dom --fixture` 验证。模拟 DOM 检查实际 Vue 模板与操作，不是浏览器像素渲染或 Windows 现场测试。

MoviePilot 从 `main` 分支读取 `package.v3.json`，按索引安装 `plugins.v3/mediagaps/`。索引中的 `release=false` 表示按仓库文件分发。历史前端资源保留以兼容缓存的页面入口。

参考：[自动订阅助手](https://github.com/Aqr-K/MoviePilot-Plugins/blob/main/plugins.v3/automaticsubscriptionassistant/README.md)、[MoviePilot V3 开发指南](https://github.com/jxxghp/MoviePilot-Plugins/blob/main/docs/Plugin_Development.md)。
