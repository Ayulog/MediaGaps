<script setup lang="ts">
import { ref, computed, watch, nextTick } from 'vue'
import PosterImage from '../PosterImage'
import type { PosterSettings } from '../presentation'
import { singleMovieCard, targetFromMovie, type CatalogItem } from '../catalog'
import {
  LABELS, ratingLabel, seasonLabel, missingText, diagnosticSummary, episodeGroupBadge,
  subscriptionStateLabel, subscriptionRangeText, isSubscriptionActiveState,
} from '../formatters'

const props = defineProps<{
  detail: { kind: 'movie' | 'tvgroup' | 'tv'; card: CatalogItem; group?: any } | null
  canReturnToGroup: boolean
  detailMovies: CatalogItem[]
  detailRows: CatalogItem[]
  includeUpcoming?: boolean
  episodeGroupsInfo?: any
  episodeGroupsLoading?: boolean
  episodeGroupSaving?: boolean
  posterConfig?: PosterSettings
  loading: boolean
  mutationsReady: boolean
  batchBusy: boolean
  busyKeys: Set<string>
}>()

const emit = defineEmits<{
  (e: 'back'): void
  (e: 'close'): void
  (e: 'quick-card', card: CatalogItem, intent?: 'fill_gap' | 'upgrade'): void
  (e: 'quick-movie', target: CatalogItem): void
  (e: 'batch-movies', targets: CatalogItem[], upgrade: boolean): void
  (e: 'native-subscribe', card: CatalogItem): void
  (e: 'mp-search', card: CatalogItem, mode?: 'auto' | 'season_name' | 'season_code'): void
  (e: 'mp-detail', card: CatalogItem): void
  (e: 'manage-sub', card: CatalogItem, action: 'edit' | 'search'): void
  (e: 'refresh-group', card: CatalogItem): void
  (e: 'storage-sync', card: CatalogItem): void
  (e: 'storage-sync-unit', row: CatalogItem): void
  (e: 'ignore-card', card: CatalogItem): void
  (e: 'ignore-episode', row: CatalogItem): void
  (e: 'open-season', season: CatalogItem): void
  (e: 'load-versions', row: CatalogItem): void
  (e: 'load-episode-groups', mediaId: string, refresh?: boolean): void
  (e: 'select-episode-group', mediaId: string, mode: 'auto' | 'default' | 'group', episodeGroupId?: string | null): void
}>()

const dialogEl = ref<HTMLDialogElement | null>(null)
const detailMovieSelection = ref<string[]>([])
const episodeFilter = ref<'all' | 'missing' | 'storage_pending' | 'unverified' | 'future' | 'owned'>('all')
const versionPanelOpen = ref(false)

const isBusy = (key: string) => props.busyKeys.has(key)

watch(() => props.detail, async (value, prev) => {
  if (value?.card?.key !== prev?.card?.key || value?.kind !== prev?.kind) {
    if (dialogEl.value) dialogEl.value.scrollTop = 0
    detailMovieSelection.value = []
    episodeFilter.value = 'all'
    if (value?.card?.media_id !== prev?.card?.media_id) {
      versionPanelOpen.value = false
    }
  }
  await nextTick()
  if (value && dialogEl.value && !dialogEl.value.open) dialogEl.value.showModal()
  if (!value && dialogEl.value?.open) dialogEl.value.close()
})

watch(() => props.includeUpcoming, (val) => {
  if (!val && episodeFilter.value === 'future') episodeFilter.value = 'all'
})

function onBackdropClick(event: MouseEvent) {
  if (event.target === dialogEl.value) emit('close')
}

const subscriptions = computed<CatalogItem[]>(() => props.detail?.card?.subscriptions || [])
const isTvDetail = computed(() => props.detail?.kind === 'tvgroup' || props.detail?.kind === 'tv')
const tvMediaId = computed(() => isTvDetail.value ? String(props.detail?.card?.media_id || '') : '')
const currentEgBadge = computed(() => props.detail?.card ? episodeGroupBadge(props.detail.card) : null)
const numberingConflict = computed(() => {
  const card = props.detail?.card
  if (!card) return null
  if (card.numbering_conflict) return card.numbering_conflict
  if (card.isTvGroup && Array.isArray(card.seasons)) {
    return card.seasons.find((s: CatalogItem) => Boolean(s?.numbering_conflict))?.numbering_conflict || null
  }
  return null
})

function openVersionPanel() {
  if (!versionPanelOpen.value) toggleVersionPanel()
}

function optionConflictText(opt: any): string {
  const parts: string[] = []
  const extraSeasons: number[] = Array.isArray(opt?.extra_seasons) ? opt.extra_seasons : []
  if (extraSeasons.length) {
    const labels = extraSeasons.slice(0, 5).map((s: number) => `S${String(s).padStart(2, '0')}`).join('、')
    parts.push(`多出 ${labels}${extraSeasons.length > 5 ? ` 等${extraSeasons.length}季` : ''}`)
  }
  const ovSeasons = (Array.isArray(opt?.seasons) ? opt.seasons : []).filter((s: any) => Number(s?.extra || 0) > 0)
  if (ovSeasons.length) {
    const labels = ovSeasons.slice(0, 4).map((s: any) => `S${String(s.season).padStart(2, '0')}(+${s.extra}集)`).join('、')
    parts.push(`${labels} 超上限`)
  }
  return parts.join('；')
}

function shortLabel(text: unknown, limit = 14): string {
  const s = String(text || '').trim()
  return s.length > limit ? s.slice(0, limit - 1) + '…' : s
}

function padSeason(season: unknown): string {
  return String(season ?? 0).padStart(2, '0')
}

function toggleVersionPanel() {
  versionPanelOpen.value = !versionPanelOpen.value
  if (versionPanelOpen.value && tvMediaId.value) {
    if (!props.episodeGroupsInfo || String(props.episodeGroupsInfo.media_id) !== tvMediaId.value) {
      emit('load-episode-groups', tvMediaId.value, false)
    }
  }
}

function seasonBreakdownText(seasons: Array<{ season: number; episodes: number; owned: number; missing: number }>): string {
  if (!Array.isArray(seasons) || !seasons.length) return '无常规季'
  return seasons.slice(0, 8).map(s => `S${String(s.season).padStart(2, '0')} ${s.owned}/${s.episodes}`).join(' · ')
    + (seasons.length > 8 ? ` 等 ${seasons.length} 季` : '')
}

const visibleDetailMovies = computed(() => {
  const list = props.detailMovies || []
  if (props.includeUpcoming) return list
  return list.filter(m => m.eligibility !== 'future' || m.inventory_state === 'owned')
})

function toggleDetailMovie(key: string) {
  detailMovieSelection.value = detailMovieSelection.value.includes(key)
    ? detailMovieSelection.value.filter(item => item !== key)
    : [...detailMovieSelection.value, key]
}

function submitSelectedMovies(upgrade: boolean) {
  const card = props.detail?.card
  const movies = visibleDetailMovies.value
  const selected = movies.filter((movie: any) => detailMovieSelection.value.includes(movie.key))
  const keys = new Set(selected.map((movie: CatalogItem) => String(movie.media_id)))
  const baseTargets = card?.actionable_targets || []
  const targets = !upgrade
    ? baseTargets.filter((target: CatalogItem) => keys.has(String(target.media_id)))
    : selected.filter((movie: CatalogItem) => movie.inventory_state === 'owned' && !movie.ignored).map(targetFromMovie)
  emit('batch-movies', targets, upgrade)
}

function isStoragePresentRow(row: CatalogItem): boolean {
  if (!row) return false
  if (row.storage_state === 'present') return true
  const codes: string[] = Array.isArray(row.diagnostic_codes) ? row.diagnostic_codes : []
  return codes.includes('STORAGE_PRESENT_PENDING_SYNC') || codes.includes('STORAGE_SYNC_TIMEOUT')
}

function matchesEpisodeFilter(row: CatalogItem, filter: string): boolean {
  if (filter === 'all') return true
  if (filter === 'future') return row.eligibility === 'future'
  if (filter === 'missing') return row.eligibility === 'eligible' && row.inventory_state === 'missing'
  if (filter === 'storage_pending') return row.eligibility === 'eligible' && isStoragePresentRow(row)
  if (filter === 'unverified') return row.eligibility === 'eligible' && row.inventory_state === 'unverified' && !isStoragePresentRow(row)
  if (filter === 'owned') return row.inventory_state === 'owned'
  return true
}

const visibleDetailRows = computed(() => {
  const rows = props.detailRows || []
  if (props.includeUpcoming) return rows
  return rows.filter(r => r.eligibility !== 'future' || r.inventory_state === 'owned')
})

const episodeCounts = computed(() => {
  const rows = visibleDetailRows.value
  return {
    all: rows.length,
    missing: rows.filter(r => matchesEpisodeFilter(r, 'missing')).length,
    storage_pending: rows.filter(r => matchesEpisodeFilter(r, 'storage_pending')).length,
    unverified: rows.filter(r => matchesEpisodeFilter(r, 'unverified')).length,
    future: rows.filter(r => matchesEpisodeFilter(r, 'future')).length,
    owned: rows.filter(r => matchesEpisodeFilter(r, 'owned')).length,
  }
})

const filteredEpisodes = computed(() => visibleDetailRows.value.filter(row => matchesEpisodeFilter(row, episodeFilter.value)))

const allEpisodeFilterLabels: ReadonlyArray<readonly ['all' | 'missing' | 'storage_pending' | 'unverified' | 'future' | 'owned', string]> = [
  ['all', '全部'],
  ['missing', '缺失'],
  ['storage_pending', '待入库'],
  ['unverified', '待核实'],
  ['future', '未播'],
  ['owned', '已拥有'],
]

const episodeFilterLabels = computed(() =>
  allEpisodeFilterLabels.filter(([key]) => {
    if (key === 'future' && !props.includeUpcoming) return false
    if (key === 'storage_pending' && !episodeCounts.value.storage_pending) return false
    return true
  }),
)
</script>

<template>
  <dialog ref="dialogEl" class="mg-dialog" aria-label="媒体缺口详情" @click="onBackdropClick" @cancel.prevent="emit('back')">
    <div v-if="detail" class="mg-dialog-body">
      <div class="mg-dialog-head">
        <button v-if="canReturnToGroup" type="button" @click="emit('back')">← 全部季</button>
        <div>
          <h2>{{ detail.card.title || detail.card.key }}</h2>
          <small v-if="detail.card.original_title && detail.card.original_title !== detail.card.title" class="mg-muted">
            {{ detail.card.original_title }}
          </small>
        </div>
        <button type="button" @click="emit('close')">关闭</button>
      </div>

      <section v-if="isTvDetail && numberingConflict" class="mg-conflict-box" role="alert" aria-label="季号体系错位提示">
        <div class="mg-conflict-head">
          <span class="mg-badge mg-badge-red">季号错位 · 疑似误报</span>
          <b>{{ numberingConflict.summary }}</b>
        </div>
        <p class="mg-conflict-tip">
          批量「一键补缺」会自动跳过本剧。请先在 Emby / 网盘核对季集编号，或点击右侧对比切换 TMDB 剧集组。
          <button v-if="tvMediaId && !versionPanelOpen" type="button" class="mg-small" @click="openVersionPanel">对比 TMDB 版本</button>
        </p>
      </section>

      <section v-if="isTvDetail && tvMediaId" class="mg-eg-box" aria-label="TMDB 版本与剧集组">
        <div class="mg-eg-head">
          <div class="mg-eg-summary">
            <span class="mg-muted">TMDB 版本：</span>
            <b>{{ currentEgBadge ? currentEgBadge.text : 'TMDB 默认版（播出顺序）' }}</b>
            <span class="mg-badge" :class="currentEgBadge?.locked ? 'mg-badge-amber' : 'mg-badge-neutral'">
              {{ currentEgBadge?.locked ? '手动锁定' : '自动匹配' }}
            </span>
          </div>
          <div class="mg-eg-head-actions">
            <button
              v-if="currentEgBadge?.locked"
              type="button"
              class="mg-small"
              :disabled="!mutationsReady || episodeGroupSaving"
              @click="emit('select-episode-group', tvMediaId, 'auto', null)"
            >恢复自动</button>
            <button
              type="button"
              class="mg-small"
              :disabled="!mutationsReady || episodeGroupSaving"
              @click="toggleVersionPanel"
            >{{ versionPanelOpen ? '收起版本列表' : '切换 TMDB 版本' }}</button>
          </div>
        </div>

        <div v-if="versionPanelOpen" class="mg-eg-panel">
          <div class="mg-eg-panel-bar">
            <small v-if="episodeGroupsInfo && String(episodeGroupsInfo.media_id) === tvMediaId" class="mg-muted">
              Emby 本地：
              <template v-if="(episodeGroupsInfo.observed_seasons || []).length">
                {{ episodeGroupsInfo.observed_seasons.map((s: any) => `S${String(s.season).padStart(2, '0')}(${s.count}集)`).join(' · ') }}
              </template>
              <template v-else>暂无正片集</template>
            </small>
            <span class="mg-spacer"></span>
            <button
              type="button"
              class="mg-small"
              :disabled="episodeGroupsLoading || episodeGroupSaving"
              @click="emit('load-episode-groups', tvMediaId, true)"
            >{{ episodeGroupsLoading ? '读取中…' : '刷新剧集组' }}</button>
          </div>

          <p v-if="episodeGroupsLoading && (!episodeGroupsInfo || String(episodeGroupsInfo.media_id) !== tvMediaId)" class="mg-muted">
            正在读取 TMDB 可用版本与剧集组…
          </p>
          <div v-else-if="episodeGroupsInfo && String(episodeGroupsInfo.media_id) === tvMediaId" class="mg-eg-options">
            <article
              v-for="opt in [episodeGroupsInfo.default, ...(episodeGroupsInfo.groups || [])]"
              :key="opt.id || 'default'"
              class="mg-eg-option"
              :class="{
                'is-active': (opt.mode === 'default' && episodeGroupsInfo.effective_mode === 'default')
                  || (opt.mode === 'group' && episodeGroupsInfo.effective_id === opt.id)
              }"
            >
              <div class="mg-eg-option-main">
                <div class="mg-eg-option-title">
                  <b>{{ opt.name }}</b>
                  <span class="mg-badge mg-badge-neutral">{{ opt.type_label }}</span>
                  <span v-if="opt.fully_satisfied" class="mg-badge mg-badge-green">已完全满足 (0 缺口)</span>
                  <span v-else-if="opt.fits" class="mg-badge mg-badge-neutral">缺 {{ opt.eligible_missing }} 集</span>
                  <span v-else class="mg-badge mg-badge-amber">本地有 {{ opt.extra_count }} 集超出</span>
                  <span
                    v-if="(opt.mode === 'default' && !episodeGroupsInfo.auto_selected_id) || (opt.mode === 'group' && episodeGroupsInfo.auto_selected_id === opt.id)"
                    class="mg-badge mg-badge-green"
                  >自动推荐</span>
                </div>
                <small class="mg-muted">
                  {{ opt.season_count }} 季 / 共 {{ opt.total_episodes }} 集 · {{ seasonBreakdownText(opt.seasons) }}
                </small>
                <small v-if="!opt.fits && optionConflictText(opt)" class="mg-conflict-detail">
                  冲突明细：{{ optionConflictText(opt) }}
                </small>
              </div>
              <button
                type="button"
                class="mg-small"
                :class="{
                  'mg-primary': !((opt.mode === 'default' && episodeGroupsInfo.effective_mode === 'default' && episodeGroupsInfo.override?.mode === 'default')
                    || (opt.mode === 'group' && episodeGroupsInfo.effective_id === opt.id && episodeGroupsInfo.override?.episode_group_id === opt.id))
                }"
                :disabled="!mutationsReady || episodeGroupSaving"
                @click="emit('select-episode-group', tvMediaId, opt.mode, opt.id)"
              >
                {{
                  (opt.mode === 'default' && episodeGroupsInfo.override?.mode === 'default')
                    || (opt.mode === 'group' && episodeGroupsInfo.override?.episode_group_id === opt.id)
                    ? '已锁定'
                    : '锁定此版本'
                }}
              </button>
            </article>
            <p v-if="!(episodeGroupsInfo.groups || []).length" class="mg-muted">
              TMDB 上暂未提供此剧的其他剧集组。
            </p>
          </div>
        </div>
      </section>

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

      <div class="mg-dialog-actions mg-mobile-actions">
        <template v-if="!subscriptions.length && detail.card.subscription_ids?.length">
          <button type="button" :disabled="!mutationsReady" @click="emit('manage-sub', detail.card, 'edit')">管理订阅</button>
          <button type="button" :disabled="!mutationsReady" @click="emit('manage-sub', detail.card, 'search')">立即搜索</button>
        </template>
        <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key)" @click="emit('ignore-card', detail.card)">
          {{ detail.kind === 'tvgroup' ? '忽略全部季' : detail.kind === 'tv' ? '忽略本季' : detail.card.isMovieUnit ? '忽略电影' : '忽略合集' }}
        </button>
      </div>

      <template v-if="detail.kind === 'movie'">
        <p class="mg-muted">选择电影后可以直接订阅，或交给 MoviePilot 原生搜索/详情。</p>
        <div class="mg-detail-movies">
          <article v-for="movie in visibleDetailMovies" :key="movie.key" class="mg-detail-movie">
            <label class="mg-check"><input type="checkbox" :checked="detailMovieSelection.includes(movie.key)" @change="toggleDetailMovie(movie.key)"></label>
            <PosterImage :value="movie.poster" :settings="posterConfig" />
            <div class="mg-detail-movie-main">
              <b>{{ movie.title }}</b>
              <span v-if="movie.year"> · {{ movie.year }}</span>
              <p>
                {{ ratingLabel(movie) }} · {{ movie.eligibility === 'future' ? `即将上映${movie.date ? ' ' + movie.date : ''}` : movie.storage_state === 'present' ? (movie.storage_sync_state === 'timeout' ? '网盘已有·同步超时' : '网盘已有·待同步入库') : (LABELS[movie.inventory_state] || movie.inventory_state) }}
                <span v-if="movie.covered || (movie.subscription_ids || []).length"> · 已订阅</span>
              </p>
              <small v-if="movie.storage_evidence?.path" class="mg-muted">{{ movie.storage_evidence.path }}</small>
            </div>
            <div class="mg-card-actions">
              <button
                v-if="movie.storage_state === 'present'"
                type="button"
                :disabled="!mutationsReady || isBusy(movie.key) || batchBusy"
                class="mg-small mg-sync-btn"
                @click.stop="emit('storage-sync-unit', movie)"
              >{{ isBusy(movie.key) ? '同步中…' : '同步入库' }}</button>
              <button
                v-if="movie.inventory_state !== 'owned' && movie.storage_state !== 'present' && (movie.eligibility === 'eligible' || (includeUpcoming && movie.eligibility === 'future')) && !movie.ignored"
                type="button"
                :disabled="!mutationsReady || batchBusy"
                class="mg-small mg-primary"
                @click.stop="emit('quick-movie', targetFromMovie(movie))"
              >{{ movie.eligibility === 'future' ? '预订阅' : '一键订阅' }}</button>
              <button type="button" :disabled="!mutationsReady || isBusy(movie.key) || batchBusy" class="mg-small" @click.stop="emit('native-subscribe', singleMovieCard(movie))">MP 订阅</button>
              <button type="button" class="mg-small" @click.stop="emit('mp-search', singleMovieCard(movie))">MP 搜索</button>
              <button type="button" class="mg-small" @click.stop="emit('mp-detail', singleMovieCard(movie))">MP 详情</button>
              <button type="button" :disabled="!mutationsReady || isBusy(movie.key)" class="mg-small mg-muted" @click.stop="emit('ignore-card', singleMovieCard(movie))">忽略</button>
            </div>
          </article>
        </div>
        <div class="mg-dialog-actions">
          <button type="button" @click="detailMovieSelection = visibleDetailMovies.map((movie: any) => movie.key)">全选电影</button>
          <button type="button" class="mg-primary" :disabled="loading || batchBusy || !mutationsReady || !detailMovieSelection.length" @click="submitSelectedMovies(false)">批量补缺选中项</button>
          <button type="button" :disabled="loading || batchBusy || !mutationsReady || !detailMovieSelection.length" @click="submitSelectedMovies(true)">批量洗版选中项</button>
          <button v-if="detail.card.storage_pending_count > 0" type="button" class="mg-sync-btn" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('storage-sync', detail.card)">{{ isBusy(detail.card.key) ? '同步中…' : '同步入库' }}</button>
          <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('refresh-group', detail.card)">{{ isBusy(detail.card.key) ? '复核中…' : '复核入库' }}</button>
        </div>
      </template>

      <template v-else-if="detail.kind === 'tvgroup'">
        <p class="mg-muted">同一部剧的多个季，点季标签或下方按钮单独处理；一键补缺会提交所有待补季。</p>
        <div class="mg-dialog-actions">
          <button type="button" class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'fill_gap')">一键补缺本剧所有待补季</button>
          <button v-if="detail.card.storage_pending_count > 0" type="button" class="mg-sync-btn" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('storage-sync', detail.card)">{{ isBusy(detail.card.key) ? '同步中…' : '同步入库' }}</button>
          <button type="button" @click="emit('native-subscribe', detail.card)">MP 订阅</button>
          <button type="button" @click="emit('mp-search', detail.card)">MP 搜索</button>
          <button type="button" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('refresh-group', detail.card)">{{ isBusy(detail.card.key) ? '复核中…' : '复核入库' }}</button>
        </div>
        <div class="mg-season-list">
          <button v-for="season in detail.card.seasons || []" :key="season.key" type="button" class="mg-season-row" @click="emit('open-season', season)">
            <div class="mg-season-row-title">
              <b>第 {{ season.season }} 季</b>
              <small v-if="season.season_name" class="mg-season-row-name">{{ season.season_name }}</small>
            </div>
            <span>{{ missingText(season) }}</span>
            <span>{{ season.summary?.owned || 0 }} / {{ season.summary?.expected || 0 }}</span>
          </button>
        </div>
      </template>

      <template v-else>
        <section v-if="detail.card.season_name || detail.card.season_overview" class="mg-season-info-box" aria-label="TMDB 独立季信息">
          <div v-if="detail.card.season_name" class="mg-season-info-head">
            <b>独立季名：{{ detail.card.season_name }}</b>
            <span v-if="detail.card.season_name_standalone" class="mg-badge mg-badge-amber">独立片名 · 建议按季名搜种</span>
            <span v-else class="mg-badge mg-badge-neutral">篇章副标题</span>
          </div>
          <p v-if="detail.card.season_overview" class="mg-season-overview">{{ detail.card.season_overview }}</p>
        </section>
        <p class="mg-scope-note">本季补缺会创建该季的 MoviePilot 订阅，由 MP 按当前规则追踪；不限制为页面列出的少数集。</p>
        <p class="mg-muted">{{ seasonLabel(detail.card) }} · 拥有 {{ detail.card.summary?.owned || 0 }} / 应有 {{ detail.card.summary?.expected || 0 }} · {{ missingText(detail.card) }}</p>
        <div class="mg-dialog-actions">
          <button type="button" class="mg-primary" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'fill_gap')">一键订阅本季</button>
          <button v-if="detail.card.storage_pending_count > 0" type="button" class="mg-sync-btn" :disabled="!mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('storage-sync', detail.card)">{{ isBusy(detail.card.key) ? '同步中…' : '同步入库' }}</button>
          <button type="button" :disabled="loading || !mutationsReady || isBusy(detail.card.key) || batchBusy" @click="emit('quick-card', detail.card, 'upgrade')">本季洗版</button>
          <button type="button" @click="emit('native-subscribe', detail.card)">MP 订阅</button>
          <template v-if="detail.card.season_name">
            <template v-if="detail.card.season_name_standalone">
              <button type="button" @click="emit('mp-search', detail.card, 'season_name')">MP 搜索「{{ shortLabel(detail.card.season_name) }}」</button>
              <button type="button" @click="emit('mp-search', detail.card, 'season_code')">按 S{{ padSeason(detail.card.season) }} 搜索</button>
            </template>
            <template v-else>
              <button type="button" @click="emit('mp-search', detail.card, 'season_code')">MP 搜索本季</button>
              <button type="button" @click="emit('mp-search', detail.card, 'season_name')">按季名搜「{{ shortLabel(detail.card.season_name) }}」</button>
            </template>
          </template>
          <button v-else type="button" @click="emit('mp-search', detail.card, 'auto')">MP 搜索本季</button>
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
            <span class="mg-episode-state">
              {{ isStoragePresentRow(row) ? '存储待入库' : (LABELS[row.inventory_state] || row.inventory_state) }}
            </span>
            <span v-if="row.inventory_state === 'unverified' && row.eligibility === 'eligible' && diagnosticSummary(row.diagnostic_codes)" class="mg-muted">
              ({{ diagnosticSummary(row.diagnostic_codes) }})
            </span>
            <span class="mg-muted">{{ LABELS[row.eligibility] || row.eligibility }}</span>
            <span v-if="row.date" class="mg-muted">{{ row.date }}</span>
            <span v-if="row.ignored" class="mg-badge mg-badge-neutral">已忽略</span>
            <span class="mg-spacer"></span>
            <button
              v-if="isStoragePresentRow(row)"
              type="button"
              class="mg-small mg-sync-btn"
              :disabled="!mutationsReady || isBusy(row.key) || batchBusy"
              @click="emit('storage-sync-unit', row)"
            >{{ isBusy(row.key) ? '同步中…' : '同步入库' }}</button>
            <button type="button" class="mg-small" @click="emit('load-versions', row)">版本</button>
            <button
              v-if="!row.ignored"
              type="button"
              :disabled="!mutationsReady || isBusy(row.key)"
              class="mg-small mg-muted"
              @click="emit('ignore-episode', row)"
            >忽略本集</button>
            <small v-if="row.storage_evidence?.path" class="mg-episode-path mg-muted">网盘路径：{{ row.storage_evidence.path }}</small>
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
.mg-dialog .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: var(--mg-on-primary, #fff); font-weight: 700; }
.mg-dialog .mg-sync-btn { border-color: var(--mg-info); color: var(--mg-info); background: var(--mg-info-bg); font-weight: 700; }
.mg-episode-path { flex-basis: 100%; font-size: 12px; word-break: break-all; }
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
.mg-dialog-body > .mg-sub-box,
.mg-dialog-body > .mg-conflict-box,
.mg-dialog-body > .mg-season-info-box,
.mg-dialog-body > .mg-eg-box { margin-left: 18px; margin-right: 18px; }
.mg-dialog-body > p { margin-top: 12px; }
.mg-scope-note { color: var(--mg-muted); font-size: 12px; line-height: 1.5; }
.mg-dialog-actions, .mg-card-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-dialog-actions { margin-top: 12px; margin-bottom: 12px; }
.mg-sub-box {
  margin-top: 12px; padding: 10px 12px; border: 1px solid var(--mg-border);
  border-radius: 10px; background: var(--mg-raised);
}
.mg-eg-box {
  margin-top: 12px; padding: 10px 12px; border: 1px solid var(--mg-border);
  border-radius: 10px; background: var(--mg-raised);
}
.mg-conflict-box {
  margin-top: 12px; padding: 10px 12px; border: 1px solid var(--mg-error);
  border-radius: 10px; background: var(--mg-error-bg); color: var(--mg-text); font-size: 13px;
}
.mg-conflict-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mg-conflict-tip { margin: 6px 0 0; color: var(--mg-muted); font-size: 12px; line-height: 1.5; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mg-conflict-detail { color: var(--mg-warning); font-size: 12px; }
.mg-season-info-box {
  margin-top: 12px; padding: 10px 12px; border: 1px solid var(--mg-border);
  border-radius: 10px; background: var(--mg-raised); font-size: 13px;
}
.mg-season-info-head { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.mg-season-overview { margin: 6px 0 0; color: var(--mg-muted); font-size: 12px; line-height: 1.55; }
.mg-eg-head { display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 8px; font-size: 13px; }
.mg-eg-summary { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.mg-eg-head-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.mg-eg-panel { margin-top: 10px; padding-top: 10px; border-top: 1px solid var(--mg-border); }
.mg-eg-panel-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 8px; }
.mg-eg-options { display: flex; flex-direction: column; gap: 7px; }
.mg-eg-option {
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  padding: 9px 10px; border: 1px solid var(--mg-border); border-radius: 9px; background: var(--mg-surface);
}
.mg-eg-option.is-active { border-color: var(--mg-accent); background: var(--mg-accent-soft); }
.mg-eg-option-main { display: flex; flex-direction: column; gap: 4px; flex: 1; min-width: 220px; }
.mg-eg-option-title { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; }
.mg-sub-box h4 { margin: 0 0 8px; font-size: 13px; color: var(--mg-text); }
.mg-sub-list { display: flex; flex-direction: column; gap: 6px; }
.mg-sub-row { display: flex; align-items: center; flex-wrap: wrap; gap: 7px; font-size: 12px; }
.mg-sub-id { font-weight: 700; color: var(--mg-accent); }
.mg-badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 7px; font-size: 11px; font-weight: 700; }
.mg-badge-green { color: var(--mg-accent); background: var(--mg-accent-soft); }
.mg-badge-amber { color: var(--mg-warning); background: var(--mg-warning-bg); }
.mg-badge-red { color: var(--mg-error); background: var(--mg-error-bg); }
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
.mg-season-row { display: grid; grid-template-columns: minmax(90px, auto) 1fr auto; gap: 10px; text-align: left; align-items: center; }
.mg-season-row-title { display: flex; flex-direction: column; gap: 2px; }
.mg-season-row-name { color: var(--mg-muted); font-size: 11px; line-height: 1.3; }
.mg-episode-filters { display: flex; gap: 6px; flex-wrap: wrap; margin-top: 8px; }
.mg-episode-filters button { border-radius: 999px; background: var(--mg-raised); }
.mg-episode-filters button.is-active { background: var(--mg-primary); border-color: var(--mg-accent); color: var(--mg-on-primary, #fff); }
.mg-episode-filters button.is-active b { color: var(--mg-on-primary, #fff); }
.mg-episode-list { display: flex; flex-direction: column; gap: 4px; margin-top: 10px; margin-bottom: 20px; }
.mg-episode {
  display: flex; align-items: center; gap: 10px; flex-wrap: wrap;
  padding: 7px 9px; border-top: 1px solid var(--mg-border); font-size: 13px;
}
.mg-episode.is-ignored { opacity: .65; }
.mg-episode-no { min-width: 40px; font-weight: 800; color: var(--mg-accent); }
.mg-episode-state { min-width: 60px; }
.mg-episode details { flex-basis: 100%; color: var(--mg-muted); }
.mg-mobile-actions { display: none; }
@media (max-width: 760px) {
  .mg-dialog {
    box-sizing: border-box; width: 100vw; max-width: 100vw; margin: auto 0 0;
    max-height: 90vh; max-height: 90dvh; overscroll-behavior: contain;
    border-radius: var(--mp-sheet-radius, 20px) var(--mp-sheet-radius, 20px) 0 0;
    background: var(--mg-raised); backdrop-filter: blur(20px); overflow-wrap: anywhere;
  }
  .mg-dialog-body { padding-bottom: calc(12px + var(--mp-safe-bottom, env(safe-area-inset-bottom, 0px))); }
  .mg-dialog-head { gap: 6px; padding: 19px 12px 10px; background: var(--mg-raised); backdrop-filter: blur(18px); }
  .mg-dialog-head::before { content: ''; position: absolute; top: 7px; left: calc(50% - 18px); width: 36px; height: 4px; border-radius: 4px; background: var(--mg-muted); opacity: .55; }
  .mg-dialog-head h2 { font-size: 17px; }
  .mg-dialog-head button { flex: none; }
  .mg-dialog button { font-size: 14px; min-height: 40px; }
  .mg-dialog .mg-small { min-height: 36px; font-size: 13px; }
  .mg-mobile-actions { display: flex; }
  .mg-dialog-actions button, .mg-card-actions button { flex: 1 0 auto; max-width: 100%; }
  .mg-detail-movie { flex-wrap: wrap; gap: 8px; }
  .mg-detail-movie-main, .mg-eg-option-main { min-width: 0; }
  .mg-eg-option-main, .mg-detail-movie .mg-card-actions { flex-basis: 100%; }
  .mg-check { width: 34px; height: 34px; }
  .mg-season-row { grid-template-columns: auto minmax(0, 1fr) auto; gap: 6px; }
  .mg-episode { padding: 8px 0; gap: 6px; }
  .mg-episode details, .mg-episode-path { min-width: 0; }
}
</style>
