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
const _hoisted_3 = { class: "mg-header-actions" };
const _hoisted_4 = ["disabled"];
const _hoisted_5 = ["disabled"];
const _hoisted_6 = {
  class: "mg-tabs",
  "aria-label": "MediaGaps 导航"
};
const _hoisted_7 = {
  key: 0,
  class: "mg-error",
  role: "alert"
};
const _hoisted_8 = {
  key: 2,
  class: "mg-section"
};
const _hoisted_9 = { class: "mg-stats" };
const _hoisted_10 = { class: "mg-panel mg-filter-panel" };
const _hoisted_11 = { class: "mg-search-row" };
const _hoisted_12 = { class: "mg-search" };
const _hoisted_13 = { class: "mg-inline-check" };
const _hoisted_14 = {
  class: "mg-view-toggle",
  role: "group",
  "aria-label": "视图"
};
const _hoisted_15 = {
  class: "mg-pills",
  role: "group",
  "aria-label": "状态筛选"
};
const _hoisted_16 = ["onClick"];
const _hoisted_17 = { class: "mg-select-tools" };
const _hoisted_18 = {
  key: 0,
  class: "mg-empty"
};
const _hoisted_19 = {
  key: 1,
  class: "mg-empty"
};
const _hoisted_20 = {
  key: 2,
  class: "mg-empty"
};
const _hoisted_21 = ["checked", "aria-label", "onClick"];
const _hoisted_22 = ["onClick", "onKeydown"];
const _hoisted_23 = ["src"];
const _hoisted_24 = { class: "mg-card-content" };
const _hoisted_25 = { class: "mg-card-heading" };
const _hoisted_26 = {
  key: 0,
  class: "mg-season"
};
const _hoisted_27 = {
  key: 1,
  class: "mg-badge mg-badge-green"
};
const _hoisted_28 = {
  key: 2,
  class: "mg-badge mg-badge-amber"
};
const _hoisted_29 = { class: "mg-meta" };
const _hoisted_30 = { key: 0 };
const _hoisted_31 = { key: 1 };
const _hoisted_32 = { class: "mg-missing" };
const _hoisted_33 = {
  key: 0,
  class: "mg-season-tags"
};
const _hoisted_34 = ["onClick"];
const _hoisted_35 = { key: 0 };
const _hoisted_36 = {
  key: 1,
  class: "mg-amber"
};
const _hoisted_37 = { class: "mg-card-actions" };
const _hoisted_38 = ["onClick"];
const _hoisted_39 = ["onClick"];
const _hoisted_40 = ["onClick"];
const _hoisted_41 = ["onClick"];
const _hoisted_42 = ["onClick"];
const _hoisted_43 = ["onClick"];
const _hoisted_44 = ["onClick"];
const _hoisted_45 = {
  key: 4,
  class: "mg-load-more"
};
const _hoisted_46 = {
  key: 3,
  class: "mg-section"
};
const _hoisted_47 = { class: "mg-panel mg-filter-panel" };
const _hoisted_48 = { class: "mg-search-row" };
const _hoisted_49 = { class: "mg-search" };
const _hoisted_50 = ["value"];
const _hoisted_51 = ["disabled"];
const _hoisted_52 = {
  key: 0,
  class: "mg-empty"
};
const _hoisted_53 = {
  key: 1,
  class: "mg-rule-list"
};
const _hoisted_54 = { class: "mg-check" };
const _hoisted_55 = ["checked", "onChange"];
const _hoisted_56 = { class: "mg-rule-main" };
const _hoisted_57 = { key: 0 };
const _hoisted_58 = ["onClick"];
const _hoisted_59 = {
  key: 4,
  class: "mg-section"
};
const _hoisted_60 = { class: "mg-section-heading" };
const _hoisted_61 = { class: "mg-panel" };
const _hoisted_62 = { class: "mg-toolbar" };
const _hoisted_63 = {
  key: 0,
  class: "mg-empty"
};
const _hoisted_64 = { key: 0 };
const _hoisted_65 = { class: "mg-task-actions" };
const _hoisted_66 = ["onClick"];
const _hoisted_67 = ["onClick"];
const _hoisted_68 = ["onClick"];
const _hoisted_69 = {
  key: 0,
  class: "mg-panel"
};
const _hoisted_70 = { class: "mg-settings-grid" };
const _hoisted_71 = { class: "mg-toolbar" };
const _hoisted_72 = ["disabled"];
const _hoisted_73 = { class: "mg-toolbar" };
const _hoisted_74 = ["disabled"];
const _hoisted_75 = {
  key: 0,
  class: "mg-muted"
};
const _hoisted_76 = { key: 0 };
const _hoisted_77 = {
  key: 5,
  class: "mg-batch-bar"
};
const _hoisted_78 = ["disabled"];
const _hoisted_79 = ["disabled"];
const _hoisted_80 = ["disabled"];
const _hoisted_81 = { class: "mg-dialog-head" };
const _hoisted_82 = { class: "mg-detail-movies" };
const _hoisted_83 = { class: "mg-check" };
const _hoisted_84 = ["checked", "onChange"];
const _hoisted_85 = ["src"];
const _hoisted_86 = { class: "mg-detail-movie-main" };
const _hoisted_87 = { key: 0 };
const _hoisted_88 = { key: 0 };
const _hoisted_89 = { class: "mg-card-actions" };
const _hoisted_90 = ["onClick"];
const _hoisted_91 = ["onClick"];
const _hoisted_92 = ["onClick"];
const _hoisted_93 = ["onClick"];
const _hoisted_94 = ["onClick"];
const _hoisted_95 = { class: "mg-dialog-actions" };
const _hoisted_96 = ["disabled"];
const _hoisted_97 = ["disabled"];
const _hoisted_98 = { class: "mg-dialog-actions" };
const _hoisted_99 = ["disabled"];
const _hoisted_100 = { class: "mg-season-list" };
const _hoisted_101 = ["onClick"];
const _hoisted_102 = { class: "mg-muted" };
const _hoisted_103 = { class: "mg-dialog-actions" };
const _hoisted_104 = ["disabled"];
const _hoisted_105 = ["disabled"];
const _hoisted_106 = { class: "mg-episode-list" };
const _hoisted_107 = { class: "mg-episode-no" };
const _hoisted_108 = { class: "mg-episode-state" };
const _hoisted_109 = { class: "mg-muted" };
const _hoisted_110 = {
  key: 0,
  class: "mg-muted"
};
const _hoisted_111 = ["onClick"];
const _hoisted_112 = { key: 1 };
const _sfc_main = /* @__PURE__ */ MediaGaps__loadShare__vue__loadShare__.defineComponent({
  __name: "AppPage",
  props: {
    api: {},
    pluginId: {},
    navKey: {},
    hostSdk: {},
    nativeSubscribe: { type: Function },
    subscriptionManager: { type: Function }
  },
  setup(__props) {
    const props = __props;
    const sdk = MediaGaps__loadShare__vue__loadShare__.inject("moviepilot:sdk", props.hostSdk || null);
    const hostToast = MediaGaps__loadShare__vue__loadShare__.inject("moviepilot:toast", null) || sdk?.ui?.toast || null;
    const nativeSubscribeFn = MediaGaps__loadShare__vue__loadShare__.inject("moviepilot:nativeSubscribe", props.nativeSubscribe || null) || sdk?.subscriptions?.create || null;
    const subscriptionManagerFn = MediaGaps__loadShare__vue__loadShare__.inject("moviepilot:subscriptionManager", props.subscriptionManager || null) || sdk?.subscriptions?.manage || null;
    const request = (method, path, body, key) => client(props.api, props.pluginId)(method, path, body, key);
    const tab = MediaGaps__loadShare__vue__loadShare__.ref("gaps");
    const loading = MediaGaps__loadShare__vue__loadShare__.ref(false);
    const error = MediaGaps__loadShare__vue__loadShare__.ref("");
    const toast = MediaGaps__loadShare__vue__loadShare__.ref(null);
    let toastTimer = null;
    const catalog = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const catalogItems = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const searchQuery = MediaGaps__loadShare__vue__loadShare__.ref("");
    const statusFilter = MediaGaps__loadShare__vue__loadShare__.ref("actionable");
    const typeFilter = MediaGaps__loadShare__vue__loadShare__.ref("all");
    const groupTvSeasons = MediaGaps__loadShare__vue__loadShare__.ref(true);
    const sortBy = MediaGaps__loadShare__vue__loadShare__.ref("missing_desc");
    const viewMode = MediaGaps__loadShare__vue__loadShare__.ref("grid");
    const renderLimit = MediaGaps__loadShare__vue__loadShare__.ref(120);
    const selectedKeys = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const lastSelectIndex = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const detail = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const detailRows = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const detailMovieSelection = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const detailDialog = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const settings = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const settingsDraft = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const settingsRevision = MediaGaps__loadShare__vue__loadShare__.ref("");
    const scans = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const validation = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const suspects = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const cleanupInfo = MediaGaps__loadShare__vue__loadShare__.ref(null);
    const rules = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const ignoreSearch = MediaGaps__loadShare__vue__loadShare__.ref("");
    const ignoreKind = MediaGaps__loadShare__vue__loadShare__.ref("all");
    const ignoreSelection = MediaGaps__loadShare__vue__loadShare__.ref([]);
    const summary = MediaGaps__loadShare__vue__loadShare__.computed(() => catalog.value?.summary || {});
    const statusLabels = {
      actionable: "待补缺",
      all_gaps: "全部缺口",
      covered: "已订阅中",
      unverified: "含待核实",
      owned: "已完整/可洗版",
      all: "全部"
    };
    const statusOrder = ["actionable", "all_gaps", "covered", "unverified", "owned", "all"];
    const labels = {
      owned: "已拥有",
      missing: "缺失",
      unverified: "待核实",
      future: "未到日期",
      unknown_date: "日期未知",
      eligible: "已到日期",
      READY: "可创建",
      CREATED: "已创建",
      SKIPPED_EXISTING: "已存在",
      QUEUED: "排队中",
      RUNNING: "处理中",
      PAUSED: "已暂停",
      CANCELLED: "已取消",
      CREATED_OK: "已创建"
    };
    function showToast(message, type = "success") {
      toast.value = { message, type };
      if (toastTimer) clearTimeout(toastTimer);
      toastTimer = setTimeout(() => {
        toast.value = null;
      }, 3e3);
      try {
        const target = hostToast?.[type] || hostToast?.info;
        target?.(message);
      } catch {
      }
    }
    function errorText(e) {
      return e?.message || e?.code || "操作失败";
    }
    async function guard(fn, silent = false) {
      if (!silent) loading.value = true;
      error.value = "";
      try {
        await fn();
      } catch (e) {
        error.value = errorText(e);
        showToast(error.value, "error");
      } finally {
        if (!silent) loading.value = false;
      }
    }
    async function refreshCatalog(silent = false) {
      if (!silent) loading.value = true;
      try {
        const result = await request("get", "reports/catalog");
        catalog.value = result;
        catalogItems.value = result?.items || [];
        const valid = new Set(displayItems.value.map((item) => item.key));
        selectedKeys.value = selectedKeys.value.filter((key) => valid.has(key));
      } finally {
        if (!silent) loading.value = false;
      }
    }
    function matchesSearch(item) {
      const q = searchQuery.value.trim().toLowerCase();
      if (!q) return true;
      const values = [item.title, item.media_id, item.year, item.season];
      for (const movie of item.movies || []) values.push(movie.title, movie.media_id, movie.year);
      for (const season of item.seasons || []) values.push(season.title, season.year);
      return values.some((value) => value !== null && value !== void 0 && String(value).toLowerCase().includes(q));
    }
    function statusCounts(items) {
      return {
        actionable: items.filter((item) => (item.actionable_targets || []).length > 0).length,
        all_gaps: items.filter((item) => (item.summary?.missing || 0) + (item.summary?.unverified || 0) > 0).length,
        covered: items.filter((item) => item.covered || (item.subscription_ids || []).length > 0).length,
        unverified: items.filter((item) => (item.summary?.unverified || 0) > 0).length,
        owned: items.filter((item) => (item.summary?.expected || 0) > 0 && item.summary?.owned === item.summary?.expected).length,
        all: items.length
      };
    }
    function matchesStatus(item, status) {
      switch (status) {
        case "actionable":
          return (item.actionable_targets || []).length > 0;
        case "all_gaps":
          return (item.summary?.missing || 0) + (item.summary?.unverified || 0) > 0;
        case "covered":
          return Boolean(item.covered || (item.subscription_ids || []).length);
        case "unverified":
          return (item.summary?.unverified || 0) > 0;
        case "owned":
          return (item.summary?.expected || 0) > 0 && item.summary?.owned === item.summary?.expected;
        default:
          return true;
      }
    }
    const visibleBaseItems = MediaGaps__loadShare__vue__loadShare__.computed(
      () => catalogItems.value.filter((item) => !item.ignored && !item.historical)
    );
    const searchedTypeItems = MediaGaps__loadShare__vue__loadShare__.computed(
      () => visibleBaseItems.value.filter(matchesSearch).filter((item) => typeFilter.value === "all" || item.media_type === typeFilter.value)
    );
    const counts = MediaGaps__loadShare__vue__loadShare__.computed(() => statusCounts(searchedTypeItems.value));
    const filteredItems = MediaGaps__loadShare__vue__loadShare__.computed(
      () => searchedTypeItems.value.filter((item) => matchesStatus(item, statusFilter.value))
    );
    function completionOf(item) {
      const value = item.summary?.completion;
      return typeof value === "number" ? value : -1;
    }
    function missingCount(item) {
      return (item.summary?.missing || 0) + (item.summary?.unverified || 0);
    }
    function aggregate(item) {
      const seasons = item.seasons || [];
      const result = { ...item, seasons, isTvGroup: true };
      const sum = { expected: 0, owned: 0, missing: 0, unverified: 0, actionable: 0, covered: 0, future: 0, unknown_date: 0, completion: null };
      let completed = 0;
      let expected = 0;
      const targets = [];
      const subscriptionIds = /* @__PURE__ */ new Set();
      for (const season of seasons) {
        for (const key of Object.keys(sum)) {
          if (key === "completion") continue;
          sum[key] += season.summary?.[key] || 0;
        }
        if (season.summary?.completion != null) {
          completed += season.summary.completion * (season.summary.expected || 0);
          expected += season.summary.expected || 0;
        }
        targets.push(...season.actionable_targets || []);
        for (const id of season.subscription_ids || []) subscriptionIds.add(id);
      }
      sum.completion = expected ? completed / expected : null;
      result.summary = sum;
      result.actionable_targets = uniqueTargets(targets);
      result.subscription_ids = Array.from(subscriptionIds);
      result.missing_episodes = seasons.flatMap((season) => season.missing_episodes || []);
      result.unverified_episodes = seasons.flatMap((season) => season.unverified_episodes || []);
      result.covered = result.actionable_targets.length === 0 && seasons.some((season) => season.covered || (season.subscription_ids || []).length > 0);
      return result;
    }
    const displayItems = MediaGaps__loadShare__vue__loadShare__.computed(() => {
      const base = filteredItems.value;
      let result;
      if (!groupTvSeasons.value) {
        result = [...base];
      } else {
        const out = [];
        const tvGroups = /* @__PURE__ */ new Map();
        for (const item of base) {
          if (item.media_type !== "tv") {
            out.push(item);
            continue;
          }
          const key = `tvgroup:${item.media_source}:${item.media_id}`;
          const list = tvGroups.get(key) || [];
          list.push(item);
          tvGroups.set(key, list);
        }
        for (const seasons of tvGroups.values()) {
          if (seasons.length === 1) {
            out.push(seasons[0]);
            continue;
          }
          out.push(aggregate({ ...seasons[0], key: `tvgroup:${seasons[0].media_source}:${seasons[0].media_id}`, isTvGroup: true, seasons }));
        }
        result = out;
      }
      return result.sort((a, b) => {
        if (sortBy.value === "missing_desc") return missingCount(b) - missingCount(a);
        if (sortBy.value === "completion_asc") return completionOf(a) - completionOf(b);
        if (sortBy.value === "year_desc") return (Number(b.year) || 0) - (Number(a.year) || 0);
        return String(a.title || "").localeCompare(String(b.title || ""), "zh-CN");
      });
    });
    const selectedCards = MediaGaps__loadShare__vue__loadShare__.computed(() => displayItems.value.filter((item) => selectedKeys.value.includes(item.key)));
    const renderedItems = MediaGaps__loadShare__vue__loadShare__.computed(() => displayItems.value.slice(0, renderLimit.value));
    MediaGaps__loadShare__vue__loadShare__.watch([searchQuery, statusFilter, typeFilter, sortBy, groupTvSeasons, viewMode], () => {
      renderLimit.value = 120;
      lastSelectIndex.value = null;
    });
    function toggleSelected(key, value) {
      const has = selectedKeys.value.includes(key);
      const next = value === void 0 ? !has : value;
      if (next && !has) selectedKeys.value = [...selectedKeys.value, key];
      if (!next && has) selectedKeys.value = selectedKeys.value.filter((item) => item !== key);
    }
    function isSelected(item) {
      return selectedKeys.value.includes(item.key);
    }
    function toggleSelect(item, index, event) {
      const desired = !isSelected(item);
      if (event.shiftKey && lastSelectIndex.value !== null) {
        const start = Math.min(lastSelectIndex.value, index);
        const end = Math.max(lastSelectIndex.value, index);
        const next = new Set(selectedKeys.value);
        for (let i = start; i <= end; i += 1) {
          const key = displayItems.value[i]?.key;
          if (!key) continue;
          if (desired) next.add(key);
          else next.delete(key);
        }
        selectedKeys.value = Array.from(next);
      } else {
        toggleSelected(item.key, desired);
      }
      lastSelectIndex.value = index;
    }
    function selectAllCurrent() {
      selectedKeys.value = Array.from(/* @__PURE__ */ new Set([...selectedKeys.value, ...displayItems.value.map((item) => item.key)]));
    }
    function invertCurrent() {
      const keys = new Set(displayItems.value.map((item) => item.key));
      const next = new Set(selectedKeys.value.filter((key) => !keys.has(key)));
      for (const key of keys) if (!selectedKeys.value.includes(key)) next.add(key);
      selectedKeys.value = Array.from(next);
    }
    function clearSelection() {
      selectedKeys.value = [];
    }
    function posterUrl(value) {
      return typeof value === "string" && value.startsWith("/") ? `https://image.tmdb.org/t/p/w342${value}` : void 0;
    }
    function seasonLabel(item) {
      return item.season === null || item.season === void 0 ? "" : `第 ${item.season} 季`;
    }
    function episodeRanges(values) {
      const nums = Array.from(new Set((values || []).map(Number).filter((n) => Number.isFinite(n)))).sort((a, b) => a - b);
      if (!nums.length) return "";
      const parts = [];
      let start = nums[0];
      let previous = nums[0];
      const push = (a, b) => parts.push(a === b ? `E${String(a).padStart(2, "0")}` : `E${String(a).padStart(2, "0")}-E${String(b).padStart(2, "0")}`);
      for (const n of nums.slice(1)) {
        if (n === previous + 1) {
          previous = n;
          continue;
        }
        push(start, previous);
        start = n;
        previous = n;
      }
      push(start, previous);
      return parts.join(", ");
    }
    function missingText(item) {
      if (item.isTvGroup) {
        const parts = (item.seasons || []).map((season) => {
          const bits = [];
          if (season.summary?.missing) bits.push(`缺${season.summary.missing}`);
          if (season.summary?.unverified) bits.push(`待核实${season.summary.unverified}`);
          return `S${String(season.season ?? 0).padStart(2, "0")} ${bits.join("/")}`;
        });
        return `${item.seasons?.length || 0} 季有缺口：${parts.join(" · ")}`;
      }
      if (item.media_type === "tv") {
        const missing2 = item.missing_episodes || [];
        const unverified = item.unverified_episodes || [];
        if (!missing2.length && !unverified.length) return item.summary?.unverified ? "含未确认条目" : "本季已完整";
        const parts = [];
        if (missing2.length) parts.push(`缺 ${missing2.length} 集：${episodeRanges(missing2)}`);
        if (unverified.length) parts.push(`待核实 ${unverified.length} 集：${episodeRanges(unverified)}`);
        return parts.join(" · ");
      }
      const missing = (item.movies || []).filter((movie) => movie.inventory_state !== "owned" && !movie.ignored);
      if (!missing.length) return `已拥有 ${item.summary?.owned || 0} / 应有 ${item.summary?.expected || 0}`;
      const names = missing.slice(0, 3).map((movie) => `《${movie.title}》${movie.year ? `(${movie.year})` : ""}`);
      return `缺：${names.join("、")}${missing.length > 3 ? ` 等 ${missing.length} 部` : ""}`;
    }
    function seasonTags(item) {
      if (!item.isTvGroup) return [];
      return (item.seasons || []).map((season) => ({
        key: season.key,
        label: `S${String(season.season ?? 0).padStart(2, "0")}`,
        missing: season.summary?.missing || 0,
        unverified: season.summary?.unverified || 0
      }));
    }
    function targetFromItem(item, season) {
      return {
        key: item.key,
        media_source: item.media_source || "themoviedb",
        media_type: item.media_type || "movie",
        media_id: String(item.media_id),
        title: item.title || "",
        year: item.year ?? null,
        season: item.media_type === "tv" ? season ?? item.season ?? null : null
      };
    }
    function targetFromMovie(movie) {
      return {
        key: movie.key,
        media_source: movie.media_source || "themoviedb",
        media_type: "movie",
        media_id: String(movie.media_id),
        title: movie.title || "",
        year: movie.year ?? null,
        season: null
      };
    }
    function uniqueTargets(targets) {
      const seen = /* @__PURE__ */ new Set();
      const out = [];
      for (const target of targets || []) {
        if (!target?.media_id) continue;
        const key = `${target.media_source || "themoviedb"}:${target.media_type}:${target.media_id}:${target.season ?? ""}`;
        if (seen.has(key)) continue;
        seen.add(key);
        out.push(target);
      }
      return out;
    }
    function collectTargets(cards, upgrade = false) {
      const out = [];
      for (const card of cards) {
        if (card.isTvGroup) {
          for (const season of card.seasons || []) {
            if (!upgrade && (season.actionable_targets || []).length) out.push(...season.actionable_targets);
            else out.push(targetFromItem(season, season.season ?? null));
          }
          continue;
        }
        if (card.media_type === "tv") {
          if (!upgrade && (card.actionable_targets || []).length) out.push(...card.actionable_targets);
          else out.push(targetFromItem(card, card.season ?? null));
          continue;
        }
        if (!upgrade && (card.actionable_targets || []).length) {
          out.push(...card.actionable_targets);
        } else {
          const movies = card.movies || [];
          const selected = upgrade ? movies : movies.filter((movie) => movie.inventory_state !== "owned" && !movie.ignored);
          out.push(...selected.map(targetFromMovie));
        }
      }
      return uniqueTargets(out);
    }
    function ignoreItemsForCards(cards) {
      const items = [];
      for (const card of cards) {
        if (card.isTvGroup) {
          for (const season of card.seasons || []) items.push({ kind: "season", target: season.key, reason: "批量忽略" });
        } else if (card.media_type === "tv") {
          items.push({ kind: "season", target: card.key, reason: "忽略本季" });
        } else {
          items.push({ kind: "collection", target: card.key, reason: "忽略本合集" });
        }
      }
      return items;
    }
    async function quickSubscribeTargets(targets, intent = "fill_gap") {
      const unique = uniqueTargets(targets);
      if (!unique.length) {
        showToast("没有可订阅的目标", "info");
        return null;
      }
      const result = await request("post", "quick-subscribe", { intent, targets: unique });
      const created = result?.created || 0;
      const skipped = result?.skipped || 0;
      const failed = result?.failed || 0;
      const message = `补缺完成：创建 ${created}，已存在 ${skipped}${failed ? `，失败 ${failed}` : ""}`;
      showToast(message, failed ? "warning" : "success");
      await refreshCatalog(true);
      return result;
    }
    async function quickCard(card, intent = "fill_gap") {
      await guard(async () => {
        await quickSubscribeTargets(collectTargets([card], intent === "upgrade"), intent);
      });
    }
    async function batchQuick(intent) {
      const cards = selectedCards.value;
      if (!cards.length) return;
      await guard(async () => {
        const result = await quickSubscribeTargets(collectTargets(cards, intent === "upgrade"), intent);
        if (result) clearSelection();
      });
    }
    async function batchIgnore() {
      const cards = selectedCards.value;
      if (!cards.length) return;
      await guard(async () => {
        const result = await request("post", "ignore-rules/batch", { items: ignoreItemsForCards(cards) });
        showToast(`已忽略 ${result?.added || 0} 项`, "success");
        clearSelection();
        await refreshCatalog(true);
      });
    }
    async function ignoreCard(card) {
      await guard(async () => {
        const result = await request("post", "ignore-rules/batch", { items: ignoreItemsForCards([card]) });
        showToast(`已忽略 ${result?.added || 0} 项`, "success");
        await refreshCatalog(true);
      });
    }
    function firstSeason(card) {
      return card.isTvGroup ? card.seasons?.[0] || card : card;
    }
    function nativeMedia(card) {
      const item = firstSeason(card);
      return {
        media_source: "themoviedb",
        media_id: String(item.media_id),
        type: item.media_type === "movie" ? "电影" : "电视剧",
        title: item.title,
        year: item.year ?? void 0,
        season: item.media_type === "tv" && item.season !== null && item.season !== void 0 ? Number(item.season) : void 0,
        poster_path: item.poster ?? void 0
      };
    }
    function resourceMedia(card) {
      const item = firstSeason(card);
      return {
        media_source: "themoviedb",
        media_id: String(item.media_id),
        type: item.media_type === "movie" ? "电影" : "电视剧",
        title: item.title,
        year: item.year ?? void 0,
        season: item.media_type === "tv" && item.season !== null && item.season !== void 0 ? Number(item.season) : void 0
      };
    }
    async function openMpSearch(card) {
      const item = firstSeason(card);
      const media = resourceMedia(card);
      try {
        if (sdk?.resources?.search) {
          const result = await sdk.resources.search({ keyword: item.title, media });
          if (result?.success) return;
        }
        if (sdk?.navigation?.push) {
          const result = await sdk.navigation.push({
            path: "/resource",
            query: { keyword: item.title, type: media.type, media_source: "themoviedb", media_id: String(item.media_id), season: media.season }
          });
          if (result?.success) return;
        }
      } catch {
      }
      window.location.hash = "#/resource?keyword=" + encodeURIComponent(item.title);
    }
    async function openNativeSubscribe(card) {
      const media = nativeMedia(card);
      if (nativeSubscribeFn) {
        try {
          const result = await nativeSubscribeFn(media);
          if (result?.success) {
            showToast("已打开 MoviePilot 原生订阅", "success");
            return;
          }
        } catch {
        }
      }
      await guard(async () => {
        await quickSubscribeTargets(collectTargets([card]), "fill_gap");
      });
    }
    async function openMpDetail(card) {
      const item = firstSeason(card);
      if (sdk?.media?.detail) {
        try {
          const result = await sdk.media.detail({
            media_source: "themoviedb",
            media_id: String(item.media_id),
            type: item.media_type === "movie" ? "电影" : "电视剧",
            title: item.title,
            year: item.year ?? void 0,
            season: item.season ?? void 0
          });
          if (result?.success) return;
        } catch {
        }
      }
      window.open(`https://www.themoviedb.org/${item.media_type === "tv" ? "tv" : "movie"}/${item.media_id}`, "_blank");
    }
    async function manageSubscription(card, action = "edit") {
      const subscriptionId = (card.subscription_ids || [])[0];
      if (!subscriptionId) {
        showToast("没有找到对应订阅", "info");
        return;
      }
      if (!subscriptionManagerFn) {
        showToast("宿主未提供订阅管理能力", "warning");
        return;
      }
      try {
        const result = await subscriptionManagerFn({ action, subscriptionId: Number(subscriptionId), onChanged: () => refreshCatalog(true) });
        if (result?.success) showToast(action === "search" ? "已触发订阅搜索" : "已打开订阅管理", "success");
        else showToast(result?.message || "订阅操作未完成", "warning");
        await refreshCatalog(true);
      } catch (e) {
        showToast(errorText(e), "error");
      }
    }
    function showDetailDialog() {
      MediaGaps__loadShare__vue__loadShare__.nextTick(() => {
        if (detail.value && detailDialog.value && !detailDialog.value.open) detailDialog.value.showModal();
      });
    }
    async function openDetail(card, season) {
      if (card.isTvGroup && true) {
        detail.value = { kind: "tvgroup", card };
        detailRows.value = [];
        showDetailDialog();
        return;
      }
      const item = card;
      if (item.media_type === "tv") {
        await guard(async () => {
          const group = await request("get", `reports/groups/${encodeURIComponent(item.key)}`);
          detail.value = { kind: "tv", card: item, group };
          detailRows.value = group?.rows || [];
          showDetailDialog();
        }, true);
        return;
      }
      detail.value = { kind: "movie", card: item };
      detailMovieSelection.value = [];
      showDetailDialog();
    }
    function openSeasonDetail(season) {
      const card = detail.value?.card?.seasons?.find((item) => item.key === season.key) || season;
      openDetail(card);
    }
    function closeDetail() {
      detail.value = null;
      if (detailDialog.value?.open) detailDialog.value.close();
    }
    MediaGaps__loadShare__vue__loadShare__.watch(detail, async (value) => {
      await MediaGaps__loadShare__vue__loadShare__.nextTick();
      if (value && detailDialog.value && !detailDialog.value.open) detailDialog.value.showModal();
      if (!value && detailDialog.value?.open) detailDialog.value.close();
    });
    function toggleDetailMovie(key) {
      detailMovieSelection.value = detailMovieSelection.value.includes(key) ? detailMovieSelection.value.filter((item) => item !== key) : [...detailMovieSelection.value, key];
    }
    function detailMovieTargets(upgrade = false) {
      const card = detail.value?.card;
      const movies = card?.movies || [];
      const selected = movies.filter((movie) => detailMovieSelection.value.includes(movie.key));
      const filtered = upgrade ? selected : selected.filter((movie) => movie.inventory_state !== "owned" && !movie.ignored);
      return filtered.map(targetFromMovie);
    }
    async function detailBatchSubscribe(upgrade = false) {
      await guard(async () => {
        const targets = detailMovieTargets(upgrade);
        if (!targets.length) {
          showToast("没有可订阅目标", "info");
          return;
        }
        await quickSubscribeTargets(targets, upgrade ? "upgrade" : "fill_gap");
      });
    }
    async function loadVersions(row) {
      await guard(async () => {
        row.versions = await request("get", `units/${encodeURIComponent(row.key)}/versions`);
      }, true);
    }
    function taskPhase(task) {
      return task?.phase || task?.state || "";
    }
    async function loadScans() {
      const result = await request("get", "scans");
      scans.value = Array.isArray(result) ? result : [];
    }
    async function loadSettings() {
      const result = await request("get", "settings");
      settings.value = result;
      settingsDraft.value = { ...result?.config || {} };
      settingsRevision.value = result?.revision || "";
    }
    async function saveSettings() {
      await guard(async () => {
        const result = await request("put", "settings", { config: settingsDraft.value, expected_revision: settingsRevision.value });
        settingsDraft.value = { ...result?.config || {} };
        settingsRevision.value = result?.revision || "";
        showToast("设置已保存并重新加载", "success");
        await refreshCatalog(true);
      });
    }
    async function startScan(kind) {
      await guard(async () => {
        await request("post", "scans", { kind });
        showToast("扫描已排队", "success");
        await loadScans();
      });
    }
    async function scanControl(task, control) {
      await guard(async () => {
        await request("post", `scans/${task.id}/controls`, { control });
        showToast("任务操作已提交", "success");
        await loadScans();
      });
    }
    async function loadAdvanced() {
      await guard(async () => {
        const result = await request("get", "diagnostics/suspects");
        suspects.value = result;
        validation.value = await request("get", "reports/validation");
      }, true);
    }
    async function exportDiagnostics() {
      await guard(async () => {
        const data = await request("get", "diagnostics/bundle");
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = `mediagaps-diagnostics-${(/* @__PURE__ */ new Date()).toISOString().replace(/[:.]/g, "-")}.json`;
        a.click();
        URL.revokeObjectURL(a.href);
        showToast("诊断包已导出", "success");
      });
    }
    async function cleanup() {
      if (!confirm("只删除当前和上一份成功报告之外的旧报告代与可再生数据，保留用户规则、待办、订阅记录和活动任务。继续？")) return;
      await guard(async () => {
        cleanupInfo.value = await request("post", "cache/cleanup", { keep_generations: 2 });
        showToast("清理完成", "success");
        await refreshCatalog(true);
      });
    }
    function onAdvancedToggle(event) {
      if (event.target.open) loadAdvanced();
    }
    async function loadRules() {
      rules.value = await request("get", "ignore-rules") || [];
      ignoreSelection.value = [];
    }
    async function restoreRule(rule) {
      await guard(async () => {
        await request("delete", `ignore-rules/${encodeURIComponent(rule.id)}`);
        showToast("已恢复", "success");
        await loadRules();
        await refreshCatalog(true);
      });
    }
    function toggleRule(id) {
      ignoreSelection.value = ignoreSelection.value.includes(id) ? ignoreSelection.value.filter((item) => item !== id) : [...ignoreSelection.value, id];
    }
    async function batchRestore() {
      const selected = rules.value.filter((rule) => rule.active && ignoreSelection.value.includes(rule.id));
      if (!selected.length) return;
      await guard(async () => {
        await Promise.all(selected.map((rule) => request("delete", `ignore-rules/${encodeURIComponent(rule.id)}`)));
        showToast(`已恢复 ${selected.length} 条规则`, "success");
        await loadRules();
        await refreshCatalog(true);
      });
    }
    const ignoreKinds = ["all", "collection", "season", "unit", "title", "diagnostic"];
    const filteredRules = MediaGaps__loadShare__vue__loadShare__.computed(() => rules.value.filter((rule) => rule.active).filter((rule) => ignoreKind.value === "all" || rule.kind === ignoreKind.value).filter((rule) => {
      const q = ignoreSearch.value.trim().toLowerCase();
      return !q || String(rule.target || "").toLowerCase().includes(q) || String(rule.reason || "").toLowerCase().includes(q);
    }));
    function switchTab(next) {
      tab.value = next;
      if (next === "ignore") guard(loadRules, true);
      if (next === "settings") guard(async () => {
        await loadScans();
        await loadSettings();
      }, true);
    }
    function onUnmountedCleanup() {
      if (toastTimer) clearTimeout(toastTimer);
    }
    MediaGaps__loadShare__vue__loadShare__.onMounted(() => {
      guard(refreshCatalog);
    });
    MediaGaps__loadShare__vue__loadShare__.onUnmounted(onUnmountedCleanup);
    return (_ctx, _cache) => {
      return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("main", _hoisted_1, [
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("header", _hoisted_2, [
          _cache[65] || (_cache[65] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-eyebrow" }, "EMBY MEDIA GAPS"),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("h1", null, [
              MediaGaps__loadShare__vue__loadShare__.createTextVNode("MediaGaps "),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("small", null, "0.4.0")
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "从已有收藏中直接看到缺口，点一下补缺，或交给 MoviePilot 搜索与订阅。")
          ], -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_3, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              disabled: loading.value,
              onClick: _cache[0] || (_cache[0] = ($event) => refreshCatalog())
            }, "刷新报告", 8, _hoisted_4),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              disabled: loading.value,
              onClick: _cache[1] || (_cache[1] = ($event) => startScan("target_refresh"))
            }, "刷新缺口", 8, _hoisted_5)
          ])
        ]),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("nav", _hoisted_6, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": tab.value === "gaps" }),
            onClick: _cache[2] || (_cache[2] = ($event) => switchTab("gaps"))
          }, "媒体缺口", 2),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": tab.value === "ignore" }),
            onClick: _cache[3] || (_cache[3] = ($event) => switchTab("ignore"))
          }, "已忽略", 2),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": tab.value === "settings" }),
            onClick: _cache[4] || (_cache[4] = ($event) => switchTab("settings"))
          }, "扫描与设置", 2)
        ]),
        error.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_7, MediaGaps__loadShare__vue__loadShare__.toDisplayString(error.value), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        toast.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", {
          key: 1,
          class: MediaGaps__loadShare__vue__loadShare__.normalizeClass(["mg-toast", "mg-toast-" + toast.value.type])
        }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(toast.value.message), 3)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "gaps" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_8, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_9, [
            (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList([["expected", "应有"], ["owned", "已拥有"], ["missing", "缺失"], ["actionable", "待补缺"], ["unverified", "待核实"], ["covered", "已订阅"]], (item) => {
              return MediaGaps__loadShare__vue__loadShare__.createElementVNode("article", {
                key: item[0]
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(item[1]), 1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("strong", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(summary.value[item[0]] ?? "—"), 1)
              ]);
            }), 64))
          ]),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_10, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_11, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_12, [
                _cache[66] || (_cache[66] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-search-icon" }, "⌕", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[5] || (_cache[5] = ($event) => searchQuery.value = $event),
                  type: "search",
                  placeholder: "搜索片名、TMDB ID、年份或子电影…",
                  "aria-label": "搜索缺口"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelText, searchQuery.value]
                ]),
                searchQuery.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 0,
                  class: "mg-clear",
                  "aria-label": "清空搜索",
                  onClick: _cache[6] || (_cache[6] = ($event) => searchQuery.value = "")
                }, "×")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
              ]),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
                "onUpdate:modelValue": _cache[7] || (_cache[7] = ($event) => typeFilter.value = $event),
                "aria-label": "媒体类型"
              }, [..._cache[67] || (_cache[67] = [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "all" }, "全部类型", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "movie" }, "电影合集", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "tv" }, "电视剧", -1)
              ])], 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelSelect, typeFilter.value]
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", _hoisted_13, [
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[8] || (_cache[8] = ($event) => groupTvSeasons.value = $event),
                  type: "checkbox"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, groupTvSeasons.value]
                ]),
                _cache[68] || (_cache[68] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 同剧多季合并", -1))
              ]),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
                "onUpdate:modelValue": _cache[9] || (_cache[9] = ($event) => sortBy.value = $event),
                "aria-label": "排序"
              }, [..._cache[69] || (_cache[69] = [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "missing_desc" }, "缺失最多", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "completion_asc" }, "完整率最低", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "year_desc" }, "年份最新", -1),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", { value: "title_asc" }, "标题排序", -1)
              ])], 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelSelect, sortBy.value]
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_14, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": viewMode.value === "grid" }),
                  onClick: _cache[10] || (_cache[10] = ($event) => viewMode.value = "grid")
                }, "▦ 海报", 2),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": viewMode.value === "list" }),
                  onClick: _cache[11] || (_cache[11] = ($event) => viewMode.value = "list")
                }, "☷ 列表", 2)
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_15, [
              (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(statusOrder, (status) => {
                return MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  key: status,
                  class: MediaGaps__loadShare__vue__loadShare__.normalizeClass({ "is-active": statusFilter.value === status }),
                  onClick: ($event) => statusFilter.value = status
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(statusLabels[status]) + " ", 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(counts.value[status] || 0), 1)
                ], 10, _hoisted_16);
              }), 64))
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_17, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, "显示 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(displayItems.value.length) + " 项", 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[12] || (_cache[12] = ($event) => selectAllCurrent())
              }, "全选当前结果 (" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(displayItems.value.length) + ")", 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[13] || (_cache[13] = ($event) => invertCurrent())
              }, "反选"),
              selectedKeys.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                key: 0,
                onClick: _cache[14] || (_cache[14] = ($event) => clearSelection())
              }, "清空选择")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
              _cache[70] || (_cache[70] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-spacer" }, null, -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("small", null, "报告 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(catalog.value?.report?.observed_at ? new Date(catalog.value.report.observed_at).toLocaleString() : "尚未生成"), 1)
            ])
          ]),
          loading.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_18, "正在读取缺口目录…")) : !catalogItems.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_19, "还没有可用报告。到「扫描与设置」开始一次扫描。")) : !displayItems.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_20, "当前筛选没有结果。可以切换状态胶囊或清空搜索。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", {
            key: 3,
            class: MediaGaps__loadShare__vue__loadShare__.normalizeClass(viewMode.value === "grid" ? "mg-grid" : "mg-list")
          }, [
            (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(renderedItems.value, (card, index) => {
              return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                key: card.key,
                class: MediaGaps__loadShare__vue__loadShare__.normalizeClass(["mg-card", { "is-selected": isSelected(card) }])
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", {
                  class: "mg-check",
                  onClick: _cache[15] || (_cache[15] = MediaGaps__loadShare__vue__loadShare__.withModifiers(() => {
                  }, ["stop"]))
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                    type: "checkbox",
                    checked: isSelected(card),
                    "aria-label": `选择 ${card.title}`,
                    onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => toggleSelect(card, index, $event), ["stop"])
                  }, null, 8, _hoisted_21)
                ]),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", {
                  class: "mg-card-body",
                  role: "button",
                  tabindex: "0",
                  onClick: ($event) => openDetail(card),
                  onKeydown: MediaGaps__loadShare__vue__loadShare__.withKeys(($event) => openDetail(card), ["enter"])
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", {
                    class: MediaGaps__loadShare__vue__loadShare__.normalizeClass(["mg-poster", { "mg-poster-empty": !posterUrl(card.poster) }])
                  }, [
                    posterUrl(card.poster) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("img", {
                      key: 0,
                      src: posterUrl(card.poster),
                      alt: "",
                      loading: "lazy",
                      onError: _cache[16] || (_cache[16] = ($event) => $event.target.style.display = "none")
                    }, null, 40, _hoisted_23)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.media_type === "movie" ? "系列" : "剧集"), 1)
                  ], 2),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_24, [
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_25, [
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.title || card.key), 1),
                      card.media_type === "tv" && card.season !== null && !card.isTvGroup ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_26, MediaGaps__loadShare__vue__loadShare__.toDisplayString(seasonLabel(card)), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      card.covered || (card.subscription_ids || []).length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_27, "已订阅")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      card.summary?.unverified ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_28, "含待核实")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                    ]),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", _hoisted_29, [
                      card.year ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_30, MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.year), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, "拥有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.summary?.owned || 0) + " / 应有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.summary?.expected || 0), 1),
                      card.summary?.missing ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_31, "缺 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(card.summary.missing), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                    ]),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", _hoisted_32, MediaGaps__loadShare__vue__loadShare__.toDisplayString(missingText(card)), 1),
                    card.isTvGroup ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_33, [
                      (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(seasonTags(card), (season) => {
                        return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                          key: season.key,
                          class: "mg-season-tag",
                          onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openSeasonDetail(card.seasons.find((item) => item.key === season.key) || card), ["stop"])
                        }, [
                          MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.label) + " ", 1),
                          season.missing ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_35, "缺" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.missing), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                          season.unverified ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_36, "待" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.unverified), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                        ], 8, _hoisted_34);
                      }), 128))
                    ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_37, [
                      (card.actionable_targets || []).length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                        key: 0,
                        class: "mg-primary mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => quickCard(card), ["stop"])
                      }, "一键补缺", 8, _hoisted_38)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openNativeSubscribe(card), ["stop"])
                      }, "MP 订阅", 8, _hoisted_39),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openMpSearch(card), ["stop"])
                      }, "MP 搜索", 8, _hoisted_40),
                      (card.subscription_ids || []).length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                        key: 1,
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => manageSubscription(card, "edit"), ["stop"])
                      }, "管理订阅", 8, _hoisted_41)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      (card.subscription_ids || []).length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                        key: 2,
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => manageSubscription(card, "search"), ["stop"])
                      }, "立即搜索", 8, _hoisted_42)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openDetail(card), ["stop"])
                      }, "详情", 8, _hoisted_43),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small mg-muted",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => ignoreCard(card), ["stop"])
                      }, "忽略", 8, _hoisted_44)
                    ])
                  ])
                ], 40, _hoisted_22)
              ], 2);
            }), 128))
          ], 2)),
          displayItems.value.length > renderedItems.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_45, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              onClick: _cache[17] || (_cache[17] = ($event) => renderLimit.value += 120)
            }, "加载更多（剩余 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(displayItems.value.length - renderedItems.value.length) + "）", 1)
          ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "ignore" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_46, [
          _cache[73] || (_cache[73] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", { class: "mg-section-heading" }, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "已忽略"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "忽略只隐藏处理提示，不改变库存和缺口事实。恢复后可重新出现在缺口列表。")
            ])
          ], -1)),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_47, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_48, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_49, [
                _cache[71] || (_cache[71] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-search-icon" }, "⌕", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[18] || (_cache[18] = ($event) => ignoreSearch.value = $event),
                  type: "search",
                  placeholder: "搜索忽略目标…",
                  "aria-label": "搜索忽略规则"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelText, ignoreSearch.value]
                ]),
                ignoreSearch.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                  key: 0,
                  class: "mg-clear",
                  onClick: _cache[19] || (_cache[19] = ($event) => ignoreSearch.value = "")
                }, "×")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
              ]),
              MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("select", {
                "onUpdate:modelValue": _cache[20] || (_cache[20] = ($event) => ignoreKind.value = $event),
                "aria-label": "忽略类型"
              }, [
                (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(ignoreKinds, (kind) => {
                  return MediaGaps__loadShare__vue__loadShare__.createElementVNode("option", {
                    key: kind,
                    value: kind
                  }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(kind === "all" ? "全部类型" : kind), 9, _hoisted_50);
                }), 64))
              ], 512), [
                [MediaGaps__loadShare__vue__loadShare__.vModelSelect, ignoreKind.value]
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[21] || (_cache[21] = ($event) => ignoreSelection.value = filteredRules.value.map((rule) => rule.id))
              }, "全选"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                disabled: !ignoreSelection.value.length,
                onClick: _cache[22] || (_cache[22] = ($event) => batchRestore())
              }, "批量恢复", 8, _hoisted_51)
            ])
          ]),
          !filteredRules.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_52, "还没有匹配的忽略规则。")) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_53, [
            (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(filteredRules.value, (rule) => {
              return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                key: rule.id,
                class: "mg-rule"
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", _hoisted_54, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                    type: "checkbox",
                    checked: ignoreSelection.value.includes(rule.id),
                    onChange: ($event) => toggleRule(rule.id)
                  }, null, 40, _hoisted_55)
                ]),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_56, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(rule.kind), 1),
                  _cache[72] || (_cache[72] = MediaGaps__loadShare__vue__loadShare__.createTextVNode()),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(rule.target), 1),
                  rule.reason ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("small", _hoisted_57, MediaGaps__loadShare__vue__loadShare__.toDisplayString(rule.reason), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ]),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: "mg-small",
                  onClick: ($event) => restoreRule(rule)
                }, "恢复", 8, _hoisted_58)
              ]);
            }), 128))
          ]))
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        tab.value === "settings" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("section", _hoisted_59, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_60, [
            _cache[74] || (_cache[74] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, "扫描与设置"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, "扫描只读读取库存；订阅和 MP 搜索操作只在明确点击后执行。")
            ], -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
              onClick: _cache[23] || (_cache[23] = ($event) => {
                guard(async () => {
                  await loadScans();
                  await loadSettings();
                });
              })
            }, "刷新")
          ]),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_61, [
            _cache[75] || (_cache[75] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "扫描任务", -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_62, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[24] || (_cache[24] = ($event) => startScan("target_refresh"))
              }, "刷新缺口报告"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[25] || (_cache[25] = ($event) => startScan("reconcile"))
              }, "全库复查"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[26] || (_cache[26] = ($event) => startScan("poll"))
              }, "立即轮询")
            ]),
            !scans.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_63, "没有扫描记录。")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
            (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(scans.value, (task) => {
              return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                key: task.id,
                class: "mg-task"
              }, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", null, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.state), 1),
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(taskPhase(task)) + " ", 1),
                  task.kind === "target_refresh" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_64, "· " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.pass_number ? "第" + task.pass_number + "遍" : ""), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.kind) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(task.updated_at || task.created_at), 1)
                ]),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_65, [
                  ["QUEUED", "RUNNING"].includes(task.state) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                    key: 0,
                    onClick: ($event) => scanControl(task, "pause")
                  }, "暂停", 8, _hoisted_66)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  task.state === "PAUSED" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                    key: 1,
                    onClick: ($event) => scanControl(task, "resume")
                  }, "继续", 8, _hoisted_67)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                  ["QUEUED", "RUNNING", "PAUSED"].includes(task.state) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                    key: 2,
                    onClick: ($event) => scanControl(task, "cancel")
                  }, "取消", 8, _hoisted_68)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                ])
              ]);
            }), 128))
          ]),
          settingsDraft.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_69, [
            _cache[96] || (_cache[96] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "插件设置", -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_70, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[27] || (_cache[27] = ($event) => settingsDraft.value.enabled = $event),
                  type: "checkbox"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.enabled]
                ]),
                _cache[76] || (_cache[76] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 启用插件", -1))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[28] || (_cache[28] = ($event) => settingsDraft.value.subscription_enabled = $event),
                  type: "checkbox"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.subscription_enabled]
                ]),
                _cache[77] || (_cache[77] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 允许在页面确认后创建订阅", -1))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[29] || (_cache[29] = ($event) => settingsDraft.value.include_specials = $event),
                  type: "checkbox"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.include_specials]
                ]),
                _cache[78] || (_cache[78] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 包含特别篇 Season 0", -1))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[30] || (_cache[30] = ($event) => settingsDraft.value.poll_incremental = $event),
                  type: "checkbox"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelCheckbox, settingsDraft.value.poll_incremental]
                ]),
                _cache[79] || (_cache[79] = MediaGaps__loadShare__vue__loadShare__.createTextVNode(" 启用增量轮询", -1))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[80] || (_cache[80] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("时区 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[31] || (_cache[31] = ($event) => settingsDraft.value.timezone = $event)
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelText, settingsDraft.value.timezone]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[81] || (_cache[81] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("电影缓冲天数 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[32] || (_cache[32] = ($event) => settingsDraft.value.movie_buffer_days = $event),
                  type: "number",
                  min: "0",
                  max: "30"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.movie_buffer_days,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[82] || (_cache[82] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("剧集缓冲天数 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[33] || (_cache[33] = ($event) => settingsDraft.value.tv_buffer_days = $event),
                  type: "number",
                  min: "0",
                  max: "30"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.tv_buffer_days,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[83] || (_cache[83] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("Emby 页大小 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[34] || (_cache[34] = ($event) => settingsDraft.value.emby_page_size = $event),
                  type: "number",
                  min: "100",
                  max: "500"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.emby_page_size,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[84] || (_cache[84] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("Emby RPM ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[35] || (_cache[35] = ($event) => settingsDraft.value.emby_rpm = $event),
                  type: "number",
                  min: "1",
                  max: "60"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.emby_rpm,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[85] || (_cache[85] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("TMDB RPM ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[36] || (_cache[36] = ($event) => settingsDraft.value.tmdb_rpm = $event),
                  type: "number",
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
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[86] || (_cache[86] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("轮询间隔分钟 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[37] || (_cache[37] = ($event) => settingsDraft.value.poll_minutes = $event),
                  type: "number",
                  min: "5",
                  max: "1440"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.poll_minutes,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[87] || (_cache[87] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("轮询重叠分钟 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[38] || (_cache[38] = ($event) => settingsDraft.value.poll_overlap_minutes = $event),
                  type: "number",
                  min: "0",
                  max: "120"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.poll_overlap_minutes,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[88] || (_cache[88] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("对账周期天数 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[39] || (_cache[39] = ($event) => settingsDraft.value.reconcile_cycle_days = $event),
                  type: "number",
                  min: "1",
                  max: "30"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.reconcile_cycle_days,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[89] || (_cache[89] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("静默时段 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[40] || (_cache[40] = ($event) => settingsDraft.value.quiet_hours = $event),
                  placeholder: "23:00-07:00"
                }, null, 512), [
                  [MediaGaps__loadShare__vue__loadShare__.vModelText, settingsDraft.value.quiet_hours]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[90] || (_cache[90] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("证据时效分钟 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[41] || (_cache[41] = ($event) => settingsDraft.value.recheck_evidence_minutes = $event),
                  type: "number",
                  min: "5",
                  max: "4320"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.recheck_evidence_minutes,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[91] || (_cache[91] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("缓存上限 MiB ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[42] || (_cache[42] = ($event) => settingsDraft.value.cache_size_mib = $event),
                  type: "number",
                  min: "16",
                  max: "1024"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.cache_size_mib,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[92] || (_cache[92] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("保留报告代 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[43] || (_cache[43] = ($event) => settingsDraft.value.keep_generations = $event),
                  type: "number",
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
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[93] || (_cache[93] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("计划 TTL 秒 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[44] || (_cache[44] = ($event) => settingsDraft.value.plan_ttl_seconds = $event),
                  type: "number",
                  min: "30",
                  max: "3600"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.plan_ttl_seconds,
                    void 0,
                    { number: true }
                  ]
                ])
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", null, [
                _cache[94] || (_cache[94] = MediaGaps__loadShare__vue__loadShare__.createTextVNode("幂等保留天数 ", -1)),
                MediaGaps__loadShare__vue__loadShare__.withDirectives(MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                  "onUpdate:modelValue": _cache[45] || (_cache[45] = ($event) => settingsDraft.value.idempotency_keep_days = $event),
                  type: "number",
                  min: "1",
                  max: "90"
                }, null, 512), [
                  [
                    MediaGaps__loadShare__vue__loadShare__.vModelText,
                    settingsDraft.value.idempotency_keep_days,
                    void 0,
                    { number: true }
                  ]
                ])
              ])
            ]),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_71, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                class: "mg-primary",
                disabled: loading.value,
                onClick: _cache[46] || (_cache[46] = ($event) => saveSettings())
              }, "保存并重新加载", 8, _hoisted_72),
              _cache[95] || (_cache[95] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", { class: "mg-spacer" }, null, -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("small", null, "当前修订 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(settingsRevision.value), 1)
            ])
          ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("details", {
            class: "mg-panel mg-advanced",
            onToggle: onAdvancedToggle
          }, [
            _cache[99] || (_cache[99] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("summary", null, "高级诊断与报告核验", -1)),
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_73, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[47] || (_cache[47] = ($event) => exportDiagnostics())
              }, "导出诊断包"),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                disabled: loading.value,
                onClick: _cache[48] || (_cache[48] = ($event) => cleanup())
              }, "清理旧报告代", 8, _hoisted_74),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                onClick: _cache[49] || (_cache[49] = ($event) => guard(loadAdvanced))
              }, "加载疑点与核验")
            ]),
            cleanupInfo.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_75, "已删除 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(cleanupInfo.value.deleted_records || 0) + " 条可再生记录，涉及 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString((cleanupInfo.value.deleted_generations || []).length) + " 个旧代。", 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
            validation.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
              _cache[97] || (_cache[97] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "报告核验", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.library_count) + " 个库 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.inventory_items) + " 条 Item · 元数据" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.metadata_complete ? "完整" : "含待核实") + " · 计数校验" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.count_invariant ? "通过" : "失败"), 1),
              validation.value.negative_evidence ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", _hoisted_76, "全局两遍复查证据：" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(validation.value.negative_evidence.completed_at), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
            ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
            suspects.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 2 }, [
              _cache[98] || (_cache[98] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("h3", null, "疑点清单", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.diagnostics_total) + " 条诊断 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary?.identity_roots || 0) + " 个身份根 · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(suspects.value.summary?.numbering_roots || 0) + " 个编号根", 1),
              (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(suspects.value.groups || [], (group) => {
                return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                  key: group.id,
                  class: "mg-task"
                }, [
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(group.title || group.root_item_id), 1),
                  MediaGaps__loadShare__vue__loadShare__.createTextVNode(" · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(group.label), 1),
                  MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(group.reason), 1)
                ]);
              }), 128))
            ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
            _cache[100] || (_cache[100] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", { class: "mg-muted" }, "诊断信息只用于排查，不影响缺口列表和日常操作。", -1))
          ], 32)
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        selectedCards.value.length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("div", _hoisted_77, [
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, "已选 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(selectedCards.value.length) + " 个项目（包含 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(collectTargets(selectedCards.value).length) + " 个待订阅目标）", 1),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            class: "mg-primary",
            disabled: loading.value || !collectTargets(selectedCards.value).length,
            onClick: _cache[50] || (_cache[50] = ($event) => batchQuick("fill_gap"))
          }, "一键批量补缺 (" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(collectTargets(selectedCards.value).length) + ")", 9, _hoisted_78),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            disabled: loading.value,
            onClick: _cache[51] || (_cache[51] = ($event) => batchQuick("upgrade"))
          }, "一键批量洗版", 8, _hoisted_79),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            disabled: loading.value,
            onClick: _cache[52] || (_cache[52] = ($event) => batchIgnore())
          }, "批量忽略", 8, _hoisted_80),
          MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
            onClick: _cache[53] || (_cache[53] = ($event) => clearSelection())
          }, "取消选择")
        ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
        MediaGaps__loadShare__vue__loadShare__.createElementVNode("dialog", {
          ref_key: "detailDialog",
          ref: detailDialog,
          class: "mg-dialog",
          onCancel: MediaGaps__loadShare__vue__loadShare__.withModifiers(closeDetail, ["prevent"]),
          "aria-label": "媒体缺口详情"
        }, [
          detail.value ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 0 }, [
            MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_81, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("h2", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(detail.value.card.title || detail.value.card.key), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", { onClick: closeDetail }, "关闭")
            ]),
            detail.value.kind === "movie" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 0 }, [
              _cache[101] || (_cache[101] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", { class: "mg-muted" }, "选择电影后可以直接订阅，或交给 MoviePilot 原生搜索/详情。", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_82, [
                (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(detail.value.card.movies || [], (movie) => {
                  return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                    key: movie.key,
                    class: "mg-detail-movie"
                  }, [
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("label", _hoisted_83, [
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("input", {
                        type: "checkbox",
                        checked: detailMovieSelection.value.includes(movie.key),
                        onChange: ($event) => toggleDetailMovie(movie.key)
                      }, null, 40, _hoisted_84)
                    ]),
                    posterUrl(movie.poster) ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("img", {
                      key: 0,
                      src: posterUrl(movie.poster),
                      alt: "",
                      loading: "lazy"
                    }, null, 8, _hoisted_85)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_86, [
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(movie.title), 1),
                      movie.year ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_87, " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(movie.year), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", null, [
                        MediaGaps__loadShare__vue__loadShare__.createTextVNode(MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[movie.inventory_state] || movie.inventory_state), 1),
                        movie.covered || (movie.subscription_ids || []).length ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_88, " · 已订阅")) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                      ])
                    ]),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_89, [
                      movie.inventory_state !== "owned" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                        key: 0,
                        class: "mg-small mg-primary",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => guard(async () => {
                          await quickSubscribeTargets([targetFromMovie(movie)], "fill_gap");
                        }), ["stop"])
                      }, "一键订阅", 8, _hoisted_90)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openNativeSubscribe({ ...detail.value.card, ...movie, movies: [] }), ["stop"])
                      }, "MP 订阅", 8, _hoisted_91),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openMpSearch({ ...detail.value.card, ...movie, movies: [] }), ["stop"])
                      }, "MP 搜索", 8, _hoisted_92),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => openMpDetail({ ...detail.value.card, ...movie, movies: [] }), ["stop"])
                      }, "MP 详情", 8, _hoisted_93),
                      MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                        class: "mg-small mg-muted",
                        onClick: MediaGaps__loadShare__vue__loadShare__.withModifiers(($event) => {
                          guard(async () => {
                            await request("post", "ignore-rules/batch", { items: [{ kind: "unit", target: movie.key, reason: "详情忽略" }] });
                            await refreshCatalog(true);
                          });
                        }, ["stop"])
                      }, "忽略", 8, _hoisted_94)
                    ])
                  ]);
                }), 128))
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_95, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[54] || (_cache[54] = ($event) => detailMovieSelection.value = (detail.value.card.movies || []).map((movie) => movie.key))
                }, "全选电影"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: "mg-primary",
                  disabled: loading.value || !detailMovieSelection.value.length,
                  onClick: _cache[55] || (_cache[55] = ($event) => detailBatchSubscribe(false))
                }, "批量补缺选中项", 8, _hoisted_96),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  disabled: loading.value || !detailMovieSelection.value.length,
                  onClick: _cache[56] || (_cache[56] = ($event) => detailBatchSubscribe(true))
                }, "批量洗版选中项", 8, _hoisted_97)
              ])
            ], 64)) : detail.value.kind === "tvgroup" ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 1 }, [
              _cache[102] || (_cache[102] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", { class: "mg-muted" }, "同一部剧的多个季，点季标签或下方按钮单独处理；一键补缺会提交所有待补季。", -1)),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_98, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: "mg-primary",
                  disabled: loading.value,
                  onClick: _cache[57] || (_cache[57] = ($event) => quickCard(detail.value.card))
                }, "一键补缺本剧所有待补季", 8, _hoisted_99),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[58] || (_cache[58] = ($event) => openNativeSubscribe(detail.value.card))
                }, "MP 订阅"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[59] || (_cache[59] = ($event) => openMpSearch(detail.value.card))
                }, "MP 搜索")
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_100, [
                (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(detail.value.card.seasons || [], (season) => {
                  return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("button", {
                    key: season.key,
                    class: "mg-season-row",
                    onClick: ($event) => openSeasonDetail(season)
                  }, [
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("b", null, "第 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.season) + " 季", 1),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(missingText(season)), 1),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", null, MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.summary?.owned || 0) + " / " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(season.summary?.expected || 0), 1)
                  ], 8, _hoisted_101);
                }), 128))
              ])
            ], 64)) : (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, { key: 2 }, [
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("p", _hoisted_102, MediaGaps__loadShare__vue__loadShare__.toDisplayString(seasonLabel(detail.value.card)) + " · 拥有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(detail.value.card.summary?.owned || 0) + " / 应有 " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(detail.value.card.summary?.expected || 0) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(missingText(detail.value.card)), 1),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_103, [
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  class: "mg-primary",
                  disabled: loading.value,
                  onClick: _cache[60] || (_cache[60] = ($event) => quickCard(detail.value.card))
                }, "一键订阅本季", 8, _hoisted_104),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  disabled: loading.value,
                  onClick: _cache[61] || (_cache[61] = ($event) => quickCard(detail.value.card, "upgrade"))
                }, "本季洗版", 8, _hoisted_105),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[62] || (_cache[62] = ($event) => openNativeSubscribe(detail.value.card))
                }, "MP 订阅"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[63] || (_cache[63] = ($event) => openMpSearch(detail.value.card))
                }, "MP 搜索本季"),
                MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                  onClick: _cache[64] || (_cache[64] = ($event) => openMpDetail(detail.value.card))
                }, "MP 详情")
              ]),
              MediaGaps__loadShare__vue__loadShare__.createElementVNode("div", _hoisted_106, [
                (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(detailRows.value, (row) => {
                  return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("article", {
                    key: row.key,
                    class: "mg-episode"
                  }, [
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", _hoisted_107, MediaGaps__loadShare__vue__loadShare__.toDisplayString(row.episode != null ? `E${String(row.episode).padStart(2, "0")}` : "季"), 1),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", _hoisted_108, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[row.inventory_state] || row.inventory_state), 1),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("span", _hoisted_109, MediaGaps__loadShare__vue__loadShare__.toDisplayString(labels[row.eligibility] || row.eligibility), 1),
                    row.date ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("span", _hoisted_110, MediaGaps__loadShare__vue__loadShare__.toDisplayString(row.date), 1)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true),
                    MediaGaps__loadShare__vue__loadShare__.createElementVNode("button", {
                      class: "mg-small",
                      onClick: ($event) => loadVersions(row)
                    }, "版本", 8, _hoisted_111),
                    row.versions ? (MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("details", _hoisted_112, [
                      _cache[103] || (_cache[103] = MediaGaps__loadShare__vue__loadShare__.createElementVNode("summary", null, "Emby 版本", -1)),
                      (MediaGaps__loadShare__vue__loadShare__.openBlock(true), MediaGaps__loadShare__vue__loadShare__.createElementBlock(MediaGaps__loadShare__vue__loadShare__.Fragment, null, MediaGaps__loadShare__vue__loadShare__.renderList(row.versions.versions || [], (version, index) => {
                        return MediaGaps__loadShare__vue__loadShare__.openBlock(), MediaGaps__loadShare__vue__loadShare__.createElementBlock("p", { key: index }, MediaGaps__loadShare__vue__loadShare__.toDisplayString(version.Name || version.Id) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(version.Width) + "x" + MediaGaps__loadShare__vue__loadShare__.toDisplayString(version.Height) + " · " + MediaGaps__loadShare__vue__loadShare__.toDisplayString(version.VideoCodec), 1);
                      }), 128))
                    ])) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
                  ]);
                }), 128))
              ])
            ], 64))
          ], 64)) : MediaGaps__loadShare__vue__loadShare__.createCommentVNode("", true)
        ], 544)
      ]);
    };
  }
});

const AppPage = /* @__PURE__ */ _export_sfc(_sfc_main, [["__scopeId", "data-v-d940e7b8"]]);

export { AppPage as default };
