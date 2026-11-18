/** Mount the real Vue SFC against an in-memory DOM and fake host transport.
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
  'HTMLDialogElement', 'MutationObserver', 'localStorage', 'Event', 'MouseEvent']) {
  Object.defineProperty(globalThis, name, { configurable: true, writable: true,
    value: name === 'window' ? window : window[name] })
}
const { createApp, nextTick } = await import('vue')
const filename = path.join(root, 'src/AppPage.vue')
const { descriptor } = compiler.parse(await readFile(filename, 'utf8'), { filename })
const scope = 'data-v-dom-regression'
const compiled = compiler.compileScript(descriptor, { id: scope, inlineTemplate: true })
const output = await esbuild.build({
  stdin: { contents: compiled.content, sourcefile: filename, resolveDir: path.dirname(filename), loader: 'ts' },
  bundle: true, format: 'esm', platform: 'browser', external: ['vue'], write: false,
})
const temporary = path.join(root, `.dom-test-AppPage-${process.pid}.mjs`)
await writeFile(temporary, output.outputFiles[0].text)
const Component = (await import(pathToFileURL(temporary).href)).default
Component.__scopeId = scope
const style = document.createElement('style')
style.textContent = compiler.compileStyle({ source: descriptor.styles[0].content, id: scope, scoped: true }).code
document.head.append(style)

function synthetic(count = 2590) {
  const items = Array.from({ length: count }, (_, index) => {
    const id = String(100000 + Math.floor(index / 2)), season = index % 2 + 1
    const target = { key: `tv:${id}:${season}`, media_source: 'themoviedb', media_type: 'tv', media_id: id,
      title: `示例剧集 ${id}`, season, year: 2000 + index % 26 }
    return { ...target, poster: null, ignored: false, covered: false, subscription_ids: [],
      missing_episodes: [8], unverified_episodes: [], owned_episodes: [1, 2, 3, 4, 5, 6, 7], movies: [],
      summary: { expected: 8, owned: 7, missing: 1, unverified: 0, completion: .875, actionable: 1 },
      actionable_targets: [target] }
  })
  return { generation: 'dom-fixture', report: { generation: 'dom-fixture', observed_at: '2026-11-16T00:00:00Z', metadata_complete: true },
    summary: { expected: count * 8, owned: count * 7, missing: count }, items,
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
      const route = url.split('/v1/')[1]; calls.push(['get', route])
      if (handlers.get) { const value = handlers.get(route); if (value !== undefined) return value }
      if (route === 'reports/catalog') return envelope(fixture)
      if (route === 'scans') return envelope([])
      if (route === 'settings') return envelope({ config: {}, revision: 'fixture' })
      throw new Error(`Unexpected GET ${route}`)
    },
    async post(url, body, options) {
      const route = url.split('/v1/')[1]; calls.push(['post', route, body, options])
      if (handlers.post) return handlers.post(route, body, options)
      throw new Error(`Unexpected POST ${route}`)
    },
  }
  const app = createApp(Component, { pluginId: 'MediaGaps', api })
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
    assert.equal(Number(button('待补缺').querySelector('b').textContent), expected)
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

  console.log(JSON.stringify({ kind: 'offline_mounted_vue_dom', real_browser_paint: false,
    fixture_groups: fixture.items.length, checks: results, passed: results.length }, null, 2))
} finally {
  mounted?.app.unmount()
  await unlink(temporary)
  await window.happyDOM.abort()
  window.close()
}
