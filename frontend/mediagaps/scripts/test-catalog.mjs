import assert from 'node:assert/strict'
import { test } from 'node:test'
import { DEFAULT_PREFERENCES, normalizePreferences, prepareCatalog, queryCatalog, collectTargets,
  chunkTargets, singleMovieCard, subscriptionState } from '../src/catalog.ts'
import { client, PluginApiError } from '../src/api.ts'
import { createRefreshCoordinator } from '../src/refresh-coordinator.ts'

const prefs = extra => normalizePreferences({ ...DEFAULT_PREFERENCES, statusFilter: 'all', ...extra })
const season = (id, n, overrides = {}) => ({
  key: `tv:${id}:${n}`, media_source: 'themoviedb', media_type: 'tv', media_id: String(id), season: n,
  title: `剧集${id}`, year: 2024, subscription_ids: [], covered: false,
  summary: { expected: 10, owned: 8, missing: 2, unverified: 0, completion: .8 },
  actionable_targets: [{ key: `tv:${id}:${n}`, media_source: 'themoviedb', media_type: 'tv', media_id: String(id), season: n, title: `剧集${id}` }],
  ...overrides,
})
const film = (id, state = 'missing', extra = {}) => ({
  key: `themoviedb:movie:${id}`, media_source: 'themoviedb', media_type: 'movie', media_id: String(id),
  title: `电影${id}`, year: 2020, inventory_state: state, eligibility: 'eligible', subscription_ids: [], ...extra,
})
const collection = (movies = [film(101, 'owned'), film(102), film(103)]) => ({
  key: 'collection:777', title: '三部曲', media_type: 'movie', media_source: 'themoviedb', media_id: '101', year: 2020,
  movies, summary: { expected: 3, owned: 1, missing: 2, unverified: 0, completion: 1 / 3 },
  actionable_targets: movies.filter(m => m.inventory_state === 'missing' && !m.ignored),
})

test('merged status counts and displayed items use the same unit', () => {
  const base = prepareCatalog([season(1, 1), season(1, 2), season(2, 1)], 'all', true)
  const result = queryCatalog(base, prefs({ statusFilter: 'actionable' }))
  assert.equal(result.counts.actionable, 2)
  assert.equal(result.items.length, 2)
  assert.equal(result.items.find(x => x.media_id === '1').summary.missing, 4)
  const ungrouped = queryCatalog(prepareCatalog([season(1, 1), season(1, 2)], 'tv', false), prefs())
  assert.equal(ungrouped.counts.all, 2)
})

test('natural season order and known completion are preserved in merged TV cards', () => {
  const group = prepareCatalog([season(1, 10), season(1, 2)], 'tv', true)[0]
  assert.deepEqual(group.seasons.map(x => x.season), [2, 10])
  assert.equal(group.summary.completion, .8)
  const uncertain = prepareCatalog([season(1, 1), season(1, 2, { summary: { expected: 10, owned: 8, unverified: 2, missing: 0, completion: null } })], 'tv', true)[0]
  assert.equal(uncertain.summary.completion, null)
})

test('movie mode projects actual films, preserving their IDs and single-film targets', () => {
  const result = queryCatalog(prepareCatalog([collection(), season(1, 1)], 'movie'), prefs())
  assert.equal(result.items.length, 3)
  assert.deepEqual(result.items.map(x => x.media_id).sort(), ['101', '102', '103'])
  assert.deepEqual(collectTargets([result.items.find(x => x.media_id === '102')]).map(t => t.media_id), ['102'])
  assert.equal(result.items.find(x => x.media_id === '101').summary.completion, 1)
  assert.equal(prepareCatalog([collection(), season(1, 1)], 'collection').length, 1)
})

test('single-film native fallback never carries inherited collection targets', () => {
  const card = singleMovieCard({ ...collection(), ...film(102) })
  assert.deepEqual(collectTargets([card]).map(t => t.media_id), ['102'])
})

test('fill gaps never fabricates targets for a complete season or fully covered card', () => {
  const complete = season(1, 1, { summary: { expected: 10, owned: 10, missing: 0, unverified: 0, completion: 1 }, actionable_targets: [] })
  assert.deepEqual(collectTargets([complete]), [])
  assert.equal(collectTargets([complete], true).length, 1)
  const onlyMissing = season(2, 1, { summary: { expected: 10, owned: 0, missing: 10, unverified: 0, completion: 0 } })
  assert.deepEqual(collectTargets([onlyMissing], true), [])
})

test('upgrade only selects owned, nonignored films', () => {
  const card = collection([film(101, 'owned'), film(102), film(103, 'owned', { ignored: true })])
  assert.deepEqual(collectTargets([card], true).map(t => t.media_id), ['101'])
})

test('search includes film titles and IDs, and case is ignored', () => {
  const base = prepareCatalog([collection([film(101, 'owned', { title: 'A Film' }), film(102)])])
  assert.equal(queryCatalog(base, prefs({ searchQuery: 'a FILM' })).items.length, 1)
  assert.equal(queryCatalog(base, prefs({ searchQuery: '102' })).items.length, 1)
})

test('advanced ranges filter combined card statistics and unknown completion is never zero', () => {
  const items = prepareCatalog([season(1, 1), season(2, 1, { year: 2018 }), season(3, 1, { summary: { expected: 10, owned: 0, missing: 0, unverified: 10, completion: null } })])
  assert.deepEqual(queryCatalog(items, prefs({ yearMin: 2020, completionMin: 70, completionMax: 90, missingMin: 2 })).items.map(x => x.media_id), ['1'])
  assert.equal(queryCatalog(items, prefs({ completionMax: 0 })).items.length, 0)
  assert.equal(queryCatalog(items, prefs({ yearMin: 2025, yearMax: 2020 })).items.length, 0)
})

test('confirmed/unverified filters do not turn uncertain seasons into definitely missing seasons', () => {
  const whole = season(1, 1, { summary: { expected: 10, owned: 0, missing: 10, unverified: 0, completion: 0 } })
  const uncertain = season(2, 1, { summary: { expected: 10, owned: 0, missing: 0, unverified: 10, completion: null } })
  const partial = season(3, 1)
  const base = prepareCatalog([whole, uncertain, partial], 'tv')
  assert.deepEqual(queryCatalog(base, prefs({ seasonGapFilter: 'whole' })).items.map(x => x.media_id), ['1'])
  assert.deepEqual(queryCatalog(base, prefs({ seasonGapFilter: 'partial' })).items.map(x => x.media_id), ['3'])
  assert.deepEqual(queryCatalog(base, prefs({ gapFilter: 'unverified' })).items.map(x => x.media_id), ['2'])
  assert.equal(queryCatalog(base, prefs({ gapFilter: 'confirmed' })).items.length, 2)
})

test('subscription coverage distinguishes none, partial and all', () => {
  const none = season(1, 1)
  const partial = season(2, 1, { subscription_ids: [7] })
  const full = season(3, 1, { subscription_ids: [8], covered: true, actionable_targets: [] })
  assert.deepEqual([none, partial, full].map(subscriptionState), ['none', 'partial', 'full'])
  const base = prepareCatalog([none, partial, full])
  assert.deepEqual(queryCatalog(base, prefs({ subscriptionFilter: 'partial' })).items.map(x => x.media_id), ['2'])
})

test('all requested numeric sorts support both directions; missing values sort last', () => {
  const rows = prepareCatalog([
    season(1, 1, { year: null, summary: { missing: 2, unverified: 0, expected: 5, owned: 3, completion: null } }),
    season(2, 1, { year: 2024, summary: { missing: 4, unverified: 2, expected: 10, owned: 4, completion: .4 } }),
    season(3, 1, { year: 2020, summary: { missing: 3, unverified: 1, expected: 10, owned: 6, completion: .6 } }),
  ])
  for (const field of ['missing', 'gaps', 'unverified']) {
    assert.deepEqual(queryCatalog(rows, prefs({ sortBy: field, sortDirection: 'asc' })).items.map(x => x.media_id), ['1', '3', '2'])
    assert.deepEqual(queryCatalog(rows, prefs({ sortBy: field, sortDirection: 'desc' })).items.map(x => x.media_id), ['2', '3', '1'])
  }
  assert.deepEqual(queryCatalog(rows, prefs({ sortBy: 'year', sortDirection: 'desc' })).items.map(x => x.media_id), ['2', '3', '1'])
  assert.deepEqual(queryCatalog(rows, prefs({ sortBy: 'year', sortDirection: 'asc' })).items.map(x => x.media_id), ['3', '2', '1'])
  assert.deepEqual(queryCatalog(rows, prefs({ sortBy: 'completion', sortDirection: 'desc' })).items.map(x => x.media_id), ['3', '2', '1'])
})

test('title sorting is natural and reversible', () => {
  const rows = prepareCatalog([season(10, 1), season(2, 1)])
  assert.deepEqual(queryCatalog(rows, prefs({ sortBy: 'title', sortDirection: 'asc' })).items.map(x => x.media_id), ['2', '10'])
  assert.deepEqual(queryCatalog(rows, prefs({ sortBy: 'title', sortDirection: 'desc' })).items.map(x => x.media_id), ['10', '2'])
})

test('201 targets split into valid batches without duplicates or omissions', () => {
  const source = Array.from({ length: 201 }, (_, i) => film(i + 1))
  const chunks = chunkTargets(source)
  assert.equal(chunks.length, 11)
  assert.equal(chunks.at(-1).length, 1)
  assert.ok(chunks.every(c => c.length <= 20))
  assert.deepEqual(chunks.flat(), source)
  assert.throws(() => chunkTargets(source, 201))
})

test('stored preferences tolerate invalid values and clearing numeric inputs', () => {
  const p = normalizePreferences({ yearMin: '', completionMax: 101, missingMin: -5, sortBy: 'invalid', sortDirection: 'invalid', groupTvSeasons: false })
  assert.equal(p.yearMin, null)
  assert.equal(p.completionMax, null)
  assert.equal(p.missingMin, null)
  assert.equal(p.sortBy, 'missing')
  assert.equal(p.sortDirection, 'desc')
  assert.equal(p.groupTvSeasons, false)
})

test('API read timeout always settles even when the host transport ignores AbortSignal', async () => {
  const request = client({ get: () => new Promise(() => {}), post: () => {} }, 'MediaGaps')
  await assert.rejects(request('get', 'reports/catalog', undefined, undefined, 15), e => e instanceof PluginApiError && e.code === 'REQUEST_TIMEOUT')
})

test('API preserves host method binding, envelope errors and idempotency headers', async () => {
  let options
  const api = {
    secretBinding: 'host', get() {},
    async post(_url, _body, config) {
      assert.equal(this.secretBinding, 'host'); options = config
      return { success: false, message: '报告不存在', data: { api_version: 1, code: 'REPORT_REQUIRED', result: null } }
    },
  }
  await assert.rejects(client(api, 'MediaGaps')('post', 'quick-subscribe', {}, 'request-1'), e => e.code === 'REPORT_REQUIRED' && e.message === '报告不存在')
  assert.equal(options.headers['Idempotency-Key'], 'request-1')
})

test('API rejects an unwrapped business-error envelope instead of treating null as success', async () => {
  const request = client({ get: async () => ({ api_version: 1, code: 'CAPABILITY_UNAVAILABLE', result: null }), post() {} }, 'MediaGaps')
  await assert.rejects(request('get', 'settings'), e => e.code === 'CAPABILITY_UNAVAILABLE')
})

const turn = () => new Promise(resolve => setImmediate(resolve))
test('mutation refresh waits for the in-flight GET then starts exactly one fresh read', async () => {
  const pending = []
  const coordinator = createRefreshCoordinator(() => new Promise(resolve => pending.push(resolve)), () => false)
  const first = coordinator.refresh()
  await turn()
  const mutation = coordinator.refresh(true, true)
  const duplicate = coordinator.refresh(true, true)
  assert.equal(pending.length, 1)
  assert.equal(mutation, duplicate)
  pending[0]()
  await turn()
  assert.equal(pending.length, 2)
  pending[1]()
  await Promise.all([first, mutation, duplicate])
  await turn()
  assert.equal(pending.length, 2)
})

test('a second mutation during the follow-up GET obtains a later authoritative read', async () => {
  const pending = []
  const coordinator = createRefreshCoordinator(() => new Promise(resolve => pending.push(resolve)), () => false)
  const first = coordinator.refresh()
  await turn()
  const second = coordinator.refresh(true, true)
  pending[0]()
  await turn()
  const third = coordinator.refresh(true, true)
  pending[1]()
  await turn()
  assert.equal(pending.length, 3)
  pending[2]()
  await Promise.all([first, second, third])
})

test('unmount prevents queued reads and future refreshes without an infinite queue', async () => {
  let disposed = false
  let reads = 0
  let finish
  const coordinator = createRefreshCoordinator(() => { reads += 1; return new Promise(resolve => { finish = resolve }) }, () => disposed)
  const first = coordinator.refresh()
  await turn()
  const followup = coordinator.refresh(true, true)
  disposed = true
  finish()
  await Promise.all([first, followup, coordinator.refresh(true, true)])
  assert.equal(reads, 1)
})
