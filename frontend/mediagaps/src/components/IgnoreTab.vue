<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import PosterImage from '../PosterImage'
import type { PosterSettings } from '../presentation'
import { parseSearchQuery, matchesSearchTokens } from '../catalog'
import { pinyinTokens } from '../pinyin'
import { IGNORE_KIND_LABELS } from '../formatters'

const props = defineProps<{
  rules: any[]
  posterConfig?: PosterSettings
  loading: boolean
}>()

const emit = defineEmits<{
  (e: 'restore', rule: any): void
  (e: 'batch-restore', ids: string[]): void
}>()

const ignoreKinds = ['all', 'collection', 'season', 'unit', 'title', 'diagnostic']
const ignoreSearch = ref('')
const ignoreKind = ref('all')
const ignoreSelection = ref<string[]>([])

watch(() => props.rules, () => {
  const activeIds = new Set((props.rules || []).filter(r => r.active).map(r => r.id))
  ignoreSelection.value = ignoreSelection.value.filter(id => activeIds.has(id))
})

const filteredRules = computed(() => {
  const parsed = parseSearchQuery(ignoreSearch.value)
  const hasSearch = parsed.include.length > 0 || parsed.exclude.length > 0
  return (props.rules || [])
    .filter(rule => rule.active)
    .filter(rule => ignoreKind.value === 'all' || rule.kind === ignoreKind.value)
    .filter(rule => {
      if (!hasSearch) return true
      const rawFields = [rule.display_title, rule.target, rule.reason, rule.kind_label, rule.kind]
      const textParts: string[] = []
      for (const field of rawFields) {
        if (field == null || field === '') continue
        const s = String(field)
        textParts.push(s)
        const py = pinyinTokens(s)
        if (py) textParts.push(py)
      }
      const doc = {
        text: textParts.join(' ').toLocaleLowerCase(),
        exact: [rule.target, rule.year].filter(v => v != null && v !== '').map(v => String(v).toLocaleLowerCase()),
      }
      return matchesSearchTokens(doc, parsed)
    })
})

function toggleRule(id: string) {
  ignoreSelection.value = ignoreSelection.value.includes(id)
    ? ignoreSelection.value.filter(item => item !== id)
    : [...ignoreSelection.value, id]
}

function selectAll() {
  ignoreSelection.value = filteredRules.value.map((rule: any) => rule.id)
}

function seasonEpLabel(rule: any): string {
  const parts: string[] = []
  if (rule.season != null) parts.push(`S${String(rule.season).padStart(2, '0')}`)
  if (rule.episode != null) parts.push(`E${String(rule.episode).padStart(2, '0')}`)
  return parts.join('')
}
</script>

<template>
  <section class="mg-ignore-section">
    <div class="mg-section-heading">
      <div>
        <h2>已忽略</h2>
        <p>忽略只隐藏处理提示，不改变库存和缺口事实。恢复后可重新出现在缺口列表。</p>
      </div>
    </div>

    <div class="mg-panel">
      <div class="mg-search-row">
        <div class="mg-search">
          <span class="mg-search-icon">⌕</span>
          <input v-model="ignoreSearch" type="search" placeholder="搜索片名、忽略目标或原因…" aria-label="搜索忽略规则">
          <button v-if="ignoreSearch" type="button" class="mg-clear" @click="ignoreSearch = ''">×</button>
        </div>
        <select v-model="ignoreKind" aria-label="忽略类型">
          <option v-for="kind in ignoreKinds" :key="kind" :value="kind">{{ IGNORE_KIND_LABELS[kind] || kind }}</option>
        </select>
        <button type="button" @click="selectAll">全选 ({{ filteredRules.length }})</button>
        <button type="button" :disabled="loading || !ignoreSelection.length" @click="emit('batch-restore', [...ignoreSelection])">
          批量恢复{{ ignoreSelection.length ? ` (${ignoreSelection.length})` : '' }}
        </button>
      </div>
    </div>

    <p v-if="!filteredRules.length" class="mg-empty">还没有匹配的忽略规则。</p>
    <div v-else class="mg-rule-list">
      <article v-for="rule in filteredRules" :key="rule.id" class="mg-rule">
        <label class="mg-check">
          <input type="checkbox" :checked="ignoreSelection.includes(rule.id)" @change="toggleRule(rule.id)">
        </label>
        <div v-if="rule.poster" class="mg-rule-thumb">
          <PosterImage :value="rule.poster" :settings="posterConfig" />
        </div>
        <div class="mg-rule-main">
          <div class="mg-rule-title-row">
            <span class="mg-badge">{{ rule.kind_label || IGNORE_KIND_LABELS[rule.kind] || rule.kind }}</span>
            <b>{{ rule.display_title || rule.target }}</b>
            <span v-if="rule.year" class="mg-muted">({{ rule.year }})</span>
            <span v-if="seasonEpLabel(rule)" class="mg-ep-chip">{{ seasonEpLabel(rule) }}</span>
          </div>
          <small v-if="rule.display_title && rule.display_title !== rule.target" class="mg-rule-target">{{ rule.target }}</small>
          <small v-if="rule.reason" class="mg-rule-reason">{{ rule.reason }}</small>
        </div>
        <button type="button" class="mg-small" :disabled="loading" @click="emit('restore', rule)">恢复</button>
      </article>
    </div>
  </section>
</template>

<style scoped>
.mg-section-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
.mg-section-heading h2, .mg-section-heading p { margin: 0; }
.mg-section-heading h2 { color: var(--mg-text); }
.mg-section-heading p { color: var(--mg-muted); margin-top: 5px; }
.mg-panel {
  border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface);
  padding: 15px; margin-bottom: 16px;
}
.mg-ignore-section button, .mg-ignore-section select, .mg-ignore-section input { font: inherit; }
.mg-ignore-section button {
  border: 1px solid var(--mg-border); background: var(--mg-surface); color: var(--mg-text);
  border-radius: 9px; padding: 8px 12px; cursor: pointer;
}
.mg-ignore-section button:hover { border-color: var(--mg-accent); }
.mg-ignore-section button:disabled { opacity: .45; cursor: default; }
.mg-small { padding: 6px 10px !important; font-size: 12px; }
.mg-search-row { display: flex; gap: 9px; align-items: center; flex-wrap: wrap; }
.mg-search { position: relative; flex: 1 1 260px; min-width: 200px; }
.mg-search input {
  width: 100%; box-sizing: border-box; border: 1px solid var(--mg-border); border-radius: 10px;
  padding: 9px 32px 9px 32px; background: var(--mg-raised); color: var(--mg-text);
}
.mg-search-icon { position: absolute; left: 10px; top: 7px; color: var(--mg-muted); font-size: 18px; pointer-events: none; }
.mg-clear { position: absolute; right: 4px; top: 4px; border: 0 !important; background: transparent !important; padding: 4px 8px !important; font-size: 18px; }
.mg-search-row select { border: 1px solid var(--mg-border); border-radius: 9px; padding: 8px 9px; background: var(--mg-surface); color: var(--mg-text); }
.mg-empty { color: var(--mg-muted); padding: 18px 4px; }
.mg-rule-list { display: flex; flex-direction: column; gap: 8px; }
.mg-rule {
  display: flex; align-items: center; gap: 12px;
  border: 1px solid var(--mg-border); border-radius: 11px; background: var(--mg-surface);
  padding: 10px 12px;
}
.mg-check {
  display: grid; place-items: center; width: 26px; height: 26px; flex: none;
  border-radius: 7px; background: var(--mg-raised); border: 1px solid var(--mg-border);
}
.mg-check input { width: 15px; height: 15px; accent-color: var(--mg-accent); cursor: pointer; }
.mg-rule-thumb { width: 38px; height: 54px; flex: none; border-radius: 6px; overflow: hidden; background: var(--mg-raised); }
.mg-rule-thumb :deep(img) { width: 100%; height: 100%; object-fit: cover; display: block; }
.mg-rule-main { flex: 1; display: flex; flex-direction: column; gap: 3px; min-width: 0; }
.mg-rule-title-row { display: flex; align-items: center; flex-wrap: wrap; gap: 6px; }
.mg-rule-title-row b { color: var(--mg-text); font-size: 14px; }
.mg-badge {
  display: inline-flex; align-items: center; border-radius: 999px; padding: 2px 8px;
  font-size: 11px; font-weight: 700; color: var(--mg-accent); background: var(--mg-accent-soft);
}
.mg-ep-chip {
  font-size: 11px; font-weight: 700; padding: 2px 6px; border-radius: 6px;
  background: var(--mg-raised); border: 1px solid var(--mg-border); color: var(--mg-text);
}
.mg-muted, .mg-rule-target, .mg-rule-reason { color: var(--mg-muted); font-size: 12px; overflow-wrap: anywhere; }
</style>
