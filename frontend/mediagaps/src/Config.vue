<script setup lang="ts">
import { ref } from 'vue'
const props=defineProps<{initialConfig?:Record<string,any>}>()
const emit=defineEmits(['save','close'])
const config=ref<any>({
  enabled:false,subscription_enabled:false,include_specials:false,timezone:'Asia/Shanghai',
  movie_buffer_days:1,tv_buffer_days:1,emby_page_size:200,emby_rpm:60,tmdb_rpm:30,tmdb_concurrency:2,
  poll_minutes:15,poll_overlap_minutes:5,reconcile_cycle_days:7,poll_incremental:true,quiet_hours:'',
  cache_size_mib:256,keep_generations:2,plan_ttl_seconds:120,idempotency_keep_days:7,
  multi_episode_limit:100,time_slice_seconds:30,mp_overlay_ttl_seconds:60,recheck_evidence_minutes:1440,
  ...props.initialConfig,
})
</script>
<template><section class="mg-config">
  <h2>MediaGaps 设置</h2><p>0.4.4 个人使用版；启用后在媒体缺口页面点击“首次扫描”。</p>
  <label><input type="checkbox" v-model="config.enabled"> 启用插件</label>
  <label><input type="checkbox" v-model="config.subscription_enabled"> 允许点击补缺 / 洗版后创建订阅</label>
  <label><input type="checkbox" v-model="config.include_specials"> 包含特别篇 Season 0</label>
  <label><input type="checkbox" v-model="config.poll_incremental"> 启用增量轮询</label>
  <label>时区 <input v-model="config.timezone"></label>
  <label>电影缓冲天数 <input type="number" min="0" max="30" v-model.number="config.movie_buffer_days"></label>
  <label>剧集缓冲天数 <input type="number" min="0" max="30" v-model.number="config.tv_buffer_days"></label>
  <label>Emby 页大小 <input type="number" min="100" max="500" v-model.number="config.emby_page_size"></label>
  <label>Emby 请求/分钟 <input type="number" min="1" max="60" v-model.number="config.emby_rpm"></label>
  <label>TMDB 请求/分钟 <input type="number" min="10" max="120" v-model.number="config.tmdb_rpm"></label>
  <label>TMDB 并发 <input type="number" min="1" max="4" v-model.number="config.tmdb_concurrency"></label>
  <label>轮询间隔（分钟） <input type="number" min="5" max="1440" v-model.number="config.poll_minutes"></label>
  <label>轮询重叠（分钟） <input type="number" min="0" max="120" v-model.number="config.poll_overlap_minutes"></label>
  <label>对账周期（天） <input type="number" min="1" max="30" v-model.number="config.reconcile_cycle_days"></label>
  <label>静默时段 <input v-model="config.quiet_hours" placeholder="例如 23:00-07:00"></label>
  <label>缓存上限（MiB） <input type="number" min="16" max="1024" v-model.number="config.cache_size_mib"></label>
  <label>保留报告代 <input type="number" min="2" max="10" v-model.number="config.keep_generations"></label>
  <label>计划有效期（秒） <input type="number" min="30" max="3600" v-model.number="config.plan_ttl_seconds"></label>
  <label>幂等保留（天） <input type="number" min="1" max="90" v-model.number="config.idempotency_keep_days"></label>
  <label>跨集上限 <input type="number" min="1" max="500" v-model.number="config.multi_episode_limit"></label>
  <label>时间片（秒） <input type="number" min="5" max="300" v-model.number="config.time_slice_seconds"></label>
  <label>宿主状态缓存（秒） <input type="number" min="0" max="600" v-model.number="config.mp_overlay_ttl_seconds"></label>
  <label>预检证据时效（分钟） <input type="number" min="5" max="4320" v-model.number="config.recheck_evidence_minutes"></label>
  <p>扫描仅核对库存；只有主动点击补缺或洗版才会创建订阅。</p>
  <button @click="emit('save',config)">保存设置</button><button @click="emit('close')">关闭</button>
</section></template>
<style scoped>.mg-config{padding:24px;line-height:1.8;background:#f6f8f7;color:#17332b;color-scheme:light}.mg-config h2,.mg-config p,.mg-config label{color:#17332b}.mg-config input{color:#17332b;background:#fff}.mg-config button{color:#17332b;background:#fff}.mg-config label{display:block;margin:8px 0}.mg-config input[type=number]{border:1px solid #888;padding:4px;width:96px}.mg-config input:not([type]){border:1px solid #888;padding:4px;width:220px}.mg-config button{padding:8px 16px;margin-right:12px;border:1px solid #888;border-radius:6px}</style>
