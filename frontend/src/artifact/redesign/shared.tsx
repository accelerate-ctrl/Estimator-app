import { useEffect, useRef, useState } from "react";

/** An id minted here and sent as the create call's idempotency key: a retried create returns the row it already made. */
export function newId(): string {
  const c: any = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    return (ch === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export const LEVELS = [
  { n: 1, short: "Low", key: "level_1_hours" },
  { n: 2, short: "Medium", key: "level_2_hours" },
  { n: 3, short: "High", key: "level_3_hours" },
] as const;
export const levelName = (n: any) => LEVELS.find((l) => l.n === Number(n))?.short ?? "—";

export const usd0 = (v: any) => (v == null ? "—" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }));
export const hrs = (v: any) => {
  if (v == null || !Number.isFinite(Number(v))) return "—";
  const r = Math.round(Number(v) * 100) / 100;
  return Number.isInteger(r) ? String(r) : r.toFixed(2).replace(/0$/, "");
};

/** The guidance text of a scope item, cut by level when it names all three (L1/L2/L3 or Simple/Moderate/Complex);
 * otherwise null, and the whole text is shown as it is. Nothing is rewritten. */
export function guidanceByLevel(text: string | null | undefined): [string, string, string] | null {
  if (!text) return null;
  const marks = [/\b(L1|Level 1|Simple|Low)\s*[:\-–]/i, /\b(L2|Level 2|Moderate|Medium)\s*[:\-–]/i, /\b(L3|Level 3|Complex|High)\s*[:\-–]/i];
  const at = marks.map((m) => { const r = m.exec(text); return r ? { i: r.index, len: r[0].length } : null; });
  if (at.some((a) => !a) || !(at[0]!.i < at[1]!.i && at[1]!.i < at[2]!.i)) return null;
  const cut = (k: number) => text.slice(at[k]!.i + at[k]!.len, k < 2 ? at[k + 1]!.i : undefined).trim().replace(/[.;\s]+$/, "") + ".";
  return [cut(0), cut(1), cut(2)];
}

/** The text that comes before the per-level guidance (often "Estimate per destination flow."). */
export function guidanceLead(text: string | null | undefined): string | null {
  if (!text) return null;
  const m = /\b(L1|Level 1|Simple|Low)\s*[:\-–]/i.exec(text);
  const lead = m ? text.slice(0, m.index).trim() : "";
  return lead || null;
}

/** The questions to ask, one per line, split where the text is a run of questions. */
export function questionsOf(text: string | null | undefined): string[] {
  if (!text) return [];
  const byLine = text.split(/\n+/).map((s) => s.replace(/^[•\-\s]+/, "").trim()).filter(Boolean);
  if (byLine.length > 1) return byLine;
  return text.split(/(?<=\?)\s+/).map((s) => s.trim()).filter(Boolean);
}

/** A value that changes on every new figure, for a one-shot "bump" animation (two classes, so a repeat restarts it). */
export function useBump(value: any): string {
  const [flip, setFlip] = useState<0 | 1 | 2>(0);
  const first = useRef(true);
  useEffect(() => {
    if (first.current) { first.current = false; return; }
    setFlip((f) => (f === 1 ? 2 : 1));
  }, [value]);
  return flip === 0 ? "" : flip === 1 ? "bumpA" : "bumpB";
}

/** The page's own connector reach: where uploads and downloads cannot pass, the controls that need them are not drawn. */
export const canPassFiles = () => !document.body.classList.contains("no-passthrough");

export function Drawer({ onClose, children, label }: { onClose: () => void; children: React.ReactNode; label: string }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="zr-scrim" onClick={onClose}>
      <aside className="zr-drawer" role="dialog" aria-modal="true" aria-label={label} onClick={(e) => e.stopPropagation()}>{children}</aside>
    </div>
  );
}

export function Sheet({ onClose, children, label }: { onClose: () => void; children: React.ReactNode; label: string }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  return (
    <div className="zr-scrim" onClick={onClose}>
      <div className="zr-sheet" role="dialog" aria-modal="true" aria-label={label} onClick={(e) => e.stopPropagation()}>{children}</div>
    </div>
  );
}

export function Qty({ value, onChange, disabled, label }: { value: number; onChange: (n: number) => void; disabled?: boolean; label?: string }) {
  const [text, setText] = useState(String(value));
  useEffect(() => { setText(String(value)); }, [value]);
  const commit = () => {
    const n = Number(text);
    if (Number.isFinite(n) && n > 0) { if (n !== value) onChange(n); } else setText(String(value));
  };
  return (
    <span className="zr-qty" aria-label={label ?? "Quantity"}>
      <button type="button" disabled={disabled || value <= 1} aria-label="One fewer" onClick={() => onChange(Math.max(1, Math.ceil(value) - 1))}>−</button>
      <input value={text} disabled={disabled} inputMode="decimal" aria-label={label ?? "Quantity"}
             onChange={(e) => setText(e.target.value)} onBlur={commit} onKeyDown={(e) => { if (e.key === "Enter") (e.target as HTMLInputElement).blur(); }} />
      <button type="button" disabled={disabled} aria-label="One more" onClick={() => onChange(Math.floor(value) + 1)}>+</button>
    </span>
  );
}
