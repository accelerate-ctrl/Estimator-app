/** Refining an estimate freely (PLAN.md §56).
 *
 * A refinement is a person's own working copy of one revision: its lines, deal settings, rules and
 * rates, all of them changeable, calculated here in the page by a port of the engine
 * (./engine.js, held to the governed engine's golden vectors by prototype/tests). It is saved, whole,
 * to the Estimator's database on Google Cloud through /api/prototype/estimates, in a table nothing
 * governed reads. The revision it started from is never written to: the application carries on
 * exactly as it was.
 *
 * This module is the state and the operations. RefineLayer.tsx draws it and the Claude panel
 * changes it through the same `change()`.
 */
import Decimal from "decimal.js";
import { api } from "../api";
import { DEFAULT_RULES } from "./defaults";

(globalThis as any).Decimal = Decimal;
// engine.js is plain JavaScript that publishes itself as globalThis.EstimatorEngine once Decimal is there
const engineReady = import("./engine.js" as any).then(() => (globalThis as any).EstimatorEngine);

export type RefLine = { id: string; name: string; platform: string; role: string; hours: number; baseHours: number | null; baseRole: string | null; added?: boolean };
export type Deal = { complexity: string; risk: string; newLogo: boolean; location: string };
export type RefDoc = {
  id: string; kind: "refinement"; revision_id: string; estimate_id: string; name: string; client: string | null; updatedAt: string;
  deal: Deal; includeContingency: boolean; lines: RefLine[]; adjustments: { row_key: string; week_no: number; hours: number }[];
  overrides: { params: any | null; rates: Record<string, { bill: number; cost: number }> }; notes: string;
  governed: any; summary?: any;
};
export type Op =
  | { op: "set_line"; line_id: string; hours?: number; role?: string; platform?: string; name?: string }
  | { op: "add_line"; name: string; platform: string; role: string; hours: number }
  | { op: "remove_line"; line_id: string }
  | { op: "set_deal"; complexity?: string; risk?: string; new_logo?: boolean; location?: string; include_contingency?: boolean }
  | { op: "set_rate"; role: string; bill?: number; cost?: number }
  | { op: "set_rule"; path: string; value: any }
  | { op: "set_rules"; params: any }
  | { op: "set_staffing"; row_key: string; from_week: number; to_week?: number; hours: number }
  | { op: "clear_staffing"; row_key?: string }
  | { op: "note"; text: string }
  | { op: "reset" };

export type RefState = { open: boolean; loading: boolean; error: string | null; doc: RefDoc | null; base: { params: any; rates: Record<string, { bill: number; cost: number }>; source: string } | null;
  result: any; save: "saved" | "saving" | "failed" | "idle"; saveError: string | null; savedAt: number | null };

let state: RefState = { open: false, loading: false, error: null, doc: null, base: null, result: null, save: "idle", saveError: null, savedAt: null };
const listeners = new Set<(s: RefState) => void>();
const set = (patch: Partial<RefState>) => { state = { ...state, ...patch }; listeners.forEach((f) => f(state)); };
export const getRefine = () => state;
export function onRefine(fn: (s: RefState) => void) { listeners.add(fn); fn(state); return () => { listeners.delete(fn); }; }

const clone = <T,>(x: T): T => JSON.parse(JSON.stringify(x));
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `id-${Date.now()}-${Math.random().toString(16).slice(2)}`);

export function effective(doc: RefDoc, base = state.base!) {
  return { params: doc.overrides.params ?? base.params, rates: { ...base.rates, ...doc.overrides.rates } };
}

async function calculate(doc: RefDoc) {
  const Engine = await engineReady;
  const { params, rates } = effective(doc);
  try {
    const raw = Engine.run(doc.lines.map((l, i) => ({ id: l.id, line_no: i + 1, platform: l.platform, role: l.role, hours: l.hours })),
      doc.deal, params, rates);
    Engine.applyAdjustments(raw, doc.adjustments, params);
    return Engine.plain(raw);
  } catch (e: any) {
    return { error: String(e?.message ?? e) };
  }
}

/** The rule set and rate card to start from: the live ones when this person may read them, else the
 * bundled copy with the rates this revision's own plan shows laid over it. */
async function baseRules(rev: any) {
  try {
    const [rules, card] = await Promise.all([api.get("/api/admin/estimating/rules"), api.get("/api/admin/estimating/rate-cards")]);
    const rates: Record<string, { bill: number; cost: number }> = {};
    for (const r of card.active.rates) rates[r.staffing_role] = { bill: Number(r.bill_rate), cost: Number(r.cost_rate) };
    return { params: rules.active.params, rates, source: `rule set ${rules.active.rule_version}, rate card ${card.active.rate_card_version}` };
  } catch {
    const rates = clone(DEFAULT_RULES.rates);
    for (const row of rev.full_estimate?.rows ?? []) {
      if (row.priced_as && row.bill_rate != null) rates[row.priced_as] = { bill: Number(row.bill_rate), cost: row.cost_rate != null ? Number(row.cost_rate) : rates[row.priced_as]?.cost ?? 0 };
    }
    return { params: clone(DEFAULT_RULES.params), rates, source: "a copy of the rule set and rate card" };
  }
}

function fromRevision(rev: any, est: any): RefDoc {
  const t = rev.full_estimate?.totals;
  return {
    id: `refine-${rev.revision_id}`, kind: "refinement", revision_id: rev.revision_id, estimate_id: rev.estimate_id,
    name: est?.estimate_name ?? "Estimate", client: est?.client_name ?? null, updatedAt: new Date().toISOString(),
    deal: { complexity: rev.overall_complexity ?? "Medium", risk: rev.risk_level ?? "Medium", newLogo: !!rev.new_logo, location: rev.delivery_location ?? "Onshore" },
    includeContingency: !!rev.include_contingency,
    lines: (rev.lines ?? []).map((l: any) => ({ id: l.line_id, name: l.name_used ?? l.snap_template_name, platform: l.snap_platform, role: l.role_used ?? l.snap_role,
      hours: Number(l.current_hours ?? 0), baseHours: Number(l.current_hours ?? 0), baseRole: l.role_used ?? l.snap_role })),
    adjustments: (rev.staffing_adjustments ?? []).map((a: any) => ({ row_key: a.row_key, week_no: a.week_no, hours: Number(a.hours) })),
    overrides: { params: null, rates: {} }, notes: "",
    governed: t ? { revenue: t.revenue, revenue_with_contingency: t.revenue_with_contingency, cost: t.cost ?? null, margin: t.margin_before_contingency ?? null,
      staffed_hours: t.staffed_hours, weeks: rev.full_estimate.derived?.total_weeks, rule_version: rev.rule_version, rate_card_version: rev.rate_card_version } : null,
  };
}

let saveTimer: number | undefined;
function commit(doc: RefDoc, result: any) {
  doc.updatedAt = new Date().toISOString();
  doc.summary = result && !result.error ? { revenue: result.totals.revenue, revenue_with_contingency: result.totals.revenue_with_contingency, cost: result.totals.cost,
    margin: result.totals.margin_before_contingency, staffed_hours: result.totals.staffed_hours, weeks: result.derived.total_weeks } : null;
  set({ doc, result, save: "saving" });
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(async () => {
    try { await api.put(`/api/prototype/estimates/${doc.id}`, { body: doc }); set({ save: "saved", saveError: null, savedAt: Date.now() }); }
    catch (e: any) { set({ save: "failed", saveError: e?.message ?? "The refinement could not be saved." }); }
  }, 700);
}

export async function openRefine(revisionId: string) {
  set({ open: true, loading: true, error: null, doc: null, result: null, save: "idle", saveError: null });
  try {
    const rev = await api.get(`/api/revisions/${revisionId}`);
    const [est, base, saved] = await Promise.all([
      api.get(`/api/estimates/${rev.estimate_id}`).catch(() => null), baseRules(rev),
      api.get("/api/prototype/estimates").then((r: any) => (r?.estimates ?? []).find((d: any) => d.doc_id === `refine-${revisionId}`)?.body ?? null).catch(() => null)]);
    const fresh = fromRevision(rev, est);
    const doc: RefDoc = saved ? { ...fresh, ...saved, governed: fresh.governed } : fresh;
    state = { ...state, base };
    set({ loading: false, doc, base, result: await calculate(doc), save: saved ? "saved" : "idle", savedAt: saved ? Date.parse(saved.updatedAt) || null : null });
  } catch (e: any) {
    set({ loading: false, error: e?.message ?? "The estimate could not be opened for refining." });
  }
}
export function closeRefine() { set({ open: false }); }

function setPath(obj: any, path: string, value: any) {
  const parts = path.split("."); let node = obj;
  for (const p of parts.slice(0, -1)) { if (node[p] == null || typeof node[p] !== "object") node[p] = {}; node = node[p]; }
  node[parts[parts.length - 1]] = value;
}

/** Apply changes to the open refinement, recalculate and save. Rules that cannot be applied are refused whole. */
export async function change(ops: Op[]): Promise<{ ok: true; summary: any } | { ok: false; error: string }> {
  if (!state.doc || !state.base) return { ok: false, error: "No refinement is open." };
  const doc = clone(state.doc); const base = state.base;
  for (const o of ops) {
    if (o.op === "set_line") {
      const l = doc.lines.find((x) => x.id === o.line_id); if (!l) return { ok: false, error: `No line ${o.line_id}.` };
      if (o.hours != null) l.hours = Math.max(0, Number(o.hours)); if (o.role != null) l.role = o.role; if (o.platform != null) l.platform = o.platform; if (o.name != null) l.name = o.name;
    } else if (o.op === "add_line") doc.lines.push({ id: newId(), name: o.name, platform: o.platform, role: o.role, hours: Math.max(0, Number(o.hours)), baseHours: null, baseRole: null, added: true });
    else if (o.op === "remove_line") doc.lines = doc.lines.filter((x) => x.id !== o.line_id);
    else if (o.op === "set_deal") {
      if (o.complexity) doc.deal.complexity = o.complexity; if (o.risk) doc.deal.risk = o.risk; if (typeof o.new_logo === "boolean") doc.deal.newLogo = o.new_logo;
      if (o.location) doc.deal.location = o.location; if (typeof o.include_contingency === "boolean") doc.includeContingency = o.include_contingency;
    } else if (o.op === "set_rate") {
      const now = { ...base.rates, ...doc.overrides.rates }[o.role] ?? { bill: 0, cost: 0 };
      doc.overrides.rates[o.role] = { bill: o.bill != null ? Number(o.bill) : now.bill, cost: o.cost != null ? Number(o.cost) : now.cost };
    } else if (o.op === "set_rule") { const p = clone(doc.overrides.params ?? base.params); setPath(p, o.path, o.value); doc.overrides.params = p; }
    else if (o.op === "set_rules") doc.overrides.params = o.params;
    else if (o.op === "set_staffing") {
      const from = Math.max(1, Number(o.from_week)), to = Number(o.to_week ?? o.from_week);
      for (let w = from; w <= to; w++) { doc.adjustments = doc.adjustments.filter((a) => !(a.row_key === o.row_key && a.week_no === w)); doc.adjustments.push({ row_key: o.row_key, week_no: w, hours: Math.max(0, Number(o.hours)) }); }
    } else if (o.op === "clear_staffing") doc.adjustments = o.row_key ? doc.adjustments.filter((a) => a.row_key !== o.row_key) : [];
    else if (o.op === "note") doc.notes = o.text;
    else if (o.op === "reset") { doc.overrides = { params: null, rates: {} }; doc.adjustments = []; doc.lines = doc.lines.filter((l) => !l.added).map((l) => ({ ...l, hours: l.baseHours ?? l.hours, role: l.baseRole ?? l.role })); }
  }
  const result = await calculate(doc);
  if (result.error) return { ok: false, error: `That cannot be calculated: ${result.error}` };
  commit(doc, result);
  return { ok: true, summary: doc.summary };
}
