<script setup lang="ts">
import { ref, inject, onMounted, onUnmounted } from 'vue'
import { closeHost, hostEnvironment } from './host-bridge'

const props = defineProps<{ initialConfig?: Record<string, any>; hostSdk?: any; pluginId?: string }>()
const emit = defineEmits(['save', 'close'])

const rootEl = ref<HTMLElement | null>(null)
const sdk = inject<any>('moviepilot:sdk', null) || props.hostSdk
const { isAppHost, platform, theme, observe } = hostEnvironment(sdk, rootEl)
function close() {
  if (isAppHost) void closeHost(sdk, () => emit('close'))
  else emit('close')
}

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
  storage_verify_enabled: false,
  storage_type: 'u115',
  storage_auto_sync: true,
  storage_sync_mode: 'cms_native',
  storage_cache_ttl_minutes: 30,
  sync_recheck_delay_seconds: 45,
  sync_emby_refresh: true,
  cms_base_url: '',
  cms_username: '',
  cms_password: '',
  cms_api_token: '',
  strm_cloud_prefix: '/影视',
  strm_local_root: '',
  strm_url_template: '',
  sync_webhook_url: '',
  ...props.initialConfig,
})

const NUMERIC_DEFAULTS: Record<string, number> = {
  movie_buffer_days: 1, tv_buffer_days: 1, emby_page_size: 200, emby_rpm: 60,
  tmdb_rpm: 30, tmdb_concurrency: 2, poll_minutes: 15, poll_overlap_minutes: 5,
  reconcile_cycle_days: 7, cache_size_mib: 256, keep_generations: 5,
  idempotency_keep_days: 7, multi_episode_limit: 100, time_slice_seconds: 30,
  mp_overlay_ttl_seconds: 60, storage_cache_ttl_minutes: 30, sync_recheck_delay_seconds: 45,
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

let cleanup: (() => void) | undefined
onMounted(() => { cleanup = observe() })
onUnmounted(() => cleanup?.())
</script>

<template>
  <section ref="rootEl" class="mg-config" :data-theme="theme" :data-app-host="isAppHost" :data-platform="platform">
    <button v-if="isAppHost" type="button" class="mg-close" aria-label="关闭设置" @click="close">关闭</button>
    <h2>MediaGaps 设置 <small>0.5.7</small></h2>
    <p class="mg-lead">支持 Emby 4.8+ 媒体库缺口核对与 115 存储自愈入库；多 Emby 选择、排除库与 CMS / STRM 同步参数可在插件页面“扫描与设置”中详细配置。</p>

    <div class="mg-config-checks">
      <label><input v-model="config.enabled" type="checkbox"> 启用插件</label>
      <label><input v-model="config.subscription_enabled" type="checkbox"> 允许点击补缺 / 洗版后创建订阅</label>
      <label><input v-model="config.include_specials" type="checkbox"> 包含特别篇 Season 0</label>
      <label><input v-model="config.poll_incremental" type="checkbox"> 启用增量轮询</label>
      <label><input v-model="config.strict_identity_scope" type="checkbox"> 严格未识别阻断</label>
      <label><input v-model="config.use_episode_groups" type="checkbox"> 启用剧集组自动对齐</label>
      <label><input v-model="config.storage_verify_enabled" type="checkbox"> 扫描缺口时核验网盘存储（115 已有则自动触发同步入库，详细参数在“扫描与设置”中配置）</label>
      <label><input v-model="config.notify_new_gaps" type="checkbox"> 发现新增确定缺口时发送 MoviePilot 通知（首扫不推，尊重静默时段）</label>
    </div>

    <div class="mg-config-grid">
      <label>目标 Emby 服务器名 <input v-model="config.emby_server" placeholder="留空自动选择"></label>
      <label>时区 <input v-model="config.timezone"></label>
      <label>静默时段 <input v-model="config.quiet_hours" placeholder="例如 23:00-07:00"></label>
      <label>电影缓冲天数 <input v-model.number="config.movie_buffer_days" type="number" inputmode="numeric" min="0" max="30"></label>
      <label>剧集缓冲天数 <input v-model.number="config.tv_buffer_days" type="number" inputmode="numeric" min="0" max="30"></label>
      <label>Emby 页大小 <input v-model.number="config.emby_page_size" type="number" inputmode="numeric" min="100" max="500"></label>
      <label>Emby 请求/分钟 <input v-model.number="config.emby_rpm" type="number" inputmode="numeric" min="1" max="60"></label>
      <label>TMDB 请求/分钟 <input v-model.number="config.tmdb_rpm" type="number" inputmode="numeric" min="10" max="120"></label>
      <label>TMDB 并发 <input v-model.number="config.tmdb_concurrency" type="number" inputmode="numeric" min="1" max="4"></label>
      <label>轮询间隔（分钟） <input v-model.number="config.poll_minutes" type="number" inputmode="numeric" min="5" max="1440"></label>
      <label>轮询重叠（分钟） <input v-model.number="config.poll_overlap_minutes" type="number" inputmode="numeric" min="0" max="120"></label>
      <label>对账周期（天） <input v-model.number="config.reconcile_cycle_days" type="number" inputmode="numeric" min="1" max="30"></label>
      <label>缓存上限（MiB） <input v-model.number="config.cache_size_mib" type="number" inputmode="numeric" min="16" max="1024"></label>
      <label>保留报告代 <input v-model.number="config.keep_generations" type="number" inputmode="numeric" min="2" max="10"></label>
      <label>幂等保留（天） <input v-model.number="config.idempotency_keep_days" type="number" inputmode="numeric" min="1" max="90"></label>
      <label>跨集上限 <input v-model.number="config.multi_episode_limit" type="number" inputmode="numeric" min="1" max="500"></label>
      <label>时间片（秒） <input v-model.number="config.time_slice_seconds" type="number" inputmode="numeric" min="5" max="300"></label>
      <label>宿主状态缓存（秒） <input v-model.number="config.mp_overlay_ttl_seconds" type="number" inputmode="numeric" min="0" max="600"></label>
    </div>

    <p v-if="(config.excluded_libraries || []).length" class="mg-note">
      当前已排除 {{ config.excluded_libraries.length }} 个媒体库（可在插件页面“扫描与设置”中调整）。
    </p>
    <p class="mg-note">扫描仅只读核对库存；只有主动点击补缺或洗版才会创建订阅。</p>
    <div class="mg-actions">
      <button type="button" class="mg-primary" @click="onSave">保存设置</button>
      <button type="button" @click="close">关闭</button>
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
.mg-config .mg-primary { border-color: var(--mg-accent); background: var(--mg-primary); color: var(--mg-on-primary, #fff); font-weight: 700; }
.mg-config[data-app-host=true] {
  --mg-bg: transparent;
  --mg-surface: var(--mp-surface-glass, var(--mg-fallback, #fff));
  --mg-raised: var(--mp-surface-elevated, var(--mg-fallback, #f8fbfa));
  --mg-border: var(--mp-surface-border, #82918b55);
  --mg-text: var(--mp-text-primary, var(--mg-fallback-text, #17332b));
  --mg-muted: var(--mp-text-secondary, var(--mg-fallback-muted, #536c62));
  --mg-accent: var(--mp-accent, var(--mg-fallback-accent, #176d58));
  --mg-primary: var(--mp-accent, #247867);
  --mg-on-primary: var(--mp-on-accent, #fff);
  --mg-accent-soft: color-mix(in srgb, var(--mg-accent) 14%, var(--mg-raised));
  background: transparent;
}
.mg-config[data-app-host=true][data-theme=dark] {
  --mg-fallback: #162233; --mg-fallback-text: #edf5f1;
  --mg-fallback-muted: #aec2b9; --mg-fallback-accent: #85dfbc;
}
.mg-actions { padding-bottom: var(--mp-safe-bottom, env(safe-area-inset-bottom, 0px)); }
.mg-config .mg-close { float: right; min-height: 44px; }
@media (max-width: 760px) {
  .mg-config { padding: 12px; }
  .mg-config h2 { font-size: 18px; line-height: 44px; }
  .mg-config-grid input { min-width: 0; max-width: 55%; min-height: 40px; }
}
@media (pointer: coarse) {
  .mg-config input { font-size: 16px; }
  .mg-config-checks label { min-height: 36px; }
}
</style>
