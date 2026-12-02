/* Zennify Estimator prototype: every screen, the Excel export and the Claude panel.
 *
 * One state object (S), one render() that redraws the current view from it, and a handful of
 * functions that change an estimate (the same ones the screens and Claude both call). Nothing
 * is stored apart from the estimate documents; every figure is calculated when it is drawn.
 */
"use strict";
const Engine = window.EstimatorEngine, Store = window.EstimatorStore;
const SCOPE_ROLES = ["Developer", "Consultant", "Change Management Consultant", "Data Architect"];
const LMH = ["Low", "Medium", "High"], LOCATIONS = ["Onshore", "Nearshore", "Offshore"];

const S = {
  ready: false, lib: [], byId: new Map(), rules: null, estimates: [],
  view: "home", cur: null, result: null, saveState: "saved",
  rail: { mode: "platform", platform: "", group: "", offering: "" }, q: "", shown: 40,
  openLine: null, modal: null, showRates: true,
  chat: { open: false, msgs: [], busy: false, sample: null, limits: null, undo: null },
  downloads: null,
};

/* ------------------------------------------------------------------ helpers */
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  let value;
  if (props) for (const [k, v] of Object.entries(props)) {
    if (v == null || v === false) continue;
    if (k === "class") el.className = v;
    else if (k === "value") value = v;
    else if (k === "style") el.style.cssText = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "checked" || k === "disabled") el[k] = !!v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat(Infinity)) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  if (value !== undefined) el.value = value;
  return el;
}
const $ = (id) => document.getElementById(id);
const money = (n) => (n == null ? "–" : "$" + Number(n).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
const num = (n, dp = 2) => (n == null ? "–" : Number(n).toLocaleString("en-US", { maximumFractionDigits: dp }));
const pct = (n, dp = 1) => (n == null ? "–" : (Number(n) * 100).toFixed(dp).replace(/\.0$/, "") + " %");
const uid = () => (crypto.randomUUID ? crypto.randomUUID() : "id-" + Date.now() + "-" + Math.random().toString(16).slice(2));
const clone = (x) => JSON.parse(JSON.stringify(x));
let toastTimer;
function toast(text, bad) {
  const o = $("overlay"); o.querySelector(".px-toast")?.remove();
  o.append(h("div", { class: "px-toast" + (bad ? " bad" : ""), role: "status" }, text));
  clearTimeout(toastTimer); toastTimer = setTimeout(() => o.querySelector(".px-toast")?.remove(), bad ? 7000 : 2600);
}

/* ------------------------------------------------------------- the estimate */
function newEstimate(name, client) {
  const now = new Date().toISOString();
  return { id: uid(), name: name || "Untitled estimate", client: client || "", createdAt: now, updatedAt: now,
           deal: null, includeContingency: false, lines: [], adjustments: [], overrides: { params: null, rates: {} } };
}
function lineFromItem(item, level, qty) {
  return { id: uid(), si_id: item.si_id, custom: false, platform: item.platform_name, group: item.group_name, name: item.template_name,
           factor: item.estimating_factor, role: item.role_name, chosenRole: null,
           levels: [item.level_1_hours, item.level_2_hours, item.level_3_hours], level: level || 2, qty: qty || 1,
           adjustedHours: null, reason: "", dealAssumptions: "", offering: item.primary_offering_name || null };
}
const libraryHours = (l) => Number(l.levels[l.level - 1] || 0) * Number(l.qty || 1);
const lineHours = (l) => (l.adjustedHours != null && l.adjustedHours !== "" ? Number(l.adjustedHours) : libraryHours(l));
const lineRole = (l) => l.chosenRole || l.role;

/** The rule set and rate card in force for an estimate: the defaults, with its own overrides laid over them. */
function effective(est) {
  const o = (est && est.overrides) || {};
  return { params: o.params || S.rules.params, rates: Object.assign({}, S.rules.rates, o.rates || {}),
           changed: !!(o.params || (o.rates && Object.keys(o.rates).length)) };
}
function setPath(obj, path, value) {
  const parts = String(path).split("."); let node = obj;
  for (const p of parts.slice(0, -1)) { if (node[p] == null || typeof node[p] !== "object") node[p] = {}; node = node[p]; }
  node[parts[parts.length - 1]] = value;
}

/** Calculate an estimate. Returns null until the four deal settings are chosen. */
function calculate(est, dealOverride) {
  const deal = dealOverride || est.deal;
  if (!deal) return null;
  const { params, rates } = effective(est);
  const lines = est.lines.map((l, i) => ({ id: l.id, line_no: i + 1, platform: l.platform, role: lineRole(l), hours: lineHours(l) }));
  try {
    const raw = Engine.run(lines, deal, params, rates);
    const adj = Engine.applyAdjustments(raw, dealOverride ? [] : est.adjustments, params);
    const out = Engine.plain(raw);
    out.dropped = adj.dropped; out.deal = deal;
    return out;
  } catch (e) { return { error: String(e.message || e) }; }
}
function summaryOf(est, r) {
  const scope = est.lines.reduce((s, l) => s + lineHours(l), 0);
  if (!r || r.error) return { scopeHours: scope, calculated: false };
  return { scopeHours: scope, calculated: true, weeks: r.derived.total_weeks, revenue: r.totals.revenue, price: r.totals.revenue_with_contingency,
           staffedHours: r.totals.staffed_hours, margin: r.totals.margin_before_contingency, adjusted: (est.adjustments || []).length > 0 };
}

/* Every change to the open estimate goes through here: recalculate, redraw, save a moment later. */
let saveTimer;
function changed(opts) {
  const est = S.cur; if (!est) return;
  est.updatedAt = new Date().toISOString();
  S.result = calculate(est);
  est.summary = summaryOf(est, S.result);
  S.saveState = "saving";
  clearTimeout(saveTimer);
  saveTimer = setTimeout(async () => {
    try { await Store.put(clone(est)); S.saveState = "saved"; } catch (e) { S.saveState = "failed"; toast("Could not save: " + (e && (e.message || e.code) || "unknown error"), true); }
    const hint = document.querySelector(".saved-hint"); if (hint) hint.textContent = saveHint();
  }, 600);
  if (!opts || !opts.quiet) render();
}
const saveHint = () => (S.saveState === "saved" ? "All changes saved · " + Store.label : S.saveState === "saving" ? "Saving…" : "Not saved");

function openEstimate(id, view) {
  const doc = Store.get(id); if (!doc) return toast("That estimate is no longer there.", true);
  S.cur = clone(doc);
  S.cur.overrides = S.cur.overrides || { params: null, rates: {} }; S.cur.adjustments = S.cur.adjustments || [];
  S.result = calculate(S.cur); S.openLine = null;
  S.view = view || "build"; render(); window.scrollTo(0, 0);
}
async function createEstimate(name, client) {
  const est = newEstimate(name, client); est.summary = summaryOf(est, null);
  await Store.put(clone(est)); openEstimate(est.id); return est;
}
function addLibraryLine(siId, level, qty) {
  const item = S.byId.get(siId); if (!item) throw new Error("No scope item " + siId + " in the library.");
  const line = lineFromItem(item, level, qty); S.cur.lines.push(line); return line;
}
function setAdjustment(rowKey, weekNo, hours) {
  const est = S.cur, row = (S.result.rows || []).find((r) => r.row_key === rowKey);
  est.adjustments = est.adjustments.filter((a) => !(a.row_key === rowKey && a.week_no === weekNo));
  const rule = row ? (row.rule_weekly || row.weekly)[weekNo - 1] : null;
  if (rule == null || Number(hours) !== Number(rule)) est.adjustments.push({ row_key: rowKey, week_no: weekNo, hours: Number(hours) });
}

/* -------------------------------------------------------------------- shell */
function render() {
  const root = $("root");
  if (!S.ready) return;
  const keepY = window.scrollY;
  const body = S.view === "build" && S.cur ? viewBuild() : S.view === "results" && S.cur ? viewResults() : viewHome();
  root.replaceChildren(h("div", null, topbar(), body), chatDock());
  renderModal();
  // the plan's second column sticks beside the first, so it needs the first one's width
  const plan = document.querySelector("table.mx"); if (plan) plan.style.setProperty("--c1w", plan.querySelector("th.sticky").offsetWidth + "px");
  window.scrollTo(0, keepY);
}
function topbar() {
  const link = (label, on, go) => h("a", { class: "navlink" + (on ? " active" : ""), href: "#", onclick: (e) => { e.preventDefault(); go(); } }, label);
  return h("nav", { class: "topbar", "aria-label": "Primary" },
    h("button", { class: "brand", "aria-label": "Zennify Estimator, home", onclick: () => { S.view = "home"; render(); } }, h("img", { src: "brand/zennify-wordmark-light.png", alt: "Zennify" })),
    h("span", { class: "divider" }), h("span", { class: "wordmark-sm" }, "ESTIMATOR"), h("span", { class: "proto-flag" }, "Prototype"),
    h("div", { class: "navlinks" }, link("My estimates", true, () => { S.view = "home"; render(); })),
    h("span", { class: "spacer" }),
    h("span", { class: "store-chip", title: "Where your estimates are saved" }, "Saved in " + Store.label),
    h("span", { class: "release" }, "Catalogue " + (S.rules.library_release || "")));
}

/* --------------------------------------------------------------------- home */
function viewHome() {
  const list = S.estimates.slice().sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)));
  const create = () => { const n = $("new-name").value.trim(); if (!n) return $("new-name").focus(); createEstimate(n, $("new-client").value.trim()); };
  return h("div", { class: "home" },
    h("div", { class: "eyebrow" }, "SCOPE & ESTIMATION"),
    h("div", { class: "hero" }, "Your estimates, built from scope Zennify already knows how to deliver."),
    h("p", { class: "library-line" }, S.lib.length + " Scope Items in the shared library. Build a new estimate, reopen one of yours, or ask Claude to draft one."),
    h("div", { class: "actions" },
      h("input", { id: "new-name", placeholder: "Estimate name", "aria-label": "Estimate name", onkeydown: (e) => e.key === "Enter" && create() }),
      h("input", { id: "new-client", class: "client", placeholder: "Client", "aria-label": "Client", onkeydown: (e) => e.key === "Enter" && create() }),
      h("button", { class: "primary", onclick: create }, "New estimate")),
    h("div", { class: "saved-under" }, "MY ESTIMATES · SAVED IN " + Store.label.toUpperCase()),
    list.length ? [
      h("div", { class: "est-head" }, h("div", { class: "grow" }, "Estimate"),
        h("div", { class: "stat cols" }, h("span", null, "Status"), h("span", { class: "r" }, "Scope hours"), h("span", { class: "r" }, "Weeks"), h("span", { class: "r" }, "Estimate"), h("span", null, "Contingency"), h("span", null, "State")),
        h("div", { class: "est-actions" })),
      h("div", { class: "est-list" }, list.map((e) => {
        const s = e.summary || {};
        return h("div", { class: "est-row" },
          h("div", { class: "grow" }, h("div", { class: "name" }, e.name), h("div", { class: "sub" }, [e.client || "No client", new Date(e.updatedAt).toLocaleString()].join(" · "))),
          h("div", { class: "stat cols" },
            h("span", null, h("span", { class: "badge " + (s.calculated ? "calculated" : "draft") }, s.calculated ? "CALCULATED" : "DRAFT")),
            h("span", { class: "r" }, num(s.scopeHours) + " h"), h("span", { class: "r" }, s.calculated ? s.weeks + " weeks" : "–"),
            h("span", { class: "r price" }, s.calculated ? money(e.includeContingency ? s.price : s.revenue) : "–"),
            h("span", { class: "small muted" }, s.calculated ? (e.includeContingency ? "contingency included" : "contingency not included") : ""),
            h("span", null, s.calculated ? h("span", { class: "okbadge " + (s.adjusted ? "warn" : "ok") }, s.adjusted ? "Adjusted by hand" : "As the rules produced it") : null)),
          h("button", { class: "secondary", onclick: () => openEstimate(e.id) }, "Open"),
          h("button", { class: "linklike danger", onclick: () => { S.modal = { kind: "confirm", text: "Delete “" + e.name + "”? This cannot be undone.", yes: "Delete", run: () => Store.remove(e.id) }; renderModal(); } }, "Delete"));
      })),
    ] : h("p", { class: "muted" }, "No estimates yet. Name one above to start."),
    h("div", { class: "foot" }, "PROTOTYPE · CALCULATED IN THIS PAGE FROM A COPY OF THE RULE SET AND RATE CARD · NOT THE GOVERNED ESTIMATOR · FIGURES CAN BE CHANGED BY HAND AND BY CLAUDE"));
}

/* -------------------------------------------------------------------- build */
function matches() {
  const r = S.rail, q = S.q.toLowerCase();
  return S.lib.filter((i) => (!r.platform || i.platform_name === r.platform) && (!r.group || i.group_name === r.group)
    && (!r.offering || (i.primary_offering_name || "No offering") === r.offering)
    && (!q || (i.template_name + " " + (i.description || "") + " " + i.si_id).toLowerCase().includes(q)));
}
function viewBuild() {
  const est = S.cur, r = S.rail;
  const added = new Set(est.lines.map((l) => l.si_id).filter(Boolean));
  const node = (label, count, on, go, indent) => h("button", { class: "node" + (on ? " active" : ""), style: indent ? "padding-left:22px" : null, onclick: go }, h("span", null, label), count != null ? h("span", { class: "count" }, count) : null);
  const tally = (key) => { const m = new Map(); for (const i of S.lib) { const k = key(i); m.set(k, (m.get(k) || 0) + 1); } return Array.from(m.entries()).sort((a, b) => a[0].localeCompare(b[0])); };
  const pick = (patch) => { Object.assign(S.rail, patch); S.shown = 40; render(); };
  let rail;
  if (r.mode === "platform") {
    rail = h("div", null, node("All platforms", null, !r.platform, () => pick({ platform: "", group: "" })),
      tally((i) => i.platform_name).map(([p, c]) => h("div", null, node(p, c, r.platform === p && !r.group, () => pick({ platform: p, group: "" })),
        r.platform === p ? tally((i) => (i.platform_name === p ? i.group_name : "\u0000")).filter(([g]) => g !== "\u0000").map(([g, n]) => node(g, n, r.group === g, () => pick({ group: g }), true)) : null)));
  } else {
    rail = h("div", null, node("All offerings", null, !r.offering, () => pick({ offering: "" })),
      tally((i) => i.primary_offering_name || "No offering").map(([o, c]) => node(o, c, r.offering === o, () => pick({ offering: o }))));
  }
  const found = matches();
  const cards = found.slice(0, S.shown).map((i) => {
    const isAdded = added.has(i.si_id);
    return h("article", { class: "sc-card" + (isAdded ? " added" : "") },
      h("div", { class: "sc-top" }, h("span", { class: "plat" }, i.platform_name), h("span", { class: "grp ellipsis" }, "› " + i.group_name), h("span", { class: "id" }, i.si_id)),
      h("div", { class: "sc-tiers", title: "Hours by complexity tier" }, ["LOW", "MED", "HIGH"].map((t, n) => h("div", null, h("i", null, t), h("b", null, num(i["level_" + (n + 1) + "_hours"])))),),
      h("h3", { class: "sc-name" }, i.template_name), h("p", { class: "sc-desc" }, i.description || ""),
      h("div", { class: "sc-facts" },
        h("div", { class: "sc-fact" + (i.primary_offering_name ? "" : " off-none") }, h("i", null, "Primary productised offering"), h("div", { class: "v" }, h("span", { class: "dot", "aria-hidden": "true" }), i.primary_offering_name ? h("b", null, i.primary_offering_name) : h("b", { class: "none" }, "No offering decision yet"))),
        h("div", { class: "sc-fact" }, h("i", null, "Sub-capability"), h("div", { class: "v" }, i.aligned_sub_cap_name ? h("span", null, i.aligned_sub_cap_name) : h("span", { class: "none" }, "none")))),
      h("div", { class: "sc-foot" },
        h("button", { class: "sc-more", onclick: () => { S.modal = { kind: "item", item: i }; renderModal(); } }, "Details ▸"), h("span", { class: "spacer" }),
        h("span", { class: "sc-meta" }, [i.estimating_factor || "No estimating factor", i.role_name].join(" · ")),
        h("button", { class: isAdded ? "secondary compact" : "primary compact", onclick: () => { addLibraryLine(i.si_id); changed(); } }, isAdded ? "✓ Added · add again" : "+ Add")));
  });
  const byRole = new Map(); for (const l of est.lines) byRole.set(lineRole(l), (byRole.get(lineRole(l)) || 0) + lineHours(l));
  const total = est.lines.reduce((s, l) => s + lineHours(l), 0);
  const notCounted = est.lines.filter((l) => !SCOPE_ROLES.some((x) => Engine.key(x) === Engine.key(lineRole(l))));
  return h("div", { class: "build" },
    h("header", { class: "esthead" },
      h("button", { class: "linklike back", onclick: () => { S.view = "home"; render(); } }, "← My estimates"), h("span", { class: "divider" }),
      h("div", { class: "title" },
        h("input", { class: "est-name", id: "est-name", "aria-label": "Estimate name", value: est.name, onchange: (e) => { est.name = e.target.value.trim() || "Untitled estimate"; changed({ quiet: true }); } }),
        h("input", { class: "est-client", id: "est-client", "aria-label": "Client", placeholder: "Client", value: est.client, onchange: (e) => { est.client = e.target.value.trim(); changed({ quiet: true }); } })),
      h("span", { class: "rev" }, h("span", { class: "badge " + (S.result && !S.result.error ? "calculated" : "draft") }, S.result && !S.result.error ? "CALCULATED" : "DRAFT")),
      h("span", { class: "spacer" }), h("span", { class: "saved-hint" }, saveHint()),
      h("div", { class: "group" },
        h("button", { class: "secondary compact", onclick: () => { S.modal = { kind: "rules" }; renderModal(); } }, "Rules and rates"),
        h("button", { class: "secondary compact", onclick: exportExcel }, "Export to Excel"),
        est.deal ? h("button", { class: "secondary compact", onclick: () => { S.view = "results"; render(); window.scrollTo(0, 0); } }, "View full estimate") : null)),
    h("div", { class: "build-body" }, h("div", { class: "workspace" },
      h("div", { class: "catalogue" }, h("div", { class: "catalogue-panes" },
        h("div", { class: "rail" }, h("div", { class: "eyebrow quiet" }, "FIND SCOPE BY"),
          h("div", { class: "segmented rail-seg" }, [["platform", "Platform"], ["offering", "Offering"]].map(([k, t]) => h("button", { class: r.mode === k ? "active" : "", onclick: () => pick({ mode: k, platform: "", group: "", offering: "" }) }, t))),
          rail, h("div", { class: "rail-note" }, "Platform is where an item lives; a Group is its feature area. Offering is what it is sold as.")),
        h("div", { class: "results-grid" },
          h("div", { class: "searchrow" },
            h("input", { id: "lib-q", type: "search", placeholder: "Search scope items…", "aria-label": "Search scope items", value: S.q, oninput: (e) => { S.q = e.target.value; S.shown = 40; clearTimeout(viewBuild.t); viewBuild.t = setTimeout(() => { render(); const b = $("lib-q"); b.focus(); b.setSelectionRange(b.value.length, b.value.length); }, 250); } }),
            h("span", { class: "countline" }, h("b", null, found.length), " scope items")),
          h("div", { class: "cards" }, cards.length ? cards : h("p", { class: "muted" }, "Nothing matches" + (r.platform || r.offering ? " in " + (r.group || r.platform || r.offering) + ". " : ". "),
            r.platform || r.offering ? h("button", { class: "linklike", onclick: () => pick({ platform: "", group: "", offering: "" }) }, "Search the whole library") : null)),
          found.length > S.shown ? h("div", { class: "sc-more-wrap" }, h("button", { class: "secondary", onclick: () => { S.shown += 60; render(); } }, "Show more (" + (found.length - S.shown) + " left)")) : null))),
      h("div", { class: "cart" },
        h("div", { class: "cart-head" }, h("div", { class: "title" }, "Estimate lines"), h("span", { class: "count" }, est.lines.length + " · ", h("b", null, num(total) + " h")), h("span", { class: "spacer" }),
          h("button", { class: "secondary compact", onclick: () => { S.modal = { kind: "custom" }; renderModal(); } }, "+ Custom"),
          est.lines.length ? h("button", { class: "danger-outline compact", onclick: () => { S.modal = { kind: "confirm", text: "Remove all " + est.lines.length + " lines from this estimate?", yes: "Clear all", run: () => { est.lines = []; est.adjustments = []; changed(); } }; renderModal(); } }, "Clear all") : null),
        est.lines.length ? h("div", { class: "gobar", role: "status" }, h("span", null, notCounted.length
          ? notCounted.length + " line(s) have a role the rules do not count (" + Array.from(new Set(notCounted.map(lineRole))).join(", ") + "). Their hours drive no staffing unless you choose another role."
          : "The scope is complete: every line has a role the rules count.")) : null,
        h("div", { class: "cart-lines" }, est.lines.length ? est.lines.map(cartLine) : h("p", { class: "muted", style: "padding:14px" }, "No lines yet. Add scope items from the library, add a custom line, or ask Claude to draft the scope."))))),
    h("div", { class: "scopebar" }, h("span", { class: "k" }, "SCOPE TOTAL"), h("span", { class: "total" }, h("span", { class: "v" }, num(total), h("i", null, " hrs"))), h("span", { class: "divider" }),
      h("div", { class: "roles" }, Array.from(byRole.entries()).map(([role, hrs]) => h("span", null, role + ": ", h("b", null, num(hrs))))),
      h("span", { class: "lines" }, est.lines.length + " lines"),
      h("button", { class: "proceed", disabled: !est.lines.length, onclick: () => { S.modal = { kind: "factors", deal: clone(est.deal || {}) }; renderModal(); } }, "Proceed to full estimate →")));
}
function cartLine(l, idx) {
  const est = S.cur, open = S.openLine && S.openLine.id === l.id ? S.openLine.pane : null;
  const toggle = (pane) => { S.openLine = open === pane ? null : { id: l.id, pane }; render(); };
  const item = l.si_id ? S.byId.get(l.si_id) : null;
  const roles = SCOPE_ROLES.filter((x) => x !== l.role);
  return h("div", { class: "ln cart-line" + (open ? " open" : "") },
    h("div", { class: "ln-row" },
      h("span", { class: "ln-no" }, idx + 1),
      h("button", { class: "line-head", "aria-expanded": open === "details", title: "Scope item details", onclick: () => toggle("details") }, h("span", { class: "nm" }, l.name)),
      h("span", { class: "ln-hrs" }, h("span", { class: "v" }, num(lineHours(l)) + " h"), h("small", { class: "calc" }, l.adjustedHours != null && l.adjustedHours !== "" ? "adjusted" : num(l.levels[l.level - 1]) + " × " + num(l.qty))),
      h("button", { class: "ln-x", "aria-label": "Remove " + l.name, title: "Remove from this estimate", onclick: () => { est.lines = est.lines.filter((x) => x.id !== l.id); changed(); } }, "×"),
      h("div", { class: "ln-meta" }, h("span", { class: "siid" }, l.si_id || "Custom"), h("span", { class: "plat" }, l.platform),
        l.offering ? h("span", { class: "offer" }, h("span", { class: "dot record", "aria-hidden": "true" }), h("span", { class: "off", title: l.offering }, l.offering)) : null),
      h("div", { class: "ln-r3" },
        h("div", { class: "ln-ctl" },
          h("select", { class: "ln-tier", id: "tier-" + l.id, "aria-label": "Complexity tier", value: String(l.level), onchange: (e) => { l.level = Number(e.target.value); changed(); } },
            [1, 2, 3].map((n) => h("option", { value: n }, LMH[n - 1] + " · " + num(l.levels[n - 1]) + " h"))),
          h("select", { class: "ln-role", id: "role-" + l.id, "aria-label": "Role on this estimate", value: lineRole(l), onchange: (e) => { l.chosenRole = e.target.value === l.role ? null : e.target.value; changed(); } },
            roles.map((x) => h("option", { value: x }, x)), h("option", { value: l.role }, (l.custom ? "" : "Library role (") + l.role + (l.custom ? "" : ")"))),
          h("div", { class: "qtystep", title: "Quantity" },
            h("button", { class: "secondary", "aria-label": "One fewer", disabled: l.qty <= 1, onclick: () => { l.qty = Math.max(1, Number(l.qty) - 1); changed(); } }, "−"),
            h("input", { type: "number", id: "qty-" + l.id, min: "0.01", step: "any", inputmode: "decimal", "aria-label": "Quantity", value: l.qty, onchange: (e) => { const v = Number(e.target.value); if (v > 0) l.qty = v; changed(); } }),
            h("button", { class: "secondary", "aria-label": "One more", onclick: () => { l.qty = Number(l.qty) + 1; changed(); } }, "+"))),
        h("span", { class: "spacer" }),
        h("button", { class: "ln-toggle" + (open === "details" ? " on" : ""), onclick: () => toggle("details") }, "Details ", h("span", { "aria-hidden": "true" }, open === "details" ? "▴" : "▾")),
        h("button", { class: "ln-toggle" + (open === "adjust" ? " on" : ""), title: "Adjusted hours and deal assumptions for this estimate", onclick: () => toggle("adjust") }, "Adjust ", h("span", { "aria-hidden": "true" }, open === "adjust" ? "▴" : "▾")))),
    open === "adjust" ? h("div", { class: "ln-editor" },
      h("div", { class: "field" }, h("div", { class: "ln-title" }, "Adjusted hours for this deal"), h("p", { class: "small muted" }, "Library: " + num(libraryHours(l)) + " hours (" + LMH[l.level - 1] + " × " + num(l.qty) + ")"),
        h("div", { class: "adjrow" },
          h("input", { type: "number", id: "adj-" + l.id, min: "0", step: "any", placeholder: "library: " + num(libraryHours(l)), "aria-label": "Adjusted hours", value: l.adjustedHours == null ? "" : l.adjustedHours, onchange: (e) => { l.adjustedHours = e.target.value === "" ? null : Number(e.target.value); changed(); } }),
          h("input", { class: "grow", id: "why-" + l.id, placeholder: "Reason (optional)", "aria-label": "Reason for the adjustment (optional)", value: l.reason || "", onchange: (e) => { l.reason = e.target.value; changed({ quiet: true }); } }))),
      h("div", { class: "field" }, h("div", { class: "ln-title" }, "Deal assumptions"),
        h("textarea", { rows: "2", id: "da-" + l.id, placeholder: "Specific to this deal", "aria-label": "Deal assumptions", value: l.dealAssumptions || "", onchange: (e) => { l.dealAssumptions = e.target.value; changed({ quiet: true }); } }))) : null,
    open === "details" ? h("div", { class: "ln-editor" }, itemFacts(item || { description: l.description, assumptions: l.assumptions, estimating_factor: l.factor, role_name: l.role })) : null);
}
function itemFacts(i) {
  const fact = (label, v) => h("div", { class: "field" }, h("div", { class: "ln-title" }, label), h("p", { class: "small", style: "white-space:pre-wrap;margin:0" }, v || h("span", { class: "muted" }, "Blank in the library")));
  return [fact("Description", i.description), fact("Assumptions", i.assumptions), fact("Estimating factor", i.estimating_factor), fact("Scoping guidance", i.scoping_guidance), fact("Scoping questions", i.scoping_questions)];
}

/* ------------------------------------------------------------------ results */
function viewResults() {
  const est = S.cur, r = S.result;
  const bar = h("div", { class: "workbar" },
    h("button", { class: "secondary", onclick: () => { S.view = "build"; render(); } }, "← Edit scope"), h("span", { class: "name" }, est.name), h("span", { class: "client" }, est.lines.length + " lines"), h("span", { class: "spacer" }),
    h("button", { class: "secondary", onclick: () => { S.modal = { kind: "factors", deal: clone(est.deal || {}) }; renderModal(); } }, "Change factors"),
    h("button", { class: "secondary", onclick: () => { S.modal = { kind: "rules" }; renderModal(); } }, "Rules and rates"),
    h("button", { class: "secondary", onclick: exportExcel }, "Export to Excel"),
    h("button", { class: "secondary", onclick: () => { S.view = "home"; render(); } }, "My estimates"));
  if (!r) return h("div", { class: "content" }, h("div", null, bar, h("div", { class: "results" }, h("p", { class: "muted" }, "Choose the adjusting factors to calculate this estimate."))));
  if (r.error) return h("div", { class: "content" }, h("div", null, bar, h("div", { class: "results" }, h("p", { class: "error-notice" }, "The rules could not be applied: " + r.error + ". Check the rule overrides for this estimate."))));
  const t = r.totals, inc = !!est.includeContingency, eff = effective(est), deal = r.deal;
  const platforms = Array.from(new Set(r.lanes.map((l) => l.platform)));
  const stat = (k, v, n) => h("div", { class: "stat" }, h("div", { class: "k" }, k), h("div", { class: "v" }, v), h("div", { class: "n" }, n || ""));
  const section = (title, ...kids) => h("section", { class: "fe-section" }, h("div", { class: "eyebrow quiet section" }, title), kids);

  /* timeline: Build drawn sprint by sprint */
  const sprintLen = Number(eff.params.time.sprintLengthWeeks) || 1;
  const segs = [];
  for (const p of r.phases) {
    if (!p.weeks) continue;
    if (p.key === "build") for (let s = 0; s < r.derived.sprints; s++) segs.push({ cls: "ph-build", label: "Sprint " + (s + 1), weeks: sprintLen });
    else segs.push({ cls: "ph-" + p.key, label: p.label, weeks: p.weeks });
  }
  const phaseOfWeek = (w) => r.phases.find((p) => p.start != null && p.start <= w && w <= p.end) || {};

  /* staffing plan */
  const weeks = r.derived.total_weeks, adjusted = new Set((est.adjustments || []).map((a) => a.row_key + "|" + a.week_no));
  const colTotals = Array.from({ length: weeks }, (_, i) => r.rows.reduce((s, row) => s + (row.weekly[i] || 0), 0));
  const head1 = h("tr", null, h("th", { class: "sticky", rowspan: 2, style: "text-align:left" }, "Role"), h("th", { class: "sticky2", rowspan: 2, style: "text-align:left" }, "Platform"), h("th", { rowspan: 2 }, "HC"),
    r.phases.filter((p) => p.weeks).map((p) => h("th", { class: "grp ph-" + p.key + " sep", colspan: p.weeks, title: p.label + ": week " + p.start + (p.end > p.start ? " to " + p.end : "") }, p.label)),
    h("th", { class: "tot", rowspan: 2 }, "Total"), S.showRates ? [h("th", { class: "num", rowspan: 2 }, "Bill rate"), h("th", { class: "num", rowspan: 2 }, "Revenue"), h("th", { class: "num", rowspan: 2 }, "Cost rate"), h("th", { class: "num", rowspan: 2 }, "Cost")] : null);
  const head2 = h("tr", { class: "wk" }, Array.from({ length: weeks }, (_, i) => { const p = phaseOfWeek(i + 1); return h("th", { class: "w ph-" + p.key + (p.start === i + 1 ? " sep" : "") }, i + 1); }));
  const bodyRows = r.rows.map((row) => h("tr", null,
    h("td", { class: "role sticky", title: row.row_type }, row.staffing_role), h("td", { class: "plat sticky2" }, row.platform_scope), h("td", { class: "hc" }, row.headcount),
    Array.from({ length: weeks }, (_, i) => { const p = phaseOfWeek(i + 1), v = row.weekly[i] || 0, isAdj = adjusted.has(row.row_key + "|" + (i + 1));
      return h("td", { class: "w" + (p.start === i + 1 ? " sep" : "") + (v ? " on" : "") + (isAdj ? " adj" : ""), title: isAdj ? "The rules gave " + num((row.rule_weekly || [])[i]) : null },
        h("input", { type: "number", id: "wk-" + row.row_key + "-" + (i + 1), min: "0", step: "5", inputmode: "decimal", "aria-label": row.staffing_role + ", week " + (i + 1), value: v || "",
          onchange: (e) => { setAdjustment(row.row_key, i + 1, Math.max(0, Number(e.target.value) || 0)); changed(); } })); }),
    h("td", { class: "tot" }, num(row.hours)), S.showRates ? [h("td", { class: "num" }, money(row.bill_rate)), h("td", { class: "num" }, money(row.revenue)), h("td", { class: "num" }, money(row.cost_rate)), h("td", { class: "num" }, money(row.cost))] : null));
  const foot = h("tr", { class: "total" }, h("td", { class: "sticky", colspan: 3, style: "text-align:right" }, h("b", null, "Total hours")), colTotals.map((v) => h("td", { class: "w" }, h("b", null, v ? num(v) : ""))),
    h("td", { class: "tot" }, h("b", null, num(t.staffed_hours))), S.showRates ? [h("td"), h("td", { class: "num" }, h("b", null, money(t.revenue))), h("td"), h("td", { class: "num" }, h("b", null, money(t.cost)))] : null);

  /* hours by platform and by offering, from the lines */
  const roll = (key) => { const m = new Map(); est.lines.forEach((l) => { const tr = r.lines.find((x) => x.id === l.id) || {}; const k = key(l); const a = m.get(k) || { scope: 0, staffed: 0, revenue: 0, n: 0 }; a.scope += lineHours(l); a.staffed += tr.staffed_hours || 0; a.revenue += tr.revenue || 0; a.n++; m.set(k, a); }); return Array.from(m.entries()); };
  const rollTable = (title, key) => h("div", { class: "panel" }, h("h3", { style: "padding:12px 14px 0" }, title), h("table", { class: "grid" },
    h("thead", null, h("tr", null, h("th", null, ""), h("th", { class: "r" }, "Lines"), h("th", { class: "r" }, "Scope hours"), h("th", { class: "r" }, "Staffed hours"), h("th", { class: "r" }, "Revenue"))),
    h("tbody", null, roll(key).map(([k, a]) => h("tr", null, h("td", null, k), h("td", { class: "r" }, a.n), h("td", { class: "r" }, num(a.scope)), h("td", { class: "r" }, num(a.staffed)), h("td", { class: "r" }, money(a.revenue)))))));

  return h("div", { class: "content" }, h("div", null, bar, h("div", { class: "results" },
    section("FULL ESTIMATE",
      h("div", { class: "headline" }, money(inc ? t.revenue_with_contingency : t.revenue) + " over " + weeks + " weeks" + (platforms.length ? " on " + platforms.join(", ") : "")),
      h("p", { class: "recap" }, h("span", null, "Size ", h("b", null, r.derived.size)), " · ", h("span", null, "Role tier ", h("b", null, LMH[r.derived.role_tier - 1])), " · ", h("b", null, r.derived.builders), " builder(s), ", r.derived.sprints, " sprint(s) · Build ", h("b", null, r.derived.build_weeks), " weeks · staffed at ", h("b", null, t.scope_hours ? (t.staffed_hours / t.scope_hours).toFixed(2) + " ×" : "–"), " the scope"),
      eff.changed ? h("p", { class: "notice" }, "This estimate uses its own rules or rates, changed from the defaults. ", h("button", { class: "linklike", onclick: () => { S.modal = { kind: "rules" }; renderModal(); } }, "See what changed")) : null,
      h("div", { class: "panel cont-panel" },
        h("label", { class: "check", for: "include-contingency" }, h("input", { type: "checkbox", id: "include-contingency", checked: inc, onchange: (e) => { est.includeContingency = e.target.checked; changed(); } }), "Include contingency"),
        h("span", { class: "eyebrow quiet" }, "RISK LEVEL · SETS CONTINGENCY"), h("span", null, h("b", null, deal.risk), " · " + pct(t.contingency_pct, 0)),
        h("span", { class: "small muted" }, inc ? money(t.contingency) + " included." : "Ticking adds " + money(t.contingency) + "."),
        h("span", { class: "eyebrow quiet" }, "DEVELOPMENT TEAM LOCATION"), h("span", null, h("b", null, deal.location)),
        h("span", { class: "eyebrow quiet" }, "COMPLEXITY"), h("span", null, h("b", null, deal.complexity))),
      h("div", { class: "stat-cards" },
        stat("SCOPE HOURS", num(t.scope_hours)), stat("BUILD HOURS", num(t.build_hours)), stat("WEEKS", weeks), stat("STAFFED HOURS", num(t.staffed_hours), r.rule_totals ? "rules gave " + num(r.rule_totals.staffed_hours) : ""),
        stat("REVENUE", money(inc ? t.revenue_with_contingency : t.revenue), inc ? "with contingency" : "without contingency"), stat("COST", money(t.cost)),
        stat("MARGIN", pct(inc ? t.margin : t.margin_before_contingency), inc ? "with contingency" : "without contingency"))),
    section("TIMELINE · " + weeks + " WEEKS", h("div", { class: "timeline" },
      h("div", { class: "tl-bar" }, segs.map((s) => h("div", { class: "tl-seg " + s.cls, style: "flex:" + s.weeks + " 1 0px", title: s.label }, h("b", null, s.label), h("span", null, s.weeks + " wk")))),
      h("div", { class: "tl-axis" }, h("span", null, "Week 1"), h("span", null, "Week " + weeks)))),
    section("STAFFING PLAN · HOURS PER WEEK BY ROLE",
      h("p", { class: "small muted" }, "Type in any cell to change one week. Highlighted cells are yours; the rules' figure shows when you hover. ",
        h("label", { class: "check", style: "display:inline-flex;margin-left:10px" }, h("input", { type: "checkbox", id: "show-rates", checked: S.showRates, onchange: (e) => { S.showRates = e.target.checked; render(); } }), "Show rates, revenue and cost"),
        est.adjustments.length ? h("button", { class: "secondary compact", style: "margin-left:10px", onclick: () => { est.adjustments = []; changed(); } }, "Clear all " + est.adjustments.length + " adjustments") : null),
      h("div", { class: "week-scroll" }, h("table", { class: "mx adjustable" }, h("thead", null, head1, head2), h("tbody", null, bodyRows, foot)))),
    h("section", { class: "fe-section two-panels" },
      h("div", { class: "panel" }, h("h3", { style: "padding:12px 14px 0" }, "Build lanes"), h("table", { class: "grid" },
        h("thead", null, h("tr", null, h("th", null, "Platform"), h("th", null, "Kind"), h("th", null, "Resource"), h("th", { class: "r" }, "Scoped"), h("th", { class: "r" }, "Full-time"), h("th", { class: "r" }, "Part-time"), h("th", { class: "r" }, "Allocated"), h("th", { class: "r" }, "Variance"))),
        h("tbody", null, r.lanes.length ? r.lanes.map((l) => h("tr", null, h("td", null, l.platform), h("td", null, l.kind), h("td", null, l.resource), h("td", { class: "r" }, num(l.hours)), h("td", { class: "r" }, l.full_time ? l.full_time + " × " + num(l.full_time_rate) + " h/wk" : "–"), h("td", { class: "r" }, l.part_time_rate ? num(l.part_time_rate) + " h/wk × " + l.part_time_weeks + " wk" : "–"), h("td", { class: "r" }, num(l.allocated)), h("td", { class: "r" }, (l.variance > 0 ? "+" : "") + num(l.variance))))
          : h("tr", null, h("td", { colspan: 8, class: "muted" }, "No build lane: no Developer or Consultant hours in scope."))))),
      h("div", { class: "panel" }, h("h3", { style: "padding:12px 14px 0" }, "Checks"), h("ul", { class: "checks" },
        r.checks.length ? r.checks.map((c) => h("li", null, h("span", { class: "okbadge warn" }, c.code.replace(/_/g, " ")), h("span", null, c.text)))
          : h("li", null, h("span", { class: "okbadge ok" }, "OK"), h("span", null, "Nothing to report: every line's hours are in the estimate."))))),
    h("section", { class: "fe-section two-panels" }, rollTable("Hours by platform", (l) => l.platform), rollTable("Hours by productised offering", (l) => l.offering || "No offering")),
    h("p", { class: "small muted" }, "Prototype · calculated in this page · rules " + (est.overrides.params ? "changed for this estimate" : S.rules.rule_version) + " · rate card " + (Object.keys(est.overrides.rates || {}).length ? "changed for this estimate" : S.rules.rate_card_version)))));
}

/* ------------------------------------------------------------------- modals */
function renderModal() {
  const o = $("overlay"); o.querySelector(".modal-backdrop")?.remove();
  const m = S.modal; if (!m) return;
  const close = () => { S.modal = null; renderModal(); };
  let box;
  if (m.kind === "confirm") {
    box = h("div", { class: "modal", role: "dialog", "aria-modal": "true" }, h("p", null, m.text),
      h("div", { class: "modal-foot" }, h("button", { class: "primary", onclick: () => { close(); m.run(); } }, m.yes || "OK"), h("button", { class: "secondary", onclick: close }, "Cancel")));
  } else if (m.kind === "item") {
    box = h("div", { class: "modal wide", role: "dialog", "aria-modal": "true" }, h("div", { class: "eyebrow quiet" }, m.item.si_id + " · " + m.item.platform_name + " › " + m.item.group_name), h("h2", null, m.item.template_name),
      itemFacts(m.item), h("div", { class: "modal-foot" }, S.cur ? h("button", { class: "primary", onclick: () => { addLibraryLine(m.item.si_id); close(); changed(); } }, "+ Add to estimate") : null, h("button", { class: "secondary", onclick: close }, "Close")));
  } else if (m.kind === "factors") {
    const d = m.deal, cp = effective(S.cur).params.contingencyPct;
    const row = (label, key, opts) => h("div", { class: "setting-row", role: "group", "aria-label": label }, h("div", { class: "eyebrow quiet" }, label),
      h("div", { class: "optionpills" }, opts.map(([v, t, extra]) => h("button", { class: d[key] === v ? "active" : "", "aria-pressed": d[key] === v, onclick: () => { d[key] = v; renderModal(); } }, t, extra ? h("span", { class: "pct" }, " " + extra) : null))));
    const all = LMH.includes(d.complexity) && LMH.includes(d.risk) && typeof d.newLogo === "boolean" && LOCATIONS.includes(d.location);
    const preview = all ? calculate(S.cur, d) : null;
    box = h("div", { class: "modal factors", role: "dialog", "aria-modal": "true", "aria-label": "Adjusting factors" },
      h("div", { class: "eyebrow quiet" }, "BEFORE THE FULL ESTIMATE"), h("h2", null, "Adjusting factors"), h("p", { class: "small muted" }, "The choices saved with this estimate. Change one to calculate with it."),
      row("OVERALL COMPLEXITY", "complexity", LMH.map((x) => [x, x])), row("NEW LOGO CLIENT", "newLogo", [[true, "Yes"], [false, "No"]]),
      row("DEVELOPMENT TEAM LOCATION", "location", LOCATIONS.map((x) => [x, x])), row("RISK LEVEL · SETS CONTINGENCY", "risk", LMH.map((x) => [x, x, pct(cp[x], 0)])),
      h("div", { class: "setting-row derived" }, h("div", { class: "eyebrow quiet" }, "SIZE"), h("div", { class: "small" }, preview && !preview.error ? [h("b", null, preview.derived.size), h("span", { class: "muted" }, " · derived from the build hours, never chosen.")] : h("span", { class: "muted" }, "Derived from the build hours when the estimate is calculated."))),
      preview && !preview.error ? h("div", { class: "small factor-effects", "aria-live": "polite" }, h("div", null, "With these: " + money(preview.totals.revenue) + " over " + preview.derived.total_weeks + " weeks, contingency " + money(preview.totals.contingency) + ", margin " + pct(preview.totals.margin_before_contingency) + ".")) : null,
      h("div", { class: "modal-foot" }, h("button", { class: "primary", disabled: !all, onclick: () => { S.cur.deal = d; S.view = "results"; close(); changed(); window.scrollTo(0, 0); } }, "Calculate full estimate"), h("button", { class: "secondary", onclick: close }, "Cancel"),
        h("span", { class: "small muted", "aria-live": "polite" }, all ? "All four chosen." : "Choose all four.")));
  } else if (m.kind === "custom") {
    const platforms = Array.from(new Set(S.lib.map((i) => i.platform_name))).sort(), roles = Array.from(new Set(S.lib.map((i) => i.role_name))).sort();
    const f = (id, label, attrs) => h("div", null, h("label", { for: id, class: "small muted" }, label), h("input", Object.assign({ id }, attrs)));
    box = h("div", { class: "modal wide", role: "dialog", "aria-modal": "true" }, h("h2", null, "Custom line"), h("p", { class: "small muted" }, "Scope the library does not have, with its own three hour levels."),
      h("form", { onsubmit: (e) => { e.preventDefault(); const v = (id) => $(id).value.trim();
        S.cur.lines.push({ id: uid(), si_id: null, custom: true, platform: v("c-plat"), group: "Custom", name: v("c-name"), description: v("c-desc"), factor: null, role: v("c-role"), chosenRole: null,
          levels: [Number(v("c-l1")), Number(v("c-l2")), Number(v("c-l3"))], level: 2, qty: Number(v("c-qty")) || 1, adjustedHours: null, reason: "", dealAssumptions: "", offering: null });
        close(); changed(); } },
        f("c-name", "Name", { required: true }),
        h("div", { class: "two" }, h("div", null, h("label", { for: "c-plat", class: "small muted" }, "Platform"), h("select", { id: "c-plat" }, platforms.map((p) => h("option", null, p)))),
          h("div", null, h("label", { for: "c-role", class: "small muted" }, "Role"), h("select", { id: "c-role", value: "Consultant" }, roles.map((p) => h("option", null, p))))),
        h("div", { class: "two" }, f("c-l1", "Low hours", { type: "number", min: "0", step: "any", required: true }), f("c-l2", "Medium hours", { type: "number", min: "0", step: "any", required: true }), f("c-l3", "High hours", { type: "number", min: "0", step: "any", required: true }), f("c-qty", "Quantity", { type: "number", min: "0.01", step: "any", value: "1" })),
        f("c-desc", "Description", {}),
        h("div", { class: "modal-foot" }, h("button", { class: "primary", type: "submit" }, "Add line"), h("button", { class: "secondary", type: "button", onclick: close }, "Cancel"))));
  } else if (m.kind === "rules") {
    const est = S.cur, eff = effective(est);
    const inPlan = new Set((S.result && S.result.rows || []).map((r) => r.priced_as));
    const names = Object.keys(eff.rates).sort((a, b) => (inPlan.has(b) - inPlan.has(a)) || a.localeCompare(b));
    const setRate = (role, field, value) => { est.overrides.rates = est.overrides.rates || {}; est.overrides.rates[role] = Object.assign({}, eff.rates[role], est.overrides.rates[role], { [field]: Number(value) }); changed({ quiet: true }); };
    box = h("div", { class: "modal wide rules-edit", role: "dialog", "aria-modal": "true", style: "max-height:86vh;overflow:auto" }, h("h2", null, "Rules and rates for this estimate"),
      h("p", { class: "small muted" }, "The defaults are a copy of rule set " + S.rules.rule_version + " and rate card " + S.rules.rate_card_version + ". Anything you change here applies to this estimate only."),
      h("h3", null, "Rate card"),
      h("table", { class: "grid" }, h("thead", null, h("tr", null, h("th", null, "Role"), h("th", { class: "r" }, "Bill rate"), h("th", { class: "r" }, "Cost rate"), h("th", null, ""))),
        h("tbody", null, names.map((role) => { const over = est.overrides.rates && est.overrides.rates[role];
          return h("tr", { class: over ? "changed" : "" }, h("td", null, role, inPlan.has(role) ? h("span", { class: "small muted" }, " · in this plan") : null),
            h("td", { class: "r" }, h("input", { type: "number", min: "0", step: "any", "aria-label": role + " bill rate", id: "rb-" + role, value: eff.rates[role].bill, onchange: (e) => setRate(role, "bill", e.target.value) })),
            h("td", { class: "r" }, h("input", { type: "number", min: "0", step: "any", "aria-label": role + " cost rate", id: "rc-" + role, value: eff.rates[role].cost, onchange: (e) => setRate(role, "cost", e.target.value) })),
            h("td", null, over ? h("span", { class: "okbadge warn" }, "changed") : null)); }))),
      h("h3", { style: "margin-top:16px" }, "Rule set"), h("p", { class: "small muted" }, "The whole rule set as JSON: hours per week, sprint length, builder ladder, role percentages, phases, contingency, location mapping. Edit and apply."),
      h("textarea", { id: "rules-json", "aria-label": "Rule set JSON", spellcheck: "false", value: JSON.stringify(eff.params, null, 2) }),
      h("div", { class: "modal-foot" },
        h("button", { class: "primary", onclick: () => { try { est.overrides.params = JSON.parse($("rules-json").value); } catch (e) { return toast("That is not valid JSON: " + e.message, true); } const test = calculate(est, est.deal || { complexity: "Medium", risk: "Medium", newLogo: false, location: "Onshore" }); if (test && test.error) { est.overrides.params = null; return toast("Those rules cannot be applied: " + test.error, true); } close(); changed(); toast("Rules applied to this estimate."); } }, "Apply rules"),
        eff.changed ? h("button", { class: "danger-outline", onclick: () => { est.overrides = { params: null, rates: {} }; close(); changed(); toast("Back to the default rules and rates."); } }, "Reset to defaults") : null,
        h("button", { class: "secondary", onclick: () => { close(); render(); } }, "Close")));
  }
  o.append(h("div", { class: "modal-backdrop", onclick: (e) => { if (e.target === e.currentTarget) { close(); if (m.kind === "rules") render(); } } }, box));
}

/* ------------------------------------------------------------- Excel export */
async function exportExcel() {
  const est = S.cur, r = S.result;
  if (!window.XLSX) return toast("The spreadsheet library did not load.", true);
  if (!S.downloads) return toast("Saving files is not available in this view.", true);
  const wb = XLSX.utils.book_new(), sheet = (name, rows) => XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet(rows), name);
  const t = r && !r.error ? r.totals : null;
  sheet("Summary", [["Estimate", est.name], ["Client", est.client], ["Prototype", "Calculated in the Estimator prototype, not the governed application"], [],
    ...(t ? [["Complexity", r.deal.complexity], ["Risk", r.deal.risk], ["New logo", r.deal.newLogo ? "Yes" : "No"], ["Location", r.deal.location], ["Size", r.derived.size], ["Weeks", r.derived.total_weeks], [],
      ["Scope hours", t.scope_hours], ["Staffed hours", t.staffed_hours], ["Revenue", t.revenue], ["Contingency %", t.contingency_pct], ["Contingency", t.contingency], ["Revenue with contingency", t.revenue_with_contingency], ["Cost", t.cost], ["Margin", t.margin_before_contingency], ["Margin with contingency", t.margin]] : [["Not calculated yet"]])]);
  sheet("Scope", [["#", "Scope item", "Name", "Platform", "Group", "Role", "Tier", "Quantity", "Hours", "Adjusted", "Reason", "Deal assumptions", "Offering"],
    ...est.lines.map((l, i) => [i + 1, l.si_id || "Custom", l.name, l.platform, l.group, lineRole(l), LMH[l.level - 1], l.qty, lineHours(l), l.adjustedHours != null && l.adjustedHours !== "" ? "Yes" : "", l.reason || "", l.dealAssumptions || "", l.offering || ""])]);
  if (t) {
    const weeks = r.derived.total_weeks;
    sheet("Staffing plan", [["Role", "Platform", "Type", "HC", ...Array.from({ length: weeks }, (_, i) => "Wk " + (i + 1)), "Total", "Bill rate", "Revenue", "Cost rate", "Cost"],
      ...r.rows.map((row) => [row.staffing_role, row.platform_scope, row.row_type, row.headcount, ...row.weekly, row.hours, row.bill_rate, row.revenue, row.cost_rate, row.cost])]);
    sheet("Timeline", [["Phase", "Weeks", "Start week", "End week"], ...r.phases.map((p) => [p.label, p.weeks, p.start, p.end])]);
  }
  const eff = effective(est);
  sheet("Rates", [["Role", "Bill", "Cost"], ...Object.keys(eff.rates).sort().map((k) => [k, eff.rates[k].bill, eff.rates[k].cost])]);
  try { await S.downloads.save({ filename: est.name.replace(/[^\w .-]+/g, "_") + ".xlsx", data: XLSX.write(wb, { type: "array", bookType: "xlsx" }) }); }
  catch (e) { if (!e || e.code !== "declined") toast("The file could not be saved" + (e && e.code ? " (" + e.code + ")" : "") + ".", true); }
}

/* ------------------------------------------------------------- Claude panel */
/* Claude gets the whole app: it can read everything and change anything in an estimate, the
 * rules and the rates included. What it changes is applied at once and can be undone in one click. */
const brief = () => { const r = S.result; return !S.cur ? { open: false } : !r ? { calculated: false, scope_hours: S.cur.lines.reduce((s, l) => s + lineHours(l), 0), note: "Set the four deal settings with set_deal to calculate." } : r.error ? { error: r.error }
  : { calculated: true, revenue: r.totals.revenue, contingency: r.totals.contingency, revenue_with_contingency: r.totals.revenue_with_contingency, cost: r.totals.cost, margin: r.totals.margin_before_contingency, weeks: r.derived.total_weeks, size: r.derived.size, staffed_hours: r.totals.staffed_hours, scope_hours: r.totals.scope_hours, checks: r.checks.map((c) => c.code) }; };
function claudeTools(did) {
  const need = () => { if (!S.cur) throw new Error("No estimate is open. Use create_estimate or open_estimate first."); return S.cur; };
  const done = (label) => { did(label); changed(); return brief(); };
  const line = (id) => { const l = need().lines.find((x) => x.id === id); if (!l) throw new Error("No line " + id); return l; };
  const obj = (properties, required) => ({ type: "object", properties, required: required || [] });
  const str = { type: "string" }, n = { type: "number" }, bool = { type: "boolean" };
  return [
    { name: "get_state", description: "Everything about the app right now: the screen shown, the list of estimates, and the open estimate in full (its JSON document, the calculated result with rows by week, phases, lanes, checks, and the effective rules and rates).",
      execute: () => ({ screen: S.view, saved_in: Store.label, estimates: S.estimates.map((e) => ({ id: e.id, name: e.name, client: e.client, summary: e.summary })), open_estimate: S.cur, result: S.result, default_versions: { rules: S.rules.rule_version, rate_card: S.rules.rate_card_version } }) },
    { name: "search_library", description: "Search the 387 scope items. Any of: words (name, description or id), platform, offering. Returns up to `limit` (default 20) with si_id, role, the three hour levels, factor and description.",
      inputSchema: obj({ q: str, platform: str, offering: str, limit: n }),
      execute: (i) => { const q = String(i.q || "").toLowerCase().split(/\s+/).filter(Boolean);
        const hits = S.lib.filter((x) => (!i.platform || Engine.key(x.platform_name) === Engine.key(i.platform)) && (!i.offering || Engine.key(x.primary_offering_name || "") === Engine.key(i.offering)) && q.every((w) => (x.template_name + " " + (x.description || "") + " " + x.si_id + " " + x.group_name).toLowerCase().includes(w)));
        return { total: hits.length, platforms: Array.from(new Set(S.lib.map((x) => x.platform_name))), items: hits.slice(0, Number(i.limit) || 20).map((x) => ({ si_id: x.si_id, name: x.template_name, platform: x.platform_name, group: x.group_name, role: x.role_name, hours: [x.level_1_hours, x.level_2_hours, x.level_3_hours], factor: x.estimating_factor, offering: x.primary_offering_name, description: (x.description || "").slice(0, 240) })) }; } },
    { name: "create_estimate", description: "Create a new estimate and open it.", inputSchema: obj({ name: str, client: str }, ["name"]),
      execute: async (i) => { const e = await createEstimate(String(i.name), i.client ? String(i.client) : ""); did("Created “" + e.name + "”"); return { id: e.id }; } },
    { name: "open_estimate", description: "Open one of the person's estimates by id, optionally on the full estimate screen.", inputSchema: obj({ id: str, screen: { type: "string", enum: ["build", "results"] } }, ["id"]),
      execute: (i) => { openEstimate(String(i.id), i.screen); return brief(); } },
    { name: "add_lines", description: "Add library scope items to the open estimate. Each item: si_id, level (1 low, 2 medium, 3 high; default 2), qty (default 1).",
      inputSchema: obj({ items: { type: "array", items: obj({ si_id: str, level: n, qty: n }, ["si_id"]) } }, ["items"]),
      execute: (i) => { need(); const added = (i.items || []).map((x) => addLibraryLine(String(x.si_id), Number(x.level) || 2, Number(x.qty) || 1)); return Object.assign({ line_ids: added.map((l) => l.id) }, done("Added " + added.length + " line(s)")); } },
    { name: "add_custom_line", description: "Add a line the library does not have: name, platform, role, and hours for low, medium and high.",
      inputSchema: obj({ name: str, platform: str, role: str, low: n, medium: n, high: n, level: n, qty: n, description: str }, ["name", "platform", "role", "low", "medium", "high"]),
      execute: (i) => { const l = { id: uid(), si_id: null, custom: true, platform: String(i.platform), group: "Custom", name: String(i.name), description: i.description ? String(i.description) : "", factor: null, role: String(i.role), chosenRole: null, levels: [Number(i.low), Number(i.medium), Number(i.high)], level: Number(i.level) || 2, qty: Number(i.qty) || 1, adjustedHours: null, reason: "", dealAssumptions: "", offering: null };
        need().lines.push(l); return Object.assign({ line_id: l.id }, done("Added custom line “" + l.name + "”")); } },
    { name: "update_line", description: "Change a line: level (1-3), qty, role (the role it counts as), hours (an explicit override; null removes it), reason, name, deal_assumptions.",
      inputSchema: obj({ line_id: str, level: n, qty: n, role: str, hours: { type: ["number", "null"] }, reason: str, name: str, deal_assumptions: str }, ["line_id"]),
      execute: (i) => { const l = line(String(i.line_id));
        if (i.level != null) l.level = Math.min(3, Math.max(1, Number(i.level))); if (i.qty != null) l.qty = Number(i.qty); if (i.role != null) l.chosenRole = String(i.role) === l.role ? null : String(i.role);
        if ("hours" in i) l.adjustedHours = i.hours == null ? null : Number(i.hours); if (i.reason != null) l.reason = String(i.reason); if (i.name != null) l.name = String(i.name); if (i.deal_assumptions != null) l.dealAssumptions = String(i.deal_assumptions);
        return done("Updated “" + l.name + "”"); } },
    { name: "remove_lines", description: "Remove lines from the open estimate by line id.", inputSchema: obj({ line_ids: { type: "array", items: str } }, ["line_ids"]),
      execute: (i) => { const ids = new Set((i.line_ids || []).map(String)), est = need(), before = est.lines.length; est.lines = est.lines.filter((l) => !ids.has(l.id)); return done("Removed " + (before - est.lines.length) + " line(s)"); } },
    { name: "set_deal", description: "Set the deal settings and calculate: complexity and risk (Low, Medium, High), new_logo (boolean), location (Onshore, Nearshore, Offshore), include_contingency (boolean), name, client. Send only what changes; the first calculation needs all four settings.",
      inputSchema: obj({ complexity: { type: "string", enum: LMH }, risk: { type: "string", enum: LMH }, new_logo: bool, location: { type: "string", enum: LOCATIONS }, include_contingency: bool, name: str, client: str }),
      execute: (i) => { const est = need(), d = Object.assign({}, est.deal || {});
        if (i.complexity) d.complexity = i.complexity; if (i.risk) d.risk = i.risk; if (typeof i.new_logo === "boolean") d.newLogo = i.new_logo; if (i.location) d.location = i.location;
        if (typeof i.include_contingency === "boolean") est.includeContingency = i.include_contingency; if (i.name) est.name = String(i.name); if (i.client != null) est.client = String(i.client);
        if (LMH.includes(d.complexity) && LMH.includes(d.risk) && typeof d.newLogo === "boolean" && LOCATIONS.includes(d.location)) est.deal = d;
        else if (Object.keys(d).length) return Object.assign({ not_calculated: "All four of complexity, risk, new_logo and location are needed.", have: d }, (changed(), {}));
        return done("Updated the deal settings"); } },
    { name: "compare", description: "What the open estimate would be with other deal settings, saving nothing. Returns the totals for each option given.",
      inputSchema: obj({ options: { type: "array", items: obj({ complexity: str, risk: str, new_logo: bool, location: str }) } }, ["options"]),
      execute: (i) => { const est = need(); if (!est.deal) throw new Error("Calculate the estimate first with set_deal.");
        return (i.options || []).map((o) => { const d = Object.assign({}, est.deal, o.complexity && { complexity: o.complexity }, o.risk && { risk: o.risk }, typeof o.new_logo === "boolean" && { newLogo: o.new_logo }, o.location && { location: o.location }); const r = calculate(est, d);
          return { deal: d, revenue: r.totals.revenue, contingency: r.totals.contingency, cost: r.totals.cost, margin: r.totals.margin_before_contingency, weeks: r.derived.total_weeks, staffed_hours: r.totals.staffed_hours }; }); } },
    { name: "set_staffing", description: "Change the staffing plan by hand: set `hours` a week on the row `row_key` for weeks from_week to to_week (inclusive). clear true removes every hand adjustment (or only that row's when row_key is given).",
      inputSchema: obj({ row_key: str, from_week: n, to_week: n, hours: n, clear: bool }),
      execute: (i) => { const est = need(); if (!S.result || S.result.error) throw new Error("Calculate the estimate first.");
        if (i.clear) { est.adjustments = i.row_key ? est.adjustments.filter((a) => a.row_key !== String(i.row_key)) : []; return done("Cleared staffing adjustments"); }
        const row = S.result.rows.find((r) => r.row_key === String(i.row_key)); if (!row) throw new Error("No row " + i.row_key + ". Rows: " + S.result.rows.map((r) => r.row_key).join(", "));
        const from = Math.max(1, Number(i.from_week) || 1), to = Math.min(S.result.derived.total_weeks, Number(i.to_week) || from);
        for (let w = from; w <= to; w++) setAdjustment(row.row_key, w, Number(i.hours));
        return done("Adjusted " + row.staffing_role + ", weeks " + from + "–" + to); } },
    { name: "set_rules", description: "Change the rules or rates for the open estimate only. rule_changes: [{path, value}] with dotted paths into the rule set (e.g. ratioRoles.projectManagerPct, contingencyPct.High, time.hoursPerFteWeek, phases.postGoLiveWeeks). rate_changes: [{role, bill, cost}]. reset true returns to the defaults.",
      inputSchema: obj({ rule_changes: { type: "array", items: obj({ path: str, value: {} }, ["path", "value"]) }, rate_changes: { type: "array", items: obj({ role: str, bill: n, cost: n }, ["role"]) }, reset: bool }),
      execute: (i) => { const est = need(), eff = effective(est), keep = clone(est.overrides);
        if (i.reset) est.overrides = { params: null, rates: {} };
        if (i.rule_changes && i.rule_changes.length) { const p = clone(effective(est).params); for (const c of i.rule_changes) setPath(p, c.path, c.value); est.overrides.params = p; }
        for (const c of i.rate_changes || []) { const base = eff.rates[c.role] || { bill: 0, cost: 0 }; est.overrides.rates[c.role] = { bill: c.bill != null ? Number(c.bill) : base.bill, cost: c.cost != null ? Number(c.cost) : base.cost }; }
        const test = calculate(est, est.deal || { complexity: "Medium", risk: "Medium", newLogo: false, location: "Onshore" });
        if (test && test.error) { est.overrides = keep; throw new Error("Those rules cannot be applied: " + test.error); }
        return done("Changed the rules or rates for this estimate"); } },
    { name: "show", description: "Show a screen: home, build (scope) or results (full estimate).", inputSchema: obj({ screen: { type: "string", enum: ["home", "build", "results"] } }, ["screen"]),
      execute: (i) => { S.view = i.screen === "home" || S.cur ? i.screen : "home"; render(); return { ok: true }; } },
  ];
}
const FRAME = "You are Claude, working with someone inside their Zennify Estimator: an app for scoping and pricing Salesforce services work, published as a Claude artifact. " +
  "Be yourself. Answer whatever they ask, reason about their estimate as a thoughtful colleague would, and use Markdown when it helps. " +
  "You also have tools that act on the app directly: read everything (get_state), search the scope library, create and open estimates, add, change and remove lines, set the deal, compare options, change the staffing plan week by week, and change the rules and rates for an estimate. " +
  "Use them freely when the person wants something done; what you change shows on their screen at once and they can undo it. " +
  "The figures are calculated from the lines, the deal settings, the rule set and the rate card, so to change a number, change what it comes from, and say what you changed. " +
  "This is a prototype, separate from the governed Estimator.";
async function askClaude(text) {
  const c = S.chat; if (c.busy || !c.sample || !text.trim()) return;
  c.msgs.push({ role: "user", content: text.trim() });
  const live = { role: "assistant", content: "", pending: true }; c.msgs.push(live);
  c.busy = true; c.ctl = new AbortController(); c.undo = S.cur ? { id: S.cur.id, doc: clone(S.cur), used: false } : null;
  renderChat();
  const turns = c.msgs.filter((m) => (m.role === "user" || m.role === "assistant") && !m.pending && m.content).slice(-16).map((m) => ({ role: m.role, content: m.content }));
  while (turns.length && turns[0].role !== "user") turns.shift();
  let wrote = false;
  const did = (label) => { wrote = true; c.msgs.splice(c.msgs.indexOf(live), 0, { role: "did", content: label }); renderChat(); };
  let tools = c.limits && c.limits.tools ? claudeTools(did) : undefined;
  if (tools && c.limits.tools.maxCount && tools.length > c.limits.tools.maxCount) tools = tools.slice(0, c.limits.tools.maxCount);
  const where = "Right now: screen " + S.view + (S.cur ? ", open estimate “" + S.cur.name + "” (" + S.cur.lines.length + " lines, " + JSON.stringify(brief()) + ")" : ", no estimate open") + ". " + (tools ? "" : "In this view you have no tools, so advise only.");
  try {
    const out = await c.sample([{ role: "user", content: FRAME + "\n\n" + where }, ...turns], { cache: false, signal: c.ctl.signal, tools,
      onText: ({ text: t }) => { live.content = t; const n = $("cx-live"); if (n) { n.replaceChildren(...markdown(t)); n.scrollIntoView({ block: "end" }); } } });
    live.content = out.text; live.pending = false;
  } catch (e) {
    live.pending = false; if (e && e.text) live.content = e.text; else c.msgs.splice(c.msgs.indexOf(live), 1);
    const copy = { not_granted: "Claude is not allowed for this page. Allow it when asked.", sampling_disabled: "Claude is not available for this account.", rate_limited: "Claude is busy or you have reached a usage limit. Try again in a moment.", session_expired: "Sign in to Claude again, then resend.", refused: "Claude declined that request.", prompt_too_large: "That is too much for one message." };
    if (!e || e.code !== "cancelled") c.msgs.push({ role: "error", content: copy[e && e.code] || "Claude could not finish. Send again to retry." });
  }
  c.busy = false; if (!wrote) c.undo = null;
  renderChat();
}
/* A small, safe Markdown renderer: paragraphs, lists, headings, bold and code. Text only, never HTML. */
function markdown(text) {
  const inline = (s) => { const out = []; let rest = s, m;
    while ((m = /(\*\*([^*]+)\*\*|`([^`]+)`)/.exec(rest))) { if (m.index) out.push(rest.slice(0, m.index)); out.push(m[2] ? h("b", null, m[2]) : h("code", null, m[3])); rest = rest.slice(m.index + m[0].length); }
    if (rest) out.push(rest); return out; };
  const blocks = []; let list = null;
  for (const raw of String(text).split("\n")) {
    const line = raw.trimEnd(), bullet = /^\s*([-*•]|\d+[.)])\s+(.*)$/.exec(line), head = /^#{1,6}\s+(.*)$/.exec(line);
    if (bullet) { const ordered = /\d/.test(bullet[1]); if (!list || list.ordered !== ordered) { list = { ordered, el: h(ordered ? "ol" : "ul") }; blocks.push(list.el); } list.el.append(h("li", null, inline(bullet[2]))); continue; }
    list = null;
    if (!line.trim()) continue;
    blocks.push(head ? h("h4", null, inline(head[1])) : h("p", null, inline(line)));
  }
  return blocks;
}
function chatDock() {
  const c = S.chat;
  return h("div", { id: "cx" }, h("div", { class: "cx-bar" }, c.sample ? h("button", { class: "cx-open", "aria-expanded": c.open, onclick: () => { c.open = !c.open; renderChat(); } }, c.open ? "Close Claude" : "Ask Claude") : null), c.open ? chatPanel() : null);
}
function renderChat() { const old = $("cx"); if (old) old.replaceWith(chatDock()); const end = document.querySelector(".cx-msgs"); if (end) end.scrollTop = end.scrollHeight; }
function chatPanel() {
  const c = S.chat;
  const ideas = S.cur ? ["Where is this estimate heaviest, and what would you trim?", "Compare Onshore, Nearshore and Offshore for this estimate.", "Add what a Data Cloud foundation with two source systems needs."]
    : ["Start an estimate for an Agentforce pilot at a regional bank and draft the scope.", "What can you do in this app?"];
  return h("aside", { class: "cx-panel", "aria-label": "Claude" },
    h("header", null, h("b", null, "Claude"),
      c.undo && !c.busy ? h("button", { class: "secondary compact", onclick: () => { const u = c.undo; c.undo = null; if (S.cur && S.cur.id === u.id) { S.cur = u.doc; changed(); toast("Claude's last changes were undone."); } renderChat(); } }, "Undo Claude's changes") : null,
      c.msgs.length ? h("button", { class: "linklike", onclick: () => { c.msgs = []; c.undo = null; renderChat(); } }, "New chat") : null),
    h("div", { class: "cx-msgs" },
      !c.msgs.length ? [h("div", { class: "small muted" }, "Ask anything, or tell Claude what to do with the estimate. It can change lines, settings, staffing, rules and rates, and you can undo it."), ideas.map((t) => h("button", { class: "cx-idea", onclick: () => askClaude(t) }, t))] : null,
      c.msgs.map((m) => m.role === "assistant" ? h("div", { class: "cx-msg assistant", id: m.pending ? "cx-live" : null }, m.content ? markdown(m.content) : h("p", { class: "muted" }, "Thinking…"))
        : h("div", { class: "cx-msg " + (m.role === "did" ? "did" : m.role) }, (m.role === "did" ? "✓ " : "") + m.content))),
    h("form", { onsubmit: (e) => { e.preventDefault(); const b = $("cx-box"), t = b.value; b.value = ""; askClaude(t); } },
      h("textarea", { id: "cx-box", "aria-label": "Message Claude", placeholder: "Message Claude", onkeydown: (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.target.form.requestSubmit(); } } }),
      c.busy ? h("button", { type: "button", class: "secondary", onclick: () => c.ctl && c.ctl.abort() }, "Stop") : h("button", { type: "submit", class: "primary" }, "Send")));
}

/* --------------------------------------------------------------------- boot */
(async function boot() {
  try {
    const [lib, rules] = await Promise.all([fetch("library.json").then((r) => r.json()), fetch("rules.json").then((r) => r.json())]);
    S.lib = lib; S.byId = new Map(lib.map((i) => [i.si_id, i])); S.rules = rules;
  } catch (e) {
    $("root").replaceChildren(h("div", { class: "landing loading" }, "The scope library or the rules could not be loaded. Reload the page."));
    return;
  }
  await Store.init();
  S.ready = true;
  Store.subscribe((list) => {
    S.estimates = list;
    if (S.view === "home") render();
  });
  render();
  const claude = window.claude && window.claude.use ? window.claude : null;
  if (claude) {
    claude.use("downloads").then((d) => { S.downloads = d; });
    claude.use("sample").then(async (s) => { S.chat.sample = s; if (s) S.chat.limits = await s.limits().catch(() => null); renderChat(); });
  }
})();
