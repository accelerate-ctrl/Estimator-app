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
import { api, onSync, refreshNow, refreshScreens, type SyncState } from "./api";
import { change, closeRefine, effective, getRefine, onRefine, openRefine, type Op, type RefState } from "./refine/store";
import { TOOLS } from "./tools";

type Msg = { role: "user" | "assistant" | "did" | "error"; content: string; pending?: boolean };

const FRAME =
  "You are Claude, working with someone inside the Zennify Estimator: the company's application for scoping and pricing Salesforce services work, running as a Claude artifact. " +
  "Be yourself. Answer whatever they ask, think with them about their estimate the way a sharp colleague would, and use Markdown when it helps. " +
  "You can also act. `look` shows what is on their screen. `estimator_api` makes any request to the application's own API as them (their roles decide what succeeds; `api_routes` lists the routes), and `go_to` shows a screen. " +
  "An estimate in the application is governed: its figures come from published rules and a rate card, and the server calculates them. " +
  "When they want to go beyond that — different rates, different rules, hours or staffing set by hand, anything the governed estimate would not allow — use the refinement space: `refine_open` makes a working copy of a revision, `refine_change` changes anything in it, and it is saved to Google Cloud without changing the governed estimate. " +
  "Do what they ask without making them confirm each step, say plainly what you changed, and report what the application answered when it refuses something.";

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
  const flush = () => { if (items.length) { blocks.push(ordered ? <ol key={`l${blocks.length}`}>{items}</ol> : <ul key={`l${blocks.length}`}>{items}</ul>); items = []; } };
  text.split("\n").forEach((raw, i) => {
    const line = raw.trimEnd(), bullet = /^\s*([-*•]|\d+[.)])\s+(.*)$/.exec(line), head = /^#{1,6}\s+(.*)$/.exec(line);
    if (bullet) { const isOrdered = /\d/.test(bullet[1]); if (items.length && isOrdered !== ordered) flush(); ordered = isOrdered; items.push(<li key={i}>{inline(bullet[2], `i${i}`)}</li>); return; }
    flush();
    if (!line.trim()) return;
    blocks.push(head ? <h4 key={i}>{inline(head[1], `h${i}`)}</h4> : <p key={i}>{inline(line, `p${i}`)}</p>);
  });
  flush();
  return <>{blocks}</>;
}

const short = (value: any, limit = 24000) => { const text = JSON.stringify(value); return text.length <= limit ? value : { truncated: true, note: `The answer is ${text.length} characters; this is the start. Ask for less (a narrower route, a limit) to see the rest.`, start: text.slice(0, limit) }; };

export default function ClaudeDock({ sample }: { sample: any }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [sync, setSync] = useState<SyncState>({ at: null, error: null });
  const [limits, setLimits] = useState<any>(null);
  const [refine, setRefine] = useState<RefState>(getRefine());
  const ctl = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const log = useRef<Msg[]>([]);
  log.current = msgs;

  useEffect(() => onSync(setSync), []);
  useEffect(() => onRefine(setRefine), []);
  useEffect(() => { if (sample) sample.limits().then(setLimits).catch(() => setLimits(null)); }, [sample]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, open]);
  useEffect(() => { closeRefine(); }, [pathname]);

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
    ];
  };

  const ask = async (question: string) => {
    if (busy || !sample || !question.trim()) return;
    const history = [...log.current.filter((m) => !m.pending), { role: "user", content: question.trim() } as Msg];
    setMsgs([...history, { role: "assistant", content: "", pending: true }]);
    setBusy(true); setText("");
    ctl.current = new AbortController();
    const turns = history.filter((m) => m.role === "user" || m.role === "assistant").slice(-16).map((m) => ({ role: m.role, content: m.content }));
    while (turns.length && turns[0].role !== "user") turns.shift();
    let wrote = false;
    const did = (label: string) => { wrote = true; setMsgs((m) => [...m.filter((x) => !x.pending), { role: "did", content: label }, ...m.filter((x) => x.pending)]); };
    let offered: any[] | undefined = limits?.tools ? tools(did) : undefined;
    if (offered && limits.tools.maxCount && offered.length > limits.tools.maxCount) offered = offered.slice(0, limits.tools.maxCount);
    const here = `They are on the screen ${pathname}${estimateId ? ` (estimate ${estimateId}${shownRevision ? `, revision ${shownRevision}` : ""})` : ""}` +
      `${getRefine().open ? ", with the refinement space open" : ""}.${offered ? "" : " In this view you have no tools, so advise only."}`;
    const settle = (final: Msg[]) => setMsgs((m) => [...m.filter((x) => !x.pending), ...final]);
    try {
      const out = await sample([{ role: "user", content: `${FRAME}\n\n${here}` }, ...turns], {
        cache: false, signal: ctl.current.signal, tools: offered,
        onText: ({ text: t }: { text: string }) => setMsgs((m) => m.map((x) => (x.pending ? { ...x, content: t } : x))),
      });
      settle([{ role: "assistant", content: out.text }]);
    } catch (e: any) {
      const kept: Msg[] = e?.text ? [{ role: "assistant", content: e.text }] : [];
      if (e?.code !== "cancelled") kept.push({ role: "error", content: SAMPLE_COPY[e?.code] ?? "Claude could not finish. Send again to retry." });
      settle(kept);
    }
    setBusy(false); ctl.current = null;
    if (wrote) refreshScreens();
  };

  const ideas = refine.open
    ? ["Cut the price by 10% and show me two ways to get there.", "What happens if the Project Manager is at 15% instead of 25%?", "Bill the Principal Consultant at $300 and add a week of post go-live."]
    : estimateId
      ? ["Where is this estimate heaviest, and what would you trim?", "Open a refinement and try Offshore delivery with a 15% contingency.", "Explain how the staffing plan was worked out."]
      : ["Which of my estimates need recalculating?", "Start an estimate for an Agentforce pilot and draft its scope.", "What can you do here?"];

  return (
    <>
      <div className="cx-bar">
        <button className="cx-sync" title="Read the database again now" onClick={() => void refreshNow()}>
          <span className={sync.error ? "cx-dot off" : "cx-dot"} />
          {sync.error ? "Sync paused" : sync.at ? `In sync · ${new Date(sync.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "Connecting"}
        </button>
        {estimateId && !refine.open && <button className="cx-refine" onClick={() => void startRefine()}>Refine freely</button>}
        {sample && <button className="cx-open" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Close Claude" : "Ask Claude"}</button>}
      </div>
      {open && sample && (
        <aside className="cx-panel" aria-label="Claude">
          <header style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
            <b style={{ flex: 1 }}>Claude</b>
            {msgs.length > 0 && !busy && <button className="linklike" onClick={() => setMsgs([])}>New chat</button>}
          </header>
          <div className="cx-msgs">
            {msgs.length === 0 && (<>
              <div className="cx-hint">Ask anything, or tell Claude what to do. It can work the application for you and refine an estimate any way you like.</div>
              {ideas.map((t) => <button key={t} className="cx-idea" onClick={() => void ask(t)}>{t}</button>)}
            </>)}
            {msgs.map((m, i) => m.role === "assistant"
              ? <div key={i} className="cx-msg assistant">{m.content ? <Markdown text={m.content} /> : <p className="muted">Thinking…</p>}</div>
              : <div key={i} className={`cx-msg ${m.role === "did" ? "done" : m.role}`}>{m.role === "did" ? `✓ ${m.content}` : m.content}</div>)}
            <div ref={end} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); void ask(text); }}>
            <textarea id="cx-box" aria-label="Message Claude" value={text} placeholder="Message Claude"
                      onChange={(e) => setText(e.target.value)}
                      onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(text); } }} />
            {busy ? <button type="button" className="secondary" onClick={() => ctl.current?.abort()}>Stop</button>
                  : <button type="submit" className="primary-btn" disabled={!text.trim()}>Send</button>}
          </form>
        </aside>
      )}
    </>
  );
}
