<script setup lang="ts">
import { ref, computed, watch, onUnmounted } from 'vue'
import type { CatalogPreferences } from '../catalog'
import { STATUS_LABELS, STATUS_ORDER } from '../formatters'

const props = defineProps<{
  preferences: CatalogPreferences
  libraries: Array<{ id: string; name: string; type?: string }>
  counts: Record<string, number>
  displayCount: number
  selectedCount: number
  catalogPreview: boolean
  mutationsReady: boolean
  narrow: boolean
  directChoices: boolean
  activeFilterCount: number
  rangeError: string
  observedAt?: string | null
}>()

const emit = defineEmits<{
  (e: 'select-all'): void
  (e: 'invert'): void
  (e: 'clear-selection'): void
  (e: 'clear-filters'): void
  (e: 'recent-years', count: number): void
  (e: 'almost-complete'): void
  (e: 'export-gaps'): void
}>()

const mediaTypes = [
  { id: 'all', name: '全部', desktop: '全部（合集 + 剧集）' },
  { id: 'movie', name: '电影单片', desktop: '电影（按单片）' },
  { id: 'collection', name: '电影合集' },
  { id: 'tv', name: '电视剧' },
]
const libraryOptions = computed(() => [{ id: 'all', name: '全部媒体库' }, ...props.libraries])

const mobileOpen = ref(false)
const filtersVisible = computed(() => !props.narrow || mobileOpen.value)
const moreFilters = ref(false)

function closeMobileFilters() {
  if (!mobileOpen.value) return false
  mobileOpen.value = false
  return true
}
defineExpose({ closeMobileFilters })
watch(() => props.narrow, () => closeMobileFilters())

const mobileCount = computed(() => props.activeFilterCount + [
  props.preferences.typeFilter !== 'all', !props.preferences.groupTvSeasons,
  props.preferences.includeUpcoming, Boolean(props.preferences.secondarySort),
].filter(Boolean).length)
const visibleStatuses = computed(() =>
  props.preferences.includeUpcoming ? STATUS_ORDER : STATUS_ORDER.filter(s => s !== 'future'),
)
const localSearch = ref(props.preferences.searchQuery)
let searchTimer: ReturnType<typeof setTimeout> | null = null

watch(() => props.preferences.searchQuery, (val) => {
  if (val !== localSearch.value) localSearch.value = val
})

function onSearchInput(event: Event) {
  const value = (event.target as HTMLInputElement).value
  localSearch.value = value
  if (searchTimer) clearTimeout(searchTimer)
  if (!value) {
    props.preferences.searchQuery = ''
    return
  }
  searchTimer = setTimeout(() => {
    searchTimer = null
    props.preferences.searchQuery = value
  }, 180)
}

function flushSearch() {
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  props.preferences.searchQuery = localSearch.value
}

function clearSearch() {
  if (searchTimer) { clearTimeout(searchTimer); searchTimer = null }
  localSearch.value = ''
  props.preferences.searchQuery = ''
}

onUnmounted(() => { if (searchTimer) clearTimeout(searchTimer) })
</script>

<template>
  <div class="mg-panel mg-filter-panel" :class="{ 'is-expanded': mobileOpen }">
    <div class="mg-search-row">
      <div class="mg-search">
        <span class="mg-search-icon">⌕</span>
        <input
          :value="localSearch"
          type="search"
          placeholder="搜索片名、原名、拼音首字母、ID；支持空格多词与 -排除…"
          aria-label="搜索缺口"
          @input="onSearchInput"
          @keydown.enter="flushSearch"
        >
        <button v-if="localSearch" type="button" class="mg-clear" aria-label="清空搜索" @click="clearSearch">×</button>
      </div>
      <button v-if="narrow" type="button" class="mg-mobile-filter" :aria-expanded="mobileOpen"
        aria-controls="mg-basic-filters" @click="mobileOpen = !mobileOpen">
        {{ mobileOpen ? '收起' : '筛选' }}<b v-if="mobileCount">{{ mobileCount }}</b>
      </button>
      <div id="mg-basic-filters" v-show="filtersVisible" class="mg-basic-filters">
        <template v-if="directChoices">
          <div class="mg-choices mg-type-choices" role="group" aria-label="媒体类型">
            <button v-for="type in mediaTypes" :key="type.id" type="button"
              :aria-pressed="preferences.typeFilter === type.id" @click="preferences.typeFilter = type.id">
              {{ type.name }}
            </button>
          </div>
          <div v-if="libraries.length" class="mg-choices mg-library-choices" role="group" aria-label="媒体库筛选">
            <button v-for="lib in libraryOptions" :key="lib.id" type="button"
              :aria-pressed="preferences.libraryFilter === lib.id" @click="preferences.libraryFilter = lib.id">
              {{ lib.name }}
            </button>
          </div>
        </template>
        <template v-else>
          <select v-model="preferences.typeFilter" aria-label="媒体类型">
            <option v-for="type in mediaTypes" :key="type.id" :value="type.id">{{ type.desktop || type.name }}</option>
          </select>
          <select v-if="libraries.length" v-model="preferences.libraryFilter" aria-label="媒体库筛选">
            <option v-for="lib in libraryOptions" :key="lib.id" :value="lib.id">{{ lib.name }}</option>
          </select>
        </template>
        <label class="mg-inline-check"><input v-model="preferences.groupTvSeasons" type="checkbox"> 同剧多季合并</label>
        <label class="mg-inline-check" title="开启后显示即将上映/未播项目，并并入待补缺以便一键预订阅"><input v-model="preferences.includeUpcoming" type="checkbox"> 包含即将上映</label>
        <select v-model="preferences.sortBy" aria-label="排序字段">
          <option value="missing">确定缺失数量</option>
          <option value="gaps">全部缺口数量</option>
          <option value="unverified">待核实数量</option>
          <option value="completion">完整率</option>
          <option value="rating">TMDB 评分</option>
          <option value="year">年份</option>
          <option value="title">片名自然排序</option>
        </select>
        <select v-model="preferences.sortDirection" aria-label="排序方向">
          <option value="desc">降序</option>
          <option value="asc">升序</option>
        </select>
        <button type="button" :class="{ 'is-active': moreFilters }" :aria-expanded="moreFilters" @click="moreFilters = !moreFilters">
          更多筛选{{ activeFilterCount ? ` (${activeFilterCount})` : '' }}
        </button>
      </div>
      <div class="mg-view-toggle" role="group" aria-label="视图">
        <button type="button" :class="{ 'is-active': preferences.viewMode === 'grid' }" @click="preferences.viewMode = 'grid'">▦ 海报</button>
        <button type="button" :class="{ 'is-active': preferences.viewMode === 'list' }" @click="preferences.viewMode = 'list'">☷ 列表</button>
      </div>
    </div>

    <div v-if="moreFilters && filtersVisible" class="mg-more-filters">
      <label>第二排序
        <select v-model="preferences.secondarySort">
          <option value="">无</option>
          <option value="rating">TMDB 评分</option>
          <option value="year">年份</option>
          <option value="title">片名</option>
        </select>
      </label>
      <label v-if="preferences.secondarySort">第二排序方向
        <select v-model="preferences.secondaryDirection">
          <option value="asc">升序</option>
          <option value="desc">降序</option>
        </select>
      </label>
      <label>最低 TMDB 评分<input v-model.number="preferences.ratingMin" :disabled="preferences.unratedOnly" type="number" inputmode="decimal" min="0" max="10" step="0.1" placeholder="不限"></label>
      <label>最少评分人数<input v-model.number="preferences.votesMin" type="number" inputmode="numeric" min="0" step="1" placeholder="不限"></label>
      <label class="mg-inline-check"><input v-model="preferences.unratedOnly" type="checkbox"> 仅未评分或无评分数据</label>
      <div class="mg-year-presets">
        <button type="button" @click="emit('recent-years', 5)">近 5 年</button>
        <button type="button" @click="emit('recent-years', 10)">近 10 年</button>
        <button type="button" @click="emit('almost-complete')">差一步凑齐</button>
      </div>
      <label>缺口性质
        <select v-model="preferences.gapFilter">
          <option value="all">不限</option>
          <option value="confirmed">有确定缺失</option>
          <option value="storage_pending">含存储已有待入库</option>
          <option value="numbering_conflict">含季号错位（疑似误报）</option>
          <option value="unverified">含待核实</option>
          <option value="verified">无待核实</option>
        </select>
      </label>
      <label>订阅覆盖
        <select v-model="preferences.subscriptionFilter">
          <option value="all">不限</option>
          <option value="none">未订阅</option>
          <option value="partial">部分覆盖</option>
          <option value="full">全部覆盖 / 已订阅</option>
        </select>
      </label>
      <label>剧集缺口
        <select v-model="preferences.seasonGapFilter">
          <option value="all">不限</option>
          <option value="whole">含整季确定缺失</option>
          <option value="partial">含部分缺集的季</option>
        </select>
      </label>
      <label>年份从<input v-model.number="preferences.yearMin" type="number" inputmode="numeric" min="1800" max="2200" placeholder="不限"></label>
      <label>年份至<input v-model.number="preferences.yearMax" type="number" inputmode="numeric" min="1800" max="2200" placeholder="不限"></label>
      <label>完整率 ≥ %<input v-model.number="preferences.completionMin" type="number" inputmode="numeric" min="0" max="100" placeholder="不限"></label>
      <label>完整率 ≤ %<input v-model.number="preferences.completionMax" type="number" inputmode="numeric" min="0" max="100" placeholder="不限"></label>
      <label>确定缺失 ≥<input v-model.number="preferences.missingMin" type="number" inputmode="numeric" min="0" placeholder="不限"></label>
      <p class="mg-filter-note">搜索支持中文拼音/首字母、外文原名、多词空格（AND）及 -词排除；电视剧使用整剧评分及首播年份，合集按匹配成员筛选。</p>
    </div>
    <p v-if="rangeError" class="mg-read-error">{{ rangeError }}</p>

    <div class="mg-pills" role="group" aria-label="状态筛选">
      <button
        v-for="status in visibleStatuses"
        :key="status"
        type="button"
        :class="{ 'is-active': preferences.statusFilter === status }"
        @click="preferences.statusFilter = status"
      >
        {{ STATUS_LABELS[status] }} <b>{{ catalogPreview ? '—' : counts[status] || 0 }}</b>
      </button>
    </div>

    <div v-show="filtersVisible" class="mg-select-tools">
      <button v-if="narrow" type="button" class="mg-show-results" @click="closeMobileFilters">查看 {{ displayCount }} 项结果</button>
      <span v-if="!narrow">{{ catalogPreview ? '预览' : '显示' }} {{ displayCount }} 项<span v-if="preferences.typeFilter !== 'movie' && preferences.groupTvSeasons">（剧集按剧合并）</span></span>
      <button type="button" :disabled="!mutationsReady" @click="emit('select-all')">全选当前结果 ({{ displayCount }})</button>
      <button type="button" :disabled="!mutationsReady" @click="emit('invert')">反选</button>
      <button v-if="selectedCount" type="button" @click="emit('clear-selection')">清空选择</button>
      <button type="button" @click="emit('clear-filters')">清空筛选</button>
      <button type="button" :disabled="!displayCount || catalogPreview" @click="emit('export-gaps')">导出清单</button>
      <span class="mg-spacer"></span>
      <small>报告 {{ observedAt ? new Date(observedAt).toLocaleString() : '尚未生成' }}</small>
    </div>
  </div>
</template>

<style scoped>
.mg-filter-panel {
  border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface);
  padding: 15px; margin-bottom: 16px; box-shadow: 0 8px 26px #1b4c3d0b;
}
.mg-filter-panel button, .mg-filter-panel select, .mg-filter-panel input { font: inherit; }
.mg-filter-panel button {
  border: 1px solid var(--mg-border); background: var(--mg-surface); color: var(--mg-text);
  border-radius: 9px; padding: 8px 12px; cursor: pointer;
}
.mg-filter-panel button:hover { border-color: var(--mg-accent); }
.mg-filter-panel button:disabled { opacity: .45; cursor: default; }
.mg-filter-panel button:focus-visible,
.mg-filter-panel input:focus-visible,
.mg-filter-panel select:focus-visible { outline: 2px solid var(--mg-accent); outline-offset: 2px; }
.mg-filter-panel input::placeholder { color: var(--mg-muted); opacity: .9; }
.mg-search-row { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }
.mg-search { position: relative; flex: 1 1 280px; min-width: 220px; }
.mg-search input {
  width: 100%; box-sizing: border-box; border: 1px solid var(--mg-border); border-radius: 10px;
  padding: 10px 34px 10px 33px; background: var(--mg-raised); color: var(--mg-text); outline: none;
}
.mg-search input:focus { border-color: var(--mg-accent); box-shadow: 0 0 0 3px #2478671a; }
.mg-search-icon { position: absolute; left: 11px; top: 8px; color: var(--mg-muted); font-size: 19px; pointer-events: none; }
.mg-clear { position: absolute; right: 4px; top: 4px; border: 0 !important; background: transparent !important; font-size: 18px; padding: 4px 8px !important; }
.mg-search-row select, .mg-more-filters select, .mg-more-filters input:not([type=checkbox]) {
  border: 1px solid var(--mg-border); border-radius: 9px; padding: 8px 9px;
  background: var(--mg-surface); color: var(--mg-text);
}
.mg-inline-check { display: inline-flex; align-items: center; gap: 5px; color: var(--mg-muted); font-size: 13px; white-space: nowrap; }
.mg-view-toggle { display: flex; border: 1px solid var(--mg-border); border-radius: 9px; overflow: hidden; }
.mg-view-toggle button { border: 0; border-radius: 0; padding: 8px 10px; }
.mg-view-toggle button.is-active { background: var(--mg-accent-soft); color: var(--mg-accent); font-weight: 700; }
.mg-more-filters {
  display: grid; grid-template-columns: repeat(auto-fit, minmax(155px, 1fr));
  gap: 12px; padding: 15px 0 5px; border-top: 1px solid var(--mg-border); margin-top: 12px;
}
.mg-more-filters label { display: flex; flex-direction: column; gap: 5px; font-size: 12px; color: var(--mg-muted); }
.mg-more-filters label.mg-inline-check { flex-direction: row; align-items: center; }
.mg-more-filters input:not([type=checkbox]), .mg-more-filters select { width: 100%; box-sizing: border-box; }
.mg-year-presets { display: flex; flex-wrap: wrap; gap: 6px; align-items: flex-end; }
.mg-filter-note { grid-column: 1 / -1; margin: 0; font-size: 12px; color: var(--mg-muted); }
.mg-read-error { color: var(--mg-error); margin: 8px 0 0; font-size: 13px; }
.mg-pills { display: flex; gap: 7px; flex-wrap: wrap; margin: 12px 0 10px; }
.mg-pills button { border: 1px solid var(--mg-border); background: var(--mg-raised); border-radius: 999px; padding: 7px 12px; font-size: 13px; }
.mg-pills button.is-active { border-color: var(--mg-accent); background: var(--mg-primary); color: var(--mg-on-primary, #fff); }
.mg-pills button.is-active b { color: var(--mg-on-primary, #fff); }
.mg-pills b { font-size: 11px; opacity: .85; margin-left: 3px; }
.mg-select-tools { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; color: var(--mg-muted); font-size: 12px; }
.mg-select-tools button { padding: 5px 8px; font-size: 12px; }
.mg-spacer { flex: 1; }
.mg-basic-filters { display: contents; }
.mg-choices {
  display: flex; flex-wrap: wrap; gap: 6px; grid-column: 1 / -1; min-width: 0; max-width: 100%;
}
.mg-choices button {
  min-height: 42px; padding: 7px 10px; font-size: 13px; overflow-wrap: anywhere;
}
.mg-type-choices button { flex: 1 0 auto; padding-inline: 6px; }
.mg-library-choices { max-height: 152px; overflow-y: auto; padding-block: 2px; }
.mg-library-choices button { border-radius: 22px; }
.mg-choices button[aria-pressed=true] {
  background: var(--mg-primary); border-color: var(--mg-accent); color: var(--mg-on-primary, #fff); font-weight: 700;
}
.mg-filter-panel select { appearance: auto; -webkit-appearance: menulist; }
.mg-filter-panel button { touch-action: manipulation; }
@media (max-width: 760px) {
  .mg-filter-panel { padding: 0; margin-bottom: 6px; border: 0; box-shadow: none; background: transparent; }
  .mg-filter-panel.is-expanded { background: var(--mg-raised); }
  .mg-search-row { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; gap: 5px; }
  .mg-search { min-width: 0; }
  .mg-search input { padding: 7px 25px; min-height: 38px; }
  .mg-search-icon { left: 7px; top: 5px; }
  .mg-view-toggle { grid-column: 2; grid-row: 1; }
  .mg-view-toggle button, .mg-filter-panel .mg-mobile-filter { padding: 6px; min-height: 36px; font-size: 12px; }
  .mg-filter-panel .mg-mobile-filter {
    display: inline-flex; align-items: center; justify-content: center; gap: 3px;
    grid-column: 3; grid-row: 1; min-width: 50px; min-height: 44px; font-size: 14px;
  }
  .mg-mobile-filter[aria-expanded=true], .mg-select-tools .mg-show-results {
    color: var(--mg-on-primary, #fff); background: var(--mg-primary); border-color: var(--mg-accent);
  }
  .mg-mobile-filter b { border-radius: 12px; padding: 1px 4px; color: var(--mg-on-primary, #fff); background: var(--mg-primary); }
  .mg-basic-filters {
    display: grid; grid-column: 1 / -1; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px; padding: 6px;
  }
  .mg-basic-filters select, .mg-basic-filters label, .mg-basic-filters button { min-width: 0; min-height: 42px; }
  .mg-basic-filters > select, .mg-basic-filters > button { grid-column: 1 / -1; }
  .mg-basic-filters label { white-space: normal; }
  .mg-more-filters { padding: 12px 6px; margin-top: 4px; }
  .mg-select-tools .mg-show-results { flex-basis: 100%; font-size: 14px; min-height: 42px; }
  .mg-pills { margin: 5px 0 0; flex-wrap: nowrap; overflow-x: auto; scrollbar-width: none; gap: 5px; }
  .mg-pills button { flex: none; padding: 6px 10px; min-height: 33px; font-size: 12px; }
  .mg-select-tools { margin-top: 8px; padding: 6px; }
  .mg-select-tools button { min-height: 36px; }
}
@media (pointer: coarse) {
  .mg-filter-panel select, .mg-filter-panel input { font-size: 16px; }
}
</style>
