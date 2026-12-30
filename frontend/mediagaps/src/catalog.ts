import { pinyinBoundTokens } from './pinyin.ts'

export type CatalogItem = Record<string, any>

export interface CatalogPreferences {
  ratingMin: number | null
  votesMin: number | null
  unratedOnly: boolean
  secondarySort: string
  secondaryDirection: 'asc' | 'desc'
  searchQuery: string
  statusFilter: string
  typeFilter: string
  libraryFilter: string
  gapFilter: string
  subscriptionFilter: string
  seasonGapFilter: string
  yearMin: number | null
  yearMax: number | null
  completionMin: number | null
  completionMax: number | null
  missingMin: number | null
  groupTvSeasons: boolean
  includeUpcoming: boolean
  sortBy: string
  sortDirection: 'asc' | 'desc'
  viewMode: 'grid' | 'list'
}

export interface ParsedSearchQuery {
  include: string[]
  exclude: string[]
}

export const DEFAULT_PREFERENCES: CatalogPreferences = {
  ratingMin: null, votesMin: null, unratedOnly: false, secondarySort: '', secondaryDirection: 'desc',
  searchQuery: '', statusFilter: 'actionable', typeFilter: 'all', libraryFilter: 'all', gapFilter: 'all',
  subscriptionFilter: 'all', seasonGapFilter: 'all', yearMin: null, yearMax: null,
  completionMin: null, completionMax: null, missingMin: null, groupTvSeasons: true,
  includeUpcoming: false,
  sortBy: 'missing', sortDirection: 'desc', viewMode: 'grid',
}

const enumValue = (value: unknown, choices: string[], fallback: string) =>
  typeof value === 'string' && choices.includes(value) ? value : fallback

export function numberOrNull(value: unknown, min = 0, max = Number.MAX_SAFE_INTEGER): number | null {
  if (value === '' || value === null || value === undefined) return null
  const n = Number(value)
  return Number.isFinite(n) && n >= min && n <= max ? n : null
}

export function normalizePreferences(value: unknown): CatalogPreferences {
  const v = value && typeof value === 'object' ? value as Record<string, unknown> : {}
  const lib = typeof v.libraryFilter === 'string' || typeof v.libraryFilter === 'number'
    ? String(v.libraryFilter).trim().slice(0, 128) : ''
  const includeUpcoming = v.includeUpcoming === true
  let statusFilter = enumValue(v.statusFilter, ['actionable', 'all_gaps', 'covered', 'unverified', 'future', 'owned', 'all'], 'actionable')
  if (!includeUpcoming && statusFilter === 'future') statusFilter = 'actionable'
  return {
    ratingMin: numberOrNull(v.ratingMin, 0, 10), votesMin: numberOrNull(v.votesMin, 0),
    unratedOnly: v.unratedOnly === true,
    secondarySort: enumValue(v.secondarySort, ['rating', 'year', 'title'], ''),
    secondaryDirection: v.secondaryDirection === 'asc' ? 'asc' : 'desc',
    searchQuery: typeof v.searchQuery === 'string' ? v.searchQuery.slice(0, 200) : '',
    statusFilter,
    typeFilter: enumValue(v.typeFilter, ['all', 'movie', 'collection', 'tv'], 'all'),
    libraryFilter: lib || 'all',
    gapFilter: enumValue(v.gapFilter, ['all', 'confirmed', 'unverified', 'verified', 'storage_pending', 'numbering_conflict'], 'all'),
    subscriptionFilter: enumValue(v.subscriptionFilter, ['all', 'none', 'partial', 'full'], 'all'),
    seasonGapFilter: enumValue(v.seasonGapFilter, ['all', 'whole', 'partial'], 'all'),
    yearMin: numberOrNull(v.yearMin, 1800, 2200), yearMax: numberOrNull(v.yearMax, 1800, 2200),
    completionMin: numberOrNull(v.completionMin, 0, 100), completionMax: numberOrNull(v.completionMax, 0, 100),
    missingMin: numberOrNull(v.missingMin, 0, 1000000),
    groupTvSeasons: typeof v.groupTvSeasons === 'boolean' ? v.groupTvSeasons : true,
    includeUpcoming,
    sortBy: enumValue(v.sortBy, ['missing', 'gaps', 'unverified', 'completion', 'rating', 'year', 'title'], 'missing'),
    sortDirection: enumValue(v.sortDirection, ['asc', 'desc'], 'desc') as 'asc' | 'desc',
    viewMode: enumValue(v.viewMode, ['grid', 'list'], 'grid') as 'grid' | 'list',
  }
}

export function parseSearchQuery(query: string): ParsedSearchQuery {
  const include: string[] = []
  const exclude: string[] = []
  for (const raw of String(query || '').trim().toLocaleLowerCase().split(/\s+/)) {
    if (!raw || raw === '-') continue
    if (raw.startsWith('-') && raw.length > 1) exclude.push(raw.slice(1))
    else include.push(raw)
  }
  return { include, exclude }
}

export interface SearchDoc {
  text: string
  pinyin?: string
  exact: string[]
}

const YEAR_TOKEN_RE = /^(18|19|20|21)\d{2}$/

export function tokenMatchesDoc(doc: SearchDoc, token: string): boolean {
  if (doc.text.includes(token)) return true
  if (doc.pinyin && doc.pinyin.includes('\x01' + token)) return true
  const yearLike = YEAR_TOKEN_RE.test(token)
  for (const val of doc.exact) {
    if (val === token) return true
    if (!yearLike && token.length >= 4 && val.includes(token)) return true
  }
  return false
}

export function matchesSearchTokens(doc: string | SearchDoc, parsed: ParsedSearchQuery): boolean {
  const normalized: SearchDoc = typeof doc === 'string' ? { text: doc, exact: [] } : doc
  for (const token of parsed.include) if (!tokenMatchesDoc(normalized, token)) return false
  for (const token of parsed.exclude) if (tokenMatchesDoc(normalized, token)) return false
  return true
}

export function searchDoc(textValues: unknown[], exactValues: unknown[] = []): SearchDoc {
  const parts: string[] = []
  const pyParts: string[] = []
  for (const value of textValues) {
    if (value === null || value === undefined || value === '') continue
    const text = String(value)
    parts.push(text)
    const py = pinyinBoundTokens(text)
    if (py) pyParts.push(py)
  }
  const exact: string[] = []
  for (const value of exactValues) {
    if (value === null || value === undefined || value === '') continue
    exact.push(String(value).toLocaleLowerCase())
  }
  return { text: parts.join(' ').toLocaleLowerCase(), pinyin: pyParts.join(' '), exact }
}

export function targetKey(target: CatalogItem) {
  const source = target.media_source === 'tmdb' ? 'themoviedb' : target.media_source || 'themoviedb'
  return `${source}:${target.media_type}:${target.media_id}:${target.season ?? ''}`
}

export function uniqueTargets(targets: CatalogItem[]) {
  const seen = new Set<string>()
  return (targets || []).filter(target => {
    if (!target?.media_id) return false
    const key = targetKey(target)
    if (seen.has(key)) return false
    seen.add(key)
    return true
  })
}

export function targetFromItem(item: CatalogItem) {
  const egId = item.media_type === 'tv'
    ? (typeof item.episode_group === 'string' ? item.episode_group : item.episode_group?.id)
    : undefined
  return {
    key: item.key, media_source: item.media_source || 'themoviedb',
    media_type: item.media_type || 'movie', media_id: String(item.media_id),
    title: item.title || '', year: item.year ?? null,
    season: item.media_type === 'tv' ? item.season ?? null : null,
    ...(egId ? { episode_group: String(egId) } : {}),
  }
}

export function targetFromMovie(movie: CatalogItem) {
  return targetFromItem({ ...movie, media_type: 'movie', season: null })
}

/** A single-film operation must not inherit a collection's actionable targets. */
export function singleMovieCard(movie: CatalogItem): CatalogItem {
  const target = targetFromMovie(movie)
  return { ...movie, media_type: 'movie', isMovieUnit: true, movies: [movie], actionable_targets: [target] }
}

export function effectiveActionableTargets(item: CatalogItem, includeUpcoming = false): CatalogItem[] {
  if (!includeUpcoming) return item.actionable_targets || []
  const extra = item.future_actionable_targets || []
  if (!extra.length) return item.actionable_targets || []
  return uniqueTargets([...(item.actionable_targets || []), ...extra])
}

export function hasNumberingConflict(item: CatalogItem | null | undefined): boolean {
  if (!item) return false
  if (item.numbering_conflict) return true
  if (item.isTvGroup && Array.isArray(item.seasons)) {
    return item.seasons.some((s: CatalogItem) => Boolean(s?.numbering_conflict))
  }
  return false
}

export function collectTargets(cards: CatalogItem[], upgrade = false, includeUpcoming = false, skipNumberingConflict = false): CatalogItem[] {
  const targets: CatalogItem[] = []
  for (const card of cards) {
    if (!upgrade && skipNumberingConflict && hasNumberingConflict(card)) continue
    if (card.isTvGroup) {
      targets.push(...collectTargets(card.seasons || [], upgrade, includeUpcoming, skipNumberingConflict))
    } else if (!upgrade) {
      // A card without actionable targets is never silently expanded into a whole season.
      targets.push(...effectiveActionableTargets(card, includeUpcoming))
    } else if (card.media_type === 'tv') {
      if ((card.summary?.owned || 0) > 0) targets.push(targetFromItem(card))
    } else {
      const movies = card.isMovieUnit ? [card] : card.movies || []
      targets.push(...movies.filter((movie: CatalogItem) => movie.inventory_state === 'owned' && !movie.ignored)
        .map(targetFromMovie))
    }
  }
  return uniqueTargets(targets)
}

export function gapCount(item: CatalogItem, includeUpcoming = false) {
  return (item.summary?.missing || 0) + (item.summary?.unverified || 0) + (includeUpcoming ? (item.summary?.future || 0) : 0)
}

export function subscriptionState(item: CatalogItem): 'none' | 'partial' | 'full' {
  const any = item.covered || (item.subscription_ids || []).length > 0 || (item.summary?.covered || 0) > 0
  if (!any) return 'none'
  if (item.covered || gapCount(item) === 0) return 'full'
  return 'partial'
}

export function isWholeSeasonMissing(item: CatalogItem) {
  const s = item.summary || {}
  return item.media_type === 'tv' && s.expected > 0 && s.missing === s.expected && !s.unverified
}

export function isPartialSeasonMissing(item: CatalogItem) {
  const s = item.summary || {}
  return item.media_type === 'tv' && s.owned > 0 && s.missing > 0
}

function uniqueSubscriptions(rows: CatalogItem[]): CatalogItem[] {
  const seen = new Set<string>()
  const out: CatalogItem[] = []
  for (const sub of rows) {
    if (!sub) continue
    const id = sub.id != null ? String(sub.id) : JSON.stringify(sub)
    if (seen.has(id)) continue
    seen.add(id)
    out.push(sub)
  }
  return out
}

function aggregateSeasons(seasons: CatalogItem[], includeUpcoming = false): CatalogItem {
  const ordered = [...seasons].sort((a, b) => Number(a.season) - Number(b.season))
  const first = ordered[0]
  const sum: CatalogItem = { expected: 0, owned: 0, missing: 0, unverified: 0, actionable: 0, covered: 0, future: 0, unknown_date: 0 }
  for (const season of ordered) for (const key of Object.keys(sum)) sum[key] += season.summary?.[key] || 0
  const allSeasonsVerified = ordered.every(s =>
    !s.metadata_stale && !(s.summary?.unverified > 0) &&
    ((s.summary?.expected || 0) === 0 || typeof s.summary?.completion === 'number')
  )
  sum.completion = sum.expected > 0 && allSeasonsVerified
    ? sum.owned / sum.expected : null
  const gaps = ordered.filter(s => gapCount(s, includeUpcoming) > 0)
  const eg = first.episode_group || ordered.find(s => s.episode_group)?.episode_group || null
  const egOverride = first.episode_group_override || ordered.find(s => s.episode_group_override)?.episode_group_override || null
  const conflict = first.numbering_conflict || ordered.find(s => s.numbering_conflict)?.numbering_conflict || null
  const storagePendingCount = ordered.reduce((acc, s) => acc + Number(s.storage_pending_count || 0), 0)
  const storageSyncState = ordered.some(s => s.storage_sync_state === 'timeout')
    ? 'timeout'
    : (storagePendingCount > 0 ? 'pending' : null)
  return {
    ...first, key: `tvgroup:${first.media_source || 'themoviedb'}:${first.media_id}`,
    original_title: first.original_title || ordered.find(s => s.original_title)?.original_title || null,
    ...(eg ? { episode_group: eg } : {}),
    ...(egOverride ? { episode_group_override: egOverride } : {}),
    ...(conflict ? { numbering_conflict: conflict } : {}),
    isTvGroup: true, seasons: ordered, season: null, summary: sum,
    storage_pending_count: storagePendingCount,
    storage_sync_state: storageSyncState,
    actionable_targets: uniqueTargets(ordered.flatMap(s => s.actionable_targets || [])),
    future_actionable_targets: uniqueTargets(ordered.flatMap(s => s.future_actionable_targets || [])),
    subscription_ids: [...new Set(ordered.flatMap(s => s.subscription_ids || []))],
    subscriptions: uniqueSubscriptions(ordered.flatMap(s => s.subscriptions || [])),
    library_ids: [...new Set(ordered.flatMap(s => s.library_ids || []))],
    covered: gaps.length > 0 && gaps.every(s => Boolean(s.covered)),
  }
}

function movieUnit(movie: CatalogItem, collection: CatalogItem): CatalogItem {
  const eligible = movie.eligibility === 'eligible'
  const isFuture = movie.eligibility === 'future'
  const owned = eligible && movie.inventory_state === 'owned' ? 1 : 0
  const missing = eligible && movie.inventory_state === 'missing' ? 1 : 0
  const unverified = eligible && movie.inventory_state === 'unverified' ? 1 : 0
  const targets = (collection.actionable_targets || []).filter((t: CatalogItem) => String(t.media_id) === String(movie.media_id))
  const explicitFuture = (collection.future_actionable_targets || []).filter((t: CatalogItem) => String(t.media_id) === String(movie.media_id))
  const futureTargets = explicitFuture.length
    ? explicitFuture
    : (isFuture && movie.inventory_state !== 'owned' && !movie.ignored && !movie.covered ? [targetFromMovie(movie)] : [])
  const libraryIds = (movie.library_ids && movie.library_ids.length) ? movie.library_ids : (collection.library_ids || [])
  return {
    ...movie, media_type: 'movie', isMovieUnit: true, collection_key: collection.key,
    collection_title: collection.title, movies: [movie], actionable_targets: targets,
    future_actionable_targets: futureTargets,
    storage_pending_count: movie.storage_state === 'present' && eligible && !movie.ignored ? 1 : 0,
    storage_sync_state: movie.storage_sync_state || null,
    library_ids: libraryIds,
    subscriptions: movie.subscriptions || [],
    summary: { expected: eligible ? 1 : 0, owned, missing, unverified,
      actionable: targets.length, covered: movie.covered && missing ? 1 : 0,
      completion: eligible && !unverified ? owned : null,
      future: isFuture ? 1 : 0, unknown_date: movie.eligibility === 'unknown_date' ? 1 : 0 },
  }
}

const PREPARED_CACHE_HIST = new WeakMap<CatalogItem, CatalogItem>()
const PREPARED_CACHE_UPCOMING = new WeakMap<CatalogItem, CatalogItem>()

function stripUpcomingFromItem(item: CatalogItem): CatalogItem | null {
  if (item.media_type === 'tv') {
    const s = item.summary || {}
    const hasNonFuture = (s.expected || 0) > 0 || (s.owned || 0) > 0 || (s.missing || 0) > 0 || (s.unverified || 0) > 0
    if (!hasNonFuture && (s.future || 0) > 0) return null
    if (!(s.future > 0) && !(item.future_episodes?.length) && !(item.future_actionable_targets?.length)) return item
    return {
      ...item,
      summary: { ...s, future: 0 },
      future_episodes: [],
      future_actionable_targets: [],
    }
  }
  const movies = (item.movies || []).filter((m: CatalogItem) => m.eligibility !== 'future' || m.inventory_state === 'owned')
  if ((item.movies || []).length > 0 && !movies.length) return null
  const s = item.summary || {}
  if (movies.length === (item.movies || []).length && !(s.future > 0) && !(item.future_actionable_targets?.length)) return item
  return {
    ...item,
    movies,
    summary: { ...s, future: 0 },
    future_actionable_targets: [],
  }
}

function hydrateUpcomingItem(item: CatalogItem): CatalogItem {
  const existingFuture = item.future_actionable_targets || []
  let futureTargets = existingFuture
  if (!futureTargets.length && (item.summary?.future || 0) > 0 && !item.ignored) {
    if (item.media_type === 'tv' && !item.isTvGroup && !item.covered) {
      futureTargets = [targetFromItem(item)]
    } else if (item.media_type === 'movie' && !item.isMovieUnit) {
      futureTargets = (item.movies || [])
        .filter((m: CatalogItem) => m.eligibility === 'future' && m.inventory_state !== 'owned' && !m.ignored && !m.covered)
        .map(targetFromMovie)
    }
  }
  const mergedTargets = futureTargets.length
    ? uniqueTargets([...(item.actionable_targets || []), ...futureTargets])
    : (item.actionable_targets || [])
  if (futureTargets === existingFuture && mergedTargets === item.actionable_targets) return item
  return { ...item, future_actionable_targets: futureTargets, actionable_targets: mergedTargets }
}

/** Build once per catalog/type/group/upcoming change; search text is not rebuilt on each keystroke. */
export function prepareCatalog(items: CatalogItem[], type = 'all', groupTv = true, includeUpcoming = false): CatalogItem[] {
  let base: CatalogItem[] = items.filter(item => !item.ignored && !item.historical)
  if (!includeUpcoming) {
    base = base.map(stripUpcomingFromItem).filter((item): item is CatalogItem => item !== null)
  } else {
    base = base.map(hydrateUpcomingItem)
  }
  if (type === 'movie') {
    const singles = new Map<string, CatalogItem>()
    for (const group of base) if (group.media_type === 'movie') {
      for (const movie of group.movies || []) {
        if (movie.ignored) continue
        if (!includeUpcoming && movie.eligibility === 'future' && movie.inventory_state !== 'owned') continue
        if (!singles.has(movie.key)) {
          const unit = movieUnit(movie, group)
          singles.set(movie.key, includeUpcoming ? hydrateUpcomingItem(unit) : unit)
        }
      }
    }
    base = [...singles.values()]
  } else if (type === 'collection') base = base.filter(item => item.media_type === 'movie')
  else if (type === 'tv') base = base.filter(item => item.media_type === 'tv')
  if (groupTv) {
    const grouped = new Map<string, CatalogItem[]>()
    const rest: CatalogItem[] = []
    for (const item of base) {
      if (item.media_type !== 'tv') { rest.push(item); continue }
      const key = `${item.media_source || 'themoviedb'}:${item.media_id}`
      const seasons = grouped.get(key) || []
      seasons.push(item); grouped.set(key, seasons)
    }
    for (const seasons of grouped.values()) rest.push(seasons.length === 1 ? seasons[0] : aggregateSeasons(seasons, includeUpcoming))
    base = rest
  }
  const cache = includeUpcoming ? PREPARED_CACHE_UPCOMING : PREPARED_CACHE_HIST
  return base.map(item => {
    const cached = cache.get(item)
    if (cached) return cached
    const isCollection = item.media_type === 'movie' && !item.isMovieUnit
    const indexedMovies = isCollection
      ? (item.movies || []).map((m: CatalogItem) => ({
          ...m,
          _search: searchDoc([m.title, m.original_title], [m.media_id, m.year]),
        }))
      : item.movies
    const prepared: CatalogItem = {
      ...item,
      ...(isCollection ? {
        ...collectionOrdering(indexedMovies || []),
        movies: indexedMovies,
        _groupSearch: searchDoc([item.title, item.original_title], [item.key]),
      } : {}),
      _search: searchDoc(
        [
          item.title, item.original_title, item.collection_title, item.season_name,
          ...(indexedMovies || []).flatMap((m: CatalogItem) => [m.title, m.original_title]),
          ...(item.seasons || []).flatMap((s: CatalogItem) => [s.title, s.original_title, s.season_name]),
        ],
        [
          item.media_id, item.year,
          ...(indexedMovies || []).flatMap((m: CatalogItem) => [m.media_id, m.year]),
          ...(item.seasons || []).flatMap((s: CatalogItem) => [s.season, s.year]),
        ],
      ),
    }
    cache.set(item, prepared)
    return prepared
  })
}

export function matchesStatus(item: CatalogItem, status: string, includeUpcoming = false) {
  switch (status) {
    case 'actionable': return effectiveActionableTargets(item, includeUpcoming).length > 0
    case 'all_gaps': return gapCount(item, includeUpcoming) > 0
    case 'covered': return subscriptionState(item) !== 'none'
    case 'unverified': return (item.summary?.unverified || 0) > 0
    case 'future': return includeUpcoming && (item.summary?.future || 0) > 0
    case 'owned': return item.summary?.expected > 0 && item.summary.owned === item.summary.expected && (!includeUpcoming || !(item.summary?.future > 0))
    default: return true
  }
}

function collectionOrdering(movies: CatalogItem[]) {
  let highest: number | null = null, newest: number | null = null
  for (const movie of movies) {
    const rating = ratingOf(movie), year = numberOrNull(movie.year, 1800, 2200)
    if (rating !== null && (highest === null || rating > highest)) highest = rating
    if (year !== null && (newest === null || year > newest)) newest = year
  }
  return { collectionRating: highest, collectionYear: newest }
}

const collator = new Intl.Collator('zh-Hans-CN-u-co-pinyin', { numeric: true, sensitivity: 'base' })
export function ratingOf(item: CatalogItem): number | null {
  if ('collectionRating' in item) return item.collectionRating
  const value = numberOrNull(item.vote_average, 0, 10)
  const votes = numberOrNull(item.vote_count)
  return votes === 0 || (value === 0 && votes === null) ? null : value
}

function matchesMetadata(item: CatalogItem, p: CatalogPreferences) {
  const rating = ratingOf(item), votes = numberOrNull(item.vote_count)
  const year = numberOrNull(item.year, 1800, 2200)
  return (p.unratedOnly ? rating === null : p.ratingMin === null || (rating !== null && rating >= p.ratingMin))
    && (p.votesMin === null || (votes !== null && votes >= p.votesMin))
    && (p.yearMin === null || (year !== null && year >= p.yearMin))
    && (p.yearMax === null || (year !== null && year <= p.yearMax))
}

function matchingCollection(card: CatalogItem, p: CatalogPreferences, parsed: ParsedSearchQuery): CatalogItem | null {
  const groupDoc: SearchDoc = card._groupSearch ?? searchDoc([card.title, card.original_title], [card.key])
  if (parsed.exclude.some(tok => tokenMatchesDoc(groupDoc, tok))) return null
  const hasSearch = parsed.include.length > 0 || parsed.exclude.length > 0
  const movies: CatalogItem[] = card.movies.filter((m: CatalogItem) => {
    if (m.ignored || !matchesMetadata(m, p)) return false
    if (hasSearch) {
      const mDoc: SearchDoc = m._search ?? searchDoc([m.title, m.original_title], [m.media_id, m.year])
      if (parsed.exclude.some(tok => tokenMatchesDoc(mDoc, tok))) return false
      const combined: SearchDoc = { text: `${groupDoc.text} ${mDoc.text}`, pinyin: `${groupDoc.pinyin || ''} ${mDoc.pinyin || ''}`, exact: [...groupDoc.exact, ...mDoc.exact] }
      if (!parsed.include.every(tok => tokenMatchesDoc(combined, tok))) return false
    }
    const state = m.eligibility === 'eligible' ? m.inventory_state : null
    const hasSubscription = m.covered || m.subscription_ids?.length > 0
    if (p.gapFilter === 'confirmed' && state !== 'missing') return false
    if (p.gapFilter === 'unverified' && state !== 'unverified') return false
    if (p.gapFilter === 'verified' && state === 'unverified') return false
    if (p.gapFilter === 'storage_pending' && m.storage_state !== 'present') return false
    if (p.gapFilter === 'numbering_conflict') return false
    if (p.subscriptionFilter === 'none' && hasSubscription) return false
    if (p.subscriptionFilter === 'full' && !hasSubscription) return false
    return true
  })
  if (!movies.length) return null
  const ids = new Set(movies.map(m => String(m.media_id)))
  const targets = (card.actionable_targets || []).filter((t: CatalogItem) => ids.has(String(t.media_id)))
  const futureTargets = (card.future_actionable_targets || []).filter((t: CatalogItem) => ids.has(String(t.media_id)))
  const totals: CatalogItem = { expected: 0, owned: 0, missing: 0, unverified: 0, future: 0, unknown_date: 0, covered: 0 }
  for (const movie of movies) {
    if (movie.eligibility === 'eligible') {
      totals.expected++
      totals[movie.inventory_state]++
      if (movie.covered && movie.inventory_state === 'missing') totals.covered++
    } else if (movie.eligibility === 'future' && p.includeUpcoming) {
      totals.future++
    } else if (movie.eligibility === 'unknown_date') {
      totals.unknown_date++
    }
  }
  totals.completion = totals.expected && !totals.unverified && card.summary?.completion != null ? totals.owned / totals.expected : null
  totals.actionable = p.includeUpcoming ? uniqueTargets([...targets, ...futureTargets]).length : targets.length
  const gaps = movies.filter(m =>
    (m.eligibility === 'eligible' && ['missing', 'unverified'].includes(m.inventory_state))
    || (p.includeUpcoming && m.eligibility === 'future' && m.inventory_state !== 'owned')
  )
  const storagePendingCount = movies.filter(m => m.storage_state === 'present' && m.eligibility === 'eligible' && !m.ignored).length
  const storageSyncState = movies.some(m => m.storage_sync_state === 'timeout')
    ? 'timeout'
    : (storagePendingCount > 0 ? 'pending' : null)
  return {
    ...card, ...collectionOrdering(movies), movies, summary: totals, totalMovies: card.movies.length,
    storage_pending_count: storagePendingCount, storage_sync_state: storageSyncState,
    actionable_targets: targets, future_actionable_targets: futureTargets,
    subscription_ids: [...new Set(movies.flatMap(m => m.subscription_ids || []))],
    subscriptions: uniqueSubscriptions(movies.flatMap(m => m.subscriptions || [])),
    covered: gaps.length > 0 && gaps.every(m => m.covered),
  }
}

export function queryCatalog(items: CatalogItem[], input: CatalogPreferences) {
  const p = normalizePreferences(input)
  const parsed = parseSearchQuery(p.searchQuery)
  const hasSearch = parsed.include.length > 0 || parsed.exclude.length > 0
  const counts: Record<string, number> = { actionable: 0, all_gaps: 0, covered: 0, unverified: 0, future: 0, owned: 0, all: 0 }
  const result: CatalogItem[] = []
  const memberFilter = Boolean(hasSearch || p.unratedOnly || [p.ratingMin, p.votesMin, p.yearMin, p.yearMax].some(v => v !== null))
  for (const original of items) {
    if (p.libraryFilter !== 'all' && !(original.library_ids || []).some((id: string | number) => String(id) === p.libraryFilter)) continue
    let item = original
    let searchChecked = false
    if (item.media_type === 'movie' && !item.isMovieUnit && item.movies?.length) {
      if (memberFilter) {
        const matched = matchingCollection(item, p, parsed)
        if (!matched) continue
        item = matched
        searchChecked = true
      }
    } else if (!matchesMetadata(item, p)) continue
    const s = item.summary || {}
    if (hasSearch && !searchChecked && !matchesSearchTokens(item._search || '', parsed)) continue
    if (p.gapFilter === 'confirmed' && !(s.missing > 0)) continue
    if (p.gapFilter === 'unverified' && !(s.unverified > 0)) continue
    if (p.gapFilter === 'verified' && s.unverified > 0) continue
    if (p.gapFilter === 'storage_pending' && !(Number(item.storage_pending_count || 0) > 0)) continue
    if (p.gapFilter === 'numbering_conflict' && !hasNumberingConflict(item)) continue
    if (p.subscriptionFilter !== 'all' && subscriptionState(item) !== p.subscriptionFilter) continue
    if (p.seasonGapFilter !== 'all') {
      const seasons = item.isTvGroup ? item.seasons : [item]
      const predicate = p.seasonGapFilter === 'whole' ? isWholeSeasonMissing : isPartialSeasonMissing
      if (!seasons.some(predicate)) continue
    }
    const completion = typeof s.completion === 'number' ? s.completion * 100 : null
    if (p.completionMin !== null && (completion === null || completion < p.completionMin)) continue
    if (p.completionMax !== null && (completion === null || completion > p.completionMax)) continue
    if (p.missingMin !== null && (s.missing || 0) < p.missingMin) continue
    for (const status of Object.keys(counts)) if (matchesStatus(item, status, p.includeUpcoming)) counts[status] += 1
    if (matchesStatus(item, p.statusFilter, p.includeUpcoming)) result.push(item)
  }
  const sortValue = (item: CatalogItem, field: string): number | null => {
    if (field === 'rating') return ratingOf(item)
    if (field === 'year') return numberOrNull('collectionYear' in item ? item.collectionYear : item.year, 1800, 2200)
    if (field === 'completion') return typeof item.summary?.completion === 'number' ? item.summary.completion : null
    if (field === 'gaps') return gapCount(item, p.includeUpcoming)
    return Number(item.summary?.[field] || 0)
  }
  const compare = (a: CatalogItem, b: CatalogItem, field: string, order: string) => {
    const direction = order === 'asc' ? 1 : -1
    const title = collator.compare(String(a.title || ''), String(b.title || ''))
    if (field === 'title') return direction * title
    const av = sortValue(a, field), bv = sortValue(b, field)
    if (av === null && bv !== null) return 1
    if (av !== null && bv === null) return -1
    return (av !== null && bv !== null ? direction * (av - bv) : 0)
  }
  result.sort((a, b) => compare(a, b, p.sortBy, p.sortDirection)
    || (p.secondarySort ? compare(a, b, p.secondarySort, p.secondaryDirection) : 0)
    || collator.compare(a.title || '', b.title || '') || collator.compare(a.key, b.key))
  return { items: result, counts }
}

export function chunkTargets<T>(items: T[], size = 20): T[][] {
  if (!Number.isInteger(size) || size < 1 || size > 200) throw new Error('批次大小须为 1–200')
  const chunks: T[][] = []
  for (let i = 0; i < items.length; i += size) chunks.push(items.slice(i, i + size))
  return chunks
}

function csvCell(value: unknown): string {
  let text = value === null || value === undefined ? '' : String(value)
  if (/^[=+\-@\t\r]/.test(text)) text = `'${text}`
  if (/[",\r\n]/.test(text)) return `"${text.replace(/"/g, '""')}"`
  return text
}

function csvEpRanges(values: number[]): string {
  const nums = Array.from(new Set((values || []).map(Number).filter(n => Number.isFinite(n)))).sort((a, b) => a - b)
  if (!nums.length) return ''
  const parts: string[] = []
  let start = nums[0]
  let prev = nums[0]
  const push = (a: number, b: number) => parts.push(a === b ? `E${String(a).padStart(2, '0')}` : `E${String(a).padStart(2, '0')}-E${String(b).padStart(2, '0')}`)
  for (const n of nums.slice(1)) {
    if (n === prev + 1) { prev = n; continue }
    push(start, prev); start = n; prev = n
  }
  push(start, prev)
  return parts.join(', ')
}

function csvGapSummary(item: CatalogItem): string {
  const conflictSuffix = hasNumberingConflict(item) ? ' [季号错位]' : ''
  if (item.isTvGroup) {
    const parts = (item.seasons || [])
      .filter((s: CatalogItem) => (s.summary?.missing || 0) + (s.summary?.unverified || 0) > 0)
      .map((s: CatalogItem) => {
        const bits: string[] = []
        if (s.summary?.missing) bits.push(`缺${s.summary.missing}`)
        if (s.summary?.unverified) bits.push(`待核实${s.summary.unverified}`)
        const sName = s.season_name ? `「${s.season_name}」` : ''
        return `S${String(s.season ?? 0).padStart(2, '0')}${sName} ${bits.join('/')}`
      })
    if (parts.length) return parts.join('; ') + conflictSuffix
    return (item.summary?.future ? `未播 ${item.summary.future} 集` : '完整') + conflictSuffix
  }
  if (item.media_type === 'tv') {
    const parts: string[] = []
    if (item.season_name) parts.push(`「${item.season_name}」`)
    if ((item.missing_episodes || []).length) parts.push(`缺 ${csvEpRanges(item.missing_episodes)}`)
    if ((item.storage_pending_episodes || []).length) parts.push(`存储待入库 ${csvEpRanges(item.storage_pending_episodes)}`)
    if ((item.unverified_episodes || []).length) parts.push(`待核实 ${csvEpRanges(item.unverified_episodes)}`)
    if ((item.future_episodes || []).length) parts.push(`未播 ${csvEpRanges(item.future_episodes)}`)
    return (parts.join('; ') || '完整') + conflictSuffix
  }
  if (item.isMovieUnit) {
    if (item.eligibility === 'future') return `即将上映${item.date ? ` ${item.date}` : ''}`
    if (item.storage_state === 'present') return '存储已有·待入库'
    if (item.inventory_state === 'missing') return '缺失'
    if (item.inventory_state === 'unverified') return '待核实'
    return '已拥有'
  }
  const missing = (item.movies || []).filter((m: CatalogItem) => m.inventory_state !== 'owned' && !m.ignored && m.eligibility === 'eligible')
  if (missing.length) return missing.map((m: CatalogItem) => `《${m.title}》${m.year ? `(${m.year})` : ''}`).join('; ')
  const future = (item.movies || []).filter((m: CatalogItem) => !m.ignored && m.eligibility === 'future')
  if (future.length) return `即将上映：${future.map((m: CatalogItem) => `《${m.title}》`).join('; ')}`
  return '完整'
}

export function formatCatalogCsv(items: CatalogItem[]): string {
  const header = ['类型', '标题', '原名', '年份', '季', '应有', '已拥有', '确定缺失', '待核实', '即将上映', '完整率', '缺口详情', '订阅状态', 'TMDB_ID']
  const lines = [header.map(csvCell).join(',')]
  for (const item of items || []) {
    const s = item.summary || {}
    const kind = item.isMovieUnit ? '电影' : item.media_type === 'movie' ? '电影合集' : item.isTvGroup ? '电视剧(多季)' : '电视剧'
    const year = item.collectionYear ?? item.year ?? ''
    const season = item.isTvGroup
      ? (item.seasons || []).map((row: CatalogItem) => row.season).filter((n: unknown) => n != null).join('/')
      : (item.season ?? '')
    const completion = typeof s.completion === 'number' ? `${Math.round(s.completion * 100)}%` : '待核实'
    const sub = subscriptionState(item)
    const subLabel = sub === 'full' ? '已订阅' : sub === 'partial' ? '部分订阅' : '未订阅'
    lines.push([
      kind, item.title || item.key || '', item.original_title || '', year, season,
      s.expected ?? 0, s.owned ?? 0, s.missing ?? 0, s.unverified ?? 0, s.future ?? 0,
      completion, csvGapSummary(item), subLabel, item.media_id ?? '',
    ].map(csvCell).join(','))
  }
  return '\uFEFF' + lines.join('\r\n')
}
