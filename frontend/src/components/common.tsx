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
  return [data, run, error];
}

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
