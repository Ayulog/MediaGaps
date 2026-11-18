<script setup lang="ts">
import { ref, shallowRef, markRaw, reactive, toRefs, computed, watch, onMounted, onUnmounted, nextTick, inject } from 'vue'
import { client } from './api'
import PosterImage from './PosterImage'
import { withPresentation, needsPresentation, readHostPresentation, posterSettings, type PosterSettings, type Presentation } from './presentation'
import { DEFAULT_PREFERENCES, normalizePreferences, prepareCatalog, queryCatalog, collectTargets, uniqueTargets, targetFromItem, targetFromMovie, targetKey, chunkTargets, subscriptionState, ratingOf, numberOrNull, singleMovieCard } from './catalog'
import { readCatalogPreview, writeCatalogPreview } from './catalog-cache'
import { createRefreshCoordinator } from './refresh-coordinator'

type AnyItem = Record<string, any>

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
const nativeSubscribeFn = inject<any>('moviepilot:nativeSubscribe', props.nativeSubscribe || null) || sdk?.subscriptions?.create || null
const subscriptionManagerFn = inject<any>('moviepilot:subscriptionManager', props.subscriptionManager || null) || sdk?.subscriptions?.manage || null

const request = (method: string, path: string, body?: unknown, key?: string, timeoutMs = 15000) =>
  client(props.api, props.pluginId)(method, path, body, key, timeoutMs)

const pageElement = ref<HTMLElement | null>(null)
const posterConfig = shallowRef<PosterSettings>()
const theme = ref<'light' | 'dark'>('light')
const tab = ref<'gaps' | 'ignore' | 'settings'>('gaps')
const activityCount = ref(0)
const loading = computed(() => activityCount.value > 0)
const busyKeys = ref(new Set<string>())
const error = ref('')
const toast = ref<{ message: string; type: 'success' | 'info' | 'warning' | 'error' } | null>(null)
let toastTimer: ReturnType<typeof setTimeout> | null = null
let disposed = false
let coverageTimer: ReturnType<typeof setTimeout> | null = null
let scanTimer: ReturnType<typeof setTimeout> | null = null
let previewTimer: ReturnType<typeof setTimeout> | null = null
let coverageRefreshAttempts = 0
let scanPollErrors = 0
let themeCleanup: (() => void) | undefined
let themeObserver: MutationObserver | undefined

function identityScope() {
  let snapshot: any = null
  try { snapshot = sdk?.environment?.getSnapshot?.() } catch {}
  const userId = snapshot?.user?.id ?? snapshot?.currentUser?.id ?? sdk?.context?.userId
  const instanceId = sdk?.context?.instanceId ?? sdk?.context?.pluginId ?? props.pluginId
  const base = `${window.location.origin}:${props.pluginId}:${instanceId}`
  return { preferences: `${base}:${userId ?? 'preferences'}`, preview: userId == null ? null : `${base}:${userId}` }
}
const storageScope = identityScope()
const preferenceKey = `mediagaps:preferences:v2:${storageScope.preferences}`
function restoredPreferences() {
  try { return normalizePreferences(JSON.parse(localStorage.getItem(preferenceKey) || '{}')) }
  catch { return normalizePreferences({}) }
}
const preferences = reactive(restoredPreferences())
const { searchQuery, statusFilter, typeFilter, gapFilter, subscriptionFilter, seasonGapFilter,
  ratingMin, votesMin, unratedOnly, secondarySort, secondaryDirection,
  yearMin, yearMax, completionMin, completionMax, missingMin, groupTvSeasons, sortBy, sortDirection, viewMode } = toRefs(preferences)
function recentYears(count: number) {
  const year = new Date().getFullYear()
  yearMin.value = year - count + 1
  yearMax.value = year
}
const moreFilters = ref(false)
const catalog = shallowRef<any>(null)
const artwork = shallowRef<Presentation>({})
const catalogItems = computed<AnyItem[]>(() => withPresentation(catalog.value?.items || [], artwork.value))
const attemptedGroups = new Set<string>()
let artworkTimer: ReturnType<typeof setTimeout> | undefined
let artworkBusy = false
const artworkReady = ref(false)
let artworkMode = 0
const catalogRefreshing = ref(false)
const catalogFetched = ref(false)
const catalogError = ref('')
const catalogPreview = computed(() => Boolean(catalog.value?.preview))
const mutationsReady = computed(() => catalogFetched.value && !catalogPreview.value && Boolean(catalog.value?.report))
const renderLimit = ref(48)
const selectedKeys = ref<string[]>([])
const lastSelectIndex = ref<number | null>(null)
const operationResults = shallowRef<AnyItem[]>([])
const resultLimit = ref(50)
const batchProgress = ref<{ done: number; total: number } | null>(null)
const lastIntent = ref<'fill_gap' | 'upgrade'>('fill_gap')
const retryableTargets = computed(() => operationResults.value.filter(r => ['FAILED', 'NOT_SENT', 'UNKNOWN'].includes(r.status)).map(r => r.originalTarget))
const resultCounts = computed(() => ({
  created: operationResults.value.filter(r => r.status === 'CREATED').length,
  skipped: operationResults.value.filter(r => r.status === 'SKIPPED_EXISTING').length,
  failed: operationResults.value.filter(r => !['CREATED', 'SKIPPED_EXISTING'].includes(r.status)).length,
}))

const detail = shallowRef<any>(null)
const detailMovies = computed(() => detail.value?.kind === 'movie'
  ? withPresentation([detail.value.card], artwork.value)[0].movies || [] : [])
const detailRows = ref<AnyItem[]>([])
const detailMovieSelection = ref<string[]>([])
const detailDialog = ref<HTMLDialogElement | null>(null)

const settings = ref<any>(null)
const settingsDraft = ref<any>(null)
const settingsRevision = ref('')
const scans = ref<any[]>([])
const activeScans = computed(() => scans.value.filter(task => ['QUEUED', 'RUNNING', 'PAUSED'].includes(task.state)))
const validation = ref<any>(null)
const suspects = ref<any>(null)
const cleanupInfo = ref<any>(null)

const rules = ref<any[]>([])
const ignoreSearch = ref('')
const ignoreKind = ref('all')
const ignoreSelection = ref<string[]>([])

const summary = computed(() => catalog.value?.summary || {})
const statusLabels: Record<string, string> = {
  actionable: '待补缺',
  all_gaps: '全部缺口',
  covered: '已订阅中',
  unverified: '含待核实',
  owned: '已完整/可洗版',
  all: '全部',
}
const statusOrder = ['actionable', 'all_gaps', 'covered', 'unverified', 'owned', 'all']
const labels: Record<string, string> = {
  owned: '已拥有', missing: '缺失', unverified: '待核实', future: '未到日期', unknown_date: '日期未知',
  eligible: '已到日期', READY: '可创建', CREATED: '已创建', SKIPPED_EXISTING: '已存在',
  QUEUED: '排队中', RUNNING: '处理中', PAUSED: '已暂停', CANCELLED: '已取消',
  CREATED_OK: '已创建', SUCCEEDED: '已完成', FAILED: '失败', UNKNOWN: '结果待核对', NOT_SENT: '尚未提交',
  CONFLICT_EXISTING_RANGE: '已有订阅范围不同', CONFLICT_EXISTING_MODE: '已有订阅模式不同',
}

function showToast(message: string, type: 'success' | 'info' | 'warning' | 'error' = 'success') {
  toast.value = { message, type }
  if (toastTimer) clearTimeout(toastTimer)
  toastTimer = setTimeout(() => { toast.value = null }, 3000)
  try {
    const target = hostToast?.[type] || hostToast?.info
    target?.(message)
  } catch {}
}

function errorText(e: any) {
  return e?.message || e?.code || '操作失败'
}

async function guard(fn: () => Promise<void>, silent = false) {
  if (!silent) activityCount.value += 1
  error.value = ''
  try { await fn() } catch (e: any) {
    error.value = errorText(e)
    showToast(error.value, 'error')
  } finally { if (!silent) activityCount.value -= 1 }
}

async function cardAction(key: string, fn: () => Promise<void>) {
  if (busyKeys.value.has(key)) return
  busyKeys.value = new Set([...busyKeys.value, key])
  try { await guard(fn, true) }
  finally { const next = new Set(busyKeys.value); next.delete(key); busyKeys.value = next }
}
function isBusy(key: string) { return busyKeys.value.has(key) }

function requireCurrentCatalog() {
  if (!disposed && mutationsReady.value) return true
  showToast('请先成功读取当前报告，再执行订阅或忽略', 'info')
  return false
}

function applyCatalog(result: any, authoritative = true) {
  if (disposed) return
  catalog.value = markRaw(result)
  if (authoritative) catalogFetched.value = true
  const valid = new Set(displayItems.value.map(item => item.key))
  selectedKeys.value = selectedKeys.value.filter(key => valid.has(key))
  if (detail.value?.card) {
    const old = detail.value
    const candidates = prepareCatalog(catalogItems.value, old.card.isMovieUnit ? 'movie' : 'all', Boolean(old.card.isTvGroup))
    const updated = candidates.find(item => item.key === old.card.key)
    if (updated) detail.value = { ...old, card: updated }
  }
}

function scheduleCoverageRefresh() {
  if (coverageTimer) clearTimeout(coverageTimer)
  const coverage = catalog.value?.coverage
  if (!coverage?.refresh_pending || coverageRefreshAttempts >= 5 || disposed) return
  coverageRefreshAttempts += 1
  coverageTimer = setTimeout(() => { coverageTimer = null; void refreshCatalog(true) }, 3000)
}

async function readCatalog(silent: boolean): Promise<void> {
  if (disposed) return
  catalogRefreshing.value = true
  catalogError.value = ''
  const started = performance.now()
  try {
    const result = await request('get', 'reports/catalog', undefined, undefined, 12000)
    if (disposed) return
    applyCatalog(result)
    if (result?.report && artworkMode !== (result.presentation_version ? 2 : 1)) {
      artworkMode = result.presentation_version ? 2 : 1
      if (artworkMode === 2) void loadArtworkIndex()
      else artworkReady.value = true
    }
    console.info('[MediaGaps] catalog', { elapsed_ms: Math.round(performance.now() - started), items: result?.items?.length || 0, source: result?.cache?.source || 'server' })
    scheduleCoverageRefresh()
    if (previewTimer) clearTimeout(previewTimer)
    previewTimer = setTimeout(() => { if (!disposed) void writeCatalogPreview(storageScope.preview, result) }, 250)
  } catch (e: any) {
    if (disposed) return
    catalogError.value = errorText(e)
    if (!silent) showToast(catalogError.value, 'warning')
  } finally { if (!disposed) catalogRefreshing.value = false }
}
const catalogReads = createRefreshCoordinator(readCatalog, () => disposed)
function refreshCatalog(silent = false, afterCurrent = false): Promise<void> {
  if (!silent) { coverageRefreshAttempts = 0; attemptedGroups.clear() }
  return catalogReads.refresh(silent, afterCurrent)
}

const preparedItems = computed(() => prepareCatalog(catalogItems.value, typeFilter.value, groupTvSeasons.value))
const catalogQuery = computed(() => queryCatalog(preparedItems.value, preferences))
const counts = computed(() => catalogQuery.value.counts)
const displayItems = computed(() => catalogQuery.value.items)
const selectedKeySet = computed(() => new Set(selectedKeys.value))
const selectedCards = computed(() => displayItems.value.filter(item => selectedKeySet.value.has(item.key)))
const selectedFillTargets = computed(() => collectTargets(selectedCards.value))
const selectedUpgradeTargets = computed(() => collectTargets(selectedCards.value, true))
const renderedItems = computed(() => displayItems.value.slice(0, renderLimit.value))
const ratingQuery = computed(() => numberOrNull(ratingMin.value) !== null || numberOrNull(votesMin.value) !== null ||
  unratedOnly.value || sortBy.value === 'rating' || secondarySort.value === 'rating')
const incompleteRatings = computed(() => ratingQuery.value && preparedItems.value.some(card =>
  (card.media_type === 'tv' ? [card] : card.movies || []).some((row: AnyItem) =>
    row.vote_count == null && row.vote_average == null && !artwork.value[row.media_type + ':' + row.media_id])))
function groupKey(card: AnyItem): string {
  return card.collection_key || card.seasons?.[0]?.key || card.key
}
function nextArtworkGroup() {
  if (tab.value !== 'gaps' || !artworkReady.value || !mutationsReady.value) return
  const find = (cards: AnyItem[]) => cards.find(card => !attemptedGroups.has(groupKey(card)) && needsPresentation(card, artwork.value, posterConfig.value?.domain))
  return find(renderedItems.value) || (ratingQuery.value && find(preparedItems.value))
}
function scheduleArtwork() {
  if (disposed || artworkBusy || artworkTimer || !nextArtworkGroup()) return
  artworkTimer = setTimeout(async () => {
    artworkTimer = undefined
    const card = nextArtworkGroup()
    if (!card || disposed) return
    const key = groupKey(card)
    attemptedGroups.add(key)
    artworkBusy = true
    try {
      const rows = artworkMode === 1 ? await readHostPresentation(props.api, key) :
        await request('get', 'reports/presentation/' + encodeURIComponent(key), undefined, undefined, 20000)
      if (!disposed) artwork.value = { ...artwork.value, ...rows }
    } catch { /* Keep the report usable. A manual refresh retries unavailable groups. */ }
    finally { artworkBusy = false; scheduleArtwork() }
  }, 300)
}
watch([renderedItems, ratingQuery, artworkReady, tab], scheduleArtwork)

async function loadArtworkIndex() {
  try {
    const rows = await request('get', 'reports/presentation')
    if (!disposed) artwork.value = { ...rows, ...artwork.value }
  } catch { /* Visible cards can still request their individual metadata. */ }
  finally { if (!disposed) artworkReady.value = true }
}
const activeFilterCount = computed(() => [gapFilter.value !== 'all', subscriptionFilter.value !== 'all', seasonGapFilter.value !== 'all',
  unratedOnly.value, numberOrNull(ratingMin.value) !== null, numberOrNull(votesMin.value) !== null,
  numberOrNull(yearMin.value) !== null, numberOrNull(yearMax.value) !== null,
  numberOrNull(completionMin.value) !== null, numberOrNull(completionMax.value) !== null,
  numberOrNull(missingMin.value) !== null].filter(Boolean).length)
const rangeError = computed(() => {
  const p = normalizePreferences(preferences)
  if (p.yearMin !== null && p.yearMax !== null && p.yearMin > p.yearMax) return '开始年份不能晚于结束年份'
  if (p.completionMin !== null && p.completionMax !== null && p.completionMin > p.completionMax) return '完整率下限不能大于上限'
  return ''
})
const coverageHint = computed(() => {
  const c = catalog.value?.coverage
  if (c?.status === 'pending') return '正在后台读取订阅状态，缺口目录已可浏览。'
  if (c?.status === 'stale') return '当前显示上次订阅状态，后台更新完成后会刷新。'
  if (c?.status === 'error') return '订阅状态暂时读取失败，保留上次结果；新建时仍会检查现有订阅。'
  return ''
})

function clearFilters() {
  Object.assign(preferences, { ...DEFAULT_PREFERENCES, statusFilter: 'all', groupTvSeasons: groupTvSeasons.value,
    viewMode: viewMode.value, sortBy: sortBy.value, sortDirection: sortDirection.value })
}

// A group key can stay visible while a member filter changes its action targets.
watch([searchQuery, ratingMin, votesMin, unratedOnly, yearMin, yearMax, gapFilter, subscriptionFilter],
  () => { selectedKeys.value = [] })

watch(preferences, () => {
  renderLimit.value = 48
  lastSelectIndex.value = null
  try { localStorage.setItem(preferenceKey, JSON.stringify(normalizePreferences(preferences))) } catch {}
}, { deep: true })

function toggleSelected(key: string, value?: boolean) {
  const has = selectedKeys.value.includes(key)
  const next = value === undefined ? !has : value
  if (next && !has) selectedKeys.value = [...selectedKeys.value, key]
  if (!next && has) selectedKeys.value = selectedKeys.value.filter(item => item !== key)
}

function isSelected(item: AnyItem) { return selectedKeySet.value.has(item.key) }

function toggleSelect(item: AnyItem, index: number, event: MouseEvent) {
  const desired = !isSelected(item)
  if (event.shiftKey && lastSelectIndex.value !== null) {
    const start = Math.min(lastSelectIndex.value, index)
    const end = Math.max(lastSelectIndex.value, index)
    const next = new Set(selectedKeys.value)
    for (let i = start; i <= end; i += 1) {
      const key = displayItems.value[i]?.key
      if (!key) continue
      if (desired) next.add(key); else next.delete(key)
    }
    selectedKeys.value = Array.from(next)
  } else {
    toggleSelected(item.key, desired)
  }
  lastSelectIndex.value = index
}

function selectAllCurrent() {
  selectedKeys.value = Array.from(new Set([...selectedKeys.value, ...displayItems.value.map(item => item.key)]))
}

function invertCurrent() {
  const keys = new Set(displayItems.value.map(item => item.key))
  const next = new Set(selectedKeys.value.filter(key => !keys.has(key)))
  for (const key of keys) if (!selectedKeys.value.includes(key)) next.add(key)
  selectedKeys.value = Array.from(next)
}

function clearSelection() { selectedKeys.value = [] }

function ratingLabel(card: AnyItem) {
  const rating = ratingOf(card)
  if (rating == null) return '暂无评分'
  return (card.movies?.length > 1 ? 'TMDB 最高 ' : 'TMDB ') + rating.toFixed(1)
}

function seasonLabel(item: AnyItem) {
  return item.season === null || item.season === undefined ? '' : `第 ${item.season} 季`
}

function episodeRanges(values: number[]) {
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

function missingText(item: AnyItem) {
  if (item.isTvGroup) {
    const parts = (item.seasons || []).filter((season: AnyItem) => (season.summary?.missing || 0) + (season.summary?.unverified || 0) > 0).slice(0, 4).map((season: AnyItem) => {
      const bits = []
      if (season.summary?.missing) bits.push(`缺${season.summary.missing}`)
      if (season.summary?.unverified) bits.push(`待核实${season.summary.unverified}`)
      return `S${String(season.season ?? 0).padStart(2, '0')} ${bits.join('/')}`
    })
    return parts.length ? `${parts.join(' · ')}${item.seasons?.length > 4 ? ' · 更多见详情' : ''}` : `${item.seasons?.length || 0} 季，暂无合格缺口`
  }
  if (item.media_type === 'tv') {
    const missing = item.missing_episodes || []
    const unverified = item.unverified_episodes || []
    if (!missing.length && !unverified.length) return item.summary?.unverified ? '含未确认条目' : '本季已完整'
    const parts: string[] = []
    if (missing.length) parts.push(`缺 ${missing.length} 集：${episodeRanges(missing)}`)
    if (unverified.length) parts.push(`待核实 ${unverified.length} 集：${episodeRanges(unverified)}`)
    return parts.join(' · ')
  }
  if (item.isMovieUnit) return `${labels[item.inventory_state] || item.inventory_state}${item.collection_title ? ' · ' + item.collection_title : ''}`
  const missing = (item.movies || []).filter((movie: any) => movie.inventory_state !== 'owned' && !movie.ignored && movie.eligibility === 'eligible')
  if (!missing.length) return `已拥有 ${item.summary?.owned || 0} / 应有 ${item.summary?.expected || 0}`
  const names = missing.slice(0, 3).map((movie: any) => `《${movie.title}》${movie.year ? `(${movie.year})` : ''}`)
  return `缺：${names.join('、')}${missing.length > 3 ? ` 等 ${missing.length} 部` : ''}`
}

function seasonTags(item: AnyItem) {
  if (!item.isTvGroup) return []
  return (item.seasons || []).slice(0, 8).map((season: AnyItem) => ({
    key: season.key,
    label: `S${String(season.season ?? 0).padStart(2, '0')}`,
    missing: season.summary?.missing || 0,
    unverified: season.summary?.unverified || 0,
  }))
}

function ignoreItemsForCards(cards: AnyItem[]) {
  const items: any[] = []
  for (const card of cards) {
    if (card.isMovieUnit) {
      items.push({ kind: 'unit', target: card.key, reason: '忽略电影' })
    } else if (card.totalMovies != null) {
      for (const movie of card.movies) items.push({kind: 'unit', target: movie.key, reason: '忽略匹配电影'})
    } else if (card.isTvGroup) {
      for (const season of card.seasons || []) items.push({ kind: 'season', target: season.key, reason: '批量忽略' })
    } else if (card.media_type === 'tv') {
      items.push({ kind: 'season', target: card.key, reason: '忽略本季' })
    } else {
      items.push({ kind: 'collection', target: card.key, reason: '忽略本合集' })
    }
  }
  return items
}

function requestKey() {
  return globalThis.crypto?.randomUUID?.() || `mg-${Date.now()}-${Math.random().toString(36).slice(2)}`
}

async function quickSubscribeTargets(targets: any[], intent: 'fill_gap' | 'upgrade' = 'fill_gap', force = false) {
  if (batchProgress.value) { showToast('上一批操作仍在处理，请等待结果', 'info'); return null }
  if (!requireCurrentCatalog()) return null
  const unique = uniqueTargets(targets)
  if (!unique.length) { showToast(intent === 'upgrade' ? '所选项目没有已拥有的洗版目标' : '没有可补缺的目标', 'info'); return null }
  const chunks = chunkTargets(unique, 20)
  const outcomes: AnyItem[] = []
  lastIntent.value = intent
  resultLimit.value = 50
  operationResults.value = []
  batchProgress.value = { done: 0, total: unique.length }
  let stop = false
  try {
    for (const chunk of chunks) {
      if (stop || disposed) {
        outcomes.push(...chunk.map(target => ({ originalTarget: target, status: 'NOT_SENT', message: '前一批结果待核对，此项尚未提交' })))
        continue
      }
      const key = requestKey()
      try {
        const payload = force ? { intent, targets: chunk, force: true } : { intent, targets: chunk }
        const result = await request('post', 'quick-subscribe', payload, key, 120000)
        const rows = result?.items || []
        for (const target of chunk) {
          const row = rows.find((r: AnyItem) => String(r.target?.media_id) === String(target.media_id)
            && (!r.target?.media_type || r.target.media_type === target.media_type)
            && (r.target?.season ?? null) === (target.season ?? null)
            && (r.target?.media_source || 'themoviedb') === (target.media_source || 'themoviedb'))
          outcomes.push(row ? { ...row, originalTarget: target } : { originalTarget: target, status: 'UNKNOWN', message: '未收到此目标的明确结果，请在 MP 中核对' })
        }
        stop = outcomes.some(row => row.status === 'UNKNOWN')
      } catch (e: any) {
        const definitelyRejected = (e.status >= 400 && e.status < 500) || ['CAPABILITY_UNAVAILABLE', 'PLUGIN_DISABLED', 'REPORT_REQUIRED', 'INVALID_REQUEST'].includes(e.code)
        const status = definitelyRejected ? 'FAILED' : 'UNKNOWN'
        outcomes.push(...chunk.map(target => ({ originalTarget: target, status, message: errorText(e), request_key: key })))
        stop = true
      }
      operationResults.value = [...outcomes]
      batchProgress.value = { done: outcomes.length, total: unique.length }
    }
    operationResults.value = outcomes
    const created = outcomes.filter(r => r.status === 'CREATED').length
    const skipped = outcomes.filter(r => r.status === 'SKIPPED_EXISTING').length
    const failed = outcomes.length - created - skipped
    showToast(`${intent === 'upgrade' ? '洗版' : '补缺'}：创建 ${created}，已存在 ${skipped}${failed ? `，需处理 ${failed}` : ''}`, failed ? 'warning' : 'success')
    await refreshCatalog(true, true)
    return { created, skipped, failed, items: outcomes }
  } finally { batchProgress.value = null }
}

async function quickCard(card: AnyItem, intent: 'fill_gap' | 'upgrade' = 'fill_gap') {
  await cardAction(card.key, async () => { await quickSubscribeTargets(collectTargets([card], intent === 'upgrade'), intent) })
}

async function batchQuick(intent: 'fill_gap' | 'upgrade') {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => {
    const result = await quickSubscribeTargets(collectTargets(cards, intent === 'upgrade'), intent)
    if (!result) return
    const failed = new Set(result.items.filter(r => !['CREATED', 'SKIPPED_EXISTING'].includes(r.status)).map(r => targetKey(r.originalTarget)))
    selectedKeys.value = cards.filter(card => collectTargets([card], intent === 'upgrade').some(target => failed.has(targetKey(target)))).map(card => card.key)
  })
}

async function retryFailedTargets() {
  const targets = [...retryableTargets.value]
  await guard(async () => { await quickSubscribeTargets(targets, lastIntent.value, true) })
}

async function ignoreCards(cards: AnyItem[]) {
  if (!requireCurrentCatalog()) return
  let added = 0
  try {
    for (const items of chunkTargets(ignoreItemsForCards(cards), 100)) {
      const result = await request('post', 'ignore-rules/batch', { items })
      added += result?.added || 0
    }
    showToast(`已忽略 ${added} 项`, 'success')
  } catch (e: any) {
    throw new Error(`已完成忽略 ${added} 项；后续项目未完成：${errorText(e)}`)
  } finally { await refreshCatalog(true, true) }
}

async function batchIgnore() {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => { await ignoreCards(cards); clearSelection() })
}

async function ignoreCard(card: AnyItem) {
  await cardAction(card.key, async () => { await ignoreCards([card]) })
}

function firstSeason(card: AnyItem) {
  if (!card.isTvGroup) return card
  const seasons = card.seasons || []
  return (
    seasons.find((s: AnyItem) => (s.actionable_targets || []).length > 0) ||
    seasons.find((s: AnyItem) => (s.summary?.missing || 0) + (s.summary?.unverified || 0) > 0) ||
    seasons[0] ||
    card
  )
}

function singleTargetMovie(card: AnyItem): AnyItem | null {
  if (card.media_type !== 'movie' || card.isMovieUnit) return null
  const movies = card.movies || []
  const actionableIds = new Set((card.actionable_targets || []).map((t: AnyItem) => String(t.media_id)))
  const actionableMovies = movies.filter((m: AnyItem) => actionableIds.has(String(m.media_id)))
  if (actionableMovies.length === 1) return singleMovieCard(actionableMovies[0])
  const missingMovies = movies.filter((m: AnyItem) => m.inventory_state !== 'owned' && !m.ignored && m.eligibility === 'eligible')
  if (missingMovies.length === 1) return singleMovieCard(missingMovies[0])
  if (movies.length === 1) return singleMovieCard(movies[0])
  return null
}

function nativeMedia(card: AnyItem) {
  const item = firstSeason(card)
  return {
    media_source: 'themoviedb',
    media_id: String(item.media_id),
    type: item.media_type === 'movie' ? '电影' : '电视剧',
    title: item.title,
    year: item.year ?? undefined,
    season: item.media_type === 'tv' && item.season !== null && item.season !== undefined ? Number(item.season) : undefined,
    poster_path: item.poster ?? undefined,
  }
}

function resourceMedia(card: AnyItem) {
  const item = firstSeason(card)
  return {
    media_source: 'themoviedb',
    media_id: String(item.media_id),
    type: item.media_type === 'movie' ? '电影' : '电视剧',
    title: item.title,
    year: item.year ?? undefined,
    season: item.media_type === 'tv' && item.season !== null && item.season !== undefined ? Number(item.season) : undefined,
  }
}

async function openMpSearch(card: AnyItem) {
  if (card.media_type === 'movie' && !card.isMovieUnit) {
    const single = singleTargetMovie(card)
    if (single) { card = single }
    else { await openDetail(card); showToast('请在合集详情中选择要搜索的电影', 'info'); return }
  }
  const item = firstSeason(card)
  const media = resourceMedia(card)
  try {
    if (sdk?.resources?.search) {
      const result = await sdk.resources.search({ keyword: item.title, media })
      if (result?.success) return
    }
    if (sdk?.navigation?.push) {
      const result = await sdk.navigation.push({
        path: '/resource',
        query: { keyword: item.title, type: media.type, media_source: 'themoviedb', media_id: String(item.media_id), season: media.season },
      })
      if (result?.success) return
    }
  } catch {}
  window.location.hash = '#/resource?keyword=' + encodeURIComponent(item.title)
}

async function openNativeSubscribe(card: AnyItem) {
  if (!requireCurrentCatalog()) return
  if (card.media_type === 'movie' && !card.isMovieUnit) {
    const single = singleTargetMovie(card)
    if (single) { card = single }
    else {
      await openDetail(card)
      showToast('请在合集详情中选择要订阅的电影', 'info')
      return
    }
  }
  await cardAction(card.key, async () => {
    const media = nativeMedia(card)
    if (nativeSubscribeFn) {
      try {
        const result = await nativeSubscribeFn(media)
        if (result?.success) { showToast('已打开 MoviePilot 原生订阅', 'success'); return }
        if (result?.cancelled || ['CANCELLED', 'PERMISSION_DENIED', 'HOST_DISPOSED'].includes(result?.code)) {
          if (result?.message) showToast(result.message, 'info')
          return
        }
      } catch (e: any) {
        if (['CANCELLED', 'PERMISSION_DENIED', 'HOST_DISPOSED'].includes(e?.code)) return
      }
    }
    const targets = card.isMovieUnit ? [targetFromMovie(card)] : collectTargets([card])
    await quickSubscribeTargets(targets, 'fill_gap')
  })
}

async function openMpDetail(card: AnyItem) {
  const item = firstSeason(card)
  if (sdk?.media?.detail) {
    try {
      const result = await sdk.media.detail({
        media_source: 'themoviedb', media_id: String(item.media_id),
        type: item.media_type === 'movie' ? '电影' : '电视剧',
        title: item.title, year: item.year ?? undefined, season: item.season ?? undefined,
      })
      if (result?.success) return
    } catch {}
  }
  window.open(`https://www.themoviedb.org/${item.media_type === 'tv' ? 'tv' : 'movie'}/${item.media_id}`, '_blank')
}

async function manageSubscription(card: AnyItem, action: 'edit' | 'search' = 'edit') {
  if (!requireCurrentCatalog()) return
  const subscriptionId = (card.subscription_ids || [])[0]
  if (!subscriptionId) { showToast('没有找到对应订阅', 'info'); return }
  if (!subscriptionManagerFn) { showToast('宿主未提供订阅管理能力', 'warning'); return }
  try {
    const result = await subscriptionManagerFn({ action, subscriptionId: Number(subscriptionId), onChanged: () => refreshCatalog(true, true) })
    if (result?.success) showToast(action === 'search' ? '已触发订阅搜索' : '已打开订阅管理', 'success')
    else showToast(result?.message || '订阅操作未完成', 'warning')
    await refreshCatalog(true, true)
  } catch (e: any) {
    showToast(errorText(e), 'error')
  }
}

function showDetailDialog() {
  nextTick(() => {
    if (detail.value && detailDialog.value && !detailDialog.value.open) detailDialog.value.showModal()
  })
}

async function openDetail(card: AnyItem, season?: AnyItem) {
  if (card.isTvGroup && !season) {
    detail.value = { kind: 'tvgroup', card }
    detailRows.value = []
    showDetailDialog()
    return
  }
  const item = season || card
  if (item.media_type === 'tv') {
    await guard(async () => {
      const group = await request('get', `reports/groups/${encodeURIComponent(item.key)}`)
      detail.value = { kind: 'tv', card: item, group }
      detailRows.value = group?.rows || []
      showDetailDialog()
    }, true)
    return
  }
  detail.value = { kind: 'movie', card: item }
  detailMovieSelection.value = []
  showDetailDialog()
}

function openSeasonDetail(season: AnyItem) {
  const card = detail.value?.card?.seasons?.find((item: AnyItem) => item.key === season.key) || season
  openDetail(card)
}

function closeDetail() {
  detail.value = null
  if (detailDialog.value?.open) detailDialog.value.close()
}

watch(detail, async (value) => {
  await nextTick()
  if (value && detailDialog.value && !detailDialog.value.open) detailDialog.value.showModal()
  if (!value && detailDialog.value?.open) detailDialog.value.close()
})

function toggleDetailMovie(key: string) {
  detailMovieSelection.value = detailMovieSelection.value.includes(key)
    ? detailMovieSelection.value.filter(item => item !== key)
    : [...detailMovieSelection.value, key]
}

function detailMovieTargets(upgrade = false) {
  const card = detail.value?.card
  const movies = card?.movies || []
  const selected = movies.filter((movie: any) => detailMovieSelection.value.includes(movie.key))
  const keys = new Set(selected.map((movie: AnyItem) => String(movie.media_id)))
  if (!upgrade) return (card?.actionable_targets || []).filter((target: AnyItem) => keys.has(String(target.media_id)))
  return selected.filter((movie: AnyItem) => movie.inventory_state === 'owned' && !movie.ignored).map(targetFromMovie)
}

async function detailBatchSubscribe(upgrade = false) {
  await guard(async () => {
    const targets = detailMovieTargets(upgrade)
    if (!targets.length) { showToast('没有可订阅目标', 'info'); return }
    await quickSubscribeTargets(targets, upgrade ? 'upgrade' : 'fill_gap')
  })
}

async function loadVersions(row: AnyItem) {
  await guard(async () => {
    row.versions = await request('get', `units/${encodeURIComponent(row.key)}/versions`)
  }, true)
}

function detailTarget() {
  return firstSeason(detail.value?.card || {})
}

function taskPhase(task: any) {
  const phases: Record<string, string> = { discover: '准备读取', libraries: '读取媒体库', inventory: '读取库存',
    identity_queue: '准备身份核对', identity: '核对作品身份', index: '整理作品索引', metadata: '补全媒体信息',
    rebuild_index: '更新库存索引', rebuild_groups: '重算缺口', publish: '生成报告', changed: '读取变更',
    recheck_server: '核对服务器', recheck_access: '核对读取范围', recheck_libraries: '核对媒体库',
    recheck_inventory: '复查库存', recheck_between: '准备第二遍复查', recheck_final_server: '核验服务器',
    recheck_final_access: '核验读取范围', recheck_final_libraries: '核验媒体库', done: '已完成' }
  return phases[task?.phase] || task?.phase || labels[task?.state] || ''
}

function taskProgress(task: any) {
  if (task.phase === 'metadata') return `已完成 ${task.metadata_done || 0}，待处理 ${task.metadata_pending ?? (task.metadata_queue || []).length}`
  if (task.total != null) return `当前库 ${task.offset || 0} / ${task.total}`
  if (task.phase === 'identity') return `已核对 ${task.identity_done || 0} 个目标`
  return task.pass_number ? `第 ${task.pass_number} 遍` : ''
}

function scheduleScanPoll() {
  if (scanTimer) clearTimeout(scanTimer)
  if (disposed || scanPollErrors >= 3 || !scans.value.some(task => ['QUEUED', 'RUNNING'].includes(task.state))) return
  const delay = typeof document !== 'undefined' && document.visibilityState === 'hidden' ? 30000 : 10000
  scanTimer = setTimeout(async () => {
    scanTimer = null
    try { await loadScans() }
    catch { scanPollErrors += 1; scheduleScanPoll() }
  }, delay)
}

async function loadScans() {
  const wasActive = scans.value.some(task => ['QUEUED', 'RUNNING'].includes(task.state))
  const previousGenerations = new Set(scans.value.map(task => `${task.id}:${task.state}`))
  const result = await request('get', 'scans', undefined, undefined, 12000)
  if (disposed) return
  scans.value = Array.isArray(result) ? result : []
  scanPollErrors = 0
  const becameComplete = scans.value.some(task => !['QUEUED', 'RUNNING', 'PAUSED'].includes(task.state) && !previousGenerations.has(`${task.id}:${task.state}`))
  if (wasActive && becameComplete) void refreshCatalog(true, true)
  // Only poll catalog during an active scan when no report exists at all yet (first-ever baseline).
  else if (scans.value.some(task => ['QUEUED', 'RUNNING'].includes(task.state)) && !catalog.value?.report) void refreshCatalog(true)
  scheduleScanPoll()
}

async function loadSettings() {
  const result = await request('get', 'settings')
  settings.value = result
  settingsDraft.value = { ...(result?.config || {}) }
  settingsRevision.value = result?.revision || ''
}

async function saveSettings() {
  await guard(async () => {
    const result = await request('put', 'settings', { config: settingsDraft.value, expected_revision: settingsRevision.value })
    settingsDraft.value = { ...(result?.config || {}) }
    settingsRevision.value = result?.revision || ''
    showToast('设置已保存并重新加载', 'success')
    await refreshCatalog(true, true)
  })
}

async function startScan(kind: string) {
  await guard(async () => {
    const task = await request('post', 'scans', { kind })
    if (disposed) return
    if (task?.id) scans.value = [task, ...scans.value.filter(existing => existing.id !== task.id)]
    showToast('扫描已排队', 'success')
    await loadScans()
  })
}

async function scanControl(task: any, control: string) {
  await guard(async () => {
    await request('post', `scans/${task.id}/controls`, { control })
    showToast('任务操作已提交', 'success')
    await loadScans()
  })
}

async function loadAdvanced() {
  await guard(async () => {
    const result = await request('get', 'diagnostics/suspects')
    suspects.value = result
    validation.value = await request('get', 'reports/validation')
  }, true)
}

async function exportDiagnostics() {
  await guard(async () => {
    const data = await request('get', 'diagnostics/bundle')
    const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' })
    const a = document.createElement('a')
    a.href = URL.createObjectURL(blob)
    a.download = `mediagaps-diagnostics-${new Date().toISOString().replace(/[:.]/g, '-')}.json`
    a.click()
    URL.revokeObjectURL(a.href)
    showToast('诊断包已导出', 'success')
  })
}

async function cleanup() {
  const keep = Math.min(10, Math.max(2, Number(settingsDraft.value?.keep_generations) || 5))
  if (!confirm(`只删除最近 ${keep} 份成功报告之外的旧报告代与可再生数据，保留用户规则、待办、订阅记录和活动任务。继续？`)) return
  await guard(async () => {
    cleanupInfo.value = await request('post', 'cache/cleanup', { keep_generations: keep })
    showToast(`清理完成（已保留最近 ${keep} 份报告）`, 'success')
    await refreshCatalog(true, true)
  })
}

function onAdvancedToggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) loadAdvanced()
}

async function loadRules() {
  rules.value = (await request('get', 'ignore-rules')) || []
  ignoreSelection.value = []
}

async function restoreRule(rule: any) {
  await guard(async () => {
    await request('delete', `ignore-rules/${encodeURIComponent(rule.id)}`)
    showToast('已恢复', 'success')
    await loadRules()
    await refreshCatalog(true, true)
  })
}

function toggleRule(id: string) {
  ignoreSelection.value = ignoreSelection.value.includes(id) ? ignoreSelection.value.filter(item => item !== id) : [...ignoreSelection.value, id]
}

async function batchRestore() {
  const selected = rules.value.filter(rule => rule.active && ignoreSelection.value.includes(rule.id))
  if (!selected.length) return
  await guard(async () => {
    await Promise.all(selected.map(rule => request('delete', `ignore-rules/${encodeURIComponent(rule.id)}`)))
    showToast(`已恢复 ${selected.length} 条规则`, 'success')
    await loadRules()
    await refreshCatalog(true, true)
  })
}

const ignoreKinds = ['all', 'collection', 'season', 'unit', 'title', 'diagnostic']
const filteredRules = computed(() => rules.value.filter(rule => rule.active)
  .filter(rule => ignoreKind.value === 'all' || rule.kind === ignoreKind.value)
  .filter(rule => {
    const q = ignoreSearch.value.trim().toLowerCase()
    return !q || String(rule.target || '').toLowerCase().includes(q) || String(rule.reason || '').toLowerCase().includes(q)
  }))

function switchTab(next: 'gaps' | 'ignore' | 'settings') {
  tab.value = next
  if (next === 'ignore') guard(loadRules, true)
  if (next === 'settings') guard(async () => { await loadScans(); await loadSettings() }, true)
}

function updateTheme(snapshot?: any) {
  const supplied = snapshot?.theme
  const explicit = typeof supplied === 'string' ? supplied : typeof supplied?.dark === 'boolean' ? (supplied.dark ? 'dark' : 'light') : null
  if (explicit === 'dark' || explicit === 'light') { theme.value = explicit; return }
  const hostDark = pageElement.value?.closest('.v-theme--dark')
  const hostLight = pageElement.value?.closest('.v-theme--light')
  theme.value = hostDark ? 'dark' : hostLight ? 'light' : window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

onMounted(() => {
  void props.api.get('system/global?token=moviepilot', { timeout: 3000, feedback: 'silent' })
    .then((data: any) => { posterConfig.value = posterSettings(data) })
    .catch(() => { posterConfig.value = posterSettings() })
  updateTheme()
  try { themeCleanup = sdk?.environment?.subscribe?.(updateTheme) } catch {}
  themeObserver = new MutationObserver(() => updateTheme())
  let ancestor = pageElement.value?.parentElement
  while (ancestor) { themeObserver.observe(ancestor, { attributes: true, attributeFilter: ['class'] }); ancestor = ancestor.parentElement }
  void readCatalogPreview(storageScope.preview).then(preview => { if (preview && !catalogFetched.value && !disposed) applyCatalog(preview, false) })
  void refreshCatalog()
  void loadScans().catch(() => { /* Report loading remains independent of task status. */ })
})
onUnmounted(() => {
  disposed = true
  clearTimeout(artworkTimer)
  for (const timer of [toastTimer, coverageTimer, scanTimer, previewTimer]) if (timer) clearTimeout(timer)
  themeCleanup?.()
  themeObserver?.disconnect()
})
</script>

<template>
  <main ref="pageElement" class="mg-page" :data-theme="theme">
    <header class="mg-header">
      <div>
        <span class="mg-eyebrow">EMBY MEDIA GAPS</span>
        <h1>MediaGaps <small>0.4.4</small></h1>
        <p>从已有收藏中直接看到缺口，点一下补缺，或交给 MoviePilot 搜索与订阅。</p>
      </div>
      <div class="mg-header-actions">
        <button :disabled="catalogRefreshing" @click="refreshCatalog()">{{ catalogRefreshing ? '正在更新…' : '刷新报告' }}</button>
        <button v-if="catalogFetched && !catalog?.report" :disabled="loading" class="mg-primary" @click="startScan('baseline')">首次扫描</button>
        <button v-else :disabled="loading || !catalogFetched" @click="startScan('target_refresh')">刷新缺口</button>
      </div>
    </header>

    <nav class="mg-tabs" aria-label="MediaGaps 导航">
      <button :class="{'is-active': tab==='gaps'}" @click="switchTab('gaps')">媒体缺口</button>
      <button :class="{'is-active': tab==='ignore'}" @click="switchTab('ignore')">已忽略</button>
      <button :class="{'is-active': tab==='settings'}" @click="switchTab('settings')">扫描与设置</button>
    </nav>

    <p v-if="error" class="mg-error" role="alert">{{ error }}</p>
    <div v-if="toast" class="mg-toast" :class="'mg-toast-'+toast.type">{{ toast.message }}</div>

    <div v-if="catalogPreview || catalogError || coverageHint || catalogRefreshing" class="mg-read-status" role="status" aria-live="polite">
      <span v-if="catalogPreview">正在显示上次目录的前 {{ catalogItems.length }} 项预览，完整目录读取成功后才能选择和操作。</span>
      <span v-else-if="catalogRefreshing">{{ catalogFetched ? '正在后台更新目录，已有结果可继续浏览。' : '正在读取已有报告，首次扫描无需在这里等待完成。' }}</span>
      <span v-if="catalogError" class="mg-read-error">{{ catalogError }}</span>
      <span v-else-if="coverageHint">{{ coverageHint }}</span>
      <button v-if="catalogError" class="mg-small" :disabled="catalogRefreshing" @click="refreshCatalog()">重新读取</button>
    </div>

    <div v-if="activeScans.length && tab==='gaps'" class="mg-read-status" role="status"><span v-for="task in activeScans" :key="task.id">{{ labels[task.state] || task.state }} · {{ taskPhase(task) }} <span v-if="taskProgress(task)">· {{ taskProgress(task) }}</span></span><button class="mg-small" @click="switchTab('settings')">查看扫描任务</button></div>

    <section v-if="tab==='gaps'" class="mg-section">
      <div class="mg-stats">
        <article v-for="item in [['expected','应有'],['owned','已拥有'],['missing','缺失'],['actionable','待补缺'],['unverified','待核实'],['covered','已订阅']]" :key="item[0]">
          <span>{{ item[1] }}</span><strong>{{ summary[item[0]] ?? '—' }}</strong>
        </article>
      </div>

      <div class="mg-panel mg-filter-panel">
        <div class="mg-search-row">
          <div class="mg-search">
            <span class="mg-search-icon">⌕</span>
            <input v-model="searchQuery" type="search" placeholder="搜索片名、TMDB ID、年份或子电影…" aria-label="搜索缺口">
            <button v-if="searchQuery" class="mg-clear" aria-label="清空搜索" @click="searchQuery=''">×</button>
          </div>
          <select v-model="typeFilter" aria-label="媒体类型">
            <option value="all">全部（合集 + 剧集）</option>
            <option value="movie">电影（按单片）</option>
            <option value="collection">电影合集</option>
            <option value="tv">电视剧</option>
          </select>
          <label class="mg-inline-check"><input v-model="groupTvSeasons" type="checkbox"> 同剧多季合并</label>
          <select v-model="sortBy" aria-label="排序字段">
            <option value="missing">确定缺失数量</option>
            <option value="gaps">全部缺口数量</option>
            <option value="unverified">待核实数量</option>
            <option value="completion">完整率</option>
            <option value="rating">TMDB 评分</option>
            <option value="year">年份</option>
            <option value="title">片名自然排序</option>
          </select>
          <select v-model="sortDirection" aria-label="排序方向"><option value="desc">降序</option><option value="asc">升序</option></select>
          <button :class="{'is-active':moreFilters}" :aria-expanded="moreFilters" @click="moreFilters=!moreFilters">更多筛选{{ activeFilterCount ? ` (${activeFilterCount})` : '' }}</button>
          <div class="mg-view-toggle" role="group" aria-label="视图">
            <button :class="{'is-active':viewMode==='grid'}" @click="viewMode='grid'">▦ 海报</button>
            <button :class="{'is-active':viewMode==='list'}" @click="viewMode='list'">☷ 列表</button>
          </div>
        </div>

        <div v-if="moreFilters" class="mg-more-filters">
          <label>第二排序<select v-model="secondarySort"><option value="">无</option><option value="rating">TMDB 评分</option><option value="year">年份</option><option value="title">片名</option></select></label>
          <label v-if="secondarySort">第二排序方向<select v-model="secondaryDirection"><option value="asc">升序</option><option value="desc">降序</option></select></label>
          <label>最低 TMDB 评分<input v-model.number="ratingMin" :disabled="unratedOnly" type="number" min="0" max="10" step="0.1" placeholder="不限"></label>
          <label>最少评分人数<input v-model.number="votesMin" type="number" min="0" step="1" placeholder="不限"></label>
          <label class="mg-inline-check"><input v-model="unratedOnly" type="checkbox">仅未评分或无评分数据</label>
          <div><button @click="recentYears(5)">近 5 年</button> <button @click="recentYears(10)">近 10 年</button></div>
          <label>缺口性质<select v-model="gapFilter"><option value="all">不限</option><option value="confirmed">有确定缺失</option><option value="unverified">含待核实</option><option value="verified">无待核实</option></select></label>
          <label>订阅覆盖<select v-model="subscriptionFilter"><option value="all">不限</option><option value="none">未订阅</option><option value="partial">部分覆盖</option><option value="full">全部覆盖 / 已订阅</option></select></label>
          <label>剧集缺口<select v-model="seasonGapFilter"><option value="all">不限</option><option value="whole">含整季确定缺失</option><option value="partial">含部分缺集的季</option></select></label>
          <label>年份从<input v-model.number="yearMin" type="number" min="1800" max="2200" placeholder="不限"></label>
          <label>年份至<input v-model.number="yearMax" type="number" min="1800" max="2200" placeholder="不限"></label>
          <label>完整率 ≥ %<input v-model.number="completionMin" type="number" min="0" max="100" placeholder="不限"></label>
          <label>完整率 ≤ %<input v-model.number="completionMax" type="number" min="0" max="100" placeholder="不限"></label>
          <label>确定缺失 ≥<input v-model.number="missingMin" type="number" min="0" placeholder="不限"></label>
          <p class="mg-filter-note">电视剧使用整剧评分及首播年份。合集按成员筛选，评分和年份排序分别取匹配成员中的最高分和最新年份。</p>
        </div>
        <p v-if="rangeError" class="mg-read-error">{{ rangeError }}</p>

        <div class="mg-pills" role="group" aria-label="状态筛选">
          <button v-for="status in statusOrder" :key="status" :class="{'is-active':statusFilter===status}" @click="statusFilter=status">
            {{ statusLabels[status] }} <b>{{ catalogPreview ? '—' : counts[status] || 0 }}</b>
          </button>
        </div>

        <div class="mg-select-tools">
          <span>{{ catalogPreview ? '预览' : '显示' }} {{ displayItems.length }} 项<span v-if="typeFilter!=='movie' && groupTvSeasons">（剧集按剧合并）</span></span>
          <button :disabled="!mutationsReady" @click="selectAllCurrent()">全选当前结果 ({{ displayItems.length }})</button>
          <button :disabled="!mutationsReady" @click="invertCurrent()">反选</button>
          <button v-if="selectedKeys.length" @click="clearSelection()">清空选择</button>
          <button @click="clearFilters()">清空筛选</button>
          <span class="mg-spacer"></span>
          <small>报告 {{ catalog?.report?.observed_at ? new Date(catalog.report.observed_at).toLocaleString() : '尚未生成' }}</small>
        </div>
      </div>

      <div v-if="!catalogFetched && !catalogItems.length" class="mg-empty mg-first-load">
        <h3>{{ catalogError ? '目录暂时不可用' : '正在打开媒体目录' }}</h3>
        <p>{{ catalogError ? '读取已停止，可点击上方重新读取。' : '先读取已有报告；全库扫描会在后台单独运行。' }}</p>
      </div>
      <div v-else-if="catalogFetched && !catalog?.report" class="mg-empty mg-first-load"><h3>建立你的第一份媒体报告</h3><p>首次扫描只读取库存，进度会自动更新。你可以留在这里浏览陆续生成的结果。</p><button class="mg-primary" :disabled="loading || scans.some(t=>['QUEUED','RUNNING'].includes(t.state))" @click="startScan('baseline')">开始首次扫描</button></div>
      <p v-else-if="!displayItems.length" class="mg-empty">{{ incompleteRatings ? '已读取的评分中暂无匹配项。' : '当前筛选没有结果。可以切换状态或清空筛选。' }}<button class="mg-small" @click="clearFilters()">清空筛选</button></p>

      <div v-else :class="viewMode==='grid' ? 'mg-grid' : 'mg-list'">
        <article v-for="(card,index) in renderedItems" :key="card.key" class="mg-card" :class="{'is-selected': isSelected(card)}">
          <label class="mg-check" @click.stop>
            <input type="checkbox" :checked="isSelected(card)" :disabled="!mutationsReady" :aria-label="`选择 ${card.title}`" @click.stop="toggleSelect(card,index,$event)">
          </label>
          <div class="mg-card-body" role="button" tabindex="0" @click="openDetail(card)" @keydown.enter="openDetail(card)">
            <div class="mg-poster">
              <span>{{ card.isMovieUnit ? '电影' : card.media_type === 'movie' ? '合集' : '剧集' }}</span>
              <PosterImage :value="card.poster" :settings="posterConfig" />
              <strong class="mg-poster-rating" :class="{ 'mg-unrated': ratingOf(card) == null }">{{ ratingLabel(card) }}</strong>
            </div>
            <div class="mg-card-content">
              <div class="mg-card-heading">
                <h3>{{ card.title || card.key }}</h3>
                <span v-if="card.media_type==='tv' && card.season!==null && !card.isTvGroup" class="mg-season">{{ seasonLabel(card) }}</span>
                <span v-if="subscriptionState(card)!=='none'" class="mg-badge mg-badge-green">{{ subscriptionState(card)==='partial' ? '部分已订阅' : '已订阅' }}</span>
                <span v-if="card.summary?.unverified" class="mg-badge mg-badge-amber">含待核实</span>
              </div>
              <p class="mg-meta">
                <span v-if="card.collectionYear ?? card.year">{{ card.collectionYear ?? card.year }}</span>
                <span v-if="card.totalMovies != null">共 {{ card.totalMovies }} 部，{{ card.movies.length }} 部符合条件</span>
                <span>拥有 {{ card.summary?.owned || 0 }} / 应有 {{ card.summary?.expected || 0 }}</span>
                <span v-if="card.summary?.missing">确定缺失 {{ card.summary.missing }}</span>
                <span>{{ typeof card.summary?.completion==='number' ? `完整率 ${Math.round(card.summary.completion*100)}%` : '完整率待核实' }}</span>
              </p>
              <p class="mg-missing">{{ missingText(card) }}</p>

              <div v-if="card.isTvGroup" class="mg-season-tags">
                <button v-for="season in seasonTags(card)" :key="season.key" class="mg-season-tag" @click.stop="openSeasonDetail(card.seasons.find((item:any)=>item.key===season.key) || card)">
                  {{ season.label }} <span v-if="season.missing">缺{{ season.missing }}</span>
                  <span v-if="season.unverified" class="mg-amber">待{{ season.unverified }}</span>
                </button>
                <button v-if="card.seasons.length>8" class="mg-small" @click.stop="openDetail(card)">更多 {{ card.seasons.length-8 }} 季</button>
              </div>

              <div class="mg-card-actions">
                <button v-if="(card.actionable_targets || []).length" :disabled="!mutationsReady || isBusy(card.key) || !!batchProgress" class="mg-primary mg-small" @click.stop="quickCard(card)">一键补缺</button>
                <button :disabled="!mutationsReady || isBusy(card.key) || !!batchProgress" class="mg-small" @click.stop="openNativeSubscribe(card)">{{ card.media_type==='movie' && !card.isMovieUnit && !singleTargetMovie(card) ? '选片订阅' : 'MP 订阅' }}</button>
                <button class="mg-small" @click.stop="openMpSearch(card)">{{ card.media_type==='movie' && !card.isMovieUnit && !singleTargetMovie(card) ? '选片搜索' : 'MP 搜索' }}</button>
                <button v-if="(card.subscription_ids || []).length" :disabled="!mutationsReady" class="mg-small" @click.stop="manageSubscription(card,'edit')">管理订阅</button>
                <button v-if="(card.subscription_ids || []).length" :disabled="!mutationsReady" class="mg-small" @click.stop="manageSubscription(card,'search')">立即搜索</button>
                <button class="mg-small" @click.stop="openDetail(card)">详情</button>
                <button :disabled="!mutationsReady || isBusy(card.key)" class="mg-small mg-muted" @click.stop="ignoreCard(card)">忽略</button>
              </div>
            </div>
          </div>
        </article>
      </div>
      <div v-if="displayItems.length > renderedItems.length" class="mg-load-more">
        <button @click="renderLimit += 48">加载更多（剩余 {{ displayItems.length - renderedItems.length }}）</button>
      </div>
    </section>

    <section v-if="operationResults.length && tab==='gaps'" class="mg-panel mg-operation-results" aria-live="polite">
      <div class="mg-section-heading"><h3>本次操作结果</h3><button class="mg-small" :disabled="!!batchProgress" @click="operationResults=[]">收起结果</button></div>
      <p>创建 {{ resultCounts.created }} · 已存在 {{ resultCounts.skipped }} · 需处理 {{ resultCounts.failed }}</p>
      <p v-if="operationResults.some(r=>r.status==='UNKNOWN')" class="mg-read-error">部分目标未收到明确回执，请先在 MP 订阅页核对；这些目标不会自动重发。</p>
      <button v-if="retryableTargets.length" :disabled="loading || !!batchProgress" class="mg-small" @click="retryFailedTargets()">重试失败 / 尚未提交的 {{ retryableTargets.length }} 项</button>
      <details :open="resultCounts.failed>0"><summary>查看逐项结果</summary><article v-for="(row,index) in operationResults.slice(0,resultLimit)" :key="index" class="mg-result-row"><b>{{ row.originalTarget?.title }}<span v-if="row.originalTarget?.season!=null"> · 第 {{ row.originalTarget.season }} 季</span></b><span :class="{'mg-read-error':!['CREATED','SKIPPED_EXISTING'].includes(row.status)}">{{ labels[row.status] || row.status }}</span><small>{{ row.message }}</small></article><button v-if="operationResults.length>resultLimit" class="mg-small" @click="resultLimit+=50">显示更多结果</button></details>
    </section>

    <section v-if="tab==='ignore'" class="mg-section">
      <div class="mg-section-heading"><div><h2>已忽略</h2><p>忽略只隐藏处理提示，不改变库存和缺口事实。恢复后可重新出现在缺口列表。</p></div></div>
      <div class="mg-panel mg-filter-panel">
        <div class="mg-search-row">
          <div class="mg-search"><span class="mg-search-icon">⌕</span><input v-model="ignoreSearch" type="search" placeholder="搜索忽略目标…" aria-label="搜索忽略规则"><button v-if="ignoreSearch" class="mg-clear" @click="ignoreSearch=''">×</button></div>
          <select v-model="ignoreKind" aria-label="忽略类型"><option v-for="kind in ignoreKinds" :key="kind" :value="kind">{{ kind === 'all' ? '全部类型' : kind }}</option></select>
          <button @click="ignoreSelection = filteredRules.map((rule:any)=>rule.id)">全选</button>
          <button :disabled="!ignoreSelection.length" @click="batchRestore()">批量恢复</button>
        </div>
      </div>
      <p v-if="!filteredRules.length" class="mg-empty">还没有匹配的忽略规则。</p>
      <div v-else class="mg-rule-list">
        <article v-for="rule in filteredRules" :key="rule.id" class="mg-rule">
          <label class="mg-check"><input type="checkbox" :checked="ignoreSelection.includes(rule.id)" @change="toggleRule(rule.id)"></label>
          <div class="mg-rule-main"><b>{{ rule.kind }}</b> <span>{{ rule.target }}</span><small v-if="rule.reason">{{ rule.reason }}</small></div>
          <button class="mg-small" @click="restoreRule(rule)">恢复</button>
        </article>
      </div>
    </section>

    <section v-if="tab==='settings'" class="mg-section">
      <div class="mg-section-heading"><div><h2>扫描与设置</h2><p>扫描只读读取库存；订阅和 MP 搜索操作只在明确点击后执行。</p></div><button @click="guard(async()=>{await loadScans();await loadSettings()})">刷新</button></div>

      <div class="mg-panel">
        <h3>扫描任务</h3>
        <div class="mg-toolbar">
          <button v-if="catalogFetched && !catalog?.report" class="mg-primary" :disabled="loading" @click="startScan('baseline')">首次扫描</button>
          <button v-else :disabled="!catalogFetched || loading" @click="startScan('target_refresh')">刷新缺口报告</button>
          <button :disabled="!catalog?.report || loading" @click="startScan('reconcile')">全库复查</button>
          <button :disabled="!catalog?.report || loading" @click="startScan('poll')">立即轮询</button>
        </div>
        <p v-if="!scans.length" class="mg-empty">没有扫描记录。</p><p v-else class="mg-muted">活动任务每 10 秒更新一次进度；任务完成后自动更新目录。</p><p v-if="scanPollErrors>=3" class="mg-read-error">任务状态读取暂时失败，请点击本页“刷新”恢复更新。</p>
        <article v-for="task in scans" :key="task.id" class="mg-task">
          <div><b>{{ labels[task.state] || task.state }}</b> · {{ taskPhase(task) }} <span v-if="taskProgress(task)">· {{ taskProgress(task) }}</span><p>{{ task.kind==='baseline' ? '首次扫描' : task.kind==='poll' ? '增量轮询' : '缺口复查' }} · {{ task.updated_at || task.created_at }}</p></div>
          <div class="mg-task-actions">
            <button v-if="['QUEUED','RUNNING'].includes(task.state)" @click="scanControl(task,'pause')">暂停</button>
            <button v-if="task.state==='PAUSED'" @click="scanControl(task,'resume')">继续</button>
            <button v-if="['QUEUED','RUNNING','PAUSED'].includes(task.state)" @click="scanControl(task,'cancel')">取消</button>
          </div>
        </article>
      </div>

      <div class="mg-panel" v-if="settingsDraft">
        <h3>插件设置</h3>
        <div class="mg-settings-grid">
          <label><input v-model="settingsDraft.enabled" type="checkbox"> 启用插件</label>
          <label><input v-model="settingsDraft.subscription_enabled" type="checkbox"> 允许在页面确认后创建订阅</label>
          <label><input v-model="settingsDraft.include_specials" type="checkbox"> 包含特别篇 Season 0</label>
          <label><input v-model="settingsDraft.poll_incremental" type="checkbox"> 启用增量轮询</label>
          <label>时区 <input v-model="settingsDraft.timezone"></label>
          <label>电影缓冲天数 <input v-model.number="settingsDraft.movie_buffer_days" type="number" min="0" max="30"></label>
          <label>剧集缓冲天数 <input v-model.number="settingsDraft.tv_buffer_days" type="number" min="0" max="30"></label>
          <label>Emby 页大小 <input v-model.number="settingsDraft.emby_page_size" type="number" min="100" max="500"></label>
          <label>Emby RPM <input v-model.number="settingsDraft.emby_rpm" type="number" min="1" max="60"></label>
          <label>TMDB RPM <input v-model.number="settingsDraft.tmdb_rpm" type="number" min="10" max="120"></label>
          <label>轮询间隔分钟 <input v-model.number="settingsDraft.poll_minutes" type="number" min="5" max="1440"></label>
          <label>轮询重叠分钟 <input v-model.number="settingsDraft.poll_overlap_minutes" type="number" min="0" max="120"></label>
          <label>对账周期天数 <input v-model.number="settingsDraft.reconcile_cycle_days" type="number" min="1" max="30"></label>
          <label>静默时段 <input v-model="settingsDraft.quiet_hours" placeholder="23:00-07:00"></label>
          <label>证据时效分钟 <input v-model.number="settingsDraft.recheck_evidence_minutes" type="number" min="5" max="4320"></label>
          <label>缓存上限 MiB <input v-model.number="settingsDraft.cache_size_mib" type="number" min="16" max="1024"></label>
          <label>保留报告代 <input v-model.number="settingsDraft.keep_generations" type="number" min="2" max="10"></label>
          <label>计划 TTL 秒 <input v-model.number="settingsDraft.plan_ttl_seconds" type="number" min="30" max="3600"></label>
          <label>幂等保留天数 <input v-model.number="settingsDraft.idempotency_keep_days" type="number" min="1" max="90"></label>
        </div>
        <div class="mg-toolbar"><button class="mg-primary" :disabled="loading" @click="saveSettings()">保存并重新加载</button><span class="mg-spacer"></span><small>当前修订 {{ settingsRevision }}</small></div>
      </div>

      <details class="mg-panel mg-advanced" @toggle="onAdvancedToggle">
        <summary>高级诊断与报告核验</summary>
        <div class="mg-toolbar">
          <button @click="exportDiagnostics()">导出诊断包</button>
          <button :disabled="loading" @click="cleanup()">清理旧报告代</button>
          <button @click="guard(loadAdvanced)">加载疑点与核验</button>
        </div>
        <p v-if="cleanupInfo" class="mg-muted">已删除 {{ cleanupInfo.deleted_records || 0 }} 条可再生记录，涉及 {{ (cleanupInfo.deleted_generations || []).length }} 个旧代。</p>
        <template v-if="validation">
          <h3>报告核验</h3>
          <p>{{ validation.library_count }} 个库 · {{ validation.inventory_items }} 条 Item · 元数据{{ validation.metadata_complete ? '完整' : '含待核实' }} · 计数校验{{ validation.count_invariant ? '通过' : '失败' }}</p>
          <p v-if="validation.negative_evidence">全局两遍复查证据：{{ validation.negative_evidence.completed_at }}</p>
        </template>
        <template v-if="suspects">
          <h3>疑点清单</h3>
          <p>{{ suspects.diagnostics_total }} 条诊断 · {{ suspects.summary?.identity_roots || 0 }} 个身份根 · {{ suspects.summary?.numbering_roots || 0 }} 个编号根</p>
          <article v-for="group in suspects.groups || []" :key="group.id" class="mg-task"><b>{{ group.title || group.root_item_id }}</b> · {{ group.label }}<p>{{ group.reason }}</p></article>
        </template>
        <p class="mg-muted">诊断信息只用于排查，不影响缺口列表和日常操作。</p>
      </details>
    </section>

    <div v-if="selectedCards.length && tab==='gaps' && !catalogPreview" class="mg-batch-bar">
      <span>已选 {{ selectedCards.length }} 个项目（包含 {{ selectedFillTargets.length }} 个待订阅目标）</span>
      <button class="mg-primary" :disabled="loading || !!batchProgress || !mutationsReady || !selectedFillTargets.length" @click="batchQuick('fill_gap')">一键批量补缺 ({{ selectedFillTargets.length }})</button>
      <button :disabled="loading || !!batchProgress || !mutationsReady || !selectedUpgradeTargets.length" @click="batchQuick('upgrade')">批量洗版 ({{ selectedUpgradeTargets.length }})</button>
      <button :disabled="loading || !!batchProgress || !mutationsReady" @click="batchIgnore()">批量忽略</button>
      <button :disabled="!!batchProgress" @click="clearSelection()">取消选择</button>
      <small class="mg-batch-note">剧集按所选季创建 MP 订阅；缺失集号用于说明缺口，不表示仅下载这些集。</small>
      <strong v-if="batchProgress">已处理 {{ batchProgress.done }} / {{ batchProgress.total }}</strong>
    </div>

    <dialog ref="detailDialog" class="mg-dialog" @cancel.prevent="closeDetail" aria-label="媒体缺口详情">
      <template v-if="detail">
        <div class="mg-dialog-head"><h2>{{ detail.card.title || detail.card.key }}</h2><button @click="closeDetail">关闭</button></div>

        <template v-if="detail.kind==='movie'">
          <p class="mg-muted">选择电影后可以直接订阅，或交给 MoviePilot 原生搜索/详情。</p>
          <div class="mg-detail-movies">
            <article v-for="movie in detailMovies" :key="movie.key" class="mg-detail-movie">
              <label class="mg-check"><input type="checkbox" :checked="detailMovieSelection.includes(movie.key)" @change="toggleDetailMovie(movie.key)"></label>
              <PosterImage :value="movie.poster" :settings="posterConfig" />
              <div class="mg-detail-movie-main"><b>{{ movie.title }}</b><span v-if="movie.year"> · {{ movie.year }}</span><p>{{ ratingLabel(movie) }} · {{ labels[movie.inventory_state] || movie.inventory_state }}<span v-if="movie.covered || (movie.subscription_ids || []).length"> · 已订阅</span></p></div>
              <div class="mg-card-actions">
                <button v-if="movie.inventory_state!=='owned' && movie.eligibility==='eligible' && !movie.ignored" :disabled="!mutationsReady || !!batchProgress" class="mg-small mg-primary" @click.stop="guard(async()=>{await quickSubscribeTargets([targetFromMovie(movie)],'fill_gap')})">一键订阅</button>
                <button :disabled="!mutationsReady || isBusy(movie.key) || !!batchProgress" class="mg-small" @click.stop="openNativeSubscribe(singleMovieCard(movie))">MP 订阅</button>
                <button class="mg-small" @click.stop="openMpSearch(singleMovieCard(movie))">MP 搜索</button>
                <button class="mg-small" @click.stop="openMpDetail(singleMovieCard(movie))">MP 详情</button>
                <button :disabled="!mutationsReady || isBusy(movie.key)" class="mg-small mg-muted" @click.stop="ignoreCard(singleMovieCard(movie))">忽略</button>
              </div>
            </article>
          </div>
          <div class="mg-dialog-actions"><button @click="detailMovieSelection = (detail.card.movies || []).map((movie:any)=>movie.key)">全选电影</button><button class="mg-primary" :disabled="loading || !!batchProgress || !mutationsReady || !detailMovieSelection.length" @click="detailBatchSubscribe(false)">批量补缺选中项</button><button :disabled="loading || !!batchProgress || !mutationsReady || !detailMovieSelection.length" @click="detailBatchSubscribe(true)">批量洗版选中项</button></div>
        </template>

        <template v-else-if="detail.kind==='tvgroup'">
          <p class="mg-muted">同一部剧的多个季，点季标签或下方按钮单独处理；一键补缺会提交所有待补季。</p>
          <div class="mg-dialog-actions"><button class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || !!batchProgress" @click="quickCard(detail.card)">一键补缺本剧所有待补季</button><button @click="openNativeSubscribe(detail.card)">MP 订阅</button><button @click="openMpSearch(detail.card)">MP 搜索</button></div>
          <div class="mg-season-list">
            <button v-for="season in detail.card.seasons || []" :key="season.key" class="mg-season-row" @click="openSeasonDetail(season)">
              <b>第 {{ season.season }} 季</b><span>{{ missingText(season) }}</span><span>{{ season.summary?.owned || 0 }} / {{ season.summary?.expected || 0 }}</span>
            </button>
          </div>
        </template>

        <template v-else>
          <p class="mg-scope-note">本季补缺会创建该季的 MoviePilot 订阅，由 MP 按当前规则追踪；不限制为页面列出的少数集。</p>
          <p class="mg-muted">{{ seasonLabel(detail.card) }} · 拥有 {{ detail.card.summary?.owned || 0 }} / 应有 {{ detail.card.summary?.expected || 0 }} · {{ missingText(detail.card) }}</p>
          <div class="mg-dialog-actions">
            <button class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || !!batchProgress" @click="quickCard(detail.card)">一键订阅本季</button>
            <button :disabled="loading || !mutationsReady || isBusy(detail.card.key) || !!batchProgress" @click="quickCard(detail.card,'upgrade')">本季洗版</button>
            <button @click="openNativeSubscribe(detail.card)">MP 订阅</button>
            <button @click="openMpSearch(detail.card)">MP 搜索本季</button>
            <button @click="openMpDetail(detail.card)">MP 详情</button>
          </div>
          <div class="mg-episode-list">
            <article v-for="row in detailRows" :key="row.key" class="mg-episode">
              <span class="mg-episode-no">{{ row.episode != null ? `E${String(row.episode).padStart(2,'0')}` : '季' }}</span>
              <span class="mg-episode-state">{{ labels[row.inventory_state] || row.inventory_state }}</span>
              <span class="mg-muted">{{ labels[row.eligibility] || row.eligibility }}</span>
              <span v-if="row.date" class="mg-muted">{{ row.date }}</span>
              <button class="mg-small" @click="loadVersions(row)">版本</button>
              <details v-if="row.versions"><summary>Emby 版本</summary><p v-for="(version,index) in row.versions.versions || []" :key="index">{{ version.Name || version.Id }} · {{ version.Width }}x{{ version.Height }} · {{ version.VideoCodec }}</p></details>
            </article>
          </div>
        </template>
      </template>
    </dialog>
  </main>
</template>

<style scoped>
.mg-page { --mg-bg:#f4f7f5; --mg-surface:#fff; --mg-raised:#f8fbfa; --mg-text:#17332b; --mg-muted:#536c62; --mg-border:#c9d8d2; --mg-accent:#176d58; --mg-accent-soft:#e4f2ec; --mg-primary:#247867; --mg-warning:#8a5600; --mg-warning-bg:#fff2cf; --mg-error:#9c2f25; --mg-error-bg:#fff0ed; color-scheme:light; max-width:1500px; margin:0 auto; padding:22px 24px 140px; color:var(--mg-text); background:var(--mg-bg); border-radius:14px; }
.mg-page[data-theme=dark] { --mg-bg:#0e1725; --mg-surface:#162233; --mg-raised:#1c2b3e; --mg-text:#edf5f1; --mg-muted:#aec2b9; --mg-border:#344b50; --mg-accent:#85dfbc; --mg-accent-soft:#223d35; --mg-primary:#246e56; --mg-warning:#f2cb77; --mg-warning-bg:#3b3019; --mg-error:#ffb7ad; --mg-error-bg:#3b2428; color-scheme:dark; }
.mg-page h1, .mg-page h2, .mg-page h3, .mg-page h4, .mg-page strong, .mg-page b, .mg-page label { color:var(--mg-text); }
.mg-page .mg-card-heading h3, .mg-page .mg-panel h3, .mg-page .mg-dialog h2 { color:var(--mg-text); }
.mg-page input::placeholder { color:var(--mg-muted); opacity:.9; }
.mg-page button:focus-visible, .mg-page input:focus-visible, .mg-page select:focus-visible, .mg-page [role=button]:focus-visible { outline:2px solid var(--mg-accent); outline-offset:2px; }
.mg-read-status { display:flex; align-items:center; flex-wrap:wrap; gap:8px 14px; padding:10px 12px; margin:0 0 14px; background:var(--mg-accent-soft); border:1px solid var(--mg-border); border-radius:10px; color:var(--mg-text); font-size:13px; }
.mg-read-error { color:var(--mg-error); }
.mg-more-filters { display:grid; grid-template-columns:repeat(auto-fit,minmax(155px,1fr)); gap:12px; padding:15px 0 5px; border-top:1px solid var(--mg-border); margin-top:12px; }
.mg-more-filters label { display:flex; flex-direction:column; gap:5px; font-size:12px; color:var(--mg-muted); }
.mg-more-filters input, .mg-more-filters select { width:100%; box-sizing:border-box; }
.mg-filter-note { grid-column:1/-1; margin:0; font-size:12px; color:var(--mg-muted); }
.mg-first-load { border:1px dashed var(--mg-border); padding:24px; border-radius:12px; background:var(--mg-surface); }
.mg-first-load h3 { margin:0 0 8px; font-size:18px; }
.mg-first-load p { margin:0 0 12px; }
.mg-section-heading { display:flex; align-items:center; justify-content:space-between; flex-wrap:wrap; gap:10px; margin-bottom:12px; }
.mg-section-heading h2, .mg-section-heading h3, .mg-section-heading p { margin:0; }
.mg-section-heading p { color:var(--mg-muted); margin-top:5px; }
.mg-result-row { display:grid; grid-template-columns:minmax(140px,1fr) auto; gap:5px 14px; padding:9px 0; border-top:1px solid var(--mg-border); font-size:13px; }
.mg-result-row small { grid-column:1/-1; color:var(--mg-muted); overflow-wrap:anywhere; }
.mg-operation-results summary { cursor:pointer; padding:10px 0; }
.mg-scope-note, .mg-batch-note { color:var(--mg-muted); font-size:12px; line-height:1.5; }
.mg-batch-note { flex-basis:100%; }

.mg-header { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; margin-bottom: 14px; }
.mg-header h1 { margin: 3px 0 6px; font-size: clamp(24px, 3vw, 34px); letter-spacing: -.03em; }
.mg-header h1 small { font-size: 12px; font-weight: 500; color: var(--mg-muted); letter-spacing: .08em; margin-left: 6px; }
.mg-header p { margin: 0; color: var(--mg-muted); max-width: 670px; line-height: 1.55; }
.mg-eyebrow { color: var(--mg-accent); font-size: 11px; font-weight: 800; letter-spacing: .16em; }
.mg-header-actions, .mg-toolbar, .mg-dialog-actions, .mg-card-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-page button, .mg-page select, .mg-page input { font: inherit; }
.mg-page button { border: 1px solid var(--mg-border); background: var(--mg-surface); color: var(--mg-text); border-radius: 9px; padding: 8px 12px; cursor: pointer; }
.mg-page button:hover { border-color: var(--mg-accent); }
.mg-page button:disabled { opacity: .45; cursor: default; }
.mg-page .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: #fff; font-weight: 700; }
.mg-page .mg-small { padding: 6px 9px; font-size: 12px; }
.mg-page .mg-muted { color: var(--mg-muted); }
.mg-page .mg-spacer { flex: 1; }
.mg-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--mg-border); margin: 14px 0 20px; }
.mg-tabs button { border: 0; border-radius: 0; border-bottom: 3px solid transparent; background: transparent; color: var(--mg-muted); padding: 11px 16px; font-weight: 700; }
.mg-tabs button.is-active { color: var(--mg-accent); border-bottom-color: var(--mg-accent); }
.mg-stats { display: grid; grid-template-columns: repeat(6, minmax(100px, 1fr)); gap: 10px; margin-bottom: 16px; }
.mg-stats article { border: 1px solid var(--mg-border); border-radius: 12px; padding: 12px 14px; background: var(--mg-surface); }
.mg-stats span { display: block; color: var(--mg-muted); font-size: 12px; }
.mg-stats strong { display: block; margin-top: 3px; font-size: 23px; }
.mg-panel { border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface); padding: 15px; margin-bottom: 16px; box-shadow: 0 8px 26px #1b4c3d0b; }
.mg-panel h3 { margin: 0 0 10px; font-size: 15px; }
.mg-search-row { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }
.mg-search { position: relative; flex: 1 1 280px; min-width: 220px; }
.mg-search input { width: 100%; box-sizing: border-box; border: 1px solid var(--mg-border); border-radius: 10px; padding: 10px 34px 10px 33px; background: var(--mg-raised); outline: none; }
.mg-search input:focus { border-color: var(--mg-accent); box-shadow: 0 0 0 3px #2478671a; }
.mg-search-icon { position: absolute; left: 11px; top: 8px; color: var(--mg-muted); font-size: 19px; }
.mg-clear { position: absolute; right: 4px; top: 4px; border: 0; background: transparent; font-size: 18px; }
.mg-search-row select, .mg-panel select, .mg-panel input:not([type=checkbox]) { border: 1px solid var(--mg-border); border-radius: 9px; padding: 8px 9px; background: var(--mg-surface); color: var(--mg-text); }
.mg-inline-check { color: var(--mg-muted); font-size: 13px; white-space: nowrap; }
.mg-view-toggle { display: flex; border: 1px solid var(--mg-border); border-radius: 9px; overflow: hidden; }
.mg-view-toggle button { border: 0; border-radius: 0; padding: 8px 10px; }
.mg-view-toggle button.is-active { background: var(--mg-accent-soft); color: var(--mg-accent); font-weight: 700; }
.mg-pills { display: flex; gap: 7px; flex-wrap: wrap; margin: 12px 0 10px; }
.mg-pills button { border: 1px solid var(--mg-border); background: var(--mg-raised); border-radius: 999px; padding: 7px 12px; font-size: 13px; }
.mg-pills button.is-active { border-color: var(--mg-accent); background: var(--mg-primary); color: #fff; }
.mg-pills b { font-size: 11px; opacity: .85; margin-left: 3px; }
.mg-select-tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; color: var(--mg-muted); font-size: 12px; }
.mg-select-tools button { padding: 5px 8px; font-size: 12px; }
.mg-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; align-items: stretch; }
.mg-list { display: flex; flex-direction: column; gap: 8px; }
.mg-card { position: relative; border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface); overflow: hidden; transition: box-shadow .15s, border-color .15s; }
.mg-card:hover { border-color: var(--mg-border); box-shadow: 0 10px 26px #1b4c3d12; }
.mg-card.is-selected { border-color: var(--mg-accent); box-shadow: 0 0 0 2px #24786733; }
.mg-check { position: absolute; z-index: 3; top: 9px; left: 9px; display: grid; place-items: center; width: 27px; height: 27px; border-radius: 8px; background: var(--mg-surface); border: 1px solid var(--mg-border); }
.mg-check input:disabled { cursor:default; opacity:.5; }
.mg-check input { width: 16px; height: 16px; accent-color: var(--mg-accent); cursor: pointer; }
.mg-card-body { display: flex; flex-direction: column; cursor: pointer; min-height: 100%; }
.mg-poster { position: relative; background: var(--mg-raised); aspect-ratio: 2/3; max-height: 300px; overflow: hidden; }
.mg-poster img { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.mg-poster span { position: absolute; inset: 0; display: grid; place-items: center; color: var(--mg-muted); font-size: 13px; }
.mg-poster-rating { position: absolute; bottom: 7px; right: 6px; background: #18251ff0; color: #ffdb82; font-size: 11px; border-radius: 5px; padding: 3px 5px; line-height: 1.4; }
.mg-poster-rating.mg-unrated { color: #e0e5e3; }
.mg-card-content { padding: 12px; display: flex; flex-direction: column; gap: 7px; flex: 1; }
.mg-card-heading { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.mg-card-heading h3 { flex: 1 1 100%; margin: 0; font-size: 16px; line-height: 1.3; }
.mg-season { color: var(--mg-muted); font-size: 12px; }
.mg-badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 7px; font-size: 11px; font-weight: 700; }
.mg-badge-green { color: var(--mg-accent); background: var(--mg-accent-soft); }
.mg-badge-amber { color: var(--mg-warning); background: var(--mg-warning-bg); }
.mg-meta { display: flex; gap: 9px; flex-wrap: wrap; margin: 0; color: var(--mg-muted); font-size: 12px; }
.mg-missing { margin: 0; color: var(--mg-muted); font-size: 13px; line-height: 1.55; word-break: break-word; }
.mg-season-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.mg-season-tag { border: 1px solid var(--mg-border); border-radius: 7px; background: var(--mg-accent-soft); color: var(--mg-accent); padding: 4px 7px; font-size: 12px; }
.mg-season-tag span { color: var(--mg-warning); margin-left: 4px; }
.mg-amber { color: var(--mg-warning) !important; }
.mg-card-actions { margin-top: auto; padding-top: 3px; gap: 6px; }
.mg-card-actions button { white-space: nowrap; }
.mg-list .mg-card-body { flex-direction: row; align-items: stretch; }
.mg-list .mg-poster { max-height:130px; width: 76px; min-width: 76px; aspect-ratio: auto; border-radius: 10px; margin: 9px 0 9px 44px; }
.mg-list .mg-card-content { padding: 12px 12px 12px 14px; }
.mg-list .mg-card-heading h3 { flex: 1 1 auto; }
.mg-list .mg-check { top: 12px; }
.mg-list .mg-card-actions { margin-top: 3px; }
.mg-rule-list { display: flex; flex-direction: column; gap: 8px; }
.mg-rule { display: flex; align-items: center; gap: 10px; border: 1px solid var(--mg-border); border-radius: 10px; background: var(--mg-surface); padding: 10px 12px 10px 46px; position: relative; }
.mg-rule .mg-check { top: 9px; left: 10px; }
.mg-rule-main { flex: 1; display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.mg-rule-main small { color: var(--mg-muted); flex-basis: 100%; }
.mg-task { display: flex; justify-content: space-between; gap: 12px; align-items: center; border-top: 1px solid var(--mg-border); padding: 9px 0; }
.mg-task:first-of-type { border-top: 0; }
.mg-task p { margin: 3px 0 0; color: var(--mg-muted); font-size: 12px; }
.mg-task-actions { display: flex; gap: 6px; }
.mg-settings-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px 14px; margin: 12px 0; }
.mg-settings-grid label { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: var(--mg-muted); font-size: 13px; }
.mg-settings-grid label input:not([type=checkbox]) { width: 120px; box-sizing: border-box; }
.mg-settings-grid label:has(input[type=checkbox]) { justify-content: flex-start; }
.mg-advanced summary { cursor: pointer; font-weight: 700; color: var(--mg-muted); }
.mg-advanced h3 { margin-top: 14px; }
.mg-batch-bar { position: fixed; z-index: 30; left: 50%; bottom: 18px; transform: translateX(-50%); width: min(940px, calc(100vw - 28px)); box-sizing: border-box; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px 12px; border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface); box-shadow: 0 12px 40px #183f3226; backdrop-filter: blur(8px); font-size: 13px; }
.mg-batch-bar span { margin-right: auto; color: var(--mg-muted); }
.mg-empty { color: var(--mg-muted); padding: 18px 4px; }
.mg-load-more { display: flex; justify-content: center; padding: 16px 0 4px; }
.mg-error { color: var(--mg-error); background: var(--mg-error-bg); border: 1px solid var(--mg-border); border-radius: 9px; padding: 9px 12px; }
.mg-toast { position: fixed; z-index: 50; top: 18px; left: 50%; transform: translateX(-50%); border-radius: 10px; padding: 10px 16px; color: #fff; background: #1e6e5a; box-shadow: 0 10px 30px #0003; font-size: 13px; }
.mg-toast-warning { background: #8b5d0a; }
.mg-toast-error { background: #9c2f25; }
.mg-toast-info { background: #345a78; }
.mg-dialog { width: min(900px, calc(100vw - 28px)); max-height: 86vh; overflow: auto; border: 1px solid var(--mg-border); border-radius: 16px; padding: 0; background: var(--mg-surface); color: var(--mg-text); box-shadow: 0 24px 90px #0005; }
.mg-dialog::backdrop { background: #12281f8a; }
.mg-dialog-head { display: flex; justify-content: space-between; gap: 10px; align-items: center; padding: 16px 18px; border-bottom: 1px solid var(--mg-border); position: sticky; top: 0; background: var(--mg-surface); z-index: 2; }
.mg-dialog-head h2 { margin: 0; font-size: 20px; }
.mg-dialog > p, .mg-dialog > .mg-dialog-actions, .mg-dialog > .mg-season-list, .mg-dialog > .mg-detail-movies, .mg-dialog > .mg-episode-list { margin-left: 18px; margin-right: 18px; }
.mg-dialog > p { margin-top: 12px; }
.mg-dialog-actions { margin-top: 12px; margin-bottom: 12px; }
.mg-detail-movies { display: flex; flex-direction: column; gap: 8px; margin-bottom: 14px; }
.mg-detail-movie { display: flex; align-items: center; gap: 10px; padding: 9px; border: 1px solid var(--mg-border); border-radius: 10px; position: relative; }
.mg-detail-movie .mg-check { position: static; flex: none; }
.mg-detail-movie img { width: 42px; height: 60px; object-fit: cover; border-radius: 5px; background: var(--mg-raised); }
.mg-detail-movie-main { min-width: 140px; flex: 1; }
.mg-detail-movie-main p { margin: 3px 0 0; color: var(--mg-muted); font-size: 12px; }
.mg-season-list { display: flex; flex-direction: column; gap: 7px; margin-top: 14px; margin-bottom: 16px; }
.mg-season-row { display: grid; grid-template-columns: 90px 1fr auto; gap: 10px; text-align: left; align-items: center; }
.mg-episode-list { display: flex; flex-direction: column; gap: 5px; margin-top: 10px; margin-bottom: 20px; }
.mg-episode { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 7px 9px; border-top: 1px solid var(--mg-border); font-size: 13px; }
.mg-episode-no { min-width: 40px; font-weight: 800; color: var(--mg-accent); }
.mg-episode-state { min-width: 60px; }
.mg-episode details { flex-basis: 100%; color: var(--mg-muted); }
.mg-page .mg-pills button.is-active b, .mg-page .mg-primary strong { color:#fff; }
@media (max-width: 760px) {
  .mg-page { padding: 14px; }
  .mg-header { flex-direction: column; }
  .mg-stats { grid-template-columns: repeat(3, 1fr); }
  .mg-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .mg-card-content { padding: 9px; }
  .mg-card-heading h3 { font-size: 14px; }
  .mg-card-actions button { padding: 5px 6px; font-size: 11px; }
  .mg-batch-bar { bottom: 8px; }
  .mg-list .mg-poster { margin-left: 42px; }
}
@media (max-width: 430px) {
  .mg-grid { grid-template-columns: 1fr; }
  .mg-stats { grid-template-columns: repeat(2, 1fr); }
  .mg-list .mg-card-body { flex-direction: column; }
  .mg-list .mg-poster { width: auto; margin: 12px 12px 0 44px; aspect-ratio: 2/3; }
}
</style>
