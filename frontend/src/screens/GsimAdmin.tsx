import { useState } from "react";
import { api } from "../api";
import { Badge, ErrorNotice, Notice, useLoad } from "../components/common";

/** GSIM Administration (UI brief §5.7): the candidate queue, the 13 proposed
 * fields beside the checks, review actions, publication with the inherited
 * linkage or the NO_CAPABILITY_LINK notice. */
export default function GsimAdmin() {
  const [status, setStatus] = useState<string>("SUBMITTED");
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/candidates${status ? `?status=${status}` : ""}`), [status]);
  const [open, setOpen] = useState<string | null>(null);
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
      <h1>Scope Item Administration</h1>
      <p className="small muted">
        The queue of Scope Items proposed for the Global Scope Item Master. Publishing assigns the next identifier for
        the item's Platform and inherits its Group's approved capability and offering linkage in one transaction — no
        per-item mapping step. Blanks stay blank.
      </p>
      <AddScopeItem onAdded={(name: string) => { setStatus("SUBMITTED"); setNotice(`${name} proposed; it is in the queue below.`); reload(); }} onError={setError} />
      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <div className="segmented">
        {["SUBMITTED", "APPROVED", "PUBLISHED", "REJECTED", ""].map((s) => (
          <button key={s || "all"} className={status === s ? "active" : ""} onClick={() => setStatus(s)}>
            {s || "All"}
          </button>
        ))}
      </div>
      {data?.candidates.map((c: any) => (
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
            Hours {c.level_1_hours}/{c.level_2_hours}/{c.level_3_hours} · {c.role_name} ·{" "}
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

/** The steward's own way in: propose a Scope Item straight into the queue,
 * without going through an estimate line. It creates a candidate — the GSIM
 * row appears only on publication. */
function AddScopeItem({ onAdded, onError }: { onAdded: (name: string) => void; onError: (e: any) => void }) {
  const [open, setOpen] = useState(false);
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [form, setForm] = useState<any>({
    platform_name: "", group_name: "", template_name: "", description: "", assumptions: "",
    estimating_factor: "", role_name: "Consultant", level_1_hours: 0, level_2_hours: 0, level_3_hours: 0,
    scoping_guidance: "", scoping_questions: "",
  });
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const groups = platforms?.platforms.find((p: any) => p.platform_name === form.platform_name)?.groups ?? [];
  const missing = !form.platform_name || !form.group_name || !form.template_name || !form.description;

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
    <div className="card addform" data-testid="add-scope-item">
      <div className="eyebrow quiet">NEW SCOPE ITEM · THE 13 SOURCE FIELDS</div>
      <div className="two">
        <div>
          <label className="small muted">Platform *</label>
          <select data-testid="asi-platform" value={form.platform_name} onChange={(e) => set("platform_name", e.target.value)}>
            <option value="">choose…</option>
            {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
          </select>
        </div>
        <div>
          <label className="small muted">Scope Item Group *</label>
          <input list="asi-groups" data-testid="asi-group" value={form.group_name} onChange={(e) => set("group_name", e.target.value)} />
          <datalist id="asi-groups">
            {groups.map((g: any) => <option key={g.group_name} value={g.group_name} />)}
          </datalist>
        </div>
      </div>
      <label className="small muted">Scope Item Template Name *</label>
      <input data-testid="asi-name" value={form.template_name} onChange={(e) => set("template_name", e.target.value)} />
      <label className="small muted">Description *</label>
      <textarea rows={2} data-testid="asi-description" value={form.description} onChange={(e) => set("description", e.target.value)} />
      <label className="small muted">Assumptions</label>
      <textarea rows={2} value={form.assumptions} onChange={(e) => set("assumptions", e.target.value)} />
      <div className="two">
        <div>
          <label className="small muted">Estimating Factor</label>
          <input value={form.estimating_factor} onChange={(e) => set("estimating_factor", e.target.value)} />
        </div>
        <div>
          <label className="small muted">Role *</label>
          <select value={form.role_name} onChange={(e) => set("role_name", e.target.value)}>
            {["Consultant", "Developer", "Solution Architect", "Data Architect", "Data Migration Consultant",
              "Change Management Consultant"].map((r) => <option key={r}>{r}</option>)}
          </select>
        </div>
      </div>
      <label className="small muted">Level 1 / 2 / 3 Hours *</label>
      <div className="three">
        <input type="number" data-testid="asi-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", Number(e.target.value))} />
        <input type="number" data-testid="asi-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", Number(e.target.value))} />
        <input type="number" data-testid="asi-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", Number(e.target.value))} />
      </div>
      <label className="small muted">Scoping Guidance</label>
      <textarea rows={2} value={form.scoping_guidance} onChange={(e) => set("scoping_guidance", e.target.value)} />
      <label className="small muted">Scoping Questions</label>
      <textarea rows={2} value={form.scoping_questions} onChange={(e) => set("scoping_questions", e.target.value)} />
      <div className="form-foot">
        <button
          className="primary"
          disabled={missing}
          data-testid="asi-submit"
          onClick={async () => {
            try {
              await api.post("/api/candidates", {
                ...form,
                assumptions: form.assumptions || null,
                estimating_factor: form.estimating_factor || null,
                scoping_guidance: form.scoping_guidance || null,
                scoping_questions: form.scoping_questions || null,
              });
              onAdded(form.template_name);
              setOpen(false);
            } catch (e) {
              onError(e);
            }
          }}
        >
          Propose for the library
        </button>
        <button className="linklike" onClick={() => setOpen(false)}>Cancel</button>
      </div>
      <p className="small muted">
        Left-blank optional fields are stored blank — nothing is filled for you. Publishing is the next step, from the
        queue below.
      </p>
    </div>
  );
}
