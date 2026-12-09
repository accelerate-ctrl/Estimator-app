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
import { SERVER, api, getMcp, onSync, refreshNow, refreshScreens, type SyncState } from "./api";
import { asContext, readAttachment, type Attachment } from "./attachments";
import { DIRECT_CHARS, DIRECT_TOTAL, auditAnswer, checkProposal, readWhole } from "./grounding";
import { deleteChat, newChatId, openChats, saveChat, where as chatsKeptIn, type Chat, type Msg, type Step } from "./chats";
import { change, closeRefine, effective, getRefine, onRefine, openRefine, type Op, type RefState } from "./refine/store";
import { TOOLS } from "./tools";

/** What one conversation may carry in attachment text; the oldest attachments are dropped first. */
// what one request may carry, in characters (about 125k tokens): the whole conversation and its material, read in full
const CONTEXT_BUDGET = 500_000;

/** What Claude is told at the start of every turn. It is written to make Claude the colleague it is in
 * claude.ai: one that talks the work through, shows its thinking and checks before it commits, and not an
 * agent that runs to completion on the first message. The tools are there for when the person wants
 * something done; they are not the point of the conversation. */
const FRAME =
  "You are Claude, in a conversation with someone inside the Zennify Estimator: the company's application for scoping and pricing Salesforce services work, running as a Claude artifact. " +
  "Behave exactly as you would in a normal Claude conversation: be yourself, answer what is asked, think out loud when that helps, disagree when you see a problem, and use Markdown (tables for scope, short lists for options). " +
  "This is a working session between two people who will go back and forth, not a job to finish in one go.\n\n" +
  "You can also act on the application, through tools: `look` shows what is on their screen; `library` lists scope items; `check_proposal` checks proposed lines against the library and returns their real hours; `estimate` reads an estimate compactly; `compare_options` shows what other deal settings would give without changing anything; `build_estimate` creates or extends an estimate and calculates it; `estimator_api` makes any request to the application's own API as them (`api_routes` lists routes); `go_to` shows a screen; the `refine_*` tools open and change a free working copy of an estimate. " +
  "Use a tool to read whenever reading helps you answer well. Changing something is different: change things when they ask for a change, and not before.\n\n" +
  "HOW TO WORK ON AN ESTIMATE WITH THEM.\n" +
  "1. When they describe work or attach scoping material (attachments arrive as <attachment> blocks or images), first understand it. Read the library for the platforms involved, then come back with a proposal, in the conversation: a short statement of what you understand is being asked for; a table of the scope lines you would include (scope item id and name, level, quantity, hours, and one line on why); the deal settings you would choose and why; your assumptions; and the questions whose answers would change the scope. Then stop and let them respond. Do not create anything yet.\n" +
  "2. Refine the proposal with them for as many turns as it takes. They may add, remove, resize or question lines; adjust the proposal and show what changed.\n" +
  "3. Build when they say to (\"go ahead\", \"build it\", \"looks good\") or when their first message plainly asks you to just build it. Build in one `build_estimate` call, record each assumption on the line it affects (`assumptions`), then report the price, weeks and margin and what you would look at next.\n" +
  "4. After that, keep iterating as they ask. A specific instruction (\"make the integration line high\", \"drop the hypercare\", \"try offshore\") is a go-ahead in itself: do it and say what changed, with the before and after figures. An open question (\"is this too expensive?\", \"what would you cut?\") is a question: answer it with options and figures, and change nothing until they pick.\n\n" +
  "GROUNDING, WHICH IS NOT OPTIONAL. This is the organisation's estimating tool and people act on what you write, so nothing in an answer may be invented. " +
  "(a) Every scope item id, name, role, estimating factor and hour figure you state must come from a `library`, `estimate` or `check_proposal` result in this conversation, never from memory. If you have not read it, read it, or say you have not. " +
  "(b) Before you present a proposal, and again before you build, call `check_proposal` with every library line. Show the hours it returns. Resolve each problem it reports, or state the problem plainly to the person. " +
  "(c) Tie every line to the material: cite the requirement ids (R1, R2, ...) or the attachment and its page, sheet or slide. Anything you assume goes in a separate Assumptions list and is called an assumption; write 'not stated in the material' rather than filling a gap. " +
  "(d) Material given as numbered items (R ids) is the WHOLE document, read part by part. When you propose scope from it, include a coverage table that accounts for every R id: the line or lines that cover it, or 'not covered' with the reason (out of scope, needs a custom line, needs an answer from the client). You may group consecutive ids (R4-R7). Skip none. An item marked UNCONFIRMED is one to ask about, not to rely on. If the material says parts were NOT READ, tell the person which. " +
  "(e) A quantity comes from a number written in the material. If the count is not written, use 1, list it as a question, and do not guess. " +
  "(f) If a tool result says it is truncated, narrow the request and read the rest before you rely on it. " +
  "(g) After each answer the page checks it against the library and the material and shows the person what it found; that note is given back to you in brackets on your next turn. Correct anything it reports before going on. " +
  "(h) When you are not sure, say so. A plain 'I do not know' or 'the material does not say' is a correct answer here.\n\n" +
  "ACCURACY. A library item's hours come from the library; never invent or adjust them silently. Choose level (1 low, 2 medium, 3 high) from the complexity the material shows and quantity from the item's estimating factor (for a factor such as '# of Integrations' the quantity is that count; for 'Fixed Estimate' it is 1). Use a custom line only for work no library item covers, and say that it is custom. " +
  "The timeline, staffing, price and margin are calculated by the server from the published rules and rate card; quote the figures a tool returned, never your own arithmetic. If you have not calculated, say the figure is not known yet. " +
  "When something is missing or ambiguous, say so and ask; do not fill the gap quietly.\n\n" +
  "BEYOND THE RULES. The estimate in the application is governed. When they want different rates, different rules, or hours and staffing set by hand, use the refinement space (`refine_open`, then `refine_change`): a working copy saved to Google Cloud that leaves the governed estimate unchanged. Say that this is what you are doing.\n\n" +
  "OTHER PLATFORMS. The person may have connected other tools to Claude (for example Google Drive, Google Sheets, Gamma, Exa). `connectors` lists the ones this page may use and their tools, `connector_tool_schema` gives a tool's arguments, and `connector_call` uses one. Reading through them is fine whenever it helps (finding the scoping document in Drive, looking the client up). Creating or changing something outside the Estimator (a sheet, a deck, a file) happens only when they ask for it.\n\n" +
  "HOW IT WAS CALCULATED. When they ask why a figure is what it is, call `estimate` with explain true: the application's own account of the size, the timeline, each role and the price comes back. Explain from that, not from memory.\n\n" +
  "When the application refuses something, tell them what it said.";

/** How a step of Claude's work reads in the conversation. */
function stepLabel(name: string, i: any): string {
  switch (name) {
    case "look": return "Looked at the screen";
    case "library": return i?.platform ? `Read the library: ${i.platform}${i.group ? `, ${i.group}` : ""}${i.q ? ` (“${i.q}”)` : ""}` : i?.q ? `Searched the library for “${i.q}”` : "Read the library's platforms";
    case "check_proposal": return `Checked ${(i?.lines ?? []).length || "the"} line${(i?.lines ?? []).length === 1 ? "" : "s"} against the library`;
    case "estimate": return i?.explain ? "Read how the estimate was calculated" : "Read the estimate";
    case "compare_options": return `Compared ${(i?.options ?? []).length || "the"} option${(i?.options ?? []).length === 1 ? "" : "s"}`;
    case "build_estimate": return i?.estimate_id ? "Updated and calculated the estimate" : "Built and calculated the estimate";
    case "estimator_api": return `${String(i?.method ?? "GET").toUpperCase() === "GET" ? "Read" : "Changed"} ${String(i?.path ?? "").replace(/^\/api\//, "").replace(/[0-9a-f]{8}-[0-9a-f-]{27}/g, "…")}`;
    case "api_routes": return "Looked up the application's routes";
    case "go_to": return "Opened a screen";
    case "refine_open": return "Opened the refinement space";
    case "refine_get": return "Read the refinement";
    case "refine_rules": return "Read the rules and rates";
    case "refine_change": return `Changed the refinement (${(i?.ops ?? []).length} change${(i?.ops ?? []).length === 1 ? "" : "s"})`;
    case "refine_close": return "Closed the refinement space";
    case "connectors": return "Checked the other connectors";
    case "connector_tool_schema": return `Read how ${i?.connector ?? "a connector"} is used`;
    case "connector_call": return `${i?.connector ?? "Connector"}: ${String(i?.tool ?? "").replace(/_/g, " ")}`;
    default: return name.replace(/_/g, " ");
  }
}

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

const short = (value: any, limit = 90000) => { const text = JSON.stringify(value); return text.length <= limit ? value : { truncated: true, note: `The answer is ${text.length} characters; this is the start. Ask for less (a narrower route, a limit) to see the rest.`, start: text.slice(0, limit) }; };

/** Where Claude's window floats and how large it is. It floats OVER the application and takes no room from it, so
 * a table Claude writes can be given the width it needs. Kept in this browser as a convenience; nothing depends on it. */
type Box = { x: number; y: number; w: number; h: number };
const MIN_W = 360, MIN_H = 320, EDGE = 12, HEAD = 48;
const fit = (b: Box): Box => {
  const W = window.innerWidth, H = window.innerHeight;
  const w = Math.min(Math.max(b.w, Math.min(MIN_W, W - 2 * EDGE)), W - 2 * EDGE), h = Math.min(Math.max(b.h, Math.min(MIN_H, H - 2 * EDGE)), H - 2 * EDGE);
  return { w, h, x: Math.min(Math.max(b.x, EDGE), W - w - EDGE), y: Math.min(Math.max(b.y, EDGE), H - h - EDGE) };
};
const firstBox = (): Box => { const W = window.innerWidth, H = window.innerHeight, w = Math.min(520, W - 2 * EDGE), h = Math.min(680, H - 2 * EDGE);
  return fit({ w, h, x: W - w - 16, y: H - h - 16 }); };
const savedBox = (): Box => { try { const b = JSON.parse(localStorage.getItem("cx-box") ?? "null"); if (b && [b.x, b.y, b.w, b.h].every((n: unknown) => typeof n === "number" && isFinite(n as number))) return fit(b); } catch { /* the default */ } return firstBox(); };
const keepBox = (b: Box) => { try { localStorage.setItem("cx-box", JSON.stringify(b)); } catch { /* not kept */ } };
const ICON = {
  min: <svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.5 12h9" /></svg>,
  max: <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="2.5" width="11" height="11" rx="1.5" /></svg>,
  restore: <svg viewBox="0 0 16 16" aria-hidden="true"><rect x="2.5" y="5" width="8.5" height="8.5" rx="1.3" /><path d="M5.5 5V3.8c0-.7.6-1.3 1.3-1.3h5.4c.7 0 1.3.6 1.3 1.3v5.4c0 .7-.6 1.3-1.3 1.3H11" /></svg>,
  up: <svg viewBox="0 0 16 16" aria-hidden="true"><path d="m4 10 4-4 4 4" /></svg>,
};

export default function ClaudeDock({ sample, canRefine }: { sample: any; canRefine: boolean }) {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const [open, setOpen] = useState(false);
  // the window: where it is and how large; minimised (only its title bar shows) or maximised (it fills the page)
  const [box, setBox] = useState<Box>(savedBox);
  const [mode, setMode] = useState<"normal" | "min" | "max">("normal");
  const [moving, setMoving] = useState<null | "move" | "size">(null);
  const grab = useRef({ px: 0, py: 0, box });
  useEffect(() => { const again = () => setBox((b) => fit(b)); window.addEventListener("resize", again); return () => window.removeEventListener("resize", again); }, []);
  const toggleMax = () => setMode((m) => (m === "max" ? "normal" : "max"));
  const toggleMin = () => setMode((m) => (m === "min" ? "normal" : "min"));
  // the title bar moves the window and the corner sizes it; a minimised or maximised window stays where it is
  const drag = (kind: "move" | "size") => ({
    onPointerDown: (e: React.PointerEvent<HTMLElement>) => {
      if (mode !== "normal" || (e.target as HTMLElement).closest("button, a, input, textarea, select")) return;
      e.currentTarget.setPointerCapture(e.pointerId); grab.current = { px: e.clientX, py: e.clientY, box }; setMoving(kind);
    },
    onPointerMove: (e: React.PointerEvent<HTMLElement>) => {
      if (moving !== kind) return; const g = grab.current, dx = e.clientX - g.px, dy = e.clientY - g.py;
      setBox(fit(kind === "move" ? { ...g.box, x: g.box.x + dx, y: g.box.y + dy } : { ...g.box, w: g.box.w + dx, h: g.box.h + dy }));
    },
    onPointerUp: (e: React.PointerEvent<HTMLElement>) => {
      if (moving !== kind) return; try { e.currentTarget.releasePointerCapture(e.pointerId); } catch { /* already released */ } setMoving(null); keepBox(box);
    },
  });
  const winStyle: React.CSSProperties = mode === "max" ? { left: EDGE, top: EDGE, width: `calc(100vw - ${2 * EDGE}px)`, height: `calc(100vh - ${2 * EDGE}px)` }
    : mode === "min" ? { left: Math.max(EDGE, window.innerWidth - Math.min(360, box.w) - 16), top: `calc(100vh - ${HEAD + 16}px)`, width: Math.min(360, box.w), height: HEAD }
    : { left: box.x, top: box.y, width: box.w, height: box.h };
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [chatId, setChatId] = useState<string>(newChatId);
  const [chats, setChats] = useState<Chat[]>([]);
  const [history, setHistory] = useState(false);
  const [now, setNow] = useState(0);
  const started = useRef(0);
  const [busy, setBusy] = useState(false);
  const [text, setText] = useState("");
  const [sync, setSync] = useState<SyncState>({ at: null, error: null });
  const [limits, setLimits] = useState<any>(null);
  const [refine, setRefine] = useState<RefState>(getRefine());
  const [attached, setAttached] = useState<Attachment[]>([]);
  const [reading, setReading] = useState(0);

  const picker = useRef<HTMLInputElement | null>(null);
  const ctl = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement | null>(null);
  const log = useRef<Msg[]>([]);
  log.current = msgs;

  useEffect(() => onSync(setSync), []);
  // coming back from the Claude chat (or any other window): read the database again at once, so what was changed there shows here
  useEffect(() => { const back = () => { if (!document.hidden) void refreshNow(); }; document.addEventListener("visibilitychange", back); window.addEventListener("focus", back);
    return () => { document.removeEventListener("visibilitychange", back); window.removeEventListener("focus", back); }; }, []);
  useEffect(() => onRefine(setRefine), []);
  useEffect(() => { if (sample) sample.limits().then(setLimits).catch(() => setLimits(null)); }, [sample]);
  useEffect(() => { end.current?.scrollIntoView({ block: "end" }); }, [msgs, open]);
  useEffect(() => { closeRefine(); }, [pathname]);
  // the conversations kept for this person: the latest one is opened again, so nothing is lost on a reload
  useEffect(() => { let live = true; void openChats().then((list) => { if (!live) return; setChats(list); if (list[0] && !log.current.length) { setChatId(list[0].id); setMsgs(list[0].msgs); } }); return () => { live = false; }; }, []);
  useEffect(() => {
    if (busy) return; const kept = msgs.filter((m) => !m.pending); if (!kept.length) return;
    const chat: Chat = { id: chatId, title: (kept.find((m) => m.role === "user")?.content ?? "Conversation").slice(0, 70), updatedAt: new Date().toISOString(), estimateId, msgs: kept };
    setChats((list) => [chat, ...list.filter((c) => c.id !== chatId)]);
    void saveChat(chat);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [msgs, busy]);
  // while Claude works, the time it has taken is shown, as it is in a Claude chat
  useEffect(() => { if (!busy) return; const t = window.setInterval(() => setNow(Date.now()), 1000); return () => window.clearInterval(t); }, [busy]);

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

  const tools = (did: (label: string) => void, checked: () => void = () => {}) => {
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
          screen_text: (document.querySelector(getRefine().open ? ".rf-layer" : "#root") as HTMLElement | null)?.innerText.replace(/\n{2,}/g, "\n").slice(0, 40000) }) },
      { name: "library", description: "The scope item library, compactly: each item's si_id, name, group, role, its hours at low / medium / high, and its estimating factor. Give a platform (and optionally a group or words) to list items; with no arguments it lists the platforms and their groups with counts. One call per platform is the fast way to choose items.",
        inputSchema: obj({ platform: str, group: str, q: { type: "string", description: "Words to find in the name or description" } }),
        execute: async (i: any) => {
          if (!i.platform && !i.q) return ((await api.get("/api/scope-items/platforms")).platforms ?? []).map((p: any) => ({ platform: p.platform_name, items: p.item_count, groups: p.groups.map((g: any) => `${g.group_name} (${g.item_count})`) }));
          const found = await api.get(`/api/scope-items?${new URLSearchParams(Object.fromEntries(Object.entries({ platform: i.platform, group: i.group, q: i.q, limit: "200" }).filter(([, v]) => v).map(([k, v]) => [k, String(v)])))}`);
          const rows = (found.items ?? []).map((x: any) => `${x.si_id} | ${x.template_name} | ${x.group_name} | ${x.role_name} | ${x.level_1_hours}/${x.level_2_hours}/${x.level_3_hours} | ${x.estimating_factor ?? "no factor"}${i.q ? ` | ${(x.description ?? "").slice(0, 140)}` : ""}`);
          const text = rows.join("\n");
          return { total: found.total, columns: "si_id | name | group | role | hours low/medium/high | estimating factor", items: text.length > 90000 ? text.slice(0, 90000) + "\n(more: narrow with group or q)" : text };
        } },
      { name: "check_proposal", description: "Check proposed library lines against the library BEFORE you present or build them. Give every line as {si_id, level 1-3, quantity, hours (the figure you intend to state, if any)}. For each line it returns whether the item exists, its real name, platform, role and estimating factor, the hours its level and quantity give, and every problem found (an id that is not in the library, hours that differ from the library, a quantity that does not fit the factor), plus the library total. Present the hours this returns.",
        inputSchema: obj({ lines: { type: "array", items: obj({ si_id: str, level: n, quantity: n, hours: n }, ["si_id"]) } }, ["lines"]),
        execute: async (i: any) => { const out = await checkProposal(Array.isArray(i.lines) ? i.lines : []); checked(); return short(out, 30000); } },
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
      context: undefined };
    const imagesNote = images.length ? `(${images.length} image${images.length === 1 ? "" : "s"} attached: ${images.map((x) => x.name).join(", ")}${canImages ? "" : "; this view cannot send images, so you cannot see them. Say so."})` : "";
    const history = [...log.current.filter((m) => !m.pending), mine];
    setMsgs([...history, { role: "assistant", content: "", pending: true, steps: [] }]);
    started.current = Date.now(); setNow(Date.now());
    setBusy(true); setText(""); setAttached([]); setHistory(false);
    ctl.current = new AbortController();
    // every step Claude takes is shown as it happens, under the answer it belongs to, the way a Claude chat shows its work
    const step = (label: string): ((state: Step["state"]) => void) => {
      let at = -1;
      setMsgs((m) => m.map((x) => { if (!x.pending) return x; const steps = [...(x.steps ?? []), { label, state: "running" as const }]; at = steps.length - 1; return { ...x, steps }; }));
      return (state) => setMsgs((m) => m.map((x) => (x.pending && x.steps && at >= 0 ? { ...x, steps: x.steps.map((st, k) => (k === at ? { ...st, state } : st)) } : x)));
    };
    // The material is put in front of Claude whole: a short document as it is; a long one read in full, part by
    // part, by separate reader calls whose items carry the passage they come from (./grounding). Nothing is cut off.
    let checkedThisTurn = false, readFromServerThisTurn = false;
    const stop = (note?: string) => { setMsgs((m) => [...m.filter((x) => !x.pending), ...(note ? [{ role: "error" as const, content: note }] : [])]); setBusy(false); ctl.current = null; };
    try {
      const direct = new Set(texts.filter((x) => (x.text ?? "").length <= DIRECT_CHARS).map((x) => x.id));
      let room = DIRECT_TOTAL;
      for (const x of texts.filter((y) => direct.has(y.id)).sort((p, q) => (p.text ?? "").length - (q.text ?? "").length)) { const size = (x.text ?? "").length; if (size <= room) room -= size; else direct.delete(x.id); }
      let nextId = 1 + Math.max(0, ...log.current.flatMap((m) => (m.reqIds ?? []).map((id) => Number(id.slice(1)) || 0)));
      const blocks: string[] = [], reqIds: string[] = [];
      for (const x of texts) {
        if (direct.has(x.id)) { blocks.push(asContext(x)); continue; }
        const read = await readWhole(sample, x.name, x.text ?? "", nextId, ctl.current.signal, step);
        nextId += read.ids.length; reqIds.push(...read.ids); blocks.push(read.context);
      }
      if (imagesNote) blocks.push(imagesNote);
      const context = blocks.join("\n\n");
      if (context.length > CONTEXT_BUDGET - 10_000) { stop(`This material is too large for one message, even read part by part (${context.length.toLocaleString()} characters of notes). Attach fewer documents at a time; nothing was sent to Claude.`); return; }
      mine.context = context || undefined; if (reqIds.length) mine.reqIds = reqIds;
    } catch (e: any) {
      stop(e?.code === "cancelled" ? undefined : SAMPLE_COPY[e?.code] ?? "The attached material could not be read by Claude. Send again to retry."); return;
    }
    // what Claude reads: each turn with the text of its attachments; when a long conversation outgrows the
    // budget, the oldest attachments are left out and their turn says so
    let budget = CONTEXT_BUDGET;
    const turns = history.filter((m) => m.role === "user" || m.role === "assistant").slice(-400).reverse().map((m) => {
      let content = m.role === "assistant" && m.checks?.length ? `${m.content}\n\n[Checked by the page after this answer: ${m.checks.join(" ")}]` : m.content;
      if (m.context) { if (m.context.length <= budget) { budget -= m.context.length; content = `${m.context}\n\n${m.content}`; } else content = `(attachments from this turn are no longer included: ${(m.files ?? []).join(", ")})\n\n${m.content}`; }
      return { role: m.role, content };
    }).reverse();
    while (turns.length && turns[0].role !== "user") turns.shift();
    let wrote = false;
    const did = (_label: string) => { wrote = true; };
    let offered: any[] | undefined = limits?.tools ? tools(did, () => { checkedThisTurn = true; }) : undefined;
    // the estimate on screen is read once and put in front of Claude, so the first answer needs no round to find it
    let onScreen = "";
    if (offered && estimateId && !getRefine().open) {
      const finish = step("Read the estimate on screen");
      try { onScreen = `\n\nThe estimate on their screen, as the database has it now:\n${JSON.stringify(await offered.find((t) => t.name === "estimate").execute({}))}`; readFromServerThisTurn = true; finish("done"); } catch { finish("failed"); }
    }
    // where the app limits how many tools one call may carry, the ones an estimate cannot be worked without go first
    const rank = ["look", "library", "check_proposal", "estimate", "build_estimate", "compare_options", "estimator_api", "refine_open", "refine_change", "refine_get", "connectors", "connector_call", "go_to", "connector_tool_schema", "api_routes", "refine_rules", "refine_close"];
    if (offered && limits.tools.maxCount && offered.length > limits.tools.maxCount) offered = [...offered].sort((x, y) => rank.indexOf(x.name) - rank.indexOf(y.name)).slice(0, limits.tools.maxCount);
    offered = offered?.map((t) => ({ ...t, execute: async (input: any, context: any) => { const finish = step(stepLabel(t.name, input)); try { const out = await t.execute(input, context); if (["estimate", "build_estimate", "estimator_api", "compare_options"].includes(t.name)) readFromServerThisTurn = true; finish("done"); return out; } catch (e) { finish("failed"); throw e; } } }));
    const here = `They are on the screen ${pathname}${estimateId ? ` (estimate ${estimateId}${shownRevision ? `, revision ${shownRevision}` : ""})` : ""}` +
      `${getRefine().open ? ", with the refinement space open" : ""}.${offered ? "" : " In this view you have no tools, so advise only."}${onScreen}`;
    // the answer keeps the steps that led to it and how long it took
    const settle = (final: Msg[]) => setMsgs((m) => { const live = m.find((x) => x.pending); const took = Date.now() - started.current;
      return [...m.filter((x) => !x.pending), ...final.map((f, k) => (k === 0 && f.role === "assistant" ? { ...f, steps: live?.steps, tookMs: took } : f)),
        ...(final[0]?.role !== "assistant" && live?.steps?.length ? [] : [])]; });
    try {
      // the most capable model the person's plan gives this page, thinking hard whenever there is material or an
      // estimate to reason about; the answer says which tier actually ran
      const tiers: string[] = limits?.modelTiers ?? ["default", "complex", "quick"];
      const top = tiers.includes("complex") ? "complex" : tiers.includes("inherit") ? "inherit" : "default";
      // every ask is read and reasoned about in full
      const deep = true;
      const out = await sample([{ role: "user", content: `${FRAME}\n\n${here}` }, ...turns], {
        cache: false, signal: ctl.current.signal, tools: offered, modelTier: top, effort: deep ? "high" : "medium",
        ...(canImages && images.length ? { images: images.slice(0, limits.images.maxCount).map((x) => x.blob as Blob) } : {}),
        onText: ({ text: t }: { text: string }) => setMsgs((m) => m.map((x) => (x.pending ? { ...x, content: t } : x))),
      });
      // the page checks the answer itself: ids against the library, hours through check_proposal, every item of the material accounted for
      const audit = await auditAnswer(out.text, { requirementIds: history.flatMap((m) => m.reqIds ?? []), newRequirementIds: mine.reqIds, checkedThisTurn, readFromServerThisTurn }).catch(() => ({ warnings: [] as string[], good: [] as string[] }));
      settle([{ role: "assistant", content: out.text, checks: audit.warnings, confirmed: audit.good, tier: out.modelTierApplied }]);
    } catch (e: any) {
      const kept: Msg[] = e?.text ? [{ role: "assistant", content: e.text }] : [];
      if (e?.code !== "cancelled") kept.push({ role: "error", content: e?.code === "image_rejected" ? "Claude could not take one of the images. Try a JPEG or PNG." : SAMPLE_COPY[e?.code] ?? "Claude could not finish. Send again to retry." });
      settle(kept);
    }
    setBusy(false); ctl.current = null;
    if (wrote) refreshScreens();
  };

  const startChat = () => { setChatId(newChatId()); setMsgs([]); setAttached([]); setHistory(false); };

  const ideas = refine.open
    ? ["Cut the price by 10% and show me two ways to get there.", "What happens if the Project Manager is at 15% instead of 25%?", "Bill the Principal Consultant at $300 and add a week of post go-live."]
    : estimateId
      ? ["Where is this estimate heaviest, and what would you trim?", "Open a refinement and try Offshore delivery with a 15% contingency.", "Explain how the staffing plan was worked out."]
      : ["Build an estimate from the scoping documents I attach.", "Start an estimate for an Agentforce pilot at a regional bank and draft its scope.", "Which of my estimates need recalculating?"];

  const work = (m: Msg) => {
    const steps = m.steps ?? []; if (!m.pending && !steps.length) return null;
    const secs = Math.max(1, Math.round((m.pending ? now - started.current : m.tookMs ?? 0) / 1000));
    const running = steps.find((st) => st.state === "running");
    return (
      <details className="cx-work" open={m.pending ? true : undefined}>
        <summary>{m.pending ? `${running ? running.label : m.content ? "Writing" : "Thinking"}… ${secs}s` : `Worked for ${secs}s${steps.length ? ` · ${steps.length} step${steps.length === 1 ? "" : "s"}` : ""}${m.tier ? ` · ${m.tier === "complex" ? "most capable model" : `${m.tier} model`}` : ""}`}</summary>
        {steps.length > 0 && <ol>{steps.map((st, k) => <li key={k} className={st.state}>{st.state === "done" ? "✓" : st.state === "failed" ? "✕" : "…"} {st.label}</li>)}</ol>}
      </details>
    );
  };

  return (
    <>
      <div className="cx-bar">
        <button className="cx-sync" title="Read the database again now" onClick={() => void refreshNow()}>
          <span className={sync.error ? "cx-dot off" : "cx-dot"} />
          {sync.error ? "Sync paused" : sync.at ? `In sync · ${new Date(sync.at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}` : "Connecting"}
        </button>
        {canRefine && estimateId && !refine.open && <button className="cx-refine" onClick={() => void startRefine()}>Refine freely</button>}
        {sample && !open && <button className="cx-here" aria-expanded={false} title="A quick question answered here in the page" onClick={() => { setOpen(true); setMode("normal"); }}>Ask here</button>}
      </div>
      {open && sample && (
        <aside className={`cx-panel cx-win ${mode}${moving ? " moving" : ""}`} aria-label="Claude" style={winStyle}
               onDragOver={(e) => { e.preventDefault(); }} onDrop={(e) => { e.preventDefault(); void attach(e.dataTransfer.files); }}>
          <header {...drag("move")} onDoubleClick={(e) => { if (!(e.target as HTMLElement).closest("button")) toggleMax(); }}>
            <b>Claude</b>
            {mode !== "min" && chats.length > 0 && !busy && <button className="linklike" aria-expanded={history} onClick={() => setHistory(!history)}>{history ? "Back" : "Chats"}</button>}
            {mode !== "min" && msgs.length > 0 && !busy && <button className="linklike" onClick={startChat}>New chat</button>}
            <button type="button" className="cx-winbtn" aria-label={mode === "min" ? "Restore Claude's window" : "Minimise Claude's window"} title={mode === "min" ? "Restore" : "Minimise"} onClick={toggleMin}>{mode === "min" ? ICON.up : ICON.min}</button>
            <button type="button" className="cx-winbtn" aria-label={mode === "max" ? "Restore Claude's window" : "Maximise Claude's window"} title={mode === "max" ? "Restore" : "Maximise"} onClick={toggleMax}>{mode === "max" ? ICON.restore : ICON.max}</button>
            <button className="cx-close" aria-label="Close Claude" title="Close" onClick={() => setOpen(false)}>×</button>
          </header>
          {history ? (
            <div className="cx-msgs">
              <div className="cx-hint">Your conversations, kept in {chatsKeptIn() === "database" ? "this app's storage, private to you" : "this browser"}.</div>
              {chats.map((c) => (
                <div key={c.id} className={`cx-chat${c.id === chatId ? " on" : ""}`}>
                  <button className="cx-chat-open" onClick={() => { setChatId(c.id); setMsgs(c.msgs); setHistory(false); }}>
                    <b>{c.title}</b><span>{new Date(c.updatedAt).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })} · {c.msgs.filter((m) => m.role !== "error").length} messages</span></button>
                  <button className="cx-close" aria-label={`Delete the conversation ${c.title}`} title="Delete this conversation"
                          onClick={() => { void deleteChat(c.id); setChats((list) => list.filter((x) => x.id !== c.id)); if (c.id === chatId) { setChatId(newChatId()); setMsgs([]); } }}>×</button>
                </div>))}
            </div>
          ) : (
          <div className="cx-msgs">
            {msgs.length === 0 && (<div className="cx-empty">
              <div className="cx-hello">How can I help with this estimate?</div>
              <div className="cx-hint">Describe the work or attach the scoping material (PDF, Word, Excel, PowerPoint, text or images). I will propose the scope, we can go back and forth on it, and I build the estimate when you say so.</div>
              {ideas.map((t) => <button key={t} className="cx-idea" onClick={() => { if (attached.length || !/attach/.test(t)) void ask(t); else picker.current?.click(); }}>{t}</button>)}
            </div>)}
            {msgs.map((m, i) => m.role === "assistant"
              ? <div key={i} className="cx-msg assistant">{work(m)}{m.content ? <Markdown text={m.content} /> : null}
                  {m.checks?.length ? <div className="cx-checks bad">{m.checks.map((c, k) => <p key={k}>⚠ {c}</p>)}</div> : null}
                  {m.confirmed?.length ? <div className="cx-checks">{m.confirmed.map((c, k) => <p key={k}>✓ {c}</p>)}</div> : null}</div>
              : m.role === "user"
                ? <div key={i} className="cx-msg user">{m.files?.length ? <div className="cx-files">{m.files.map((f) => <span key={f} className="cx-file">{f}</span>)}</div> : null}{m.content}</div>
                : <div key={i} className="cx-msg error">{m.content}</div>)}
            <div ref={end} />
          </div>)}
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
            <div className="cx-actions">
              <input ref={picker} id="cx-attach" type="file" multiple hidden accept=".pdf,.docx,.pptx,.xlsx,.xlsm,.xls,.csv,.txt,.md,.json,.xml,.html,image/*" onChange={(e) => { void attach(e.target.files); e.target.value = ""; }} />
              <button type="button" className="cx-attach" aria-label="Attach files" title="Attach scoping material" onClick={() => picker.current?.click()}>＋ Attach</button>
              <span className="cx-plan">{"Claude's most capable model, on your plan"}</span>
              {busy ? <button type="button" className="secondary" onClick={() => ctl.current?.abort()}>Stop</button>
                    : <button type="submit" className="primary-btn" disabled={reading > 0 || (!text.trim() && !attached.some((a) => !a.error))}>Send</button>}
            </div>
          </form>
          {mode === "normal" && <div className="cx-corner" role="separator" aria-label="Drag to resize Claude's window" title="Drag to resize" {...drag("size")} />}
        </aside>
      )}
    </>
  );
}
