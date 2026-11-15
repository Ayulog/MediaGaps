<script setup lang="ts">
import { ref, computed, watch, onMounted, onUnmounted, nextTick, inject } from 'vue'
import { client } from './api'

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

const request = (method: string, path: string, body?: unknown, key?: string) =>
  client(props.api, props.pluginId)(method, path, body, key)

const tab = ref<'gaps' | 'ignore' | 'settings'>('gaps')
const loading = ref(false)
const error = ref('')
const toast = ref<{ message: string; type: 'success' | 'info' | 'warning' | 'error' } | null>(null)
let toastTimer: ReturnType<typeof setTimeout> | null = null

const catalog = ref<any>(null)
const catalogItems = ref<AnyItem[]>([])
const searchQuery = ref('')
const statusFilter = ref('actionable')
const typeFilter = ref('all')
const groupTvSeasons = ref(true)
const sortBy = ref('missing_desc')
const viewMode = ref<'grid' | 'list'>('grid')
const renderLimit = ref(120)
const selectedKeys = ref<string[]>([])
const lastSelectIndex = ref<number | null>(null)

const detail = ref<any>(null)
const detailRows = ref<AnyItem[]>([])
const detailMovieSelection = ref<string[]>([])
const detailDialog = ref<HTMLDialogElement | null>(null)

const settings = ref<any>(null)
const settingsDraft = ref<any>(null)
const settingsRevision = ref('')
const scans = ref<any[]>([])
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
  CREATED_OK: '已创建',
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
  if (!silent) loading.value = true
  error.value = ''
  try { await fn() } catch (e: any) {
    error.value = errorText(e)
    showToast(error.value, 'error')
  } finally {
    if (!silent) loading.value = false
  }
}

async function refreshCatalog(silent = false) {
  if (!silent) loading.value = true
  try {
    const result = await request('get', 'reports/catalog')
    catalog.value = result
    catalogItems.value = result?.items || []
    const valid = new Set(displayItems.value.map(item => item.key))
    selectedKeys.value = selectedKeys.value.filter(key => valid.has(key))
  } finally {
    if (!silent) loading.value = false
  }
}

function matchesSearch(item: AnyItem) {
  const q = searchQuery.value.trim().toLowerCase()
  if (!q) return true
  const values = [item.title, item.media_id, item.year, item.season]
  for (const movie of item.movies || []) values.push(movie.title, movie.media_id, movie.year)
  for (const season of item.seasons || []) values.push(season.title, season.year)
  return values.some(value => value !== null && value !== undefined && String(value).toLowerCase().includes(q))
}

function statusCounts(items: AnyItem[]) {
  return {
    actionable: items.filter(item => (item.actionable_targets || []).length > 0).length,
    all_gaps: items.filter(item => (item.summary?.missing || 0) + (item.summary?.unverified || 0) > 0).length,
    covered: items.filter(item => item.covered || (item.subscription_ids || []).length > 0).length,
    unverified: items.filter(item => (item.summary?.unverified || 0) > 0).length,
    owned: items.filter(item => (item.summary?.expected || 0) > 0 && item.summary?.owned === item.summary?.expected).length,
    all: items.length,
  }
}

function matchesStatus(item: AnyItem, status: string) {
  switch (status) {
    case 'actionable': return (item.actionable_targets || []).length > 0
    case 'all_gaps': return (item.summary?.missing || 0) + (item.summary?.unverified || 0) > 0
    case 'covered': return Boolean(item.covered || (item.subscription_ids || []).length)
    case 'unverified': return (item.summary?.unverified || 0) > 0
    case 'owned': return (item.summary?.expected || 0) > 0 && item.summary?.owned === item.summary?.expected
    default: return true
  }
}

const visibleBaseItems = computed(() =>
  catalogItems.value.filter(item => !item.ignored && !item.historical)
)
const searchedTypeItems = computed(() =>
  visibleBaseItems.value
    .filter(matchesSearch)
    .filter(item => typeFilter.value === 'all' || item.media_type === typeFilter.value)
)
const counts = computed<Record<string, number>>(() => statusCounts(searchedTypeItems.value))
const filteredItems = computed(() =>
  searchedTypeItems.value.filter(item => matchesStatus(item, statusFilter.value))
)

function completionOf(item: AnyItem) {
  const value = item.summary?.completion
  return typeof value === 'number' ? value : -1
}

function missingCount(item: AnyItem) {
  return (item.summary?.missing || 0) + (item.summary?.unverified || 0)
}

function aggregate(item: AnyItem): AnyItem {
  const seasons = item.seasons || []
  const result: AnyItem = { ...item, seasons, isTvGroup: true }
  const sum: Record<string, any> = { expected: 0, owned: 0, missing: 0, unverified: 0, actionable: 0, covered: 0, future: 0, unknown_date: 0, completion: null }
  let completed = 0
  let expected = 0
  const targets: any[] = []
  const subscriptionIds = new Set<number>()
  for (const season of seasons) {
    for (const key of Object.keys(sum)) {
      if (key === 'completion') continue
      sum[key] += season.summary?.[key] || 0
    }
    if (season.summary?.completion != null) { completed += season.summary.completion * (season.summary.expected || 0); expected += season.summary.expected || 0 }
    targets.push(...(season.actionable_targets || []))
    for (const id of season.subscription_ids || []) subscriptionIds.add(id)
  }
  sum.completion = expected ? completed / expected : null
  result.summary = sum
  result.actionable_targets = uniqueTargets(targets)
  result.subscription_ids = Array.from(subscriptionIds)
  result.missing_episodes = seasons.flatMap((season: AnyItem) => season.missing_episodes || [])
  result.unverified_episodes = seasons.flatMap((season: AnyItem) => season.unverified_episodes || [])
  result.covered = result.actionable_targets.length === 0 && seasons.some((season: any) => season.covered || (season.subscription_ids || []).length > 0)
  return result
}

const displayItems = computed<AnyItem[]>(() => {
  const base = filteredItems.value
  let result: AnyItem[]
  if (!groupTvSeasons.value) {
    result = [...base]
  } else {
    const out: AnyItem[] = []
    const tvGroups = new Map<string, AnyItem[]>()
    for (const item of base) {
      if (item.media_type !== 'tv') { out.push(item); continue }
      const key = `tvgroup:${item.media_source}:${item.media_id}`
      const list = tvGroups.get(key) || []
      list.push(item)
      tvGroups.set(key, list)
    }
    for (const seasons of tvGroups.values()) {
      if (seasons.length === 1) { out.push(seasons[0]); continue }
      out.push(aggregate({ ...seasons[0], key: `tvgroup:${seasons[0].media_source}:${seasons[0].media_id}`, isTvGroup: true, seasons }))
    }
    result = out
  }
  return result.sort((a, b) => {
    if (sortBy.value === 'missing_desc') return missingCount(b) - missingCount(a)
    if (sortBy.value === 'completion_asc') return completionOf(a) - completionOf(b)
    if (sortBy.value === 'year_desc') return (Number(b.year) || 0) - (Number(a.year) || 0)
    return String(a.title || '').localeCompare(String(b.title || ''), 'zh-CN')
  })
})

const selectedCards = computed(() => displayItems.value.filter(item => selectedKeys.value.includes(item.key)))
const renderedItems = computed(() => displayItems.value.slice(0, renderLimit.value))

watch([searchQuery, statusFilter, typeFilter, sortBy, groupTvSeasons, viewMode], () => {
  renderLimit.value = 120
  lastSelectIndex.value = null
})

function toggleSelected(key: string, value?: boolean) {
  const has = selectedKeys.value.includes(key)
  const next = value === undefined ? !has : value
  if (next && !has) selectedKeys.value = [...selectedKeys.value, key]
  if (!next && has) selectedKeys.value = selectedKeys.value.filter(item => item !== key)
}

function isSelected(item: AnyItem) { return selectedKeys.value.includes(item.key) }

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

function posterUrl(value: any) {
  return typeof value === 'string' && value.startsWith('/') ? `https://image.tmdb.org/t/p/w342${value}` : undefined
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
    const parts = (item.seasons || []).map((season: AnyItem) => {
      const bits = []
      if (season.summary?.missing) bits.push(`缺${season.summary.missing}`)
      if (season.summary?.unverified) bits.push(`待核实${season.summary.unverified}`)
      return `S${String(season.season ?? 0).padStart(2, '0')} ${bits.join('/')}`
    })
    return `${item.seasons?.length || 0} 季有缺口：${parts.join(' · ')}`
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
  const missing = (item.movies || []).filter((movie: any) => movie.inventory_state !== 'owned' && !movie.ignored)
  if (!missing.length) return `已拥有 ${item.summary?.owned || 0} / 应有 ${item.summary?.expected || 0}`
  const names = missing.slice(0, 3).map((movie: any) => `《${movie.title}》${movie.year ? `(${movie.year})` : ''}`)
  return `缺：${names.join('、')}${missing.length > 3 ? ` 等 ${missing.length} 部` : ''}`
}

function seasonTags(item: AnyItem) {
  if (!item.isTvGroup) return []
  return (item.seasons || []).map((season: AnyItem) => ({
    key: season.key,
    label: `S${String(season.season ?? 0).padStart(2, '0')}`,
    missing: season.summary?.missing || 0,
    unverified: season.summary?.unverified || 0,
  }))
}

function targetFromItem(item: AnyItem, season?: number | null) {
  return {
    key: item.key,
    media_source: item.media_source || 'themoviedb',
    media_type: item.media_type || 'movie',
    media_id: String(item.media_id),
    title: item.title || '',
    year: item.year ?? null,
    season: item.media_type === 'tv' ? (season ?? item.season ?? null) : null,
  }
}

function targetFromMovie(movie: AnyItem) {
  return {
    key: movie.key,
    media_source: movie.media_source || 'themoviedb',
    media_type: 'movie',
    media_id: String(movie.media_id),
    title: movie.title || '',
    year: movie.year ?? null,
    season: null,
  }
}

function uniqueTargets(targets: any[]) {
  const seen = new Set<string>()
  const out: any[] = []
  for (const target of targets || []) {
    if (!target?.media_id) continue
    const key = `${target.media_source || 'themoviedb'}:${target.media_type}:${target.media_id}:${target.season ?? ''}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push(target)
  }
  return out
}

function collectTargets(cards: AnyItem[], upgrade = false) {
  const out: any[] = []
  for (const card of cards) {
    if (card.isTvGroup) {
      for (const season of card.seasons || []) {
        if (!upgrade && (season.actionable_targets || []).length) out.push(...season.actionable_targets)
        else out.push(targetFromItem(season, season.season ?? null))
      }
      continue
    }
    if (card.media_type === 'tv') {
      if (!upgrade && (card.actionable_targets || []).length) out.push(...card.actionable_targets)
      else out.push(targetFromItem(card, card.season ?? null))
      continue
    }
    if (!upgrade && (card.actionable_targets || []).length) {
      out.push(...card.actionable_targets)
    } else {
      const movies = card.movies || []
      const selected = upgrade ? movies : movies.filter((movie: any) => movie.inventory_state !== 'owned' && !movie.ignored)
      out.push(...selected.map(targetFromMovie))
    }
  }
  return uniqueTargets(out)
}

function ignoreItemsForCards(cards: AnyItem[]) {
  const items: any[] = []
  for (const card of cards) {
    if (card.isTvGroup) {
      for (const season of card.seasons || []) items.push({ kind: 'season', target: season.key, reason: '批量忽略' })
    } else if (card.media_type === 'tv') {
      items.push({ kind: 'season', target: card.key, reason: '忽略本季' })
    } else {
      items.push({ kind: 'collection', target: card.key, reason: '忽略本合集' })
    }
  }
  return items
}

async function quickSubscribeTargets(targets: any[], intent: 'fill_gap' | 'upgrade' = 'fill_gap') {
  const unique = uniqueTargets(targets)
  if (!unique.length) { showToast('没有可订阅的目标', 'info'); return null }
  const result = await request('post', 'quick-subscribe', { intent, targets: unique })
  const created = result?.created || 0
  const skipped = result?.skipped || 0
  const failed = result?.failed || 0
  const message = `补缺完成：创建 ${created}，已存在 ${skipped}${failed ? `，失败 ${failed}` : ''}`
  showToast(message, failed ? 'warning' : 'success')
  await refreshCatalog(true)
  return result
}

async function quickCard(card: AnyItem, intent: 'fill_gap' | 'upgrade' = 'fill_gap') {
  await guard(async () => { await quickSubscribeTargets(collectTargets([card], intent === 'upgrade'), intent) })
}

async function batchQuick(intent: 'fill_gap' | 'upgrade') {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => {
    const result = await quickSubscribeTargets(collectTargets(cards, intent === 'upgrade'), intent)
    if (result) clearSelection()
  })
}

async function batchIgnore() {
  const cards = selectedCards.value
  if (!cards.length) return
  await guard(async () => {
    const result = await request('post', 'ignore-rules/batch', { items: ignoreItemsForCards(cards) })
    showToast(`已忽略 ${result?.added || 0} 项`, 'success')
    clearSelection()
    await refreshCatalog(true)
  })
}

async function ignoreCard(card: AnyItem) {
  await guard(async () => {
    const result = await request('post', 'ignore-rules/batch', { items: ignoreItemsForCards([card]) })
    showToast(`已忽略 ${result?.added || 0} 项`, 'success')
    await refreshCatalog(true)
  })
}

function firstSeason(card: AnyItem) {
  return card.isTvGroup ? (card.seasons?.[0] || card) : card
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
  const media = nativeMedia(card)
  if (nativeSubscribeFn) {
    try {
      const result = await nativeSubscribeFn(media)
      if (result?.success) { showToast('已打开 MoviePilot 原生订阅', 'success'); return }
    } catch {}
  }
  await guard(async () => { await quickSubscribeTargets(collectTargets([card]), 'fill_gap') })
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
  const subscriptionId = (card.subscription_ids || [])[0]
  if (!subscriptionId) { showToast('没有找到对应订阅', 'info'); return }
  if (!subscriptionManagerFn) { showToast('宿主未提供订阅管理能力', 'warning'); return }
  try {
    const result = await subscriptionManagerFn({ action, subscriptionId: Number(subscriptionId), onChanged: () => refreshCatalog(true) })
    if (result?.success) showToast(action === 'search' ? '已触发订阅搜索' : '已打开订阅管理', 'success')
    else showToast(result?.message || '订阅操作未完成', 'warning')
    await refreshCatalog(true)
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
  const filtered = upgrade ? selected : selected.filter((movie: any) => movie.inventory_state !== 'owned' && !movie.ignored)
  return filtered.map(targetFromMovie)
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
  return task?.phase || task?.state || ''
}

async function loadScans() {
  const result = await request('get', 'scans')
  scans.value = Array.isArray(result) ? result : []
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
    await refreshCatalog(true)
  })
}

async function startScan(kind: string) {
  await guard(async () => {
    await request('post', 'scans', { kind })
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
  if (!confirm('只删除当前和上一份成功报告之外的旧报告代与可再生数据，保留用户规则、待办、订阅记录和活动任务。继续？')) return
  await guard(async () => {
    cleanupInfo.value = await request('post', 'cache/cleanup', { keep_generations: 2 })
    showToast('清理完成', 'success')
    await refreshCatalog(true)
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
    await refreshCatalog(true)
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
    await refreshCatalog(true)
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

function onUnmountedCleanup() { if (toastTimer) clearTimeout(toastTimer) }

onMounted(() => { guard(refreshCatalog) })
onUnmounted(onUnmountedCleanup)
</script>

<template>
  <main class="mg-page">
    <header class="mg-header">
      <div>
        <span class="mg-eyebrow">EMBY MEDIA GAPS</span>
        <h1>MediaGaps <small>0.4.0</small></h1>
        <p>从已有收藏中直接看到缺口，点一下补缺，或交给 MoviePilot 搜索与订阅。</p>
      </div>
      <div class="mg-header-actions">
        <button :disabled="loading" @click="refreshCatalog()">刷新报告</button>
        <button :disabled="loading" @click="startScan('target_refresh')">刷新缺口</button>
      </div>
    </header>

    <nav class="mg-tabs" aria-label="MediaGaps 导航">
      <button :class="{'is-active': tab==='gaps'}" @click="switchTab('gaps')">媒体缺口</button>
      <button :class="{'is-active': tab==='ignore'}" @click="switchTab('ignore')">已忽略</button>
      <button :class="{'is-active': tab==='settings'}" @click="switchTab('settings')">扫描与设置</button>
    </nav>

    <p v-if="error" class="mg-error" role="alert">{{ error }}</p>
    <div v-if="toast" class="mg-toast" :class="'mg-toast-'+toast.type">{{ toast.message }}</div>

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
            <option value="all">全部类型</option>
            <option value="movie">电影合集</option>
            <option value="tv">电视剧</option>
          </select>
          <label class="mg-inline-check"><input v-model="groupTvSeasons" type="checkbox"> 同剧多季合并</label>
          <select v-model="sortBy" aria-label="排序">
            <option value="missing_desc">缺失最多</option>
            <option value="completion_asc">完整率最低</option>
            <option value="year_desc">年份最新</option>
            <option value="title_asc">标题排序</option>
          </select>
          <div class="mg-view-toggle" role="group" aria-label="视图">
            <button :class="{'is-active':viewMode==='grid'}" @click="viewMode='grid'">▦ 海报</button>
            <button :class="{'is-active':viewMode==='list'}" @click="viewMode='list'">☷ 列表</button>
          </div>
        </div>

        <div class="mg-pills" role="group" aria-label="状态筛选">
          <button v-for="status in statusOrder" :key="status" :class="{'is-active':statusFilter===status}" @click="statusFilter=status">
            {{ statusLabels[status] }} <b>{{ counts[status] || 0 }}</b>
          </button>
        </div>

        <div class="mg-select-tools">
          <span>显示 {{ displayItems.length }} 项</span>
          <button @click="selectAllCurrent()">全选当前结果 ({{ displayItems.length }})</button>
          <button @click="invertCurrent()">反选</button>
          <button v-if="selectedKeys.length" @click="clearSelection()">清空选择</button>
          <span class="mg-spacer"></span>
          <small>报告 {{ catalog?.report?.observed_at ? new Date(catalog.report.observed_at).toLocaleString() : '尚未生成' }}</small>
        </div>
      </div>

      <p v-if="loading" class="mg-empty">正在读取缺口目录…</p>
      <p v-else-if="!catalogItems.length" class="mg-empty">还没有可用报告。到「扫描与设置」开始一次扫描。</p>
      <p v-else-if="!displayItems.length" class="mg-empty">当前筛选没有结果。可以切换状态胶囊或清空搜索。</p>

      <div v-else :class="viewMode==='grid' ? 'mg-grid' : 'mg-list'">
        <article v-for="(card,index) in renderedItems" :key="card.key" class="mg-card" :class="{'is-selected': isSelected(card)}">
          <label class="mg-check" @click.stop>
            <input type="checkbox" :checked="isSelected(card)" :aria-label="`选择 ${card.title}`" @click.stop="toggleSelect(card,index,$event)">
          </label>
          <div class="mg-card-body" role="button" tabindex="0" @click="openDetail(card)" @keydown.enter="openDetail(card)">
            <div class="mg-poster" :class="{'mg-poster-empty': !posterUrl(card.poster)}">
              <img v-if="posterUrl(card.poster)" :src="posterUrl(card.poster)" alt="" loading="lazy" @error="($event.target as HTMLImageElement).style.display='none'">
              <span>{{ card.media_type === 'movie' ? '系列' : '剧集' }}</span>
            </div>
            <div class="mg-card-content">
              <div class="mg-card-heading">
                <h3>{{ card.title || card.key }}</h3>
                <span v-if="card.media_type==='tv' && card.season!==null && !card.isTvGroup" class="mg-season">{{ seasonLabel(card) }}</span>
                <span v-if="card.covered || (card.subscription_ids || []).length" class="mg-badge mg-badge-green">已订阅</span>
                <span v-if="card.summary?.unverified" class="mg-badge mg-badge-amber">含待核实</span>
              </div>
              <p class="mg-meta">
                <span v-if="card.year">{{ card.year }}</span>
                <span>拥有 {{ card.summary?.owned || 0 }} / 应有 {{ card.summary?.expected || 0 }}</span>
                <span v-if="card.summary?.missing">缺 {{ card.summary.missing }}</span>
              </p>
              <p class="mg-missing">{{ missingText(card) }}</p>

              <div v-if="card.isTvGroup" class="mg-season-tags">
                <button v-for="season in seasonTags(card)" :key="season.key" class="mg-season-tag" @click.stop="openSeasonDetail(card.seasons.find((item:any)=>item.key===season.key) || card)">
                  {{ season.label }} <span v-if="season.missing">缺{{ season.missing }}</span>
                  <span v-if="season.unverified" class="mg-amber">待{{ season.unverified }}</span>
                </button>
              </div>

              <div class="mg-card-actions">
                <button v-if="(card.actionable_targets || []).length" class="mg-primary mg-small" @click.stop="quickCard(card)">一键补缺</button>
                <button class="mg-small" @click.stop="openNativeSubscribe(card)">MP 订阅</button>
                <button class="mg-small" @click.stop="openMpSearch(card)">MP 搜索</button>
                <button v-if="(card.subscription_ids || []).length" class="mg-small" @click.stop="manageSubscription(card,'edit')">管理订阅</button>
                <button v-if="(card.subscription_ids || []).length" class="mg-small" @click.stop="manageSubscription(card,'search')">立即搜索</button>
                <button class="mg-small" @click.stop="openDetail(card)">详情</button>
                <button class="mg-small mg-muted" @click.stop="ignoreCard(card)">忽略</button>
              </div>
            </div>
          </div>
        </article>
      </div>
      <div v-if="displayItems.length > renderedItems.length" class="mg-load-more">
        <button @click="renderLimit += 120">加载更多（剩余 {{ displayItems.length - renderedItems.length }}）</button>
      </div>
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
          <button @click="startScan('target_refresh')">刷新缺口报告</button>
          <button @click="startScan('reconcile')">全库复查</button>
          <button @click="startScan('poll')">立即轮询</button>
        </div>
        <p v-if="!scans.length" class="mg-empty">没有扫描记录。</p>
        <article v-for="task in scans" :key="task.id" class="mg-task">
          <div><b>{{ task.state }}</b> · {{ taskPhase(task) }} <span v-if="task.kind==='target_refresh'">· {{ task.pass_number ? '第'+task.pass_number+'遍' : '' }}</span><p>{{ task.kind }} · {{ task.updated_at || task.created_at }}</p></div>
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

    <div v-if="selectedCards.length" class="mg-batch-bar">
      <span>已选 {{ selectedCards.length }} 个项目（包含 {{ collectTargets(selectedCards).length }} 个待订阅目标）</span>
      <button class="mg-primary" :disabled="loading || !collectTargets(selectedCards).length" @click="batchQuick('fill_gap')">一键批量补缺 ({{ collectTargets(selectedCards).length }})</button>
      <button :disabled="loading" @click="batchQuick('upgrade')">一键批量洗版</button>
      <button :disabled="loading" @click="batchIgnore()">批量忽略</button>
      <button @click="clearSelection()">取消选择</button>
    </div>

    <dialog ref="detailDialog" class="mg-dialog" @cancel.prevent="closeDetail" aria-label="媒体缺口详情">
      <template v-if="detail">
        <div class="mg-dialog-head"><h2>{{ detail.card.title || detail.card.key }}</h2><button @click="closeDetail">关闭</button></div>

        <template v-if="detail.kind==='movie'">
          <p class="mg-muted">选择电影后可以直接订阅，或交给 MoviePilot 原生搜索/详情。</p>
          <div class="mg-detail-movies">
            <article v-for="movie in detail.card.movies || []" :key="movie.key" class="mg-detail-movie">
              <label class="mg-check"><input type="checkbox" :checked="detailMovieSelection.includes(movie.key)" @change="toggleDetailMovie(movie.key)"></label>
              <img v-if="posterUrl(movie.poster)" :src="posterUrl(movie.poster)" alt="" loading="lazy">
              <div class="mg-detail-movie-main"><b>{{ movie.title }}</b><span v-if="movie.year"> · {{ movie.year }}</span><p>{{ labels[movie.inventory_state] || movie.inventory_state }}<span v-if="movie.covered || (movie.subscription_ids || []).length"> · 已订阅</span></p></div>
              <div class="mg-card-actions">
                <button v-if="movie.inventory_state!=='owned'" class="mg-small mg-primary" @click.stop="guard(async()=>{await quickSubscribeTargets([targetFromMovie(movie)],'fill_gap')})">一键订阅</button>
                <button class="mg-small" @click.stop="openNativeSubscribe({ ...detail.card, ...movie, movies: [] })">MP 订阅</button>
                <button class="mg-small" @click.stop="openMpSearch({ ...detail.card, ...movie, movies: [] })">MP 搜索</button>
                <button class="mg-small" @click.stop="openMpDetail({ ...detail.card, ...movie, movies: [] })">MP 详情</button>
                <button class="mg-small mg-muted" @click.stop="guard(async()=>{await request('post','ignore-rules/batch',{items:[{kind:'unit',target:movie.key,reason:'详情忽略'}]});await refreshCatalog(true)})">忽略</button>
              </div>
            </article>
          </div>
          <div class="mg-dialog-actions"><button @click="detailMovieSelection = (detail.card.movies || []).map((movie:any)=>movie.key)">全选电影</button><button class="mg-primary" :disabled="loading || !detailMovieSelection.length" @click="detailBatchSubscribe(false)">批量补缺选中项</button><button :disabled="loading || !detailMovieSelection.length" @click="detailBatchSubscribe(true)">批量洗版选中项</button></div>
        </template>

        <template v-else-if="detail.kind==='tvgroup'">
          <p class="mg-muted">同一部剧的多个季，点季标签或下方按钮单独处理；一键补缺会提交所有待补季。</p>
          <div class="mg-dialog-actions"><button class="mg-primary" :disabled="loading" @click="quickCard(detail.card)">一键补缺本剧所有待补季</button><button @click="openNativeSubscribe(detail.card)">MP 订阅</button><button @click="openMpSearch(detail.card)">MP 搜索</button></div>
          <div class="mg-season-list">
            <button v-for="season in detail.card.seasons || []" :key="season.key" class="mg-season-row" @click="openSeasonDetail(season)">
              <b>第 {{ season.season }} 季</b><span>{{ missingText(season) }}</span><span>{{ season.summary?.owned || 0 }} / {{ season.summary?.expected || 0 }}</span>
            </button>
          </div>
        </template>

        <template v-else>
          <p class="mg-muted">{{ seasonLabel(detail.card) }} · 拥有 {{ detail.card.summary?.owned || 0 }} / 应有 {{ detail.card.summary?.expected || 0 }} · {{ missingText(detail.card) }}</p>
          <div class="mg-dialog-actions">
            <button class="mg-primary" :disabled="loading" @click="quickCard(detail.card)">一键订阅本季</button>
            <button :disabled="loading" @click="quickCard(detail.card,'upgrade')">本季洗版</button>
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
.mg-page { max-width: 1320px; margin: 0 auto; padding: 24px 24px 120px; color: #17332b; }
.mg-header { display: flex; justify-content: space-between; gap: 20px; align-items: flex-start; margin-bottom: 14px; }
.mg-header h1 { margin: 3px 0 6px; font-size: clamp(24px, 3vw, 34px); letter-spacing: -.03em; }
.mg-header h1 small { font-size: 12px; font-weight: 500; color: #687b73; letter-spacing: .08em; margin-left: 6px; }
.mg-header p { margin: 0; color: #5d7269; max-width: 670px; line-height: 1.55; }
.mg-eyebrow { color: #247867; font-size: 11px; font-weight: 800; letter-spacing: .16em; }
.mg-header-actions, .mg-toolbar, .mg-dialog-actions, .mg-card-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-page button, .mg-page select, .mg-page input { font: inherit; }
.mg-page button { border: 1px solid #c9d8d2; background: #fff; color: #17332b; border-radius: 9px; padding: 8px 12px; cursor: pointer; }
.mg-page button:hover { border-color: #247867; }
.mg-page button:disabled { opacity: .45; cursor: default; }
.mg-page .mg-primary { border-color: #247867; background: #247867; color: #fff; font-weight: 700; }
.mg-page .mg-small { padding: 6px 9px; font-size: 12px; }
.mg-page .mg-muted { color: #6d7f78; }
.mg-page .mg-spacer { flex: 1; }
.mg-tabs { display: flex; gap: 4px; border-bottom: 1px solid #dbe6e1; margin: 14px 0 20px; }
.mg-tabs button { border: 0; border-radius: 0; border-bottom: 3px solid transparent; background: transparent; color: #657a71; padding: 11px 16px; font-weight: 700; }
.mg-tabs button.is-active { color: #1d6f5d; border-bottom-color: #247867; }
.mg-stats { display: grid; grid-template-columns: repeat(6, minmax(100px, 1fr)); gap: 10px; margin-bottom: 16px; }
.mg-stats article { border: 1px solid #dbe6e1; border-radius: 12px; padding: 12px 14px; background: linear-gradient(145deg, #fff, #f4faf7); }
.mg-stats span { display: block; color: #6b7f77; font-size: 12px; }
.mg-stats strong { display: block; margin-top: 3px; font-size: 23px; }
.mg-panel { border: 1px solid #dbe6e1; border-radius: 14px; background: #fff; padding: 15px; margin-bottom: 16px; box-shadow: 0 8px 26px #1b4c3d0b; }
.mg-panel h3 { margin: 0 0 10px; font-size: 15px; }
.mg-search-row { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }
.mg-search { position: relative; flex: 1 1 280px; min-width: 220px; }
.mg-search input { width: 100%; box-sizing: border-box; border: 1px solid #c9d8d2; border-radius: 10px; padding: 10px 34px 10px 33px; background: #f8fbfa; outline: none; }
.mg-search input:focus { border-color: #247867; box-shadow: 0 0 0 3px #2478671a; }
.mg-search-icon { position: absolute; left: 11px; top: 8px; color: #688179; font-size: 19px; }
.mg-clear { position: absolute; right: 4px; top: 4px; border: 0; background: transparent; font-size: 18px; }
.mg-search-row select, .mg-panel select, .mg-panel input:not([type=checkbox]) { border: 1px solid #c9d8d2; border-radius: 9px; padding: 8px 9px; background: #fff; color: #17332b; }
.mg-inline-check { color: #536c62; font-size: 13px; white-space: nowrap; }
.mg-view-toggle { display: flex; border: 1px solid #c9d8d2; border-radius: 9px; overflow: hidden; }
.mg-view-toggle button { border: 0; border-radius: 0; padding: 8px 10px; }
.mg-view-toggle button.is-active { background: #e4f2ec; color: #1c6d5a; font-weight: 700; }
.mg-pills { display: flex; gap: 7px; flex-wrap: wrap; margin: 12px 0 10px; }
.mg-pills button { border: 1px solid #d7e1dc; background: #f8fbfa; border-radius: 999px; padding: 7px 12px; font-size: 13px; }
.mg-pills button.is-active { border-color: #247867; background: #247867; color: #fff; }
.mg-pills b { font-size: 11px; opacity: .85; margin-left: 3px; }
.mg-select-tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; color: #60766d; font-size: 12px; }
.mg-select-tools button { padding: 5px 8px; font-size: 12px; }
.mg-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(270px, 1fr)); gap: 14px; align-items: stretch; }
.mg-list { display: flex; flex-direction: column; gap: 8px; }
.mg-card { position: relative; border: 1px solid #dbe6e1; border-radius: 14px; background: #fff; overflow: hidden; transition: box-shadow .15s, border-color .15s; }
.mg-card:hover { border-color: #9bbdb0; box-shadow: 0 10px 26px #1b4c3d12; }
.mg-card.is-selected { border-color: #247867; box-shadow: 0 0 0 2px #24786733; }
.mg-check { position: absolute; z-index: 3; top: 9px; left: 9px; display: grid; place-items: center; width: 27px; height: 27px; border-radius: 8px; background: #ffffffe8; border: 1px solid #cbd9d3; }
.mg-check input { width: 16px; height: 16px; accent-color: #247867; cursor: pointer; }
.mg-card-body { display: flex; flex-direction: column; cursor: pointer; min-height: 100%; }
.mg-poster { position: relative; background: #e9f1ed; aspect-ratio: 2/3; overflow: hidden; }
.mg-poster img { width: 100%; height: 100%; object-fit: cover; display: block; }
.mg-poster span { position: absolute; right: 8px; bottom: 8px; color: #fff; background: #243e35c9; border-radius: 5px; padding: 2px 6px; font-size: 10px; }
.mg-poster-empty { display: grid; place-items: center; color: #5d7b70; }
.mg-poster-empty span { position: static; background: transparent; color: inherit; font-size: 13px; }
.mg-card-content { padding: 12px; display: flex; flex-direction: column; gap: 7px; flex: 1; }
.mg-card-heading { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.mg-card-heading h3 { flex: 1 1 100%; margin: 0; font-size: 16px; line-height: 1.3; }
.mg-season { color: #617a70; font-size: 12px; }
.mg-badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 7px; font-size: 11px; font-weight: 700; }
.mg-badge-green { color: #17604d; background: #dff3ea; }
.mg-badge-amber { color: #815a0a; background: #fff2cf; }
.mg-meta { display: flex; gap: 9px; flex-wrap: wrap; margin: 0; color: #71857c; font-size: 12px; }
.mg-missing { margin: 0; color: #3d5d51; font-size: 13px; line-height: 1.55; word-break: break-word; }
.mg-season-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.mg-season-tag { border: 1px solid #bcd9cc; border-radius: 7px; background: #f0f9f5; color: #1d6d59; padding: 4px 7px; font-size: 12px; }
.mg-season-tag span { color: #a26000; margin-left: 4px; }
.mg-amber { color: #a26000 !important; }
.mg-card-actions { margin-top: auto; padding-top: 3px; gap: 6px; }
.mg-card-actions button { white-space: nowrap; }
.mg-list .mg-card-body { flex-direction: row; align-items: stretch; }
.mg-list .mg-poster { width: 76px; min-width: 76px; aspect-ratio: auto; border-radius: 10px; margin: 9px 0 9px 44px; }
.mg-list .mg-card-content { padding: 12px 12px 12px 14px; }
.mg-list .mg-card-heading h3 { flex: 1 1 auto; }
.mg-list .mg-check { top: 12px; }
.mg-list .mg-card-actions { margin-top: 3px; }
.mg-rule-list { display: flex; flex-direction: column; gap: 8px; }
.mg-rule { display: flex; align-items: center; gap: 10px; border: 1px solid #dbe6e1; border-radius: 10px; background: #fff; padding: 10px 12px 10px 46px; position: relative; }
.mg-rule .mg-check { top: 9px; left: 10px; }
.mg-rule-main { flex: 1; display: flex; gap: 8px; flex-wrap: wrap; align-items: baseline; }
.mg-rule-main small { color: #7a8c84; flex-basis: 100%; }
.mg-task { display: flex; justify-content: space-between; gap: 12px; align-items: center; border-top: 1px solid #edf2ef; padding: 9px 0; }
.mg-task:first-of-type { border-top: 0; }
.mg-task p { margin: 3px 0 0; color: #75877f; font-size: 12px; }
.mg-task-actions { display: flex; gap: 6px; }
.mg-settings-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px 14px; margin: 12px 0; }
.mg-settings-grid label { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: #4c665c; font-size: 13px; }
.mg-settings-grid label input:not([type=checkbox]) { width: 120px; box-sizing: border-box; }
.mg-settings-grid label:has(input[type=checkbox]) { justify-content: flex-start; }
.mg-advanced summary { cursor: pointer; font-weight: 700; color: #325a4e; }
.mg-advanced h3 { margin-top: 14px; }
.mg-batch-bar { position: fixed; z-index: 30; left: 50%; bottom: 18px; transform: translateX(-50%); width: min(940px, calc(100vw - 28px)); box-sizing: border-box; display: flex; gap: 8px; align-items: center; flex-wrap: wrap; padding: 10px 12px; border: 1px solid #9bbdb0; border-radius: 14px; background: #fffffff5; box-shadow: 0 12px 40px #183f3226; backdrop-filter: blur(8px); font-size: 13px; }
.mg-batch-bar span { margin-right: auto; color: #345c4f; }
.mg-empty { color: #6d8078; padding: 18px 4px; }
.mg-load-more { display: flex; justify-content: center; padding: 16px 0 4px; }
.mg-error { color: #9c2f25; background: #fff0ed; border: 1px solid #e8b8b1; border-radius: 9px; padding: 9px 12px; }
.mg-toast { position: fixed; z-index: 50; top: 18px; left: 50%; transform: translateX(-50%); border-radius: 10px; padding: 10px 16px; color: #fff; background: #1e6e5a; box-shadow: 0 10px 30px #0003; font-size: 13px; }
.mg-toast-warning { background: #8b5d0a; }
.mg-toast-error { background: #9c2f25; }
.mg-toast-info { background: #345a78; }
.mg-dialog { width: min(900px, calc(100vw - 28px)); max-height: 86vh; overflow: auto; border: 1px solid #b9d0c4; border-radius: 16px; padding: 0; background: #fff; color: #17332b; box-shadow: 0 24px 90px #0005; }
.mg-dialog::backdrop { background: #12281f8a; }
.mg-dialog-head { display: flex; justify-content: space-between; gap: 10px; align-items: center; padding: 16px 18px; border-bottom: 1px solid #e2ece7; position: sticky; top: 0; background: #fff; z-index: 2; }
.mg-dialog-head h2 { margin: 0; font-size: 20px; }
.mg-dialog > p, .mg-dialog > .mg-dialog-actions, .mg-dialog > .mg-season-list, .mg-dialog > .mg-detail-movies, .mg-dialog > .mg-episode-list { margin-left: 18px; margin-right: 18px; }
.mg-dialog > p { margin-top: 12px; }
.mg-dialog-actions { margin-top: 12px; margin-bottom: 12px; }
.mg-detail-movies { display: flex; flex-direction: column; gap: 8px; margin-bottom: 14px; }
.mg-detail-movie { display: flex; align-items: center; gap: 10px; padding: 9px; border: 1px solid #e1ebe6; border-radius: 10px; position: relative; }
.mg-detail-movie .mg-check { position: static; flex: none; }
.mg-detail-movie img { width: 42px; height: 60px; object-fit: cover; border-radius: 5px; background: #edf3ef; }
.mg-detail-movie-main { min-width: 140px; flex: 1; }
.mg-detail-movie-main p { margin: 3px 0 0; color: #6d8078; font-size: 12px; }
.mg-season-list { display: flex; flex-direction: column; gap: 7px; margin-top: 14px; margin-bottom: 16px; }
.mg-season-row { display: grid; grid-template-columns: 90px 1fr auto; gap: 10px; text-align: left; align-items: center; }
.mg-episode-list { display: flex; flex-direction: column; gap: 5px; margin-top: 10px; margin-bottom: 20px; }
.mg-episode { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; padding: 7px 9px; border-top: 1px solid #edf2ef; font-size: 13px; }
.mg-episode-no { min-width: 40px; font-weight: 800; color: #246857; }
.mg-episode-state { min-width: 60px; }
.mg-episode details { flex-basis: 100%; color: #657a71; }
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
