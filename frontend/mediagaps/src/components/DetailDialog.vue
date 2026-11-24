<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import PosterImage from '../PosterImage'
import type { PosterSettings } from '../presentation'
import { singleMovieCard, targetFromMovie, type CatalogItem } from '../catalog'
import {
  LABELS, ratingLabel, seasonLabel, missingText, diagnosticSummary,
  subscriptionStateLabel, subscriptionRangeText, isSubscriptionActiveState,
} from '../formatters'

const props = defineProps<{
  detail: { kind: 'movie' | 'tvgroup' | 'tv'; card: CatalogItem; group?: any } | null
  detailMovies: CatalogItem[]
  detailRows: CatalogItem[]
  posterConfig?: PosterSettings
  loading: boolean
  mutationsReady: boolean
  batchBusy: boolean
  busyKeys: Set<string>
}>()

const emit = defineEmits<{
  (e: 'close'): void
  (e: 'quick-card', card: CatalogItem, intent?: 'fill_gap' | 'upgrade'): void
  (e: 'quick-movie', target: CatalogItem): void
  (e: 'batch-movies', targets: CatalogItem[], upgrade: boolean): void
  (e: 'native-subscribe', card: CatalogItem): void
  (e: 'mp-search', card: CatalogItem): void
  (e: 'mp-detail', card: CatalogItem): void
  (e: 'manage-sub', card: CatalogItem, action: 'edit' | 'search'): void
  (e: 'refresh-group', card: CatalogItem): void
  (e: 'ignore-card', card: CatalogItem): void
  (e: 'ignore-episode', row: CatalogItem): void
  (e: 'open-season', season: CatalogItem): void
  (e: 'load-versions', row: CatalogItem): void
}>()

const dialogEl = ref<HTMLDialogElement | null>(null)
const detailMovieSelection = ref<string[]>([])
const episodeFilter = ref<'all' | 'missing' | 'unverified' | 'future' | 'owned'>('all')

const isBusy = (key: string) => props.busyKeys.has(key)

watch(() => props.detail, async (value, prev) => {
  if (value?.card?.key !== prev?.card?.key || value?.kind !== prev?.kind) {
    detailMovieSelection.value = []
    episodeFilter.value = 'all'
  }
  await nextTick()
  if (value && dialogEl.value && !dialogEl.value.open) dialogEl.value.showModal()
  if (!value && dialogEl.value?.open) dialogEl.value.close()
})

function onBackdropClick(event: MouseEvent) {
  if (event.target === dialogEl.value) emit('close')
}

const subscriptions = computed<CatalogItem[]>(() => props.detail?.card?.subscriptions || [])

function toggleDetailMovie(key: string) {
  detailMovieSelection.value = detailMovieSelection.value.includes(key)
    ? detailMovieSelection.value.filter(item => item !== key)
    : [...detailMovieSelection.value, key]
}

function submitSelectedMovies(upgrade: boolean) {
  const card = props.detail?.card
  const movies = card?.movies || []
  const selected = movies.filter((movie: any) => detailMovieSelection.value.includes(movie.key))
  const keys = new Set(selected.map((movie: CatalogItem) => String(movie.media_id)))
  const targets = !upgrade
    ? (card?.actionable_targets || []).filter((target: CatalogItem) => keys.has(String(target.media_id)))
    : selected.filter((movie: CatalogItem) => movie.inventory_state === 'owned' && !movie.ignored).map(targetFromMovie)
  emit('batch-movies', targets, upgrade)
}

function matchesEpisodeFilter(row: CatalogItem, filter: string): boolean {
  if (filter === 'all') return true
  if (filter === 'future') return row.eligibility === 'future'
  if (filter === 'missing') return row.eligibility === 'eligible' && row.inventory_state === 'missing'
  if (filter === 'unverified') return row.eligibility === 'eligible' && row.inventory_state === 'unverified'
  if (filter === 'owned') return row.inventory_state === 'owned'
  return true
}

const episodeCounts = computed(() => {
  const rows = props.detailRows || []
  return {
    all: rows.length,
    missing: rows.filter(r => matchesEpisodeFilter(r, 'missing')).length,
    unverified: rows.filter(r => matchesEpisodeFilter(r, 'unverified')).length,
    future: rows.filter(r => matchesEpisodeFilter(r, 'future')).length,
    owned: rows.filter(r => matchesEpisodeFilter(r, 'owned')).length,
  }
})

const filteredEpisodes = computed(() => (props.detailRows || []).filter(row => matchesEpisodeFilter(row, episodeFilter.value)))

const episodeFilterLabels: ReadonlyArray<readonly ['all' | 'missing' | 'unverified' | 'future' | 'owned', string]> = [
  ['all', '全部'],
  ['missing', '缺失'],
  ['unverified', '待核实'],
  ['future', '未播'],
  ['owned', '已拥有'],
]
</script>

<template>
  <dialog ref="dialogEl" class="mg-dialog" aria-label="媒体缺口详情" @click="onBackdropClick" @cancel.prevent="emit('close')">
    <div v-if="detail" class="mg-dialog-body">
      <div class="mg-dialog-head">
        <div>
          <h2>{{ detail.card.title || detail.card.key }}</h2>
          <small v-if="detail.card.original_title && detail.card.original_title !== detail.card.title" class="mg-muted">
            {{ detail.card.original_title }}
          </small>
        </div>
        <button type="button" @click="emit('close')">关闭</button>
      </div>

      <section v-if="subscriptions.length" class="mg-sub-box" aria-label="已匹配的 MoviePilot 订阅">
        <h4>已匹配的 MoviePilot 订阅 ({{ subscriptions.length }})</h4>
        <div class="mg-sub-list">
          <div v-for="sub in subscriptions" :key="sub.id ?? `${sub.media_id}-${sub.season}`" class="mg-sub-row">
            <span class="mg-sub-id">#{{ sub.id }}</span>
            <span class="mg-badge" :class="isSubscriptionActiveState(sub.state) ? 'mg-badge-green' : 'mg-badge-amber'">{{ subscriptionStateLabel(sub.state) }}</span>
            <span class="mg-badge" :class="sub.best_version ? 'mg-badge-amber' : 'mg-badge-neutral'">
              {{ sub.best_version ? '洗版模式' : '普通模式' }}
            </span>
            <span v-if="subscriptionRangeText(sub)" class="mg-muted">{{ subscriptionRangeText(sub) }}</span>
            <span class="mg-spacer"></span>
            <button v-if="sub.id != null" type="button" :disabled="!mutationsReady" class="mg-small" @click="emit('manage-sub', { subscription_ids: [sub.id] }, 'edit')">管理</button>
            <button v-if="sub.id != null" type="button" :disabled="!mutationsReady" class="mg-small" @click="emit('manage-sub', { subscription_ids: [sub.id] }, 'search')">搜索</button>
          </div>
        </div>
      </section>

      <template v-if="detail.kind === 'movie'">
        <p class="mg-muted">选择电影后可以直接订阅，或交给 MoviePilot 原生搜索/详情。</p>
        <div class="mg-detail-movies">
          <article v-for="movie in detailMovies" :key="movie.key" class="mg-detail-movie">
            <label class="mg-check"><input type="checkbox" :checked="detailMovieSelection.includes(movie.key)" @change="toggleDetailMovie(movie.key)"></label>
            <PosterImage :value="movie.poster" :settings="posterConfig" />
            <div class="mg-detail-movie-main">
              <b>{{ movie.title }}</b>
              <span v-if="movie.year"> · {{ movie.year }}</span>
              <p>
                {{ ratingLabel(movie) }} · {{ movie.eligibility === 'future' ? `即将上映${movie.date ? ' ' + movie.date : ''}` : (LABELS[movie.inventory_state] || movie.inventory_state) }}
                <span v-if="movie.covered || (movie.subscription_ids || []).length"> · 已订阅</span>
              </p>
            </div>
            <div class="mg-card-actions">
              <button
                v-if="movie.inventory_state !== 'owned' && movie.eligibility === 'eligible' && !movie.ignored"
                type="button"
                :disabled="!mutationsReady || batchBusy"
                class="mg-small mg-primary"
                @click.stop="emit('quick-movie', targetFromMovie(movie))"
              >一键订阅</button>
              <button type="button" :disabled="!mutationsReady || isBusy(movie.key) || batchBusy" class="mg-small" @click.stop="emit('native-subscribe', singleMovieCard(movie))">MP 订阅</button>
              <button type="button" class="mg-small" @click.stop="emit('mp-search', singleMovieCard(movie))">MP 搜索</button>
              <button type="button" class="mg-small" @click.stop="emit('mp-detail', singleMovieCard(movie))">MP 详情</button>
              <button type="button" :disabled="!mutationsReady || isBusy(movie.key)" class="mg-small mg-muted" @click.stop="emit('ignore-card', singleMovieCard(movie))">忽略</button>
            </div>
          </article>
        </div>
        <div class="mg-dialog-actions">
          <button type="button" @click="detailMovieSelection = (detail.card.movies || []).map((movie: any) => movie.key)">全选电影</button>
          <button type="button" class="mg-primary" :disabled="loading || batchBusy || !mutationsReady || !detailMovieSelection.length" @click="submitSelectedMovies(false)">批量补缺选中项</button>
          <button type="button" :disabled="loading || batchBusy || !mutationsReady || !detailMovieSelection.length" @click="submitSelectedMovies(true)">批量洗版选中项</button>
          <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('refresh-group', detail.card)">{{ isBusy(detail.card.key) ? '复核中…' : '复核入库' }}</button>
        </div>
      </template>

      <template v-else-if="detail.kind === 'tvgroup'">
        <p class="mg-muted">同一部剧的多个季，点季标签或下方按钮单独处理；一键补缺会提交所有待补季。</p>
        <div class="mg-dialog-actions">
          <button type="button" class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'fill_gap')">一键补缺本剧所有待补季</button>
          <button type="button" @click="emit('native-subscribe', detail.card)">MP 订阅</button>
          <button type="button" @click="emit('mp-search', detail.card)">MP 搜索</button>
          <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('refresh-group', detail.card)">{{ isBusy(detail.card.key) ? '复核中…' : '复核入库' }}</button>
        </div>
        <div class="mg-season-list">
          <button v-for="season in detail.card.seasons || []" :key="season.key" type="button" class="mg-season-row" @click="emit('open-season', season)">
            <b>第 {{ season.season }} 季</b>
            <span>{{ missingText(season) }}</span>
            <span>{{ season.summary?.owned || 0 }} / {{ season.summary?.expected || 0 }}</span>
          </button>
        </div>
      </template>

      <template v-else>
        <p class="mg-scope-note">本季补缺会创建该季的 MoviePilot 订阅，由 MP 按当前规则追踪；不限制为页面列出的少数集。</p>
        <p class="mg-muted">{{ seasonLabel(detail.card) }} · 拥有 {{ detail.card.summary?.owned || 0 }} / 应有 {{ detail.card.summary?.expected || 0 }} · {{ missingText(detail.card) }}</p>
        <div class="mg-dialog-actions">
          <button type="button" class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'fill_gap')">一键订阅本季</button>
          <button type="button" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'upgrade')">本季洗版</button>
          <button type="button" @click="emit('native-subscribe', detail.card)">MP 订阅</button>
          <button type="button" @click="emit('mp-search', detail.card)">MP 搜索本季</button>
          <button type="button" @click="emit('mp-detail', detail.card)">MP 详情</button>
          <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('refresh-group', detail.card)">{{ isBusy(detail.card.key) ? '复核中…' : '复核入库' }}</button>
        </div>

        <div class="mg-episode-filters" role="group" aria-label="分集状态筛选">
          <button
            v-for="[key, label] in episodeFilterLabels"
            :key="key"
            type="button"
            class="mg-small"
            :class="{ 'is-active': episodeFilter === key }"
            @click="episodeFilter = key"
          >{{ label }} <b>{{ episodeCounts[key] }}</b></button>
        </div>

        <div class="mg-episode-list">
          <p v-if="!filteredEpisodes.length" class="mg-muted">当前筛选下暂无分集。</p>
          <article v-for="row in filteredEpisodes" :key="row.key" class="mg-episode" :class="{ 'is-ignored': row.ignored }">
            <span class="mg-episode-no">{{ row.episode != null ? `E${String(row.episode).padStart(2, '0')}` : '季' }}</span>
            <span class="mg-episode-state">{{ LABELS[row.inventory_state] || row.inventory_state }}</span>
            <span v-if="row.inventory_state === 'unverified' && row.eligibility === 'eligible' && diagnosticSummary(row.diagnostic_codes)" class="mg-muted">
              ({{ diagnosticSummary(row.diagnostic_codes) }})
            </span>
            <span class="mg-muted">{{ LABELS[row.eligibility] || row.eligibility }}</span>
            <span v-if="row.date" class="mg-muted">{{ row.date }}</span>
            <span v-if="row.ignored" class="mg-badge mg-badge-neutral">已忽略</span>
            <span class="mg-spacer"></span>
            <button type="button" class="mg-small" @click="emit('load-versions', row)">版本</button>
            <button
              v-if="!row.ignored"
              type="button"
              :disabled="!mutationsReady || isBusy(row.key)"
              class="mg-small mg-muted"
              @click="emit('ignore-episode', row)"
            >忽略本集</button>
            <details v-if="row.versions">
              <summary>Emby 版本</summary>
              <p v-for="(version, index) in row.versions.versions || []" :key="index">
                {{ version.Name || version.Id }} · {{ version.Width }}x{{ version.Height }} · {{ version.VideoCodec }}
              </p>
            </details>
          </article>
        </div>
      </template>
    </div>
  </dialog>
</template>

<style scoped>
.mg-dialog {
  width: min(920px, calc(100vw - 28px)); max-height: 86vh; overflow: auto;
  border: 1px solid var(--mg-border); border-radius: 16px; padding: 0;
  background: var(--mg-surface); color: var(--mg-text); box-shadow: 0 24px 90px #0005;
}
.mg-dialog::backdrop { background: #12281f8a; }
.mg-dialog button {
  font: inherit; border: 1px solid var(--mg-border); background: var(--mg-surface);
  color: var(--mg-text); border-radius: 9px; padding: 7px 11px; cursor: pointer;
}
.mg-dialog button:hover { border-color: var(--mg-accent); }
.mg-dialog button:disabled { opacity: .45; cursor: default; }
.mg-dialog .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: #fff; font-weight: 700; }
.mg-dialog .mg-small { padding: 5px 9px; font-size: 12px; }
.mg-dialog .mg-muted { color: var(--mg-muted); }
.mg-dialog .mg-spacer { flex: 1; }
.mg-dialog-body { padding-bottom: 4px; }
.mg-dialog-head {
  display: flex; justify-content: space-between; gap: 10px; align-items: center;
  padding: 16px 18px; border-bottom: 1px solid var(--mg-border);
  position: sticky; top: 0; background: var(--mg-surface); z-index: 2;
}
.mg-dialog-head h2 { margin: 0; font-size: 20px; color: var(--mg-text); }
.mg-dialog-body > p,
.mg-dialog-body > .mg-dialog-actions,
.mg-dialog-body > .mg-season-list,
.mg-dialog-body > .mg-detail-movies,
.mg-dialog-body > .mg-episode-list,
.mg-dialog-body > .mg-episode-filters,
.mg-dialog-body > .mg-sub-box { margin-left: 18px; margin-right: 18px; }
.mg-dialog-body > p { margin-top: 12px; }
.mg-scope-note { color: var(--mg-muted); font-size: 12px; line-height: 1.5; }
.mg-dialog-actions, .mg-card-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-dialog-actions { margin-top: 12px; margin-bottom: 12px; }
.mg-sub-box {
  margin-top: 12px; padding: 10px 12px; border: 1px solid var(--mg-border);
  border-radius: 10px; background: var(--mg-raised);
}
.mg-sub-box h4 { margin: 0 0 8px; font-size: 13px; color: var(--mg-text); }
.mg-sub-list { display: flex; flex-direction: column; gap: 6px; }
.mg-sub-row { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; font-size: 12px; }
.mg-sub-id { font-weight: 700; color: var(--mg-accent); }
.mg-badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 7px; font-size: 11px; font-weight: 700; }
.mg-badge-green { color: var(--mg-accent); background: var(--mg-accent-soft); }
.mg-badge-amber { color: var(--mg-warning); background: var(--mg-warning-bg); }
.mg-badge-neutral { color: var(--mg-muted); background: var(--mg-surface); border: 1px solid var(--mg-border); }
.mg-detail-movies { display: flex; flex-direction: column; gap: 8px; margin-bottom: 14px; }
.mg-detail-movie { display: flex; align-items: center; gap: 10px; padding: 9px; border: 1px solid var(--mg-border); border-radius: 10px; }
.mg-check {
  display: grid; place-items: center; width: 26px; height: 26px;
  border-radius: 7px; background: var(--mg-surface); border: 1px solid var(--mg-border); flex: none;
}
.mg-check input { width: 15px; height: 15px; accent-color: var(--mg-accent); cursor: pointer; }
.mg-detail-movie :deep(img) { width: 42px; height: 60px; object-fit: cover; border-radius: 5px; background: var(--mg-raised); }
.mg-detail-movie-main { min-width: 140px; flex: 1; }
.mg-detail-movie-main p { margin: 3px 0 0; color: var(--mg-muted); font-size: 12px; }
.mg-season-list { display: flex; flex-direction: column; gap: 7px; margin-top: 14px; margin-bottom: 16px; }
.mg-season-row { display: grid; grid-template-columns: 90px 1fr auto; gap: 10px; text-align: left; align-items: center; }
.mg-episode-filters { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
.mg-episode-filters button { border-radius: 999px; background: var(--mg-raised); }
.mg-episode-filters button.is-active { background: var(--mg-primary); border-color: var(--mg-accent); color: #fff; }
.mg-episode-filters button.is-active b { color: #fff; }
.mg-episode-list { display: flex; flex-direction: column; gap: 4px; margin-top: 10px; margin-bottom: 20px; }
.mg-episode {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  padding: 7px 9px; border-top: 1px solid var(--mg-border); font-size: 13px;
}
.mg-episode.is-ignored { opacity: .65; }
.mg-episode-no { min-width: 40px; font-weight: 800; color: var(--mg-accent); }
.mg-episode-state { min-width: 60px; }
.mg-episode details { flex-basis: 100%; color: var(--mg-muted); }
</style>
