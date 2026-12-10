/* 观测台 · 历史对照：五张对照图。
   检查清单、时间轴、判断题都已由服务端渲染；本脚本只画图，加载失败时页面其余部分仍完整可读。
   约定沿用观测台：颜色跟随实体（当下 = 色槽 1，历史类比 = 灰），不同单位不共轴，数据文件中的文字进入 tooltip 前转义。 */
(function () {
  "use strict";
  const root = document.querySelector(".rev-history");
  const configNode = document.getElementById("revolution-history-config");
  if (!root || !configNode || !window.echarts) return;
  let config;
  try { config = JSON.parse(configNode.textContent); } catch (_) { return; }
  const L = config.labels || {};
  const locale = config.lang === "en" ? "en-US" : "zh-CN";
  const ESC = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC[c]);
  const fmt = (v, d) => (v == null || !isFinite(v) ? "—" : Number(v).toLocaleString(locale, { maximumFractionDigits: d, minimumFractionDigits: d }));
  const charts = {};
  let data = null;

  function colors() {
    const css = getComputedStyle(root);
    const get = (name) => css.getPropertyValue(name).trim();
    return { now: get("--rev-1"), alt: get("--rev-2"), good: get("--rev-3"), ink: get("--rev-ink"), muted: get("--rev-muted"),
      line: get("--rev-line"), surface: get("--rev-surface"), soft: get("--soft"), font: getComputedStyle(document.body).fontFamily };
  }
  let C = colors();

  async function load() {
    const manifest = await fetch(config.base + "manifest.json?t=" + Date.now()).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
    const info = manifest.files && manifest.files.history;
    if (!info) throw new Error("history missing");
    return fetch(config.base + info.path + "?v=" + info.sha).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); });
  }

  // ---------- 公共选项 ----------
  const axisBase = () => ({ axisLine: { lineStyle: { color: C.line } }, axisTick: { show: false }, axisLabel: { color: C.muted, fontSize: 11, hideOverlap: true }, splitLine: { show: false } });
  const valueAxis = (extra) => Object.assign({ type: "value", scale: true, axisLabel: { color: C.muted, fontSize: 11 }, axisLine: { show: false }, axisTick: { show: false },
    splitLine: { lineStyle: { color: C.line } } }, extra || {});
  const base = (extra) => Object.assign({ animationDuration: 300, aria: { enabled: true }, textStyle: { fontFamily: C.font },
    legend: { top: 0, left: 0, icon: "roundRect", itemWidth: 14, itemHeight: 3, textStyle: { color: C.muted, fontSize: 12 } },
    grid: { left: 44, right: 56, top: 44, bottom: 32 } }, extra);
  const tooltip = (formatter) => ({ trigger: "axis", confine: true, backgroundColor: C.surface, borderColor: C.line, textStyle: { color: C.ink, fontSize: 12 },
    axisPointer: { type: "line", lineStyle: { color: C.muted, width: 1 } }, formatter });
  const row = (color, name, value) => `<div style="display:flex;align-items:center;gap:8px"><i style="display:inline-block;width:12px;height:2px;background:${color}"></i>` +
    `<strong style="font-family:var(--font-mono)">${esc(value)}</strong><span style="color:${C.muted}">${esc(name)}</span></div>`;
  const line = (name, values, color, extra) => Object.assign({ name, type: "line", data: values, showSymbol: false, lineStyle: { width: 2, color }, itemStyle: { color },
    emphasis: { focus: "series" } }, extra || {});
  const endLabel = (text, color) => ({ show: true, formatter: text, color, fontSize: 11, fontWeight: 600 });
  const refLine = (y, label, color) => ({ symbol: "none", silent: true, animation: false,
    data: [{ yAxis: y, lineStyle: { color: color || C.muted, type: "dashed", width: 1 }, label: { formatter: label, color: color || C.muted, fontSize: 10, position: "insideEndTop" } }] });
  const band = (from, to, label, color) => ({ silent: true, itemStyle: { color: color || C.soft, opacity: 0.8 },
    label: { show: !!label, position: "insideTop", color: C.muted, fontSize: 10 }, data: [[{ xAxis: from, name: label || "" }, { xAxis: to }]] });
  const pairs = (rows) => (rows || []).map((r) => [r[0], r[1]]);

  // ---------- A 泡沫对照 ----------
  function bubble() {
    const b = data.bubble;
    const cur = b.current, ana = b.analog;
    if (!cur || !ana) return null;
    const now = (cur.points || []).map((p) => [p[0], p[1], p[2]]);
    const past = (ana.points || []).map((p) => [p[0], p[1], p[2]]);
    const curName = `${L.revh_current} · ${cur.peak_date}`, anaName = `${L.revh_analog} · ${ana.peak_date}`;
    return base({
      tooltip: tooltip((items) => {
        const x = items[0] && items[0].value[0];
        return `<div style="margin-bottom:4px;color:${C.muted}">${esc(L.revh_tt_days)} ${x > 0 ? "+" : ""}${x}</div>` +
          items.map((it) => row(it.color, `${it.seriesName.split(" · ")[0]} · ${it.value[2]}`, fmt(it.value[1], 1))).join("");
      }),
      xAxis: Object.assign({ type: "value", min: -750, max: 650, interval: 250, name: L.revh_tt_days, nameLocation: "middle", nameGap: 24,
        nameTextStyle: { color: C.muted, fontSize: 11 } }, axisBase(), { axisLabel: { color: C.muted, fontSize: 11, formatter: (v) => (v === 0 ? L.revh_tt_peak : (v > 0 ? "+" : "") + v) } }),
      yAxis: valueAxis({ min: 0, max: 110, interval: 25 }),
      series: [
        line(anaName, past, C.muted, { lineStyle: { width: 2, color: C.muted, type: "solid" },
          markLine: { symbol: "none", silent: true, animation: false, data: [{ xAxis: 0, lineStyle: { color: C.ink, type: "dashed", width: 1 }, label: { show: false } }] } }),
        line(curName, now, C.now, { lineStyle: { width: 2.5, color: C.now }, endLabel: endLabel(`${fmt(cur.latest, 0)}`, C.now) }),
      ],
    });
  }

  // ---------- B 投资强度 ----------
  function intensity() {
    const d = data.intensity;
    return base({
      tooltip: tooltip((items) => `<div style="margin-bottom:4px;color:${C.muted}">${esc(String(items[0].value[0]).slice(0, 7))}</div>` +
        items.map((it) => row(it.color, it.seriesName, fmt(it.value[1], 2) + "%")).join("")),
      xAxis: Object.assign({ type: "time" }, axisBase()),
      yAxis: valueAxis({ min: 0, axisLabel: { color: C.muted, fontSize: 11, formatter: "{value}%" } }),
      series: [
        line(L.revh_info_equip, pairs(d.info_equip), C.ink, { markArea: band("1998-01-01", "2001-07-01", L.revh_dotcom),
          endLabel: endLabel((p) => fmt(p.value[1], 1) + "%", C.ink) }),
        line(L.revh_capex, pairs(d.capex), C.alt, { lineStyle: { width: 2.5, color: C.alt }, endLabel: endLabel((p) => fmt(p.value[1], 1) + "%", C.alt) }),
      ],
    });
  }

  // ---------- C 生产率 ----------
  function productivity() {
    return base({
      legend: { show: false },
      tooltip: tooltip((items) => `<div style="margin-bottom:4px;color:${C.muted}">${esc(String(items[0].value[0]).slice(0, 7))}</div>` +
        items.map((it) => row(it.color, it.seriesName, fmt(it.value[1], 2) + "%")).join("")),
      grid: { left: 44, right: 56, top: 24, bottom: 32 },
      xAxis: Object.assign({ type: "time" }, axisBase()),
      yAxis: valueAxis({ axisLabel: { color: C.muted, fontSize: 11, formatter: "{value}%" } }),
      series: [line(L.revh_prod, pairs(data.productivity), C.ink, {
        markArea: band("1995-01-01", "2004-12-31", L.revh_it_band, "rgba(42,120,214,0.10)"),
        markLine: refLine(2.5, L.revh_it_level, C.now), endLabel: endLabel((p) => fmt(p.value[1], 1) + "%", C.ink) })],
    });
  }

  // ---------- D 劳动份额 ----------
  function labor() {
    const rows = pairs(data.labor);
    const last = rows[rows.length - 1];
    return base({
      legend: { show: false },
      tooltip: tooltip((items) => `<div style="margin-bottom:4px;color:${C.muted}">${esc(String(items[0].value[0]).slice(0, 7))}</div>` +
        items.map((it) => row(it.color, it.seriesName, fmt(it.value[1], 1))).join("")),
      grid: { left: 44, right: 56, top: 24, bottom: 32 },
      xAxis: Object.assign({ type: "time" }, axisBase()),
      yAxis: valueAxis(),
      series: [line(L.revh_labor, rows, C.alt, {
        markPoint: last ? { symbol: "circle", symbolSize: 8, itemStyle: { color: C.alt }, label: { show: true, position: "left", color: C.alt, fontSize: 11, fontWeight: 600,
          formatter: `${fmt(last[1], 1)} · ${L.revh_record_low}` }, data: [{ coord: last }] } : undefined,
      })],
    });
  }

  // ---------- E 扩散 ----------
  function diffusion() {
    const d = data.diffusion;
    const change = d.current && d.current.length ? d.current[0][0] : null;
    return base({
      tooltip: tooltip((items) => `<div style="margin-bottom:4px;color:${C.muted}">${esc(String(items[0].value[0]).slice(0, 10))}</div>` +
        items.map((it) => row(it.color, it.seriesName, fmt(it.value[1], 1) + "%")).join("")),
      xAxis: Object.assign({ type: "time" }, axisBase()),
      // 纵轴至少到 35%，保证第 7 题的 30% 阈值线始终在图内
      yAxis: valueAxis({ min: 0, max: (v) => Math.max(35, Math.ceil(v.max / 5) * 5), axisLabel: { color: C.muted, fontSize: 11, formatter: "{value}%" } }),
      series: [
        line(L.revh_btos_old, pairs(d.old), C.muted),
        line(L.revh_btos_new, pairs(d.current), C.good, { lineStyle: { width: 2.5, color: C.good }, endLabel: endLabel((p) => fmt(p.value[1], 1) + "%", C.good),
          markLine: { symbol: "none", silent: true, animation: false, data: [
            { yAxis: 30, lineStyle: { color: C.good, type: "dashed", width: 1 }, label: { formatter: L.revh_q7, color: C.good, fontSize: 10, position: "insideEndTop" } },
          ].concat(change ? [{ xAxis: change, lineStyle: { color: C.muted, type: "dotted", width: 1 }, label: { formatter: L.revh_wording, color: C.muted, fontSize: 10 } }] : []) } }),
      ],
    });
  }

  const BUILDERS = { bubble, intensity, productivity, labor, diffusion };

  // 图例在窄图或长英文名下会折行：按实际文字宽度估算行数，把绘图区往下让，避免压到纵轴标签
  const measure = document.createElement("canvas").getContext("2d");
  function fitLegend(option, width) {
    if (!option.legend || option.legend.show === false || !option.grid) return option;
    measure.font = `12px ${C.font}`;
    const names = (option.series || []).map((s) => s.name).filter(Boolean);
    let rows = 1, x = 0;
    names.forEach((name) => {
      const w = 14 + 5 + measure.measureText(name).width + 10;   // 图标 + 间距 + 文字 + itemGap
      if (x > 0 && x + w > width) { rows += 1; x = 0; }
      x += w;
    });
    option.grid.top = Math.max(option.grid.top, 44 + (rows - 1) * 20);
    return option;
  }

  function render() {
    C = colors();
    Object.entries(BUILDERS).forEach(([id, build]) => {
      const el = root.querySelector(`[data-chart="${id}"]`);
      if (!el) return;
      let option;
      try { option = build(); } catch (_) { option = null; }
      if (!option) { el.innerHTML = `<p class="rev-chart-error">${esc(L.rev_load_failed)}</p>`; return; }
      charts[id] = charts[id] || echarts.init(el, null, { renderer: "canvas", locale: config.lang === "en" ? "EN" : "ZH" });
      charts[id].setOption(fitLegend(option, el.clientWidth), true);
    });
  }

  load().then((json) => { data = json; render(); }).catch(() => {
    root.querySelectorAll("[data-chart]").forEach((el) => { el.innerHTML = `<p class="rev-chart-error">${esc(L.rev_load_failed)}</p>`; });
  });
  let resizeTimer;
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(() => { Object.values(charts).forEach((c) => c.resize()); if (data) render(); }, 150); });
  // 主题切换：重新读取 CSS 变量后重绘
  new MutationObserver(() => { if (data) render(); }).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
})();
