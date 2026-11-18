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
  gapFilter: string
  subscriptionFilter: string
  seasonGapFilter: string
  yearMin: number | null
  yearMax: number | null
  completionMin: number | null
  completionMax: number | null
  missingMin: number | null
  groupTvSeasons: boolean
  sortBy: string
  sortDirection: 'asc' | 'desc'
  viewMode: 'grid' | 'list'
}

export const DEFAULT_PREFERENCES: CatalogPreferences = {
  ratingMin: null, votesMin: null, unratedOnly: false, secondarySort: '', secondaryDirection: 'desc',
  searchQuery: '', statusFilter: 'actionable', typeFilter: 'all', gapFilter: 'all',
  subscriptionFilter: 'all', seasonGapFilter: 'all', yearMin: null, yearMax: null,
  completionMin: null, completionMax: null, missingMin: null, groupTvSeasons: true,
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
  return {
    ratingMin: numberOrNull(v.ratingMin, 0, 10), votesMin: numberOrNull(v.votesMin, 0),
    unratedOnly: v.unratedOnly === true,
    secondarySort: enumValue(v.secondarySort, ['rating', 'year', 'title'], ''),
    secondaryDirection: v.secondaryDirection === 'asc' ? 'asc' : 'desc',
    searchQuery: typeof v.searchQuery === 'string' ? v.searchQuery.slice(0, 200) : '',
    statusFilter: enumValue(v.statusFilter, ['actionable', 'all_gaps', 'covered', 'unverified', 'owned', 'all'], 'actionable'),
    typeFilter: enumValue(v.typeFilter, ['all', 'movie', 'collection', 'tv'], 'all'),
    gapFilter: enumValue(v.gapFilter, ['all', 'confirmed', 'unverified', 'verified'], 'all'),
    subscriptionFilter: enumValue(v.subscriptionFilter, ['all', 'none', 'partial', 'full'], 'all'),
    seasonGapFilter: enumValue(v.seasonGapFilter, ['all', 'whole', 'partial'], 'all'),
    yearMin: numberOrNull(v.yearMin, 1800, 2200), yearMax: numberOrNull(v.yearMax, 1800, 2200),
    completionMin: numberOrNull(v.completionMin, 0, 100), completionMax: numberOrNull(v.completionMax, 0, 100),
    missingMin: numberOrNull(v.missingMin, 0, 1000000),
    groupTvSeasons: typeof v.groupTvSeasons === 'boolean' ? v.groupTvSeasons : true,
    sortBy: enumValue(v.sortBy, ['missing', 'gaps', 'unverified', 'completion', 'rating', 'year', 'title'], 'missing'),
    sortDirection: enumValue(v.sortDirection, ['asc', 'desc'], 'desc') as 'asc' | 'desc',
    viewMode: enumValue(v.viewMode, ['grid', 'list'], 'grid') as 'grid' | 'list',
  }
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
  return {
    key: item.key, media_source: item.media_source || 'themoviedb',
    media_type: item.media_type || 'movie', media_id: String(item.media_id),
    title: item.title || '', year: item.year ?? null,
    season: item.media_type === 'tv' ? item.season ?? null : null,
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

export function collectTargets(cards: CatalogItem[], upgrade = false): CatalogItem[] {
  const targets: CatalogItem[] = []
  for (const card of cards) {
    if (card.isTvGroup) {
      targets.push(...collectTargets(card.seasons || [], upgrade))
    } else if (!upgrade) {
      // A card without actionable targets is never silently expanded into a whole season.
      targets.push(...(card.actionable_targets || []))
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

export function gapCount(item: CatalogItem) {
  return (item.summary?.missing || 0) + (item.summary?.unverified || 0)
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

function aggregateSeasons(seasons: CatalogItem[]): CatalogItem {
  const ordered = [...seasons].sort((a, b) => Number(a.season) - Number(b.season))
  const first = ordered[0]
  const sum: CatalogItem = { expected: 0, owned: 0, missing: 0, unverified: 0, actionable: 0, covered: 0, future: 0, unknown_date: 0 }
  for (const season of ordered) for (const key of Object.keys(sum)) sum[key] += season.summary?.[key] || 0
  sum.completion = sum.expected > 0 && ordered.every(s => typeof s.summary?.completion === 'number')
    ? sum.owned / sum.expected : null
  const gaps = ordered.filter(s => gapCount(s) > 0)
  return {
    ...first, key: `tvgroup:${first.media_source || 'themoviedb'}:${first.media_id}`,
    isTvGroup: true, seasons: ordered, season: null, summary: sum,
    actionable_targets: uniqueTargets(ordered.flatMap(s => s.actionable_targets || [])),
    subscription_ids: [...new Set(ordered.flatMap(s => s.subscription_ids || []))],
    covered: gaps.length > 0 && gaps.every(s => Boolean(s.covered)),
  }
}

function movieUnit(movie: CatalogItem, collection: CatalogItem): CatalogItem {
  const eligible = movie.eligibility === 'eligible'
  const owned = eligible && movie.inventory_state === 'owned' ? 1 : 0
  const missing = eligible && movie.inventory_state === 'missing' ? 1 : 0
  const unverified = eligible && movie.inventory_state === 'unverified' ? 1 : 0
  const targets = (collection.actionable_targets || []).filter((t: CatalogItem) => String(t.media_id) === String(movie.media_id))
  return {
    ...movie, media_type: 'movie', isMovieUnit: true, collection_key: collection.key,
    collection_title: collection.title, movies: [movie], actionable_targets: targets,
    summary: { expected: eligible ? 1 : 0, owned, missing, unverified,
      actionable: targets.length, covered: movie.covered && missing ? 1 : 0,
      completion: eligible && !unverified ? owned : null,
      future: movie.eligibility === 'future' ? 1 : 0, unknown_date: movie.eligibility === 'unknown_date' ? 1 : 0 },
  }
}

/** Build once per catalog/type/group change; search text is not rebuilt on each keystroke. */
export function prepareCatalog(items: CatalogItem[], type = 'all', groupTv = true): CatalogItem[] {
  let base: CatalogItem[] = items.filter(item => !item.ignored && !item.historical)
  if (type === 'movie') {
    const singles = new Map<string, CatalogItem>()
    for (const group of base) if (group.media_type === 'movie') {
      for (const movie of group.movies || []) if (!movie.ignored && !singles.has(movie.key)) singles.set(movie.key, movieUnit(movie, group))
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
    for (const seasons of grouped.values()) rest.push(seasons.length === 1 ? seasons[0] : aggregateSeasons(seasons))
    base = rest
  }
  return base.map(item => ({
    ...item,
    ...(item.media_type === 'movie' && !item.isMovieUnit ? collectionOrdering(item.movies || []) : {}),
    _search: [item.title, item.media_id, item.year, item.collection_title,
      ...(item.movies || []).flatMap((m: CatalogItem) => [m.title, m.media_id, m.year]),
      ...(item.seasons || []).flatMap((s: CatalogItem) => [s.title, s.season, s.year]),
    ].filter(v => v !== null && v !== undefined).join(' ').toLocaleLowerCase(),
  }))
}

export function matchesStatus(item: CatalogItem, status: string) {
  switch (status) {
    case 'actionable': return (item.actionable_targets || []).length > 0
    case 'all_gaps': return gapCount(item) > 0
    case 'covered': return subscriptionState(item) !== 'none'
    case 'unverified': return (item.summary?.unverified || 0) > 0
    case 'owned': return item.summary?.expected > 0 && item.summary.owned === item.summary.expected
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

function matchingCollection(card: CatalogItem, p: CatalogPreferences, q: string): CatalogItem | null {
  const groupMatch = [card.title, card.key].some(value => String(value || '').toLocaleLowerCase().includes(q))
  const movies: CatalogItem[] = card.movies.filter((m: CatalogItem) => {
    if (m.ignored || !matchesMetadata(m, p)) return false
    if (!groupMatch && ![m.title, m.media_id, m.year].some(v => String(v ?? '').toLocaleLowerCase().includes(q))) return false
    const state = m.eligibility === 'eligible' ? m.inventory_state : null
    const hasSubscription = m.covered || m.subscription_ids?.length > 0
    if (p.gapFilter === 'confirmed' && state !== 'missing') return false
    if (p.gapFilter === 'unverified' && state !== 'unverified') return false
    if (p.gapFilter === 'verified' && state === 'unverified') return false
    if (p.subscriptionFilter === 'none' && hasSubscription) return false
    if (p.subscriptionFilter === 'full' && !hasSubscription) return false
    return true
  })
  if (!movies.length) return null
  const ids = new Set(movies.map(m => String(m.media_id)))
  const targets = (card.actionable_targets || []).filter((t: CatalogItem) => ids.has(String(t.media_id)))
  const totals: CatalogItem = {expected:0, owned:0, missing:0, unverified:0, future:0, unknown_date:0, covered:0}
  for (const movie of movies) {
    if (movie.eligibility === 'eligible') {
      totals.expected++
      totals[movie.inventory_state]++
      if (movie.covered && movie.inventory_state === 'missing') totals.covered++
    } else if (movie.eligibility === 'future' || movie.eligibility === 'unknown_date') {
      totals[movie.eligibility]++
    }
  }
  totals.completion = totals.expected && !totals.unverified && card.summary?.completion != null ? totals.owned / totals.expected : null
  totals.actionable = targets.length
  const gaps = movies.filter(m => m.eligibility === 'eligible' && ['missing','unverified'].includes(m.inventory_state))
  return {...card, ...collectionOrdering(movies), movies, summary: totals, totalMovies: card.movies.length, actionable_targets: targets,
    subscription_ids: [...new Set(movies.flatMap(m => m.subscription_ids || []))],
    covered: gaps.length > 0 && gaps.every(m => m.covered)}
}

export function queryCatalog(items: CatalogItem[], input: CatalogPreferences) {
  const p = normalizePreferences(input)
  const q = p.searchQuery.trim().toLocaleLowerCase()
  const counts: Record<string, number> = { actionable: 0, all_gaps: 0, covered: 0, unverified: 0, owned: 0, all: 0 }
  const result: CatalogItem[] = []
  const memberFilter = Boolean(q || p.unratedOnly || [p.ratingMin,p.votesMin,p.yearMin,p.yearMax].some(v => v !== null))
  for (const original of items) {
    let item = original
    if (item.media_type === 'movie' && !item.isMovieUnit && item.movies?.length) {
      if (memberFilter) {
        const matched = matchingCollection(item, p, q)
        if (!matched) continue
        item = matched
      }
    } else if (!matchesMetadata(item, p)) continue
    const s = item.summary || {}
    if (q && !String(item._search || '').includes(q)) continue
    if (p.gapFilter === 'confirmed' && !(s.missing > 0)) continue
    if (p.gapFilter === 'unverified' && !(s.unverified > 0)) continue
    if (p.gapFilter === 'verified' && s.unverified > 0) continue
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
    for (const status of Object.keys(counts)) if (matchesStatus(item, status)) counts[status] += 1
    if (matchesStatus(item, p.statusFilter)) result.push(item)
  }
  const sortValue = (item: CatalogItem, field: string): number | null => {
    if (field === 'rating') return ratingOf(item)
    if (field === 'year') return numberOrNull('collectionYear' in item ? item.collectionYear : item.year, 1800, 2200)
    if (field === 'completion') return typeof item.summary?.completion === 'number' ? item.summary.completion : null
    if (field === 'gaps') return gapCount(item)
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
  result.sort((a,b) => compare(a,b,p.sortBy,p.sortDirection)
    || (p.secondarySort ? compare(a,b,p.secondarySort,p.secondaryDirection) : 0)
    || collator.compare(a.title || '', b.title || '') || collator.compare(a.key,b.key))
  return { items: result, counts }
}

export function chunkTargets<T>(items: T[], size = 20): T[][] {
  if (!Number.isInteger(size) || size < 1 || size > 200) throw new Error('批次大小须为 1–200')
  const chunks: T[][] = []
  for (let i = 0; i < items.length; i += size) chunks.push(items.slice(i, i + size))
  return chunks
}
