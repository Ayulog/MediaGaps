# MediaGaps 0.4.0 进度记录

- 前端重写：完成
- 后端接口：catalog / quick-subscribe / ignore-rules/batch 已接入
- 后端测试：125 项通过
- 前端：vue-tsc 通过、Vite 构建通过、Federation CSS scope 通过
- 本机安装目录：已同步
- 打包：0.4.0 plugin/repository

## 本轮变更

- 首屏默认「媒体缺口」，三 Tab 精简。
- 全量 catalog 前端搜索、状态胶囊、类型、排序、同剧多季聚合、网格/列表。
- 外层多选、Shift 区间、全选/反选/清空、浮动批量补缺/洗版/忽略。
- 卡片缺口摘要、单卡一键补缺、MP 原生订阅、MP 搜索、管理订阅/立即搜索、详情、忽略。
- 操作后原地刷新 + Toast，不跳 Tab、不丢筛选/滚动。
- 详情弹窗支持电影合集和电视剧季集，移除旧计划确认弹窗。
- 设置页包含扫描任务、参数、折叠高级诊断。
- 后端 quick adapter 增加 `exist_ok=True`，避免重复订阅。

## 验证结果

- `Ran 125 tests ... OK`
- `vue-tsc --noEmit` 通过
- `vite build` 通过，生成新 `remoteEntry.js`
- `Federation CSS scope check passed`
- `check_release.py PASS (0.4.0)`
- 实机 health 0.4.0；catalog 2,590 项、actionable 323；页面 200。

## 后续

- 用户实际浏览器验证新页面效果。
- selected_only / frozen_current 仍受限。
- GitHub 目标仓库未配置。
