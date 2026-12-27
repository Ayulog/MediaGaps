import type { CatalogItem } from './catalog'

const DB_NAME = 'mediagaps-preview-v1'
const MAX_BYTES = 250000
const MAX_AGE_MS = 6 * 60 * 60 * 1000

export function isVirtualOrigin(location: Location) {
  return location.hostname === 'plugin-shell.moviepilot.local' || location.protocol === 'mp-plugin:'
}

function previewKey(identity: string | null, scopeId?: string) {
  if (!identity) return null
  if (!isVirtualOrigin(window.location)) return identity
  return scopeId ? JSON.stringify([identity, scopeId]) : null
}

function database(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1)
    request.onupgradeneeded = () => request.result.createObjectStore('previews')
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
}

export async function readCatalogPreview(identity: string | null, scopeId?: string): Promise<CatalogItem | null> {
  const scope = previewKey(identity, scopeId)
  if (!scope || typeof indexedDB === 'undefined') return null
  let db: IDBDatabase | undefined
  try {
    db = await database()
    const result = await new Promise<any>((resolve, reject) => {
      const request = db!.transaction('previews', 'readonly').objectStore('previews').get(scope)
      request.onsuccess = () => resolve(request.result)
      request.onerror = () => reject(request.error)
    })
    if (!result || result.version !== 1 || Date.now() - result.savedAt > MAX_AGE_MS || !Array.isArray(result.catalog?.items)) return null
    if (isVirtualOrigin(window.location) && result.catalog.scope_id !== scopeId) return null
    return { ...result.catalog, preview: true, preview_saved_at: result.savedAt }
  } catch { return null } finally { db?.close() }
}

export async function writeCatalogPreview(identity: string | null, catalog: CatalogItem) {
  const scope = previewKey(identity, catalog.scope_id)
  if (!scope || typeof indexedDB === 'undefined' || !catalog.report) return
  let db: IDBDatabase | undefined
  try {
    const items: CatalogItem[] = []
    const report = Object.fromEntries(['generation', 'observed_at', 'metadata_complete', 'coverage', 'progress']
      .filter(key => catalog.report[key] !== undefined).map(key => [key, catalog.report[key]]))
    const record = {
      version: 1, savedAt: Date.now(),
      catalog: { scope_id: catalog.scope_id, generation: catalog.generation, report, summary: catalog.summary,
        libraries: Array.isArray(catalog.libraries) ? catalog.libraries : [],
        coverage: catalog.coverage, items, preview_total: (catalog.items || []).length },
    }
    let bytes = new Blob([JSON.stringify(record)]).size
    for (const item of (catalog.items || []).slice(0, 80)) {
      const size = new Blob([JSON.stringify(item)]).size
      if (bytes + size + 1 > MAX_BYTES) break
      items.push(item); bytes += size + 1
    }
    if (!items.length || bytes > MAX_BYTES) return
    db = await database()
    await new Promise<void>((resolve, reject) => {
      const tx = db!.transaction('previews', 'readwrite')
      tx.objectStore('previews').put(record, scope)
      tx.oncomplete = () => resolve()
      tx.onerror = () => reject(tx.error)
    })
  } catch { /* A blocked or full browser cache must never delay the authoritative report. */ }
  finally { db?.close() }
}
