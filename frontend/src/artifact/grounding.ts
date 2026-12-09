/** What keeps Claude's answers tied to the library and to the material, checked by the page itself.
 *
 * Three things a language model must not be trusted to do unaided in an estimating tool, done here in code:
 *   - the library is read whole, once, and every scope item id and hour figure Claude proposes is checked
 *     against it (`checkProposal`, `auditAnswer`);
 *   - a long document is read in full, part by part, by separate reader calls, and every extracted item
 *     carries a verbatim quote that is looked up in the document's own text (`readWhole`);
 *   - when the material arrived as numbered requirements, an answer that proposes scope is checked for the
 *     requirement ids it did not account for (`auditAnswer`).
 * Nothing here decides scope or hours; it only reports what does not match.
 */
import { SERVER, getMcp } from "./api";

/* ------------------------------------------------------------------ library */

export type LibItem = { si_id: string; name: string; platform: string; group: string; role: string; hours: [number, number, number]; factor: string | null };
let lib: Promise<Map<string, LibItem>> | null = null;
const key = (id: string) => id.trim().toUpperCase();

/** The whole scope item library, read once through the connector (in pages) and kept for this visit. */
export function wholeLibrary(): Promise<Map<string, LibItem>> {
  if (lib) return lib;
  const load = async () => {
    const out = new Map<string, LibItem>();
    const PAGE = 100;
    for (let offset = 0, total = Infinity; offset < total; offset += PAGE) {
      const res = await getMcp().callTool(SERVER, "search_scope_items", { limit: PAGE, offset }, { cache: { staleTime: 600000, gcTime: 3600000 } });
      const page = res?.payload ?? res?.structuredContent;
      const items: any[] = page?.items ?? [];
      total = Number(page?.total ?? 0);
      for (const x of items) out.set(key(String(x.si_id)), { si_id: String(x.si_id), name: String(x.template_name ?? ""), platform: String(x.platform_name ?? ""), group: String(x.group_name ?? ""),
        role: String(x.role_name ?? ""), hours: [Number(x.level_1_hours), Number(x.level_2_hours), Number(x.level_3_hours)], factor: x.estimating_factor ?? null });
      if (!items.length) break;
    }
    if (!out.size) throw new Error("The library could not be read.");
    return out;
  };
  lib = load().catch((e) => { lib = null; throw e; });
  return lib;
}

export type ProposedLine = { si_id?: unknown; level?: unknown; quantity?: unknown; hours?: unknown };

/** Each proposed library line as the library has it: whether the item exists, its real name, role and factor,
 * and the hours its level and quantity give. Every mismatch with what Claude stated is listed as a problem. */
export async function checkProposal(lines: ProposedLine[]) {
  const items = await wholeLibrary();
  let total = 0, problems = 0;
  const checked = (lines ?? []).slice(0, 200).map((l) => {
    const id = String(l.si_id ?? "").trim(), item = items.get(key(id));
    const issues: string[] = [];
    if (!item) { problems++; return { si_id: id, in_library: false, problems: [`${id || "(no id)"} is not a scope item in the library. Do not propose it; find the right item with \`library\`, or make it a custom line and say so.`] }; }
    let level = l.level == null ? 2 : Number(l.level);
    if (![1, 2, 3].includes(level)) { issues.push(`Level ${String(l.level)} is not 1, 2 or 3; 2 (medium) is used here.`); level = 2; }
    let quantity = l.quantity == null ? 1 : Number(l.quantity);
    if (!(quantity > 0)) { issues.push(`Quantity ${String(l.quantity)} is not a positive number; 1 is used here.`); quantity = 1; }
    const fixed = /fixed/i.test(item.factor ?? "");
    if (fixed && quantity !== 1) issues.push(`Its estimating factor is "${item.factor}", so the quantity is normally 1, not ${quantity}. Keep ${quantity} only if the material says the work repeats, and say why.`);
    if (!fixed && item.factor && l.quantity == null) issues.push(`Its estimating factor is "${item.factor}": the quantity is that count, taken from the material. None was given, so 1 is used; if the material does not state the count, ask.`);
    const hours = item.hours[level - 1] * quantity;
    if (l.hours != null && Math.abs(Number(l.hours) - hours) > 0.01) issues.push(`You stated ${String(l.hours)} hours; the library gives ${hours} (level ${level} is ${item.hours[level - 1]} h × quantity ${quantity}). Show ${hours}, or say explicitly that you propose an override and why.`);
    total += hours; problems += issues.length;
    return { si_id: item.si_id, in_library: true, name: item.name, platform: item.platform, group: item.group, role: item.role, estimating_factor: item.factor ?? "none recorded",
      level, quantity, level_hours: { low: item.hours[0], medium: item.hours[1], high: item.hours[2] }, hours, ...(issues.length ? { problems: issues } : {}) };
  });
  return { lines: checked, library_hours_total: total, problems_found: problems,
    note: problems ? "Resolve each problem before presenting the proposal, or state it plainly to the person." : "Every line matches the library. Present these hours as they are." };
}

/* ---------------------------------------------------------- reading in full */

/** A document longer than this is read part by part instead of being put in front of Claude raw. */
export const DIRECT_CHARS = 150_000;
/** Together, the documents put in front of Claude raw in one turn stay under this. */
export const DIRECT_TOTAL = 380_000;
const PART_CHARS = 36_000;
const MAX_PARTS = 120;

const plain = (s: string) => s.toLowerCase().replace(/[‘’“”"'`]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
/** Whether a quote stands in a part: as written; or with spacing and line-break hyphenation ignored (a PDF breaks words);
 * or, where the reader used an ellipsis, when every piece of it does. Short fragments prove nothing and do not count. */
export function quoted(quote: string, part: string): boolean {
  const hay = plain(part), tight = hay.replace(/ /g, "");
  const pieces = quote.split(/\.{3,}|…/).map(plain).filter(Boolean);
  if (!pieces.length || pieces.join(" ").length < 12) return false;
  return pieces.every((piece) => piece.length >= 8 && (hay.includes(piece) || tight.includes(piece.replace(/ /g, ""))));
}

/** The document cut where it already divides ([page n], [sheet: x], [slide n]), packed into parts. */
export function parts(text: string): string[] {
  const segments = text.split(/\n(?=\[(?:page \d+|sheet: [^\]]+|slide \d+)\])/);
  const pieces: string[] = [];
  for (const seg of segments) {
    if (seg.length <= PART_CHARS) { pieces.push(seg); continue; }
    const head = /^\[[^\]]+\]/.exec(seg)?.[0] ?? "";
    let buf = "";
    for (const line of seg.split("\n")) {
      if (buf.length + line.length + 1 > PART_CHARS && buf) { pieces.push(buf); buf = head ? `${head} (continued)\n` : ""; }
      buf += (buf ? "\n" : "") + (line.length > PART_CHARS ? line.slice(0, PART_CHARS) : line);
    }
    if (buf) pieces.push(buf);
  }
  const out: string[] = []; let cur = "";
  for (const p of pieces) { if (cur && cur.length + p.length + 1 > PART_CHARS) { out.push(cur); cur = ""; } cur += (cur ? "\n" : "") + p; }
  if (cur) out.push(cur);
  return out;
}

const READER = (name: string, k: number, n: number, part: string) =>
  `You are reading part ${k} of ${n} of "${name}", material for scoping a Salesforce services engagement. A colleague will build an estimate from your notes and will NOT see this text, so nothing that sizes or shapes the work may be lost.\n\n` +
  "Extract EVERY distinct item in this part that affects scope or effort: requirements, deliverables, features, integrations (and the systems named), data migrations (objects, sources, volumes), user groups and counts, business units, environments, reports, automations, training and change work, constraints, dates, stated assumptions and explicit exclusions. One item per element; split compound sentences. " +
  "Use the document's own terms. Do NOT infer, generalise or add anything that is not written in this part. If a number is written (a count, a volume, a date) put it in `quantities` exactly as written.\n\n" +
  "Reply with ONLY a JSON array (no other text). Each element: {\"text\": the item in one or two sentences, \"kind\": one of requirement|integration|data|users|constraint|assumption|exclusion|other, " +
  "\"platform\": the product or system named for it, or \"\", \"quantities\": the numbers written that size it, or \"\", \"where\": the [page N], [sheet: X] or [slide N] marker it sits under, or \"\", " +
  "\"quote\": 6 to 20 consecutive words copied EXACTLY from the text that support it}. If this part holds nothing relevant, reply [].\n\n" +
  `<part>\n${part}\n</part>`;

export type ReadResult = { context: string; ids: string[]; items: number; unverified: number; failed: number; parts: number };

/** Read one whole document part by part with separate reader calls (two at a time), and return its items as
 * numbered requirements. Every item's quote is looked up in the part it came from; one that is not found is
 * kept but marked, so Claude and the person both know it is unconfirmed. A part that could not be read is
 * named as unread: nothing is passed off as complete when it is not. */
export async function readWhole(sample: any, name: string, text: string, firstId: number, signal: AbortSignal,
                                progress: (label: string) => (state: "done" | "failed") => void): Promise<ReadResult> {
  const all = parts(text), chunks = all.slice(0, MAX_PARTS);
  const found: (any[] | null)[] = new Array(chunks.length).fill(null);
  let next = 0;
  const worker = async () => {
    for (;;) {
      const k = next++; if (k >= chunks.length) return;
      const finish = progress(`Read ${name}: part ${k + 1} of ${chunks.length}`);
      try {
        const got = await sample.json(READER(name, k + 1, chunks.length, chunks[k]), { modelTier: "default", signal });
        found[k] = Array.isArray(got) ? got : []; finish("done");
      } catch (e: any) { if (e?.code === "cancelled") throw e; finish("failed"); }
    }
  };
  await Promise.all([worker(), worker()]);

  const lines: string[] = [], ids: string[] = []; let n = firstId, unverified = 0, failed = 0;
  const unread: string[] = [];
  chunks.forEach((chunk, k) => {
    const got = found[k];
    if (!got) { failed++; unread.push(`part ${k + 1} (${(/\[[^\]]+\]/.exec(chunk)?.[0] ?? "no marker")} onwards)`); return; }
    for (const it of got) {
      const body = String(it?.text ?? "").trim(); if (!body) continue;
      const quote = String(it?.quote ?? "").trim(), ok = quoted(quote, chunk);
      if (!ok) unverified++;
      const id = `R${n++}`; ids.push(id);
      const tags = [String(it?.where ?? "").trim(), String(it?.kind ?? "").trim(), String(it?.platform ?? "").trim(), String(it?.quantities ?? "").trim()].filter(Boolean).join("; ");
      lines.push(`${id}${tags ? ` (${tags})` : ""}: ${body.replace(/\s+/g, " ")}${ok ? ` — "${quote.replace(/\s+/g, " ").replace(/"/g, "'")}"` : " — UNCONFIRMED: the supporting quote was not found in the document; check with the person before relying on it"}`);
    }
  });
  const dropped = all.length > chunks.length ? ` Only the first ${chunks.length} of ${all.length} parts were read; the rest of the document was NOT read.` : "";
  const note = `the whole document (${text.length.toLocaleString()} characters) was read in ${chunks.length} part${chunks.length === 1 ? "" : "s"} by separate reader passes and is given here as ${lines.length} numbered items, each with the passage it comes from` +
    `${unverified ? `; ${unverified} item${unverified === 1 ? " is" : "s are"} marked UNCONFIRMED` : ""}${failed ? `; NOT READ: ${unread.join(", ")}. Tell the person these parts were not read` : ""}.${dropped}`;
  return { context: `<attachment name="${name.replace(/"/g, "'")}" note="${note.replace(/"/g, "'")}">\n${lines.join("\n")}\n</attachment>`, ids, items: lines.length, unverified, failed: failed + (all.length - chunks.length), parts: all.length };
}

/* ------------------------------------------------------------------- audit */

const expand = (text: string): Set<string> => {
  const seen = new Set<string>();
  for (const m of text.matchAll(/\bR(\d+)\s*(?:-|–|—|to|through)\s*R?(\d+)\b/gi)) { const a = Number(m[1]), b = Number(m[2]); if (b >= a && b - a <= 500) for (let k = a; k <= b; k++) seen.add(`R${k}`); }
  for (const m of text.matchAll(/\bR(\d+)\b/g)) seen.add(`R${m[1]}`);
  return seen;
};

/** What the page found when it checked an answer: scope item ids that are not in the library, a proposal whose
 * hours were not run through `check_proposal`, and requirement ids a proposal did not account for. Empty when
 * there is nothing to say. `good` carries what was confirmed, for the person to see. */
export async function auditAnswer(answer: string, opts: { requirementIds: string[]; newRequirementIds?: string[]; checkedThisTurn: boolean; readFromServerThisTurn?: boolean }): Promise<{ warnings: string[]; good: string[] }> {
  const warnings: string[] = [], good: string[] = [];
  const cited = Array.from(new Set(Array.from(answer.matchAll(/\bSI-[A-Z0-9]+-\d+\b/gi)).map((m) => m[0].toUpperCase())));
  if (cited.length) {
    try {
      const items = await wholeLibrary();
      const unknown = cited.filter((id) => !items.has(id));
      if (unknown.length) warnings.push(`Not in the library: ${unknown.join(", ")}. Treat ${unknown.length === 1 ? "this line" : "these lines"} as wrong until corrected.`);
      else good.push(`All ${cited.length} scope item id${cited.length === 1 ? "" : "s"} in this answer exist in the library.`);
    } catch { warnings.push("The scope item ids in this answer could not be checked against the library just now."); }
  }
  const proposes = cited.length >= 3 && /\|/.test(answer);
  // hours quoted from an estimate the server returned in this turn are the server's own; only hours Claude put together unaided are in question
  if (proposes && !opts.checkedThisTurn && !opts.readFromServerThisTurn) warnings.push("The hours in this answer were not checked against the library, or read from the Estimator, in this turn. Ask Claude to check the proposal before relying on them.");
  if (proposes && opts.checkedThisTurn) good.push("The proposal's hours were calculated from the library by the page, not by Claude.");
  // coverage is owed by an answer that works from the numbered material: the turn the material arrived in, or any later answer that cites it
  const seen = expand(answer), citesMaterial = opts.requirementIds.some((id) => seen.has(id));
  if (proposes && opts.requirementIds.length && ((opts.newRequirementIds?.length ?? 0) > 0 || citesMaterial)) {
    const missing = opts.requirementIds.filter((id) => !seen.has(id));
    if (missing.length) warnings.push(`${missing.length} of the ${opts.requirementIds.length} items read from the material are not accounted for in this answer: ${missing.slice(0, 40).join(", ")}${missing.length > 40 ? ", …" : ""}. Ask Claude to cover them.`);
    else good.push(`All ${opts.requirementIds.length} items read from the material are accounted for.`);
  }
  return { warnings, good };
}
