import { ratingOf, singleMovieCard, type CatalogItem } from './catalog.ts'

export const STATUS_LABELS: Record<string, string> = {
  actionable: '待补缺',
  all_gaps: '全部缺口',
  covered: '已订阅中',
  unverified: '含待核实',
  future: '即将上映',
  owned: '已完整/可洗版',
  all: '全部',
}

export const STATUS_ORDER = ['actionable', 'all_gaps', 'covered', 'unverified', 'future', 'owned', 'all'] as const

export const LABELS: Record<string, string> = {
  owned: '已拥有', missing: '缺失', unverified: '待核实', future: '未到日期', unknown_date: '日期未知',
  eligible: '已到日期', READY: '可创建', CREATED: '已创建', SKIPPED_EXISTING: '已存在',
  QUEUED: '排队中', RUNNING: '处理中', PAUSED: '已暂停', CANCELLED: '已取消',
  CREATED_OK: '已创建', SUCCEEDED: '已完成', FAILED: '失败', UNKNOWN: '结果待核对', NOT_SENT: '尚未提交',
  CONFLICT_EXISTING_RANGE: '已有订阅范围不同', CONFLICT_EXISTING_MODE: '已有订阅模式不同',
}

export const IGNORE_KIND_LABELS: Record<string, string> = {
  all: '全部类型',
  collection: '合集/电影',
  season: '整季',
  unit: '单项/单集',
  title: '整部作品',
  diagnostic: '诊断类型',
}

export function ratingLabel(card: CatalogItem): string {
  const rating = ratingOf(card)
  if (rating == null) return '暂无评分'
  return (card.movies?.length > 1 ? 'TMDB 最高 ' : 'TMDB ') + rating.toFixed(1)
}

export function seasonLabel(item: CatalogItem): string {
  if (item.season === null || item.season === undefined) return ''
  const base = `第 ${item.season} 季`
  return item.season_name ? `${base} · ${item.season_name}` : base
}

export function numberingConflictBadge(item: CatalogItem): { text: string; title: string } | null {
  const conflict = item?.numbering_conflict
    || (item?.isTvGroup && Array.isArray(item.seasons)
      ? item.seasons.find((s: CatalogItem) => Boolean(s?.numbering_conflict))?.numbering_conflict
      : null)
  if (!conflict) return null
  return {
    text: '季号错位',
    title: String(conflict.summary || '本地季集编号与 TMDB 不一致，疑似误报'),
  }
}

export function episodeGroupBadge(item: CatalogItem): { text: string; locked: boolean } | null {
  if (item?.media_type !== 'tv') return null
  const override = item.episode_group_override
  const eg = item.episode_group
  if (eg && typeof eg === 'object' && eg.id) {
    const rawName = String(eg.name || eg.id).trim()
    const shortName = rawName.length > 18 ? rawName.slice(0, 17) + '…' : rawName
    const locked = Boolean(eg.locked || (override?.mode === 'group' && String(override.episode_group_id) === String(eg.id)))
    return { text: `剧集组: ${shortName}`, locked }
  }
  if (override?.mode === 'default') {
    return { text: 'TMDB 默认版', locked: true }
  }
  return null
}

export function episodeRanges(values: number[]): string {
  const nums = Array.from(new Set((values || []).map(Number).filter(n => Number.isFinite(n)))).sort((a, b) => a - b)
  if (!nums.length) return ''
  const parts: string[] = []
  let start = nums[0]
  let previous = nums[0]
  const push = (a: number, b: number) => parts.push(a === b ? `E${String(a).padStart(2, '0')}` : `E${String(a).padStart(2, '0')}-E${String(b).padStart(2, '0')}`)
  for (const n of nums.slice(1)) {
    if (n === previous + 1) { previous = n; continue }
    push(start, previous); start = n; previous = n
  }
  push(start, previous)
  return parts.join(', ')
}

export function missingText(item: CatalogItem): string {
  if (item.isTvGroup) {
    const parts = (item.seasons || []).filter((season: CatalogItem) => (season.summary?.missing || 0) + (season.summary?.unverified || 0) > 0).slice(0, 4).map((season: CatalogItem) => {
      const bits = []
      const sp = Number(season.storage_pending_count || 0)
      const otherUnv = Math.max(0, (season.summary?.unverified || 0) - sp)
      if (season.summary?.missing) bits.push(`缺${season.summary.missing}`)
      if (sp) bits.push(`待入库${sp}`)
      if (otherUnv) bits.push(`待核实${otherUnv}`)
      const rawName = String(season.season_name || '').trim()
      const shortName = rawName ? `「${rawName.length > 14 ? rawName.slice(0, 13) + '…' : rawName}」` : ''
      return `S${String(season.season ?? 0).padStart(2, '0')}${shortName} ${bits.join('/')}`
    })
    if (parts.length) return `${parts.join(' · ')}${item.seasons?.length > 4 ? ' · 更多见详情' : ''}`
    if (item.summary?.future) return `${item.seasons?.length || 0} 季 · 另有 ${item.summary.future} 集即将播出`
    return `${item.seasons?.length || 0} 季，暂无合格缺口`
  }
  if (item.media_type === 'tv') {
    const missing = item.missing_episodes || []
    const storagePending = item.storage_pending_episodes || []
    const unverified = item.unverified_episodes || []
    const future = item.future_episodes || []
    const namePrefix = item.season_name ? `「${item.season_name}」· ` : ''
    if (!missing.length && !storagePending.length && !unverified.length) {
      if (future.length) return `${namePrefix}未播 ${future.length} 集：${episodeRanges(future)}`
      return `${namePrefix}${item.summary?.unverified ? '含未确认条目' : '本季已完整'}`
    }
    const parts: string[] = []
    if (missing.length) parts.push(`缺 ${missing.length} 集：${episodeRanges(missing)}`)
    if (storagePending.length) parts.push(`存储已有待入库 ${storagePending.length} 集：${episodeRanges(storagePending)}`)
    if (unverified.length) parts.push(`待核实 ${unverified.length} 集：${episodeRanges(unverified)}`)
    if (future.length) parts.push(`未播 ${future.length} 集`)
    return `${namePrefix}${parts.join(' · ')}`
  }
  if (item.isMovieUnit) {
    const stateText = item.eligibility === 'future'
      ? `即将上映${item.date ? ' · ' + item.date : ''}`
      : item.storage_state === 'present'
        ? (item.storage_sync_state === 'timeout' ? '存储已有·同步入库超时' : '存储已有·待同步入库')
        : (LABELS[item.inventory_state] || item.inventory_state)
    return `${stateText}${item.collection_title ? ' · ' + item.collection_title : ''}`
  }
  const missing = (item.movies || []).filter((movie: any) => movie.inventory_state !== 'owned' && movie.storage_state !== 'present' && !movie.ignored && movie.eligibility === 'eligible')
  const pendingMovies = (item.movies || []).filter((movie: any) => movie.storage_state === 'present' && !movie.ignored && movie.eligibility === 'eligible')
  if (!missing.length && !pendingMovies.length) {
    const future = (item.movies || []).filter((movie: any) => !movie.ignored && movie.eligibility === 'future')
    if (future.length) {
      const names = future.slice(0, 2).map((movie: any) => `《${movie.title}》${movie.date ? `(${movie.date})` : movie.year ? `(${movie.year})` : ''}`)
      return `即将上映：${names.join('、')}${future.length > 2 ? ` 等 ${future.length} 部` : ''}`
    }
    return `已拥有 ${item.summary?.owned || 0} / 应有 ${item.summary?.expected || 0}`
  }
  const segs: string[] = []
  if (missing.length) {
    const names = missing.slice(0, 3).map((movie: any) => `《${movie.title}》${movie.year ? `(${movie.year})` : ''}`)
    segs.push(`缺：${names.join('、')}${missing.length > 3 ? ` 等 ${missing.length} 部` : ''}`)
  }
  if (pendingMovies.length) {
    const names = pendingMovies.slice(0, 2).map((movie: any) => `《${movie.title}》`)
    segs.push(`存储已有待入库：${names.join('、')}${pendingMovies.length > 2 ? ` 等 ${pendingMovies.length} 部` : ''}`)
  }
  return segs.join(' · ')
}

export function seasonTags(item: CatalogItem) {
  if (!item.isTvGroup) return []
  return (item.seasons || []).slice(0, 8).map((season: CatalogItem) => ({
    key: season.key,
    label: `S${String(season.season ?? 0).padStart(2, '0')}`,
    name: String(season.season_name || ''),
    standalone: Boolean(season.season_name_standalone),
    missing: season.summary?.missing || 0,
    unverified: season.summary?.unverified || 0,
    future: season.summary?.future || 0,
  }))
}

export function singleTargetMovie(card: CatalogItem): CatalogItem | null {
  if (card.media_type !== 'movie' || card.isMovieUnit) return null
  const movies = card.movies || []
  const actionableIds = new Set((card.actionable_targets || []).map((t: CatalogItem) => String(t.media_id)))
  const actionableMovies = movies.filter((m: CatalogItem) => actionableIds.has(String(m.media_id)))
  if (actionableMovies.length === 1) return singleMovieCard(actionableMovies[0])
  const missingMovies = movies.filter((m: CatalogItem) => m.inventory_state !== 'owned' && !m.ignored && m.eligibility === 'eligible')
  if (missingMovies.length === 1) return singleMovieCard(missingMovies[0])
  if (movies.length === 1) return singleMovieCard(movies[0])
  return null
}

export function taskKindLabel(kind: string): string {
  const map: Record<string, string> = {
    baseline: '首次扫描',
    poll: '增量轮询',
    dirty_refresh: '局部增量刷新',
    target_refresh: '缺口复查',
    reconcile: '全库复查',
    metadata_retry: '元数据重试',
    report_rebuild: '重算报告',
    proof_withdrawal: '旧证据撤回',
  }
  return map[kind] || kind || '扫描任务'
}

export function taskPhase(task: any): string {
  const phases: Record<string, string> = {
    discover: '准备读取', libraries: '读取媒体库', inventory: '读取库存',
    identity_queue: '准备身份核对', identity: '核对作品身份', index: '整理作品索引', metadata: '补全媒体信息',
    rebuild_index: '更新库存索引', rebuild_groups: '重算缺口', storage_verify: '核验网盘存储', publish: '生成报告', changed: '读取变更',
    poll_done: '完成变更轮询', dirty_step: '更新变更目标', dirty_apply: '更新变更目标', dirty_finish: '汇总增量报告',
    recheck_server: '核对服务器', recheck_access: '核对读取范围', recheck_libraries: '核对媒体库',
    recheck_inventory: '复查库存', recheck_between: '准备第二遍复查', recheck_final_server: '核验服务器',
    recheck_final_access: '核验读取范围', recheck_final_libraries: '核验媒体库', done: '已完成',
  }
  return phases[task?.phase] || task?.phase || LABELS[task?.state] || ''
}

export function taskProgress(task: any): string {
  if (task.phase === 'metadata') return `已完成 ${task.metadata_done || 0}，待处理 ${task.metadata_pending ?? (task.metadata_queue || []).length}`
  if (task.phase === 'dirty_step' || task.phase === 'dirty_apply') return `已处理 ${task.dirty_done || 0} / ${task.dirty_count || 0} 个变更`
  if (task.phase === 'storage_verify') return `已核对 ${task.storage_done || 0} / ${task.storage_total || 0} 个目标`
  if (task.total != null) {
    let retryCount = 0
    if (typeof task.library_retries === 'number') {
      retryCount = task.library_retries
    } else if (task.library_retries && typeof task.library_retries === 'object') {
      const libId = task.libraries?.[task.library_index ?? 0]?.id
      if (libId && typeof task.library_retries[libId] === 'number') {
        retryCount = task.library_retries[libId]
      } else {
        for (const value of Object.values(task.library_retries)) {
          if (typeof value === 'number' && Number.isFinite(value)) retryCount += value
        }
      }
    }
    const retry = retryCount > 0 ? ` · 库重试 ${retryCount}` : ''
    return `当前库 ${task.offset || 0} / ${task.total}${retry}`
  }
  if (task.phase === 'identity') return `已核对 ${task.identity_done || 0} 个目标`
  return task.pass_number ? `第 ${task.pass_number} 遍` : ''
}

const ACTIVE_SUB_STATES = new Set(['R', 'N', '订阅中', '下载中', '洗版中', '已订阅', 'ACTIVE', 'SUBSCRIBED', 'DOWNLOADING', 'RUNNING'])
export function isSubscriptionActiveState(state: unknown): boolean {
  return ACTIVE_SUB_STATES.has(String(state || '').trim().toUpperCase())
}

export function subscriptionStateLabel(state: unknown): string {
  const key = String(state || '').trim().toUpperCase()
  const map: Record<string, string> = {
    R: '订阅中', N: '新建', P: '等待中', S: '已暂停',
  }
  return map[key] || (key || '未知')
}

export const DIAGNOSTIC_LABELS: Record<string, string> = {
  SEASON_NOT_IN_TMDB: '季号与 TMDB 不符',
  NUMBERING_SUSPECT: '季集编号异常',
  IDENTITY_SCOPE_UNVERIFIED: '库内含未识别条目',
  METADATA_INCOMPLETE: '元数据待补全',
  COVERAGE_INCOMPLETE: '尚未全库复查',
  TARGET_RECHECK_REQUIRED: '待复查确认',
  STORAGE_PRESENT_PENDING_SYNC: '网盘已有，待同步入库',
  STORAGE_SYNC_TIMEOUT: '网盘已有，同步入库超时',
  STORAGE_VERIFY_PENDING: '网盘核验待重试',
}

export function diagnosticSummary(codes?: string[]): string {
  if (!Array.isArray(codes) || !codes.length) return ''
  const labels: string[] = []
  for (const code of codes) {
    const label = DIAGNOSTIC_LABELS[code]
    if (label && !labels.includes(label)) labels.push(label)
  }
  return labels.join('、')
}

export function subscriptionRangeText(sub: CatalogItem): string {
  if (!sub) return ''
  const parts: string[] = []
  if (sub.season != null) parts.push(`S${String(sub.season).padStart(2, '0')}`)
  if (sub.start_episode != null || sub.total_episode != null) {
    const start = sub.start_episode ?? 1
    const end = sub.total_episode != null ? `E${String(sub.total_episode).padStart(2, '0')}` : '末集'
    parts.push(`E${String(start).padStart(2, '0')}–${end}`)
  } else if (sub.season != null) {
    parts.push('整季')
  }
  if (sub.episode_group) parts.push(`剧集组 ${sub.episode_group}`)
  return parts.join(' · ')
}
