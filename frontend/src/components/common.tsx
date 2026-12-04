import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../api";

export function Badge({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  const cls = status.toLowerCase().replaceAll("_", "-");
  return <span className={`badge ${cls}`}>{status.replaceAll("_", " ")}</span>;
}

export function ErrorNotice({ error, onDismiss }: { error: ApiError | Error | null; onDismiss?: () => void }) {
  if (!error) return null;
  return (
    <div className="error-notice" role="alert" data-testid="error-notice">
      {error.message}
      {onDismiss && (
        <button className="secondary" style={{ marginLeft: "0.6rem" }} onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}

export function Notice({ text, onDismiss }: { text: string | null; onDismiss?: () => void }) {
  if (!text) return null;
  return (
    <div className="notice" role="status" data-testid="notice">
      {text}
      {onDismiss && (
        <button className="secondary" style={{ marginLeft: "0.6rem" }} onClick={onDismiss}>
          Dismiss
        </button>
      )}
    </div>
  );
}

/** Small data loader hook: fetch on mount and whenever deps change.
 *
 * `reload()` returns a promise that settles when THAT fetch has landed, so a
 * caller that must not clear its own state until the server's copy is on
 * screen can wait for it (the workspace's Save does exactly that). A newer
 * fetch always wins over an older one still in flight; a failed fetch keeps the
 * last good data and reports the error beside it. */
export function useLoad<T>(fn: () => Promise<T>, deps: any[]): [T | null, () => Promise<void>, ApiError | null] {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const seq = useRef(0);
  const live = useRef(true);
  useEffect(() => () => { live.current = false; }, []);
  const run = useCallback(async () => {
    const mine = ++seq.current;
    try {
      const d = await fnRef.current();
      if (live.current && mine === seq.current) { setData(d); setError(null); }
    } catch (e) {
      if (live.current && mine === seq.current) setError(e as ApiError);
    }
  }, []);
  useEffect(() => {
    run();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  // The artifact build raises this when the database changed under the screen
  // (src/artifact/api.ts). Nothing in the web application raises it.
  useEffect(() => {
    const again = () => { void run(); };
    window.addEventListener("estimator:refresh", again);
    return () => window.removeEventListener("estimator:refresh", again);
  }, [run]);
  return [data, run, error];
}

/** Asking the person a yes/no or for a line of text.
 *
 * The browser's own dialogs here. They are behind this object because a page
 * framed by the Claude app is not allowed to open them, so the artifact build
 * replaces these two with dialogs drawn in the page (src/artifact/dialogs.ts). */
export const dialogs = {
  confirm: async (message: string): Promise<boolean> => window.confirm(message),
  prompt: async (message: string): Promise<string | null> => window.prompt(message),
};

/** The complexity tiers, named the one way the whole interface names them.
 *
 * A Scope Item's three hour figures are complexity tiers — Low, Medium and
 * High. They are NOT the Capability Catalogue's levels, where L1 is a
 * capability, L2 a sub-capability, L3 a platform and L4 a feature area. Both
 * appear in the same views (the Capability rail beside the item cards, the
 * legal-set picker beside the hours fields), so writing a tier as "L1" made one
 * word mean two things on one screen. Low / Medium / High is also what the
 * revision's own overall complexity setting uses, so the two now agree.
 *
 * Read a tier through these; never spell one out at the call site. */
export const TIER_LABELS: Record<number, string> = { 1: "Low", 2: "Medium", 3: "High" };

/** The same three, shortened for the catalogue card's hour chips where a full
 * word does not fit. */
export const TIER_SHORT: Record<number, string> = { 1: "LOW", 2: "MED", 3: "HIGH" };

export const TIERS = [1, 2, 3];

/** The estimating factor, read as what it is: a mode, not a label.
 *
 * The same rule as backend/app/factor.py and migration 0008's classification:
 * "Fixed Estimate" is fixed, any other text is per unit with the text as the
 * unit, and no text at all is undefined. Undefined is a label on the screen
 * only — the 13 blank source factors stay NULL in the database, and nothing
 * here writes one (CLAUDE.md). Every screen that shows a factor goes through
 * this, so it reads the same in the catalogue, the workspace, the results and
 * the workbook (product owner, 2026-09-30). */
export type FactorMode = "FIXED" | "PER_UNIT" | "UNDEFINED";
export const FIXED_FACTOR = "Fixed Estimate";

export function factorMode(text: string | null | undefined): FactorMode {
  const t = (text ?? "").trim();
  if (!t) return "UNDEFINED";
  return t === FIXED_FACTOR ? "FIXED" : "PER_UNIT";
}

export function factorLabel(text: string | null | undefined): string {
  const mode = factorMode(text);
  if (mode === "FIXED") return "Fixed estimate";
  if (mode === "PER_UNIT") return `Per unit — ${(text ?? "").trim()}`;
  return "Undefined";
}

/** A fixed row counted more than once. It still resolves as quantity × hours
 * — nothing holds it flat — but a reviewer should see it (FIXED_WITH_QUANTITY
 * in the calculation's warnings). */
export function isFixedWithQuantity(text: string | null | undefined, quantity: unknown): boolean {
  return factorMode(text) === "FIXED" && Number(quantity) > 1;
}

/** The factor as a quiet inline label; an undefined one is marked, so a blank
 * source field is visible rather than silently reading as fixed. */
export function FactorLabel({ value }: { value: string | null | undefined }) {
  const mode = factorMode(value);
  return (
    <span className={mode === "UNDEFINED" ? "blank-marker" : undefined} data-factor-mode={mode}>
      {factorLabel(value)}
    </span>
  );
}

/** What the calculation's warning codes mean, in words a consultant reads.
 * The validation summary used to print the codes themselves. */
export const WARNING_LABELS: Record<string, string> = {
  BLANK_ESTIMATING_FACTOR: "Estimating factor is undefined in the source",
  CUSTOM_LINE: "Custom line — not from the library",
  OVERRIDE_PRESENT: "Hours adjusted for this deal",
  FIXED_WITH_QUANTITY: "Fixed estimate with a quantity above 1 — review",
};

export function BlankAware({ value }: { value: string | null }) {
  return value ? <>{value}</> : <span className="blank-marker">blank in the source</span>;
}

/** What a mapping row's `origin` means, in the words a reviewer needs.
 *
 * The stored value is provenance and stays exactly as it is: PROTOTYPE really
 * does mean "seeded from the evidence gathered during discovery", which is what
 * makes those rows PROPOSED and in front of a reviewer in the first place.
 * Printing the enum label raw made the deployed application look like it was
 * still wired to a prototype, which it is not — so the screen says what the
 * value means and the database keeps what it recorded.
 */
export const ORIGIN_LABELS: Record<string, string> = {
  PROTOTYPE: "Seeded from discovery evidence",
  USER: "Proposed by a person",
  INHERITED: "Inherited from the Group",
  SYNC: "Carried forward by a catalogue release",
  PUBLICATION: "Written when the Scope Item was published",
};

export function Origin({ value }: { value: string | null | undefined }) {
  if (!value) return null;
  return (
    <span className="origin" title={`Recorded in the database as ${value}`} data-origin={value}>
      {ORIGIN_LABELS[value] ?? value.replaceAll("_", " ").toLowerCase()}
    </span>
  );
}

/** Start a download that was minted by an awaited request.
 *
 * NOT window.open. By the time an export job has been created and its signed
 * link has come back, the click that started it is long over — and a popup
 * opened outside the user-gesture window is blocked by default in Safari and
 * Firefox. The job was created, the audit row written and the green notice
 * shown, and no tab ever appeared; the link expires in ten minutes and only an
 * Administrator can mint another (PLAN.md §25). A same-tab navigation to a
 * download is not a popup and is not blocked: the browser keeps the page and
 * saves the file. */
export function startDownload(url: string) {
  files.download(url);
}

/** Handing a file to the person.
 *
 * The browser's own ways here: a same-tab download of a link, and a file made from text. They sit
 * behind this object because a page framed by the Claude app may start neither, so the artifact
 * build replaces both (src/artifact/main.tsx) with a save through the Claude app. */
export const files = {
  download: (url: string): void => browserDownload(url),
  /** The server's own CSV of a table, in a new tab (the Analytics figures). */
  openCsv: (url: string): void => { window.open(url, "_blank", "noopener"); },
  saveText: (name: string, text: string, type = "text/csv;charset=utf-8"): void => {
    const href = URL.createObjectURL(new Blob([text], { type }));
    const a = document.createElement("a");
    a.href = href; a.download = name; a.click();
    setTimeout(() => URL.revokeObjectURL(href), 1000);
  },
};

function browserDownload(url: string) {
  const a = document.createElement("a");
  a.href = url;
  // `download` is what keeps this a download rather than a navigation. These
  // links are same-origin (/api/exports/…), so the browser honours it — and
  // without it a refusal (403 DOWNLOAD_LINK_EXPIRED, 404, 410) is ordinary
  // JSON, which the browser would render IN PLACE, throwing the person out of
  // the application and taking any staged working set with it. The server's
  // Content-Disposition names the file; the empty string here only says "treat
  // this as a download".
  a.download = "";
  a.style.display = "none";
  document.body.appendChild(a);
  a.click();
  a.remove();
}


/** The words every screen prints for an offering decision (PLAN.md §31.2.8 e).
 *
 * The same table as backend/app/offering_link/labels.py; test_offering_labels.py
 * keeps the two in step. A word means one thing on the catalogue card, the
 * trace panel, Scope Item Maintenance, the Candidates drawer, the estimate line
 * and the connector. */
/** offering · [data product ·] capability, by name where the row carries one
 * (three fields, printed apart — v5.5). */
export function targetWords(d: any): string {
  const off = d.offering_name ?? d.gtm_offering_id ?? d.offering_id;
  const dp = d.data_product_offering_name ?? d.data_product_offering_id ?? d.sub_offering_id;
  const cap = d.capability_name ?? d.capability_id;
  const parts: any[] = [off];
  if (dp) parts.push(dp);
  if (cap && (!dp || cap !== off)) parts.push(cap);
  return parts.filter(Boolean).map(String).join(" · ");
}

export function decisionLabel(d: any | null | undefined): string {
  if (!d || !d.link_status) return "No offering decision yet";
  const state = d.mapping_status;
  const dmod = (d.gtm_offering_id ?? d.offering_id) === "OFF-DMOD";
  if (state === "PROPOSED" || state === "IN_REVIEW") {
    if (d.link_status === "PRODUCTISED") return `Offering decision awaiting review · suggested ${targetWords(d)}`;
    if (d.link_status === "GAP") return `Offering decision awaiting review · suggested not productised (${d.gap_candidate_offering ?? d.gap_cluster_id})`;
    if (d.link_status === "DELIVERY_SERVICE") return `Offering decision awaiting review · suggested delivery service (${serviceWords(d.service_type)})`;
    return "Offering decision awaiting review · suggested enabling";
  }
  if (state === "REJECTED") return "Offering decision rejected · awaiting a replacement";
  if (d.link_status === "PRODUCTISED") {
    let text = `Productised · ${targetWords(d)}`;
    if (d.capability_confirmed === false) text += dmod ? " (data product to confirm)" : " (capability to confirm)";
    else if (d.auto_unconfirmed) text += " (auto, unconfirmed)";
    return text;
  }
  if (d.link_status === "GAP") return `Offering gap (IP signal): ${d.gap_candidate_offering ?? d.gap_cluster_id}`;
  if (d.link_status === "DELIVERY_SERVICE") {
    return `Delivery service · ${serviceWords(d.service_type)}` + (d.auto_unconfirmed ? " (auto, unconfirmed)" : "");
  }
  const enables: string[] = d.enables_offering_names ?? d.enables_offering_ids ?? [];
  return "Enabling · set-up for " + (enables.length ? enables.join(", ") : "the offerings it serves");
}

export function resolutionLabel(r: any | null | undefined, lineKind?: string | null): string {
  if (!r || !r.method || r.method === "NEW_ROW") {
    return lineKind === "CUSTOM" ? "Custom · not in the library · no offering" : "Not resolved to an offering";
  }
  const off = r.offering_name ?? r.gtm_offering_id ?? r.offering_id;
  const target = targetWords(r);
  // a superseded revision printing the mapping of record's answer where it stores none says so (PLAN.md §42)
  const note = r.from_current_record ? " (current mapping of record; this revision was frozen before the decision was approved)" : "";
  switch (r.method) {
    case "OVERRIDE": return `Overridden to ${target} — "${r.override_reason ?? ""}"` + note;
    case "OF_RECORD":
    case "HEADER_MATCH": return target + note;
    case "OFF_HEADER_CAPABILITY": return `${target} — not among this deal's offerings` + note;
    case "NOT_PRODUCTISED": return `Offering gap (IP signal): ${r.gap_candidate_offering ?? r.gap_cluster_id}` + note;
    case "HEADER_ENABLING": return `${off} · shared foundation this item enables` + note;
    case "DELIVERY_SERVICE": {
      const words = serviceWords(r.service_type);
      return (off ? `Delivery service · ${words} · under ${off}` : `Delivery service · ${words}`) + note;
    }
    case "ENABLING": return (off ? `Enabling · set-up for ${off}` : "Enabling · platform set-up") + note;
    default: return String(r.method);
  }
}

/** TRAINING -> Training, CHANGE_MANAGEMENT -> Change management. */
export function serviceWords(serviceType: string | null | undefined): string {
  if (!serviceType) return "service";
  const words = serviceType.replaceAll("_", " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export const DELIVERY_SERVICES_LABEL = "Delivery services";

/** What a decision's `method` means, in words. */
export const METHOD_LABELS: Record<string, string> = {
  REFERENCE: "from the reviewed mapping workbook",
  AUTO_LINK: "linked automatically at publication",
  AUTO_OFFERING_CONFIRM_CAPABILITY: "offering linked automatically; capability (or data product) to confirm",
  SME: "decided by a reviewer",
};

/** The four decision statuses, in words. */
/** The offering mapping of record beside the catalogue (offering.v_rail_agreement,
 * PLAN.md §37): what the verdict says in a sentence. The reviewed decision is
 * the link; where the catalogue's own derivation reads differently, the
 * catalogue bridges are the steward's worklist to align, never the other way round. */
export const VERDICT_LABELS: Record<string, string> = {
  ALIGNED: "Catalogue aligned — its derivation reaches this offering for the item",
  CATALOGUE_TO_ALIGN: "Catalogue to align — its derivation reaches other offerings; the decision is the link, the catalogue bridges follow",
  CATALOGUE_UNMAPPED: "Catalogue unmapped — its derivation reaches no offering for the item; a bridge to add later",
  GAP: "Offering gap (IP signal) — delivered work no productised offering covers",
  NOT_APPLICABLE: "Not a claim about a built capability (enabling or delivery service)",
  NO_DECISION: "No offering decision yet",
};

/** The accuracy of the catalogue's alignment per Scope Item (offering.v_scope_item_alignment,
 * PLAN.md §38): are the sub-capabilities the item addresses ones its offering's
 * catalogue matrix lists? Measured, never changed by the alignment. */
export const ACCURACY_LABELS: Record<string, string> = {
  SUPPORTED: "Sub-capabilities supported — every one the item addresses is in the offering's catalogue matrix",
  PARTIAL: "Partly supported — some sub-capabilities the item addresses are not in the offering's matrix",
  UNSUPPORTED: "Unsupported — none of the sub-capabilities the item addresses is in the offering's matrix",
  NO_SUB_CAPABILITY: "No sub-capability — the item addresses none on the capability rail",
  NOT_APPLICABLE: "Not an approved productised decision",
};
export const REACH_LABELS: Record<string, string> = {
  MATRIX: "reached through the sub-capability matrix",
  EXCEPTION: "aligned by an approved commercial inclusion",
  NONE: "not reached yet — run the alignment",
};

export const LINK_STATUS_LABELS: Record<string, string> = {
  PRODUCTISED: "Productised",
  ENABLING: "Enabling",
  GAP: "Offering gap (IP signal)",
  DELIVERY_SERVICE: "Delivery service",
};
