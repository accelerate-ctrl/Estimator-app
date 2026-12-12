import { useEffect, useState } from "react";
import { connectorCall, connectorHas } from "../../api";

/** Timeline adjustment, in the timeline bar itself (review of 10 December 2026; in the bar at the owner's instruction,
 * 11 December): a phase of the bar is clicked, and its weeks (on Build, its sprints too) are changed under the bar.
 *
 * NOTHING IS WORKED OUT HERE. A change is sent to the Estimator (the connector tools set_timeline_adjustment and
 * clear_timeline_adjustments), which rebuilds the staffing plan and every total the way a staffing adjustment does;
 * the revision is then read again and this panel shows what it returned: the phases, the adjustments on record and
 * the totals. Until the connector lists those tools a clicked phase says so and sends nothing.
 *
 * What is sent: delta_weeks (and delta_sprints on Build) is the phase's whole difference from the calculated timeline,
 * not a step; 0 returns the phase to the calculated one. The reason is optional and is sent only when given.
 *
 * What the panel reads from the revision, where present:
 *   full_estimate.phases[] {key, label, weeks, calculated_weeks?}, full_estimate.sprints[], full_estimate.derived.total_weeks
 *   revision.timeline_adjustments[] {phase, delta_weeks, delta_sprints?, reason}
 *   full_estimate.adjustments.timeline {base_total_weeks, total_weeks}        (base against adjusted) */

export const TIMELINE_TOOLS = { set: "set_timeline_adjustment", clear: "clear_timeline_adjustments" } as const;
export const TIMELINE_NOT_YET = "Timeline adjustments arrive with the next Estimator update";
export const PHASE_ORDER: Array<[string, string]> = [
  ["pre", "Pre-Kick Off"], ["disc", "Discovery & Refinement"], ["s0", "Sprint 0"], ["build", "Build"],
  ["uat", "UAT"], ["train", "Training & Prep"], ["golive", "Go Live"], ["post", "Post Go-Live"],
];

/** The timeline as the revision returned it: nothing here is counted on the page beyond reading the last week. */
export function timelineOf(fe: any): { phases: any[]; sprints: any[]; totalWeeks: number | null; buildWeeks: number | null; sprintCount: number | null; baseTotalWeeks: number | null } {
  const phases: any[] = fe?.phases ?? [];
  const sprints: any[] = fe?.sprints ?? [];
  const returned = fe?.adjustments?.timeline ?? fe?.timeline ?? null;
  const lastWeek = phases.reduce((m: number, p: any) => (p.weeks > 0 && Number(p.end_week) > m ? Number(p.end_week) : m), 0);
  return {
    phases, sprints,
    totalWeeks: returned?.total_weeks ?? (lastWeek || fe?.derived?.total_weeks) ?? null,
    buildWeeks: phases.find((p) => p.key === "build")?.weeks ?? fe?.derived?.build_weeks ?? null,
    sprintCount: sprints.length || fe?.derived?.sprints || null,
    baseTotalWeeks: returned?.base_total_weeks ?? null,
  };
}

const signed = (n: number) => (n > 0 ? `+${n}` : String(n));
const wk = (n: any) => `${n} ${Number(n) === 1 ? "week" : "weeks"}`;

/** The timeline bar, one segment a phase, each one a button. The Build segment names its sprints. */
export default function TimelineBar({ revision, editable, onChanged, onError }:
  { revision: any; editable: boolean; onChanged: () => Promise<void>; onError: (e: any) => void }) {
  const fe = revision.full_estimate;
  const tl = timelineOf(fe);
  const onRecord: any[] = revision.timeline_adjustments ?? fe?.adjustments?.timeline?.adjustments ?? [];
  const available = connectorHas(TIMELINE_TOOLS.set) && connectorHas(TIMELINE_TOOLS.clear);
  const can = available && editable;
  const [open, setOpen] = useState<string | null>(null);
  const [reason, setReason] = useState<string>("");
  const [busy, setBusy] = useState<string | null>(null);
  const [said, setSaid] = useState<string | null>(null);
  useEffect(() => { setReason(""); }, [open]);

  // the adjustment on record for a phase is its latest entry: its whole difference from the calculated timeline
  const last = (key: string) => [...onRecord].reverse().find((a) => a.phase === key) ?? null;
  const weeksDelta = (key: string) => Number(last(key)?.delta_weeks ?? 0);
  const sprintsDelta = Number([...onRecord].reverse().find((a) => a.phase === "build" && a.delta_sprints != null)?.delta_sprints ?? 0);
  const adjusted = onRecord.some((a) => Number(a.delta_weeks ?? 0) !== 0 || Number(a.delta_sprints ?? 0) !== 0);
  const segs = tl.phases.filter((p: any) => p.weeks > 0);
  const hidden = tl.phases.filter((p: any) => !(p.weeks > 0));
  const sel = open ? tl.phases.find((p: any) => p.key === open) ?? null : null;

  const send = async (phase: any, what: { delta_weeks?: number; delta_sprints?: number }, words: string) => {
    if (!can || busy) return;
    setBusy(phase.key); setSaid(null); onError(null);
    try {
      await connectorCall(TIMELINE_TOOLS.set, { revision_id: revision.revision_id, phase: phase.key, ...what, ...(reason.trim() ? { reason: reason.trim() } : {}) });
      await onChanged();
      setSaid(`${phase.label}: ${words}. The staffing plan and the totals below were recalculated.`);
    } catch (e) { onError(e); await onChanged().catch(() => {}); } finally { setBusy(null); }
  };
  const reset = async () => {
    if (!can || busy) return;
    setBusy("*"); setSaid(null); onError(null);
    try { await connectorCall(TIMELINE_TOOLS.clear, { revision_id: revision.revision_id }); await onChanged(); setSaid("The timeline is back to the calculated one. The staffing plan and the totals were recalculated."); setOpen(null); }
    catch (e) { onError(e); } finally { setBusy(null); }
  };

  return (
    <div className="zt" data-testid="timeline-adjust">
      <div className="zr-sec-title zt-title">
        <h3>Timeline</h3>
        <span data-testid="timeline-total-weeks">{tl.totalWeeks} weeks, phase by phase</span>
        {adjusted && <span className="zt-badge" data-testid="timeline-adjusted-badge">Adjusted</span>}
        {adjusted && tl.baseTotalWeeks != null && <span data-testid="timeline-base-weeks">calculated: {wk(tl.baseTotalWeeks)}</span>}
        {adjusted && can && <button type="button" className="lk" disabled={!!busy} onClick={() => void reset()} data-testid="timeline-reset">Reset to the calculated timeline</button>}
      </div>
      <p className={`zt-how${available ? "" : " soon"}`} data-testid="timeline-how">
        <span className="ic" aria-hidden="true">✎</span>
        {available
          ? <span><b>To change the timeline, click a phase in the bar below.</b> Add or remove weeks (and sprints on Build); the staffing plan and the price are rebuilt for you.</span>
          : <span><b>Each phase in the bar below can be clicked to change its weeks.</b> {TIMELINE_NOT_YET}; until then the timeline is as calculated.</span>}
      </p>
      <div className="timeline" data-testid="phase-strip">
        <div className="tl-bar" role="group" aria-label="Timeline: click a phase to adjust its weeks">
          {segs.map((p: any) => {
            // the difference shown is the returned phase's own: its weeks against the weeks the rules gave it (PLAN.md §72.9),
            // so a Build lengthened by a sprint shows its weeks too; the difference on record where the phase carries none
            const d = p.calculated_weeks != null ? Number(p.weeks) - Number(p.calculated_weeks) : weeksDelta(p.key);
            return (
              <button key={p.key} type="button" className={`tl-seg zt-seg ph-${p.key}${open === p.key ? " on" : ""}${d ? " adj" : ""}`} style={{ flex: `${p.weeks} 1 0` }}
                      aria-expanded={open === p.key} aria-label={`${p.label}, ${wk(p.weeks)}${p.key === "build" && tl.sprintCount ? `, ${tl.sprintCount} ${tl.sprintCount === 1 ? "sprint" : "sprints"}` : ""}. Adjust`}
                      title={`${p.label}: week ${p.start_week}${p.end_week !== p.start_week ? ` to ${p.end_week}` : ""}. Click to adjust`}
                      onClick={() => { setOpen(open === p.key ? null : p.key); setSaid(null); }} data-testid={`phase-${p.key}`}>
                <b>{p.label}</b>
                <span data-testid={`phase-weeks-${p.key}`}>{p.weeks} wk{d !== 0 && <em> ({signed(d)})</em>}</span>
                {p.key === "build" && tl.sprintCount ? <span data-testid="phase-sprints">{tl.sprintCount} {tl.sprintCount === 1 ? "sprint" : "sprints"}</span> : null}
                <i className="pen" aria-hidden="true">{open === p.key ? "Close ▴" : "Adjust ▾"}</i>
              </button>
            );
          })}
        </div>
        <div className="tl-axis"><span>Week 1</span><span>Week {tl.totalWeeks}</span></div>
      </div>
      {hidden.length > 0 && can && (
        <p className="zt-hidden">Not in this timeline: {hidden.map((p: any) => <button key={p.key} type="button" className="lk" onClick={() => setOpen(p.key)}>{p.label}</button>)}</p>
      )}

      {sel && (
        <div className={`zt-edit in${can ? "" : " off"}`} role="group" aria-label={`Adjust ${sel.label}`} data-testid={`timeline-edit-${sel.key}`}>
          <div className="zt-row">
            <b className="nm"><small>Adjusting</small>{sel.label}</b>
            <span className="zt-ctl"><span className="lab">Weeks</span>
              <span className="zr-step">
                <button type="button" disabled={!can || !!busy || Number(sel.weeks) <= 0} aria-label={`One week fewer in ${sel.label}`} onClick={() => void send(sel, { delta_weeks: weeksDelta(sel.key) - 1 }, "one week fewer")} data-testid={`timeline-less-${sel.key}`}>−</button>
                <b data-testid={`timeline-weeks-${sel.key}`}>{sel.weeks}</b>
                <button type="button" disabled={!can || !!busy} aria-label={`One week more in ${sel.label}`} onClick={() => void send(sel, { delta_weeks: weeksDelta(sel.key) + 1 }, "one week more")} data-testid={`timeline-more-${sel.key}`}>+</button>
              </span>
              {weeksDelta(sel.key) !== 0 && <em className="dl">{signed(weeksDelta(sel.key))} on the calculated</em>}
            </span>
            {sel.key === "build" && (
              <span className="zt-ctl"><span className="lab">Sprints</span>
                <span className="zr-step">
                  <button type="button" disabled={!can || !!busy || Number(tl.sprintCount) <= 1} aria-label="One sprint fewer" onClick={() => void send(sel, { delta_sprints: sprintsDelta - 1 }, "one sprint fewer")} data-testid="timeline-less-sprints">−</button>
                  <b data-testid="timeline-sprints">{tl.sprintCount ?? "–"}</b>
                  <button type="button" disabled={!can || !!busy} aria-label="One sprint more" onClick={() => void send(sel, { delta_sprints: sprintsDelta + 1 }, "one sprint more")} data-testid="timeline-more-sprints">+</button>
                </span>
                {sprintsDelta !== 0 && <em className="dl">{signed(sprintsDelta)} on the calculated</em>}
              </span>
            )}
            <label className="zt-reason"><span className="lab">Reason <i>optional</i></span>
              <input value={reason} disabled={!can || !!busy} onChange={(e) => setReason(e.target.value)} placeholder="Saved with your next change" data-testid="timeline-reason" /></label>
            <button type="button" className="b sm" onClick={() => setOpen(null)} data-testid="timeline-done">Done</button>
          </div>
          <p className="zt-say" role="status" aria-live="polite" data-testid="timeline-status">
            {!available ? <span data-testid="timeline-not-yet">{TIMELINE_NOT_YET}.</span>
              : !editable ? "This revision cannot be changed. Start a new revision to adjust its timeline."
              : busy ? <><i className="dot" /> The Estimator is rebuilding the staffing plan and the totals…</>
              : said ?? "Each change is sent to the Estimator, which rebuilds the staffing plan and every total. Nothing is worked out on this page."}
          </p>
        </div>
      )}
      {!sel && said && <p className="zt-say done" role="status" data-testid="timeline-status">{said}</p>}
    </div>
  );
}
