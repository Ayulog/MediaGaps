<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'

const props = defineProps<{ initialConfig?: Record<string, any> }>()
const emit = defineEmits(['save', 'close'])

const rootEl = ref<HTMLElement | null>(null)
const theme = ref<'light' | 'dark'>('light')
let observer: MutationObserver | undefined

const config = ref<any>({
  enabled: false,
  subscription_enabled: true,
  include_specials: false,
  timezone: 'Asia/Shanghai',
  movie_buffer_days: 1,
  tv_buffer_days: 1,
  emby_server: '',
  excluded_libraries: [],
  emby_page_size: 200,
  emby_rpm: 60,
  tmdb_rpm: 30,
  tmdb_concurrency: 2,
  poll_minutes: 15,
  poll_overlap_minutes: 5,
  reconcile_cycle_days: 7,
  poll_incremental: true,
  notify_new_gaps: false,
  strict_identity_scope: true,
  use_episode_groups: true,
  quiet_hours: '',
  cache_size_mib: 256,
  keep_generations: 5,
  idempotency_keep_days: 7,
  multi_episode_limit: 100,
  time_slice_seconds: 30,
  mp_overlay_ttl_seconds: 60,
  ...props.initialConfig,
})

const NUMERIC_DEFAULTS: Record<string, number> = {
  movie_buffer_days: 1, tv_buffer_days: 1, emby_page_size: 200, emby_rpm: 60,
  tmdb_rpm: 30, tmdb_concurrency: 2, poll_minutes: 15, poll_overlap_minutes: 5,
  reconcile_cycle_days: 7, cache_size_mib: 256, keep_generations: 5,
  idempotency_keep_days: 7, multi_episode_limit: 100, time_slice_seconds: 30,
  mp_overlay_ttl_seconds: 60,
}

function onSave() {
  for (const [key, fallback] of Object.entries(NUMERIC_DEFAULTS)) {
    const val = config.value[key]
    if (val === '' || val === null || val === undefined || typeof val !== 'number' || !Number.isFinite(val)) {
      config.value[key] = fallback
    }
  }
  emit('save', config.value)
}

function detectTheme() {
  const hostDark = rootEl.value?.closest('.v-theme--dark')
  const hostLight = rootEl.value?.closest('.v-theme--light')
  theme.value = hostDark ? 'dark' : hostLight ? 'light'
    : (typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')
}

onMounted(() => {
  detectTheme()
  if (typeof MutationObserver !== 'undefined') {
    observer = new MutationObserver(() => detectTheme())
    let node = rootEl.value?.parentElement
    while (node) {
      observer.observe(node, { attributes: true, attributeFilter: ['class'] })
      node = node.parentElement
    }
  }
})

onUnmounted(() => { observer?.disconnect() })
</script>

<template>
  <section ref="rootEl" class="mg-config" :data-theme="theme">
    <h2>MediaGaps 设置 <small>0.5.3</small></h2>
    <p class="mg-lead">支持 Emby 4.8+ 媒体库缺口核对；启用后请在媒体缺口页面点击“首次扫描”。多 Emby 服务器及排除媒体库可在插件页面“扫描与设置”中选择。</p>

    <div class="mg-config-checks">
      <label><input v-model="config.enabled" type="checkbox"> 启用插件</label>
      <label><input v-model="config.subscription_enabled" type="checkbox"> 允许点击补缺 / 洗版后创建订阅</label>
      <label><input v-model="config.include_specials" type="checkbox"> 包含特别篇 Season 0</label>
      <label><input v-model="config.poll_incremental" type="checkbox"> 启用增量轮询</label>
      <label><input v-model="config.strict_identity_scope" type="checkbox"> 严格未识别阻断</label>
      <label><input v-model="config.use_episode_groups" type="checkbox"> 启用剧集组自动对齐</label>
      <label><input v-model="config.notify_new_gaps" type="checkbox"> 发现新增确定缺口时发送 MoviePilot 通知（首扫不推，尊重静默时段）</label>
    </div>

    <div class="mg-config-grid">
      <label>目标 Emby 服务器名 <input v-model="config.emby_server" placeholder="留空自动选择"></label>
      <label>时区 <input v-model="config.timezone"></label>
      <label>静默时段 <input v-model="config.quiet_hours" placeholder="例如 23:00-07:00"></label>
      <label>电影缓冲天数 <input v-model.number="config.movie_buffer_days" type="number" min="0" max="30"></label>
      <label>剧集缓冲天数 <input v-model.number="config.tv_buffer_days" type="number" min="0" max="30"></label>
      <label>Emby 页大小 <input v-model.number="config.emby_page_size" type="number" min="100" max="500"></label>
      <label>Emby 请求/分钟 <input v-model.number="config.emby_rpm" type="number" min="1" max="60"></label>
      <label>TMDB 请求/分钟 <input v-model.number="config.tmdb_rpm" type="number" min="10" max="120"></label>
      <label>TMDB 并发 <input v-model.number="config.tmdb_concurrency" type="number" min="1" max="4"></label>
      <label>轮询间隔（分钟） <input v-model.number="config.poll_minutes" type="number" min="5" max="1440"></label>
      <label>轮询重叠（分钟） <input v-model.number="config.poll_overlap_minutes" type="number" min="0" max="120"></label>
      <label>对账周期（天） <input v-model.number="config.reconcile_cycle_days" type="number" min="1" max="30"></label>
      <label>缓存上限（MiB） <input v-model.number="config.cache_size_mib" type="number" min="16" max="1024"></label>
      <label>保留报告代 <input v-model.number="config.keep_generations" type="number" min="2" max="10"></label>
      <label>幂等保留（天） <input v-model.number="config.idempotency_keep_days" type="number" min="1" max="90"></label>
      <label>跨集上限 <input v-model.number="config.multi_episode_limit" type="number" min="1" max="500"></label>
      <label>时间片（秒） <input v-model.number="config.time_slice_seconds" type="number" min="5" max="300"></label>
      <label>宿主状态缓存（秒） <input v-model.number="config.mp_overlay_ttl_seconds" type="number" min="0" max="600"></label>
    </div>

    <p v-if="(config.excluded_libraries || []).length" class="mg-note">
      当前已排除 {{ config.excluded_libraries.length }} 个媒体库（可在插件页面“扫描与设置”中调整）。
    </p>
    <p class="mg-note">扫描仅只读核对库存；只有主动点击补缺或洗版才会创建订阅。</p>
    <div class="mg-actions">
      <button type="button" class="mg-primary" @click="onSave">保存设置</button>
      <button type="button" @click="emit('close')">关闭</button>
    </div>
  </section>
</template>

<style scoped>
.mg-config {
  --mg-bg: #f4f7f5; --mg-surface: #fff; --mg-text: #17332b; --mg-muted: #536c62;
  --mg-border: #c9d8d2; --mg-accent: #176d58; --mg-primary: #247867;
  color-scheme: light; padding: 24px; line-height: 1.6;
  background: var(--mg-bg); color: var(--mg-text); border-radius: 12px;
}
.mg-config[data-theme=dark] {
  --mg-bg: #0e1725; --mg-surface: #162233; --mg-text: #edf5f1; --mg-muted: #aec2b9;
  --mg-border: #344b50; --mg-accent: #85dfbc; --mg-primary: #246e56;
  color-scheme: dark;
}
.mg-config h2 { margin: 0 0 6px; color: var(--mg-text); }
.mg-config h2 small { font-size: 12px; color: var(--mg-muted); font-weight: 500; margin-left: 6px; }
.mg-lead, .mg-note { margin: 0 0 14px; color: var(--mg-muted); font-size: 13px; }
.mg-config-checks { display: flex; flex-direction: column; gap: 8px; margin-bottom: 16px; }
.mg-config-checks label { display: inline-flex; align-items: center; gap: 8px; color: var(--mg-text); font-size: 13px; }
.mg-config-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px 14px; margin-bottom: 16px; }
.mg-config-grid label { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: var(--mg-muted); font-size: 13px; }
.mg-config-grid input {
  font: inherit; color: var(--mg-text); background: var(--mg-surface);
  border: 1px solid var(--mg-border); border-radius: 8px; padding: 5px 8px; width: 130px; box-sizing: border-box;
}
.mg-actions { display: flex; gap: 10px; }
.mg-config button {
  font: inherit; padding: 8px 16px; border: 1px solid var(--mg-border);
  border-radius: 8px; color: var(--mg-text); background: var(--mg-surface); cursor: pointer;
}
.mg-config button:hover { border-color: var(--mg-accent); }
.mg-config .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: #fff; font-weight: 700; }
</style>
