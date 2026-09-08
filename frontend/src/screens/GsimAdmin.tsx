import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import AddToLibrary from "../components/AddToLibrary";
import { Badge, ErrorNotice, Notice, useLoad } from "../components/common";
import { Pager, paged } from "../components/Pager";

/** GSIM Administration (UI brief §5.7): the candidate queue, the 13 proposed
 * fields beside the checks, review actions, publication with the inherited
 * linkage or the NO_CAPABILITY_LINK notice. */
export default function GsimAdmin() {
  const [status, setStatus] = useState<string>("SUBMITTED");
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/candidates${status ? `?status=${status}` : ""}`), [status]);
  const [open, setOpen] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const act = async (fn: () => Promise<any>, message?: (r: any) => string) => {
    setError(null);
    try {
      const out = await fn();
      if (message) setNotice(message(out));
      reload();
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Scope Item Administration" }]} />
      <h1>Scope Item Administration</h1>
      <p className="small muted">
        The queue of Scope Items proposed for the Global Scope Item Master. Publishing assigns the next identifier for
        the item's Platform and inherits its Group's approved capability and offering linkage in one transaction — no
        per-item mapping step. Blanks stay blank.
      </p>
      <p className="small" data-testid="maintenance-pointer">
        <b>Removing an item is not done here.</b> An item that is already published is mapped, retired or deleted
        under <Link to="/admin/scope-items">Scope Item Maintenance</Link> — which lists every item with whether it
        can be deleted or has to be retired, and why.
      </p>
      <AddScopeItem onAdded={(message: string) => { setStatus("SUBMITTED"); setNotice(message); reload(); }} onError={setError} />
      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <div className="segmented">
        {["SUBMITTED", "APPROVED", "PUBLISHED", "REJECTED", ""].map((s) => (
          <button key={s || "all"} className={status === s ? "active" : ""} onClick={() => { setStatus(s); setOffset(0); }}>
            {s || "All"}
          </button>
        ))}
      </div>
      <Pager total={data?.candidates.length ?? 0} offset={offset} onOffset={setOffset} noun="candidates" testid="pager-candidates" />
      {paged((data?.candidates ?? []) as any[], offset).map((c: any) => (
        <div className="card" key={c.candidate_id} data-testid={`candidate-${c.template_name}`}>
          <div style={{ display: "flex", justifyContent: "space-between" }}>
            <div>
              <b>{c.template_name}</b>
              <div className="small muted">
                {c.platform_name} / {c.group_name} {c.is_new_group && <span className="badge proposed">new group</span>}
              </div>
            </div>
            <Badge status={c.status} />
          </div>
          <div className="small">
            Hours Low {c.level_1_hours} / Med {c.level_2_hours} / High {c.level_3_hours} · {c.role_name} ·{" "}
            {c.estimating_factor ?? <span className="blank-marker">factor blank</span>}
          </div>
          <div className="small">
            {c.duplicate_natural_key && <span className="warn">duplicate composite key! </span>}
            {c.possible_existing_si_id && <span className="warn">similar to {c.possible_existing_si_id} </span>}
            {c.published_si_id && <b data-testid="published-si">published as {c.published_si_id}</b>}
          </div>
          <button className="secondary small" onClick={() => setOpen(open === c.candidate_id ? null : c.candidate_id)}>
            {open === c.candidate_id ? "Hide" : "Detail"}
          </button>{" "}
          {["SUBMITTED", "IN_REVIEW"].includes(c.status) && (
            <>
              <button className="primary" data-testid={`approve-${c.template_name}`}
                onClick={() => act(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "APPROVE" }))}>
                Approve
              </button>{" "}
              <button className="secondary"
                onClick={() => act(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "RETURN", comment: "returned for rework" }))}>
                Return
              </button>{" "}
              <button className="danger-outline"
                onClick={() => act(() => api.post(`/api/candidates/${c.candidate_id}/review`, { decision: "REJECT" }))}>
                Reject
              </button>
            </>
          )}{" "}
          {c.status === "APPROVED" && (
            <button className="primary" data-testid={`publish-${c.template_name}`}
              onClick={() => act(() => api.post(`/api/candidates/${c.candidate_id}/publish`),
                (r) => r.classified_no_capability
                  ? `Published as ${r.si_id}. Its Group has no approved bridge, so a NO_CAPABILITY_LINK classification was proposed — see Data Quality.`
                  : `Published as ${r.si_id} with ${r.inherited_l4_rows} inherited bridge rows — capability and offerings flow with no mapping step.`)}>
              Publish
            </button>
          )}
          {open === c.candidate_id && <CandidateDetail id={c.candidate_id} />}
        </div>
      ))}
      {data && data.candidates.length === 0 && <div className="muted">No candidates in this state.</div>}
    </div>
  );
}

function CandidateDetail({ id }: { id: string }) {
  const [c] = useLoad<any>(() => api.get(`/api/candidates/${id}`), [id]);
  const [suggestions] = useLoad<any>(() => api.get(`/api/candidates/${id}/group-suggestions`), [id]);
  if (!c) return null;
  return (
    <div className="small" style={{ marginTop: "0.5rem", borderTop: "1px solid var(--line)", paddingTop: "0.5rem" }}>
      <div><b>Description</b>: {c.description}</div>
      <div><b>Assumptions</b>: {c.assumptions ?? <span className="blank-marker">blank</span>}</div>
      <div><b>Scoping guidance</b>: {c.scoping_guidance ?? <span className="blank-marker">blank</span>}</div>
      <div><b>Scoping questions</b>: {c.scoping_questions ?? <span className="blank-marker">blank</span>}</div>
      <div><b>Reviews</b>: {c.reviews.map((r: any) => `${r.reviewer}: ${r.decision}`).join("; ") || "none yet"}</div>
      {c.is_new_group && suggestions && (
        <div>
          <b>Bridge suggestions from sibling groups</b> (top 5):
          {suggestions.suggestions.slice(0, 5).map((s: any) => (
            <div key={s.l4_key}>
              {s.feature_name} ({s.sub_cap_id} · {s.l3_id}) — carried by {s.sibling_items_carrying} sibling items
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

/** The steward's own way in: the same form the build screen offers, without an
 * estimate to add the item to. One form means one set of rules — the same
 * designation, the same legal set, the same computed offerings. */
function AddScopeItem({ onAdded, onError }: { onAdded: (name: string) => void; onError: (e: any) => void }) {
  const [open, setOpen] = useState(false);
  if (!open) {
    return (
      <p>
        <button className="primary" data-testid="open-add-scope-item" onClick={() => setOpen(true)}>
          + Add a Scope Item
        </button>
      </p>
    );
  }
  return (
    <AddToLibrary
      onClose={() => setOpen(false)}
      act={async (fn: () => Promise<any>, message: string) => {
        try {
          const out = await fn();
          onAdded(message);
          return out;
        } catch (e) {
          onError(e);
          return null;   // the form stays open with what was typed in it
        }
      }}
    />
  );
}
