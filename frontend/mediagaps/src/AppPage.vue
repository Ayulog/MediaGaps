<script setup lang="ts">
import { ref, shallowRef, markRaw, reactive, toRefs, computed, watch, onMounted, onUnmounted, inject } from 'vue'
import { client } from './api'
import { withPresentation, needsPresentation, readHostPresentation, posterSettings, type PosterSettings, type Presentation } from './presentation'
import {
  DEFAULT_PREFERENCES, normalizePreferences, prepareCatalog, queryCatalog, collectTargets, hasNumberingConflict,
  uniqueTargets, targetFromMovie, targetKey, chunkTargets, numberOrNull, formatCatalogCsv,
} from './catalog'
import { hostEnvironment, hostSnapshot, closeHost, confirmAction, exportTextFile, triggerHaptic } from './host-bridge'
import { isVirtualOrigin, readCatalogPreview, writeCatalogPreview } from './catalog-cache'
import { createRefreshCoordinator } from './refresh-coordinator'
import { LABELS, taskPhase, taskProgress, singleTargetMovie } from './formatters'
import StatsBar from './components/StatsBar.vue'
import FilterToolbar from './components/FilterToolbar.vue'
import CatalogCard from './components/CatalogCard.vue'
import DetailDialog from './components/DetailDialog.vue'
import IgnoreTab from './components/IgnoreTab.vue'
import SettingsTab from './components/SettingsTab.vue'

type AnyItem = Record<string, any>

const props = defineProps<{
  api: any
  pluginId: string
  navKey?: string
  hostSdk?: any
  nativeSubscribe?: (media: Record<string, unknown>) => Promise<any>
  subscriptionManager?: (req: Record<string, unknown>) => Promise<any>
}>()

const emit = defineEmits(['close'])
const sdk = inject<any>('moviepilot:sdk', null) || props.hostSdk
const hostConfirm = inject<any>('moviepilot:confirm', null)
const hostToast = inject<any>('moviepilot:toast', null) || sdk?.ui?.toast || null
const nativeSubscribeFn = inject<any>('moviepilot:nativeSubscribe', props.nativeSubscribe || null) || sdk?.subscriptions?.create || null
const subscriptionManagerFn = inject<any>('moviepilot:subscriptionManager', props.subscriptionManager || null) || sdk?.subscriptions?.manage || null

const request = (method: string, path: string, body?: unknown, key?: string, timeoutMs = 15000) =>
  client(props.api, props.pluginId)(method, path, body, key, timeoutMs)

const pageElement = ref<HTMLElement | null>(null)
const posterConfig = shallowRef<PosterSettings>()
const { isAppHost, platform, theme, narrow, observe } = hostEnvironment(sdk, pageElement)
const filterToolbar = ref<InstanceType<typeof FilterToolbar> | null>(null)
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
let prefSaveTimer: ReturnType<typeof setTimeout> | null = null
let coverageRefreshAttempts = 0
let scanPollErrors = 0
let themeCleanup: (() => void) | undefined
let backCleanup: (() => void) | undefined
let pendingReturnRefresh = false

const virtualOrigin = isVirtualOrigin(window.location)
const snapshot = hostSnapshot(sdk)
const userId = snapshot?.user?.id ?? snapshot?.currentUser?.id ?? sdk?.context?.userId
const instanceId = sdk?.context?.instanceId
const webBase = `${window.location.origin}:${props.pluginId}:${instanceId ?? sdk?.context?.pluginId ?? props.pluginId}`
// The shell shares an origin across servers and may omit instanceId. Only trust
// a namespace obtained from this user's server-side preferences in that case.
let namespace = instanceId || ''
let scopeId = ''
let preferencesEdited = false
let preferencesLoaded = false
let restoredValue = ''
function storageIdentity() {
  if (!virtualOrigin) return webBase + ':' + (userId ?? 'preferences')
  if (!namespace || userId == null) return null
  return JSON.stringify([webBase, namespace, userId])
}
function previewIdentity() { return userId == null ? null : storageIdentity() }
function preferenceKey() {
  const key = storageIdentity()
  return key && 'mediagaps:preferences:v2:' + key
}
function restoredPreferences() {
  const key = preferenceKey()
  try { return normalizePreferences(key && JSON.parse(localStorage.getItem(key) || '{}')) }
  catch { return normalizePreferences({}) }
}
const preferences = reactive(restoredPreferences())

function cachePreferences(value: typeof preferences) {
  const key = preferenceKey()
  if (key) try { localStorage.setItem(key, JSON.stringify(value)) } catch {}
}

function savePreferences() {
  prefSaveTimer = null
  const value = normalizePreferences(preferences)
  cachePreferences(value)
  if (virtualOrigin && !preferencesLoaded) return
  const payload = virtualOrigin ? { ...value, namespace, scopeId } : value
  try { void Promise.resolve(sdk?.preferences?.set?.('preferences_v2', payload)).catch(() => {}) } catch {}
}

async function restoreHostState() {
  let saved
  try { saved = await sdk?.preferences?.get?.('preferences_v2') } catch { /* Local fallback. */ }
  if (disposed) return
  preferencesLoaded = true
  if (virtualOrigin) {
    namespace ||= saved?.namespace || globalThis.crypto?.randomUUID?.() || ''
    if (!catalogFetched.value) scopeId = saved?.scopeId || ''
  }
  if (saved && !preferencesEdited) {
    const value = normalizePreferences(saved)
    restoredValue = JSON.stringify(value)
    Object.assign(preferences, value)
    cachePreferences(value)
  }
  if (virtualOrigin && catalogFetched.value && (saved?.scopeId !== scopeId || preferencesEdited)) savePreferences()
  if (!catalogFetched.value) {
    const preview = await readCatalogPreview(previewIdentity(), scopeId)
    if (preview && !catalogFetched.value && !disposed) applyCatalog(preview, false)
  }
}
const {
  searchQuery, statusFilter, typeFilter, libraryFilter, gapFilter, subscriptionFilter, seasonGapFilter,
  ratingMin, votesMin, unratedOnly, secondarySort, secondaryDirection,
  yearMin, yearMax, completionMin, completionMax, missingMin, groupTvSeasons, includeUpcoming, sortBy, sortDirection, viewMode,
} = toRefs(preferences)

function recentYears(count: number) {
  const year = new Date().getFullYear()
  yearMin.value = year - count + 1
  yearMax.value = year
}

const catalog = shallowRef<any>(null)
const artwork = shallowRef<Presentation>({})
const catalogItems = computed<AnyItem[]>(() => withPresentation(catalog.value?.items || [], artwork.value))
const catalogLibraries = computed(() => {
  const libraries: AnyItem[] = Array.isArray(catalog.value?.libraries) ? catalog.value.libraries : []
  return libraries.map(lib => ({ id: String(lib.id), name: lib.name || String(lib.id) }))
})
const attemptedGroups = new Set<string>()
let artworkTimer: ReturnType<typeof setTimeout> | undefined
let artworkBusy = false
const artworkReady = ref(false)
let artworkMode = 0
let catalogEtag = ''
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
const parentTvGroupCard = shallowRef<AnyItem>()
let detailRequest = 0
const detailMovies = computed(() => detail.value?.kind === 'movie'
  ? withPresentation([detail.value.card], artwork.value)[0].movies || [] : [])
const detailRows = ref<AnyItem[]>([])
const episodeGroupsInfo = ref<any>(null)
const episodeGroupsLoading = ref(false)
const episodeGroupSaving = ref(false)
const episodeGroupOverrides = ref<any[]>([])

const settings = ref<any>(null)
const settingsDraft = ref<any>(null)
const settingsRevision = ref('')
const serversInfo = ref<{ servers: any[]; selected?: string; error?: string | null }>({ servers: [], selected: '', error: null })
const availableLibraries = ref<any[]>([])
const scans = ref<any[]>([])
const activeScans = computed(() => scans.value.filter(task => ['QUEUED', 'RUNNING', 'PAUSED'].includes(task.state)))
const validation = ref<any>(null)
const suspects = ref<any>(null)
const cleanupInfo = ref<any>(null)
const rules = ref<any[]>([])

const summary = computed(() => catalog.value?.summary || {})

function showToast(message: string, type: 'success' | 'info' | 'warning' | 'error' = 'success') {
  if (disposed) return
  if (toastTimer) clearTimeout(toastTimer)
  toast.value = null
  try {
    const target = hostToast?.[type] || hostToast?.info
    if (target) { target.call(hostToast, message); return }
  } catch { /* Show the in-page fallback. */ }
  toast.value = { message, type }
  toastTimer = setTimeout(() => { toast.value = null }, 3000)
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
  if (authoritative) {
    catalogFetched.value = true
    catalogEtag = typeof result?.etag === 'string' ? result.etag : ''
  }
  if (libraryFilter.value !== 'all' && catalogLibraries.value.length &&
      !catalogLibraries.value.some(lib => lib.id === libraryFilter.value)) {
    libraryFilter.value = 'all'
  }
  const valid = new Set(displayItems.value.map(item => item.key))
  selectedKeys.value = selectedKeys.value.filter(key => valid.has(key))
  if (parentTvGroupCard.value) {
    const parentKey = parentTvGroupCard.value.key
    parentTvGroupCard.value = prepareCatalog(catalogItems.value, 'tv', true, includeUpcoming.value)
      .find(item => item.key === parentKey && item.isTvGroup)
  }
  if (detail.value?.card) {
    const old = detail.value
    const candidates = prepareCatalog(catalogItems.value, old.card.isMovieUnit ? 'movie' : 'all', Boolean(old.card.isTvGroup), includeUpcoming.value)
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
    const useEtag = silent && catalogEtag && catalogFetched.value && !catalogPreview.value
    const path = useEtag ? `reports/catalog?etag=${encodeURIComponent(catalogEtag)}` : 'reports/catalog'
    const result = await request('get', path, undefined, undefined, 12000)
    if (disposed) return
    if (result?.unchanged) {
      if (result.coverage && catalog.value) {
        catalog.value = markRaw({ ...catalog.value, coverage: result.coverage })
      }
      scheduleCoverageRefresh()
      return
    }
    if (virtualOrigin && scopeId !== result?.scope_id) {
      scopeId = result?.scope_id || ''
      if (preferencesLoaded) savePreferences()
    }
    applyCatalog(result)
    const nextMode = result?.presentation_version >= 2 ? 3 : result?.presentation_version ? 2 : 1
    if (result?.report && artworkMode !== nextMode) {
      artworkMode = nextMode
      if (artworkMode >= 2) void loadArtworkIndex()
      else artworkReady.value = true
    }
    console.info('[MediaGaps] catalog', {
      elapsed_ms: Math.round(performance.now() - started),
      items: result?.items?.length || 0,
      source: result?.cache?.source || 'server',
    })
    scheduleCoverageRefresh()
    if (previewTimer) clearTimeout(previewTimer)
    previewTimer = setTimeout(() => { if (!disposed) void writeCatalogPreview(previewIdentity(), result) }, 250)
  } catch (e: any) {
    if (disposed) return
    catalogError.value = errorText(e)
    if (!silent) showToast(catalogError.value, 'warning')
  } finally { if (!disposed) catalogRefreshing.value = false }
}
const catalogReads = createRefreshCoordinator(readCatalog, () => disposed)
function refreshCatalog(silent = false, afterCurrent = false): Promise<void> {
  if (!silent) { coverageRefreshAttempts = 0; attemptedGroups.clear(); catalogEtag = '' }
  return catalogReads.refresh(silent, afterCurrent)
}

const preparedItems = computed(() => prepareCatalog(catalogItems.value, typeFilter.value, groupTvSeasons.value, includeUpcoming.value))
const catalogQuery = computed(() => queryCatalog(preparedItems.value, preferences))
const counts = computed(() => catalogQuery.value.counts)
const displayItems = computed(() => catalogQuery.value.items)
const selectedKeySet = computed(() => new Set(selectedKeys.value))
const selectedCards = computed(() => displayItems.value.filter(item => selectedKeySet.value.has(item.key)))
const selectedConflictCards = computed(() => selectedCards.value.filter(card => hasNumberingConflict(card)))
const selectedFillTargets = computed(() => collectTargets(selectedCards.value, false, includeUpcoming.value, true))
const selectedUpgradeTargets = computed(() => collectTargets(selectedCards.value, true, includeUpcoming.value))
const renderedItems = computed(() => displayItems.value.slice(0, renderLimit.value))
const ratingQuery = computed(() => numberOrNull(ratingMin.value) !== null || numberOrNull(votesMin.value) !== null ||
  unratedOnly.value || sortBy.value === 'rating' || secondarySort.value === 'rating')
const incompleteRatings = computed(() => ratingQuery.value && preparedItems.value.some(card =>
  (card.media_type === 'tv' ? [card] : card.movies || []).some((row: AnyItem) =>
    row.vote_count == null && row.vote_average == null && !artwork.value[row.media_type + ':' + row.media_id])))

function groupKey(card: AnyItem): string {
  return card.collection_key || card.seasons?.[0]?.key || card.key
}

function nextArtworkKeys(limit: number): string[] {
  if (tab.value !== 'gaps' || !artworkReady.value || !mutationsReady.value) return []
  const keys: string[] = []
  const seen = new Set<string>()
  const collect = (cards: AnyItem[]) => {
    for (const card of cards) {
      if (keys.length >= limit) break
      const key = groupKey(card)
      if (seen.has(key) || attemptedGroups.has(key)) continue
      if (needsPresentation(card, artwork.value, posterConfig.value?.domain)) {
        seen.add(key)
        keys.push(key)
      }
    }
  }
  collect(renderedItems.value)
  if (keys.length < limit && ratingQuery.value) collect(preparedItems.value)
  return keys
}

function scheduleArtwork() {
  if (disposed || artworkBusy || artworkTimer) return
  const batchLimit = artworkMode === 3 ? 15 : 1
  if (!nextArtworkKeys(batchLimit).length) return
  artworkTimer = setTimeout(async () => {
    artworkTimer = undefined
    const keys = nextArtworkKeys(batchLimit)
    if (!keys.length || disposed) return
    for (const k of keys) attemptedGroups.add(k)
    artworkBusy = true
    try {
      let rows: Presentation
      if (artworkMode === 3) {
        rows = await request('post', 'reports/presentation/batch', { keys }, undefined, 25000)
      } else if (artworkMode === 2) {
        rows = await request('get', 'reports/presentation/' + encodeURIComponent(keys[0]), undefined, undefined, 20000)
      } else {
        rows = await readHostPresentation(props.api, keys[0])
      }
      if (!disposed && rows && Object.keys(rows).length) artwork.value = { ...artwork.value, ...rows }
    } catch { /* Keep the report usable. A manual refresh retries unavailable groups. */ }
    finally { artworkBusy = false; scheduleArtwork() }
  }, 220)
}
watch([renderedItems, ratingQuery, artworkReady, tab], scheduleArtwork)

async function loadArtworkIndex() {
  try {
    const rows = await request('get', 'reports/presentation')
    if (!disposed) artwork.value = { ...rows, ...artwork.value }
  } catch { /* Visible cards can still request their individual metadata. */ }
  finally { if (!disposed) artworkReady.value = true }
}

const activeFilterCount = computed(() => [
  libraryFilter.value !== 'all', gapFilter.value !== 'all', subscriptionFilter.value !== 'all', seasonGapFilter.value !== 'all',
  unratedOnly.value, numberOrNull(ratingMin.value) !== null, numberOrNull(votesMin.value) !== null,
  numberOrNull(yearMin.value) !== null, numberOrNull(yearMax.value) !== null,
  numberOrNull(completionMin.value) !== null, numberOrNull(completionMax.value) !== null,
  numberOrNull(missingMin.value) !== null,
].filter(Boolean).length)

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
  Object.assign(preferences, {
    ...DEFAULT_PREFERENCES, statusFilter: 'all', groupTvSeasons: groupTvSeasons.value,
    includeUpcoming: includeUpcoming.value,
    viewMode: viewMode.value, sortBy: sortBy.value, sortDirection: sortDirection.value,
  })
}

function applyAlmostComplete() {
  completionMin.value = 50
  completionMax.value = 99
  gapFilter.value = 'confirmed'
  if (statusFilter.value === 'owned' || statusFilter.value === 'future') {
    statusFilter.value = 'actionable'
  }
}

function exportGapsCsv() {
  if (!displayItems.value.length) {
    showToast('当前筛选没有可导出的项目', 'info')
    return
  }
  void guard(async () => {
    const name = `mediagaps-gaps-${new Date().toISOString().slice(0, 10)}.csv`
    showToast(await exportTextFile(sdk, `${displayItems.value.length} 项缺口清单`, name, 'text/csv', formatCatalogCsv(displayItems.value)), 'info')
  }, true)
}

watch(includeUpcoming, (val) => {
  if (!val && statusFilter.value === 'future') statusFilter.value = 'actionable'
  selectedKeys.value = []
})

watch([searchQuery, typeFilter, libraryFilter, ratingMin, votesMin, unratedOnly, yearMin, yearMax, gapFilter, subscriptionFilter],
  () => { selectedKeys.value = [] })

watch(preferences, () => {
  renderLimit.value = 48
  lastSelectIndex.value = null
  if (!preferencesEdited && restoredValue === JSON.stringify(normalizePreferences(preferences))) return
  preferencesEdited = true
  if (prefSaveTimer) clearTimeout(prefSaveTimer)
  prefSaveTimer = setTimeout(savePreferences, 250)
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

function ignoreItemsForCards(cards: AnyItem[]) {
  const items: any[] = []
  for (const card of cards) {
    if (card.isMovieUnit) {
      items.push({ kind: 'unit', target: card.key, reason: '忽略电影' })
    } else if (card.totalMovies != null) {
      for (const movie of card.movies) items.push({ kind: 'unit', target: movie.key, reason: '忽略匹配电影' })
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

async function quickSubscribeTargets(targets: any[], intent: 'fill_gap' | 'upgrade' = 'fill_gap', force = false, skippedConflicts = 0) {
  if (batchProgress.value) { showToast('上一批操作仍在处理，请等待结果', 'info'); return null }
  if (!requireCurrentCatalog()) return null
  const unique = uniqueTargets(targets)
  if (!unique.length) {
    if (skippedConflicts > 0 && intent === 'fill_gap') {
      showToast(`所选 ${skippedConflicts} 项均存在季号错位，批量补缺已自动跳过；请进入详情核对后再单独提交`, 'warning')
    } else {
      showToast(intent === 'upgrade' ? '所选项目没有已拥有的洗版目标' : '没有可补缺的目标', 'info')
    }
    return null
  }
  void triggerHaptic(sdk)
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
    const conflictNote = skippedConflicts > 0 ? `，已跳过 ${skippedConflicts} 项季号错位` : ''
    showToast(`${intent === 'upgrade' ? '洗版' : '补缺'}：创建 ${created}，已存在 ${skipped}${failed ? `，需处理 ${failed}` : ''}${conflictNote}`, (failed || skippedConflicts) ? 'warning' : 'success')
    catalogEtag = ''
    await refreshCatalog(true, true)
    return { created, skipped, failed, items: outcomes }
  } finally { batchProgress.value = null }
}

async function confirmIfNumberingConflict(card: AnyItem): Promise<boolean> {
  if (!hasNumberingConflict(card)) return true
  const conflict = card.numbering_conflict || (card.seasons || []).find((s: AnyItem) => s?.numbering_conflict)?.numbering_conflict
  const summaryText = conflict?.summary ? `（${conflict.summary}）` : ''
  return await confirmAction(
    sdk,
    hostConfirm,
    `「${card.title || card.key}」检测到季号体系错位${summaryText}，直接订阅可能导致重复下载。建议先核对 Emby 季号或在详情中切换 TMDB 版本。仍要继续提交？`,
    { title: '检测到季号体系错位', confirmText: '仍要继续', cancelText: '先去核对', type: 'warn' },
  )
}

async function quickCard(card: AnyItem, intent: 'fill_gap' | 'upgrade' = 'fill_gap') {
  await cardAction(card.key, async () => {
    if (intent === 'fill_gap' && (!await confirmIfNumberingConflict(card) || disposed)) return
    await quickSubscribeTargets(collectTargets([card], intent === 'upgrade', includeUpcoming.value), intent)
  })
}

async function quickMovieTarget(target: AnyItem) {
  await guard(async () => { await quickSubscribeTargets([target], 'fill_gap') })
}

async function batchDetailMovies(targets: AnyItem[], upgrade: boolean) {
  await guard(async () => {
    if (!targets.length) { showToast('没有可订阅目标', 'info'); return }
    await quickSubscribeTargets(targets, upgrade ? 'upgrade' : 'fill_gap')
  })
}

async function batchQuick(intent: 'fill_gap' | 'upgrade') {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => {
    const skipConflicts = intent === 'fill_gap'
    const skippedConflictCount = skipConflicts ? cards.filter(card => hasNumberingConflict(card)).length : 0
    const targets = collectTargets(cards, intent === 'upgrade', includeUpcoming.value, skipConflicts)
    const result = await quickSubscribeTargets(targets, intent, false, skippedConflictCount)
    if (!result) return
    const failed = new Set(result.items.filter(r => !['CREATED', 'SKIPPED_EXISTING'].includes(r.status)).map(r => targetKey(r.originalTarget)))
    selectedKeys.value = cards.filter(card => collectTargets([card], intent === 'upgrade', includeUpcoming.value, skipConflicts).some(target => failed.has(targetKey(target)))).map(card => card.key)
  })
}

async function retryFailedTargets() {
  const targets = [...retryableTargets.value]
  await guard(async () => { await quickSubscribeTargets(targets, lastIntent.value, true) })
}

function formatRefreshOutcome(result: any, manualSync = false): { text: string; tone: 'success' | 'info' | 'warning' } {
  const patched = Number(result?.patched || 0)
  const found = Number(result?.storage_found || 0)
  const synced = Number(result?.storage_synced || 0)
  const details = Array.isArray(result?.sync_details) ? result.sync_details : []
  const err = details.find((d: any) => d?.error)?.error
  if (patched && !found) return { text: `已发现 ${patched} 项新入库并更新缺口状态`, tone: 'success' }
  if (found) {
    if (err) return { text: `网盘已核实 ${found} 项，但同步失败：${err}`, tone: 'warning' }
    if (synced) return { text: `${patched ? `Emby 新增 ${patched} 项；` : ''}网盘核实 ${found} 项已触发同步入库，稍后将自动复核`, tone: 'success' }
    return { text: `网盘已核实 ${found} 项存在，已标记为存储待入库`, tone: 'info' }
  }
  return { text: manualSync ? 'Emby 与网盘均未发现可同步文件' : '暂未在 Emby 中发现新入库副本', tone: 'info' }
}

async function refreshCardGroup(card: AnyItem) {
  if (!requireCurrentCatalog()) return
  const targetKeyStr = card.isTvGroup ? card.key : (card.collection_key || card.key)
  await cardAction(card.key, async () => {
    const result = await request('post', `groups/${encodeURIComponent(targetKeyStr)}/refresh`, {}, undefined, 45000)
    const outcome = formatRefreshOutcome(result, false)
    showToast(outcome.text, outcome.tone)
    if (result?.patched || result?.storage_changed) {
      catalogEtag = ''
      await refreshCatalog(true, true)
      if (detail.value?.kind === 'tv' && detail.value.card?.key) {
        const group = await request('get', `reports/groups/${encodeURIComponent(detail.value.card.key)}`)
        detailRows.value = group?.rows || []
      }
    }
  })
}

async function storageSyncCardGroup(card: AnyItem) {
  if (!requireCurrentCatalog()) return
  const targetKeyStr = card.isTvGroup ? card.key : (card.collection_key || card.key)
  await cardAction(card.key, async () => {
    void triggerHaptic(sdk)
    const result = await request('post', `groups/${encodeURIComponent(targetKeyStr)}/storage-sync`, {}, undefined, 60000)
    const outcome = formatRefreshOutcome(result, true)
    showToast(outcome.text, outcome.tone)
    if (result?.patched || result?.storage_changed || result?.storage_synced) {
      catalogEtag = ''
      await refreshCatalog(true, true)
      if (detail.value?.kind === 'tv' && detail.value.card?.key) {
        const group = await request('get', `reports/groups/${encodeURIComponent(detail.value.card.key)}`)
        detailRows.value = group?.rows || []
      }
    }
  })
}

async function storageSyncUnit(row: AnyItem) {
  if (!requireCurrentCatalog() || !row?.key) return
  await cardAction(row.key, async () => {
    void triggerHaptic(sdk)
    const result = await request('post', `units/${encodeURIComponent(row.key)}/storage-sync`, {}, undefined, 60000)
    const outcome = formatRefreshOutcome(result, true)
    showToast(outcome.text, outcome.tone)
    if (result?.patched || result?.storage_changed || result?.storage_synced) {
      catalogEtag = ''
      await refreshCatalog(true, true)
      if (detail.value?.kind === 'tv' && detail.value.card?.key) {
        const group = await request('get', `reports/groups/${encodeURIComponent(detail.value.card.key)}`)
        detailRows.value = group?.rows || []
      }
    }
  })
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
  } finally { catalogEtag = ''; await refreshCatalog(true, true) }
}

async function batchIgnore() {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => { await ignoreCards(cards); clearSelection() })
}

async function ignoreCard(card: AnyItem) {
  await cardAction(card.key, async () => { await ignoreCards([card]) })
}

async function ignoreEpisode(row: AnyItem) {
  if (!requireCurrentCatalog()) return
  await cardAction(row.key, async () => {
    await request('post', 'ignore-rules/batch', { items: [{ kind: 'unit', target: row.key, reason: '忽略单集' }] })
    row.ignored = true
    showToast('已忽略本集', 'success')
    catalogEtag = ''
    await refreshCatalog(true, true)
  })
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

function resourceSearch(item: AnyItem, mode: 'auto' | 'season_name' | 'season_code' = 'auto') {
  const title = String(item.title || '').trim()
  const match = item.media_type === 'tv' && /^S?(\d+)$/i.exec(String(item.season ?? '').trim())
  const season = match ? Number(match[1]) : undefined
  const seasonName = item.media_type === 'tv' ? String(item.season_name || '').trim() : ''
  const useSeasonName = Boolean(seasonName) && (
    mode === 'season_name' || (mode === 'auto' && Boolean(item.season_name_standalone))
  )
  // Android's resource route only consumes keyword. Keep the numeric season
  // as well for hosts that support structured media searches.
  let keyword: string
  if (useSeasonName) {
    keyword = item.season_name_standalone ? seasonName : `${title} ${seasonName}`.trim()
  } else {
    keyword = season === undefined ? title
      : `${title.replace(/\s+S\d+$/i, '')} S${String(season).padStart(2, '0')}`.trim()
  }
  const media = {
    media_source: 'themoviedb',
    media_id: String(item.media_id),
    type: item.media_type === 'movie' ? '电影' : '电视剧',
    title,
    year: item.year ?? undefined,
    season,
  }
  return { keyword, media }
}

async function openMpSearch(card: AnyItem, mode: 'auto' | 'season_name' | 'season_code' = 'auto') {
  if (card.media_type === 'movie' && !card.isMovieUnit) {
    const single = singleTargetMovie(card)
    if (single) { card = single }
    else { await openDetail(card); showToast('请在合集详情中选择要搜索的电影', 'info'); return }
  }
  const { keyword, media } = resourceSearch(firstSeason(card), mode)
  if (sdk?.resources?.search) {
    try {
      const result = await sdk.resources.search({ keyword, media })
      if (result?.success || result?.status === 'opened' || result?.cancelled) return
    } catch { /* Older hosts may only support route navigation. */ }
  }
  const query = {
    keyword, type: media.type, media_source: media.media_source, media_id: media.media_id,
    ...(media.season === undefined ? {} : { season: media.season }),
  }
  if (sdk?.navigation?.push) {
    try {
      const result = await sdk.navigation.push({ path: '/resource', query })
      if (result?.success || result?.status === 'opened') return
    } catch { /* Fall back to the browser router below. */ }
  }
  if (isAppHost) {
    showToast('当前宿主无法打开 MP 资源搜索', 'warning')
    return
  }
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query)) params.set(key, String(value))
  window.location.hash = '#/resource?' + params.toString()
}

function openedNativePage(result: any, page: string) {
  if (result?.status !== 'opened' || result?.success === false) return false
  pendingReturnRefresh = true
  showToast(`已打开${page}，操作后返回将自动刷新`, 'info')
  return true
}

function onReturn() {
  if (disposed || !pendingReturnRefresh || document.visibilityState === 'hidden') return
  pendingReturnRefresh = false
  coverageRefreshAttempts = 0
  void refreshCatalog(true, true)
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
    if (!await confirmIfNumberingConflict(card) || disposed) return
    const media = nativeMedia(card)
    if (nativeSubscribeFn) {
      try {
        const result = await nativeSubscribeFn(media)
        if (openedNativePage(result, '媒体详情页')) return
        if (result?.success) { showToast('已打开 MoviePilot 原生订阅', 'success'); return }
        if (result?.cancelled || ['CANCELLED', 'PERMISSION_DENIED', 'HOST_DISPOSED'].includes(result?.code)) {
          if (result?.message) showToast(result.message, 'info')
          return
        }
      } catch (e: any) {
        if (['CANCELLED', 'PERMISSION_DENIED', 'HOST_DISPOSED'].includes(e?.code)) return
      }
    }
    const targets = card.isMovieUnit ? [targetFromMovie(card)] : collectTargets([card], false, includeUpcoming.value)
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
      if (openedNativePage(result, '媒体详情页') || result?.success) return
    } catch {}
  }
  window.open(`https://www.themoviedb.org/${item.media_type === 'tv' ? 'tv' : 'movie'}/${item.media_id}`, '_blank')
}

async function manageSubscription(card: AnyItem, action: 'edit' | 'search' = 'edit') {
  if (!requireCurrentCatalog()) return
  const ids = card.subscription_ids || []
  if (card.isTvGroup && ids.length > 1) {
    await openDetail(card)
    showToast('本剧包含多个季订阅，请在详情中选择对应季的订阅操作', 'info')
    return
  }
  const subscriptionId = ids[0]
  if (!Number.isSafeInteger(Number(subscriptionId)) || Number(subscriptionId) <= 0) { showToast('没有找到对应订阅', 'info'); return }
  if (isAppHost && action === 'search') {
    await cardAction('search:' + subscriptionId, async () => {
      const response = await props.api.post(`subscribe/search/${Number(subscriptionId)}`)
      const result = typeof response?.success === 'boolean' ? response : response?.data
      if (result?.success !== true) throw new Error(result?.message || '未确认订阅搜索结果，请在 MP 中核对')
      showToast(result.message || '已触发订阅搜索')
      await refreshCatalog(true, true)
    })
    return
  }
  if (!subscriptionManagerFn) { showToast('宿主未提供订阅管理能力', 'warning'); return }
  try {
    const result = await subscriptionManagerFn({ action, subscriptionId: Number(subscriptionId), onChanged: () => refreshCatalog(true, true) })
    if (openedNativePage(result, '订阅管理页')) return
    if (result?.success) showToast(action === 'search' ? '已触发订阅搜索' : '已打开订阅管理', 'success')
    else showToast(result?.message || '订阅操作未完成', 'warning')
    catalogEtag = ''
    await refreshCatalog(true, true)
  } catch (e: any) {
    showToast(errorText(e), 'error')
  }
}

async function openDetail(card: AnyItem, season?: AnyItem) {
  const requestId = ++detailRequest
  if (!season) parentTvGroupCard.value = undefined
  if (card.isTvGroup && !season) {
    detail.value = { kind: 'tvgroup', card }
    detailRows.value = []
    return
  }
  const item = season || card
  if (item.media_type === 'tv') {
    await guard(async () => {
      const group = await request('get', `reports/groups/${encodeURIComponent(item.key)}`)
      if (disposed || requestId !== detailRequest) return
      parentTvGroupCard.value = season && card.isTvGroup ? card : undefined
      detail.value = { kind: 'tv', card: item, group }
      detailRows.value = group?.rows || []
    }, true)
    return
  }
  detail.value = { kind: 'movie', card: item }
}

function openSeasonDetail(season: AnyItem, parent?: AnyItem) {
  const group = parent || detail.value?.card
  if (group?.isTvGroup) void openDetail(group, season)
  else void openDetail(season)
}

function closeDetail() {
  detailRequest++
  detail.value = null
  parentTvGroupCard.value = undefined
  detailRows.value = []
}

function handleBack() {
  if (detail.value?.kind === 'tv' && parentTvGroupCard.value) {
    void openDetail(parentTvGroupCard.value)
  } else if (detail.value) closeDetail()
  else if (filterToolbar.value?.closeMobileFilters()) return true
  else if (selectedKeys.value.length) clearSelection()
  else if (tab.value !== 'gaps') switchTab('gaps')
  else return false
  return true
}

function backOrClose() {
  if (!handleBack()) void closeHost(sdk, () => emit('close'))
}

async function loadVersions(row: AnyItem) {
  await guard(async () => {
    row.versions = await request('get', `units/${encodeURIComponent(row.key)}/versions`)
  }, true)
}

async function loadEpisodeGroups(mediaId: string, refresh = false) {
  if (!mediaId) return
  episodeGroupsLoading.value = true
  try {
    const q = refresh ? '?refresh=true' : ''
    const data = await request('get', `tv/${encodeURIComponent(mediaId)}/episode-groups${q}`, undefined, undefined, 30000)
    if (!disposed) episodeGroupsInfo.value = data
  } catch (e: any) {
    showToast(errorText(e), 'error')
  } finally {
    if (!disposed) episodeGroupsLoading.value = false
  }
}

async function selectEpisodeGroup(mediaId: string, mode: 'auto' | 'default' | 'group', episodeGroupId?: string | null) {
  if (!requireCurrentCatalog() || !mediaId) return
  episodeGroupSaving.value = true
  try {
    await request('put', `tv/${encodeURIComponent(mediaId)}/episode-group`, {
      mode,
      episode_group_id: mode === 'group' ? episodeGroupId : null,
    }, undefined, 30000)
    const msg = mode === 'auto' ? '已恢复自动版本匹配并重算缺口' : mode === 'default' ? '已锁定 TMDB 默认版并重算缺口' : '已锁定剧集组并重算缺口'
    showToast(msg, 'success')
    catalogEtag = ''
    await refreshCatalog(true, true)
    if (detail.value && String(detail.value.card?.media_id) === String(mediaId)) {
      const grouped = prepareCatalog(catalogItems.value, 'tv', true, includeUpcoming.value)
      const updatedTv = grouped.find(item => String(item.media_id) === String(mediaId))
      if (detail.value.kind === 'tv') {
        const key = detail.value.card.key
        const updatedSeason = (updatedTv?.isTvGroup ? updatedTv.seasons : [updatedTv]).find((s: AnyItem) => s?.key === key)
        if (updatedSeason) {
          const group = await request('get', `reports/groups/${encodeURIComponent(key)}`)
          if (disposed || detail.value?.card?.key !== key) return
          detail.value = { kind: 'tv', card: updatedSeason, group }
          detailRows.value = group?.rows || []
        } else if (updatedTv) {
          detail.value = { kind: updatedTv.isTvGroup ? 'tvgroup' : 'tv', card: updatedTv }
          detailRows.value = []
        } else {
          detail.value = null
        }
      } else if (updatedTv) {
        detail.value = { kind: updatedTv.isTvGroup ? 'tvgroup' : 'tv', card: updatedTv }
      }
    }
    await loadEpisodeGroups(mediaId, false)
    void loadEpisodeGroupOverrides()
  } catch (e: any) {
    showToast(errorText(e), 'error')
  } finally {
    if (!disposed) episodeGroupSaving.value = false
  }
}

async function loadEpisodeGroupOverrides() {
  try {
    const list = await request('get', 'episode-group-overrides', undefined, undefined, 8000)
    if (!disposed && Array.isArray(list)) episodeGroupOverrides.value = list
  } catch { /* Non-fatal when older backend */ }
}

async function deleteEpisodeGroupOverride(mediaId: string) {
  await guard(async () => {
    await request('delete', `episode-group-overrides/${encodeURIComponent(mediaId)}`, undefined, undefined, 30000)
    showToast('已解除版本锁定并恢复自动匹配', 'success')
    catalogEtag = ''
    await loadEpisodeGroupOverrides()
    await refreshCatalog(true, true)
  })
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
  if (wasActive && becameComplete) { catalogEtag = ''; void refreshCatalog(true, true) }
  else if (scans.value.some(task => ['QUEUED', 'RUNNING'].includes(task.state)) && !catalog.value?.report) void refreshCatalog(true)
  scheduleScanPoll()
}

async function loadSettings() {
  const result = await request('get', 'settings')
  settings.value = result
  settingsDraft.value = {
    emby_server: '',
    excluded_libraries: [],
    notify_new_gaps: false,
    strict_identity_scope: true,
    use_episode_groups: true,
    storage_verify_enabled: false,
    storage_type: 'u115',
    storage_auto_sync: true,
    storage_sync_mode: 'cms_native',
    storage_cache_ttl_minutes: 30,
    sync_recheck_delay_seconds: 45,
    sync_emby_refresh: true,
    cms_base_url: '',
    cms_username: '',
    cms_password: '',
    cms_api_token: '',
    strm_cloud_prefix: '/影视',
    strm_local_root: '',
    strm_url_template: '',
    sync_webhook_url: '',
    ...(result?.config || {}),
  }
  settingsRevision.value = result?.revision || ''
}

async function loadScopeOptions() {
  try {
    const res = await request('get', 'servers', undefined, undefined, 8000)
    if (!disposed && res) serversInfo.value = res
  } catch { /* Non-fatal when offline or older backend */ }
  try {
    const libs = await request('get', 'libraries/available', undefined, undefined, 8000)
    if (!disposed && Array.isArray(libs)) availableLibraries.value = libs
  } catch { /* Non-fatal when Emby unreachable or older backend */ }
}

async function saveSettings() {
  await guard(async () => {
    const result = await request('put', 'settings', { config: settingsDraft.value, expected_revision: settingsRevision.value })
    settingsDraft.value = { ...(result?.config || {}) }
    settingsRevision.value = result?.revision || ''
    showToast('设置已保存并重新加载', 'success')
    catalogEtag = ''
    void loadScopeOptions()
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
    suspects.value = await request('get', 'diagnostics/suspects')
    validation.value = await request('get', 'reports/validation')
  }, true)
}

async function exportDiagnostics() {
  await guard(async () => {
    const data = await request('get', 'diagnostics/bundle')
    const name = `mediagaps-diagnostics-${new Date().toISOString().replace(/[:.]/g, '-')}.json`
    showToast(await exportTextFile(sdk, '诊断包', name, 'application/json', JSON.stringify(data, null, 2)), 'info')
  })
}

async function cleanup() {
  const keep = Math.min(10, Math.max(2, Number(settingsDraft.value?.keep_generations) || 5))
  await guard(async () => {
    if (!await confirmAction(sdk, hostConfirm, `只删除最近 ${keep} 份成功报告之外的旧报告代与可再生数据，保留用户规则、订阅记录和活动任务。继续？`) || disposed) return
    cleanupInfo.value = await request('post', 'cache/cleanup', { keep_generations: keep })
    showToast(`清理完成（已保留最近 ${keep} 份报告）`, 'success')
    catalogEtag = ''
    await refreshCatalog(true, true)
  })
}

async function loadRules() {
  rules.value = (await request('get', 'ignore-rules')) || []
}

async function restoreRule(rule: any) {
  await guard(async () => {
    await request('delete', `ignore-rules/${encodeURIComponent(rule.id)}`)
    showToast('已恢复', 'success')
    await loadRules()
    catalogEtag = ''
    await refreshCatalog(true, true)
  })
}

async function batchRestore(ids: string[]) {
  if (!ids.length) return
  await guard(async () => {
    const result = await request('post', 'ignore-rules/batch-delete', { ids })
    showToast(`已恢复 ${result?.restored ?? result?.deleted ?? ids.length} 条规则`, 'success')
    await loadRules()
    catalogEtag = ''
    await refreshCatalog(true, true)
  })
}

function switchTab(next: 'gaps' | 'ignore' | 'settings') {
  tab.value = next
  if (next === 'ignore') void guard(loadRules, true)
  if (next === 'settings') void guard(async () => { await loadScans(); await loadSettings(); void loadScopeOptions(); void loadEpisodeGroupOverrides() }, true)
}

const loadMoreEl = ref<HTMLElement | null>(null)
const showBackTop = ref(false)
const batchBar = ref<HTMLElement | null>(null)
const batchHeight = ref(0)
watch(batchBar, (bar, _, cleanup) => {
  const measure = () => { batchHeight.value = bar?.offsetHeight || 0 }
  measure()
  if (bar && typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(measure)
    observer.observe(bar)
    cleanup(() => observer.disconnect())
  }
}, { flush: 'post' })
let loadMoreObserver: IntersectionObserver | undefined

function setupLoadMoreObserver() {
  loadMoreObserver?.disconnect()
  loadMoreObserver = undefined
  if (disposed || typeof IntersectionObserver === 'undefined' || !loadMoreEl.value) return
  loadMoreObserver = new IntersectionObserver(entries => {
    if (disposed) return
    if (entries.some(e => e.isIntersecting && e.intersectionRatio > 0) && displayItems.value.length > renderLimit.value) {
      renderLimit.value += 48
    }
  })
  loadMoreObserver.observe(loadMoreEl.value)
}

watch(loadMoreEl, () => { setupLoadMoreObserver() })

function onWindowScroll() {
  if (!disposed) showBackTop.value = (window.scrollY || 0) > 600
}

function scrollToTop() {
  if (typeof window.scrollTo === 'function') window.scrollTo({ top: 0, behavior: 'smooth' })
}

onMounted(() => {
  void props.api.get('system/global?token=moviepilot', { timeout: 3000, feedback: 'silent' })
    .then((data: any) => { posterConfig.value = posterSettings(data) })
    .catch(() => { posterConfig.value = posterSettings() })
  themeCleanup = observe()
  try { backCleanup = sdk?.navigation?.onBack?.(handleBack) } catch {}
  document.addEventListener('visibilitychange', onReturn)
  window.addEventListener('focus', onReturn)
  if (typeof window.addEventListener === 'function') window.addEventListener('scroll', onWindowScroll, { passive: true })
  setupLoadMoreObserver()
  void restoreHostState()
  void refreshCatalog()
  void loadScans().catch(() => { /* Report loading remains independent of task status. */ })
})

onUnmounted(() => {
  disposed = true
  clearTimeout(artworkTimer)
  loadMoreObserver?.disconnect()
  if (typeof window.removeEventListener === 'function') window.removeEventListener('scroll', onWindowScroll)
  for (const timer of [toastTimer, coverageTimer, scanTimer, previewTimer, prefSaveTimer]) if (timer) clearTimeout(timer)
  themeCleanup?.()
  if (typeof backCleanup === 'function') backCleanup()
  if (prefSaveTimer) savePreferences()
  globalThis.document?.removeEventListener('visibilitychange', onReturn)
  window.removeEventListener?.('focus', onReturn)
})
</script>

<template>
  <main ref="pageElement" class="mg-page" :style="{ '--mg-batch-height': batchHeight + 'px' }"
        :data-theme="theme" :data-app-host="isAppHost" :data-platform="platform">
    <header class="mg-header">
      <button v-if="isAppHost" type="button" class="mg-back" aria-label="返回" @click="backOrClose">←</button>
      <div>
        <span class="mg-eyebrow">EMBY MEDIA GAPS</span>
        <h1>MediaGaps <small>0.5.8</small></h1>
        <p>从已有收藏中直接看到缺口，点一下补缺，或交给 MoviePilot 搜索与订阅。</p>
      </div>
      <div class="mg-header-actions">
        <button type="button" :disabled="catalogRefreshing" @click="refreshCatalog()">{{ catalogRefreshing ? '正在更新…' : '刷新报告' }}</button>
        <button v-if="catalogFetched && !catalog?.report" type="button" :disabled="loading" class="mg-primary" @click="startScan('baseline')">首次扫描</button>
        <button v-else type="button" :disabled="loading || !catalogFetched" @click="startScan('target_refresh')">刷新缺口</button>
      </div>
    </header>

    <nav class="mg-tabs" aria-label="MediaGaps 导航">
      <button type="button" :class="{ 'is-active': tab === 'gaps' }" @click="switchTab('gaps')">媒体缺口</button>
      <button type="button" :class="{ 'is-active': tab === 'ignore' }" @click="switchTab('ignore')">已忽略</button>
      <button type="button" :class="{ 'is-active': tab === 'settings' }" @click="switchTab('settings')">扫描与设置</button>
    </nav>

    <p v-if="error" class="mg-error" role="alert">{{ error }}</p>
    <div v-if="toast" class="mg-toast" :class="'mg-toast-' + toast.type">{{ toast.message }}</div>

    <div v-if="catalogPreview || catalogError || coverageHint || catalogRefreshing" class="mg-read-status" role="status" aria-live="polite">
      <span v-if="catalogPreview">正在显示上次目录的前 {{ catalogItems.length }} 项预览，完整目录读取成功后才能选择和操作。</span>
      <span v-else-if="catalogRefreshing">{{ catalogFetched ? '正在后台更新目录，已有结果可继续浏览。' : '正在读取已有报告，首次扫描无需在这里等待完成。' }}</span>
      <span v-if="catalogError" class="mg-read-error">{{ catalogError }}</span>
      <span v-else-if="coverageHint">{{ coverageHint }}</span>
      <button v-if="catalogError" type="button" class="mg-small" :disabled="catalogRefreshing" @click="refreshCatalog()">重新读取</button>
    </div>

    <div v-if="activeScans.length && tab === 'gaps'" class="mg-read-status" role="status">
      <span v-for="task in activeScans" :key="task.id">
        {{ LABELS[task.state] || task.state }} · {{ taskPhase(task) }}
        <span v-if="taskProgress(task)"> · {{ taskProgress(task) }}</span>
      </span>
      <button type="button" class="mg-small" @click="switchTab('settings')">查看扫描任务</button>
    </div>

    <section v-if="tab === 'gaps'" class="mg-section">
      <StatsBar :summary="summary" :status-filter="statusFilter" :include-upcoming="includeUpcoming" @select-status="statusFilter = $event" />

      <FilterToolbar
        ref="filterToolbar"
        :narrow="narrow"
        :direct-choices="isAppHost || narrow"
        :preferences="preferences"
        :libraries="catalogLibraries"
        :counts="counts"
        :display-count="displayItems.length"
        :selected-count="selectedKeys.length"
        :catalog-preview="catalogPreview"
        :mutations-ready="mutationsReady"
        :active-filter-count="activeFilterCount"
        :range-error="rangeError"
        :observed-at="catalog?.report?.observed_at"
        @select-all="selectAllCurrent"
        @invert="invertCurrent"
        @clear-selection="clearSelection"
        @clear-filters="clearFilters"
        @recent-years="recentYears"
        @almost-complete="applyAlmostComplete"
        @export-gaps="exportGapsCsv"
      />

      <div v-if="!catalogFetched && !catalogItems.length" class="mg-empty mg-first-load">
        <h3>{{ catalogError ? '目录暂时不可用' : '正在打开媒体目录' }}</h3>
        <p>{{ catalogError ? '读取已停止，可点击上方重新读取。' : '先读取已有报告；全库扫描会在后台单独运行。' }}</p>
      </div>
      <div v-else-if="catalogFetched && !catalog?.report" class="mg-empty mg-first-load">
        <h3>建立你的第一份媒体报告</h3>
        <p>首次扫描只读取库存，进度会自动更新。你可以留在这里浏览陆续生成的结果。</p>
        <button type="button" class="mg-primary" :disabled="loading || scans.some(t => ['QUEUED', 'RUNNING'].includes(t.state))" @click="startScan('baseline')">开始首次扫描</button>
      </div>
      <p v-else-if="!displayItems.length" class="mg-empty">
        {{ incompleteRatings ? '已读取的评分中暂无匹配项。' : '当前筛选没有结果。可以切换状态或清空筛选。' }}
        <button type="button" class="mg-small" @click="clearFilters()">清空筛选</button>
      </p>

      <div v-else :class="viewMode === 'grid' ? 'mg-grid' : 'mg-list'">
        <CatalogCard
          v-for="(card, index) in renderedItems"
          :key="card.key"
          :card="card"
          :index="index"
          :selected="isSelected(card)"
          :busy="isBusy(card.key)"
          :mutations-ready="mutationsReady"
          :batch-busy="!!batchProgress"
          :view-mode="viewMode"
          :poster-config="posterConfig"
          @toggle-select="toggleSelect"
          @open-detail="openDetail"
          @open-season="openSeasonDetail"
          @quick-fill="quickCard"
          @native-subscribe="openNativeSubscribe"
          @mp-search="openMpSearch"
          @manage-sub="manageSubscription"
          @refresh-group="refreshCardGroup"
          @storage-sync="storageSyncCardGroup"
          @ignore="ignoreCard"
        />
      </div>
      <div v-if="displayItems.length > renderedItems.length" ref="loadMoreEl" class="mg-load-more">
        <button type="button" @click="renderLimit += 48">加载更多（剩余 {{ displayItems.length - renderedItems.length }}）</button>
      </div>
    </section>

    <button v-if="showBackTop && tab === 'gaps'" type="button" class="mg-back-top" @click="scrollToTop">↑ 顶部</button>

    <section v-if="operationResults.length && tab === 'gaps'" class="mg-panel mg-operation-results" aria-live="polite">
      <div class="mg-section-heading">
        <h3>本次操作结果</h3>
        <button type="button" class="mg-small" :disabled="!!batchProgress" @click="operationResults = []">收起结果</button>
      </div>
      <p>创建 {{ resultCounts.created }} · 已存在 {{ resultCounts.skipped }} · 需处理 {{ resultCounts.failed }}</p>
      <p v-if="operationResults.some(r => r.status === 'UNKNOWN')" class="mg-read-error">部分目标未收到明确回执，请先在 MP 订阅页核对；这些目标不会自动重发。</p>
      <button v-if="retryableTargets.length" type="button" :disabled="loading || !!batchProgress" class="mg-small" @click="retryFailedTargets()">
        重试失败 / 尚未提交的 {{ retryableTargets.length }} 项
      </button>
      <details :open="resultCounts.failed > 0">
        <summary>查看逐项结果</summary>
        <article v-for="(row, index) in operationResults.slice(0, resultLimit)" :key="index" class="mg-result-row">
          <b>{{ row.originalTarget?.title }}<span v-if="row.originalTarget?.season != null"> · 第 {{ row.originalTarget.season }} 季</span></b>
          <span :class="{ 'mg-read-error': !['CREATED', 'SKIPPED_EXISTING'].includes(row.status) }">{{ LABELS[row.status] || row.status }}</span>
          <small>{{ row.message }}</small>
        </article>
        <button v-if="operationResults.length > resultLimit" type="button" class="mg-small" @click="resultLimit += 50">显示更多结果</button>
      </details>
    </section>

    <IgnoreTab
      v-if="tab === 'ignore'"
      :rules="rules"
      :poster-config="posterConfig"
      :loading="loading"
      @restore="restoreRule"
      @batch-restore="batchRestore"
    />

    <SettingsTab
      v-if="tab === 'settings'"
      :catalog="catalog"
      :catalog-fetched="catalogFetched"
      :loading="loading"
      :scans="scans"
      :scan-poll-errors="scanPollErrors"
      :settings-draft="settingsDraft"
      :settings-revision="settingsRevision"
      :servers-info="serversInfo"
      :available-libraries="availableLibraries"
      :episode-group-overrides="episodeGroupOverrides"
      :validation="validation"
      :suspects="suspects"
      :cleanup-info="cleanupInfo"
      @refresh="guard(async () => { await loadScans(); await loadSettings(); void loadScopeOptions(); void loadEpisodeGroupOverrides() })"
      @start-scan="startScan"
      @scan-control="scanControl"
      @save-settings="saveSettings"
      @delete-episode-group-override="deleteEpisodeGroupOverride"
      @export-diagnostics="exportDiagnostics"
      @cleanup="cleanup"
      @load-advanced="loadAdvanced"
    />

    <div v-if="selectedCards.length && tab === 'gaps' && !catalogPreview" ref="batchBar" class="mg-batch-bar">
      <span>
        已选 {{ selectedCards.length }} 个项目（包含 {{ selectedFillTargets.length }} 个待订阅目标<template v-if="selectedConflictCards.length">，将自动跳过 {{ selectedConflictCards.length }} 项季号错位</template>）
      </span>
      <button type="button" class="mg-primary" :disabled="loading || !!batchProgress || !mutationsReady || (!selectedFillTargets.length && !selectedConflictCards.length)" @click="batchQuick('fill_gap')">
        一键批量补缺 ({{ selectedFillTargets.length }})
      </button>
      <button type="button" :disabled="loading || !!batchProgress || !mutationsReady || !selectedUpgradeTargets.length" @click="batchQuick('upgrade')">
        批量洗版 ({{ selectedUpgradeTargets.length }})
      </button>
      <button type="button" :disabled="loading || !!batchProgress || !mutationsReady" @click="batchIgnore()">批量忽略</button>
      <button type="button" :disabled="!!batchProgress" @click="clearSelection()">取消选择</button>
      <small class="mg-batch-note">剧集按所选季创建 MP 订阅；缺失集号用于说明缺口，不表示仅下载这些集。</small>
      <strong v-if="batchProgress">已处理 {{ batchProgress.done }} / {{ batchProgress.total }}</strong>
    </div>

    <DetailDialog
      :can-return-to-group="detail?.kind === 'tv' && !!parentTvGroupCard"
      @back="handleBack"
      :detail="detail"
      :detail-movies="detailMovies"
      :detail-rows="detailRows"
      :include-upcoming="includeUpcoming"
      :episode-groups-info="episodeGroupsInfo"
      :episode-groups-loading="episodeGroupsLoading"
      :episode-group-saving="episodeGroupSaving"
      :poster-config="posterConfig"
      :loading="loading"
      :mutations-ready="mutationsReady"
      :batch-busy="!!batchProgress"
      :busy-keys="busyKeys"
      @close="closeDetail"
      @quick-card="quickCard"
      @quick-movie="quickMovieTarget"
      @batch-movies="batchDetailMovies"
      @native-subscribe="openNativeSubscribe"
      @mp-search="openMpSearch"
      @mp-detail="openMpDetail"
      @manage-sub="manageSubscription"
      @refresh-group="refreshCardGroup"
      @storage-sync="storageSyncCardGroup"
      @storage-sync-unit="storageSyncUnit"
      @ignore-card="ignoreCard"
      @ignore-episode="ignoreEpisode"
      @open-season="openSeasonDetail"
      @load-versions="loadVersions"
      @load-episode-groups="loadEpisodeGroups"
      @select-episode-group="selectEpisodeGroup"
    />
  </main>
</template>

<style scoped>
.mg-page {
  --mg-bg: #f4f7f5; --mg-surface: #fff; --mg-raised: #f8fbfa; --mg-text: #17332b; --mg-muted: #536c62;
  --mg-border: #c9d8d2; --mg-accent: #176d58; --mg-accent-soft: #e4f2ec; --mg-primary: #247867;
  --mg-warning: #8a5600; --mg-warning-bg: #fff2cf; --mg-info: #1e5684; --mg-info-bg: #e4f0fb;
  --mg-error: #9c2f25; --mg-error-bg: #fff0ed;
  --mg-safe: var(--mp-safe-bottom, env(safe-area-inset-bottom, 0px));
  color-scheme: light; max-width: 1500px; margin: 0 auto; padding: 22px 24px max(140px, calc(32px + var(--mg-safe) + var(--mg-batch-height)));
  color: var(--mg-text); background: var(--mg-bg); border-radius: 14px;
}
.mg-page[data-theme=dark] {
  --mg-bg: #0e1725; --mg-surface: #162233; --mg-raised: #1c2b3e; --mg-text: #edf5f1; --mg-muted: #aec2b9;
  --mg-border: #344b50; --mg-accent: #85dfbc; --mg-accent-soft: #223d35; --mg-primary: #246e56;
  --mg-warning: #f2cb77; --mg-warning-bg: #3b3019; --mg-info: #8ec5f8; --mg-info-bg: #1c3148;
  --mg-error: #ffb7ad; --mg-error-bg: #3b2428;
  color-scheme: dark;
}
.mg-page h1, .mg-page h2, .mg-page h3, .mg-page strong, .mg-page b { color: var(--mg-text); }
.mg-page button:focus-visible { outline: 2px solid var(--mg-accent); outline-offset: 2px; }
.mg-page button { font: inherit; border: 1px solid var(--mg-border); background: var(--mg-surface); color: var(--mg-text); border-radius: 9px; padding: 8px 12px; cursor: pointer; }
.mg-page button:hover { border-color: var(--mg-accent); }
.mg-page button:disabled { opacity: .45; cursor: default; }
.mg-page .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: var(--mg-on-primary, #fff); font-weight: 700; }
.mg-page .mg-small { padding: 6px 9px; font-size: 12px; }
.mg-header { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; margin-bottom: 14px; }
.mg-header h1 { margin: 3px 0 6px; font-size: clamp(24px, 3vw, 34px); letter-spacing: -.03em; }
.mg-header h1 small { font-size: 12px; font-weight: 500; color: var(--mg-muted); letter-spacing: .08em; margin-left: 6px; }
.mg-header p { margin: 0; color: var(--mg-muted); max-width: 670px; line-height: 1.55; }
.mg-eyebrow { color: var(--mg-accent); font-size: 11px; font-weight: 800; letter-spacing: .16em; }
.mg-header-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-tabs { display: flex; gap: 4px; border-bottom: 1px solid var(--mg-border); margin: 14px 0 20px; }
.mg-tabs button { border: 0; border-radius: 0; border-bottom: 3px solid transparent; background: transparent; color: var(--mg-muted); padding: 11px 16px; font-weight: 700; }
.mg-tabs button.is-active { color: var(--mg-accent); border-bottom-color: var(--mg-accent); }
.mg-read-status { display: flex; align-items: center; flex-wrap: wrap; gap: 8px 14px; padding: 10px 12px; margin: 0 0 14px; background: var(--mg-accent-soft); border: 1px solid var(--mg-border); border-radius: 10px; color: var(--mg-text); font-size: 13px; }
.mg-read-error { color: var(--mg-error); }
.mg-panel { border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface); padding: 15px; margin-bottom: 16px; box-shadow: 0 8px 26px #1b4c3d0b; }
.mg-panel h3 { margin: 0 0 10px; font-size: 15px; }
.mg-section-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
.mg-section-heading h3 { margin: 0; }
.mg-first-load { border: 1px dashed var(--mg-border); padding: 24px; border-radius: 12px; background: var(--mg-surface); }
.mg-first-load h3 { margin: 0 0 8px; font-size: 18px; }
.mg-first-load p { margin: 0 0 12px; }
.mg-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 14px; align-items: stretch; }
.mg-list { display: flex; flex-direction: column; gap: 8px; }
.mg-result-row { display: grid; grid-template-columns: minmax(140px, 1fr) auto; gap: 5px 14px; padding: 9px 0; border-top: 1px solid var(--mg-border); font-size: 13px; }
.mg-result-row small { grid-column: 1 / -1; color: var(--mg-muted); overflow-wrap: anywhere; }
.mg-operation-results summary { cursor: pointer; padding: 10px 0; }
.mg-batch-bar {
  position: fixed; z-index: 30; left: 50%; bottom: calc(18px + var(--mg-safe)); transform: translateX(-50%);
  width: min(940px, calc(100vw - 28px)); box-sizing: border-box; display: flex; gap: 8px; align-items: center; flex-wrap: wrap;
  padding: 10px 12px; border: 1px solid var(--mg-border); border-radius: 14px;
  background: var(--mg-surface); box-shadow: 0 12px 40px #183f3226; backdrop-filter: blur(8px); font-size: 13px;
}
.mg-batch-bar span { margin-right: auto; color: var(--mg-muted); }
.mg-batch-note { flex-basis: 100%; color: var(--mg-muted); font-size: 12px; line-height: 1.5; }
.mg-empty { color: var(--mg-muted); padding: 18px 4px; }
.mg-load-more { display: flex; justify-content: center; padding: 16px 0 4px; }
.mg-back-top {
  position: fixed; right: 20px; bottom: calc(24px + var(--mg-safe) + var(--mg-batch-height)); z-index: 25;
  box-shadow: 0 8px 24px #183f3226; border-radius: 999px !important; padding: 8px 14px !important;
}
.mg-error { color: var(--mg-error); background: var(--mg-error-bg); border: 1px solid var(--mg-border); border-radius: 9px; padding: 9px 12px; }
.mg-toast { position: fixed; z-index: 50; top: 18px; left: 50%; transform: translateX(-50%); border-radius: 10px; padding: 10px 16px; color: #fff; background: #1e6e5a; box-shadow: 0 10px 30px #0003; font-size: 13px; }
.mg-toast-warning { background: #8b5d0a; }
.mg-toast-error { background: #9c2f25; }
.mg-toast-info { background: #345a78; }

.mg-page[data-app-host=true] { padding: 10px 12px calc(68px + var(--mg-safe) + var(--mg-batch-height)); }
.mg-page[data-app-host=true] .mg-header { align-items: center; gap: 8px; margin: 0; }
.mg-page[data-app-host=true] .mg-eyebrow, .mg-page[data-app-host=true] .mg-header p { display: none; }
.mg-page[data-app-host=true] h1 { font-size: 20px; margin: 0; }
.mg-page .mg-back { padding: 0; width: 40px; height: 40px; font-size: 22px; }
.mg-header-actions { margin-left: auto; }

@media (max-width: 760px) {
  .mg-page, .mg-page[data-app-host=true] { padding: 2px 10px calc(68px + var(--mg-safe) + var(--mg-batch-height)); }
  .mg-page .mg-header, .mg-page[data-app-host=true] .mg-header { align-items: center; gap: 4px; margin: 0; flex-wrap: wrap; }
  .mg-header p, .mg-eyebrow, .mg-header h1 small { display: none; }
  .mg-header h1, .mg-page[data-app-host=true] h1 { font-size: 17px; margin: 0; }
  .mg-header-actions { gap: 4px; }
  .mg-page .mg-back { height: 38px; width: 38px; }
  .mg-header-actions button { font-size: 12px; padding: 6px; min-height: 36px; }
  .mg-tabs { margin: 0 0 4px; gap: 0; }
  .mg-tabs button { flex: 1; min-height: 36px; font-size: 13px; padding: 6px 2px; }
  .mg-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; }
  .mg-tabs button:not(.is-active):hover { border-bottom-color: transparent; }
  .mg-batch-bar { bottom: calc(8px + var(--mg-safe)); padding: 8px; gap: 6px; max-height: 45vh; overflow: auto; }
  .mg-batch-bar span { flex-basis: 100%; }
  .mg-batch-bar button { flex: 1 0 42%; padding: 7px 3px; min-height: 36px; }
  .mg-batch-note { font-size: 11px; }
  .mg-toast { width: max-content; max-width: 85vw; overflow-wrap: anywhere; }
}
@media (max-width: 309px) {
  .mg-grid { grid-template-columns: 1fr; }
}
.mg-page[data-app-host=true] {
  --mg-bg: transparent;
  --mg-surface: var(--mp-surface-glass, var(--mg-fallback, #fff));
  --mg-raised: var(--mp-surface-elevated, var(--mg-fallback, #f8fbfa));
  --mg-border: var(--mp-surface-border, #82918b55);
  --mg-text: var(--mp-text-primary, var(--mg-fallback-text, #17332b));
  --mg-muted: var(--mp-text-secondary, var(--mg-fallback-muted, #536c62));
  --mg-accent: var(--mp-accent, var(--mg-fallback-accent, #176d58));
  --mg-primary: var(--mp-accent, #247867);
  --mg-on-primary: var(--mp-on-accent, #fff);
  --mg-accent-soft: color-mix(in srgb, var(--mg-accent) 14%, var(--mg-raised));
  background: transparent;
}
.mg-page[data-app-host=true][data-theme=dark] {
  --mg-fallback: #162233; --mg-fallback-text: #edf5f1;
  --mg-fallback-muted: #aec2b9; --mg-fallback-accent: #85dfbc;
}
</style>
