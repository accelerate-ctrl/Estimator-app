import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../api";

/** Every screen has a way out. `to` is where the user came from — the admin
 * layer for a governed screen, home for the rest. */
export function BackLink({ to = "/admin", label = "← Administration" }: { to?: string; label?: string }) {
  return (
    <Link className="backlink" to={to} data-testid="back-link">
      {label}
    </Link>
  );
}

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

export const TIER_LABELS: Record<number, string> = { 1: "Low", 2: "Moderate", 3: "High" };

export function BlankAware({ value }: { value: string | null }) {
  return value ? <>{value}</> : <span className="blank-marker">blank in the source</span>;
}
