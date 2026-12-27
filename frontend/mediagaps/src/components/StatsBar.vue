<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  summary: Record<string, any>
  statusFilter: string
  includeUpcoming?: boolean
}>()

const emit = defineEmits<{
  (e: 'select-status', status: string): void
}>()

const allItems = [
  { key: 'expected', label: '应有', status: 'all' },
  { key: 'owned', label: '已拥有', status: 'owned' },
  { key: 'missing', label: '缺失', status: 'all_gaps' },
  { key: 'actionable', label: '待补缺', status: 'actionable' },
  { key: 'unverified', label: '待核实', status: 'unverified' },
  { key: 'covered', label: '已订阅', status: 'covered' },
  { key: 'future', label: '即将上映', status: 'future' },
] as const

const items = computed(() => props.includeUpcoming ? allItems : allItems.filter(item => item.key !== 'future'))

function onClick(status: string) {
  emit('select-status', props.statusFilter === status ? 'all' : status)
}
</script>

<template>
  <div class="mg-stats" :class="{ 'is-six': !includeUpcoming }" role="group" aria-label="媒体统计快捷筛选">
    <button
      v-for="item in items"
      :key="item.key"
      type="button"
      class="mg-stat-card"
      :class="{ 'is-active': statusFilter === item.status }"
      :aria-pressed="statusFilter === item.status"
      @click="onClick(item.status)"
    >
      <span>{{ item.label }}</span>
      <strong>{{ summary[item.key] ?? '—' }}</strong>
    </button>
  </div>
</template>

<style scoped>
.mg-stats { display: grid; grid-template-columns: repeat(7, minmax(96px, 1fr)); gap: 10px; margin-bottom: 16px; }
.mg-stats.is-six { grid-template-columns: repeat(6, minmax(96px, 1fr)); }
.mg-stat-card {
  display: block; text-align: left; font: inherit; cursor: pointer;
  border: 1px solid var(--mg-border); border-radius: 12px; padding: 12px 14px;
  background: var(--mg-surface); color: var(--mg-text);
  transition: border-color .15s, background-color .15s, transform .12s;
}
.mg-stat-card:hover { border-color: var(--mg-accent); transform: translateY(-1px); }
.mg-stat-card:focus-visible { outline: 2px solid var(--mg-accent); outline-offset: 2px; }
.mg-stat-card.is-active {
  border-color: var(--mg-accent);
  background: var(--mg-accent-soft);
  box-shadow: 0 0 0 1px var(--mg-accent);
}
.mg-stat-card span { display: block; color: var(--mg-muted); font-size: 12px; }
.mg-stat-card.is-active span { color: var(--mg-accent); font-weight: 700; }
.mg-stat-card strong { display: block; margin-top: 3px; font-size: 22px; color: var(--mg-text); }
@media (max-width: 900px) { .mg-stats { grid-template-columns: repeat(4, minmax(90px, 1fr)); } }
@media (max-width: 760px) {
  .mg-stats {
    display: flex; gap: 6px; padding: 1px; margin-bottom: 4px;
    overflow-x: auto; scroll-snap-type: x mandatory; -webkit-overflow-scrolling: touch; scrollbar-width: none;
  }
  .mg-stat-card { flex: 1 0 72px; padding: 5px 10px; min-height: 54px; scroll-snap-align: start; }
  .mg-stat-card strong { font-size: 17px; line-height: 1.15; margin-top: 2px; }
}
</style>
