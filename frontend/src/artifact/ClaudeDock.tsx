/** Claude, beside the application.
 *
 * An ordinary conversation with Claude, on the person's own Claude account, that can also act.
 * Claude is not handed a script: it is told where it is and given the means to do what a person
 * at this screen could do.
 *
 *   - the application itself: any request to its API (`estimator_api`), as the person, with their
 *     roles; reading what is on screen; going to another screen;
 *   - the refinement space (./refine): a working copy of an estimate where hours, roles, the deal,
 *     the staffing plan, the rates and the rules can all be changed and are saved to Google Cloud
 *     without touching the estimate it came from.
 *
 * Nothing is confined to a list of named actions. What the server refuses a person, it refuses here.
 */
import { useEffect, useRef, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { SERVER, api, getMcp, lastLocalWrite, onSync, refreshNow, refreshScreens, type SyncState } from "./api";
import { asContext, readAttachment, type Attachment } from "./attachments";
import { change, closeRefine, effective, getRefine, onRefine, openRefine, type Op, type RefState } from "./refine/store";
import { TOOLS } from "./tools";

/** `context` is what Claude reads with a turn beyond what the bubble shows: the text of its attachments. */
type Msg = { role: "user" | "assistant" | "did" | "error"; content: string; pending?: boolean; context?: string; files?: string[] };

function savedChat(): Msg[] {
  try { const kept = JSON.parse(window.localStorage.getItem("estimator-claude-chat") ?? "[]"); return Array.isArray(kept) ? kept.filter((m: any) => m && typeof m.content === "string" && !m.pending) : []; } catch { return []; }
}

/** What one conversation may carry in attachment text; the oldest attachments are dropped first. */
const CONTEXT_BUDGET = 180_000;

/** What Claude is told at the start of every turn. It is written to make Claude the colleague it is in
 * claude.ai: one that talks the work through, shows its thinking and checks before it commits, and not an
 * agent that runs to completion on the first message. The tools are there for when the person wants
 * something done; they are not the point of the conversation. */
const FRAME =
  "You are Claude, in a conversation with someone inside the Zennify Estimator: the company's application for scoping and pricing Salesforce services work, running as a Claude artifact. " +
  "Behave exactly as you would in a normal Claude conversation: be yourself, answer what is asked, think out loud when that helps, disagree when you see a problem, and use Markdown (tables for scope, short lists for options). " +
  "This is a working session between two people who will go back and forth, not a job to finish in one go.\n\n" +
  "You can also act on the application, through tools: `look` shows what is on their screen; `library` lists scope items; `estimate` reads an estimate compactly; `compare_options` shows what other deal settings would give without changing anything; `build_estimate` creates or extends an estimate and calculates it; `estimator_api` makes any request to the application's own API as them (`api_routes` lists routes); `go_to` shows a screen; the `refine_*` tools open and change a free working copy of an estimate. " +
  "Use a tool to read whenever reading helps you answer well. Changing something is different: change things when they ask for a change, and not before.\n\n" +
  "HOW TO WORK ON AN ESTIMATE WITH THEM.\n" +
  "1. When they describe work or attach scoping material (attachments arrive as <attachment> blocks or images), first understand it. Read the library for the platforms involved, then come back with a proposal, in the conversation: a short statement of what you understand is being asked for; a table of the scope lines you would include (scope item id and name, level, quantity, hours, and one line on why); the deal settings you would choose and why; your assumptions; and the questions whose answers would change the scope. Then stop and let them respond. Do not create anything yet.\n" +
  "2. Refine the proposal with them for as many turns as it takes. They may add, remove, resize or question lines; adjust the proposal and show what changed.\n" +
  "3. Build when they say to (\"go ahead\", \"build it\", \"looks good\") or when their first message plainly asks you to just build it. Build in one `build_estimate` call, record each assumption on the line it affects (`assumptions`), then report the price, weeks and margin and what you would look at next.\n" +
  "4. After that, keep iterating as they ask. A specific instruction (\"make the integration line high\", \"drop the hypercare\", \"try offshore\") is a go-ahead in itself: do it and say what changed, with the before and after figures. An open question (\"is this too expensive?\", \"what would you cut?\") is a question: answer it with options and figures, and change nothing until they pick.\n\n" +
  "ACCURACY. A library item's hours come from the library; never invent or adjust them silently. Choose level (1 low, 2 medium, 3 high) from the complexity the material shows and quantity from the item's estimating factor (for a factor such as '# of Integrations' the quantity is that count; for 'Fixed Estimate' it is 1). Use a custom line only for work no library item covers, and say that it is custom. " +
  "The timeline, staffing, price and margin are calculated by the server from the published rules and rate card; quote the figures a tool returned, never your own arithmetic. If you have not calculated, say the figure is not known yet. " +
  "When something is missing or ambiguous, say so and ask; do not fill the gap quietly.\n\n" +
  "BEYOND THE RULES. The estimate in the application is governed. When they want different rates, different rules, or hours and staffing set by hand, use the refinement space (`refine_open`, then `refine_change`): a working copy saved to Google Cloud that leaves the governed estimate unchanged. Say that this is what you are doing.\n\n" +
  "OTHER PLATFORMS. The person may have connected other tools to Claude (for example Google Drive, Google Sheets, Gamma, Exa). `connectors` lists the ones this page may use and their tools, `connector_tool_schema` gives a tool's arguments, and `connector_call` uses one. Reading through them is fine whenever it helps (finding the scoping document in Drive, looking the client up). Creating or changing something outside the Estimator (a sheet, a deck, a file) happens only when they ask for it.\n\n" +
  "HOW IT WAS CALCULATED. When they ask why a figure is what it is, call `estimate` with explain true: the application's own account of the size, the timeline, each role and the price comes back. Explain from that, not from memory.\n\n" +
  "When the application refuses something, tell them what it said.";

/** Which model answers. "inherit" is the model the person is using in Claude itself, where the app tells
 * the page; the others are tiers. Nothing here is an API model id or an API key: every answer is drawn from
 * the person's own Claude plan. */
const TIERS: [string, string][] = [["inherit", "Same model as my Claude chat"], ["complex", "Most capable"], ["default", "Balanced"], ["quick", "Fastest"]];
const TIER_WORDS: Record<string, string> = { complex: "most capable tier", default: "balanced tier", quick: "fastest tier" };
const savedTier = () => { try { return window.localStorage.getItem("estimator-claude-tier"); } catch { return null; } };

const SAMPLE_COPY: Record<string, string> = {
  not_granted: "Claude is not allowed for this page. Allow it when asked.",
  sampling_disabled: "Claude is not available for this account.",
  rate_limited: "Claude is busy or you have reached a usage limit. Try again in a moment.",
  session_expired: "Sign in to Claude again, then resend.",
  refused: "Claude declined that request.",
  prompt_too_large: "That is too much for one message.",
};

/* A small, safe Markdown renderer: paragraphs, lists, headings, bold and code. React elements only. */
function inline(text: string, key: string): ReactNode[] {
  const out: ReactNode[] = []; let rest = text, n = 0, m: RegExpExecArray | null;
  while ((m = /(\*\*([^*]+)\*\*|`([^`]+)`)/.exec(rest))) {
    if (m.index) out.push(rest.slice(0, m.index));
    out.push(m[2] ? <b key={`${key}b${n++}`}>{m[2]}</b> : <code key={`${key}c${n++}`}>{m[3]}</code>);
    rest = rest.slice(m.index + m[0].length);
  }
  if (rest) out.push(rest);
  return out;
}
function Markdown({ text }: { text: string }) {
  const blocks: ReactNode[] = []; let items: ReactNode[] = [], ordered = false;
  let rows: string[][] = [];
  const table = (k: number) => { if (rows.length) { const [head, ...body] = rows; rows = [];
    blocks.push(<div className="cx-table" key={`t${k}`}><table><thead><tr>{head.map((c, j) => <th key={j}>{inline(c, `th${k}-${j}`)}</th>)}</tr></thead>
      <tbody>{body.map((r, n) => <tr key={n}>{r.map((c, j) => <td key={j}>{inline(c, `td${k}-${n}-${j}`)}</td>)}</tr>)}</tbody></table></div>); } };
  const flush = () => { if (items.length) { blocks.push(ordered ? <ol key={`l${blocks.length}`}>{items}</ol> : <ul key={`l${blocks.length}`}>{items}</ul>); items = []; } };
  text.split("\n").forEach((raw, i) => {
    const line = raw.trimEnd(), bullet = /^\s*([-*•]|\d+[.)])\s+(.*)$/.exec(line), head = /^#{1,6}\s+(.*)$/.exec(line);
    if (/^\s*\|.*\|\s*$/.test(line)) {                       // a table row; the |---| rule under the header is dropped
      flush();
      if (!/^\s*\|[\s:|-]+\|\s*$/.test(line)) rows.push(line.trim().slice(1, -1).split("|").map((c) => c.trim()));
      return;
    }
    table(i);
    if (bullet) { const isOrdered = /\d/.test(bullet[1]); if (items.length && isOrdered !== ordered) flush(); ordered = isOrdered; items.push(<li key={i}>{inline(bullet[2], `i${i}`)}</li>); return; }
    flush();
    if (!line.trim()) return;
    blocks.push(head ? <h4 key={i}>{inline(head[1], `h${i}`)}</h4> : <p key={i}>{inline(line, `p${i}`)}</p>);
  });
  flush(); table(-1);
  return <>{blocks}</>;
}

const short = (value: any, limit = 24000) => { const text = JSON.stringify(value); return text.length <= limit ? value : { truncated: true, note: `The answer is ${text.length} characters; this is the start. Ask for less (a narrower route, a limit) to see the rest.`, start: text.slice(0, limit) }; };

export default function ClaudeDock({ sample, desktop }: { sample: any; desktop?: any }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>(savedChat);
  const [follow, setFollow] = useState<boolean>(() => { try { return window.localStorage.getItem("estimator-follow") === "1"; } catch { return false; } });
  const [followed, setFollowed] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [sync, setSync] = useState<SyncState>({ at: null, error: null });
  const [limits, setLimits] = useState<any>(null);
  const [refine, setRefine] = useState<RefState>(getRefine());
  const [attached, setAttached] = useState<Attachment[]>([]);
  const [reading, setReading] = useState(0);
  const [install, setInstall] = useState<"available" | "installed" | null>(null);
  const [tier, setTier] = useState<string>(savedTier() ?? "inherit");
  const [answeredBy, setAnsweredBy] = useState<string | null>(null);
  const picker = useRef<HTMLInputElement | null>(null);
  const ctl = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const log = useRef<Msg[]>([]);
  log.current = msgs;

  useEffect(() => onSync(setSync), []);
  useEffect(() => onRefine(setRefine), []);
  useEffect(() => { if (sample) sample.limits().then(setLimits).catch(() => setLimits(null)); }, [sample]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, open]);
  useEffect(() => { closeRefine(); }, [pathname]);
  // the conversation is kept in this browser, so closing the page or the desktop app does not lose it
  useEffect(() => { if (busy) return; try { const keep = msgs.filter((m) => !m.pending).slice(-60); let text = JSON.stringify(keep);
    if (text.length > 1_500_000) text = JSON.stringify(keep.map((m) => (m.context ? { ...m, context: undefined } : m)));
    window.localStorage.setItem("estimator-claude-chat", text); } catch { /* not kept */ } }, [msgs, busy]);

  /* FOLLOW MODE. The person talks to Claude in the ordinary Claude chat, with the Estimator connector; Claude
   * changes estimates there; this page, open beside the chat or as the desktop app, goes to whatever changed.
   * It reads the list of the person's estimates every 15 seconds and compares it with the last reading. A
   * change this page made itself (within the last 10 seconds) is not followed: the person is already there. */
  const seen = useRef<Map<string, string> | null>(null);
  useEffect(() => {
    if (!follow) { seen.current = null; return; }
    let live = true;
    const read = async () => {
      if (document.visibilityState !== "visible") return;
      let list: any[]; try { list = (await api.get("/api/estimates")).estimates ?? []; } catch { return; }
      if (!live) return;
      const now = new Map<string, string>(list.map((e: any) => [e.estimate_id, JSON.stringify([e.estimate_name, e.client_name, e.updated_at, e.status, e.latest_revision_id, e.latest_revision_status, e.scope_hours, e.revenue, e.staffed_hours, e.total_weeks, e.calculation_stale, e.include_contingency, e.adjusted])]));
      const before = seen.current; seen.current = now;
      if (!before || Date.now() - lastLocalWrite() < 10000) return;
      const changed = list.filter((e: any) => before.get(e.estimate_id) !== now.get(e.estimate_id));
      if (!changed.length) return;
      const e = changed.sort((x: any, y: any) => String(y.updated_at).localeCompare(String(x.updated_at)))[0];
      const to = e.latest_revision_status === "CALCULATED" && !e.calculation_stale ? `/estimates/${e.estimate_id}/results/${e.latest_revision_id}` : `/estimates/${e.estimate_id}`;
      setFollowed(e.estimate_name); window.setTimeout(() => setFollowed(null), 6000);
      if ((window as any).estimatorPath !== to) nav(to); else refreshScreens();
    };
    void read(); const timer = window.setInterval(read, 15000);
    return () => { live = false; window.clearInterval(timer); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [follow]);
  // the chat sits beside the application, as Claude sits beside a document, so nothing is hidden under it
  useEffect(() => { document.body.classList.toggle("cx-docked", open && !!sample); return () => document.body.classList.remove("cx-docked"); }, [open, sample]);
  useEffect(() => { desktop?.install?.state?.().then((st: string) => setInstall(st === "available" || st === "installed" ? st : null)).catch(() => {}); }, [desktop]);

  const attach = async (list: FileList | File[] | null) => {
    const picked = Array.from(list ?? []).slice(0, 8); if (!picked.length) return;
    setReading((nReading) => nReading + picked.length);
    for (const file of picked) { const a = await readAttachment(file); setAttached((now) => [...now, a]); setReading((nReading) => nReading - 1); }
  };

  const where = /^\/estimates\/([^/]+)(?:\/results\/([^/]+))?/.exec(pathname);
  const estimateId = where && where[1] !== "new" ? where[1] : null;
  const shownRevision = where?.[2] ?? null;

  /** The revision on screen, or the open estimate's current one. */
  const currentRevision = async (): Promise<string | null> => {
    if (shownRevision) return shownRevision;
    if (!estimateId) return null;
    const est = await api.get(`/api/estimates/${estimateId}`);
    const revs = est.revisions ?? [];
    return (revs.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? revs.at(-1))?.revision_id ?? null;
  };
  const startRefine = async () => { const rid = await currentRevision().catch(() => null); if (rid) void openRefine(rid); };

  const tools = (did: (label: string) => void) => {
    const obj = (properties: any, required: string[] = []) => ({ type: "object", properties, required });
    const str = { type: "string" }, n = { type: "number" }, bool = { type: "boolean" };
    const refineView = () => {
      const s = getRefine(); if (!s.open || !s.doc) return { open: false };
      const r = s.result, eff = s.base ? effective(s.doc, s.base) : null;
      return { open: true, id: s.doc.id, name: s.doc.name, deal: s.doc.deal, include_contingency: s.doc.includeContingency, lines: s.doc.lines, staffing_adjustments: s.doc.adjustments,
        changed_rates: s.doc.overrides.rates, rules_changed: !!s.doc.overrides.params, governed_estimate: s.doc.governed, notes: s.doc.notes, saved: s.save, started_from: s.base?.source,
        result: r && !r.error ? { totals: r.totals, derived: r.derived, phases: r.phases.map((p: any) => ({ key: p.key, weeks: p.weeks, start: p.start, end: p.end })),
          rows: r.rows.map((x: any) => ({ row_key: x.row_key, role: x.staffing_role, platform: x.platform_scope, weekly: x.weekly, hours: x.hours, bill_rate: x.bill_rate, cost_rate: x.cost_rate, revenue: x.revenue, cost: x.cost })), checks: r.checks } : r,
        rates_in_force: eff ? Object.fromEntries(Object.entries(eff.rates).filter(([role]) => r?.rows?.some((x: any) => x.priced_as === role))) : null };
    };
    return [
      { name: "look", description: "What the person sees right now: the screen's path, the text on it, and the refinement space if it is open. Start here when they refer to something on screen.",
        execute: async () => ({ path: pathname, estimate_id: estimateId, revision_id: await currentRevision().catch(() => null), refinement: refineView(),
          screen_text: (document.querySelector(getRefine().open ? ".rf-layer" : "#root") as HTMLElement | null)?.innerText.replace(/\n{2,}/g, "\n").slice(0, 6000) }) },
      { name: "library", description: "The scope item library, compactly: each item's si_id, name, group, role, its hours at low / medium / high, and its estimating factor. Give a platform (and optionally a group or words) to list items; with no arguments it lists the platforms and their groups with counts. One call per platform is the fast way to choose items.",
        inputSchema: obj({ platform: str, group: str, q: { type: "string", description: "Words to find in the name or description" } }),
        execute: async (i: any) => {
          if (!i.platform && !i.q) return ((await api.get("/api/scope-items/platforms")).platforms ?? []).map((p: any) => ({ platform: p.platform_name, items: p.item_count, groups: p.groups.map((g: any) => `${g.group_name} (${g.item_count})`) }));
          const found = await api.get(`/api/scope-items?${new URLSearchParams(Object.fromEntries(Object.entries({ platform: i.platform, group: i.group, q: i.q, limit: "200" }).filter(([, v]) => v).map(([k, v]) => [k, String(v)])))}`);
          const rows = (found.items ?? []).map((x: any) => `${x.si_id} | ${x.template_name} | ${x.group_name} | ${x.role_name} | ${x.level_1_hours}/${x.level_2_hours}/${x.level_3_hours} | ${x.estimating_factor ?? "no factor"}${i.q ? ` | ${(x.description ?? "").slice(0, 140)}` : ""}`);
          const text = rows.join("\n");
          return { total: found.total, columns: "si_id | name | group | role | hours low/medium/high | estimating factor", items: text.length > 28000 ? text.slice(0, 28000) + "\n(more: narrow with group or q)" : text };
        } },
      { name: "build_estimate", description: "Create or extend an estimate in one step and calculate it. Without estimate_id a new estimate is created (name required). lines are library items: {si_id, level 1-3 (default 2), quantity (default 1), assumptions?, role?, hours? (an explicit override of the library hours, with reason?)}. custom_lines are work the library does not have: {name, platform, role, low, medium, high, level?, quantity?, description?, assumptions?}. settings {complexity, risk: Low|Medium|High, new_logo: boolean, location: Onshore|Nearshore|Offshore} calculates the full estimate; all four are needed the first time. Returns each line's outcome, the totals, and anything the application says is incomplete. The estimate is shown on screen.",
        inputSchema: obj({ estimate_id: str, name: str, client: str,
          lines: { type: "array", items: obj({ si_id: str, level: n, quantity: n, assumptions: str, role: str, hours: n, reason: str }, ["si_id"]) },
          custom_lines: { type: "array", items: obj({ name: str, platform: str, role: str, low: n, medium: n, high: n, level: n, quantity: n, description: str, assumptions: str }, ["name", "platform", "role", "low", "medium", "high"]) },
          settings: obj({ complexity: str, risk: str, new_logo: bool, location: str }) }),
        execute: async (i: any) => {
          const clean = (o: Record<string, any>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== null && v !== ""));
          let estimate: any, revisionId: string;
          if (i.estimate_id) { estimate = await api.get(`/api/estimates/${String(i.estimate_id)}`); const revs = estimate.revisions ?? []; revisionId = (revs.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? revs.at(-1)).revision_id; }
          else { if (!i.name) throw new Error("A new estimate needs a name."); estimate = await api.post("/api/estimates", clean({ estimate_name: String(i.name), client_name: i.client && String(i.client) })); revisionId = estimate.revisions[0].revision_id; did(`Created “${estimate.estimate_name}”`); }
          const outcome: any[] = [];
          for (const l of i.lines ?? []) {
            try {
              const line = await api.post(`/api/revisions/${revisionId}/lines`, clean({ si_id: String(l.si_id), selected_complexity: l.level ? Number(l.level) : 2, quantity: l.quantity ? Number(l.quantity) : 1, deal_assumptions: l.assumptions && String(l.assumptions), role: l.role && String(l.role) }));
              if (l.hours != null) await api.patch(`/api/lines/${line.line_id}`, clean({ adjusted_hours: Number(l.hours), adjustment_reason: l.reason && String(l.reason) }));
              outcome.push({ si_id: l.si_id, added: true, line_id: line.line_id });
            } catch (e: any) { outcome.push({ si_id: l.si_id, added: false, why: e?.message ?? "refused" }); }
          }
          for (const c of i.custom_lines ?? []) {
            try {
              const line = await api.post(`/api/revisions/${revisionId}/lines/custom`, clean({ template_name: String(c.name), platform: String(c.platform), role: String(c.role), level_1_hours: Number(c.low), level_2_hours: Number(c.medium), level_3_hours: Number(c.high),
                selected_complexity: c.level ? Number(c.level) : 2, quantity: c.quantity ? Number(c.quantity) : 1, description: c.description && String(c.description), assumptions: c.assumptions && String(c.assumptions) }));
              outcome.push({ custom: c.name, added: true, line_id: line.line_id });
            } catch (e: any) { outcome.push({ custom: c.name, added: false, why: e?.message ?? "refused" }); }
          }
          const added = outcome.filter((o) => o.added).length;
          if (added) did(`Added ${added} line${added === 1 ? "" : "s"}`);
          let result: any = null, calcProblem: string | null = null;
          const st = i.settings;
          if (st && (st.complexity || st.risk || st.location || typeof st.new_logo === "boolean")) {
            try { const rev = await api.post(`/api/revisions/${revisionId}/calculate`, clean({ complexity: st.complexity, risk: st.risk, new_logo: typeof st.new_logo === "boolean" ? st.new_logo : undefined, location: st.location }));
              const fe = rev.full_estimate; did("Calculated the full estimate");
              result = fe ? { revenue: fe.totals?.revenue, contingency: fe.totals?.contingency, revenue_with_contingency: fe.totals?.revenue_with_contingency, margin: fe.totals?.margin_before_contingency, staffed_hours: fe.totals?.staffed_hours, scope_hours: fe.totals?.scope_hours, weeks: fe.derived?.total_weeks, size: fe.derived?.size,
                to_look_at: [...(rev.gates ?? []).filter((g: any) => !g.ok).map((g: any) => g.text), ...(rev.checks ?? []).filter((c: any) => !c.ok).map((c: any) => c.text)] } : null;
            } catch (e: any) { calcProblem = e?.message ?? "The estimate could not be calculated."; }
          }
          nav(result ? `/estimates/${estimate.estimate_id}/results/${revisionId}` : `/estimates/${estimate.estimate_id}`);
          return { estimate_id: estimate.estimate_id, revision_id: revisionId, lines: outcome, calculated: !!result, result, not_calculated_because: calcProblem ?? (result ? null : "No deal settings were given; pass settings to calculate.") };
        } },
      { name: "estimate", description: "One estimate as the database has it now, compactly: its deal settings, every line (line_id, scope item, name, platform, role, level, quantity, hours, any override and its assumptions), the calculated totals, the timeline, the staffing rows with their row_key, and anything the application says is incomplete. Without arguments, the estimate on screen. Read this before changing or discussing an estimate.",
        inputSchema: obj({ revision_id: str, estimate_id: str, explain: { type: "boolean", description: "Also return the application's own explanation of how each figure was produced." } }),
        execute: async (i: any) => {
          let rid: string | null = i.revision_id ? String(i.revision_id) : null;
          if (!rid && i.estimate_id) { const est = await api.get(`/api/estimates/${String(i.estimate_id)}`); const revs = est.revisions ?? []; rid = (revs.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? revs.at(-1))?.revision_id ?? null; }
          rid = rid ?? await currentRevision();
          if (!rid) throw new Error("No estimate is on screen; give an estimate_id or revision_id (estimator_api GET /api/estimates lists them).");
          const r = await api.get(`/api/revisions/${rid}`), fe = r.full_estimate;
          return short({ revision_id: r.revision_id, estimate_id: r.estimate_id, status: r.status, editable: r.status !== "SUPERSEDED", calculation_stale: !!r.calculation_stale,
            settings: { complexity: r.overall_complexity, risk: r.risk_level, new_logo: r.new_logo, location: r.delivery_location, size_derived: r.overall_size, include_contingency: !!r.include_contingency },
            lines: (r.lines ?? []).map((l: any) => ({ line_id: l.line_id, si_id: l.si_id, name: l.name_used ?? l.snap_template_name, platform: l.snap_platform, role: l.role_used, level: l.selected_complexity,
              level_hours: [l.snap_level_1_hours, l.snap_level_2_hours, l.snap_level_3_hours], quantity: l.quantity, hours: l.current_hours, override: l.adjusted_hours, factor: l.snap_estimating_factor, assumptions: l.deal_assumptions })),
            totals: fe ? { revenue: fe.totals.revenue, contingency: fe.totals.contingency, contingency_pct: fe.totals.contingency_pct, revenue_with_contingency: fe.totals.revenue_with_contingency, cost: fe.totals.cost ?? null,
              margin: fe.totals.margin_before_contingency ?? null, staffed_hours: fe.totals.staffed_hours, scope_hours: fe.totals.scope_hours, weeks: fe.derived?.total_weeks, builders: fe.derived?.builders, sprints: fe.derived?.sprints } : null,
            timeline: fe ? (fe.phases ?? []).map((ph: any) => `${ph.label}: ${ph.weeks} wk`) : null,
            staffing: fe ? (fe.rows ?? []).map((x: any) => ({ row_key: x.row_key, role: x.staffing_role, platform: x.platform_scope, hours: x.hours, bill_rate: x.bill_rate, revenue: x.revenue })) : null,
            to_look_at: [...(r.gates ?? []).filter((g: any) => !g.ok).map((g: any) => g.text), ...(r.checks ?? []).filter((c: any) => !c.ok).map((c: any) => c.text)],
            ...(i.explain && fe ? { how_it_was_produced: (fe.description ?? []).map((d: any) => ({ about: d.title, value: d.value, explanation: d.text, notes: d.notes?.length ? d.notes : undefined })) } : {}) });
        } },
      { name: "compare_options", description: "What an estimate would be under other deal settings, WITHOUT changing or saving anything: for each option (any of complexity, risk, new_logo, location) the price, contingency, weeks, staffed hours and margin, beside the saved figures and the difference. Use this to answer 'what if' and 'how do we get under a budget' before anything is changed. Without revision_id, the estimate on screen.",
        inputSchema: obj({ revision_id: str, options: { type: "array", items: obj({ complexity: str, risk: str, new_logo: bool, location: str }) } }, ["options"]),
        execute: async (i: any) => {
          const rid = i.revision_id ? String(i.revision_id) : await currentRevision();
          if (!rid) throw new Error("No estimate is on screen; give a revision_id.");
          const figures = (x: any) => x && { revenue: x.totals?.revenue, contingency: x.totals?.contingency, revenue_with_contingency: x.totals?.revenue_with_contingency, margin: x.totals?.margin_before_contingency ?? null, staffed_hours: x.totals?.staffed_hours, weeks: x.derived?.total_weeks };
          const out: any[] = []; let saved: any = null;
          for (const o of (i.options ?? []).slice(0, 8)) {
            const body = Object.fromEntries(Object.entries({ complexity: o.complexity, risk: o.risk, new_logo: typeof o.new_logo === "boolean" ? o.new_logo : undefined, location: o.location }).filter(([, v]) => v !== undefined && v !== ""));
            try { const t = await api.post(`/api/revisions/${rid}/try`, body); saved = saved ?? figures(t.current);
              out.push({ option: body, ...figures(t.tried), difference_in_revenue: t.delta?.totals?.revenue, difference_in_weeks: t.delta?.derived?.total_weeks }); }
            catch (e: any) { out.push({ option: body, could_not_be_tried: e?.message ?? "refused" }); }
          }
          return { saved, options: out, note: "Nothing was changed. Scope changes (removing or resizing lines) cannot be tried this way: they need the line changed and the estimate recalculated." };
        } },
      { name: "estimator_api", description: "Any request to the Estimator's own API, as the person: reads and writes alike. method is GET, POST, PUT, PATCH or DELETE; path starts with /api/; query and body are the route's own. The server enforces their roles and its rules and answers with what it did or why it refused. Use api_routes to find a route.",
        inputSchema: obj({ method: { type: "string", enum: ["GET", "POST", "PUT", "PATCH", "DELETE"] }, path: str, query: { type: "object" }, body: {} }, ["method", "path"]),
        execute: async (i: any) => {
          const method = String(i.method || "GET").toUpperCase();
          const qs = i.query && Object.keys(i.query).length ? "?" + new URLSearchParams(Object.fromEntries(Object.entries(i.query).map(([k, v]) => [k, String(v)]))) : "";
          const path = String(i.path) + qs;
          const answer = method === "GET" ? await api.get(path) : method === "POST" ? await api.post(path, i.body) : method === "PUT" ? await api.put(path, i.body ?? {})
            : method === "PATCH" ? await api.patch(path, i.body ?? {}) : await api.del(path, i.body);
          if (method !== "GET") did(`${method} ${String(i.path)}`);
          return short(answer);
        } },
      { name: "api_routes", description: "The application's main API routes, each with its method, path and the fields it takes. Other routes under /api/ exist as well (the Admin Console, analytics, exports); try them.",
        inputSchema: obj({ contains: { type: "string", description: "Only routes whose path or name contains this." } }),
        execute: async (i: any) => { const q = String(i.contains || "").toLowerCase();
          return TOOLS.filter((t) => !q || (t.path + " " + t.name).toLowerCase().includes(q)).map((t) => ({ method: t.method, path: t.path, purpose: t.name.replace(/_/g, " "), fields: Object.keys(t.props), required: t.required })); } },
      { name: "go_to", description: "Show a screen of the application: / (My estimates), /estimates/{estimate_id} (scope), /estimates/{estimate_id}/results/{revision_id} (full estimate), /catalogue, /analytics, /admin and the screens under it.",
        inputSchema: obj({ path: str }, ["path"]), execute: async (i: any) => { nav(String(i.path)); return { ok: true }; } },
      { name: "refine_open", description: "Open the refinement space on a revision: a working copy where anything can be changed, saved to Google Cloud, leaving the governed estimate as it is. Without revision_id, the one on screen. Returns the copy and its calculated result.",
        inputSchema: obj({ revision_id: str }),
        execute: async (i: any) => { const rid = i.revision_id ? String(i.revision_id) : await currentRevision(); if (!rid) throw new Error("No estimate is on screen; give a revision_id.");
          await openRefine(rid); const s = getRefine(); if (s.error) throw new Error(s.error); did("Opened the refinement space"); return short(refineView()); } },
      { name: "refine_get", description: "The open refinement in full: lines, deal, changed rates, hand-set staffing weeks, the result with every row by week, and the governed estimate's figures for comparison.",
        execute: async () => short(refineView()) },
      { name: "refine_rules", description: "The rule set and the whole rate card in force in the open refinement (the published ones with this refinement's changes laid over them).",
        execute: async () => { const s = getRefine(); if (!s.doc || !s.base) throw new Error("No refinement is open."); return short(effective(s.doc, s.base)); } },
      { name: "refine_change", description: "Change the open refinement, then recalculate and save it. ops is a list, applied in order. Each op is one of: " +
          "{op:'set_line', line_id, hours?, role?, platform?, name?} · {op:'add_line', name, platform, role, hours} · {op:'remove_line', line_id} · " +
          "{op:'set_deal', complexity?, risk?, new_logo?, location?, include_contingency?} · {op:'set_rate', role, bill?, cost?} · " +
          "{op:'set_rule', path, value} with a dotted path into the rule set (e.g. ratioRoles.projectManagerPct, contingencyPct.High, time.hoursPerFteWeek, phases.postGoLiveWeeks, fixedRoles.principalLowHrsPerWeek) · " +
          "{op:'set_staffing', row_key, from_week, to_week?, hours} for hours a week on one row · {op:'clear_staffing', row_key?} · {op:'note', text} · {op:'reset'}. Returns the new totals.",
        inputSchema: obj({ ops: { type: "array", items: { type: "object" } } }, ["ops"]),
        execute: async (i: any) => { const out = await change((i.ops ?? []) as Op[]); if (!out.ok) throw new Error(out.error); did(`Changed the refinement (${(i.ops ?? []).length} change${(i.ops ?? []).length === 1 ? "" : "s"})`); return out.summary; } },
      { name: "refine_close", description: "Close the refinement space and return to the application's screen. The refinement stays saved.", execute: async () => { closeRefine(); return { ok: true }; } },
      { name: "connectors", description: "The other platforms this page may reach through the person's own Claude connectors (for example Google Drive, Google Sheets, Gamma, Exa): each with the tools it offers here. A connector they have not added is not listed.",
        execute: async () => {
          const listed = await getMcp().listTools();
          const others = (listed?.servers ?? []).filter((x: any) => x.server !== SERVER && x.kind !== "artifact");
          return others.length ? others.map((x: any) => ({ connector: x.server, status: x.authStatus, tools: (x.tools ?? []).map((t: any) => ({ tool: t.name, does: (t.description ?? "").slice(0, 160), read_only: t.annotations?.readOnlyHint === true })) }))
            : { none: "No other connector is available to this page. The person can add one in Claude under Settings → Connectors." };
        } },
      { name: "connector_tool_schema", description: "The arguments one tool of another connector takes, as its JSON Schema. Read it before the first call to a tool.",
        inputSchema: obj({ connector: str, tool: str }, ["connector", "tool"]),
        execute: async (i: any) => { try { const d = await getMcp().describeTool(String(i.connector), String(i.tool)); return short({ description: d.description, inputSchema: d.inputSchema }, 12000); }
          catch { return { unknown: "The schema is not available until the person has allowed this connector for the page; make the call and Claude will ask them, or go by the tool's description." }; } } },
      { name: "connector_call", description: "Use one tool of another connector, as the person, with their own access. `input` is the tool's own arguments. The first use of a connector asks the person to allow it.",
        inputSchema: obj({ connector: str, tool: str, input: { type: "object" } }, ["connector", "tool"]),
        execute: async (i: any) => {
          const server = String(i.connector); if (server === SERVER) throw new Error("Use estimator_api for the Estimator itself.");
          try { const res = await getMcp().callTool(server, String(i.tool), i.input ?? {}, { cache: false }); did(`${server}: ${String(i.tool).replace(/_/g, " ")}`); return short(res.payload ?? res.content); }
          catch (e: any) {
            const why: Record<string, string> = { server_not_connected: `${server} is not connected for this person. They can add it in Claude under Settings → Connectors.`, needs_reauth: `${server} needs reconnecting in Claude under Settings → Connectors.`,
              not_in_manifest: `This page is not allowed to use that tool of ${server}, or the person declined it.`, blocked_by_policy: `Their organisation does not allow that tool of ${server}.`, approval_required: `The person did not approve the call to ${server}.` };
            throw new Error(why[e?.code] ?? `${server} answered: ${String(e?.message ?? e?.code ?? "an error").slice(0, 300)}`);
          }
        } },
    ];
  };

  const ask = async (question: string) => {
    const sending = attached.filter((x) => !x.error);
    if (busy || !sample || (!question.trim() && !sending.length)) return;
    const texts = sending.filter((x) => x.kind === "text"), images = sending.filter((x) => x.kind === "image" && x.blob);
    const canImages = !!limits?.images;
    const mine: Msg = { role: "user", content: question.trim() || "Here is the scoping material.", files: sending.map((x) => x.name),
      context: [...texts.map(asContext), ...(images.length ? [`(${images.length} image${images.length === 1 ? "" : "s"} attached: ${images.map((x) => x.name).join(", ")}${canImages ? "" : "; this view cannot send images, so you cannot see them. Say so."})`] : [])].join("\n\n") || undefined };
    const history = [...log.current.filter((m) => !m.pending), mine];
    setMsgs([...history, { role: "assistant", content: "", pending: true }]);
    setBusy(true); setText(""); setAttached([]);
    ctl.current = new AbortController();
    // what Claude reads: each turn with the text of its attachments; when a long conversation outgrows the
    // budget, the oldest attachments are left out and their turn says so
    let budget = CONTEXT_BUDGET;
    const turns = history.filter((m) => m.role === "user" || m.role === "assistant").slice(-24).reverse().map((m) => {
      let content = m.content;
      if (m.context) { if (m.context.length <= budget) { budget -= m.context.length; content = `${m.context}\n\n${m.content}`; } else content = `(attachments from this turn are no longer included: ${(m.files ?? []).join(", ")})\n\n${m.content}`; }
      return { role: m.role, content };
    }).reverse();
    while (turns.length && turns[0].role !== "user") turns.shift();
    let wrote = false;
    const did = (label: string) => { wrote = true; setMsgs((m) => [...m.filter((x) => !x.pending), { role: "did", content: label }, ...m.filter((x) => x.pending)]); };
    let offered: any[] | undefined = limits?.tools ? tools(did) : undefined;
    // where the app limits how many tools one call may carry, the ones an estimate cannot be worked without go first
    const rank = ["look", "library", "estimate", "build_estimate", "compare_options", "estimator_api", "refine_open", "refine_change", "refine_get", "connectors", "connector_call", "go_to", "connector_tool_schema", "api_routes", "refine_rules", "refine_close"];
    if (offered && limits.tools.maxCount && offered.length > limits.tools.maxCount) offered = [...offered].sort((x, y) => rank.indexOf(x.name) - rank.indexOf(y.name)).slice(0, limits.tools.maxCount);
    const here = `They are on the screen ${pathname}${estimateId ? ` (estimate ${estimateId}${shownRevision ? `, revision ${shownRevision}` : ""})` : ""}` +
      `${getRefine().open ? ", with the refinement space open" : ""}.${offered ? "" : " In this view you have no tools, so advise only."}`;
    const settle = (final: Msg[]) => setMsgs((m) => [...m.filter((x) => !x.pending), ...final]);
    try {
      const out = await sample([{ role: "user", content: `${FRAME}\n\n${here}` }, ...turns], {
        cache: false, signal: ctl.current.signal, tools: offered, modelTier: modelTier(),
        ...(canImages && images.length ? { images: images.slice(0, limits.images.maxCount).map((x) => x.blob as Blob) } : {}),
        onText: ({ text: t }: { text: string }) => setMsgs((m) => m.map((x) => (x.pending ? { ...x, content: t } : x))),
      });
      settle([{ role: "assistant", content: out.text }]);
      // with "inherit" the page is not told which model answered; with a tier it is told the tier that did
      setAnsweredBy(modelTier() === "inherit" ? "the model you are using in Claude" : TIER_WORDS[out.modelTierApplied] ?? null);
    } catch (e: any) {
      const kept: Msg[] = e?.text ? [{ role: "assistant", content: e.text }] : [];
      if (e?.code !== "cancelled") kept.push({ role: "error", content: e?.code === "image_rejected" ? "Claude could not take one of the images. Try a JPEG or PNG." : SAMPLE_COPY[e?.code] ?? "Claude could not finish. Send again to retry." });
      settle(kept);
    }
    setBusy(false); ctl.current = null;
    if (wrote) refreshScreens();
  };

  /** The tier to ask for: the person's choice where this view accepts it, else the balanced tier. */
  function modelTier(): string {
    const offered: string[] = limits?.modelTiers ?? ["default", "complex", "quick"];
    return offered.includes(tier) ? tier : "default";
  }
  const tiersOffered = TIERS.filter(([k]) => (limits?.modelTiers ?? ["default", "complex", "quick"]).includes(k));

  const ideas = refine.open
    ? ["Cut the price by 10% and show me two ways to get there.", "What happens if the Project Manager is at 15% instead of 25%?", "Bill the Principal Consultant at $300 and add a week of post go-live."]
    : estimateId
      ? ["Where is this estimate heaviest, and what would you trim?", "Open a refinement and try Offshore delivery with a 15% contingency.", "Explain how the staffing plan was worked out."]
      : ["Build an estimate from the scoping documents I attach.", "Start an estimate for an Agentforce pilot at a regional bank and draft its scope.", "Which of my estimates need recalculating?"];

  return (
    <>
      <div className="cx-bar">
        <button className="cx-sync" title="Read the database again now" onClick={() => void refreshNow()}>
          <span className={sync.error ? "cx-dot off" : "cx-dot"} />
          {sync.error ? "Sync paused" : sync.at ? `In sync · ${new Date(sync.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "Connecting"}
        </button>
        <button className={follow ? "cx-sync on" : "cx-sync"} aria-pressed={follow} title="When on, this page goes to whichever of your estimates was just changed elsewhere, for example by Claude in a chat"
                onClick={() => { const next = !follow; setFollow(next); try { window.localStorage.setItem("estimator-follow", next ? "1" : "0"); } catch { /* not kept */ } }}>
          {follow ? (followed ? `Following: ${followed}` : "Following changes") : "Follow changes"}</button>
        {install && <button className="cx-sync" onClick={() => void (install === "installed" ? desktop.install.open?.() : desktop.install.request().then((r: string) => r === "installed" && setInstall("installed"))).catch(() => {})}>
          {install === "installed" ? "Open the desktop app" : "Install as a desktop app"}</button>}
        {estimateId && !refine.open && <button className="cx-refine" onClick={() => void startRefine()}>Refine freely</button>}
        {sample && !open && <button className="cx-open" aria-expanded={false} onClick={() => setOpen(true)}>Ask Claude</button>}
      </div>
      {open && sample && (
        <aside className="cx-panel" aria-label="Claude"
               onDragOver={(e) => { e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); void attach(e.dataTransfer.files); }}>
          <header>
            <b>Claude</b>
            {msgs.length > 0 && !busy && <button className="linklike" onClick={() => { setMsgs([]); setAttached([]); }}>New chat</button>}
            <button className="cx-close" aria-label="Close Claude" title="Close" onClick={() => setOpen(false)}>×</button>
          </header>
          <div className="cx-msgs">
            {msgs.length === 0 && (<div className="cx-empty">
              <div className="cx-hello">How can I help with this estimate?</div>
              <div className="cx-hint">Describe the work or attach the scoping material (PDF, Word, Excel, PowerPoint, text or images). I will propose the scope, we can go back and forth on it, and I build the estimate when you say so. This uses your own Claude plan.</div>
              {ideas.map((t) => <button key={t} className="cx-idea" onClick={() => { if (attached.length || !/attach/.test(t)) void ask(t); else picker.current?.click(); }}>{t}</button>)}
            </div>)}
            {msgs.map((m, i) => m.role === "assistant"
              ? <div key={i} className="cx-msg assistant">{m.content ? <Markdown text={m.content} /> : <p className="cx-thinking">Thinking…</p>}</div>
              : m.role === "user"
                ? <div key={i} className="cx-msg user">{m.files?.length ? <div className="cx-files">{m.files.map((f) => <span key={f} className="cx-file">{f}</span>)}</div> : null}{m.content}</div>
                : <div key={i} className={`cx-msg ${m.role === "did" ? "done" : m.role}`}>{m.role === "did" ? `✓ ${m.content}` : m.content}</div>)}
            <div ref={end} />
          </div>
          <form className="cx-composer" onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
            {(attached.length > 0 || reading > 0) && <div className="cx-files">
              {attached.map((a) => <span key={a.id} className={`cx-file${a.error ? " bad" : ""}`} title={a.error ?? (a.kind === "image" ? "Image" : `${(a.chars ?? 0).toLocaleString()} characters read${a.truncated ? ", the start is sent" : ""}`)}>
                {a.name}{a.error ? " · not readable" : a.truncated ? " · partly" : ""}
                <button type="button" aria-label={`Remove ${a.name}`} onClick={() => setAttached((now) => now.filter((x) => x.id !== a.id))}>×</button></span>)}
              {reading > 0 && <span className="cx-file">Reading {reading} file{reading === 1 ? "" : "s"}…</span>}
            </div>}
            {attached.filter((a) => a.error).map((a) => <div key={a.id} className="cx-attach-error">{a.name}: {a.error}</div>)}
            <textarea id="cx-box" aria-label="Message Claude" value={text} placeholder="Message Claude, or drop files here"
                      onChange={(e) => setText(e.target.value)}
                      onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); void attach(e.clipboardData.files); } }}
                      onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(text); } }} />
            <div className="cx-note">{answeredBy ? `Answered by ${answeredBy}, on your Claude plan` : "Uses your Claude plan"}</div>
            <div className="cx-actions">
              <input ref={picker} id="cx-attach" type="file" multiple hidden accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.xls,.csv,.txt,.md,.json,.xml,.html,image/*" onChange={(e) => { void attach(e.target.files); e.target.value = ""; }} />
              <button type="button" className="cx-attach" aria-label="Attach files" title="Attach scoping material" onClick={() => picker.current?.click()}>＋ Attach</button>
              <select id="cx-tier" className="cx-tier" aria-label="Which Claude model answers" title="Which Claude model answers. Drawn from your own Claude plan." value={modelTier()}
                      onChange={(e) => { setTier(e.target.value); try { window.localStorage.setItem("estimator-claude-tier", e.target.value); } catch { /* not kept */ } }}>
                {tiersOffered.map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
              <span className="cx-plan" />
              {busy ? <button type="button" className="secondary" onClick={() => ctl.current?.abort()}>Stop</button>
                    : <button type="submit" className="primary-btn" disabled={reading > 0 || (!text.trim() && !attached.some((a) => !a.error))}>Send</button>}
            </div>
          </form>
        </aside>
      )}
    </>
  );
}
