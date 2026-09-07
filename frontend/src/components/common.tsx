import { useEffect, useState } from "react";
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

/** Small data loader hook: fetch on mount and whenever deps change. */
export function useLoad<T>(fn: () => Promise<T>, deps: any[]): [T | null, () => void, ApiError | null] {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setError(null);
    fn().then(
      (d) => live && setData(d),
      (e) => live && setError(e),
    );
    return () => {
      live = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return [data, () => setTick((t) => t + 1), error];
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
