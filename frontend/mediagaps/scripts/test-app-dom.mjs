/** Mount the real Vue SFC tree against an in-memory DOM and fake host transport.
 * No MoviePilot, external network, subscription writes, or browser paint.
 * Optional: --fixture /path/from/scripts/benchmark_catalog.py
 */
import assert from 'node:assert/strict'
import { readFile, writeFile, unlink } from 'node:fs/promises'
import { createRequire } from 'node:module'
import { fileURLToPath, pathToFileURL } from 'node:url'
import path from 'node:path'
import { Window } from 'happy-dom'
import { DEFAULT_PREFERENCES, prepareCatalog, queryCatalog } from '../src/catalog.ts'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const require = createRequire(path.join(root, 'package.json'))
const compiler = createRequire(require.resolve('vue'))('@vue/compiler-sfc')
const esbuild = createRequire(require.resolve('vite'))('esbuild')
const window = new Window({ url: 'https://mediagaps.test/' })
for (const name of ['window', 'document', 'Element', 'Node', 'HTMLElement', 'SVGElement',
  'HTMLDialogElement', 'MutationObserver', 'localStorage', 'Event', 'MouseEvent', 'KeyboardEvent']) {
  Object.defineProperty(globalThis, name, { configurable: true, writable: true,
    value: name === 'window' ? window : window[name] })
}
const { createApp, nextTick } = await import('vue')

const collectedStyles = []
let scopeCounter = 0
const vueSfcPlugin = {
  name: 'vue-sfc',
  setup(build) {
    build.onLoad({ filter: /\.vue$/ }, async args => {
      const source = await readFile(args.path, 'utf8')
      const { descriptor } = compiler.parse(source, { filename: args.path })
      const scopeId = `dom-${++scopeCounter}`
      const hasScoped = descriptor.styles.some(s => s.scoped)
      const compiled = compiler.compileScript(descriptor, {
        id: scopeId,
        inlineTemplate: true,
        templateOptions: { scoped: hasScoped },
      })
      for (const s of descriptor.styles) {
        collectedStyles.push(compiler.compileStyle({ source: s.content, id: `data-v-${scopeId}`, scoped: Boolean(s.scoped) }).code)
      }
      const contents = compiled.content + (hasScoped ? `\nexport const __scopeId = 'data-v-${scopeId}'\n` : '')
      return { contents, loader: 'ts', resolveDir: path.dirname(args.path) }
    })
  },
}

const filename = path.join(root, 'src/AppPage.vue')
const output = await esbuild.build({
  stdin: { contents: "export { default } from './AppPage.vue'; export { default as Config } from './Config.vue'", resolveDir: path.dirname(filename) },
  bundle: true, format: 'esm', platform: 'browser', external: ['vue'], write: false,
  plugins: [vueSfcPlugin],
})
const temporary = path.join(root, `.dom-test-AppPage-${process.pid}.mjs`)
await writeFile(temporary, output.outputFiles[0].text)
const { default: Component, Config } = await import(pathToFileURL(temporary).href)
const style = document.createElement('style')
style.textContent = collectedStyles.join('\n')
document.head.append(style)

function synthetic(count = 2590) {
  const items = Array.from({ length: count }, (_, index) => {
    const id = String(100000 + Math.floor(index / 2)), season = index % 2 + 1
    const target = { key: `tv:${id}:${season}`, media_source: 'themoviedb', media_type: 'tv', media_id: id,
      title: `示例剧集 ${id}`, season, year: 2000 + index % 26 }
    return { ...target, poster: null, ignored: false, covered: false, subscription_ids: [], subscriptions: [],
      library_ids: ['lib-tv'], missing_episodes: [8], unverified_episodes: [], future_episodes: [], movies: [],
      summary: { expected: 8, owned: 7, missing: 1, unverified: 0, future: 0, completion: .875, actionable: 1 },
      actionable_targets: [target] }
  })
  return { presentation_version: 1, generation: 'dom-fixture', report: { generation: 'dom-fixture', observed_at: '2026-11-16T00:00:00Z', metadata_complete: true },
    libraries: [{ id: 'lib-tv', name: '剧集库', type: 'tvshows' }],
    summary: { expected: count * 8, owned: count * 7, missing: count, actionable: count, unverified: 0, covered: 0, future: 0 }, items,
    coverage: { status: 'fresh', refresh_pending: false } }
}
const fixtureIndex = process.argv.indexOf('--fixture')
const fixture = fixtureIndex >= 0 ? JSON.parse(await readFile(process.argv[fixtureIndex + 1], 'utf8')) : synthetic()
const envelope = result => ({ success: true, data: { api_version: 1, code: 'OK', result } })
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
const results = []
let mounted

async function settle() {
  for (let i = 0; i < 5; i += 1) { await Promise.resolve(); await nextTick(); await new Promise(setImmediate) }
}
async function until(predicate, message) {
  for (let i = 0; i < 100; i += 1) { if (predicate()) return; await settle() }
  assert.ok(predicate(), message)
}
function button(text, base = mounted.element) {
  const found = [...base.querySelectorAll('button')].find(node => node.textContent.trim().startsWith(text))
  assert.ok(found, `button ${text} exists`)
  return found
}
async function click(text, base) { button(text, base).click(); await settle() }
async function select(label, value) {
  const field = mounted.element.querySelector(`select[aria-label="${label}"]`)
  assert.ok(field, label); field.value = value; field.dispatchEvent(new Event('change', { bubbles: true })); await settle()
}
function mount(handlers = {}) {
  if (mounted) mounted.app.unmount()
  document.body.innerHTML = '<div class="v-theme--dark"><div id="test-app"></div></div>'
  localStorage.clear()
  const calls = []
  const api = {
    async get(url) {
      const route = url.split('/v1/')[1] ?? url; calls.push(['get', route])
      if (handlers.get) { const value = handlers.get(route); if (value !== undefined) return value }
      if (route === 'reports/catalog' || route.startsWith('reports/catalog?')) return envelope(fixture)
      if (route === 'scans') return envelope([])
      if (route === 'settings') return envelope({ config: {}, revision: 'fixture' })
      if (route === 'servers') return envelope({ servers: [], selected: '', error: null })
      if (route === 'libraries/available') return envelope([])
      if (route === 'ignore-rules') return envelope([])
      if (route === 'episode-group-overrides') return envelope([])
      throw new Error(`Unexpected GET ${route}`)
    },
    async put(url, body, options) {
      const route = url.split('/v1/')[1]; calls.push(['put', route, body, options])
      if (handlers.put) return handlers.put(route, body, options)
      if (handlers.post) return handlers.post(route, body, options)
      throw new Error(`Unexpected PUT ${route}`)
    },
    async post(url, body, options) {
      const route = url.split('/v1/')[1] ?? url; calls.push(['post', route, body, options])
      if (handlers.post) return handlers.post(route, body, options)
      throw new Error(`Unexpected POST ${route}`)
    },
    async delete(url, options) {
      const route = url.split('/v1/')[1]; calls.push(['delete', route, options])
      if (handlers.delete) return handlers.delete(route, options)
      throw new Error(`Unexpected DELETE ${route}`)
    },
  }
  const app = createApp(handlers.component || Component, { pluginId: 'MediaGaps', api, hostSdk: handlers.sdk })
  app.mount(document.querySelector('#test-app'))
  mounted = { app, calls, element: document.querySelector('#test-app') }
  return mounted
}
async function check(name, fn) {
  const started = performance.now(); await fn(); results.push({ name, ms: Math.round(performance.now() - started) })
}

try {
  await check('initial controls stay mounted while catalog waits; no sidebar', async () => {
    const pending = deferred()
    mount({ get: route => route === 'reports/catalog' ? pending.promise : undefined })
    await settle()
    assert.ok(mounted.element.querySelector('.mg-filter-panel'))
    assert.equal(mounted.element.querySelector('aside'), null)
    assert.equal(button('扫描与设置').disabled, false)
    assert.equal(mounted.element.querySelector('.mg-page').dataset.theme, 'dark')
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 0)
    pending.resolve(envelope(fixture)); await settle()
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 48)
    assert.equal(mounted.calls.filter(c => c[0] === 'post').length, 0)
  })

  await check('rendering is bounded; grouped counters match; sort and filters update DOM', async () => {
    const expected = queryCatalog(prepareCatalog(fixture.items, 'all', true), { ...DEFAULT_PREFERENCES }).items.length
    assert.match(mounted.element.querySelector('.mg-select-tools').textContent, new RegExp(`显示 ${expected} 项`))
    assert.equal(Number(button('待补缺', mounted.element.querySelector('.mg-pills')).querySelector('b').textContent), expected)
    await click('加载更多'); assert.equal(mounted.element.querySelectorAll('.mg-card').length, 96)
    await select('排序字段', 'title'); await select('排序方向', 'asc')
    const sorted = queryCatalog(prepareCatalog(fixture.items, 'all', true), { ...DEFAULT_PREFERENCES, sortBy: 'title', sortDirection: 'asc' }).items
    assert.equal(mounted.element.querySelector('.mg-card h3').textContent, sorted[0].title)
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 48)
    await click('更多筛选')
    const years = [...mounted.element.querySelectorAll('.mg-more-filters label')].find(node => node.textContent.includes('年份从')).querySelector('input')
    years.value = '2015'; years.dispatchEvent(new Event('input', { bubbles: true })); await settle()
    const filtered = queryCatalog(prepareCatalog(fixture.items, 'all', true), { ...DEFAULT_PREFERENCES, sortBy: 'title', sortDirection: 'asc', yearMin: 2015 }).items
    assert.match(mounted.element.querySelector('.mg-select-tools').textContent, new RegExp(`显示 ${filtered.length} 项`))
    await click('☷ 列表'); assert.ok(mounted.element.querySelector('.mg-list'))
  })

  await check('background refresh keeps existing card nodes visible', async () => {
    let requests = 0; const pending = deferred()
    mount({ get: route => route === 'reports/catalog' ? (++requests === 1 ? envelope(fixture) : pending.promise) : undefined })
    await settle(); const first = mounted.element.querySelector('.mg-card')
    await click('刷新报告')
    assert.equal(mounted.element.querySelector('.mg-card'), first)
    assert.match(mounted.element.textContent, /已有结果可继续浏览/)
    pending.resolve(envelope(fixture)); await settle()
    assert.equal(mounted.element.querySelector('.mg-card'), first)
  })

  await check('first scan is explicit and reports task progress', async () => {
    let started = false
    const task = { id: 'baseline-fixture', kind: 'baseline', state: 'QUEUED', phase: 'discover' }
    mount({ get: route => route === 'reports/catalog' ? envelope({ report: null, items: [], summary: {} }) :
      route === 'scans' ? envelope(started ? [task] : []) : undefined,
      post: (route, body) => { assert.equal(route, 'scans'); assert.equal(body.kind, 'baseline'); started = true; return envelope(task) } })
    await settle(); assert.equal(mounted.calls.filter(c => c[0] === 'post').length, 0)
    await click('开始首次扫描')
    assert.equal(mounted.calls.filter(c => c[0] === 'post').length, 1)
    assert.match(mounted.element.querySelector('.mg-read-status').textContent + mounted.element.textContent, /排队中/)
  })

  await check('a filtered collection submits only its matching movie', async () => {
    const movies = [1,2].map(id => ({key:'themoviedb:movie:'+id,media_type:'movie',media_id:String(id),
      title:'系列 '+id,year:2024,vote_average:id===1?9:7,vote_count:150,eligibility:'eligible',inventory_state:'missing'}))
    const catalog = {...synthetic(1), items:[{key:'collection:4',title:'系列',media_type:'movie',movies,
      summary:{expected:2,missing:2,owned:0,completion:0},actionable_targets:movies}]}
    mount({get: route => route === 'reports/catalog' ? envelope(catalog) : undefined,
      post:(route,body) => {
        assert.equal(route,'quick-subscribe')
        assert.deepEqual(body.targets.map(t=>t.media_id),['1'])
        return envelope({items:body.targets.map(target=>({target,status:'CREATED'}))})
      }})
    await settle(); await click('更多筛选')
    const field = mounted.element.querySelector('input[step="0.1"]')
    field.value = '8'; field.dispatchEvent(new Event('input',{bubbles:true})); await settle()
    assert.match(mounted.element.querySelector('.mg-card').textContent,/共 2 部，1 部符合条件/)
    await click('全选当前结果'); await click('一键批量补缺')
    assert.equal(mounted.calls.filter(c=>c[0]==='post').length,1)
  })

  await check('201 selected targets submit in batches of 20 and show individual results', async () => {
    const catalog = synthetic(201)
    mount({ get: route => route === 'reports/catalog' ? envelope(catalog) : undefined,
      post: (route, body, options) => {
        assert.equal(route, 'quick-subscribe'); assert.ok(options.headers['Idempotency-Key'])
        return envelope({ items: body.targets.map(target => ({ target, status: 'CREATED', message: '测试已创建' })) })
      } })
    await settle(); await click('全选当前结果'); await click('一键批量补缺')
    await until(() => mounted.calls.filter(c => c[0] === 'post').length === 11, 'eleven chunks sent')
    const requests = mounted.calls.filter(c => c[0] === 'post')
    assert.deepEqual(requests.map(c => c[2].targets.length), [...Array(10).fill(20), 1])
    assert.equal(new Set(requests.map(c => c[3].headers['Idempotency-Key'])).size, 11)
    assert.equal(new Set(requests.flatMap(c => c[2].targets.map(t => t.key))).size, 201)
    assert.match(mounted.element.querySelector('.mg-operation-results').textContent, /创建 201/)
  })

  await check('legacy report upgrades visible posters and scores, using one read for all members', async () => {
    const movies = [1,2].map(id => ({ key:'themoviedb:movie:'+id, media_type:'movie', media_id:String(id),
      title:'电影 '+id, inventory_state:'missing', eligibility:'eligible' }))
    const catalog = {...synthetic(1), items:[{key:'collection:4',title:'系列',media_type:'movie',movies,
      summary:{expected:2,missing:2,owned:0,completion:0},actionable_targets:movies}]}
    mount({get: route => route === 'reports/catalog' ? envelope(catalog) :
      route === 'reports/presentation' ? envelope({}) :
      decodeURIComponent(route) === 'reports/presentation/collection:4' ? envelope({
        'movie:1':{poster:'https://image.tmdb.org/t/p/original/x.jpg',vote_average:6.7,vote_count:10},
        'movie:2':{poster:null,vote_average:0,vote_count:0}}) : undefined})
    await settle(); await new Promise(resolve => setTimeout(resolve, 350)); await settle()
    const card = mounted.element.querySelector('.mg-card')
    assert.equal(card.querySelector('.mg-poster-rating').textContent, 'TMDB 最高 6.7')
    const poster = 'https://image.tmdb.org/t/p/w500/x.jpg'
    const shared = '/api/v1/system/img/1?imgurl=' + encodeURIComponent(poster) + '&cache=true'
    assert.equal(card.querySelector('img').getAttribute('src'), shared)
    card.querySelector('img').dispatchEvent(new Event('error')); await settle()
    assert.equal(card.querySelector('img').getAttribute('src'), poster)
    card.querySelector('img').dispatchEvent(new Event('error')); await settle()
    assert.equal(card.querySelector('img'), null)
    await click('详情',card)
    assert.match(mounted.element.querySelector('.mg-detail-movies').textContent,/TMDB 6\.7/)
    assert.equal(mounted.element.querySelector('.mg-detail-movies img').getAttribute('src'), shared)
    assert.match(mounted.element.querySelector('.mg-detail-movies').textContent,/暂无评分/)
    assert.equal(mounted.calls.filter(c=>decodeURIComponent(c[1]).endsWith('presentation/collection:4')).length,1)
  })

  await check('v0.5.0 presentation_version 2 batches multiple visible groups in a single POST', async () => {
    const items = [10, 11, 12].map(id => ({
      key: `tv:${id}:1`, media_source: 'themoviedb', media_type: 'tv', media_id: String(id),
      title: `新剧 ${id}`, season: 1, year: 2025, poster: null, ignored: false, covered: false,
      subscription_ids: [], subscriptions: [], library_ids: ['lib-tv'],
      missing_episodes: [2], unverified_episodes: [], future_episodes: [], movies: [],
      summary: { expected: 2, owned: 1, missing: 1, unverified: 0, future: 0, completion: .5, actionable: 1 },
      actionable_targets: [{ key: `tv:${id}:1`, media_source: 'themoviedb', media_type: 'tv', media_id: String(id), season: 1, title: `新剧 ${id}` }],
    }))
    const catalog = { ...synthetic(1), presentation_version: 2, items }
    const batchCalls = []
    mount({
      get: route => route === 'reports/catalog' ? envelope(catalog) :
        route === 'reports/presentation' ? envelope({}) : undefined,
      post: (route, body) => {
        assert.equal(route, 'reports/presentation/batch')
        batchCalls.push(body.keys)
        return envelope({
          'tv:10': { poster: '/p10.jpg', vote_average: 8.4, vote_count: 50 },
          'tv:11': { poster: '/p11.jpg', vote_average: 7.9, vote_count: 20 },
          'tv:12': { poster: '/p12.jpg', vote_average: 8.1, vote_count: 30 },
        })
      },
    })
    await settle(); await new Promise(resolve => setTimeout(resolve, 350)); await settle()
    assert.equal(batchCalls.length, 1)
    assert.deepEqual(batchCalls[0], ['tv:10:1', 'tv:11:1', 'tv:12:1'])
    const ratings = [...mounted.element.querySelectorAll('.mg-poster-rating')].map(el => el.textContent)
    assert.ok(ratings.includes('TMDB 8.4') && ratings.includes('TMDB 7.9') && ratings.includes('TMDB 8.1'))
  })

  await check('v0.5.0 workbench: clickable stats, future view, refresh group, detail subs & episode ignore, ignore tab, settings scope', async () => {
    const tvCard = {
      key: 'tv:501:1', media_source: 'themoviedb', media_type: 'tv', media_id: '501',
      title: '绝命毒师', original_title: 'Breaking Bad', season: 1, year: 2008,
      poster: '/bb.jpg', vote_average: 8.9, vote_count: 1000, ignored: false, covered: false,
      library_ids: ['lib-tv'],
      subscription_ids: [77],
      subscriptions: [{ id: 77, state: 'R', best_version: 1, season: 1, start_episode: 1, total_episode: 7 }],
      missing_episodes: [2], unverified_episodes: [], future_episodes: [7], movies: [],
      summary: { expected: 6, owned: 5, missing: 1, unverified: 0, future: 1, completion: 5 / 6, actionable: 1 },
      actionable_targets: [{ key: 'tv:501:1', media_source: 'themoviedb', media_type: 'tv', media_id: '501', season: 1, title: '绝命毒师' }],
    }
    const futureMovie = {
      key: 'movie:601', media_source: 'themoviedb', media_type: 'movie', media_id: '601',
      title: '流浪地球3', original_title: 'The Wandering Earth III', year: 2027,
      poster: '/we3.jpg', vote_average: 0, vote_count: 0, ignored: false, covered: false,
      library_ids: ['lib-mov'], subscription_ids: [], subscriptions: [],
      movies: [{ key: 'themoviedb:movie:601', media_type: 'movie', media_id: '601', title: '流浪地球3',
        original_title: 'The Wandering Earth III', year: 2027, date: '2027-02-06',
        eligibility: 'future', inventory_state: 'missing', ignored: false }],
      summary: { expected: 0, owned: 0, missing: 0, unverified: 0, future: 1, completion: null, actionable: 0 },
      actionable_targets: [],
    }
    const catalog = {
      presentation_version: 2, etag: 'v050-etag',
      report: { generation: 'g050', observed_at: '2026-11-19T00:00:00Z', metadata_complete: true },
      libraries: [{ id: 'lib-tv', name: '美剧库', type: 'tvshows' }, { id: 'lib-mov', name: '电影库', type: 'movies' }],
      summary: { expected: 6, owned: 5, missing: 1, actionable: 1, unverified: 0, covered: 0, future: 2 },
      items: [tvCard, futureMovie],
      coverage: { status: 'fresh', refresh_pending: false },
    }
    const rulesFixture = [{
      id: 'rule-1', kind: 'collection', kind_label: '合集/电影', target: 'collection:99',
      display_title: '复仇者联盟合集', year: 2012, poster: '/av.jpg', reason: '手动忽略', active: true,
    }]
    let refreshedGroup = false
    let ignoredEpisodeTarget = ''
    let batchDeletedIds = []
    mount({
      get: route => {
        if (route === 'reports/catalog' || route.startsWith('reports/catalog?')) return envelope(catalog)
        if (route === 'reports/presentation') return envelope({})
        if (decodeURIComponent(route) === 'reports/groups/tv:501:1') {
          return envelope({
            key: 'tv:501:1', rows: [
              { key: 'themoviedb:tv:501:1:1', episode: 1, inventory_state: 'owned', eligibility: 'eligible', date: '2008-01-20', ignored: false },
              { key: 'themoviedb:tv:501:1:2', episode: 2, inventory_state: 'missing', eligibility: 'eligible', date: '2008-01-27', ignored: false },
              { key: 'themoviedb:tv:501:1:7', episode: 7, inventory_state: 'missing', eligibility: 'future', date: '2027-01-01', ignored: false },
            ],
          })
        }
        if (route === 'ignore-rules') return envelope(rulesFixture)
        if (route === 'servers') return envelope({ servers: [{ name: 'Emby-Main', host: 'http://emby:8096' }], selected: '', error: null })
        if (route === 'libraries/available') return envelope([
          { id: 'lib-tv', name: '美剧库', type: 'tvshows', excluded: false },
          { id: 'lib-mov', name: '电影库', type: 'movies', excluded: false },
        ])
        if (route === 'settings') return envelope({ config: { enabled: true, emby_server: '', excluded_libraries: [], notify_new_gaps: false }, revision: 'rev-1' })
        return undefined
      },
      post: (route, body) => {
        if (decodeURIComponent(route) === 'groups/tv:501:1/refresh') {
          refreshedGroup = true
          return envelope({ patched: true, refreshed: ['tv:501:1'] })
        }
        if (route === 'ignore-rules/batch') {
          ignoredEpisodeTarget = body.items[0].target
          return envelope({ added: 1 })
        }
        if (route === 'ignore-rules/batch-delete') {
          batchDeletedIds = body.ids
          return envelope({ deleted: body.ids.length })
        }
        if (route === 'reports/presentation/batch') return envelope({})
        throw new Error(`Unexpected POST ${route}`)
      },
    })
    await settle()

    // 1) Upcoming toggle defaults to OFF (hides 即将上映 stat card & future-only movie); turning it ON reveals both & merges pre-subscribe targets
    assert.equal([...mounted.element.querySelectorAll('.mg-stats button')].some(b => b.textContent.includes('即将上映')), false)
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 1)
    const upcomingCheck = [...mounted.element.querySelectorAll('.mg-inline-check')]
      .find(l => l.textContent.includes('包含即将上映')).querySelector('input')
    upcomingCheck.checked = true
    upcomingCheck.dispatchEvent(new Event('change', { bubbles: true }))
    await settle()
    // Click top stat card "即将上映" -> toggles statusFilter to future and shows both future items
    await click('即将上映', mounted.element.querySelector('.mg-stats'))
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 2)
    // Filter by Emby library "电影库" -> only 流浪地球3
    await select('媒体库筛选', 'lib-mov')
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 1)
    assert.equal(mounted.element.querySelector('.mg-card h3').textContent, '流浪地球3')
    await select('媒体库筛选', 'all')

    // 2) Pinyin search ("jmds" -> 绝命毒师) with Enter flush
    const searchInput = mounted.element.querySelector('input[aria-label="搜索缺口"]')
    searchInput.value = 'jmds'
    searchInput.dispatchEvent(new Event('input', { bubbles: true }))
    searchInput.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    await settle()
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 1)
    assert.equal(mounted.element.querySelector('.mg-card h3').textContent, '绝命毒师')

    // 3) Single-card 复核入库
    await click('复核入库', mounted.element.querySelector('.mg-card'))
    assert.equal(refreshedGroup, true)

    // 4) Open TV season detail -> inspect matched MP subscription + episode filter + per-episode ignore
    await click('详情', mounted.element.querySelector('.mg-card'))
    const dialog = mounted.element.querySelector('dialog')
    assert.match(dialog.textContent, /#77/)
    assert.match(dialog.textContent, /洗版模式/)
    assert.match(dialog.textContent, /S01 · E01–E07/)
    await click('缺失', dialog.querySelector('.mg-episode-filters'))
    assert.equal(dialog.querySelectorAll('.mg-episode').length, 1)
    await click('忽略本集', dialog)
    assert.equal(ignoredEpisodeTarget, 'themoviedb:tv:501:1:2')
    await click('关闭', dialog)

    // 5) Ignore tab readable display_title + atomic batch restore
    await click('已忽略')
    assert.match(mounted.element.textContent, /复仇者联盟合集/)
    assert.match(mounted.element.textContent, /合集\/电影/)
    await click('全选 (1)')
    await click('批量恢复')
    assert.deepEqual(batchDeletedIds, ['rule-1'])

    // 6) Settings tab Emby server dropdown, library exclusion & notification toggle
    await click('扫描与设置')
    assert.ok(mounted.element.querySelector('select[aria-label="目标 Emby 服务器"]'))
    assert.match(mounted.element.textContent, /Emby-Main/)
    assert.match(mounted.element.textContent, /美剧库/)
    assert.match(mounted.element.textContent, /跨库库存并集/)
    assert.match(mounted.element.textContent, /发现新增确定缺口时发送 MoviePilot 通知/)
  })

  await check('v0.5.1 workbench: paused sub badge, backdrop close, ignore pinyin search, suspect details & numeric defaults', async () => {
    const pausedTvCard = {
      key: 'tv:701:1', media_source: 'themoviedb', media_type: 'tv', media_id: '701',
      title: '测试剧集', original_title: 'Test Show', season: 1, year: 2022,
      poster: '/p.jpg', vote_average: 7.5, vote_count: 80, ignored: false, covered: false,
      library_ids: ['lib-tv'], subscription_ids: [],
      subscriptions: [{ id: 88, state: 'S', best_version: 0, season: 1 }],
      missing_episodes: [1], unverified_episodes: [], future_episodes: [], movies: [],
      summary: { expected: 2, owned: 1, missing: 1, unverified: 0, future: 0, completion: 0.5, actionable: 1 },
      actionable_targets: [{ key: 'tv:701:1', media_source: 'themoviedb', media_type: 'tv', media_id: '701', season: 1, title: '测试剧集' }],
    }
    const rulesFixture = [
      { id: 'r1', kind: 'collection', kind_label: '合集/电影', target: 'collection:99', display_title: '复仇者联盟合集', year: 2012, active: true },
      { id: 'r2', kind: 'title', kind_label: '整部作品', target: 'themoviedb:movie:12', display_title: '测试电影', year: 2020, active: true },
    ]
    let savedConfig = null
    mount({
      get: route => {
        if (route === 'reports/catalog' || route.startsWith('reports/catalog?')) {
          return envelope({ ...synthetic(1), presentation_version: 2, items: [pausedTvCard] })
        }
        if (route === 'reports/presentation') return envelope({})
        if (decodeURIComponent(route) === 'reports/groups/tv:701:1') {
          return envelope({
            key: 'tv:701:1',
            rows: [
              { key: 'themoviedb:tv:701:1:1', episode: 1, inventory_state: 'missing', eligibility: 'eligible' },
              { key: 'themoviedb:tv:701:1:2', episode: 2, inventory_state: 'unverified', eligibility: 'eligible', diagnostic_codes: ['SEASON_NOT_IN_TMDB'] },
            ],
          })
        }
        if (route === 'ignore-rules') return envelope(rulesFixture)
        if (route === 'diagnostics/suspects') {
          return envelope({
            diagnostics_total: 1,
            code_labels: { SERIES_IDENTITY_UNVERIFIED: '整剧身份无法关联' },
            summary: { identity_roots: 1, numbering_roots: 0 },
            groups: [{
              id: 'identity:series:s1', label: '身份疑点', title: '疑点剧集', year: 2021, tmdb: '999',
              libraries: ['剧集库'], affected_seasons: [2], reason: '缺少 TMDB ID',
              suggestion: '请在 Emby 中补全 TMDB ID',
              members: [{ item_id: 'item-42', type: 'Episode', title: 'S02E01', season: 2, episode: 1, diagnostic_code: 'SERIES_IDENTITY_UNVERIFIED' }],
            }],
          })
        }
        if (route === 'reports/validation') return envelope({ library_count: 1, inventory_items: 10, metadata_complete: true, count_invariant: true })
        if (route === 'settings') return envelope({ config: { enabled: true, emby_server: '', excluded_libraries: [], emby_rpm: 60 }, revision: 'rev-1' })
        return undefined
      },
      post: (route, body) => {
        if (route === 'settings') { savedConfig = body.config; return envelope({ config: body.config, revision: 'rev-2' }) }
        throw new Error(`Unexpected POST ${route}`)
      },
    })
    await settle()

    // Paused subscription badge uses amber rather than green, episode unverified reason displays, and backdrop click closes dialog
    await click('详情', mounted.element.querySelector('.mg-card'))
    const dialog = mounted.element.querySelector('dialog')
    const subRow = dialog.querySelector('.mg-sub-row')
    assert.ok(subRow.querySelector('.mg-badge-amber'))
    assert.equal(subRow.querySelector('.mg-badge-green'), null)
    assert.match(dialog.textContent, /季号与 TMDB 不符/)
    dialog.dispatchEvent(new MouseEvent('click', { bubbles: true }))
    await settle()
    assert.equal(mounted.element.querySelector('.mg-dialog-body'), null)

    // IgnoreTab supports pinyin search
    await click('已忽略')
    const ignInput = mounted.element.querySelector('input[aria-label="搜索忽略规则"]')
    ignInput.value = 'fczlm'
    ignInput.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    assert.equal(mounted.element.querySelectorAll('.mg-rule').length, 1)
    assert.match(mounted.element.querySelector('.mg-rule').textContent, /复仇者联盟合集/)

    // SettingsTab renders suspect Chinese code labels & refills cleared numeric fields on save
    await click('扫描与设置')
    await click('加载疑点与核验')
    assert.match(mounted.element.textContent, /请在 Emby 中补全 TMDB ID/)
    assert.match(mounted.element.textContent, /#item-42/)
    assert.match(mounted.element.textContent, /整剧身份无法关联/)
    assert.match(mounted.element.textContent, /剧集库/)
    const rpmInput = [...mounted.element.querySelectorAll('.mg-settings-grid label')]
      .find(l => l.textContent.includes('Emby RPM')).querySelector('input')
    rpmInput.value = ''
    rpmInput.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    await click('保存并重新加载')
    assert.equal(savedConfig.emby_rpm, 60)
  })

  await check('older running backend serves individual cards from MoviePilot metadata', async () => {
    const flag = process.argv.indexOf('--artwork-fixture')
    const movie = { key:'themoviedb:movie:14620', media_source:'themoviedb', media_type:'movie', media_id:'14620',
      title:'蝴蝶效应２', eligibility:'eligible', inventory_state:'missing' }
    const data = flag >= 0 ? JSON.parse(await readFile(process.argv[flag+1],'utf8')) : {
      report:{report:{generation:'old'},items:[{key:'collection:52749',title:'系列',media_type:'movie',
        movies:[movie],summary:{expected:1,missing:1,owned:0,completion:0},actionable_targets:[movie]}]},
      native:{'tmdb/collection/52749?page=1&count=100':[{media_id:'14620',poster_path:'/x.jpg',vote_average:5,vote_count:1052}]},
      expected:{'蝴蝶效应２':{score:'TMDB 5.0',poster:'https://image.tmdb.org/t/p/w500/x.jpg'}}}
    mount({get: route => route === 'system/global?token=moviepilot' ? {data:{GLOBAL_IMAGE_CACHE:true}} :
      route === 'reports/catalog' ? envelope(data.report) :
      route in data.native ? {success:true,data:data.native[route]} : undefined})
    await settle(); await select('媒体类型','movie')
    const expected = Object.entries(data.expected)
    const matches = () => {
      const cards = [...mounted.element.querySelectorAll('.mg-card')]
      return expected.every(([title, meta]) => {
        const card = cards.find(c => c.querySelector('h3')?.textContent === title)
        return card?.querySelector('.mg-poster-rating')?.textContent === meta.score &&
          card.querySelector('.mg-poster img')?.getAttribute('src') === '/api/v1/system/cache/image?url=' + encodeURIComponent(meta.poster)
      })
    }
    for (let n=0;n<60 && !matches();n++) { await new Promise(resolve=>setTimeout(resolve,100)); await settle() }
    assert.ok(matches(), 'each requested card has its own poster and TMDB score')
    assert.equal(mounted.calls.filter(c=>c[0]==='post').length,0)
  })

  await check('v0.5.4 TMDB episode group badge, DetailDialog version switcher, and SettingsTab locked overrides', async () => {
    let lockedMode = null
    let deletedOverride = null
    const mhCard = {
      key: 'tv:71446:1', media_source: 'themoviedb', media_type: 'tv', media_id: '71446',
      title: '纸房子', original_title: 'La casa de papel', season: 1, year: 2017,
      poster: '/mh.jpg', vote_average: 8.3, vote_count: 5000, ignored: false, covered: false,
      library_ids: ['lib-tv'], subscription_ids: [], subscriptions: [],
      episode_group: { id: 'eg-netflix', name: 'Netflix (Parts)', type: 4, locked: false },
      missing_episodes: [13], unverified_episodes: [], future_episodes: [], movies: [],
      summary: { expected: 13, owned: 12, missing: 1, unverified: 0, future: 0, completion: 12 / 13, actionable: 1 },
      actionable_targets: [{ key: 'tv:71446:1', media_source: 'themoviedb', media_type: 'tv', media_id: '71446', season: 1, title: '纸房子', episode_group: 'eg-netflix' }],
      future_actionable_targets: [],
    }
    const egInfo = {
      media_id: '71446', title: '纸房子', observed_total: 47,
      observed_seasons: [{ season: 1, count: 12 }, { season: 2, count: 9 }, { season: 3, count: 8 }, { season: 4, count: 8 }, { season: 5, count: 10 }],
      override: null, auto_selected_id: 'eg-netflix', effective_mode: 'group', effective_id: 'eg-netflix',
      default: {
        id: null, mode: 'default', name: 'TMDB 默认版（播出顺序）', type: null, type_label: '默认播出顺序',
        season_count: 3, total_episodes: 41, eligible_total: 41, eligible_owned: 29, eligible_missing: 12,
        fits: false, extra_count: 18, fully_satisfied: false,
        seasons: [{ season: 1, episodes: 15, owned: 12, missing: 3 }],
      },
      groups: [{
        id: 'eg-netflix', mode: 'group', name: 'Netflix (Parts)', type: 4, type_label: '流媒体 / 数字版',
        season_count: 5, total_episodes: 48, eligible_total: 48, eligible_owned: 47, eligible_missing: 1,
        fits: true, extra_count: 0, fully_satisfied: false,
        seasons: [{ season: 1, episodes: 13, owned: 12, missing: 1 }],
      }],
    }
    const overridesList = [{
      media_id: '71446', mode: 'group', episode_group_id: 'eg-netflix', episode_group_name: 'Netflix (Parts)',
      title: '纸房子', year: 2017, updated_at: '2026-12-06T12:00:00Z',
    }]
    mount({
      get: route => {
        if (route === 'reports/catalog' || route.startsWith('reports/catalog?')) {
          return envelope({ ...synthetic(1), presentation_version: 2, items: [mhCard] })
        }
        if (route === 'reports/presentation') return envelope({})
        if (decodeURIComponent(route) === 'reports/groups/tv:71446:1') {
          return envelope({
            key: 'tv:71446:1',
            rows: [{ key: 'themoviedb:tv:71446:1:13', episode: 13, inventory_state: 'missing', eligibility: 'eligible', date: '2017-12-20' }],
          })
        }
        if (route.startsWith('tv/71446/episode-groups')) return envelope(egInfo)
        if (route === 'episode-group-overrides') return envelope(deletedOverride ? [] : overridesList)
        return undefined
      },
      put: (route, body) => {
        if (route === 'tv/71446/episode-group') {
          lockedMode = body
          return envelope({ media_id: '71446', mode: body.mode, effective_episode_group: body.mode === 'group' ? { id: body.episode_group_id, name: 'Netflix (Parts)', locked: true } : null })
        }
        throw new Error(`Unexpected PUT ${route}`)
      },
      delete: route => {
        if (route === 'episode-group-overrides/71446') {
          deletedOverride = '71446'
          return envelope({ media_id: '71446', mode: 'auto' })
        }
        throw new Error(`Unexpected DELETE ${route}`)
      },
    })
    await settle()
    // Card shows episode group badge
    assert.match(mounted.element.querySelector('.mg-card').textContent, /剧集组: Netflix \(Parts\)/)
    // Open detail -> expand TMDB version switcher -> inspect Emby local & lock Netflix version
    await click('详情', mounted.element.querySelector('.mg-card'))
    const dialog = mounted.element.querySelector('dialog')
    await click('切换 TMDB 版本', dialog)
    assert.match(dialog.textContent, /Emby 本地/)
    assert.match(dialog.textContent, /Netflix \(Parts\)/)
    assert.match(dialog.textContent, /流媒体 \/ 数字版/)
    const lockBtns = [...dialog.querySelectorAll('.mg-eg-option button')]
    assert.equal(lockBtns.length, 2)
    lockBtns[1].click()
    await settle()
    assert.deepEqual(lockedMode, { mode: 'group', episode_group_id: 'eg-netflix' })
    await click('关闭', dialog)

    // SettingsTab displays locked TMDB versions list and allows unlocking
    await click('扫描与设置')
    assert.match(mounted.element.textContent, /已锁定的剧集 TMDB 版本/)
    assert.match(mounted.element.textContent, /已锁定剧集组：Netflix \(Parts\)/)
    await click('解除锁定')
    assert.equal(deletedOverride, '71446')
  })

  await check('MP resource search keeps Sxx in the SDK keyword and web fallback, movies stay unqualified', async () => {
    const queries = []
    const catalog = synthetic(1)
    const card = catalog.items[0]
    const get = route => route === 'reports/catalog' ? envelope(catalog) : undefined
    const sdk = { resources: { search: async req => { queries.push(req); return { success: true } } } }
    for (const season of [0, 2, 12, 101]) {
      catalog.items = [{ ...card, season, title: season === 2 ? '示例 S02' : '示例' }]
      mount({ get, sdk })
      await settle()
      await click('MP 搜索')
      assert.equal(queries.at(-1).keyword, '示例 S' + String(season).padStart(2, '0'))
      assert.equal(queries.at(-1).media.season, season)
    }
    catalog.items = [{ ...card, title: '中文 & English', season: 3 }]
    mount({ get })
    await settle()
    await click('MP 搜索')
    const query = new URLSearchParams(window.location.hash.split('?')[1])
    assert.equal(query.get('keyword'), '中文 & English S03')
    assert.equal(query.get('season'), '3')
    const movie = { key: 'movie:9', title: '电影', media_id: '9', media_type: 'movie',
      eligibility: 'eligible', inventory_state: 'missing', season: 0 }
    catalog.items = [{ ...movie, movies: [movie], actionable_targets: [movie], summary: { missing: 1 } }]
    mount({ get, sdk })
    await settle()
    await click('MP 搜索')
    assert.equal(queries.at(-1).keyword, '电影')
    assert.equal(queries.at(-1).media.season, undefined)
  })

  window.happyDOM.setURL('https://plugin-shell.moviepilot.local/')
  window.happyDOM.setInnerWidth(360)
  document.documentElement.dataset.mpShellPlatform = 'android'
  const mobileCatalog = { ...synthetic(2), scope_id: 'scope-a', etag: 'initial' }
  mobileCatalog.items[0].subscription_ids = [42]
  mobileCatalog.items[0].subscriptions = [{ id: 42, state: 'R' }]
  const messages = [], shares = [], copies = [], managed = [], confirmations = [], saves = []
  let back, updateTheme, closed = 0, approved = false, shareMode = 'opened'
  const sdk = {
    environment: {
      getSnapshot: () => ({ user: { id: 81 }, theme: 'light' }),
      subscribe(fn) { updateTheme = fn; return () => { updateTheme = undefined } },
    },
    navigation: {
      onBack(fn) { back = fn; return () => { back = undefined } },
      close() { closed++ },
    },
    native: { device: {
      async share(file) {
        shares.push(file)
        if (shareMode === 'unsupported') throw Object.assign(new Error('分享不可用'), { code: 'UNSUPPORTED' })
        return { outcome: shareMode, shared: false }
      },
      async copyText(text) { copies.push(text) },
    } },
    ui: {
      toast: { info: text => messages.push(text), success: text => messages.push(text), error: text => messages.push(text) },
      confirm: async options => { confirmations.push(options); return approved },
    },
    subscriptions: {
      create: async () => ({ success: true, status: 'opened' }),
      manage: async req => { managed.push(req.action); return { success: true, status: 'opened' } },
    },
    preferences: {
      get: async key => key === 'preferences_v2' ? { viewMode: 'list', namespace: 'server-a', scopeId: 'scope-a' } : null,
      set: async (key, value) => saves.push([key, value]),
    },
  }
  const appHandlers = {
    sdk,
    get(route) {
      if (route.startsWith('reports/catalog')) return envelope(mobileCatalog)
      if (route.startsWith('reports/groups/')) return envelope({ rows: [{ episode: 8 }] })
      if (route === 'diagnostics/bundle') return envelope({ label: '诊断测试' })
    },
    post(route) {
      if (route === 'subscribe/search/42') return { success: true, message: '服务端已受理' }
      if (route === 'cache/cleanup') return envelope({ kept: 5 })
      throw new Error('unexpected ' + route)
    },
  }
  await check('mobile filters expand, update results, close and reopen with previous selections', async () => {
    mount(appHandlers)
    await settle()
    const panel = mounted.element.querySelector('.mg-basic-filters')
    const toggle = mounted.element.querySelector('.mg-mobile-filter')
    assert.equal(panel.style.display, 'none')
    await click('筛选')
    assert.equal(toggle.getAttribute('aria-expanded'), 'true')
    assert.notEqual(panel.style.display, 'none')
    const types = panel.querySelector('.mg-type-choices')
    await click('电影单片', types)
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 0)
    await click('查看 0 项结果')
    assert.equal(panel.style.display, 'none')
    await click('筛选')
    assert.equal(button('电影单片', types).getAttribute('aria-pressed'), 'true')
    await click('电视剧', types)
    await click('更多筛选')
    const year = mounted.element.querySelector('input[min="1800"]')
    year.value = '2099'
    year.dispatchEvent(new Event('input', { bubbles: true }))
    await settle()
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 0)
    await click('清空筛选')
    await click('查看 1 项结果')
    assert.equal(toggle.getAttribute('aria-expanded'), 'false')
    assert.equal(mounted.element.querySelectorAll('.mg-card').length, 1)
  })

  await check('App type and library buttons filter real cards on phones and tablets without native select popups', async () => {
    const catalog = synthetic(2)
    catalog.libraries.push({ id: 42, name: '电影库' })
    const movies = [1, 2].map(id => ({
      key: 'movie:' + id, media_type: 'movie', media_id: String(id), title: '示例电影 ' + id,
      inventory_state: 'missing', eligibility: 'eligible', library_ids: ['42'],
    }))
    catalog.items.push({
      key: 'collection:10', title: '示例合集', media_type: 'movie', movies, library_ids: [42],
      summary: { expected: 2, missing: 2, actionable: 2 }, actionable_targets: movies,
    })
    for (const width of [360, 900]) {
      window.happyDOM.setInnerWidth(width)
      mount({ sdk, get: route => route.startsWith('reports/catalog') ? envelope(catalog) : undefined })
      await settle()
      if (width === 360) await click('筛选')
      const panel = mounted.element.querySelector('.mg-basic-filters')
      const types = panel.querySelector('[aria-label="媒体类型"]')
      const libraries = panel.querySelector('[aria-label="媒体库筛选"]')
      const titles = () => [...mounted.element.querySelectorAll('.mg-card h3')].map(el => el.textContent)
      async function choose(group, name) {
        await click(name, group)
        assert.equal(group.querySelectorAll('[aria-pressed=true]').length, 1)
        assert.equal(button(name, group).getAttribute('aria-pressed'), 'true')
      }
      await choose(types, '电视剧')
      assert.deepEqual(titles(), ['示例剧集 100000'])
      await choose(types, '电影合集')
      assert.deepEqual(titles(), ['示例合集'])
      await choose(libraries, '剧集库')
      assert.deepEqual(titles(), [])
      await choose(libraries, '全部媒体库')
      assert.deepEqual(titles(), ['示例合集'])
      await choose(types, '全部')
      assert.equal(titles().length, 2)
      await choose(libraries, '电影库')
      assert.deepEqual(titles(), ['示例合集'])
      await click('刷新报告')
      assert.equal(button('电影库', libraries).getAttribute('aria-pressed'), 'true')
      await choose(types, '电影单片')
      assert.deepEqual(titles(), ['示例电影 1', '示例电影 2'])
      await choose(types, '全部')
      await choose(libraries, '全部媒体库')
      assert.equal(titles().length, 2)
    }
    window.happyDOM.setInnerWidth(360)
  })

  await check('Android resource route includes the selected season even when the resource SDK throws', async () => {
    const routes = []
    const navigation = { ...sdk.navigation, push: async req => { routes.push(req); return { status: 'opened' } } }
    mount({ ...appHandlers, sdk: { ...sdk, navigation, resources: { search() { throw new Error('UNSUPPORTED') } } } })
    await settle()
    await click('详情')
    mounted.element.querySelectorAll('.mg-season-row')[1].click()
    await settle()
    await click('MP 搜索本季')
    assert.equal(routes.length, 1)
    assert.equal(routes[0].path, '/resource')
    assert.equal(routes[0].query.keyword, '示例剧集 100000 S02')
    assert.equal(routes[0].query.season, 2)
  })

  await check('App toolbar, theme, preferences and synchronous back stack', async () => {
    mount(appHandlers)
    await settle()
    const page = mounted.element.querySelector('.mg-page')
    assert.equal(page.dataset.appHost, 'true')
    assert.equal(page.dataset.theme, 'light')
    updateTheme({ theme: { dark: true } })
    await settle()
    assert.equal(page.dataset.theme, 'dark')
    assert.ok(page.querySelector('.mg-card.is-list'))
    await click('▦ 海报')
    await click('筛选')
    page.querySelector('.mg-check input').click()
    await click('详情', page.querySelector('.mg-card'))
    page.querySelector('.mg-season-row').click()
    await settle()
    assert.ok(page.querySelector('.mg-episode'))
    assert.equal(back(), true)
    await settle()
    assert.equal(page.querySelectorAll('.mg-season-row').length, 2)
    page.querySelector('.mg-season-row').click()
    await settle()
    await click('← 全部季')
    assert.ok(page.querySelector('.mg-season-row'))
    assert.equal(back(), true)
    await settle()
    assert.equal(page.querySelector('.mg-dialog-body'), null)
    assert.ok(page.querySelector('.mg-filter-panel.is-expanded'))
    assert.equal(back(), true)
    await settle()
    assert.ok(page.querySelector('.mg-batch-bar'))
    assert.equal(page.querySelector('.mg-filter-panel.is-expanded'), null)
    await click('已忽略')
    assert.equal(back(), true)
    await settle()
    assert.ok(page.querySelector('.mg-ignore-section'))
    assert.equal(back(), true)
    await settle()
    assert.ok(page.querySelector('.mg-card'))
    assert.equal(page.querySelector('.mg-batch-bar'), null)
    assert.equal(back(), false)
    await click('←')
    assert.equal(closed, 1)
    await new Promise(resolve => setTimeout(resolve, 275))
    assert.equal(saves.at(-1)[0], 'preferences_v2')
    assert.equal(saves.at(-1)[1].viewMode, 'grid')
    assert.match(localStorage.key(0), /server-a/)
  })

  await check('App search posts once, navigation refreshes on return and toasts do not duplicate', async () => {
    mount(appHandlers)
    await settle()
    const count = () => mounted.calls.filter(c => c[1].startsWith('reports/catalog')).length
    await click('立即搜索')
    assert.deepEqual(managed, [])
    assert.equal(mounted.calls.filter(c => c[1] === 'subscribe/search/42').length, 1)
    assert.equal(messages.at(-1), '服务端已受理')
    assert.equal(mounted.element.querySelector('.mg-toast'), null)
    const before = count()
    await click('管理订阅')
    assert.deepEqual(managed, ['edit'])
    assert.equal(count(), before)
    document.dispatchEvent(new Event('visibilitychange'))
    window.dispatchEvent(new Event('focus'))
    await settle()
    assert.equal(count(), before + 1)
    await click('MP 订阅')
    assert.equal(count(), before + 1)
    window.dispatchEvent(new Event('focus'))
    await settle()
    assert.equal(count(), before + 2)
  })

  await check('App file sharing, unsupported fallback and explicit cleanup consent', async () => {
    await click('筛选')
    await click('导出清单')
    assert.match(shares[0].fileName, /[.]csv$/)
    assert.equal(shares[0].mimeType, 'text/csv')
    assert.match(Buffer.from(shares[0].base64, 'base64').toString(), /示例剧集/)
    assert.equal(messages.at(-1), '已打开系统分享面板')
    await click('扫描与设置')
    await click('导出诊断包')
    assert.equal(shares[1].mimeType, 'application/json')
    const json = Buffer.from(shares[1].base64, 'base64').toString()
    assert.equal(JSON.parse(json).label, '诊断测试')
    shareMode = 'cancelled'
    await click('导出诊断包')
    assert.equal(messages.at(-1), '已取消分享')
    assert.deepEqual(copies, [])
    shareMode = 'unsupported'
    await click('导出诊断包')
    assert.deepEqual(copies, [json])
    assert.equal(messages.at(-1), '已复制到系统剪贴板')
    await click('清理旧报告代')
    assert.equal(confirmations[0].type, 'warn')
    assert.equal(mounted.calls.some(c => c[1] === 'cache/cleanup'), false)
    approved = true
    await click('清理旧报告代')
    assert.equal(mounted.calls.filter(c => c[1] === 'cache/cleanup').length, 1)
    assert.equal(mounted.element.querySelector('.mg-toast'), null)
  })

  await check('App handles server rejection and oversized files without reporting success', async () => {
    const before = shares.length
    mount({ sdk,
      get: route => route === 'diagnostics/bundle' ? envelope({ large: '测'.repeat(5 * 1024 * 1024) }) : appHandlers.get(route),
      post: () => ({ success: false, message: '搜索被拒绝' }),
    })
    await settle()
    await click('立即搜索')
    assert.equal(messages.at(-1), '搜索被拒绝')
    await click('扫描与设置')
    await click('导出诊断包')
    assert.match(messages.at(-1), /15 MiB/)
    assert.equal(shares.length, before)
    assert.equal(copies.length, 1)
  })

  await check('App config shares host theme and disposes navigation listener', async () => {
    mount({ component: Config, sdk })
    await settle()
    assert.equal(back, undefined)
    const config = mounted.element.querySelector('.mg-config')
    assert.equal(config.dataset.appHost, 'true')
    assert.equal(config.dataset.theme, 'light')
    updateTheme({ theme: 'dark' })
    await settle()
    assert.equal(config.dataset.theme, 'dark')
    assert.equal(config.querySelector('input[type=number]').getAttribute('inputmode'), 'numeric')
    await click('关闭')
    assert.equal(closed, 2)
  })

  await check('virtual origin previews require matching server, user and scope even on reused WebViews', async () => {
    const records = new Map()
    const request = result => {
      const req = { result }
      queueMicrotask(() => req.onsuccess())
      return req
    }
    globalThis.indexedDB = { open: () => request({
      close() {},
      transaction() {
        const tx = { objectStore: () => ({
          get: key => request(records.get(key)),
          put(value, key) { records.set(key, value); queueMicrotask(() => tx.oncomplete()) },
        }) }
        return tx
      },
    }) }
    mount(appHandlers)
    await settle()
    await new Promise(resolve => setTimeout(resolve, 275))
    assert.equal(records.size, 1)
    const pending = deferred()
    async function preview(namespace, scopeId, user = 81) {
      mount({
        sdk: { ...sdk, preferences: { get: async () => ({ namespace, scopeId }) },
          environment: { getSnapshot: () => ({ user: { id: user } }) } },
        get: route => route === 'reports/catalog' ? pending.promise : undefined,
      })
      await settle()
      return Boolean(mounted.element.querySelector('.mg-card'))
    }
    assert.equal(await preview('server-a', 'scope-a'), true)
    assert.equal(await preview('server-b', 'scope-a'), false)
    assert.equal(await preview('server-a', 'scope-b'), false)
    assert.equal(await preview('server-a', 'scope-a', 82), false)
    assert.equal(await preview('server-a', ''), false)
    records.values().next().value.catalog.scope_id = 'tampered'
    assert.equal(await preview('server-a', 'scope-a'), false)
    pending.resolve(envelope(mobileCatalog))
    await settle()
    delete globalThis.indexedDB
  })

  console.log(JSON.stringify({ kind: 'offline_mounted_vue_dom', real_browser_paint: false,
    fixture_groups: fixture.items.length, checks: results, passed: results.length }, null, 2))
} finally {
  mounted?.app.unmount()
  await unlink(temporary)
  await window.happyDOM.abort()
  window.close()
}
