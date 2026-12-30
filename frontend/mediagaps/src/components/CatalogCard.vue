<script setup lang="ts">
import PosterImage from '../PosterImage'
import type { PosterSettings } from '../presentation'
import { subscriptionState, ratingOf, type CatalogItem } from '../catalog'
import { ratingLabel, seasonLabel, missingText, seasonTags, singleTargetMovie, episodeGroupBadge, numberingConflictBadge } from '../formatters'

defineProps<{
  card: CatalogItem
  index: number
  selected: boolean
  busy: boolean
  mutationsReady: boolean
  batchBusy: boolean
  viewMode: 'grid' | 'list'
  posterConfig?: PosterSettings
}>()

const emit = defineEmits<{
  (e: 'toggle-select', card: CatalogItem, index: number, event: MouseEvent): void
  (e: 'open-detail', card: CatalogItem): void
  (e: 'open-season', season: CatalogItem, parent: CatalogItem): void
  (e: 'quick-fill', card: CatalogItem): void
  (e: 'native-subscribe', card: CatalogItem): void
  (e: 'mp-search', card: CatalogItem): void
  (e: 'manage-sub', card: CatalogItem, action: 'edit' | 'search'): void
  (e: 'refresh-group', card: CatalogItem): void
  (e: 'storage-sync', card: CatalogItem): void
  (e: 'ignore', card: CatalogItem): void
}>()
</script>

<template>
  <article class="mg-card" :class="{ 'is-selected': selected, 'is-list': viewMode === 'list' }">
    <label class="mg-check" @click.stop>
      <input
        type="checkbox"
        :checked="selected"
        :disabled="!mutationsReady"
        :aria-label="`选择 ${card.title}`"
        @click.stop="emit('toggle-select', card, index, $event)"
      >
    </label>
    <div class="mg-card-body" role="button" tabindex="0" @click="emit('open-detail', card)" @keydown.enter.self="emit('open-detail', card)">
      <div class="mg-poster">
        <span>{{ card.isMovieUnit ? '电影' : card.media_type === 'movie' ? '合集' : '剧集' }}</span>
        <PosterImage :value="card.poster" :settings="posterConfig" />
        <strong class="mg-poster-rating" :class="{ 'mg-unrated': ratingOf(card) == null }">{{ ratingLabel(card) }}</strong>
      </div>
      <div class="mg-card-content">
        <div class="mg-card-heading">
          <h3>{{ card.title || card.key }}</h3>
          <span v-if="card.media_type === 'tv' && card.season !== null && !card.isTvGroup" class="mg-season">{{ seasonLabel(card) }}</span>
          <span v-if="numberingConflictBadge(card)" class="mg-badge mg-badge-red" :title="numberingConflictBadge(card)?.title">
            {{ numberingConflictBadge(card)?.text }}
          </span>
          <span v-if="episodeGroupBadge(card)" class="mg-badge mg-badge-eg" :title="episodeGroupBadge(card)?.locked ? '已手动锁定 TMDB 版本' : '已自动对齐 TMDB 剧集组'">
            {{ episodeGroupBadge(card)?.text }}<template v-if="episodeGroupBadge(card)?.locked"> · 锁定</template>
          </span>
          <span v-if="subscriptionState(card) !== 'none'" class="mg-badge mg-badge-green">
            {{ subscriptionState(card) === 'partial' ? '部分已订阅' : '已订阅' }}
          </span>
          <span v-if="card.storage_pending_count > 0" class="mg-badge" :class="card.storage_sync_state === 'timeout' ? 'mg-badge-amber' : 'mg-badge-blue'" :title="card.storage_sync_state === 'timeout' ? '网盘已有文件但同步入库超时，请排查或手动重试' : '网盘已核实存在，正在等待同步入库 Emby'">
            {{ card.storage_sync_state === 'timeout' ? `同步超时 ${card.storage_pending_count}` : `存储待入库 ${card.storage_pending_count}` }}
          </span>
          <span v-if="(card.summary?.unverified || 0) > (card.storage_pending_count || 0)" class="mg-badge mg-badge-amber">含待核实</span>
          <span v-if="card.summary?.future" class="mg-badge mg-badge-blue">即将上映 {{ card.summary.future }}</span>
        </div>
        <p class="mg-meta">
          <span v-if="card.collectionYear ?? card.year">{{ card.collectionYear ?? card.year }}</span>
          <span v-if="card.totalMovies != null">共 {{ card.totalMovies }} 部，{{ card.movies.length }} 部符合条件</span>
          <span>拥有 {{ card.summary?.owned || 0 }} / 应有 {{ card.summary?.expected || 0 }}</span>
          <span v-if="card.summary?.missing">确定缺失 {{ card.summary.missing }}</span>
          <span>{{ typeof card.summary?.completion === 'number' ? `完整率 ${Math.round(card.summary.completion * 100)}%` : '完整率待核实' }}</span>
        </p>
        <p class="mg-missing">{{ missingText(card) }}</p>

        <div v-if="card.isTvGroup" class="mg-season-tags">
          <button
            v-for="season in seasonTags(card)"
            :key="season.key"
            type="button"
            class="mg-season-tag"
            :title="season.name ? `${season.label} · ${season.name}` : season.label"
            @click.stop="emit('open-season', card.seasons.find((item: any) => item.key === season.key) || card, card)"
          >
            {{ season.label }}<template v-if="season.standalone"> · {{ season.name.length > 8 ? season.name.slice(0, 7) + '…' : season.name }}</template>
            <span v-if="season.missing">缺{{ season.missing }}</span>
            <span v-if="season.unverified" class="mg-amber">待{{ season.unverified }}</span>
            <span v-if="!season.missing && !season.unverified && season.future" class="mg-blue">未播{{ season.future }}</span>
          </button>
          <button v-if="card.seasons.length > 8" type="button" class="mg-small" @click.stop="emit('open-detail', card)">
            更多 {{ card.seasons.length - 8 }} 季
          </button>
        </div>

        <div class="mg-card-actions">
          <button
            v-if="(card.actionable_targets || []).length"
            type="button"
            :disabled="!mutationsReady || busy || batchBusy"
            class="mg-primary mg-small"
            @click.stop="emit('quick-fill', card)"
          >一键补缺</button>
          <button
            type="button"
            :disabled="!mutationsReady || busy || batchBusy"
            class="mg-small"
            @click.stop="emit('native-subscribe', card)"
          >{{ card.media_type === 'movie' && !card.isMovieUnit && !singleTargetMovie(card) ? '选片订阅' : 'MP 订阅' }}</button>
          <button
            type="button"
            class="mg-small"
            @click.stop="emit('mp-search', card)"
          >{{ card.media_type === 'movie' && !card.isMovieUnit && !singleTargetMovie(card) ? '选片搜索' : 'MP 搜索' }}</button>
          <button v-if="(card.subscription_ids || []).length" type="button" :disabled="!mutationsReady" class="mg-small" @click.stop="emit('manage-sub', card, 'edit')">管理订阅</button>
          <button v-if="(card.subscription_ids || []).length" type="button" :disabled="!mutationsReady" class="mg-small" @click.stop="emit('manage-sub', card, 'search')">立即搜索</button>
          <button
            v-if="card.storage_pending_count > 0"
            type="button"
            :disabled="!mutationsReady || busy || batchBusy"
            class="mg-small mg-sync-btn"
            @click.stop="emit('storage-sync', card)"
          >{{ busy ? '同步中…' : '同步入库' }}</button>
          <button type="button" :disabled="!mutationsReady || busy || batchBusy" class="mg-small" @click.stop="emit('refresh-group', card)">{{ busy ? '复核中…' : '复核入库' }}</button>
          <button type="button" class="mg-small mg-card-detail" @click.stop="emit('open-detail', card)">详情</button>
          <button type="button" :disabled="!mutationsReady || busy" class="mg-small mg-muted" @click.stop="emit('ignore', card)">忽略</button>
        </div>
      </div>
    </div>
  </article>
</template>

<style scoped>
.mg-card {
  position: relative; border: 1px solid var(--mg-border); border-radius: 14px;
  background: var(--mg-surface); overflow: hidden; transition: box-shadow .15s, border-color .15s;
}
.mg-card:hover { border-color: var(--mg-border); box-shadow: 0 10px 26px #1b4c3d12; }
.mg-card.is-selected { border-color: var(--mg-accent); box-shadow: 0 0 0 2px #24786733; }
.mg-card button {
  font: inherit; border: 1px solid var(--mg-border); background: var(--mg-surface);
  color: var(--mg-text); border-radius: 9px; padding: 6px 9px; font-size: 12px; cursor: pointer;
}
.mg-card button:hover { border-color: var(--mg-accent); }
.mg-card button:disabled { opacity: .45; cursor: default; }
.mg-card button:focus-visible, .mg-card [role=button]:focus-visible { outline: 2px solid var(--mg-accent); outline-offset: 2px; }
.mg-card .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: var(--mg-on-primary, #fff); font-weight: 700; }
.mg-card .mg-sync-btn { border-color: var(--mg-info); color: var(--mg-info); background: var(--mg-info-bg); font-weight: 700; }
.mg-card .mg-muted { color: var(--mg-muted); }
.mg-check {
  position: absolute; z-index: 3; top: 9px; left: 9px; display: grid; place-items: center;
  width: 27px; height: 27px; border-radius: 8px; background: var(--mg-surface); border: 1px solid var(--mg-border);
}
.mg-check input { width: 16px; height: 16px; accent-color: var(--mg-accent); cursor: pointer; }
.mg-check input:disabled { cursor: default; opacity: .5; }
.mg-card-body { display: flex; flex-direction: column; cursor: pointer; min-height: 100%; }
.mg-poster { position: relative; background: var(--mg-raised); aspect-ratio: 2/3; max-height: 300px; overflow: hidden; }
.mg-poster :deep(img) { position: absolute; inset: 0; width: 100%; height: 100%; object-fit: cover; }
.mg-poster span { position: absolute; inset: 0; display: grid; place-items: center; color: var(--mg-muted); font-size: 13px; }
.mg-poster-rating {
  position: absolute; bottom: 7px; right: 6px; background: #18251ff0; color: #ffdb82;
  font-size: 11px; border-radius: 5px; padding: 3px 5px; line-height: 1.4;
}
.mg-poster-rating.mg-unrated { color: #e0e5e3; }
.mg-card-content { padding: 12px; display: flex; flex-direction: column; gap: 7px; flex: 1; }
.mg-card-heading { display: flex; gap: 6px; flex-wrap: wrap; align-items: center; }
.mg-card-heading h3 { flex: 1 1 100%; margin: 0; font-size: 16px; line-height: 1.3; color: var(--mg-text); }
.mg-season { color: var(--mg-muted); font-size: 12px; }
.mg-badge { display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 7px; font-size: 11px; font-weight: 700; }
.mg-badge-green { color: var(--mg-accent); background: var(--mg-accent-soft); }
.mg-badge-amber { color: var(--mg-warning); background: var(--mg-warning-bg); }
.mg-badge-red { color: var(--mg-error); background: var(--mg-error-bg); }
.mg-badge-blue { color: var(--mg-info); background: var(--mg-info-bg); }
.mg-badge-eg { color: var(--mg-text); background: var(--mg-raised); border: 1px solid var(--mg-border); }
.mg-meta { display: flex; gap: 9px; flex-wrap: wrap; margin: 0; color: var(--mg-muted); font-size: 12px; }
.mg-missing { margin: 0; color: var(--mg-muted); font-size: 13px; line-height: 1.55; word-break: break-word; }
.mg-season-tags { display: flex; flex-wrap: wrap; gap: 6px; }
.mg-season-tag {
  border: 1px solid var(--mg-border); border-radius: 7px; background: var(--mg-accent-soft) !important;
  color: var(--mg-accent) !important; padding: 4px 7px !important; font-size: 12px;
}
.mg-season-tag span { color: var(--mg-warning); margin-left: 4px; }
.mg-season-tag .mg-amber { color: var(--mg-warning); }
.mg-season-tag .mg-blue { color: var(--mg-info); }
.mg-card-actions { display: flex; flex-wrap: wrap; align-items: center; margin-top: auto; padding-top: 3px; gap: 6px; }
.mg-card-actions button { white-space: nowrap; }

.mg-card.is-list .mg-card-body { flex-direction: row; align-items: stretch; }
.mg-card.is-list .mg-poster { max-height: 130px; width: 76px; min-width: 76px; aspect-ratio: auto; border-radius: 10px; margin: 9px 0 9px 44px; }
.mg-card.is-list .mg-card-content { padding: 12px 12px 12px 14px; }
.mg-card.is-list .mg-card-heading h3 { flex: 1 1 auto; }
.mg-card.is-list .mg-check { top: 12px; }
.mg-card.is-list .mg-card-actions { margin-top: 3px; }

@media (max-width: 760px) {
  .mg-card-content, .mg-card.is-list .mg-card-content { min-width: 0; padding: 8px; gap: 4px; overflow-wrap: anywhere; }
  .mg-card-heading, .mg-meta { gap: 3px 6px; }
  .mg-card-heading h3, .mg-missing { display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; }
  .mg-card-heading h3 { font-size: 14px; }
  .mg-missing, .mg-meta { font-size: 12px; line-height: 1.4; }
  .mg-card:not(.is-list) .mg-meta span:last-child, .mg-season-tags { display: none; }
  .mg-card-actions { gap: 4px; }
  .mg-card-actions button { flex: auto; min-height: 36px; padding: 5px; font-size: 12px; }
  .mg-card-actions button:not(.mg-primary, .mg-sync-btn, .mg-card-detail) { display: none; }
  .mg-card.is-list .mg-poster { flex: none; width: 64px; min-width: 64px; height: 96px; margin: 8px 0 8px 8px; }
  .mg-card.is-list .mg-poster-rating { right: 2px; bottom: 2px; padding: 2px; font-size: 10px; }
  .mg-check, .mg-card.is-list .mg-check { top: 5px; left: 5px; }
}
@media (pointer: coarse), (max-width: 760px) {
  .mg-check { width: 34px; height: 34px; box-sizing: border-box; }
  .mg-card { touch-action: manipulation; -webkit-tap-highlight-color: transparent; }
}
</style>
