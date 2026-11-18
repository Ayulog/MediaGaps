# MediaGaps 0.4.1：目录缓存与一键订阅接口

## 目录与订阅快照

`GET /v1/reports/catalog` 保持 `generation / report / summary / items / coverage` 结构。
生产实例的 `SubscriptionCoverage(..., store=store, scope_id=scope_id, background_only=True, is_current=...)`
不在页面读取时调用宿主订阅查询。首次无订阅快照时返回目录和 `coverage.status=pending`；
后台刷新完成后由后续目录读取呈现实际订阅覆盖。断网时保留上次成功快照并返回明确错误状态。

目录首先读取内存缓存，再读取持久轻量快照；仅缺失或版本变化时从报告分组重建。
缓存键包含结构版本、作用域、报告代、忽略版本、订阅数据版本。订阅读成功但内容未变时，
只更新时间，不重建目录。首次升级没有缓存时会有一次本地重建；不等待宿主网络。

新增字段：

```ts
coverage: {
  status: 'fresh' | 'stale' | 'pending' | 'error'
  subscriptions: number
  revision: number
  error: string | null
  last_success_at: string | null
  last_attempt_at: string | null
  age_seconds: number | null
  refresh_pending: boolean
}
cache: {
  source: 'memory' | 'persisted' | 'rebuilt'
  built_at: string
  build_ms: number
  payload_bytes: number
  stale: boolean
}
```

内部后台接口 `coverage.refresh_if_due(ttl)`：只有实际成功数据内容变化才返回 `true`。
`api.warm_catalog()` 预热或直接复用缓存；不是公开的免鉴权 HTTP 接口。
`is_current` 回调阻止重载前的后台读结果写入新实例快照。

媒体身份统一按来源、类型、媒体 ID、季号匹配。电视剧覆盖遵循 MoviePilot 3.2.6
`SubscriptionLibraryMixin._target_episodes`：`start_episode or 1` 到 `total_episode` 的闭区间，
不是从起点再增加 `total_episode` 集；总集数未知不声明覆盖。

## 一键订阅

`POST /v1/quick-subscribe` 保持原请求体。`targets[].key` 可为电影 unit key 或剧集季 key。
电视剧必须有有效季号。前端每个小批请求可附 `Idempotency-Key`；同一请求网络重试时复用该键，
新用户操作使用新键。相同键配不同载荷返回 `IDEMPOTENCY_MISMATCH`。

用户点击即执行，没有新增计划或审批步骤。提交前读取宿主实际订阅；读失败则本次不写。
已有订阅不会被转换、更新或删除。部分季范围、普通/洗版模式、暂停状态冲突均返回具体原因。
宿主 `exist_ok=True` 控制创建失败时是否发送通知，不提供插件幂等或更新语义；去重仍依赖身份核对、事务锁和宿主已存在回执。
宿主返回“订阅已存在”不计为新建，并回读确认模式与范围。

响应保持 `created / skipped / failed / items`，增加：

- `batch_id / state / created_at / updated_at`：持久执行记录。
- `unknown / conflicts`：结果不明和既有订阅冲突数量；均包含在 `failed` 中兼容旧客户端。
- `items[].target` 增加 `media_type / key` 便于前端定位具体失败项。
- `items[].code / elapsed_ms`：明确结果码及逐项耗时。

逐项状态：

| status | 含义 |
|---|---|
| CREATED | 宿主返回新的订阅 ID，未命中已有回执 |
| SKIPPED_EXISTING | 已有可匹配订阅，未重复创建或修改 |
| CONFLICT_EXISTING_RANGE | 既有订阅无法证明覆盖当前缺口 |
| CONFLICT_EXISTING_MODE | 普通/洗版模式冲突，或既有订阅暂停/状态不明 |
| FAILED | 写入前检查失败，或宿主明确拒绝 |
| UNKNOWN | 写入回执丢失、已有 ID 归因不明或目标仍有未决执行 |

写入边界之后的异常不直接当作失败。插件尝试回读，保留 `UNKNOWN` 和目标锁，
不自动重发；前端也应停止未完成批次并展示结果明细。`GET /v1/quick-actions` 返回最近 50 批，
`GET /v1/quick-actions/{batch_id}` 返回指定批次，同样要求登录超级用户且属于当前用户。
每个目标写结构化日志；导出诊断包含最近执行结果和未决目标。

## 验证说明

新增 `test_api_v041.py` 覆盖重启复用、不联网首屏、失败保留快照、重载隔离、缓存失效、
来源隔离、范围/模式冲突、并发锁、幂等、回执丢失、结果日志与诊断等实际边界。
原 `test_v010.py` 中 start=2,total=2 却期望覆盖 E03 的断言按官方宿主合同纠正；
原 catalog 测试补入 total_episode=2，继续验证实际完整覆盖，不移除任何检查。
