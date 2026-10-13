import type { ReactNode } from "react";
import { BlankAware, FactorLabel, TIER_LABELS } from "./common";

/** The thirteen fields of a Scope Item as one readable record (PLAN.md §31.4.1,
 * UI brief §5.3): an identity row, the long text in full width with blank
 * markers (questions one per line where the source separates them with "?"),
 * and a compact estimating grid whose hours cells carry the source column
 * names as tooltips. Used by the catalogue trace panel, Scope Item
 * Maintenance, the Candidate drawer and the Workspace line editor — one
 * component, so the four read the same way. It renders what it is given and
 * reads nothing: a snapshot passed in stays a snapshot. */
export type ScopeItemFields = {
  si_id?: string | null;
  platform_name: string;
  group_name: string;
  template_name: string;
  description: string | null;
  assumptions: string | null;
  estimating_factor: string | null;
  role_name: string;
  level_1_hours: number | string;
  level_2_hours: number | string;
  level_3_hours: number | string;
  scoping_guidance: string | null;
  scoping_questions: string | null;
};

export function fromLineSnapshot(line: any): ScopeItemFields {
  return {
    si_id: line.si_id, platform_name: line.snap_platform, group_name: line.snap_group, template_name: line.snap_template_name,
    description: line.snap_description, assumptions: line.snap_assumptions, estimating_factor: line.snap_estimating_factor,
    role_name: line.snap_role, level_1_hours: line.snap_level_1_hours, level_2_hours: line.snap_level_2_hours,
    level_3_hours: line.snap_level_3_hours, scoping_guidance: line.snap_scoping_guidance, scoping_questions: line.snap_scoping_questions,
  };
}

/** Scoping questions, one per line where the source wrote several separated by "?". */
export function questionLines(text: string | null): string[] {
  if (!text) return [];
  // split after each "?" and keep it: a trailing fragment that was not a
  // question stays as the source wrote it (this block is the source, verbatim)
  const parts = text.split(/(?<=\?)\s+/).map((s) => s.trim()).filter(Boolean);
  return parts.length <= 1 ? [text] : parts;
}

export default function ScopeItemRecord({ item, badges, note, compact, testid, identity, nameless }:
  { item: ScopeItemFields; badges?: ReactNode; note?: ReactNode; compact?: boolean; testid?: string;
    /** what an item with no identifier is: a CUSTOM line (default) or a library CANDIDATE */
    identity?: string;
    /** the name is already the heading above the record (an estimate line): don't repeat it */
    nameless?: boolean }) {
  const questions = questionLines(item.scoping_questions);
  return (
    <div className={`si-record${compact ? " compact" : ""}`} data-testid={testid ?? "scope-item-record"}>
      {/* THE NAME, THEN WHERE IT LIVES (product owner, 2026-10-13): the title reads
          as a title, and the identifier and its place in the library sit under it
          on one line rather than in front of it */}
      <div className="si-record-identity" data-testid="record-identity">
        {!nameless && <b className="name">{item.template_name}</b>}
        <div className="where">
          {item.si_id ? <span className="siid">{item.si_id}</span> : <span className="pill quiet">{identity ?? "CUSTOM"}</span>}
          <span className="path">{item.platform_name} <span className="sep" aria-hidden="true">›</span> {item.group_name}</span>
          {badges && <span className="badges">{badges}</span>}
        </div>
      </div>
      {note && <div className="si-record-note small">{note}</div>}
      <div className="si-record-content" data-testid="record-content">
        <div className="f" data-testid="field-description"><i>Description</i><div><BlankAware value={item.description} /></div></div>
        <div className="f" data-testid="field-assumptions"><i>Assumptions</i><div><BlankAware value={item.assumptions} /></div></div>
        <div className="f" data-testid="field-scoping-guidance"><i>Scoping guidance</i><div><BlankAware value={item.scoping_guidance} /></div></div>
        <div className="f" data-testid="field-scoping-questions"><i>Scoping questions</i>
          <div>{questions.length ? <ul className="questions">{questions.map((q, i) => <li key={i}>{q}</li>)}</ul> : <BlankAware value={null} />}</div>
        </div>
      </div>
      <div className="si-record-estimating" data-testid="record-estimating">
        <div className="f" data-testid="field-role"><i>Role</i><div>{item.role_name}</div></div>
        <div className="f" data-testid="field-estimating-factor"><i>Estimating factor</i><div><FactorLabel value={item.estimating_factor} /></div></div>
        <div className="f hours" data-testid="field-hours"><i>Hours by complexity</i>
          <table className="hours-table">
            <thead><tr>
              <th title="Level 1 Hours">{TIER_LABELS[1]}</th><th title="Level 2 Hours">{TIER_LABELS[2]}</th><th title="Level 3 Hours">{TIER_LABELS[3]}</th>
            </tr></thead>
            <tbody><tr>
              <td title="Level 1 Hours">{item.level_1_hours} h</td><td title="Level 2 Hours">{item.level_2_hours} h</td><td title="Level 3 Hours">{item.level_3_hours} h</td>
            </tr></tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
