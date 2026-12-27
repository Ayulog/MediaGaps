<script setup lang="ts">
import { computed } from 'vue'
import { LABELS, taskKindLabel, taskPhase, taskProgress } from '../formatters'

const props = defineProps<{
  catalog: any
  catalogFetched: boolean
  loading: boolean
  scans: any[]
  scanPollErrors: number
  settingsDraft: any
  settingsRevision: string
  serversInfo: { servers: Array<{ name: string; host?: string }>; selected?: string; error?: string | null }
  availableLibraries: Array<{ id: string; name: string; type?: string; excluded?: boolean }>
  episodeGroupOverrides?: Array<{ media_id: string; mode: string; episode_group_id?: string | null; episode_group_name?: string; title?: string; year?: number | null; updated_at?: string }>
  validation: any
  suspects: any
  cleanupInfo: any
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
  (e: 'start-scan', kind: string): void
  (e: 'scan-control', task: any, control: string): void
  (e: 'save-settings'): void
  (e: 'delete-episode-group-override', mediaId: string): void
  (e: 'export-diagnostics'): void
  (e: 'cleanup'): void
  (e: 'load-advanced'): void
}>()

const excludedSet = computed(() => new Set<string>(props.settingsDraft?.excluded_libraries || []))

function toggleExcludedLibrary(libraryId: string) {
  if (!props.settingsDraft) return
  const next = new Set<string>(props.settingsDraft.excluded_libraries || [])
  if (next.has(libraryId)) next.delete(libraryId)
  else next.add(libraryId)
  props.settingsDraft.excluded_libraries = Array.from(next)
}

function onAdvancedToggle(event: Event) {
  if ((event.target as HTMLDetailsElement).open) emit('load-advanced')
}

const serverOptions = computed(() => {
  const list = [...(props.serversInfo?.servers || [])]
  const current = props.settingsDraft?.emby_server
  if (current && !list.some(s => s.name === current)) {
    list.push({ name: current, host: '已保存' })
  }
  return list
})

const NUMERIC_DEFAULTS: Record<string, number> = {
  movie_buffer_days: 1, tv_buffer_days: 1, emby_page_size: 200, emby_rpm: 60,
  tmdb_rpm: 30, tmdb_concurrency: 2, poll_minutes: 15, poll_overlap_minutes: 5,
  reconcile_cycle_days: 7, cache_size_mib: 256, keep_generations: 5,
  idempotency_keep_days: 7, multi_episode_limit: 100, time_slice_seconds: 30,
  mp_overlay_ttl_seconds: 60, storage_cache_ttl_minutes: 30, sync_recheck_delay_seconds: 45,
}

function onSaveSettings() {
  if (props.settingsDraft) {
    for (const [key, fallback] of Object.entries(NUMERIC_DEFAULTS)) {
      const val = props.settingsDraft[key]
      if (val === '' || val === null || val === undefined || typeof val !== 'number' || !Number.isFinite(val)) {
        props.settingsDraft[key] = fallback
      }
    }
  }
  emit('save-settings')
}
</script>

<template>
  <section class="mg-settings-section">
    <div class="mg-section-heading">
      <div>
        <h2>扫描与设置</h2>
        <p>扫描只读读取库存；订阅和 MP 搜索操作只在明确点击后执行。</p>
      </div>
      <button type="button" @click="emit('refresh')">刷新</button>
    </div>

    <div class="mg-panel">
      <h3>扫描任务</h3>
      <div class="mg-toolbar">
        <button v-if="catalogFetched && !catalog?.report" type="button" class="mg-primary" :disabled="loading" @click="emit('start-scan', 'baseline')">首次扫描</button>
        <button v-else type="button" :disabled="!catalogFetched || loading" @click="emit('start-scan', 'target_refresh')">刷新缺口报告</button>
        <button type="button" :disabled="!catalog?.report || loading" @click="emit('start-scan', 'reconcile')">全库复查</button>
        <button type="button" :disabled="!catalog?.report || loading" @click="emit('start-scan', 'poll')">立即轮询</button>
      </div>
      <p v-if="!scans.length" class="mg-empty">没有扫描记录。</p>
      <p v-else class="mg-muted">活动任务每 10 秒更新一次进度；任务完成后自动更新目录。</p>
      <p v-if="scanPollErrors >= 3" class="mg-read-error">任务状态读取暂时失败，请点击本页“刷新”恢复更新。</p>
      <article v-for="task in scans" :key="task.id" class="mg-task">
        <div>
          <b>{{ LABELS[task.state] || task.state }}</b> · {{ taskPhase(task) }}
          <span v-if="taskProgress(task)"> · {{ taskProgress(task) }}</span>
          <p>{{ taskKindLabel(task.kind) }} · {{ task.updated_at || task.created_at }}</p>
        </div>
        <div class="mg-task-actions">
          <button v-if="['QUEUED', 'RUNNING'].includes(task.state)" type="button" @click="emit('scan-control', task, 'pause')">暂停</button>
          <button v-if="task.state === 'PAUSED'" type="button" @click="emit('scan-control', task, 'resume')">继续</button>
          <button v-if="['QUEUED', 'RUNNING', 'PAUSED'].includes(task.state)" type="button" @click="emit('scan-control', task, 'cancel')">取消</button>
        </div>
      </article>
    </div>

    <div v-if="settingsDraft" class="mg-panel">
      <h3>Emby 服务器与媒体库范围</h3>
      <div class="mg-scope-row">
        <label>
          目标 Emby 服务器
          <select v-model="settingsDraft.emby_server" aria-label="目标 Emby 服务器">
            <option value="">自动选择（仅配置单个 Emby 时）</option>
            <option v-for="srv in serverOptions" :key="srv.name" :value="srv.name">
              {{ srv.name }}{{ srv.host ? ` (${srv.host})` : '' }}
            </option>
          </select>
        </label>
        <small v-if="serversInfo?.error" class="mg-read-error">读取服务器列表失败：{{ serversInfo.error }}</small>
      </div>

      <div v-if="availableLibraries.length" class="mg-lib-scope">
        <p class="mg-lib-title">排除以下媒体库（默认扫描所有电影/剧集/混合库）：</p>
        <div class="mg-lib-grid">
          <label v-for="lib in availableLibraries" :key="lib.id" class="mg-lib-item">
            <input
              type="checkbox"
              :checked="excludedSet.has(lib.id)"
              @change="toggleExcludedLibrary(lib.id)"
            >
            <span>{{ lib.name }}</span>
            <small v-if="lib.type" class="mg-muted">({{ lib.type }})</small>
          </label>
        </div>
        <p class="mg-scope-warning">
          注意：被排除媒体库内的影片不会计入跨库库存并集，可能导致其他库的合集或剧集出现缺口误判；更改服务器或排除库后需重新扫描生效。
        </p>
      </div>
    </div>

    <div v-if="settingsDraft" class="mg-panel">
      <h3>网盘存储核验与自动同步入库（115 / CMS / STRM）</h3>
      <p class="mg-muted mg-storage-lead">
        扫描出现缺口时先核对网盘存储（通过 MoviePilot 整理历史 + 目录级缓存，防风控）：网盘同样缺失才报确定缺口；若仅网盘已有而 Emby 缺失，则自动触发同步入库并在延迟复核后转为已拥有。
      </p>
      <div class="mg-settings-grid">
        <label class="mg-span-full">
          <input v-model="settingsDraft.storage_verify_enabled" type="checkbox">
          启用扫描缺口网盘存储核验（先验网盘再报缺）
        </label>
        <template v-if="settingsDraft.storage_verify_enabled">
          <label><input v-model="settingsDraft.storage_auto_sync" type="checkbox"> 发现网盘已有时自动触发同步入库</label>
          <label><input v-model="settingsDraft.sync_emby_refresh" type="checkbox"> 同步后触发目标 Emby 局部刷新</label>
          <label>
            目标存储标识
            <input v-model="settingsDraft.storage_type" placeholder="u115">
          </label>
          <label>
            网盘媒体根前缀
            <input v-model="settingsDraft.strm_cloud_prefix" placeholder="/影视">
          </label>
          <label>
            目录缓存（分钟）
            <input v-model.number="settingsDraft.storage_cache_ttl_minutes" type="number" inputmode="numeric" min="1" max="1440">
          </label>
          <label>
            延迟复核（秒）
            <input v-model.number="settingsDraft.sync_recheck_delay_seconds" type="number" inputmode="numeric" min="10" max="600">
          </label>
          <label class="mg-span-full mg-wide-field">
            同步入库模式
            <select v-model="settingsDraft.storage_sync_mode">
              <option value="cms_native">CMS 原生事件补投递（推荐：由 CMS 原生建 STRM、下载字幕并完整写入 cloud_data）</option>
              <option value="local_strm">通用本地补写 .strm + Emby 刷新（不依赖 CMS，仅补写缺失 .strm）</option>
              <option value="webhook">仅调用自定义 Webhook + Emby 刷新</option>
            </select>
          </label>

          <template v-if="settingsDraft.storage_sync_mode === 'cms_native'">
            <label class="mg-wide-field">
              CMS 地址
              <input v-model="settingsDraft.cms_base_url" placeholder="http://192.168.0.66:9527">
            </label>
            <label class="mg-wide-field">
              CMS 用户名
              <input v-model="settingsDraft.cms_username" autocomplete="off" placeholder="admin">
            </label>
            <label class="mg-wide-field">
              CMS 密码
              <input v-model="settingsDraft.cms_password" type="password" autocomplete="new-password" placeholder="用于认证调用 CMS 同步接口">
            </label>
            <label class="mg-wide-field">
              CMS API Token（可选）
              <input v-model="settingsDraft.cms_api_token" type="password" autocomplete="off" placeholder="留空则使用登录会话触发 /api/sync/lift">
            </label>
          </template>

          <template v-else-if="settingsDraft.storage_sync_mode === 'local_strm'">
            <label class="mg-span-full mg-wide-field">
              本地 STRM 根目录
              <input v-model="settingsDraft.strm_local_root" placeholder="例如 C:/Data/CMS/media/影视">
            </label>
            <label class="mg-span-full mg-wide-field">
              STRM 302 地址模板
              <input v-model="settingsDraft.strm_url_template" placeholder="例如 http://192.168.0.66:9527/d/{pickcode}.{ext}?/{name}">
            </label>
            <label class="mg-span-full mg-wide-field">
              附加同步 Webhook（可选）
              <input v-model="settingsDraft.sync_webhook_url" type="password" autocomplete="off" placeholder="可选：补写后顺带通知的 Webhook URL">
            </label>
          </template>

          <template v-else>
            <label class="mg-span-full mg-wide-field">
              自定义同步 Webhook 地址
              <input v-model="settingsDraft.sync_webhook_url" type="password" autocomplete="off" placeholder="https:// 或 http:// 同步触发地址">
            </label>
          </template>
        </template>
      </div>
      <div class="mg-toolbar">
        <button type="button" class="mg-primary" :disabled="loading" @click="onSaveSettings">保存并重新加载</button>
      </div>
    </div>

    <div v-if="settingsDraft" class="mg-panel">
      <h3>插件设置</h3>
      <div class="mg-settings-grid">
        <label><input v-model="settingsDraft.enabled" type="checkbox"> 启用插件</label>
        <label><input v-model="settingsDraft.subscription_enabled" type="checkbox"> 允许在页面确认后创建订阅</label>
        <label><input v-model="settingsDraft.include_specials" type="checkbox"> 包含特别篇 Season 0</label>
        <label><input v-model="settingsDraft.poll_incremental" type="checkbox"> 启用增量轮询</label>
        <label><input v-model="settingsDraft.strict_identity_scope" type="checkbox"> 严格未识别阻断</label>
        <label><input v-model="settingsDraft.use_episode_groups" type="checkbox"> 启用剧集组自动对齐</label>
        <label class="mg-span-full">
          <input v-model="settingsDraft.notify_new_gaps" type="checkbox">
          发现新增确定缺口时发送 MoviePilot 通知（仅局部增量/刷新触发，首次扫描不推，尊重静默时段）
        </label>
        <label>时区 <input v-model="settingsDraft.timezone"></label>
        <label>电影缓冲天数 <input v-model.number="settingsDraft.movie_buffer_days" type="number" inputmode="numeric" min="0" max="30"></label>
        <label>剧集缓冲天数 <input v-model.number="settingsDraft.tv_buffer_days" type="number" inputmode="numeric" min="0" max="30"></label>
        <label>Emby 页大小 <input v-model.number="settingsDraft.emby_page_size" type="number" inputmode="numeric" min="100" max="500"></label>
        <label>Emby RPM <input v-model.number="settingsDraft.emby_rpm" type="number" inputmode="numeric" min="1" max="60"></label>
        <label>TMDB RPM <input v-model.number="settingsDraft.tmdb_rpm" type="number" inputmode="numeric" min="10" max="120"></label>
        <label>TMDB 并发 <input v-model.number="settingsDraft.tmdb_concurrency" type="number" inputmode="numeric" min="1" max="4"></label>
        <label>轮询间隔分钟 <input v-model.number="settingsDraft.poll_minutes" type="number" inputmode="numeric" min="5" max="1440"></label>
        <label>轮询重叠分钟 <input v-model.number="settingsDraft.poll_overlap_minutes" type="number" inputmode="numeric" min="0" max="120"></label>
        <label>对账周期天数 <input v-model.number="settingsDraft.reconcile_cycle_days" type="number" inputmode="numeric" min="1" max="30"></label>
        <label>静默时段 <input v-model="settingsDraft.quiet_hours" placeholder="23:00-07:00"></label>
        <label>缓存上限 MiB <input v-model.number="settingsDraft.cache_size_mib" type="number" inputmode="numeric" min="16" max="1024"></label>
        <label>保留报告代 <input v-model.number="settingsDraft.keep_generations" type="number" inputmode="numeric" min="2" max="10"></label>
        <label>幂等保留天数 <input v-model.number="settingsDraft.idempotency_keep_days" type="number" inputmode="numeric" min="1" max="90"></label>
        <label>跨集上限 <input v-model.number="settingsDraft.multi_episode_limit" type="number" inputmode="numeric" min="1" max="500"></label>
        <label>时间片秒 <input v-model.number="settingsDraft.time_slice_seconds" type="number" inputmode="numeric" min="5" max="300"></label>
        <label>宿主状态缓存秒 <input v-model.number="settingsDraft.mp_overlay_ttl_seconds" type="number" inputmode="numeric" min="0" max="600"></label>
      </div>
      <div class="mg-toolbar">
        <button type="button" class="mg-primary" :disabled="loading" @click="onSaveSettings">保存并重新加载</button>
        <span class="mg-spacer"></span>
        <small class="mg-muted">当前修订 {{ settingsRevision }}</small>
      </div>
    </div>

    <div class="mg-panel">
      <h3>已锁定的剧集 TMDB 版本</h3>
      <p v-if="!(episodeGroupOverrides || []).length" class="mg-empty">
        暂无手动锁定的剧集版本。可在任意剧集详情弹窗中点击“切换 TMDB 版本”进行锁定。
      </p>
      <div v-else class="mg-override-list">
        <article v-for="item in episodeGroupOverrides" :key="item.media_id" class="mg-override-row">
          <div class="mg-override-main">
            <b>{{ item.title || `TMDB ${item.media_id}` }}</b>
            <span v-if="item.year" class="mg-muted">({{ item.year }})</span>
            <span class="mg-suspect-tag">
              {{ item.mode === 'default' ? '已锁定 TMDB 默认版' : `已锁定剧集组：${item.episode_group_name || item.episode_group_id}` }}
            </span>
            <small class="mg-muted">TMDB {{ item.media_id }}</small>
          </div>
          <button
            type="button"
            class="mg-small"
            :disabled="loading"
            @click="emit('delete-episode-group-override', item.media_id)"
          >解除锁定</button>
        </article>
      </div>
    </div>

    <details class="mg-panel mg-advanced" @toggle="onAdvancedToggle">
      <summary>高级诊断与报告核验</summary>
      <div class="mg-toolbar">
        <button type="button" @click="emit('export-diagnostics')">导出诊断包</button>
        <button type="button" :disabled="loading" @click="emit('cleanup')">清理旧报告代</button>
        <button type="button" @click="emit('load-advanced')">加载疑点与核验</button>
      </div>
      <p v-if="cleanupInfo" class="mg-muted">
        已删除 {{ cleanupInfo.deleted_records || 0 }} 条可再生记录，涉及 {{ (cleanupInfo.deleted_generations || []).length }} 个旧代{{ cleanupInfo.vacuumed ? '，并已完成 SQLite 空间回收' : '' }}。
      </p>
      <template v-if="validation">
        <h3>报告核验</h3>
        <p>
          {{ validation.library_count }} 个库 · {{ validation.inventory_items }} 条 Item ·
          元数据{{ validation.metadata_complete ? '完整' : '含待核实' }} ·
          计数校验{{ validation.count_invariant ? '通过' : '失败' }}
        </p>
        <p v-if="validation.negative_evidence">全局两遍复查证据：{{ validation.negative_evidence.completed_at }}</p>
      </template>
      <template v-if="suspects">
        <h3>疑点清单</h3>
        <p>
          {{ suspects.diagnostics_total }} 条诊断 · {{ suspects.summary?.identity_roots || 0 }} 个身份根 ·
          {{ suspects.summary?.numbering_roots || 0 }} 个编号根
        </p>
        <article v-for="group in suspects.groups || []" :key="group.id" class="mg-suspect-card">
          <div class="mg-suspect-head">
            <b>{{ group.title || group.root_item_id }}</b>
            <span v-if="group.year" class="mg-muted">({{ group.year }})</span>
            <span class="mg-suspect-tag">{{ group.label }}</span>
            <span v-if="group.tmdb" class="mg-muted">TMDB {{ group.tmdb }}</span>
            <span v-for="lib in group.libraries || []" :key="lib" class="mg-suspect-tag">{{ lib }}</span>
            <span v-if="(group.affected_seasons || []).length" class="mg-muted">
              涉及 {{ group.affected_seasons.map((s: number) => `S${String(s).padStart(2, '0')}`).join('、') }}
            </span>
          </div>
          <p>{{ group.reason }}</p>
          <p v-if="group.suggestion" class="mg-suspect-suggestion">建议：{{ group.suggestion }}</p>
          <details v-if="(group.members || []).length" class="mg-suspect-members">
            <summary>查看异常条目 ({{ group.members.length }})</summary>
            <ul>
              <li v-for="m in group.members.slice(0, 20)" :key="`${m.diagnostic_code}-${m.item_id}`">
                <code>#{{ m.item_id }}</code>
                <span>{{ m.type || 'Item' }}</span>
                <b v-if="m.title">{{ m.title }}</b>
                <span v-if="m.season != null || m.episode != null">
                  {{ m.season != null ? `S${String(m.season).padStart(2, '0')}` : '' }}{{ m.episode != null ? `E${String(m.episode).padStart(2, '0')}` : '' }}
                </span>
                <span class="mg-muted">· {{ (suspects.code_labels || {})[m.diagnostic_code] || m.diagnostic_code }}</span>
              </li>
            </ul>
            <small v-if="group.members.length > 20" class="mg-muted">仅显示前 20 条，完整明细请导出诊断包。</small>
          </details>
        </article>
      </template>
      <p class="mg-muted">诊断信息只用于排查，不影响缺口列表和日常操作。</p>
    </details>
  </section>
</template>

<style scoped>
.mg-section-heading { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 12px; }
.mg-section-heading h2, .mg-section-heading p { margin: 0; }
.mg-section-heading h2 { color: var(--mg-text); }
.mg-section-heading p { color: var(--mg-muted); margin-top: 5px; }
.mg-panel {
  border: 1px solid var(--mg-border); border-radius: 14px; background: var(--mg-surface);
  padding: 15px; margin-bottom: 16px; box-shadow: 0 8px 26px #1b4c3d0b;
}
.mg-panel h3 { margin: 0 0 10px; font-size: 15px; color: var(--mg-text); }
.mg-settings-section button, .mg-settings-section select, .mg-settings-section input { font: inherit; }
.mg-settings-section button {
  border: 1px solid var(--mg-border); background: var(--mg-surface); color: var(--mg-text);
  border-radius: 9px; padding: 8px 12px; cursor: pointer;
}
.mg-settings-section button:hover { border-color: var(--mg-accent); }
.mg-settings-section button:disabled { opacity: .45; cursor: default; }
.mg-primary { border-color: var(--mg-accent) !important; background: var(--mg-primary) !important; color: var(--mg-on-primary, #fff) !important; font-weight: 700; }
.mg-toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.mg-spacer { flex: 1; }
.mg-muted { color: var(--mg-muted); }
.mg-empty { color: var(--mg-muted); padding: 10px 0; }
.mg-read-error { color: var(--mg-error); }
.mg-task { display: flex; justify-content: space-between; gap: 12px; align-items: center; border-top: 1px solid var(--mg-border); padding: 9px 0; }
.mg-task:first-of-type { border-top: 0; }
.mg-task p { margin: 3px 0 0; color: var(--mg-muted); font-size: 12px; }
.mg-task-actions { display: flex; gap: 6px; }
.mg-scope-row { display: flex; flex-wrap: wrap; gap: 12px; align-items: center; margin-bottom: 12px; }
.mg-scope-row label { display: flex; align-items: center; gap: 10px; font-size: 13px; color: var(--mg-muted); }
.mg-scope-row select, .mg-settings-grid input:not([type=checkbox]) {
  border: 1px solid var(--mg-border); border-radius: 9px; padding: 7px 9px;
  background: var(--mg-surface); color: var(--mg-text);
}
.mg-lib-scope { border-top: 1px solid var(--mg-border); padding-top: 12px; }
.mg-lib-title { margin: 0 0 8px; font-size: 13px; color: var(--mg-text); font-weight: 600; }
.mg-lib-grid { display: flex; flex-wrap: wrap; gap: 8px 16px; margin-bottom: 10px; }
.mg-lib-item { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--mg-text); cursor: pointer; }
.mg-scope-warning {
  margin: 0; padding: 8px 10px; border-radius: 8px; font-size: 12px; line-height: 1.5;
  color: var(--mg-warning); background: var(--mg-warning-bg);
}
.mg-settings-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 10px 14px; margin: 12px 0; }
.mg-settings-grid label { display: flex; align-items: center; justify-content: space-between; gap: 8px; color: var(--mg-muted); font-size: 13px; }
.mg-settings-grid label input:not([type=checkbox]) { width: 120px; box-sizing: border-box; }
.mg-settings-grid label:has(input[type=checkbox]) { justify-content: flex-start; }
.mg-span-full { grid-column: 1 / -1; }
.mg-storage-lead { margin: 0 0 8px; font-size: 12px; line-height: 1.5; }
.mg-wide-field { flex-direction: column; align-items: stretch !important; gap: 5px !important; }
.mg-wide-field input:not([type=checkbox]), .mg-wide-field select {
  width: 100% !important; box-sizing: border-box;
  border: 1px solid var(--mg-border); border-radius: 9px; padding: 7px 9px;
  background: var(--mg-surface); color: var(--mg-text);
}
.mg-advanced summary { cursor: pointer; font-weight: 700; color: var(--mg-muted); }
.mg-advanced h3 { margin-top: 14px; }
.mg-suspect-card { border-top: 1px solid var(--mg-border); padding: 10px 0; }
.mg-suspect-card:first-of-type { border-top: 0; }
.mg-suspect-card p { margin: 4px 0 0; font-size: 13px; color: var(--mg-muted); }
.mg-suspect-head { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 13px; }
.mg-suspect-head b { color: var(--mg-text); }
.mg-suspect-tag {
  display: inline-flex; align-items: center; border-radius: 999px; padding: 1px 8px;
  font-size: 11px; font-weight: 700; color: var(--mg-accent); background: var(--mg-accent-soft);
}
.mg-suspect-suggestion { color: var(--mg-text) !important; font-size: 12px !important; }
.mg-suspect-members { margin-top: 6px; font-size: 12px; color: var(--mg-muted); }
.mg-suspect-members summary { font-weight: 600; }
.mg-suspect-members ul { margin: 6px 0 4px; padding-left: 18px; display: flex; flex-direction: column; gap: 4px; }
.mg-suspect-members li { display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.mg-suspect-members code { font-family: monospace; color: var(--mg-accent); }
.mg-override-list { display: flex; flex-direction: column; gap: 8px; }
.mg-override-row {
  display: flex; align-items: center; justify-content: space-between; gap: 10px; flex-wrap: wrap;
  border-top: 1px solid var(--mg-border); padding-top: 9px;
}
.mg-override-row:first-child { border-top: 0; padding-top: 0; }
.mg-override-main { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; font-size: 13px; }
.mg-override-main b { color: var(--mg-text); }
.mg-small { padding: 5px 9px !important; font-size: 12px; }
@media (max-width: 760px) {
  .mg-settings-section { overflow-wrap: anywhere; }
  .mg-task, .mg-task-actions { flex-wrap: wrap; }
  .mg-scope-row label { width: 100%; min-width: 0; flex-direction: column; align-items: stretch; gap: 5px; }
  .mg-scope-row select, .mg-settings-grid input { max-width: 100%; min-width: 0; }
  .mg-settings-grid { grid-template-columns: minmax(0, 1fr); }
}
@media (pointer: coarse) {
  .mg-settings-section input, .mg-settings-section select { font-size: 16px; }
  .mg-settings-section button { min-height: 40px; }
}
</style>
