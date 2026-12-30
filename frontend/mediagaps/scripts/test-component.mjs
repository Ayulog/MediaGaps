import assert from 'node:assert/strict'
import { test } from 'node:test'
import fs from 'node:fs'
import vm from 'node:vm'
import { createRequire } from 'node:module'
import { parse, compileScript } from 'vue/compiler-sfc'
import ts from 'typescript'

// Execute the actual SFC setup with Vue reactivity and mock host boundaries.
// This exercises action guards without rendering or calling a live MP server.
const source = fs.readFileSync(new URL('../src/AppPage.vue', import.meta.url), 'utf8')
const descriptor = parse(source).descriptor
const script = compileScript(descriptor, { id: 'mediagaps-component-test' }).content
  .replace(/from '(\.\/[^']+)'/g, (_, p) => (p.endsWith('.vue') || p.endsWith('.ts') ? `from '${p}'` : `from '${p}.ts'`))
const compiled = ts.transpileModule(script, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText
const requireFromSource = createRequire(new URL('../src/AppPage.vue', import.meta.url))
const Vue = requireFromSource('vue')

function setup({ get, post, manage } = {}) {
  const unmount = []
  const mockedVue = { ...Vue, inject: (_key, fallback) => fallback, watch: () => {},
    onMounted: () => {}, onUnmounted: fn => unmount.push(fn) }
  const exports = {}
  const context = {
    exports,
    require: name => {
      if (name === 'vue') return mockedVue
      if (name.endsWith('.vue')) return { default: {} }
      return requireFromSource(name)
    },
    window: { location: { origin: 'https://fixture.invalid' } }, localStorage: { getItem: () => null, setItem() {} },
    console: { info() {}, warn() {}, error() {} }, performance,
    setTimeout: () => 1, clearTimeout() {}, AbortController,
  }
  vm.runInNewContext(compiled, context)
  const envelope = result => ({ api_version: 1, code: 'OK', result })
  const api = { get: get || (async () => envelope({ report: { generation: 'new' }, items: [] })),
    post: post || (async () => envelope({})) }
  const state = exports.default.setup({ api, pluginId: 'MediaGaps', subscriptionManager: manage }, { expose() {} })
  return { state, unmount: () => unmount.forEach(fn => fn()) }
}

test('a cached preview cannot invoke native subscription management or immediate search', async () => {
  const calls = []
  const { state } = setup({ manage: async request => { calls.push(request); return { success: true } } })
  state.catalogFetched.value = true
  state.catalog.value = { preview: true, report: { generation: 'cached' } }
  await state.manageSubscription({ subscription_ids: [42] }, 'edit')
  await state.manageSubscription({ subscription_ids: [42] }, 'search')
  assert.equal(calls.length, 0)
  state.catalog.value = { report: { generation: 'current' } }
  await state.manageSubscription({ subscription_ids: [42] }, 'search')
  assert.equal(calls.length, 1)
  assert.equal(calls[0].action, 'search')
})

test('unmount blocks native management even if a previously fetched catalog remains in memory', async () => {
  let calls = 0
  const { state, unmount } = setup({ manage: async () => { calls += 1; return { success: true } } })
  state.catalogFetched.value = true
  state.catalog.value = { report: { generation: 'current' } }
  unmount()
  await state.manageSubscription({ subscription_ids: [42] }, 'edit')
  assert.equal(calls, 0)
})

test('a baseline completing before the first task read still triggers a report refresh', async () => {
  let reportReads = 0
  const envelope = result => ({ api_version: 1, code: 'OK', result })
  const { state } = setup({
    post: async () => envelope({ id: 'baseline-1', kind: 'baseline', state: 'QUEUED' }),
    get: async path => {
      if (path.endsWith('/scans')) return envelope([{ id: 'baseline-1', kind: 'baseline', state: 'SUCCEEDED' }])
      reportReads += 1
      return envelope({ report: { generation: 'complete' }, items: [] })
    },
  })
  await state.startScan('baseline')
  await new Promise(resolve => setImmediate(resolve))
  assert.equal(reportReads, 1)
  assert.equal(state.catalog.value.report.generation, 'complete')
})

test('silent catalog refresh sends etag and keeps existing items when backend returns unchanged', async () => {
  const paths = []
  const envelope = result => ({ api_version: 1, code: 'OK', result })
  const { state } = setup({
    get: async path => {
      paths.push(path)
      if (path.includes('etag=etag-1')) {
        return envelope({ unchanged: true, etag: 'etag-1', coverage: { status: 'fresh', refresh_pending: false } })
      }
      return envelope({
        etag: 'etag-1',
        report: { generation: 'g1' },
        items: [{ key: 'movie:1', title: '测试电影', media_type: 'movie', movies: [] }],
        coverage: { status: 'stale', refresh_pending: false },
      })
    },
  })
  await state.refreshCatalog(false)
  assert.equal(state.catalog.value.items.length, 1)
  await state.refreshCatalog(true)
  assert.ok(paths[1].includes('reports/catalog?etag=etag-1'))
  assert.equal(state.catalog.value.items.length, 1)
  assert.equal(state.catalog.value.coverage.status, 'fresh')
})

test('v0.5.8 resourceSearch prefers standalone season_name and supports explicit mode switching', () => {
  const { state } = setup()
  const standalone = { media_type: 'tv', media_id: '75095', title: '河西走廊', season: 2, season_name: '河西走廊之嘉峪关', season_name_standalone: true }
  assert.equal(state.resourceSearch(standalone, 'auto').keyword, '河西走廊之嘉峪关')
  assert.equal(state.resourceSearch(standalone, 'season_code').keyword, '河西走廊 S02')

  const subtitle = { media_type: 'tv', media_id: '30984', title: '死神', season: 2, season_name: '千年血战篇', season_name_standalone: false }
  assert.equal(state.resourceSearch(subtitle, 'auto').keyword, '死神 S02')
  assert.equal(state.resourceSearch(subtitle, 'season_name').keyword, '死神 千年血战篇')
})
