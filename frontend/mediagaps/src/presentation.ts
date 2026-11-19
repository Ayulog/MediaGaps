import type { CatalogItem } from './catalog.ts'

export type PosterSettings = { domain: string; globalCache: boolean }
const tmdbDomain = 'image.tmdb.org'

export function posterSettings(response?: any): PosterSettings {
  const data = response?.data?.data ?? response?.data ?? response
  const domain = String(data?.TMDB_IMAGE_DOMAIN || '').trim().toLowerCase()
  return {
    domain: /^(?:[a-z0-9-]+\.)+[a-z0-9-]+(?::[0-9]{1,5})?$/.test(domain) ? domain : tmdbDomain,
    globalCache: data?.GLOBAL_IMAGE_CACHE === true,
  }
}

export function posterUrl(value: unknown, domain = tmdbDomain): string | undefined {
  if (typeof value !== 'string') return
  const match = /^(?:(https?):\/\/([a-z0-9.:-]+))?(?:\/t\/p\/(original|w\d+))?\/([a-z0-9_-]+\.(?:jpe?g|png|webp))$/i.exec(value.trim())
  if (!match) return
  const [, scheme, host, size, file] = match
  if (host && host.toLowerCase() !== domain && host.toLowerCase() !== tmdbDomain) return
  // MP's media card uses w500 for original posters and preserves explicitly sized URLs.
  return `${scheme || 'https'}://${host?.toLowerCase() || domain}/t/p/${size && size !== 'original' ? size : 'w500'}/${file}`
}

export function mpPosterUrl(source: string, settings: PosterSettings): string {
  const url = encodeURIComponent(source)
  return settings.globalCache ? '/api/v1/system/cache/image?url=' + url :
    '/api/v1/system/img/1?imgurl=' + url + '&cache=true'
}

export type Artwork = {
  poster?: string | null
  vote_average?: number | null
  vote_count?: number | null
  original_title?: string | null
}
export type Presentation = Record<string, Artwork>

/** A mounted older scanner can finish its current report while its page uses MP's native reads. */
export async function readHostPresentation(api: any, group: string): Promise<Presentation> {
  const match = /^(movie|collection|tv):([1-9]\d*)(?::\d+)?$/.exec(group)
  if (!match) return {}
  const [, kind, id] = match
  const result: Presentation = {}
  const size = 100
  for (let page = 1; ; page++) {
    const path = kind === 'collection' ? `tmdb/collection/${id}?page=${page}&count=${size}` :
      `media/${id}?media_source=themoviedb&type_name=${kind}`
    const received = await api.get(path, { timeout: 15000 })
    const raw = typeof received?.data?.success === 'boolean' ? received.data : received
    if (!raw || raw.success === false) throw new Error('TMDB 暂时无法读取')
    const payload = raw.data ?? raw
    const rows = Array.isArray(payload) ? payload : [payload]
    let added = 0
    for (const row of rows) {
      if (row.media_source && row.media_source !== 'themoviedb') continue
      const mediaId = String(row.tmdb_id || row.media_id || '')
      if (!/^\d+$/.test(mediaId) || (kind !== 'collection' && mediaId !== id)) continue
      const key = (kind === 'tv' ? 'tv:' : 'movie:') + mediaId
      if (!(key in result)) added++
      const entry: Artwork = { poster: row.poster_path, vote_average: row.vote_average, vote_count: row.vote_count }
      const original = row.original_title || row.original_name
      if (original) entry.original_title = original
      result[key] = entry
    }
    if (kind !== 'collection' || rows.length < size || !added) return result
  }
}

function identity(row: CatalogItem) {
  return (row.media_source || 'themoviedb') === 'themoviedb' ? `${row.media_type}:${row.media_id}` : ''
}

export function withPresentation(groups: CatalogItem[], entries: Presentation): CatalogItem[] {
  function fill(row: CatalogItem) {
    const meta = entries[identity(row)]
    if (!meta) return row
    const reported = row.vote_average != null || row.vote_count != null
    const next: CatalogItem = {
      ...row,
      poster: row.poster || meta.poster,
      vote_average: reported ? row.vote_average : meta.vote_average,
      vote_count: reported ? row.vote_count : meta.vote_count,
    }
    if (!row.original_title && meta.original_title) next.original_title = meta.original_title
    return next
  }
  return groups.map(group => {
    if (group.media_type === 'tv') return fill(group)
    const movies = (group.movies || []).map((row: CatalogItem) => {
      const movie = fill(row)
      return !movie.poster && group.key?.startsWith('movie:') ? { ...movie, poster: group.poster } : movie
    })
    return { ...group, movies, poster: group.poster || movies.find((m: CatalogItem) => m.poster)?.poster }
  })
}

export function needsPresentation(card: CatalogItem, entries: Presentation, domain?: string) {
  const rows = card.media_type === 'tv' ? [card] : card.movies || []
  return rows.some((r: CatalogItem) => identity(r) && !entries[identity(r)] &&
    (r.vote_count == null && r.vote_average == null || !posterUrl(r.poster, domain)))
}
