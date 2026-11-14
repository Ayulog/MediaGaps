import { M as MediaGaps__loadShare__vue__loadShare__, _ as _export_sfc } from './_plugin-vue_export-helper-DCqd6VdL.js';
import './MediaGaps__mf_v__runtimeInit__mf_v__-DJXEeUlG.js';

function client(api, pluginId) {
  if (!pluginId || !api?.get || !api?.post) throw new Error("宿主未提供插件 API 能力");
  return async (method, path, body, key) => {
    const url = `plugin/${encodeURIComponent(pluginId)}/v1/${path}`;
    const send = method === "get" ? api.get : method === "delete" ? api.delete : method === "put" ? api.put || api.post : method === "patch" ? api.patch || api.post : api.post;
    if (!send) throw new Error(`宿主未提供 ${method.toUpperCase()} 能力`);
    const result = method === "get" || method === "delete" ? await send(url) : await send(url, body, key ? { headers: { "Idempotency-Key": key } } : void 0);
    const data = result?.data?.api_version === 1 ? result.data : result;
    if (result?.success === false || !data || data.api_version !== 1 || !("result" in data))
      throw new Error(result?.message || data?.code || "响应格式不符合插件合同");
    return data.result;
  };
}

const _hoisted_1 = { class: "mg-page" };
const _hoisted_2 = { class: "mg-header" };
const _hoisted_3 = { class: "mg-toolbar" };
const _hoisted_4 = ["disabled"];
const _hoisted_5 = ["disabled"];
const _hoisted_6 = ["disabled"];
const _hoisted_7 = ["disabled"];
const _hoisted_8 = {
  key: 0,
  role: "alert",
  class: "mg-error"
};
const _hoisted_9 = {
  class: "mg-tabs",
  "aria-label": "功能导航"
};
const _hoisted_10 = ["aria-current", "onClick"];
const _hoisted_11 = { key: 1 };
const _hoisted_12 = { class: "mg-stats" };
const _hoisted_13 = { class: "mg-summary" };
const _hoisted_14 = { key: 0 };
const _hoisted_15 = { key: 0 };
const _hoisted_16 = { key: 1 };
const _hoisted_17 = ["disabled", "onClick"];
const _hoisted_18 = ["disabled", "onClick"];
const _hoisted_19 = ["onClick"];
const _hoisted_20 = ["onClick"];
const _hoisted_21 = ["onClick"];
const _hoisted_22 = { key: 2 };
const _hoisted_23 = { key: 0 };
const _hoisted_24 = { class: "mg-summary" };
const _hoisted_25 = { key: 0 };
const _hoisted_26 = {
  key: 1,
  class: "mg-notice"
};
const _hoisted_27 = { class: "mg-summary" };
const _hoisted_28 = { key: 0 };
const _hoisted_29 = { key: 3 };
const _hoisted_30 = { class: "mg-toolbar" };
const _hoisted_31 = { key: 0 };
const _hoisted_32 = { class: "mg-grid" };
const _hoisted_33 = ["onClick"];
const _hoisted_34 = { class: "mg-poster" };
const _hoisted_35 = ["src"];
const _hoisted_36 = { class: "mg-card-text" };
const _hoisted_37 = { key: 0 };
const _hoisted_38 = { key: 0 };
const _hoisted_39 = { key: 4 };
const _hoisted_40 = ["onClick"];
const _hoisted_41 = { key: 0 };
const _hoisted_42 = ["onClick"];
const _hoisted_43 = { key: 5 };
const _hoisted_44 = { key: 0 };
const _hoisted_45 = { class: "mg-summary" };
const _hoisted_46 = { key: 0 };
const _hoisted_47 = { key: 1 };
const _hoisted_48 = { key: 2 };
const _hoisted_49 = { class: "mg-table" };
const _hoisted_50 = { key: 0 };
const _hoisted_51 = { key: 1 };
const _hoisted_52 = { key: 2 };
const _hoisted_53 = { key: 6 };
const _hoisted_54 = ["onClick"];
const _hoisted_55 = { key: 7 };
const _hoisted_56 = {
  key: 0,
  class: "mg-summary"
};
const _hoisted_57 = { key: 0 };
const _hoisted_58 = ["value", "onChange"];
const _hoisted_59 = ["onClick"];
const _hoisted_60 = { key: 0 };
const _hoisted_61 = { key: 1 };
const _hoisted_62 = { key: 2 };
const _hoisted_63 = { class: "mg-toolbar" };
const _hoisted_64 = ["disabled", "onClick"];
const _hoisted_65 = ["disabled", "onClick"];
const _hoisted_66 = { key: 8 };
const _hoisted_67 = { key: 0 };
const _hoisted_68 = {
  key: 1,
  class: "mg-summary"
};
const _hoisted_69 = ["disabled"];
const _hoisted_70 = { key: 9 };
const _hoisted_71 = { key: 0 };
const _hoisted_72 = { class: "mg-table" };
const _hoisted_73 = ["disabled"];
const _hoisted_74 = { key: 1 };
const _hoisted_75 = { class: "mg-toolbar" };
const _hoisted_76 = { class: "mg-toolbar" };
const _hoisted_77 = { class: "mg-units" };
const _hoisted_78 = ["checked", "disabled", "onChange"];
const _hoisted_79 = { key: 0 };
const _hoisted_80 = { key: 1 };
const _hoisted_81 = ["onClick"];
const _hoisted_82 = ["onClick"];
const _hoisted_83 = ["onClick"];
const _hoisted_84 = { class: "mg-toolbar" };
const _hoisted_85 = ["disabled"];
const _hoisted_86 = ["disabled"];
const _hoisted_87 = ["disabled"];
const _hoisted_88 = ["disabled"];
const _hoisted_89 = ["disabled"];
const _hoisted_90 = { key: 0 };
const _hoisted_91 = { key: 0 };
const _hoisted_92 = { key: 0 };
const _hoisted_93 = { key: 1 };
const _hoisted_94 = ["value"];
const _hoisted_95 = { key: 0 };
const _hoisted_96 = { class: "mg-toolbar" };
const _hoisted_97 = ["disabled"];
const _sfc_main = /* @__PURE__ */ MediaGaps__loadShare__vue__loadShare__.defineComponent({
  __name: "AppPage",
  props: {
    api: {},
    pluginId: {},
    navKey: {}
  },
  setup(__props) {
    const props = __props;
    const tab = MediaGaps__loadShare__vue__loadShare__.ref("overview"), error = MediaGaps__loadShare__vue__loadShare__.ref(""), busy = MediaGaps__loadShare__vue__loadShare__.ref(false);
    const health = MediaGaps__loadShare__vue__loadShare__.ref(null), report = MediaGaps__loadShare__vue__loadShare__.ref(null), groups = MediaGaps__loadShare__vue__loadShare__.ref([]), detail = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const tasks = MediaGaps__loadShare__vue__loadShare__.ref([]), rules = MediaGaps__loadShare__vue__loadShare__.ref([]), todos = MediaGaps__loadShare__vue__loadShare__.ref([]), actions = MediaGaps__loadShare__vue__loadShare__.ref([]), caps = MediaGaps__loadShare__vue__loadShare__.ref({}), diagnostics = MediaGaps__loadShare__vue__loadShare__.ref([]), suspects = MediaGaps__loadShare__vue__loadShare__.ref(null), cleanupInfo = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const settings = MediaGaps__loadShare__vue__loadShare__.ref(null), settingsDraft = MediaGaps__loadShare__vue__loadShare__.ref(null), settingsRevision = MediaGaps__loadShare__vue__loadShare__.ref(""), subscriptions = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const validation = MediaGaps__loadShare__vue__loadShare__.ref(null), diagnosticCounts = MediaGaps__loadShare__vue__loadShare__.ref({}), diagnosticNext = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const selected = MediaGaps__loadShare__vue__loadShare__.ref([]), selection = MediaGaps__loadShare__vue__loadShare__.ref({}), plan = MediaGaps__loadShare__vue__loadShare__.ref(null), confirmed = MediaGaps__loadShare__vue__loadShare__.ref([]), intent = MediaGaps__loadShare__vue__loadShare__.ref("fill_gap"), mode = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const next = MediaGaps__loadShare__vue__loadShare__.ref(null), generation = MediaGaps__loadShare__vue__loadShare__.ref(null), selectedTab = MediaGaps__loadShare__vue__loadShare__.ref("all");
    const detailLimit = MediaGaps__loadShare__vue__loadShare__.ref(120);
    const visibleRows = MediaGaps__loadShare__vue__loadShare__.computed(() => detail.value?.rows?.slice(0, detailLimit.value) || []);
    const detailDialog = MediaGaps__loadShare__vue__loadShare__.ref(null), planDialog = MediaGaps__loadShare__vue__loadShare__.ref(null);
    MediaGaps__loadShare__vue__loadShare__.watch(detail, async (value) => {
      detailLimit.value = 120;
      await MediaGaps__loadShare__vue__loadShare__.nextTick();
      if (value && !detailDialog.value?.open) detailDialog.value?.showModal();
      else if (!value) detailDialog.value?.close();
    });
    MediaGaps__loadShare__vue__loadShare__.watch(plan, async (value) => {
      await MediaGaps__loadShare__vue__loadShare__.nextTick();
      if (value && !planDialog.value?.open) planDialog.value?.showModal();
      else if (!value) planDialog.value?.close();
    });
    let timer;
    const request = (method, path, body, key) => client(props.api, props.pluginId)(method, path, body, key);
    const stats = MediaGaps__loadShare__vue__loadShare__.computed(() => report.value?.summary || {});
    const readyCount = MediaGaps__loadShare__vue__loadShare__.computed(() => plan.value?.items.filter((i) => i.status === "READY").length || 0);
    const shownGroups = MediaGaps__loadShare__vue__loadShare__.computed(() => groups.value.filter((g) => selectedTab.value === "all" || (selectedTab.value === "tv" ? g.key.startsWith("tv:") : !g.key.startsWith("tv:"))));
    const labels = { owned: "已拥有", missing: "确认缺失", unverified: "待核实", eligible: "已到日期门槛", future: "未到日期门槛", unknown_date: "日期未知", READY: "可创建", BLOCKED_UNVERIFIED: "受限", CREATED: "订阅已创建", UNKNOWN: "创建结果待核对", QUEUED: "排队中", RUNNING: "处理中", SUCCEEDED: "扫描完成", FAILED: "失败", PAUSED: "已暂停", CANCELLED: "已取消" };
    async function run(fn) {
      busy.value = true;
      error.value = "";
      try {
        await fn();
      } catch (e) {
        error.value = e.message || "请求失败";
      } finally {
        busy.value = false;
      }
    }
    async function refresh() {
      const reportPromise = request("get", "reports/summary").then((r) => {
        report.value = r;
        if (generation.value !== r?.report?.generation) {
          groups.value = [];
          generation.value = r?.report?.generation || null;
          next.value = 0;
          detail.value = null;
        }
      });
      await Promise.all([
        request("get", "health").then((h) => {
          health.value = h;
        }),
        reportPromise,
        request("get", "scans").then((t) => {
          tasks.value = t;
        }),
        request("get", "capabilities").then((c) => {
          caps.value = c;
        })
      ]);
      if (groups.value.length === 0) await loadGroups();
      if (tab.value === "suspects") suspects.value = await request("get", "diagnostics/suspects");
    }
    async function loadGroups() {
      const q = await request("get", `reports/groups?offset=${next.value || 0}${generation.value ? `&generation=${generation.value}` : ""}`);
      groups.value.push(...q.items);
      generation.value = q.generation;
      next.value = q.next_offset;
    }
    async function openGroup(g) {
      await run(async () => {
        detail.value = await request("get", `reports/groups/${encodeURIComponent(g.key)}`);
      });
    }
    function selectable(row) {
      return !row.ignored && row.inventory_state !== "unverified" && row.eligibility === "eligible" && (intent.value === "upgrade" ? row.inventory_state === "owned" : row.inventory_state === "missing");
    }
    function toggle(row) {
      if (selection.value[row.key]) delete selection.value[row.key];
      else if (Object.keys(selection.value).length < 100) selection.value[row.key] = row;
      selected.value = Object.keys(selection.value);
    }
    function selectAll() {
      for (const row of detail.value?.rows || []) {
        if (Object.keys(selection.value).length >= 100) break;
        if (selectable(row)) selection.value[row.key] = row;
      }
      selected.value = Object.keys(selection.value);
    }
    function clearSelection() {
      selection.value = {};
      selected.value = [];
    }
    async function startRecheck() {
      await run(async () => {
        await request("post", "scans", { kind: "target_refresh" });
        await refresh();
      });
    }
    async function startScan() {
      await run(async () => {
        await request("post", "scans", { kind: "baseline" });
        await refresh();
      });
    }
    async function startPoll() {
      await run(async () => {
        await request("post", "scans", { kind: "poll" });
        await refresh();
      });
    }
    async function loadDiagnostics(offset = 0) {
      const data = await request("get", `diagnostics?offset=${offset}`);
      diagnostics.value = offset ? [...diagnostics.value, ...data.items] : data.items;
      diagnosticCounts.value = data.counts;
      diagnosticNext.value = data.next_offset;
    }
    async function loadSettings() {
      settings.value = await request("get", "settings");
      settingsDraft.value = JSON.parse(JSON.stringify(settings.value.config));
      settingsRevision.value = settings.value.revision;
    }
    async function saveSettings() {
      await run(async () => {
        const data = await request("put", "settings", { config: settingsDraft.value, expected_revision: settingsRevision.value });
        settings.value = data;
        settingsDraft.value = JSON.parse(JSON.stringify(data.config));
        settingsRevision.value = data.revision;
        await refresh();
      });
    }
    async function loadWork() {
      todos.value = await request("get", "todos");
      actions.value = await request("get", "actions");
      subscriptions.value = await request("get", "subscriptions");
    }
    async function changeTab(value) {
      tab.value = value;
      await run(async () => {
        if (value === "work") await loadWork();
        if (value === "ignore") rules.value = await request("get", "ignore-rules");
        if (value === "diagnostics") await loadDiagnostics();
        if (value === "suspects") suspects.value = await request("get", "diagnostics/suspects");
        if (value === "settings") await loadSettings();
        if (value === "validation") validation.value = await request("get", "reports/validation");
      });
    }
    async function prepare() {
      await run(async () => {
        const body = { generation: generation.value, scope_id: report.value?.report?.scope_id, scope_revision: report.value?.report?.scope_revision, policy_revision: report.value?.report?.policy_revision, intent: intent.value, selection_mode: mode.value, full: false, targets: Object.values(selection.value).map((r) => ({ key: r.key, selected_episodes: r.episode ? [r.episode] : [] })) };
        let p = await request("post", "action-plans", body);
        plan.value = p;
        confirmed.value = [];
        for (let i = 0; i < 300 && p.state === "BUILDING"; i++) {
          await new Promise((r) => setTimeout(r, 1e3));
          p = await request("get", `action-plans/${p.id}`);
          plan.value = p;
        }
        if (p.state === "BUILDING") throw new Error("预检仍在进行，请稍后重新打开计划");
      });
    }
    async function submit() {
      await run(async () => {
        const key = crypto.randomUUID();
        const a = await request("post", "actions", { plan_id: plan.value.id, plan_revision: plan.value.revision, confirmed_risk_ids: confirmed.value }, key);
        actions.value.unshift(a);
        plan.value = null;
        clearSelection();
        tab.value = "work";
      });
    }
    async function saveTodo() {
      await run(async () => {
        await request("post", "todos", { intent: intent.value, targets: Object.values(selection.value).map((r) => ({ key: r.key })) });
        tab.value = "work";
        todos.value = await request("get", "todos");
      });
    }
    async function patchTodo(todo, nextIntent) {
      await run(async () => {
        await request("patch", `todos/${todo.id}`, { intent: nextIntent });
        todos.value = await request("get", "todos");
      });
    }
    async function ignore(row) {
      await run(async () => {
        await request("post", "ignore-rules", { kind: "unit", target: row.key, reason: "" });
        detail.value = await request("get", `reports/groups/${encodeURIComponent(detail.value.key)}`);
      });
    }
    async function ignoreDiagnostic(code) {
      await run(async () => {
        await request("post", "ignore-rules", { kind: "diagnostic", target: code, reason: "诊断类型忽略" });
        await loadDiagnostics();
        rules.value = await request("get", "ignore-rules");
      });
    }
    async function controlAction(action, control2) {
      await run(async () => {
        await request("post", `actions/${action.id}/controls`, { control: control2, expected_revision: action.revision });
        actions.value = await request("get", "actions");
      });
    }
    async function loadVersions(row) {
      await run(async () => {
        row.versions = await request("get", `units/${encodeURIComponent(row.key)}/versions`);
      });
    }
    async function refreshUnit(row) {
      await run(async () => {
        const groupKey = detail.value?.key;
        await request("post", `units/${encodeURIComponent(row.key)}/refresh`);
        await refresh();
        if (groupKey) detail.value = await request("get", `reports/groups/${encodeURIComponent(groupKey)}`);
      });
    }
    async function restore(rule) {
      await run(async () => {
        await request("delete", `ignore-rules/${rule.id}`);
        rules.value = await request("get", "ignore-rules");
      });
    }
    async function control(task, value) {
      await run(async () => {
        await request("post", `scans/${task.id}/controls`, { control: value });
        tasks.value = await request("get", "scans");
      });
    }
    async function cleanup() {
      if (!confirm("将删除当前报告和上一份成功报告之外的旧报告代、Item 快照与复查指纹；不会删除规则、待办、计划、动作或未决记录。继续？")) return;
      await run(async () => {
        cleanupInfo.value = await request("post", "cache/cleanup", { keep_generations: 2 });
        await refresh();
      });
    }
    async function exportDiagnostics() {
      await run(async () => {
        const data = await request("get", "diagnostics/bundle");
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `mediagaps-diagnostics-${(/* @__PURE__ */ new Date()).toISOString().replace(/[:.]/g, "-")}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
      });
    }
    function trapFocus(event, dialog) {
      if (event.key !== "Tab" || !dialog) return;
      const nodes = Array.from(dialog.querySelectorAll("button,select,input,textarea,a[href]")).filter((el) => !el.hasAttribute("disabled"));
      if (!nodes.length) return;
      const first = nodes[0], last = nodes[nodes.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }
    function poster(url) {
      return typeof url === "string" && url.startsWith("/") ? `https://image.tmdb.org/t/p/w342${url}` : void 0;
    }
    MediaGaps__loadShare__vue__loadShare__.onMounted(() => {
      run(refresh);
      timer = setInterval(() => {
        if (busy.value) return;
        if (tasks.value.some((t) => ["RUNNING", "QUEUED"].includes(t.state))) run(refresh);
        else if (tab.value === "work" && actions.value.some((a) => ["QUEUED", "RUNNING", "RECONCILING"].includes(a.state))) run(loadWork);
      }, 5e3);
    });
    MediaGaps__loadShare__vue__loadShare__.onUnmounted(() => {
      if (timer) clearInterval(timer);
    });
    return (_ctx, _cache) => {
      return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("main", _hoisted_1, [
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("header", _hoisted_2, [
          _cache[36] || (_cache[36] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-eyebrow" }, "EMBY INVENTORY"),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("h1", null, [
              MediaGaps__loadShare__vue__loadShare__.createTextVNode("MediaGaps "),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("small", null, "V0.10 本地验收 0.3.0")
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "从已有收藏出发，看清媒体库存与待核实的缺口。")
          ], -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_3, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              disabled: busy.value,
              onClick: _cache[0] || (_cache[0] = ($event) => run(refresh))
            }, "刷新报告", 8, _hoisted_4),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              class: "mg-primary",
              disabled: busy.value || !health.value?.enabled,
              onClick: startScan
            }, "开始扫描", 8, _hoisted_5),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              disabled: busy.value || !health.value?.enabled || !report.value?.report,
              onClick: startPoll
            }, "立即轮询", 8, _hoisted_6),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              disabled: busy.value || !health.value?.enabled || !report.value?.report,
              onClick: startRecheck
            }, "复查待核实目标", 8, _hoisted_7)
          ])
        ]),
        _cache[101] || (_cache[101] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", { class: "mg-notice" }, "确定缺口仅来自完整只读复查；身份和编号不可靠的目标保留待核实。订阅创建关闭；已入库不代表 STRM 可播放。", -1)),
        error.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_8, MediaGaps__loadShare__vue__loadShare__.toDisplayString(error.value), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("nav", _hoisted_9, [
          (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList([["overview", "总览"], ["movies", "电影与剧集"], ["validation", "报告核验"], ["diagnostics", "问题诊断"], ["suspects", "疑点清单"], ["work", "待办与操作"], ["ignore", "忽略规则"], ["settings", "设置"], ["health", "运行健康"]], (t) => {
            return MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              key: t[0],
              "aria-current": tab.value === t[0] ? "page" : void 0,
              onClick: ($event) => changeTab(t[0])
            }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(t[1]), 9, _hoisted_10);
          }), 64))
        ]),
        tab.value === "overview" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_11, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_12, [
            (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList([["expected", "当前应有"], ["owned", "已确认拥有"], ["missing", "确认缺失"], ["unverified", "待核实"], ["actionable", "待处理"], ["covered", "订阅覆盖"]], (s) => {
              return MediaGaps__loadShare__vue__loadShare__.createElementVNode("article", {
                key: s[0]
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(s[1]), 1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("strong", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(stats.value[s[0]] ?? "—"), 1)
              ]);
            }), 64))
          ]),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_13, [
            _cache[37] || (_cache[37] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "库存基线", -1)),
            !report.value?.report ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_14, "尚无已发布报告。显式开始扫描后，会分页读取 MP 已配置的唯一 Emby，并逐步读取元数据。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "覆盖：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(report.value.report.coverage === "complete" ? "完整" : "部分 / 待验证") + " · 报告更新时间 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(report.value.report.observed_at) + " · 库存观测 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(report.value.report.inventory_observed_at || report.value.report.observed_at), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "完整率：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(stats.value.completion === null ? "待核实" : `${(stats.value.completion * 100).toFixed(1)}%`) + " · 未来 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(stats.value.future) + " · 日期未知 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(stats.value.unknown_date), 1)
            ], 64)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.mode), 1)
          ]),
          _cache[38] || (_cache[38] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "扫描任务", -1)),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(tasks.value, (task) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
              class: "mg-task",
              key: task.id
            }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[task.state] || task.state), 1),
                MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.phase) + " ", 1),
                task.kind === "target_refresh" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_15, "· 第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.pass_number) + " 遍 · 库 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(Math.min(task.library_index + 1, task.libraries.length)) + "/" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.libraries.length) + " · 页偏移 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.offset), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · 元数据已处理 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.metadata_done) + " · 剩余 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.metadata_queue?.length || 0) + " · 请求 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.requests), 1),
                task.errors?.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_16, MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.errors.length) + " 项元数据待核实，详见报告核验。", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
                task.state === "SUCCEEDED" && task.generation === report.value?.report?.generation ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 0,
                  disabled: busy.value,
                  onClick: ($event) => control(task, "rebuild_report")
                }, "重算已有报告", 8, _hoisted_17)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                task.state === "SUCCEEDED" && task.errors?.length && task.generation === report.value?.report?.generation ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 1,
                  disabled: busy.value,
                  onClick: ($event) => control(task, "retry_metadata")
                }, "重试失败元数据", 8, _hoisted_18)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                ["RUNNING", "QUEUED"].includes(task.state) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 2,
                  onClick: ($event) => control(task, "pause")
                }, "暂停", 8, _hoisted_19)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                task.state === "PAUSED" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 3,
                  onClick: ($event) => control(task, "resume")
                }, "继续", 8, _hoisted_20)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                ["RUNNING", "QUEUED", "PAUSED"].includes(task.state) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 4,
                  onClick: ($event) => control(task, "cancel")
                }, "取消", 8, _hoisted_21)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
              ])
            ]);
          }), 128))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "validation" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_22, [
          _cache[47] || (_cache[47] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "报告核验", -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            onClick: _cache[1] || (_cache[1] = ($event) => changeTab("validation"))
          }, "刷新核验"),
          !validation.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_23, "尚无已发布报告。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_24, [
              _cache[39] || (_cache[39] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "库存读取", -1)),
              validation.value.existence_contract === "emby-4.10.2.0-virtual-only" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_25, "已适配原版 Emby 4.10.2.0：正常 Item 可省略 LocationType；显式虚拟条目仍排除。拥有仅表示入库，不保证可播放。")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.library_count) + " 个库 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.inventory_items) + " 条 Item · 分页遍历" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.inventory_pages_finished ? "已结束" : "未结束"), 1),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(validation.value.item_types, (count, kind) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: kind }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(kind) + "：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(count), 1);
              }), 128)),
              _cache[40] || (_cache[40] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "分页结束不代表全部条目的身份与存在性已验证。", -1)),
              validation.value.diagnostic_counts.EXISTENCE_UNVERIFIED ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_26, MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.diagnostic_counts.EXISTENCE_UNVERIFIED) + " 条媒体尚无可靠存在性依据，保持待核实；不能将其解释为缺失或已拥有。", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_27, [
              _cache[43] || (_cache[43] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "TMDB 与报告", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.groups) + " 个分组 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.unique_units) + " 个唯一目标 · 元数据" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.metadata_complete ? "已补全" : "含待核实项"), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "计数校验：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.count_invariant ? "通过" : "失败") + "（当前应有 = 已拥有 + 确认缺失 + 待核实）", 1),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(validation.value.metadata_errors, (e, i) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: i }, [
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(e.code) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(e.target), 1),
                  e.work?.season !== void 0 ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_28, " · 第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(e.work.season) + " 季", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ]);
              }), 128)),
              _cache[44] || (_cache[44] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "空季或读取失败不会被当作已完整。重试会沿用本次库存快照，成功发布前保留上一份报告。", -1)),
              _cache[45] || (_cache[45] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "订阅创建：关闭", -1)),
              validation.value.negative_evidence ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 0 }, [
                _cache[41] || (_cache[41] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "目标复查证据", -1)),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "全部相关库两遍一致；权限与库列表复核完成。" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.negative_evidence.completed_at), 1),
                _cache[42] || (_cache[42] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "结论对应观测时刻；元数据沿用既有报告，期间的新增与删除需再次复查。", -1))
              ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
              _cache[46] || (_cache[46] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "仍待核实的原因", -1)),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(validation.value.unverified_by_type, (count, kind) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: kind }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(kind) + "：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(count), 1);
              }), 128)),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(validation.value.unverified_reasons, (count, code) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: code }, MediaGaps__loadShare__vue__loadShare__.toDisplayString({ IDENTITY_SCOPE_UNVERIFIED: "存在身份不明条目，不能排除副本", NUMBERING_SUSPECT: "季集编号存在歧义", TARGET_RECHECK_REQUIRED: "尚未完成目标复查", COVERAGE_INCOMPLETE: "库覆盖尚未验证" }[code] || code) + "：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(count), 1);
              }), 128))
            ])
          ], 64))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "movies" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_29, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_30, [
            _cache[49] || (_cache[49] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "电影合集与电视剧", -1)),
            MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
              "onUpdate:modelValue": _cache[2] || (_cache[2] = ($event) => selectedTab.value = $event),
              "aria-label": "媒体类型"
            }, [..._cache[48] || (_cache[48] = [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "all" }, "全部", -1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "movie" }, "电影", -1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "tv" }, "电视剧", -1)
            ])], 512), [
              [MediaGaps__loadShare__vue__loadShare__.vModelSelect, selectedTab.value]
            ])
          ]),
          !groups.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_31, "暂无可分析对象或元数据仍在读取中。")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_32, [
            (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(shownGroups.value, (g) => {
              return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                class: "mg-card",
                key: g.key,
                onClick: ($event) => openGroup(g)
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_34, [
                  poster(g.poster) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("img", {
                    key: 0,
                    src: poster(g.poster),
                    alt: "",
                    loading: "lazy",
                    onError: _cache[3] || (_cache[3] = ($event) => $event.target.style.display = "none")
                  }, null, 40, _hoisted_35)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  _cache[50] || (_cache[50] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, "MediaGaps", -1))
                ]),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_36, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.title || g.key), 1),
                  g.season !== null && g.season !== void 0 ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_37, "第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.season) + " 季", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "拥有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.summary.owned) + " / 应有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.summary.expected), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
                    MediaGaps__loadShare__vue__loadShare__.createTextVNode("待核实 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.summary.unverified) + " ", 1),
                    g.historical ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_38, "· 历史跟踪")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                  ])
                ])
              ], 8, _hoisted_33);
            }), 128))
          ]),
          next.value !== null ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
            key: 1,
            onClick: _cache[4] || (_cache[4] = ($event) => run(loadGroups))
          }, "加载更多")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "diagnostics" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_39, [
          _cache[51] || (_cache[51] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "问题诊断", -1)),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(diagnosticCounts.value, (count, code) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: code }, [
              MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(code) + "：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(count) + " ", 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: ($event) => ignoreDiagnostic(code)
              }, "忽略此类", 8, _hoisted_40)
            ]);
          }), 128)),
          !diagnostics.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_41, "暂无已发布诊断；这不代表扫描覆盖完整。")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(diagnostics.value, (d, i) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
              class: "mg-task",
              key: i
            }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(d.code) + " · Emby Item " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(d.item_id), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: ($event) => ignoreDiagnostic(d.code)
              }, "忽略此类", 8, _hoisted_42)
            ]);
          }), 128)),
          diagnosticNext.value !== null ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
            key: 1,
            onClick: _cache[5] || (_cache[5] = ($event) => run(() => loadDiagnostics(diagnosticNext.value)))
          }, "加载更多诊断")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "suspects" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_43, [
          _cache[57] || (_cache[57] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "疑点清单", -1)),
          _cache[58] || (_cache[58] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "只读列出当前报告的诊断根因，用于在 Emby 端修正源元数据；插件不会写回媒体、文件或订阅。", -1)),
          !suspects.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_44, "尚无已发布报告。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_45, [
              _cache[52] || (_cache[52] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "概览", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.diagnostics_total) + " 条诊断 · 身份疑点 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary.identity_roots) + " 组 · 编号疑点 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary.numbering_roots) + " 组 · 影响 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary.affected_episodes) + " 个单集 / " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary.affected_seasons) + " 个季", 1),
              _cache[53] || (_cache[53] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "修正后请重新执行“复查待核实目标”，让全库两遍复查生成新的否定证据。逐项目标数不会因清单展示而自动改变。", -1))
            ]),
            (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(suspects.value.groups, (g) => {
              return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                class: "mg-task",
                key: g.id
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.title || g.root_item_id), 1),
                  _cache[56] || (_cache[56] = MediaGaps__loadShare__vue__loadShare__.createTextVNode()),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("small", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.label) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.code_labels.join(" / ")), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.reason), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.suggestion), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
                    MediaGaps__loadShare__vue__loadShare__.createTextVNode("影响：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.affected_items) + " 条诊断", 1),
                    g.affected_episodes ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_46, " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.affected_episodes) + " 个单集", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    g.affected_seasons.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_47, " · 季 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.affected_seasons.join("、")), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    g.libraries.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_48, " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(g.libraries.join(" / ")), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                  ]),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("details", null, [
                    _cache[55] || (_cache[55] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("summary", null, "查看条目", -1)),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("table", _hoisted_49, [
                      _cache[54] || (_cache[54] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("thead", null, [
                        MediaGaps__loadShare__vue__loadShare__.createElementVNode("tr", null, [
                          MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "Item"),
                          MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "类型"),
                          MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "标题"),
                          MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "季/集"),
                          MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "TMDB")
                        ])
                      ], -1)),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("tbody", null, [
                        (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(g.members, (m) => {
                          return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("tr", {
                            key: m.diagnostic_code + ":" + m.item_id
                          }, [
                            MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(m.item_id), 1),
                            MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(m.type || "—"), 1),
                            MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(m.title || "—"), 1),
                            MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, [
                              m.season !== null && m.season !== void 0 ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_50, "S" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(m.season), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                              m.episode !== null && m.episode !== void 0 ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_51, "E" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(String(m.episode).padStart(2, "0")), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                              (m.season === null || m.season === void 0) && (m.episode === null || m.episode === void 0) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_52, "—")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                            ]),
                            MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(m.tmdb || "无"), 1)
                          ]);
                        }), 128))
                      ])
                    ])
                  ])
                ])
              ]);
            }), 128))
          ], 64))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "ignore" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_53, [
          _cache[59] || (_cache[59] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "忽略规则", -1)),
          _cache[60] || (_cache[60] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "忽略仅隐藏待处理提示，不改变库存与完整率。恢复子规则不会撤销父规则。", -1)),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(rules.value.filter((r) => r.active), (r) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
              class: "mg-task",
              key: r.id
            }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.kind) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.target), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: ($event) => restore(r)
              }, "恢复", 8, _hoisted_54)
            ]);
          }), 128))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "work" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_55, [
          _cache[63] || (_cache[63] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "待办与操作", -1)),
          _cache[64] || (_cache[64] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "待办不是订阅授权。订阅创建成功也不等于 Emby 已入库。", -1)),
          subscriptions.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_56, [
            _cache[61] || (_cache[61] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "MP 订阅只读快照", -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(subscriptions.value.active?.length || 0) + " 条活动订阅", 1),
              subscriptions.value.error ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_57, " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(subscriptions.value.error), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ])
          ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(todos.value, (t) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
              class: "mg-task",
              key: t.id
            }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
                  value: t.intent,
                  "aria-label": "待办意图",
                  onChange: ($event) => patchTodo(t, $event.target.value)
                }, [..._cache[62] || (_cache[62] = [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "fill_gap" }, "补缺", -1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "upgrade" }, "洗版", -1)
                ])], 40, _hoisted_58),
                MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(t.targets.length) + " 个选择 ", 1),
                (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(t.targets, (r) => {
                  return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", {
                    key: r.key
                  }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.key), 1);
                }), 128))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: ($event) => {
                  run(async () => {
                    await request("delete", `todos/${t.id}`);
                    todos.value = await request("get", "todos");
                  });
                }
              }, "移除待办", 8, _hoisted_59)
            ]);
          }), 128)),
          (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(actions.value, (a) => {
            return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
              class: "mg-summary",
              key: a.id
            }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(a.state) + " · 第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(a.revision) + " 版", 1),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(a.items, (i, n) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: n }, [
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.target.title) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[i.state] || i.state) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.code), 1),
                  i.evidence?.attribution === "matching_subscription_observed" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_60, " · 已检测到匹配订阅（本次创建待核对）")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  i.observed_host_ids?.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_61, " · 宿主匹配 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.observed_host_ids.join(",")), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  i.observed_history_ids?.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_62, " · 历史 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.observed_history_ids.join(",")), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ]);
              }), 128)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_63, [
                a.items.some((i) => i.state === "QUEUED") ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 0,
                  disabled: busy.value,
                  onClick: ($event) => controlAction(a, "cancel_pending")
                }, "取消未发项", 8, _hoisted_64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                a.items.some((i) => i.state === "UNKNOWN") ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 1,
                  disabled: busy.value,
                  onClick: ($event) => controlAction(a, "reconcile")
                }, "只读核对", 8, _hoisted_65)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
              ])
            ]);
          }), 128))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "settings" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_66, [
          _cache[88] || (_cache[88] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "设置", -1)),
          _cache[89] || (_cache[89] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "保存后会重新加载插件服务；订阅创建仍受能力门控。", -1)),
          !settingsDraft.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_67, "尚无设置。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_68, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
              _cache[65] || (_cache[65] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("启用插件 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "checkbox",
                "onUpdate:modelValue": _cache[6] || (_cache[6] = ($event) => settingsDraft.value.enabled = $event)
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.enabled]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
              _cache[66] || (_cache[66] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("允许手动确认后创建订阅 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "checkbox",
                "onUpdate:modelValue": _cache[7] || (_cache[7] = ($event) => settingsDraft.value.subscription_enabled = $event)
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.subscription_enabled]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
              _cache[67] || (_cache[67] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("包含特别篇 Season 0 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "checkbox",
                "onUpdate:modelValue": _cache[8] || (_cache[8] = ($event) => settingsDraft.value.include_specials = $event)
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.include_specials]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
              _cache[68] || (_cache[68] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("启用增量轮询 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "checkbox",
                "onUpdate:modelValue": _cache[9] || (_cache[9] = ($event) => settingsDraft.value.poll_incremental = $event)
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.poll_incremental]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[69] || (_cache[69] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("时区 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                "onUpdate:modelValue": _cache[10] || (_cache[10] = ($event) => settingsDraft.value.timezone = $event)
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelText, settingsDraft.value.timezone]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[70] || (_cache[70] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("电影缓冲 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[11] || (_cache[11] = ($event) => settingsDraft.value.movie_buffer_days = $event),
                min: "0",
                max: "30"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.movie_buffer_days,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[71] || (_cache[71] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 天 · 剧集缓冲 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[12] || (_cache[12] = ($event) => settingsDraft.value.tv_buffer_days = $event),
                min: "0",
                max: "30"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.tv_buffer_days,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[72] || (_cache[72] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 天", -1))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[73] || (_cache[73] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("Emby 页大小 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[13] || (_cache[13] = ($event) => settingsDraft.value.emby_page_size = $event),
                min: "100",
                max: "500"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.emby_page_size,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[74] || (_cache[74] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · Emby RPM ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[14] || (_cache[14] = ($event) => settingsDraft.value.emby_rpm = $event),
                min: "1",
                max: "60"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.emby_rpm,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[75] || (_cache[75] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · TMDB RPM ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[15] || (_cache[15] = ($event) => settingsDraft.value.tmdb_rpm = $event),
                min: "10",
                max: "120"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.tmdb_rpm,
                  void 0,
                  { number: true }
                ]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[76] || (_cache[76] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("轮询 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[16] || (_cache[16] = ($event) => settingsDraft.value.poll_minutes = $event),
                min: "5",
                max: "1440"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.poll_minutes,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[77] || (_cache[77] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 分钟 · 重叠 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[17] || (_cache[17] = ($event) => settingsDraft.value.poll_overlap_minutes = $event),
                min: "0",
                max: "120"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.poll_overlap_minutes,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[78] || (_cache[78] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 分钟 · 对账 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[18] || (_cache[18] = ($event) => settingsDraft.value.reconcile_cycle_days = $event),
                min: "1",
                max: "30"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.reconcile_cycle_days,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[79] || (_cache[79] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 天", -1))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[80] || (_cache[80] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("静默时段 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                "onUpdate:modelValue": _cache[19] || (_cache[19] = ($event) => settingsDraft.value.quiet_hours = $event),
                placeholder: "23:00-07:00"
              }, null, 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelText, settingsDraft.value.quiet_hours]
              ]),
              _cache[81] || (_cache[81] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · 证据时效 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[20] || (_cache[20] = ($event) => settingsDraft.value.recheck_evidence_minutes = $event),
                min: "5",
                max: "4320"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.recheck_evidence_minutes,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[82] || (_cache[82] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 分钟", -1))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[83] || (_cache[83] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("缓存 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[21] || (_cache[21] = ($event) => settingsDraft.value.cache_size_mib = $event),
                min: "16",
                max: "1024"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.cache_size_mib,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[84] || (_cache[84] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" MiB · 保留报告代 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[22] || (_cache[22] = ($event) => settingsDraft.value.keep_generations = $event),
                min: "2",
                max: "10"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.keep_generations,
                  void 0,
                  { number: true }
                ]
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
              _cache[85] || (_cache[85] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("计划 TTL ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[23] || (_cache[23] = ($event) => settingsDraft.value.plan_ttl_seconds = $event),
                min: "30",
                max: "3600"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.plan_ttl_seconds,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[86] || (_cache[86] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 秒 · 幂等保留 ", -1)),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                type: "number",
                "onUpdate:modelValue": _cache[24] || (_cache[24] = ($event) => settingsDraft.value.idempotency_keep_days = $event),
                min: "1",
                max: "90"
              }, null, 512), [
                [
                  MediaGaps__loadShare__vue__loadShare__.vModelText,
                  settingsDraft.value.idempotency_keep_days,
                  void 0,
                  { number: true }
                ]
              ]),
              _cache[87] || (_cache[87] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 天", -1))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "当前修订：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(settingsRevision.value), 1),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              class: "mg-primary",
              disabled: busy.value,
              onClick: saveSettings
            }, "保存并重新加载", 8, _hoisted_69)
          ]))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "health" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_70, [
          _cache[91] || (_cache[91] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "运行健康与能力", -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.mode), 1),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "范围 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.scope?.scope_id) + " · scope 修订 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.scope?.scope_revision) + " · policy 修订 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.scope?.policy_revision) + " · ignore 修订 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.scope?.ignore_revision), 1),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", { onClick: exportDiagnostics }, "导出诊断包"),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "轮询状态：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.poll_state?.last_poll_at || "尚未运行") + " · 脏目标 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.poll_state?.dirty_pending || 0) + " · 缓存 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.cache?.total || 0) + " 条（过期 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value?.cache?.expired || 0) + "）", 1),
          _cache[92] || (_cache[92] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "现场验证状态按能力分别记录；源码核对不代替现场验收。", -1)),
          health.value?.startup_error ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_71, MediaGaps__loadShare__vue__loadShare__.toDisplayString(health.value.startup_error), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("table", _hoisted_72, [
            _cache[90] || (_cache[90] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("thead", null, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("tr", null, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "能力"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "状态"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("th", null, "原因")
              ])
            ], -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("tbody", null, [
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(caps.value, (c, name) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("tr", { key: name }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(name), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(c.status), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("td", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(c.reason), 1)
                ]);
              }), 128))
            ])
          ]),
          _cache[93] || (_cache[93] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "报告代清理", -1)),
          _cache[94] || (_cache[94] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "只删除不再引用的旧报告代、Item 快照和复查指纹；保留当前报告、用户规则、待办、计划、动作和未决记录。", -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            disabled: busy.value || !report.value?.report,
            onClick: cleanup
          }, "清理更旧报告代", 8, _hoisted_73),
          cleanupInfo.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_74, "已删除 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(cleanupInfo.value.deleted_records) + " 条记录，涉及 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(cleanupInfo.value.deleted_generations.length) + " 个旧代；过期元数据缓存 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(cleanupInfo.value.expired_metadata_cache || 0) + " 条。", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("dialog", {
          ref_key: "detailDialog",
          ref: detailDialog,
          onCancel: _cache[30] || (_cache[30] = ($event) => detail.value = null),
          onKeydown: _cache[31] || (_cache[31] = ($event) => trapFocus($event, detailDialog.value)),
          class: "mg-dialog",
          "aria-label": "媒体详情"
        }, [
          detail.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 0 }, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_75, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(detail.value.title), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[25] || (_cache[25] = ($event) => detail.value = null)
              }, "关闭")
            ]),
            _cache[98] || (_cache[98] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "勾选后自动准备媒体身份，无需重填片名或 ID。", -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_76, [
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
                "onUpdate:modelValue": _cache[26] || (_cache[26] = ($event) => intent.value = $event),
                "aria-label": "订阅意图",
                onChange: _cache[27] || (_cache[27] = ($event) => clearSelection())
              }, [..._cache[95] || (_cache[95] = [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "fill_gap" }, "补缺", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "upgrade" }, "洗版（电影 / 季）", -1)
              ])], 544), [
                [MediaGaps__loadShare__vue__loadShare__.vModelSelect, intent.value]
              ]),
              detail.value.season !== null && detail.value.season !== void 0 ? MediaGaps__loadShare__vue__loadShare__.withDirectives((MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("select", {
                key: 0,
                "onUpdate:modelValue": _cache[28] || (_cache[28] = ($event) => mode.value = $event),
                "aria-label": "季范围"
              }, [..._cache[96] || (_cache[96] = [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: null }, "请选择范围", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", {
                  value: "selected_only",
                  disabled: ""
                }, "仅选中集（当前不可用）", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", {
                  value: "frozen_current",
                  disabled: ""
                }, "冻结当前已播（当前不可用）", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "follow_season" }, "本季补缺并追更（季级范围）", -1)
              ])], 512)), [
                [MediaGaps__loadShare__vue__loadShare__.vModelSelect, mode.value]
              ]) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_77, [
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(visibleRows.value, (r) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                  key: r.key,
                  class: "mg-unit"
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                      type: "checkbox",
                      checked: !!selection.value[r.key],
                      disabled: r.ignored || r.inventory_state === "unverified" || r.eligibility !== "eligible" || (intent.value === "upgrade" ? r.inventory_state !== "owned" : r.inventory_state === "owned"),
                      onChange: ($event) => toggle(r)
                    }, null, 40, _hoisted_78),
                    MediaGaps__loadShare__vue__loadShare__.createTextVNode(" " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.episode ? `E${String(r.episode).padStart(2, "0")}` : r.title) + " ", 1),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[r.inventory_state]), 1)
                  ]),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[r.eligibility]) + " " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.ignored ? "· 已忽略" : ""), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("details", null, [
                    _cache[97] || (_cache[97] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("summary", null, "证据", -1)),
                    (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(r.evidence_refs, (e) => {
                      return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", {
                        key: e.item_id
                      }, "Item " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(e.item_id) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(e.observed_at) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.versions ? `版本 ${r.versions.count}` : "版本数待核实"), 1);
                    }), 128)),
                    r.versions ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_79, [
                      (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(r.versions.versions, (v, i) => {
                        return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", { key: i }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(v.Name || v.Id) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(v.Width) + "x" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(v.Height) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(v.VideoCodec), 1);
                      }), 128))
                    ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    r.absence_evidence ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_80, "否定证据：全部相关库两遍复查 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(r.absence_evidence.observed_at), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(r.diagnostic_codes, (c) => {
                      return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: c }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(c), 1);
                    }), 128))
                  ]),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                    onClick: ($event) => loadVersions(r)
                  }, "读取版本", 8, _hoisted_81),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                    onClick: ($event) => refreshUnit(r)
                  }, "复查本目标", 8, _hoisted_82),
                  !r.ignored ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                    key: 0,
                    onClick: ($event) => ignore(r)
                  }, "忽略提示", 8, _hoisted_83)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ]);
              }), 128))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_84, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, "已选 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(selected.value.length) + " 项", 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                disabled: !detail.value.rows.length || busy.value,
                onClick: selectAll
              }, "全选本组（上限 100）", 8, _hoisted_85),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                disabled: !selected.value.length || busy.value,
                onClick: clearSelection
              }, "清空", 8, _hoisted_86),
              detail.value.rows.length > visibleRows.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                key: 0,
                disabled: busy.value,
                onClick: _cache[29] || (_cache[29] = ($event) => detailLimit.value += 120)
              }, "加载更多集", 8, _hoisted_87)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                disabled: !selected.value.length || busy.value,
                onClick: saveTodo
              }, "保存待办", 8, _hoisted_88),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                class: "mg-primary",
                disabled: !selected.value.length || busy.value,
                onClick: prepare
              }, "准备订阅", 8, _hoisted_89)
            ])
          ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ], 544),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("dialog", {
          ref_key: "planDialog",
          ref: planDialog,
          onCancel: _cache[34] || (_cache[34] = ($event) => plan.value = null),
          onKeydown: _cache[35] || (_cache[35] = ($event) => trapFocus($event, planDialog.value)),
          class: "mg-dialog mg-plan",
          "aria-label": "订阅确认"
        }, [
          plan.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 0 }, [
            _cache[100] || (_cache[100] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "确认订阅计划", -1)),
            plan.value.state === "BUILDING" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_90, "正在预检 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(plan.value.pending?.cursor || 0) + "/" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(plan.value.pending?.targets?.length || 0) + " 个目标，完成后显示可创建项。", 1)) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
              _cache[99] || (_cache[99] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "媒体信息已自动准备。确认后 MP 可能开始搜索、下载与整理。", -1)),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(plan.value.items, (i, n) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                  key: n,
                  class: "mg-task"
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, [
                    MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.target.title) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.target.media_id) + " ", 1),
                    i.target.season !== null ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_91, "第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.target.season) + " 季", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.intent === "upgrade" ? "洗版" : "补缺") + " · 范围 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.selection_mode || (i.target.media_type === "movie" ? "电影" : "未选")) + " · best_version " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.options?.best_version ?? "—") + " · full " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.options?.best_version_full ?? "—"), 1)
                  ]),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[i.status] || i.status) + " " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.code), 1),
                  i.status !== "READY" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_92, "跳过/阻断原因：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.code || "未就绪"), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  i.evidence?.generation ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_93, "证据代 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.evidence.generation) + " · 观测 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(i.evidence.observed_at || "—"), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ]);
              }), 128)),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(plan.value.risk_ids, (risk) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("label", {
                  class: "mg-risk",
                  key: risk
                }, [
                  MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                    type: "checkbox",
                    value: risk,
                    "onUpdate:modelValue": _cache[32] || (_cache[32] = ($event) => confirmed.value = $event)
                  }, null, 8, _hoisted_94), [
                    [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, confirmed.value]
                  ]),
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(" " + MediaGaps__loadShare__vue__loadShare__.toDisplayString({ host_followup: "知悉 MP 后续搜索、下载与整理", future_season: "授权本季已知未播及未来扩展范围", quality_baseline: "洗版首个资源不保证优于现有文件", transfer_settings: "当前整理目录与命名冲突风险需核对", full_season: "授权整包/全季范围" }[risk] || risk), 1)
                ]);
              }), 128)),
              !readyCount.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_95, "当前没有通过验证的可创建项，不会发起订阅。")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ], 64)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_96, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[33] || (_cache[33] = ($event) => plan.value = null)
              }, "关闭，不创建"),
              readyCount.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                key: 0,
                class: "mg-primary",
                disabled: busy.value || confirmed.value.length !== plan.value.risk_ids.length,
                onClick: submit
              }, "确认创建 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(readyCount.value) + " 项" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(intent.value === "upgrade" ? "洗版" : "补缺") + "订阅", 9, _hoisted_97)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ])
          ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ], 544)
      ]);
    };
  }
});

const AppPage = /* @__PURE__ */ _export_sfc(_sfc_main, [["__scopeId", "data-v-65c1f159"]]);

export { AppPage as default };
