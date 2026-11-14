import { M as MediaGaps__loadShare__vue__loadShare__, _ as _export_sfc } from './_plugin-vue_export-helper-DCqd6VdL.js';
import './MediaGaps__mf_v__runtimeInit__mf_v__-DJXEeUlG.js';

const _hoisted_1 = { class: "mg-config" };
const _sfc_main = /* @__PURE__ */ MediaGaps__loadShare__vue__loadShare__.defineComponent({
  __name: "Config",
  props: {
    initialConfig: {}
  },
  emits: ["save", "close"],
  setup(__props, { emit: __emit }) {
    const props = __props;
    const emit = __emit;
    const config = MediaGaps__loadShare__vue__loadShare__.ref({
      enabled: false,
      subscription_enabled: false,
      include_specials: false,
      timezone: "Asia/Shanghai",
      movie_buffer_days: 1,
      tv_buffer_days: 1,
      emby_page_size: 200,
      emby_rpm: 60,
      tmdb_rpm: 30,
      tmdb_concurrency: 2,
      poll_minutes: 15,
      poll_overlap_minutes: 5,
      reconcile_cycle_days: 7,
      poll_incremental: true,
      quiet_hours: "",
      cache_size_mib: 256,
      keep_generations: 2,
      plan_ttl_seconds: 120,
      idempotency_keep_days: 7,
      multi_episode_limit: 100,
      time_slice_seconds: 30,
      mp_overlay_ttl_seconds: 60,
      recheck_evidence_minutes: 1440,
      ...props.initialConfig
    });
    return (_ctx, _cache) => {
      return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_1, [
        _cache[48] || (_cache[48] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "MediaGaps 设置", -1)),
        _cache[49] || (_cache[49] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "V0.10 本地验收版；启用后仍需在全页入口显式开始首次扫描。", -1)),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "checkbox",
            "onUpdate:modelValue": _cache[0] || (_cache[0] = ($event) => config.value.enabled = $event)
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, config.value.enabled]
          ]),
          _cache[25] || (_cache[25] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 启用插件", -1))
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "checkbox",
            "onUpdate:modelValue": _cache[1] || (_cache[1] = ($event) => config.value.subscription_enabled = $event)
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, config.value.subscription_enabled]
          ]),
          _cache[26] || (_cache[26] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 允许手动确认后创建订阅（仍需能力门控）", -1))
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "checkbox",
            "onUpdate:modelValue": _cache[2] || (_cache[2] = ($event) => config.value.include_specials = $event)
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, config.value.include_specials]
          ]),
          _cache[27] || (_cache[27] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 包含特别篇 Season 0", -1))
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "checkbox",
            "onUpdate:modelValue": _cache[3] || (_cache[3] = ($event) => config.value.poll_incremental = $event)
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, config.value.poll_incremental]
          ]),
          _cache[28] || (_cache[28] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 启用增量轮询", -1))
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[29] || (_cache[29] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("时区 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            "onUpdate:modelValue": _cache[4] || (_cache[4] = ($event) => config.value.timezone = $event)
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelText, config.value.timezone]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[30] || (_cache[30] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("电影缓冲天数 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "0",
            max: "30",
            "onUpdate:modelValue": _cache[5] || (_cache[5] = ($event) => config.value.movie_buffer_days = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.movie_buffer_days,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[31] || (_cache[31] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("剧集缓冲天数 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "0",
            max: "30",
            "onUpdate:modelValue": _cache[6] || (_cache[6] = ($event) => config.value.tv_buffer_days = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.tv_buffer_days,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[32] || (_cache[32] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("Emby 页大小 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "100",
            max: "500",
            "onUpdate:modelValue": _cache[7] || (_cache[7] = ($event) => config.value.emby_page_size = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.emby_page_size,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[33] || (_cache[33] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("Emby 请求/分钟 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "1",
            max: "60",
            "onUpdate:modelValue": _cache[8] || (_cache[8] = ($event) => config.value.emby_rpm = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.emby_rpm,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[34] || (_cache[34] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("TMDB 请求/分钟 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "10",
            max: "120",
            "onUpdate:modelValue": _cache[9] || (_cache[9] = ($event) => config.value.tmdb_rpm = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.tmdb_rpm,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[35] || (_cache[35] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("TMDB 并发 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "1",
            max: "4",
            "onUpdate:modelValue": _cache[10] || (_cache[10] = ($event) => config.value.tmdb_concurrency = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.tmdb_concurrency,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[36] || (_cache[36] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("轮询间隔（分钟） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "5",
            max: "1440",
            "onUpdate:modelValue": _cache[11] || (_cache[11] = ($event) => config.value.poll_minutes = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.poll_minutes,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[37] || (_cache[37] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("轮询重叠（分钟） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "0",
            max: "120",
            "onUpdate:modelValue": _cache[12] || (_cache[12] = ($event) => config.value.poll_overlap_minutes = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.poll_overlap_minutes,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[38] || (_cache[38] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("对账周期（天） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "1",
            max: "30",
            "onUpdate:modelValue": _cache[13] || (_cache[13] = ($event) => config.value.reconcile_cycle_days = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.reconcile_cycle_days,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[39] || (_cache[39] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("静默时段 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            "onUpdate:modelValue": _cache[14] || (_cache[14] = ($event) => config.value.quiet_hours = $event),
            placeholder: "例如 23:00-07:00"
          }, null, 512), [
            [MediaGaps__loadShare__vue__loadShare__.vModelText, config.value.quiet_hours]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[40] || (_cache[40] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("缓存上限（MiB） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "16",
            max: "1024",
            "onUpdate:modelValue": _cache[15] || (_cache[15] = ($event) => config.value.cache_size_mib = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.cache_size_mib,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[41] || (_cache[41] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("保留报告代 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "2",
            max: "10",
            "onUpdate:modelValue": _cache[16] || (_cache[16] = ($event) => config.value.keep_generations = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.keep_generations,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[42] || (_cache[42] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("计划有效期（秒） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "30",
            max: "3600",
            "onUpdate:modelValue": _cache[17] || (_cache[17] = ($event) => config.value.plan_ttl_seconds = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.plan_ttl_seconds,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[43] || (_cache[43] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("幂等保留（天） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "1",
            max: "90",
            "onUpdate:modelValue": _cache[18] || (_cache[18] = ($event) => config.value.idempotency_keep_days = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.idempotency_keep_days,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[44] || (_cache[44] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("跨集上限 ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "1",
            max: "500",
            "onUpdate:modelValue": _cache[19] || (_cache[19] = ($event) => config.value.multi_episode_limit = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.multi_episode_limit,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[45] || (_cache[45] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("时间片（秒） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "5",
            max: "300",
            "onUpdate:modelValue": _cache[20] || (_cache[20] = ($event) => config.value.time_slice_seconds = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.time_slice_seconds,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[46] || (_cache[46] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("宿主状态缓存（秒） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "0",
            max: "600",
            "onUpdate:modelValue": _cache[21] || (_cache[21] = ($event) => config.value.mp_overlay_ttl_seconds = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.mp_overlay_ttl_seconds,
              void 0,
              { number: true }
            ]
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
          _cache[47] || (_cache[47] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("预检证据时效（分钟） ", -1)),
          MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
            type: "number",
            min: "5",
            max: "4320",
            "onUpdate:modelValue": _cache[22] || (_cache[22] = ($event) => config.value.recheck_evidence_minutes = $event)
          }, null, 512), [
            [
              MediaGaps__loadShare__vue__loadShare__.vModelText,
              config.value.recheck_evidence_minutes,
              void 0,
              { number: true }
            ]
          ])
        ]),
        _cache[50] || (_cache[50] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "订阅创建仍受能力门控；本页不绕过预检、确认和幂等。", -1)),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
          onClick: _cache[23] || (_cache[23] = ($event) => emit("save", config.value))
        }, "保存设置"),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
          onClick: _cache[24] || (_cache[24] = ($event) => emit("close"))
        }, "关闭")
      ]);
    };
  }
});

const Config = /* @__PURE__ */ _export_sfc(_sfc_main, [["__scopeId", "data-v-80dba60e"]]);

export { Config as default };
