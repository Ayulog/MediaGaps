import assert from 'node:assert/strict'
import { test } from 'node:test'
import { DEFAULT_PREFERENCES, normalizePreferences, prepareCatalog, queryCatalog, collectTargets,
  chunkTargets, singleMovieCard, subscriptionState, parseSearchQuery, formatCatalogCsv } from '../src/catalog.ts'
import { taskKindLabel, taskPhase, taskProgress, isSubscriptionActiveState, diagnosticSummary, missingText, seasonLabel, numberingConflictBadge } from '../src/formatters.ts'
import { pinyinTokens } from '../src/pinyin.ts'
import { client, PluginApiError } from '../src/api.ts'
import { createRefreshCoordinator } from '../src/refresh-coordinator.ts'
import { mpPosterUrl, posterSettings, posterUrl, readHostPresentation, withPresentation } from '../src/presentation.ts'

test('running MoviePilot can hydrate posters and votes before the plugin backend reloads', async () => {
  const row = { media_id:'14620', poster_path:'/a.jpg', vote_average:5, vote_count:1052 }
  for (const value of [[row], {success:true, data:[row]}, {data:{success:true, data:[row]}}]) {
    const api = { get: async path => {
      assert.equal(path, 'tmdb/collection/52749?page=1&count=100')
      return value
    } }
    assert.deepEqual(await readHostPresentation(api, 'collection:52749'), {
      'movie:14620':{poster:'/a.jpg', vote_average:5, vote_count:1052} })
  }
})

test('MoviePilot absolute and TMDB relative posters use the same thumbnail without accepting other origins', () => {
  const expected = 'https://image.tmdb.org/t/p/w500/sample.jpg'
  for (const path of ['/sample.jpg', '/t/p/w500/sample.jpg', 'https://image.tmdb.org/t/p/original/sample.jpg'])
    assert.equal(posterUrl(path), expected)
  for (const path of [null, '//other.test/x.jpg', 'https://other.test/t/p/original/x.jpg', '/../x.jpg'])
    assert.equal(posterUrl(path), undefined)
  const entries = {'movie:102': {poster:'/sample.jpg', vote_average:6.25, vote_count:12}}
  const original = [collection()]
  const [group] = withPresentation(original, entries)
  assert.equal(group.movies[0].vote_average, undefined)
  assert.equal(group.movies[1].vote_average, 6.25)
  assert.equal(original[0].movies[1].poster, undefined)
})

test('uses MP cache for either setting and retains the exact sized URL in the cache key', () => {
  const settings = posterSettings({ data: { GLOBAL_IMAGE_CACHE: true, TMDB_IMAGE_DOMAIN: 'img.example.org' } })
  assert.equal(posterUrl('/a.jpg', settings.domain), 'https://img.example.org/t/p/w500/a.jpg')
  const source = posterUrl('https://img.example.org/t/p/w185/a.jpg', settings.domain)
  assert.equal(source, 'https://img.example.org/t/p/w185/a.jpg')
  assert.equal(mpPosterUrl(source, settings), '/api/v1/system/cache/image?url=' + encodeURIComponent(source))
  assert.equal(mpPosterUrl(source, posterSettings()), '/api/v1/system/img/1?imgurl=' + encodeURIComponent(source) + '&cache=true')
  assert.equal(posterSettings({ TMDB_IMAGE_DOMAIN:'other.test/path' }).domain, 'image.tmdb.org')
})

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

test('ratings, votes, year and member search restrict the same collection actions', () => {
  const base = prepareCatalog([collection([
    film(1,'missing',{title:'系列 1',year:2024,vote_average:8.2,vote_count:501}),
    film(2,'owned',{title:'系列 2',year:2023,vote_average:9,vote_count:100}),
    film(3,'missing',{title:'系列 3',year:2020,vote_average:9,vote_count:800}),
    film(4,'missing',{title:'系列 4',year:2024,vote_average:9,vote_count:10}),
  ])])
  const result = queryCatalog(base,prefs({searchQuery:'系列',ratingMin:8,votesMin:100,yearMin:2022}))
  const card = result.items[0]
  assert.equal(card.totalMovies,4)
  assert.equal(card.summary.expected,2)
  assert.equal(card.summary.missing,1)
  assert.deepEqual(collectTargets([card]).map(x=>x.media_id),['1'])
  assert.deepEqual(collectTargets([card],true).map(x=>x.media_id),['2'])
  assert.equal(queryCatalog(base,prefs({searchQuery:'系列 3',yearMin:2022})).items.length,0)
})

test('rating ties use the requested secondary field and unknowns stay last both ways', () => {
  const base = prepareCatalog([season(1,1,{vote_average:8,vote_count:5,year:2022}),
    season(2,1,{vote_average:8,vote_count:7,year:2025}),season(3,1,{vote_average:0,vote_count:0})])
  for (const order of ['asc','desc']) {
    const result=queryCatalog(base,prefs({sortBy:'rating',sortDirection:order,secondarySort:'year',secondaryDirection:'desc'}))
    assert.deepEqual(result.items.map(x=>x.media_id),['2','1','3'])
  }
  assert.deepEqual(queryCatalog(base,prefs({unratedOnly:true})).items.map(x=>x.media_id),['3'])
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

test('pinyin, original_title, multi-term AND and -exclude search work across titles and collections', () => {
  const py = pinyinTokens('流浪地球')
  assert.ok(py.includes('liulangdiqiu'))
  assert.ok(py.includes('lldq'))
  assert.ok(pinyinTokens('长安十二时辰').includes('changan'))
  assert.ok(pinyinTokens('哪吒之魔童降世').includes('nezha') || pinyinTokens('哪吒之魔童降世').includes('nazha'))
  assert.ok(pinyinTokens('蝙蝠侠').includes('bianfuxia'))
  assert.ok(pinyinTokens('狂飙').includes('kuangbiao'))

  assert.deepEqual(parseSearchQuery('  漫威   2024  -黑豹  -预告 '), {
    include: ['漫威', '2024'],
    exclude: ['黑豹', '预告'],
  })

  const c1 = {
    ...collection([
      film(201, 'missing', { title: '流浪地球', original_title: 'The Wandering Earth', year: 2019 }),
      film(202, 'missing', { title: '流浪地球2', original_title: 'The Wandering Earth II', year: 2023 }),
    ]),
    key: 'collection:900', title: '流浪地球系列', library_ids: ['lib-movies'],
  }
  const tv1 = season(301, 1, {
    title: '绝命毒师', original_title: 'Breaking Bad', library_ids: ['lib-tv'],
    summary: { expected: 7, owned: 5, missing: 2, unverified: 0, future: 0, completion: 5 / 7 },
  })
  const tv2 = season(302, 1, {
    title: '三体', original_title: '3 Body Problem', library_ids: ['lib-tv'],
    summary: { expected: 8, owned: 8, missing: 0, unverified: 0, future: 2, completion: 1 },
    actionable_targets: [],
  })
  const base = prepareCatalog([c1, tv1, tv2])

  // Initials & full pinyin
  assert.deepEqual(queryCatalog(base, prefs({ searchQuery: 'lldq' })).items.map(x => x.key), ['collection:900'])
  assert.deepEqual(queryCatalog(base, prefs({ searchQuery: 'juemingdushi' })).items.map(x => x.key), ['tv:301:1'])
  assert.deepEqual(queryCatalog(base, prefs({ searchQuery: 'jmds' })).items.map(x => x.key), ['tv:301:1'])
  // Original English title
  assert.deepEqual(queryCatalog(base, prefs({ searchQuery: 'breaking bad' })).items.map(x => x.key), ['tv:301:1'])
  assert.deepEqual(queryCatalog(base, prefs({ searchQuery: 'wandering earth' })).items.map(x => x.key), ['collection:900'])
  // Multi-keyword AND + -exclude narrows collection members without discarding sibling films
  const narrowed = queryCatalog(base, prefs({ searchQuery: '流浪地球 -2023' }))
  assert.equal(narrowed.items.length, 1)
  assert.deepEqual(narrowed.items[0].movies.map(m => m.media_id), ['201'])
  // -exclude matching collection name drops whole collection
  assert.equal(queryCatalog(base, prefs({ searchQuery: '-流浪地球' })).items.length, 2)
  // Emby library filter
  assert.deepEqual(queryCatalog(base, prefs({ libraryFilter: 'lib-movies' })).items.map(x => x.key), ['collection:900'])
  assert.deepEqual(queryCatalog(base, prefs({ libraryFilter: 'lib-tv' })).items.map(x => x.key).sort(), ['tv:301:1', 'tv:302:1'])
  // Future status filter & counts: hidden when includeUpcoming is false (default), shown & merged when true
  const histFuture = queryCatalog(base, prefs({ statusFilter: 'future' }))
  assert.equal(histFuture.counts.future, 0)
  const baseWithUpcoming = prepareCatalog([c1, tv1, tv2], 'all', true, true)
  const futureRes = queryCatalog(baseWithUpcoming, prefs({ statusFilter: 'future', includeUpcoming: true }))
  assert.equal(futureRes.counts.future, 1)
  assert.deepEqual(futureRes.items.map(x => x.key), ['tv:302:1'])
  // Preferences normalization keeps future when includeUpcoming=true, resets to actionable when false
  const norm = normalizePreferences({ statusFilter: 'future', libraryFilter: 'lib-movies', includeUpcoming: true })
  assert.equal(norm.statusFilter, 'future')
  assert.equal(norm.libraryFilter, 'lib-movies')
  assert.equal(norm.includeUpcoming, true)
  const normOff = normalizePreferences({ statusFilter: 'future', includeUpcoming: false })
  assert.equal(normOff.statusFilter, 'actionable')
  assert.equal(normOff.includeUpcoming, false)
})

test('includeUpcoming toggle hides upcoming by default and merges upcoming into actionable gaps when enabled', () => {
  const mixedCollection = {
    key: 'collection:88', title: '科幻三部曲', media_type: 'movie', media_source: 'themoviedb', media_id: '10', year: 2020,
    movies: [
      film(10, 'owned', { title: '科幻1', year: 2020 }),
      film(11, 'missing', { title: '科幻2', year: 2022 }),
      film(12, 'unverified', { title: '科幻3', year: 2027, eligibility: 'future', date: '2027-05-01' }),
      film(13, 'unverified', { title: '科幻4', year: null, eligibility: 'unknown_date', date: null }),
    ],
    summary: { expected: 2, owned: 1, missing: 1, unverified: 0, future: 1, unknown_date: 1, completion: 0.5 },
    actionable_targets: [film(11, 'missing', { title: '科幻2', year: 2022 })],
    future_actionable_targets: [film(12, 'unverified', { title: '科幻3', year: 2027, eligibility: 'future' })],
  }
  const pureFutureMovie = {
    key: 'movie:99', title: '纯未上映电影', media_type: 'movie', media_source: 'themoviedb', media_id: '99', year: 2028,
    movies: [film(99, 'unverified', { title: '纯未上映电影', year: 2028, eligibility: 'future', date: '2028-01-01' })],
    summary: { expected: 0, owned: 0, missing: 0, unverified: 0, future: 1, completion: null },
    actionable_targets: [],
    future_actionable_targets: [film(99, 'unverified', { title: '纯未上映电影', year: 2028, eligibility: 'future' })],
  }
  const pureFutureSeason = season(77, 2, {
    title: '连载剧',
    summary: { expected: 0, owned: 0, missing: 0, unverified: 0, future: 8, completion: null },
    actionable_targets: [],
    future_actionable_targets: [{ key: 'tv:77:2', media_source: 'themoviedb', media_type: 'tv', media_id: '77', season: 2, title: '连载剧' }],
  })

  // Default (includeUpcoming = false): pure-future items hidden; collection hides future movie & only submits historical gap
  const histPrepared = prepareCatalog([mixedCollection, pureFutureMovie, pureFutureSeason], 'all', true, false)
  assert.deepEqual(histPrepared.map(x => x.key), ['collection:88'])
  assert.equal(histPrepared[0].summary.future, 0)
  assert.deepEqual(histPrepared[0].movies.map(m => m.media_id), ['10', '11', '13'])
  assert.deepEqual(collectTargets(histPrepared, false, false).map(t => t.media_id), ['11'])

  // Enabled (includeUpcoming = true): pure-future items shown & merged into actionable / all_gaps / collectTargets; unknown_date excluded
  const upPrepared = prepareCatalog([mixedCollection, pureFutureMovie, pureFutureSeason], 'all', true, true)
  const upQuery = queryCatalog(upPrepared, prefs({ statusFilter: 'actionable', includeUpcoming: true }))
  assert.equal(upQuery.counts.actionable, 3)
  assert.equal(upQuery.counts.all_gaps, 3)
  assert.equal(upQuery.counts.future, 3)
  assert.deepEqual(collectTargets(upQuery.items, false, true).map(t => t.media_id).sort(), ['11', '12', '77', '99'])
})

test('formatters handle dirty_step, library_retries objects without [object Object], and subscription state', () => {
  assert.equal(taskKindLabel('metadata_retry'), '元数据重试')
  assert.equal(taskKindLabel('report_rebuild'), '重算报告')
  assert.equal(taskPhase({ phase: 'dirty_step' }), '更新变更目标')
  assert.equal(taskPhase({ phase: 'dirty_finish' }), '汇总增量报告')
  assert.equal(taskPhase({ phase: 'poll_done' }), '完成变更轮询')
  assert.equal(taskProgress({ phase: 'dirty_step', dirty_done: 3, dirty_count: 8 }), '已处理 3 / 8 个变更')

  const emptyRetryText = taskProgress({
    phase: 'recheck_inventory', offset: 100, total: 200,
    libraries: [{ id: 'lib1' }], library_index: 0, library_retries: {},
  })
  assert.equal(emptyRetryText, '当前库 100 / 200')
  assert.ok(!emptyRetryText.includes('[object Object]'))

  const withRetryText = taskProgress({
    phase: 'recheck_inventory', offset: 100, total: 200,
    libraries: [{ id: 'lib1' }], library_index: 0, library_retries: { lib1: 2 },
  })
  assert.equal(withRetryText, '当前库 100 / 200 · 库重试 2')

  assert.equal(isSubscriptionActiveState('R'), true)
  assert.equal(isSubscriptionActiveState('订阅中'), true)
  assert.equal(isSubscriptionActiveState('S'), false)
  assert.equal(isSubscriptionActiveState('已暂停'), false)
})

test('withPresentation preserves unchanged references, prepareCatalog caches items, and CSV exports safely', () => {
  const s1 = season(10, 1, { title: '绝命毒师' })
  const s2 = season(11, 1, { title: '=HYPERLINK("http://evil")' })
  const unchanged = withPresentation([s1, s2], { 'tv:10': { poster: '/p10.jpg', vote_average: 9.1, vote_count: 100 } })
  assert.notEqual(unchanged[0], s1)
  assert.equal(unchanged[1], s2)

  const preparedA = prepareCatalog([s1, s2], 'all', true)
  const preparedB = prepareCatalog([s1, s2], 'all', true)
  assert.equal(preparedA[0], preparedB[0])
  assert.equal(preparedA[1], preparedB[1])

  const csv = formatCatalogCsv(preparedA)
  assert.ok(csv.startsWith('\uFEFF类型,标题,原名,年份,季,'))
  assert.ok(csv.includes('绝命毒师'))
  assert.ok(csv.includes("'=HYPERLINK"))
})

test('aggregateSeasons keeps verified completion across future seasons, blocks stale groups, and formats diagnostics', () => {
  const mixed = prepareCatalog([
    season(50, 1, { summary: { expected: 10, owned: 10, missing: 0, unverified: 0, future: 0, completion: 1 } }),
    season(50, 2, { summary: { expected: 0, owned: 0, missing: 0, unverified: 0, future: 8, completion: null }, actionable_targets: [] }),
  ], 'tv', true, true)[0]
  assert.equal(mixed.summary.completion, 1)

  const stale = prepareCatalog([
    season(51, 1, { metadata_stale: true, summary: { expected: 10, owned: 10, missing: 0, unverified: 0, future: 0, completion: null } }),
    season(51, 2, { summary: { expected: 0, owned: 0, missing: 0, unverified: 0, future: 4, completion: null } }),
  ], 'tv', true, true)[0]
  assert.equal(stale.summary.completion, null)

  assert.equal(
    diagnosticSummary(['SEASON_NOT_IN_TMDB', 'NUMBERING_SUSPECT', 'SEASON_NOT_IN_TMDB', 'TARGET_RECHECK_REQUIRED']),
    '季号与 TMDB 不符、季集编号异常、待复查确认',
  )
})

test('audit fixes: multi-polyphone cross combinations, syllable boundaries, standalone dash, and year vs ID search', () => {
  // 1. Dual-polyphone cross combinations (传 chuan/zhuan + 乐 le/yue; 重 zhong/chong + 长 chang/zhang; 着 zhe/zhao/zhuo)
  const pyCross = pinyinTokens('传世乐章')
  assert.ok(pyCross.includes('chuanshiyuezhang'))
  assert.ok(pyCross.includes('csyz'))
  assert.ok(pinyinTokens('执着').includes('zhizhuo'))
  assert.ok(pinyinTokens('SpiderMan平行宇宙').includes('spxyz'))

  // 2. Standalone '-' and ' - ' separator must not turn into a literal required '-' token
  assert.deepEqual(parseSearchQuery('-'), { include: [], exclude: [] })
  assert.deepEqual(parseSearchQuery('蜘蛛侠 - 英雄无归'), { include: ['蜘蛛侠', '英雄无归'], exclude: [] })

  // 3. Syllable-boundary matching & year-vs-ID isolation
  const items = prepareCatalog([
    season(120245, 1, { title: '长安十二时辰', original_title: 'The Longest Day', year: 2019 }),
    season(808, 1, { title: '传世乐章', original_title: 'Symphony', year: 2024 }),
    season(809, 1, { title: '勇敢的心', original_title: 'Braveheart', year: 1995 }),
  ])

  // 'gan' matches 勇敢的心 (yong-gan-de-xin) at syllable start, NOT 长安 (chang-an) across syllable boundary!
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: 'gan' })).items.map(x => x.media_id), ['809'])
  // '-gan' excludes 勇敢的心 without falsely excluding 长安十二时辰!
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: '-gan' })).items.map(x => x.media_id).sort(), ['120245', '808'])
  // Cross-polyphone query matches 传世乐章
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: 'chuanshiyue' })).items.map(x => x.media_id), ['808'])
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: 'csyz' })).items.map(x => x.media_id), ['808'])
  // Searching year '2024' matches ONLY the 2024 item (808), NOT media_id '120245' from 2019!
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: '2024' })).items.map(x => x.media_id), ['808'])
  // Typing '长安 - ' keeps matching 长安十二时辰 instead of wiping results
  assert.deepEqual(queryCatalog(items, prefs({ searchQuery: '长安 - ' })).items.map(x => x.media_id), ['120245'])
})

test('v0.5.5 storage_pending filter, multi-season aggregation, missingText, and storage_verify phase formatting', () => {
  const s1 = season(31911, 1, {
    title: '钢之炼金术师 FA',
    summary: { expected: 3, owned: 1, missing: 1, unverified: 1, future: 0, completion: null },
    missing_episodes: [3],
    storage_pending_episodes: [2],
    storage_pending_count: 1,
    storage_sync_state: 'pending',
  })
  const s2 = season(31911, 2, {
    title: '钢之炼金术师 FA',
    summary: { expected: 2, owned: 1, missing: 0, unverified: 1, future: 0, completion: null },
    missing_episodes: [],
    storage_pending_episodes: [2],
    storage_pending_count: 1,
    storage_sync_state: 'timeout',
    actionable_targets: [],
  })
  const plainMissing = season(40000, 1, {
    title: '普通缺口剧',
    summary: { expected: 2, owned: 1, missing: 1, unverified: 0, future: 0, completion: 0.5 },
    missing_episodes: [2],
    storage_pending_count: 0,
  })
  const prepared = prepareCatalog([s1, s2, plainMissing], 'tv', true)
  const fma = prepared.find(x => x.media_id === '31911')
  assert.equal(fma.storage_pending_count, 2)
  assert.equal(fma.storage_sync_state, 'timeout')
  assert.ok(missingText(s1).includes('存储已有待入库 1 集：E02'))
  assert.ok(missingText(fma).includes('待入库1'))

  const filtered = queryCatalog(prepared, prefs({ statusFilter: 'all', gapFilter: 'storage_pending' }))
  assert.deepEqual(filtered.items.map(x => x.media_id), ['31911'])

  assert.equal(taskPhase({ phase: 'storage_verify' }), '核验网盘存储')
  assert.equal(taskProgress({ phase: 'storage_verify', storage_done: 4, storage_total: 10 }), '已核对 4 / 10 个目标')
  assert.equal(
    diagnosticSummary(['STORAGE_PRESENT_PENDING_SYNC', 'STORAGE_SYNC_TIMEOUT', 'STORAGE_VERIFY_PENDING']),
    '网盘已有，待同步入库、网盘已有，同步入库超时、网盘核验待重试',
  )
})

test('v0.5.8 numbering_conflict filter, batch skip, distinctive season_name search and formatting', () => {
  const hxS1 = season(75095, 1, {
    title: '河西走廊',
    summary: { expected: 10, owned: 10, missing: 0, unverified: 0, completion: 1 },
    actionable_targets: [],
  })
  const hxS2 = season(75095, 2, {
    title: '河西走廊',
    season_name: '河西走廊之嘉峪关',
    season_name_standalone: true,
    season_overview: '《河西走廊之嘉峪关》作为纪录片《河西走廊》续篇之一。',
    summary: { expected: 6, owned: 0, missing: 6, unverified: 0, completion: 0 },
    missing_episodes: [1, 2, 3, 4, 5, 6],
  })
  const bleachConflict = {
    codes: ['SEASON_NOT_IN_TMDB'],
    extra_seasons: [3, 4],
    overflow_seasons: [],
    summary: '本地存在当前 TMDB 版本未定义的 S03、S04（疑似分季体系不一致）',
  }
  const bleachS2 = season(30984, 2, {
    title: '死神',
    season_name: '千年血战篇',
    numbering_conflict: bleachConflict,
    summary: { expected: 50, owned: 13, missing: 0, unverified: 37, completion: null },
    unverified_episodes: [14, 15],
  })

  const prepared = prepareCatalog([hxS1, hxS2, bleachS2], 'tv', true)
  const hxCard = prepared.find(x => x.media_id === '75095')
  const bleachCard = prepared.find(x => x.media_id === '30984')

  // Pinyin & Chinese search matches distinctive season_name ('嘉峪关' / 'jyg')
  assert.deepEqual(queryCatalog(prepared, prefs({ searchQuery: '嘉峪关' })).items.map(x => x.media_id), ['75095'])
  assert.deepEqual(queryCatalog(prepared, prefs({ searchQuery: 'jyg' })).items.map(x => x.media_id), ['75095'])

  // gapFilter = 'numbering_conflict' isolates Bleach only
  assert.deepEqual(queryCatalog(prepared, prefs({ gapFilter: 'numbering_conflict' })).items.map(x => x.media_id), ['30984'])

  // Batch fill with skipNumberingConflict=true skips Bleach while keeping Hexi Corridor
  assert.deepEqual(collectTargets([hxCard, bleachCard], false, false, true).map(t => t.media_id), ['75095'])
  // Explicit single-card fill (skipNumberingConflict=false) still allows Bleach after confirmation
  assert.deepEqual(collectTargets([bleachCard], false, false, false).map(t => t.media_id), ['30984'])

  // Formatters & CSV expose season_name and conflict badge
  assert.equal(seasonLabel(hxS2), '第 2 季 · 河西走廊之嘉峪关')
  assert.ok(missingText(hxCard).includes('S02「河西走廊之嘉峪关」'))
  assert.equal(numberingConflictBadge(bleachCard)?.text, '季号错位')
  assert.ok(formatCatalogCsv([hxCard, bleachCard]).includes('河西走廊之嘉峪关'))
  assert.ok(formatCatalogCsv([hxCard, bleachCard]).includes('[季号错位]'))
})
