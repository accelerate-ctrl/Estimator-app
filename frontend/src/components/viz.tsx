import { useId, useMemo, useState } from "react";

/** The chart kit of the Analytics area (handoff_v2/docs/12 §7, the dataviz method).
 *
 * Plain SVG, no library. Every chart lives in a <figure> that owns its title, a table twin
 * (the WCAG-clean equivalent), Copy and Download CSV from the same rows the chart draws
 * (BR-V2-36), and a hover tooltip that enhances but never gates a value. Colours are roles,
 * never hex: the four categorical slots `--viz-1..4` (validated on the light surface and on the
 * console's dark surface with scripts/validate_palette.js: all six checks pass), the single
 * sequential hue `--viz-seq` for magnitude, and the de-emphasis `--viz-other`. A fifth series
 * folds into "Other" (the series cap of the validated palette); a one-series bar chart takes
 * slot 1 only (never a value ramp on nominal bars); status colours are for checks alone.
 * Marks are thin (bars ≤ 24px, lines 2px, markers ≥ 8px), bars have a 4px rounded data end and
 * a 2px surface gap, gridlines are solid hairlines, and text wears text tokens only. */

export type Row = Record<string, any>;
export const fmtNum = (v: any, dp = 0) => (v == null ? "—" : Number(v).toLocaleString("en-US", { maximumFractionDigits: dp }));
export const fmtMoney = (v: any) => (v == null ? "—" : Number(v).toLocaleString("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }));
export const fmtPct = (v: any) => (v == null ? "—" : `${(Number(v) * 100).toLocaleString("en-US", { maximumFractionDigits: 1 })} %`);
/** A round axis maximum at or above v, so the ticks read cleanly. */
export function niceMax(v: number): number {
  if (!(v > 0)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  return ([1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((m) => m * p >= v - 1e-9) ?? 10) * p;
}

/** The ticks from zero to a round maximum: five, four, three or two steps, whichever lands on whole numbers first. */
export function axisTicks(max: number): number[] {
  const steps = [5, 4, 3, 2].find((k) => Number.isInteger(Math.round((max / k) * 1e6) / 1e6)) ?? 2;
  return Array.from({ length: steps + 1 }, (_, i) => (max * i) / steps);
}

export const compact = (v: number) => (Math.abs(v) >= 1_000_000 ? `${(v / 1_000_000).toFixed(1)}M` : Math.abs(v) >= 1000 ? `${(v / 1000).toFixed(v >= 10_000 ? 0 : 1)}K` : `${Math.round(v)}`);

/** the rows as CSV, the same rows the chart shows */
export function toCsv(rows: Row[], columns?: string[]): string {
  if (!rows.length) return "";
  const cols = columns ?? Array.from(new Set(rows.flatMap((r) => Object.keys(r))));
  const cell = (v: any) => {
    const s = v == null ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [cols.join(","), ...rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\n");
}

function download(name: string, text: string) {
  const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The container: title, Chart/Table toggle, Copy, Download CSV. `csvUrl` downloads the server's
 * CSV of the same table when given, so the file equals the response (ANA-009). */
export function Figure({ title, sub, rows, columns, labels, csvUrl, csvName, testid, children, empty }:
                       { title: string; sub?: string; rows: Row[]; columns?: string[]; labels?: Record<string, string>; csvUrl?: string;
                         csvName?: string; testid?: string; children: React.ReactNode; empty?: string }) {
  const [table, setTable] = useState(false);
  const [copied, setCopied] = useState(false);
  const cols = columns ?? (rows.length ? Object.keys(rows[0]) : []);
  const copy = async () => {
    try { await navigator.clipboard.writeText(toCsv(rows, cols)); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* no clipboard: the table is selectable */ }
  };
  return (
    <figure className="viz" data-testid={testid}>
      <figcaption className="viz-head">
        <div className="viz-title"><b>{title}</b>{sub && <span className="small muted"> · {sub}</span>}</div>
        <div className="viz-tools">
          <button className="linklike" onClick={() => setTable(!table)} data-testid={testid ? `${testid}-toggle` : undefined}>{table ? "Chart" : "Table"}</button>
          <button className="linklike" onClick={copy} data-testid={testid ? `${testid}-copy` : undefined}>{copied ? "Copied" : "Copy"}</button>
          <button className="linklike" data-testid={testid ? `${testid}-csv` : undefined}
                  onClick={() => csvUrl ? window.open(csvUrl, "_blank", "noopener") : download(`${csvName ?? testid ?? "table"}.csv`, toCsv(rows, cols))}>Download CSV</button>
        </div>
      </figcaption>
      {rows.length === 0 ? (
        <div className="viz-empty small muted" data-testid={testid ? `${testid}-empty` : undefined}>{empty ?? "Nothing in the period for these filters."}</div>
      ) : table ? (
        <div className="viz-table">
          <table className="grid" data-testid={testid ? `${testid}-table` : undefined}>
            <thead><tr>{cols.map((c) => <th key={c}>{labels?.[c] ?? c.replace(/_/g, " ")}</th>)}</tr></thead>
            <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={typeof r[c] === "number" || /^-?\d/.test(String(r[c] ?? "")) ? "r" : ""}>{cellText(r[c])}</td>)}</tr>)}</tbody>
          </table>
        </div>
      ) : children}
    </figure>
  );
}

function cellText(v: any): string {
  if (v == null) return "—";
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  if (typeof v === "number") return v.toLocaleString("en-US", { maximumFractionDigits: 4 });
  if (/^-?\d+(\.\d+)?$/.test(String(v))) return Number(v).toLocaleString("en-US", { maximumFractionDigits: 4 });
  return String(v);
}

/** One tooltip for the whole kit: positioned by the hovered mark, values first. */
function useTip() {
  const [tip, setTip] = useState<{ x: number; y: number; lines: Array<[string, string, string?]> } | null>(null);
  const show = (e: React.MouseEvent | React.FocusEvent, lines: Array<[string, string, string?]>) => {
    const el = e.currentTarget as Element;
    const host = el.closest(".viz-plot") as HTMLElement | null;
    const r = el.getBoundingClientRect();
    const h = host?.getBoundingClientRect() ?? { left: 0, top: 0 };
    setTip({ x: r.left - h.left + r.width / 2, y: r.top - h.top, lines });
  };
  const hide = () => setTip(null);
  const node = tip ? (
    <div className="viz-tip" role="status" style={{ left: tip.x, top: tip.y }}>
      {tip.lines.map(([label, value, color], i) => (
        <div className="row" key={i}>{color && <span className="key" style={{ background: color }} />}<b>{value}</b><span className="muted">{label}</span></div>
      ))}
    </div>
  ) : null;
  return { show, hide, node };
}

export const SLOTS = ["var(--viz-1)", "var(--viz-2)", "var(--viz-3)", "var(--viz-4)"];
export const OTHER = "var(--viz-other)";
export const SEQ = "var(--viz-seq)";
export const slotOf = (i: number) => (i < SLOTS.length ? SLOTS[i] : OTHER);

/** Horizontal bars, one series, one hue (magnitude): the value at the tip, the label at the left. */
export function BarList({ rows, label, value, fmt, max, onPick, picked, testid }:
                        { rows: Row[]; label: string; value: string; fmt?: (v: any) => string; max?: number; onPick?: (r: Row) => void; picked?: string; testid?: string }) {
  const f = fmt ?? fmtNum;
  const top = max ?? Math.max(1, ...rows.map((r) => Number(r[value]) || 0));
  const { show, hide, node } = useTip();
  return (
    <div className="viz-plot bars" data-testid={testid}>
      {rows.map((r, i) => {
        const v = Number(r[value]) || 0;
        const w = Math.max(0, (v / top) * 100);
        const active = picked != null && String(r[label]) === picked;
        return (
          <div className={`bar-row ${active ? "picked" : ""} ${onPick ? "pickable" : ""}`} key={i} tabIndex={0} role={onPick ? "button" : undefined}
               onClick={() => onPick?.(r)} onKeyDown={(e) => { if (onPick && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onPick(r); } }}
               onMouseEnter={(e) => show(e, [[String(r[label]), f(v)], ...(r.estimates != null ? [["estimates", String(r.estimates)] as [string, string]] : [])])}
               onMouseLeave={hide} onFocus={(e) => show(e, [[String(r[label]), f(v)]])} onBlur={hide}
               data-testid={testid ? `${testid}-row-${String(r[label])}` : undefined}>
            <div className="bar-label" title={String(r[label])}>{String(r[label])}</div>
            <div className="bar-track">{!(r.suppressed && !v) && <div className="bar-fill" style={{ width: `${w}%`, background: SEQ }} />}</div>
            <div className="bar-value">{r.suppressed && !v ? <span className="muted">under 3{r.estimates != null ? ` (${r.estimates})` : ""}</span> : <>{f(v)}{r.suppressed ? <span className="muted"> · under 3</span> : null}</>}</div>
          </div>
        );
      })}
      {node}
    </div>
  );
}

/** Stacked bars by month (or by any x), up to four series in fixed slots plus Other; a legend,
 * a 2px surface gap between segments, the stack total on the cap. */
/** An x label that fits a 56-unit slot; the readout carries the whole name. */
function shortLabel(v: string): string {
  return v.length > 9 ? v.slice(0, 8) + "…" : v;
}

export function StackedBars({ rows, x, series, fmt, testid, xFmt }:
                            { rows: Row[]; x: string; series: Array<{ key: string; label: string }>; fmt?: (v: any) => string; testid?: string; xFmt?: (v: string) => string }) {
  const f = fmt ?? fmtNum;
  const totals = rows.map((r) => series.reduce((s, k) => s + (Number(r[k.key]) || 0), 0));
  const top = Math.max(1, ...totals);
  const { show, hide, node } = useTip();
  const id = useId();
  return (
    <div className="viz-plot" data-testid={testid}>
      {series.length > 1 && (
        <div className="viz-legend" aria-label="Legend">
          {series.map((s, i) => <span key={s.key} className="lg"><i style={{ background: s.key === "OTHER" ? OTHER : slotOf(i) }} />{s.label}</span>)}
        </div>
      )}
      <svg viewBox={`0 0 ${Math.max(640, rows.length * 56 + 40)} 180`} className="viz-svg" role="img" aria-labelledby={id}>
        <title id={id}>Stacked bars by {x}</title>
        {[0.25, 0.5, 0.75, 1].map((g) => <line key={g} x1={30} x2="100%" y1={150 - g * 130} y2={150 - g * 130} className="grid" />)}
        {rows.map((r, i) => {
          let y = 150;
          const cx = 40 + i * 56;
          return (
            <g key={i}>
              {series.map((s, si) => {
                const v = Number(r[s.key]) || 0;
                if (v <= 0) return null;
                const h = (v / top) * 130;
                y -= h;
                const color = s.key === "OTHER" ? OTHER : slotOf(si);
                const readout = (): Array<[string, string, string?]> => {
                  const lines: Array<[string, string, string?]> = series.map((t, ti) => [t.label, f(r[t.key] ?? 0), t.key === "OTHER" ? OTHER : slotOf(ti)]);
                  lines.push([String(r[x]), f(totals[i])]);
                  return lines;
                };
                return <rect key={s.key} x={cx} y={y + 1} width={24} height={Math.max(0, h - 2)} rx={2} fill={color} tabIndex={0}
                             onMouseEnter={(e) => show(e, readout())}
                             onMouseLeave={hide} onFocus={(e) => show(e, [[s.label, f(v), color]])} onBlur={hide} />;
              })}
              <text x={cx + 12} y={Math.max(10, y - 4)} className="cap" textAnchor="middle">{compact(totals[i])}</text>
              <text x={cx + 12} y={166} className="axis" textAnchor="middle">{(xFmt ?? shortLabel)(String(r[x]))}</text>
            </g>
          );
        })}
      </svg>
      {node}
    </div>
  );
}

/** Lines by month, up to four series in fixed slots; a crosshair readout lists every series. */
export function Lines({ rows, x, series, fmt, testid }:
                      { rows: Row[]; x: string; series: Array<{ key: string; label: string }>; fmt?: (v: any) => string; testid?: string }) {
  const f = fmt ?? fmtNum;
  const [hover, setHover] = useState<number | null>(null);
  const W = Math.max(640, rows.length * 56 + 60), H = 180, L = 36, R = 16, T = 12, B = 30;
  const top = Math.max(1, ...rows.flatMap((r) => series.map((s) => Number(r[s.key]) || 0)));
  const px = (i: number) => (rows.length === 1 ? (W - L - R) / 2 + L : L + (i / (rows.length - 1)) * (W - L - R));
  const py = (v: number) => T + (1 - v / top) * (H - T - B);
  const id = useId();
  return (
    <div className="viz-plot" data-testid={testid}>
      {series.length > 1 && (
        <div className="viz-legend" aria-label="Legend">
          {series.map((s, i) => <span key={s.key} className="lg"><i className="line" style={{ background: s.key === "OTHER" ? OTHER : slotOf(i) }} />{s.label}</span>)}
        </div>
      )}
      <svg viewBox={`0 0 ${W} ${H}`} className="viz-svg" role="img" aria-labelledby={id} onMouseLeave={() => setHover(null)}
           onMouseMove={(e) => {
             const svg = e.currentTarget.getBoundingClientRect();
             const xr = ((e.clientX - svg.left) / svg.width) * W;
             let best = 0;
             rows.forEach((_, i) => { if (Math.abs(px(i) - xr) < Math.abs(px(best) - xr)) best = i; });
             setHover(best);
           }}>
        <title id={id}>Trend by {x}</title>
        {[0.25, 0.5, 0.75, 1].map((g) => <line key={g} x1={L} x2={W - R} y1={py(top * g)} y2={py(top * g)} className="grid" />)}
        {[0.5, 1].map((g) => <text key={g} x={L - 4} y={py(top * g) + 3} className="axis" textAnchor="end">{compact(top * g)}</text>)}
        {series.map((s, si) => {
          const color = s.key === "OTHER" ? OTHER : slotOf(si);
          const pts = rows.map((r, i) => `${px(i)},${py(Number(r[s.key]) || 0)}`).join(" ");
          return (
            <g key={s.key}>
              <polyline points={pts} fill="none" stroke={color} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
              {rows.map((r, i) => <circle key={i} cx={px(i)} cy={py(Number(r[s.key]) || 0)} r={4} fill={color} className="dot" />)}
              {rows.length > 0 && series.length <= 4 && (
                <text x={px(rows.length - 1) + 6} y={py(Number(rows[rows.length - 1][s.key]) || 0) + 3} className="cap">{f(rows[rows.length - 1][s.key] ?? 0)}</text>
              )}
            </g>
          );
        })}
        {rows.map((r, i) => <text key={i} x={px(i)} y={H - 10} className="axis" textAnchor="middle">{String(r[x]).slice(2)}</text>)}
        {hover != null && <line x1={px(hover)} x2={px(hover)} y1={T} y2={H - B} className="crosshair" />}
      </svg>
      {hover != null && rows[hover] && (
        <div className="viz-tip" style={{ left: `${(px(hover) / W) * 100}%`, top: 0 }}>
          <div className="row"><b>{String(rows[hover][x])}</b></div>
          {series.map((s, si) => <div className="row" key={s.key}><span className="key" style={{ background: s.key === "OTHER" ? OTHER : slotOf(si) }} /><b>{f(rows[hover][s.key] ?? 0)}</b><span className="muted">{s.label}</span></div>)}
        </div>
      )}
    </div>
  );
}

/** Columns for a distribution (one hue): the count on the cap. */
export function Columns({ rows, x, value, fmt, testid, xLabel }:
                        { rows: Row[]; x: string; value: string; fmt?: (v: any) => string; testid?: string; xLabel?: string }) {
  const f = fmt ?? fmtNum;
  const top = Math.max(1, ...rows.map((r) => Number(r[value]) || 0));
  // the columns share the width evenly; a long run keeps a 22-unit floor per slot
  const W = Math.max(560, rows.length * 22 + 30), H = 170, L = 16, R = 10, base = 136, tall = 112;
  const slot = (W - L - R) / Math.max(1, rows.length);
  const bw = Math.min(36, slot * 0.62);
  const every = Math.max(1, Math.ceil(28 / slot));     // label every k-th empty slot when slots are narrow
  const { show, hide, node } = useTip();
  return (
    <div className="viz-plot" data-testid={testid}>
      <svg viewBox={`0 0 ${W} ${H}`} className="viz-svg" role="img">
        <line x1={L} x2={W - R} y1={base} y2={base} className="grid" />
        {rows.map((r, i) => {
          const v = Number(r[value]) || 0;
          const h = (v / top) * tall;
          const cx = L + slot * (i + 0.5);
          const tip: Array<[string, string]> = [[`${xLabel ?? x} ${r[x]}`, f(v)]];
          return (
            <g key={i}>
              {v > 0 && <rect x={cx - bw / 2} y={base - h} width={bw} height={h} rx={3} fill={SEQ} tabIndex={0}
                              onMouseEnter={(e) => show(e, tip)} onMouseLeave={hide} onFocus={(e) => show(e, tip)} onBlur={hide} />}
              {v > 0 && <text x={cx} y={base - h - 4} className="cap" textAnchor="middle">{f(v)}</text>}
              {(i % every === 0 || v > 0) && <text x={cx} y={base + 14} className="axis" textAnchor="middle">{String(r[x])}</text>}
            </g>
          );
        })}
        {xLabel && <text x={W - R} y={H - 2} className="axis" textAnchor="end">{xLabel}</text>}
      </svg>
      {node}
    </div>
  );
}

/** A scatter, one hue, ≥ 8px markers with a 2px surface ring and a 24px hit area; no names. */
export function Scatter({ rows, x, y, xLabel, yLabel, testid }:
                        { rows: Row[]; x: string; y: string; xLabel: string; yLabel: string; testid?: string }) {
  const W = 460, H = 230, L = 42, R = 16, T = 22, B = 36;
  const xs = rows.map((r) => Number(r[x]) || 0), ys = rows.map((r) => Number(r[y]) || 0);
  // round axes from zero with headroom, so no point sits on the frame and every tick reads cleanly
  const mx = niceMax(Math.max(1, ...xs) * 1.05), my = niceMax(Math.max(1, ...ys) * 1.05);
  const px = (v: number) => L + (v / mx) * (W - L - R);
  const py = (v: number) => T + (1 - v / my) * (H - T - B);
  const { show, hide, node } = useTip();
  return (
    <div className="viz-plot" data-testid={testid}>
      <svg viewBox={`0 0 ${W} ${H}`} className="viz-svg" role="img">
        {axisTicks(my).map((t) => <g key={`y${t}`}>
          <line x1={L} x2={W - R} y1={py(t)} y2={py(t)} className="grid" />
          <text x={L - 6} y={py(t) + 3} className="axis" textAnchor="end">{compact(t)}</text>
        </g>)}
        {axisTicks(mx).map((t) => <text key={`x${t}`} x={px(t)} y={H - B + 14} className="axis" textAnchor={t === 0 ? "start" : t === mx ? "end" : "middle"}>{compact(t)}</text>)}
        <text x={(L + W - R) / 2} y={H - 4} className="axis" textAnchor="middle">{xLabel}</text>
        <text x={L - 6} y={10} className="axis" textAnchor="end">{yLabel}</text>
        {rows.map((r, i) => (
          <g key={i} tabIndex={0} onMouseEnter={(e) => show(e, [[yLabel, String(r[y])], [xLabel, fmtNum(r[x])], ...(r.size ? [["size · location", `${r.size} · ${r.location}`] as [string, string]] : [])])}
             onMouseLeave={hide} onFocus={(e) => show(e, [[yLabel, String(r[y])], [xLabel, fmtNum(r[x])]])} onBlur={hide}>
            <circle cx={px(xs[i])} cy={py(ys[i])} r={12} fill="transparent" />
            <circle cx={px(xs[i])} cy={py(ys[i])} r={5} fill={SEQ} className="dot" />
          </g>
        ))}
      </svg>
      {node}
    </div>
  );
}

/** A donut for a part-to-whole with few, well-separated slices (the method keeps the donut for
 * this case only: inside/outside, a size mix); up to four slices in the fixed slots and Other,
 * every slice labelled directly with its share, the total in the middle; never for close values. */
export function Donut({ rows, label, value, fmt, testid, center }:
                      { rows: Row[]; label: string; value: string; fmt?: (v: any) => string; testid?: string; center?: string }) {
  const f = fmt ?? fmtNum;
  const vals = rows.map((r) => Math.max(0, Number(r[value]) || 0));
  const total = vals.reduce((a, b) => a + b, 0);
  const { show, hide, node } = useTip();
  const R = 54, r0 = 34, cx = 70, cy = 70;
  let angle = -Math.PI / 2;
  const arcs = rows.map((r, i) => {
    const frac = total ? vals[i] / total : 0;
    const a0 = angle, a1 = angle + frac * 2 * Math.PI;
    angle = a1;
    const large = a1 - a0 > Math.PI ? 1 : 0;
    const p = (a: number, rad: number) => [cx + rad * Math.cos(a), cy + rad * Math.sin(a)];
    const [x0, y0] = p(a0, R), [x1, y1] = p(a1, R), [x2, y2] = p(a1, r0), [x3, y3] = p(a0, r0);
    const d = frac >= 0.9999
      ? `M ${cx + R} ${cy} A ${R} ${R} 0 1 1 ${cx - R} ${cy} A ${R} ${R} 0 1 1 ${cx + R} ${cy} M ${cx + r0} ${cy} A ${r0} ${r0} 0 1 0 ${cx - r0} ${cy} A ${r0} ${r0} 0 1 0 ${cx + r0} ${cy}`
      : `M ${x0} ${y0} A ${R} ${R} 0 ${large} 1 ${x1} ${y1} L ${x2} ${y2} A ${r0} ${r0} 0 ${large} 0 ${x3} ${y3} Z`;
    return { r, i, frac, d, color: r.key === "OTHER" || String(r[label]) === "Other" ? OTHER : slotOf(i) };
  });
  return (
    <div className="viz-plot donut" data-testid={testid}>
      <svg viewBox="0 0 140 140" className="viz-svg donut-svg" role="img">
        {arcs.map((a) => a.frac > 0 && (
          <path key={a.i} d={a.d} fill={a.color} stroke="var(--paper)" strokeWidth={2} tabIndex={0}
                onMouseEnter={(e) => show(e, [[String(a.r[label]), `${f(vals[a.i])} · ${fmtPct(a.frac)}`, a.color]])} onMouseLeave={hide}
                onFocus={(e) => show(e, [[String(a.r[label]), `${f(vals[a.i])} · ${fmtPct(a.frac)}`, a.color]])} onBlur={hide} />
        ))}
        <text x={cx} y={cy - 2} className="cap" textAnchor="middle" style={{ fontSize: 13, fontWeight: 700 }}>{center ?? f(total)}</text>
        <text x={cx} y={cy + 12} className="axis" textAnchor="middle">total</text>
      </svg>
      <ul className="donut-legend">
        {arcs.map((a) => (
          <li key={a.i} data-testid={testid ? `${testid}-slice-${String(a.r[label])}` : undefined}>
            <i style={{ background: a.color }} /><span className="lbl">{String(a.r[label])}</span>
            <b>{fmtPct(a.frac)}</b><span className="muted">{f(vals[a.i])}{a.r.estimates != null ? ` · ${a.r.estimates} est.` : ""}</span>
          </li>
        ))}
      </ul>
      {node}
    </div>
  );
}

/** Median with its interquartile range per group (a dot-range, one hue): the box a
 * statistician would draw, without the pretence of a tail the suppression rule forbids. A
 * group under n = 3 shows its n and no mark. The scale runs from zero to a round maximum with
 * its ticks drawn; rows that carry `section` are set under that heading. */
export function RangeBars({ rows, label, median, q1, q3, n, fmt, testid, unit, section }:
                          { rows: Row[]; label: string; median: string; q1: string; q3: string; n: string; fmt?: (v: any) => string; testid?: string; unit?: string; section?: string }) {
  const f = fmt ?? fmtNum;
  const top = niceMax(Math.max(1, ...rows.map((r) => Number(r[q3]) || Number(r[median]) || 0)) * 1.05);
  const ticks = axisTicks(top);
  const pos = (v: number) => `${(v / top) * 100}%`;
  const { show, hide, node } = useTip();
  return (
    <div className="viz-plot ranges" data-testid={testid}>
      <div className="range-row range-axis" aria-hidden>
        <div />
        <div className="range-track">{ticks.map((t) => <span key={t} style={{ left: pos(t) }}>{f(t)}</span>)}</div>
        <div className="bar-value muted">{unit}</div>
      </div>
      {rows.map((r, i) => {
        const m = r[median] == null ? null : Number(r[median]);
        const a = r[q1] == null ? m : Number(r[q1]);
        const b = r[q3] == null ? m : Number(r[q3]);
        const head = section && (i === 0 || r[section] !== rows[i - 1][section]) ? String(r[section]) : null;
        return (
          <div key={i}>
            {head && <div className="range-section">{head}</div>}
            <div className="range-row" tabIndex={0}
                 onMouseEnter={(e) => m != null && show(e, [[`${r[label]} · typical`, f(m)], ["most fall between", `${f(a)} – ${f(b)}`], ["estimates", String(r[n])]])}
                 onMouseLeave={hide} onFocus={(e) => m != null && show(e, [[`${r[label]} · typical`, f(m)]])} onBlur={hide}
                 data-testid={testid ? `${testid}-row-${String(r[label])}` : undefined}>
              <div className="bar-label" title={String(r[label])}>{String(r[label])}</div>
              <div className="range-track">
                {ticks.map((t) => <i key={t} className="range-tick" style={{ left: pos(t) }} />)}
                {m != null && <>
                  <div className="range-iqr" style={{ left: pos(a ?? m), width: `max(6px, ${(((b ?? m) - (a ?? m)) / top) * 100}%)` }} />
                  <div className="range-median" style={{ left: pos(m) }} />
                </>}
              </div>
              <div className="bar-value">{m == null ? <span className="muted">under 3 ({r[n]})</span> : <>{f(m)}{unit ? ` ${unit}` : ""} <span className="muted">· {r[n]} est.</span></>}</div>
            </div>
          </div>
        );
      })}
      {node}
    </div>
  );
}

/** A figure's reading: the statistician's sentence under the chart, saying what the figure shows. */
export function Reading({ text, testid }: { text?: string | null; testid?: string }) {
  if (!text) return null;
  return <p className="viz-reading" data-testid={testid}>{text}</p>;
}

/** A KPI tile (the figure contract): label, value, an optional sub line. */
export function Tile({ label, value, sub, testid }: { label: string; value: React.ReactNode; sub?: React.ReactNode; testid?: string }) {
  return (
    <div className="stat viz-tile" data-testid={testid}>
      <div className="k">{label}</div>
      <div className="v">{value}</div>
      {sub && <div className="small muted">{sub}</div>}
    </div>
  );
}

export function useRows<T extends Row>(rows: T[] | undefined): T[] {
  return useMemo(() => rows ?? [], [rows]);
}
