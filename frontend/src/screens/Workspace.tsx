import { useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import CatalogueBrowser from "../components/CatalogueBrowser";
import { Badge, ErrorNotice, Notice, TIER_LABELS, useLoad } from "../components/common";

/** The estimate workspace in the prototype's build shape: the build bar, the
 * catalogue with its facet rail, the Estimate lines panel with its two ways of
 * adding scope of your own — a custom line for this estimate, or a proposal to
 * the shared library — and the scope summary along the bottom. */
export default function Workspace({ me }: { me: Me }) {
  const { estimateId } = useParams();
  const [search, setSearch] = useSearchParams();
  const nav = useNavigate();
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [warnings, setWarnings] = useState<any[] | null>(null);

  const [estimate, reloadEstimate] = useLoad<any>(() => api.get(`/api/estimates/${estimateId}`), [estimateId]);
  const latest = useMemo(
    () => estimate?.revisions?.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? estimate?.revisions?.at(-1),
    [estimate],
  );
  const [revision, reloadRevision] = useLoad<any>(
    () => (latest ? api.get(`/api/revisions/${latest.revision_id}`) : Promise.resolve(null)),
    [latest?.revision_id],
  );

  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      const out = await fn();
      if (message) setNotice(message);
      reloadRevision();
      reloadEstimate();
      return out;
    } catch (e) {
      setError(e);
      return null;
    }
  };
  if (!estimate || !revision) return <div className="content">Loading…</div>;
  const editable = ["DRAFT", "CALCULATED"].includes(revision.status) && estimate.status !== "ARCHIVED";
  const run = revision.latest_run;

  return (
    <div className="build">
      <div className="workbar">
        <button className="linklike" onClick={() => nav("/")}>← My estimates</button>
        <span className="divider" />
        <span className="name">{estimate.estimate_name}</span>
        <span className="client">{estimate.client_name || "No client"}</span>
        <span className="client" data-testid="revision-heading">
          Revision {revision.revision_no} <Badge status={revision.status} />
        </span>
        <span className="spacer" />
        <div className="actions-bar">
          <button className="secondary" data-testid="validate" onClick={() => act(async () => {
            const v = await api.post(`/api/revisions/${revision.revision_id}/validate`);
            setWarnings(v.warnings);
          })}>
            Validate
          </button>
          <ImportControl
            revisionId={revision.revision_id}
            autoOpen={search.get("import") === "1"}
            onOpened={() => { search.delete("import"); setSearch(search, { replace: true }); }}
            onDone={() => reloadRevision()}
            onError={setError}
            disabled={!editable}
          />
          <button className="secondary" data-testid="export" onClick={() => act(async () => {
            const job = await api.post(`/api/revisions/${revision.revision_id}/export`);
            window.open(job.download_url, "_blank");
            setNotice(`Export recorded (${job.file_name}); the link expires in ${job.expires_in_seconds}s.`);
          })}>
            Export
          </button>
          <button className="secondary" data-testid="new-revision" onClick={() => act(
            () => api.post(`/api/estimates/${estimateId}/revisions`),
            "New revision created; the previous one is superseded and kept.",
          )}>
            New revision
          </button>
          <button className="secondary" data-testid="submit" onClick={() => act(
            () => api.post(`/api/revisions/${revision.revision_id}/submit`), "Revision submitted for approval.",
          )}>
            Submit
          </button>
        </div>
      </div>

      <div className="build-body">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />
        {warnings && (
          <div className={warnings.length ? "error-notice" : "notice"} data-testid="validation-summary">
            {warnings.length === 0 && "Validation passed with no warnings."}
            {warnings.map((w, i) => (
              <div key={i}>
                Line {w.line_no} ({w.si_id ?? "custom"}): {w.warning}
              </div>
            ))}
            <button className="secondary" onClick={() => setWarnings(null)}>Dismiss</button>
          </div>
        )}

        <div className="workspace">
          <div className="catalogue">
            <CatalogueBrowser
              onAdd={editable ? (item, qty) => act(
                () => api.post(`/api/revisions/${revision.revision_id}/lines`, { si_id: item.si_id, quantity: qty }),
                `${item.si_id} added; its 13 fields are snapshotted and its attribution frozen.`,
              ) : undefined}
            />
          </div>

          <div className="cart">
            <div className="cart-head">
              <div className="title">Estimate lines</div>
              <span className="spacer" />
              <button className="dashed" onClick={() => setCustomOpen(!customOpen)} data-testid="open-custom">
                + Custom (this estimate)
              </button>
              <button className="primary compact" onClick={() => setLibraryOpen(true)} data-testid="open-library">
                + Add to library
              </button>
            </div>

            {customOpen && (
              <CustomLineForm
                revisionId={revision.revision_id}
                onClose={() => setCustomOpen(false)}
                act={act}
              />
            )}

            {revision.lines.length === 0 && !customOpen && (
              <div className="cart-empty">Add items from the catalogue, import an SDW, or create a custom line.</div>
            )}
            <div className="cart-lines">
              {revision.lines.map((line: any) => (
                <CartLine key={line.line_id} line={line} editable={editable} act={act} />
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="scopebar">
        <span className="k">SCOPE TOTAL</span>
        <span className="v">
          {run ? run.scope_hours : "—"}
          <i> hrs</i>
        </span>
        <span className="divider" />
        <div className="roles">
          {run
            ? Object.entries(run.hours_by_role ?? {}).map(([role, hours]) => (
                <span key={role}>
                  {role}: <b>{hours as number}</b>
                </span>
              ))
            : <span className="quiet">Calculate to resolve hours from the frozen snapshots</span>}
        </div>
        <span className="lines">{revision.lines.length} lines</span>
        <button
          className="proceed"
          disabled={revision.lines.length === 0}
          data-testid="calculate"
          onClick={() => setSettingsOpen(true)}
        >
          Proceed to full estimate →
        </button>
      </div>

      {settingsOpen && (
        <SettingsModal
          revision={revision}
          onClose={() => setSettingsOpen(false)}
          act={act}
          editable={editable}
          onProceed={async (form: any) => {
            await act(async () => {
              if (editable) await api.put(`/api/revisions/${revision.revision_id}/settings`, form);
              await api.post(`/api/revisions/${revision.revision_id}/calculate`);
              nav(`/estimates/${estimateId}/results/${revision.revision_id}`);
            });
          }}
        />
      )}
      {libraryOpen && (
        <AddToLibrary
          revisionId={revision.revision_id}
          onClose={() => setLibraryOpen(false)}
          act={act}
        />
      )}
    </div>
  );
}

/** One line, in the prototype's collapsed-row shape: the name and its hours,
 * opening to the complexity tier, the quantity, the deal assumptions and the
 * adjustment with its mandatory reason. */
function CartLine({ line, editable, act }: { line: any; editable: boolean; act: any }) {
  const [open, setOpen] = useState(false);
  const [override, setOverride] = useState<string>(line.adjusted_hours ?? "");
  const [reason, setReason] = useState<string>(line.adjustment_reason ?? "");
  const [assumptions, setAssumptions] = useState<string>(line.deal_assumptions ?? "");
  const [promoted, setPromoted] = useState(false);
  const tierHours = [null, line.snap_level_1_hours, line.snap_level_2_hours, line.snap_level_3_hours][
    line.selected_complexity
  ];

  return (
    <div className="cart-line" data-testid={`line-${line.line_no}`}>
      <button className={`line-head ${open ? "open" : ""}`} onClick={() => setOpen(!open)}>
        <span className="grow">
          <span className="nm">
            {line.si_id ? <span className="siid">{line.si_id}</span> : <span className="pill quiet">CUSTOM</span>}
            <span className="ellipsis">{line.snap_template_name}</span>
          </span>
          <span className="sub">
            {line.snap_platform} / {line.snap_group} · {line.snap_role} · {TIER_LABELS[line.selected_complexity]} ×{" "}
            {line.quantity}
          </span>
        </span>
        <span className={`hrs ${line.adjusted_hours != null ? "adjusted" : ""}`} data-testid={`resolved-${line.line_no}`}>
          {line.resolved_hours != null ? `${line.resolved_hours} h` : `${tierHours ?? "—"} × ${line.quantity}`}
        </span>
      </button>

      {open && (
        <div className="line-body">
          {line.line_kind !== "CUSTOM" && (
            <>
              <div className="eyebrow quiet">COMPLEXITY LEVEL</div>
              <div className="tierpills">
                {[1, 2, 3].map((t) => (
                  <button
                    key={t}
                    className={line.selected_complexity === t ? "active" : ""}
                    disabled={!editable}
                    data-testid={t === 1 ? `tier-${line.line_no}` : undefined}
                    onClick={() => act(() => api.patch(`/api/lines/${line.line_id}`, { selected_complexity: t }))}
                  >
                    {TIER_LABELS[t]}
                  </button>
                ))}
              </div>
            </>
          )}

          <div className="eyebrow quiet">QUANTITY</div>
          <div className="qtystep">
            <button
              className="secondary"
              disabled={!editable || line.quantity <= 1}
              onClick={() => act(() => api.patch(`/api/lines/${line.line_id}`, { quantity: Number(line.quantity) - 1 }))}
            >
              −
            </button>
            <input
              type="number"
              min={1}
              disabled={!editable}
              defaultValue={line.quantity}
              data-testid={`qty-${line.line_no}`}
              onBlur={(e) => Number(e.target.value) !== Number(line.quantity) &&
                act(() => api.patch(`/api/lines/${line.line_id}`, { quantity: Number(e.target.value) }))}
            />
            <button
              className="secondary"
              disabled={!editable}
              onClick={() => act(() => api.patch(`/api/lines/${line.line_id}`, { quantity: Number(line.quantity) + 1 }))}
            >
              +
            </button>
            <span className="arith">
              {tierHours ?? "—"} × {line.quantity} = <b>{line.resolved_hours ?? Number(tierHours ?? 0) * Number(line.quantity)} h</b>
            </span>
          </div>

          <div className="eyebrow quiet">ASSUMPTIONS · DEAL-SPECIFIC</div>
          <textarea
            rows={2}
            disabled={!editable}
            value={assumptions}
            onChange={(e) => setAssumptions(e.target.value)}
            onBlur={() => assumptions !== (line.deal_assumptions ?? "") &&
              act(() => api.patch(`/api/lines/${line.line_id}`, { deal_assumptions: assumptions }))}
          />
          {line.snap_assumptions && <div className="small muted">Source assumptions kept: {line.snap_assumptions}</div>}

          <div className={`adjust ${override !== "" ? "on" : ""}`}>
            <div className="eyebrow quiet">ADJUSTED HOURS · REASON REQUIRED</div>
            <p className="small muted">
              Leave blank to use the library hours. Enter a number only when your judgement for this deal differs —
              the adjustment and its reason are recorded.
            </p>
            <div className="inline-fields">
              <input
                type="number"
                placeholder={String(tierHours ?? "")}
                disabled={!editable}
                value={override}
                data-testid={`override-${line.line_no}`}
                onChange={(e) => setOverride(e.target.value)}
              />
              {override !== "" && (
                <input
                  placeholder="Reason (required)"
                  disabled={!editable}
                  value={reason}
                  data-testid={`override-reason-${line.line_no}`}
                  onChange={(e) => setReason(e.target.value)}
                />
              )}
              {editable && (
                <button
                  className="secondary"
                  data-testid={`apply-override-${line.line_no}`}
                  onClick={() =>
                    act(() =>
                      override === ""
                        ? api.patch(`/api/lines/${line.line_id}`, { clear_override: true })
                        : api.patch(`/api/lines/${line.line_id}`, {
                            adjusted_hours: Number(override),
                            adjustment_reason: reason || null,
                          }),
                    )
                  }
                >
                  Apply
                </button>
              )}
            </div>
          </div>

          {line.snap_estimating_factor === null && (
            <div className="warn small">Estimating Factor is blank in the source</div>
          )}

          <details className="frozen">
            <summary>Frozen attribution</summary>
            <div className="small" data-testid={`attribution-${line.line_no}`}>
              <div>
                <b>Capability</b>:{" "}
                {line.capability_attribution.length
                  ? line.capability_attribution.map((a: any) => `${a.l1_key}→${a.sub_cap_id} via ${a.l3_id}`).join("; ")
                  : "none at add time"}
              </div>
              <div>
                <b>Offerings</b>:{" "}
                {line.offering_attribution.length
                  ? line.offering_attribution.map((a: any) => a.offering_id).join(", ")
                  : "none at add time"}
              </div>
            </div>
          </details>

          <div className="line-foot">
            {line.line_kind === "CUSTOM" && line.si_id === null && editable && !promoted && (
              <button
                className="linklike"
                data-testid={`promote-${line.line_no}`}
                onClick={() => act(async () => {
                  await api.post(`/api/lines/${line.line_id}/promote`, {});
                  setPromoted(true);
                }, "Candidate created; a GSIM Steward reviews it in Scope Item Administration.")}
              >
                ↑ Add to shared library
              </button>
            )}
            {editable && (
              <button className="linklike danger" onClick={() => act(() => api.del(`/api/lines/${line.line_id}`))}>
                Remove
              </button>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function SettingsModal({ revision, onClose, act, editable, onProceed }: any) {
  const [form, setForm] = useState({
    overall_complexity: revision.overall_complexity,
    overall_size: revision.overall_size,
    risk_level: revision.risk_level,
    new_logo: revision.new_logo,
    delivery_location: revision.delivery_location,
  });
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} data-testid="settings-drawer">
        <h2>Project settings</h2>
        <p className="small muted">
          The five settings the estimation engine asks for before it produces the full estimate. Risk is captured
          for reference and does not affect the calculation.
        </p>
        <div className="row"><label>Overall complexity</label>
          <select disabled={!editable} value={form.overall_complexity} onChange={(e) => set("overall_complexity", e.target.value)}>
            {["Low", "Medium", "High"].map((v) => <option key={v}>{v}</option>)}
          </select>
        </div>
        <div className="row"><label>Overall size</label>
          <select disabled={!editable} value={form.overall_size} onChange={(e) => set("overall_size", e.target.value)}>
            {["Small", "Medium", "Large"].map((v) => <option key={v}>{v}</option>)}
          </select>
        </div>
        <div className="row"><label>Risk level <span className="muted small">(reference only)</span></label>
          <select disabled={!editable} value={form.risk_level} onChange={(e) => set("risk_level", e.target.value)}>
            {["Low", "Medium", "High"].map((v) => <option key={v}>{v}</option>)}
          </select>
        </div>
        <div className="row"><label>New logo</label>
          <select disabled={!editable} value={form.new_logo ? "Yes" : "No"} onChange={(e) => set("new_logo", e.target.value === "Yes")}>
            <option>No</option><option>Yes</option>
          </select>
        </div>
        <div className="row"><label>Development team location</label>
          <select disabled={!editable} value={form.delivery_location} onChange={(e) => set("delivery_location", e.target.value)}>
            {["Onshore", "Nearshore", "Offshore"].map((v) => <option key={v}>{v}</option>)}
          </select>
        </div>
        <p className="small muted">
          Catalogue release {revision.capability_release_id} and rule {revision.rule_version} are in force (read-only).
        </p>
        <div className="modal-foot">
          <button className="primary" data-testid="settings-proceed" onClick={() => onProceed(form)}>
            Produce the full estimate →
          </button>
          <button className="secondary" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </div>
  );
}

/** A custom line for this estimate only — the prototype's inline form, with
 * the 13 GSIM fields it needs. Blanks stay blank. */
function CustomLineForm({ revisionId, onClose, act }: any) {
  const [form, setForm] = useState<any>({
    template_name: "", platform: "", group: "Custom", description: "", assumptions: "",
    estimating_factor: "Fixed Estimate", role: "Consultant", level_1_hours: 0, level_2_hours: 0, level_3_hours: 0,
    quantity: 1,
  });
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  return (
    <div className="custom-form" data-testid="custom-line-form">
      <div className="eyebrow quiet">CUSTOM SCOPE ITEM · THIS ESTIMATE</div>
      <input placeholder="What's the work?" data-testid="cf-name" value={form.template_name}
             onChange={(e) => set("template_name", e.target.value)} />
      <input placeholder="Scope item group (e.g. Case Management)" data-testid="cf-group" value={form.group}
             onChange={(e) => set("group", e.target.value)} />
      <div className="two">
        <select data-testid="cf-platform" value={form.platform} onChange={(e) => set("platform", e.target.value)}>
          <option value="">Platform…</option>
          {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
        </select>
        <select value={form.role} onChange={(e) => set("role", e.target.value)}>
          {["Consultant", "Developer", "Solution Architect", "Data Architect", "Data Migration Consultant",
            "Change Management Consultant"].map((r) => <option key={r}>{r}</option>)}
        </select>
      </div>
      <textarea rows={2} placeholder="Description" data-testid="cf-description" value={form.description}
                onChange={(e) => set("description", e.target.value)} />
      <input placeholder="Assumptions (optional)" value={form.assumptions}
             onChange={(e) => set("assumptions", e.target.value)} />
      <div className="two">
        <input placeholder="Estimating Factor" value={form.estimating_factor}
               onChange={(e) => set("estimating_factor", e.target.value)} />
        <input type="number" min={1} placeholder="Quantity" value={form.quantity}
               onChange={(e) => set("quantity", Number(e.target.value))} />
      </div>
      <div className="eyebrow quiet">HOURS · LOW / MODERATE / HIGH</div>
      <div className="three">
        <input type="number" data-testid="cf-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", Number(e.target.value))} />
        <input type="number" data-testid="cf-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", Number(e.target.value))} />
        <input type="number" data-testid="cf-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", Number(e.target.value))} />
      </div>
      <div className="form-foot">
        <button className="primary compact" data-testid="cf-add" onClick={() =>
          act(() => api.post(`/api/revisions/${revisionId}/lines/custom`, {
            ...form, description: form.description || null, assumptions: form.assumptions || null,
            estimating_factor: form.estimating_factor || null,
          }), "Custom line added; promote it from the line to propose it for the library.").then(onClose)}>
          Add to estimate
        </button>
        <button className="linklike" onClick={onClose}>Cancel</button>
      </div>
      <p className="small muted">
        Belongs to this estimate. Once added you can propose it for the shared library from the line.
      </p>
    </div>
  );
}

/** "+ Add to library": a proposal for the Global Scope Item Master. It creates
 * a candidate — never a GSIM row — which the GSIM Steward reviews and
 * publishes; publication inherits the Group's approved capability linkage. */
function AddToLibrary({ revisionId, onClose, act }: any) {
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [form, setForm] = useState<any>({
    platform_name: "", group_name: "", template_name: "", description: "", assumptions: "",
    estimating_factor: "", role_name: "Consultant",
    level_1_hours: 0, level_2_hours: 0, level_3_hours: 0,
  });
  const [alsoCart, setAlsoCart] = useState(true);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const groups = platforms?.platforms.find((p: any) => p.platform_name === form.platform_name)?.groups ?? [];
  const missing = !form.platform_name || !form.group_name || !form.template_name || !form.description;

  const submit = () =>
    act(async () => {
      await api.post("/api/candidates", {
        ...form,
        assumptions: form.assumptions || null,
        estimating_factor: form.estimating_factor || null,
      });
      if (alsoCart) {
        await api.post(`/api/revisions/${revisionId}/lines/custom`, {
          template_name: form.template_name, platform: form.platform_name, group: form.group_name,
          description: form.description, assumptions: form.assumptions || null,
          estimating_factor: form.estimating_factor || null, role: form.role_name,
          level_1_hours: form.level_1_hours, level_2_hours: form.level_2_hours, level_3_hours: form.level_3_hours,
          quantity: 1,
        });
      }
    }, "Proposed for the library. A GSIM Steward reviews it in Scope Item Administration; nothing is added to the master until it is published.").then(onClose);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()} data-testid="add-to-library">
        <h2>Add to the Global Scope Item library</h2>
        <p className="small muted">
          This is a proposal. A GSIM Steward reviews it and publishes it; on publication it takes the next identifier
          for its Platform and inherits its Group's approved capability and offering linkage with no mapping step.
        </p>
        <div className="two">
          <div>
            <div className="eyebrow quiet">PLATFORM * · FIXES THE LEGAL L3 SET</div>
            <select data-testid="gf-platform" value={form.platform_name}
                    onChange={(e) => set("platform_name", e.target.value)}>
              <option value="">choose…</option>
              {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
            </select>
          </div>
          <div>
            <div className="eyebrow quiet">SCOPE ITEM GROUP * · THE L4 UNIT</div>
            <input list="known-groups" data-testid="gf-group" value={form.group_name}
                   placeholder="e.g. Case Management" onChange={(e) => set("group_name", e.target.value)} />
            <datalist id="known-groups">
              {groups.map((g: any) => <option key={g.group_name} value={g.group_name} />)}
            </datalist>
          </div>
        </div>
        <div className="eyebrow quiet">SCOPE ITEM TEMPLATE NAME *</div>
        <input data-testid="gf-name" value={form.template_name} onChange={(e) => set("template_name", e.target.value)} />
        <div className="eyebrow quiet">DESCRIPTION *</div>
        <textarea rows={2} data-testid="gf-description" value={form.description}
                  onChange={(e) => set("description", e.target.value)} />
        <div className="eyebrow quiet">ASSUMPTIONS</div>
        <textarea rows={2} value={form.assumptions} onChange={(e) => set("assumptions", e.target.value)} />
        <div className="two">
          <div>
            <div className="eyebrow quiet">ESTIMATING FACTOR</div>
            <input value={form.estimating_factor} onChange={(e) => set("estimating_factor", e.target.value)}
                   placeholder="e.g. Fixed Estimate, # of Record Types" />
          </div>
          <div>
            <div className="eyebrow quiet">ROLE *</div>
            <select value={form.role_name} onChange={(e) => set("role_name", e.target.value)}>
              {["Consultant", "Developer", "Solution Architect", "Data Architect", "Data Migration Consultant",
                "Change Management Consultant"].map((r) => <option key={r}>{r}</option>)}
            </select>
          </div>
        </div>
        <div className="eyebrow quiet">HOURS · LOW / MODERATE / HIGH *</div>
        <div className="three">
          <input type="number" data-testid="gf-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", Number(e.target.value))} />
          <input type="number" data-testid="gf-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", Number(e.target.value))} />
          <input type="number" data-testid="gf-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", Number(e.target.value))} />
        </div>
        <label className="check">
          <input type="checkbox" checked={alsoCart} onChange={(e) => setAlsoCart(e.target.checked)} />
          Also add it to this estimate as a custom line
        </label>
        <div className="modal-foot">
          <button className="primary" disabled={missing} data-testid="gf-submit" onClick={submit}>
            Propose for the library
          </button>
          <button className="secondary" onClick={onClose}>Cancel</button>
        </div>
        {missing && <p className="small muted">Platform, Group, Template name and Description are required.</p>}
      </div>
    </div>
  );
}

function ImportControl({ revisionId, onDone, onError, disabled, autoOpen, onOpened }: any) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<any>(null);
  const [reasons, setReasons] = useState<Record<number, string>>({});
  const opened = useRef(false);

  if (autoOpen && !opened.current) {
    opened.current = true;
    setTimeout(() => {
      fileRef.current?.click();
      onOpened?.();
    }, 0);
  }

  const upload = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    try {
      setPreview(await api.postForm(`/api/revisions/${revisionId}/imports`, form));
    } catch (e) {
      onError(e);
    }
  };
  const confirm = async () => {
    try {
      await api.post(`/api/imports/${preview.import_id}/confirm`, { override_reasons: reasons });
      setPreview(null);
      onDone();
    } catch (e) {
      onError(e);
    }
  };
  const reject = async () => {
    try {
      await api.post(`/api/imports/${preview.import_id}/reject`);
      setPreview(null);
    } catch (e) {
      onError(e);
    }
  };

  return (
    <>
      <input ref={fileRef} type="file" accept=".xlsx" style={{ display: "none" }}
             onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} data-testid="import-file" />
      <button className="secondary" disabled={disabled} onClick={() => fileRef.current?.click()} data-testid="import">
        Import SDW…
      </button>
      {preview && (
        <div className="modal-backdrop">
          <div className="modal wide" data-testid="import-preview">
            <h2>Import preview — nothing is written until you confirm</h2>
            <p className="small muted">
              Sheet “{preview.sheet_name}”: {preview.matched_count} matched, {preview.unmatched_count} custom.
            </p>
            <div className="tablewrap">
              <table className="grid">
                <thead><tr><th>#</th><th>Platform</th><th>Item</th><th>Match</th><th>Hours</th><th>Override reason</th></tr></thead>
                <tbody>
                  {preview.rows.map((r: any) => (
                    <tr key={r.row_no}>
                      <td>{r.row_no}</td>
                      <td>{r.raw_platform}</td>
                      <td>{r.matched_si_id ? `${r.matched_si_id} — ${r.matched_template_name}` : `${r.raw_item} (custom)`}</td>
                      <td className="small">{r.match_method}</td>
                      <td>{r.raw_hours}{r.override_detected && <span className="warn"> override</span>}</td>
                      <td>
                        {r.override_detected && (
                          <input placeholder="required" value={reasons[r.row_no] ?? ""} data-testid={`import-reason-${r.row_no}`}
                                 onChange={(e) => setReasons({ ...reasons, [r.row_no]: e.target.value })} />
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="modal-foot">
              <button className="primary" onClick={confirm} data-testid="import-confirm">Confirm</button>
              <button className="danger-outline" onClick={reject}>Reject</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
