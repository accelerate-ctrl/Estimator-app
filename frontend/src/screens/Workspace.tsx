import { useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import type { Me } from "../App";
import CatalogueBrowser from "../components/CatalogueBrowser";
import { Badge, ErrorNotice, Notice, TIER_LABELS, useLoad } from "../components/common";

/** The estimate workspace (UI brief §5.4): catalogue on the left two-thirds,
 * cart on the right third, settings drawer and the actions bar on top. */
export default function Workspace({ me }: { me: Me }) {
  const { estimateId } = useParams();
  const nav = useNavigate();
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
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
  if (!estimate || !revision) return <div>Loading…</div>;
  const editable = ["DRAFT", "CALCULATED"].includes(revision.status) && estimate.status !== "ARCHIVED";

  return (
    <div>
      {/* the prototype's build bar: where you came from, what you are building,
          and every action on the estimate — sticky under the shell's own bar */}
      <div className="workbar">
        <button className="secondary" onClick={() => nav("/")}>← My estimates</button>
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
        <button className="primary" data-testid="calculate" onClick={() => act(async () => {
          await api.post(`/api/revisions/${revision.revision_id}/calculate`);
          nav(`/estimates/${estimateId}/results/${revision.revision_id}`);
        })}>
          Calculate
        </button>
        <button className="secondary" onClick={() => setNotice(`All changes are saved to revision ${revision.revision_no}; nothing is stored outside the database.`)}>
          Save
        </button>
        <button className="secondary" data-testid="new-revision" onClick={() => act(
          () => api.post(`/api/estimates/${estimateId}/revisions`),
          "New revision created; the previous one is superseded and kept.",
        )}>
          New revision
        </button>
        <ImportControl revisionId={revision.revision_id} onDone={() => { reloadRevision(); }} onError={setError} disabled={!editable} />
        <button className="secondary" data-testid="export" onClick={() => act(async () => {
          const job = await api.post(`/api/revisions/${revision.revision_id}/export`);
          window.open(job.download_url, "_blank");
          setNotice(`Export recorded (${job.file_name}); the link expires in ${job.expires_in_seconds}s.`);
        })}>
          Export
        </button>
        <button className="secondary" data-testid="submit" onClick={() => act(
          () => api.post(`/api/revisions/${revision.revision_id}/submit`), "Revision submitted for approval.",
        )}>
          Submit
        </button>
        <button className="secondary" onClick={() => setSettingsOpen(true)} data-testid="open-settings">
          Settings
        </button>
        <button className="secondary" onClick={() => setCustomOpen(true)} data-testid="open-custom">
          Custom line
        </button>
        <button className="secondary" onClick={() => nav(`/estimates/${estimateId}/results/${revision.revision_id}`)}>
          Results
        </button>
        </div>
      </div>

      <div className="content">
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
          <h2>Cart · {revision.lines.length} lines</h2>
          {revision.lines.map((line: any) => (
            <CartLine key={line.line_id} line={line} editable={editable} act={act} />
          ))}
          {revision.lines.length === 0 && <div className="muted">Add Scope Items from the catalogue.</div>}
        </div>
      </div>
      </div>

      {settingsOpen && (
        <SettingsDrawer revision={revision} onClose={() => setSettingsOpen(false)} act={act} editable={editable} />
      )}
      {customOpen && (
        <CustomLineForm revisionId={revision.revision_id} onClose={() => setCustomOpen(false)} act={act} />
      )}
    </div>
  );
}

function CartLine({ line, editable, act }: { line: any; editable: boolean; act: any }) {
  const [override, setOverride] = useState<string>(line.adjusted_hours ?? "");
  const [reason, setReason] = useState<string>(line.adjustment_reason ?? "");
  const [showTrace, setShowTrace] = useState(false);
  const [assumptions, setAssumptions] = useState<string>(line.deal_assumptions ?? "");
  const [promoted, setPromoted] = useState(false);

  return (
    <div className="line-item" data-testid={`line-${line.line_no}`}>
      <div className="row1">
        <div>
          {line.line_kind === "CUSTOM" ? <span className="badge custom">custom</span> : <b>{line.si_id}</b>}{" "}
          {line.snap_template_name}
          <div className="small muted">
            {line.snap_platform} / {line.snap_group} · {line.snap_role}
          </div>
        </div>
        <b data-testid={`resolved-${line.line_no}`}>{line.resolved_hours ?? "—"} h</b>
      </div>
      <div className="inline-fields">
        <label>
          Tier{" "}
          <select
            disabled={!editable}
            value={line.selected_complexity}
            data-testid={`tier-${line.line_no}`}
            onChange={(e) => act(() => api.patch(`/api/lines/${line.line_id}`, { selected_complexity: Number(e.target.value) }))}
          >
            {[1, 2, 3].map((t) => (
              <option key={t} value={t}>
                {TIER_LABELS[t]}
              </option>
            ))}
          </select>
        </label>
        <label>
          Qty{" "}
          <input
            type="number"
            min={0.01}
            step="1"
            style={{ width: "70px" }}
            disabled={!editable}
            defaultValue={line.quantity}
            data-testid={`qty-${line.line_no}`}
            onBlur={(e) => Number(e.target.value) !== Number(line.quantity) &&
              act(() => api.patch(`/api/lines/${line.line_id}`, { quantity: Number(e.target.value) }))}
          />
        </label>
        {editable && (
          <button className="danger-outline" onClick={() => act(() => api.del(`/api/lines/${line.line_id}`))}>
            Remove
          </button>
        )}
      </div>
      <div className="inline-fields">
        <label className="small">Deal assumptions</label>
        <input
          style={{ flex: 1, minWidth: "150px" }}
          disabled={!editable}
          value={assumptions}
          onChange={(e) => setAssumptions(e.target.value)}
          onBlur={() => assumptions !== (line.deal_assumptions ?? "") &&
            act(() => api.patch(`/api/lines/${line.line_id}`, { deal_assumptions: assumptions }))}
        />
        <span className="small muted" title={line.snap_assumptions ?? "blank in the source"}>source kept</span>
      </div>
      <div className="inline-fields">
        <label className="small">Override h</label>
        <input
          type="number"
          style={{ width: "90px" }}
          disabled={!editable}
          value={override}
          data-testid={`override-${line.line_no}`}
          onChange={(e) => setOverride(e.target.value)}
        />
        {override !== "" && (
          <input
            placeholder="Reason (required)"
            style={{ flex: 1, minWidth: "140px" }}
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
                  : api.patch(`/api/lines/${line.line_id}`, { adjusted_hours: Number(override), adjustment_reason: reason || null }),
              )
            }
          >
            Apply
          </button>
        )}
      </div>
      {line.snap_estimating_factor === null && <div className="warn small">Estimating Factor is blank in the source</div>}
      <button className="secondary small" onClick={() => setShowTrace(!showTrace)}>
        {showTrace ? "Hide" : "Show"} frozen attribution
      </button>
      {line.line_kind === "CUSTOM" && line.si_id === null && editable && !promoted && (
        <button
          className="secondary small"
          data-testid={`promote-${line.line_no}`}
          onClick={() => act(async () => {
            await api.post(`/api/lines/${line.line_id}/promote`, {});
            setPromoted(true);
          }, "Candidate created; the GSIM Steward will review it in GSIM Administration.")}
        >
          Add to GSIM
        </button>
      )}
      {showTrace && (
        <div className="small" data-testid={`attribution-${line.line_no}`}>
          <div>
            <b>Capability (frozen)</b>:{" "}
            {line.capability_attribution.length
              ? line.capability_attribution.map((a: any) => `${a.l1_key}→${a.sub_cap_id} via ${a.l3_id}`).join("; ")
              : "none at add time"}
          </div>
          <div>
            <b>Offerings (frozen)</b>:{" "}
            {line.offering_attribution.length
              ? line.offering_attribution.map((a: any) => a.offering_id).join(", ")
              : "none at add time"}
          </div>
        </div>
      )}
    </div>
  );
}

function SettingsDrawer({ revision, onClose, act, editable }: any) {
  const [form, setForm] = useState({
    overall_complexity: revision.overall_complexity,
    overall_size: revision.overall_size,
    risk_level: revision.risk_level,
    new_logo: revision.new_logo,
    delivery_location: revision.delivery_location,
  });
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()} data-testid="settings-drawer">
        <h2>Deal settings</h2>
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
        {editable && (
          <button className="primary" onClick={() => act(() => api.put(`/api/revisions/${revision.revision_id}/settings`, form), "Settings saved.").then(onClose)}>
            Save settings
          </button>
        )}{" "}
        <button className="secondary" onClick={onClose}>Close</button>
      </div>
    </div>
  );
}

function CustomLineForm({ revisionId, onClose, act }: any) {
  const [form, setForm] = useState<any>({
    template_name: "", platform: "", group: "Custom", description: "", assumptions: "",
    estimating_factor: "Fixed Estimate", role: "Consultant", level_1_hours: 0, level_2_hours: 0, level_3_hours: 0,
    quantity: 1,
  });
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <div className="drawer" onClick={(e) => e.stopPropagation()} data-testid="custom-line-form">
        <h2>Custom line — the 13 GSIM fields</h2>
        <p className="small muted">Blanks stay blank; nothing is filled for you.</p>
        <div className="row"><label>Template name</label>
          <input data-testid="cf-name" value={form.template_name} onChange={(e) => set("template_name", e.target.value)} /></div>
        <div className="row"><label>Platform</label>
          <select data-testid="cf-platform" value={form.platform} onChange={(e) => set("platform", e.target.value)}>
            <option value="">choose…</option>
            {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
          </select></div>
        <div className="row"><label>Group</label>
          <input data-testid="cf-group" value={form.group} onChange={(e) => set("group", e.target.value)} /></div>
        <div className="row"><label>Description</label>
          <textarea data-testid="cf-description" value={form.description} onChange={(e) => set("description", e.target.value)} /></div>
        <div className="row"><label>Assumptions</label>
          <textarea value={form.assumptions} onChange={(e) => set("assumptions", e.target.value)} /></div>
        <div className="row"><label>Estimating Factor</label>
          <input value={form.estimating_factor} onChange={(e) => set("estimating_factor", e.target.value)} /></div>
        <div className="row"><label>Role</label>
          <input value={form.role} onChange={(e) => set("role", e.target.value)} /></div>
        <div className="row"><label>Hours L1 / L2 / L3</label>
          <span>
            <input type="number" style={{ width: 64 }} data-testid="cf-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", Number(e.target.value))} />{" "}
            <input type="number" style={{ width: 64 }} data-testid="cf-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", Number(e.target.value))} />{" "}
            <input type="number" style={{ width: 64 }} data-testid="cf-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", Number(e.target.value))} />
          </span></div>
        <div className="row"><label>Quantity</label>
          <input type="number" style={{ width: 80 }} value={form.quantity} onChange={(e) => set("quantity", Number(e.target.value))} /></div>
        <button className="primary" data-testid="cf-add" onClick={() =>
          act(() => api.post(`/api/revisions/${revisionId}/lines/custom`, {
            ...form, description: form.description || null, assumptions: form.assumptions || null,
            estimating_factor: form.estimating_factor || null,
          }), "Custom line added.").then(onClose)}>
          Add line
        </button>{" "}
        <button className="secondary" onClick={onClose}>Cancel</button>
      </div>
    </div>
  );
}

function ImportControl({ revisionId, onDone, onError, disabled }: any) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [preview, setPreview] = useState<any>(null);
  const [reasons, setReasons] = useState<Record<number, string>>({});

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
        Import SDW
      </button>
      {preview && (
        <div className="drawer-backdrop">
          <div className="drawer" style={{ width: 640 }} data-testid="import-preview">
            <h2>Import preview — nothing is written until you confirm</h2>
            <p className="small muted">
              Sheet “{preview.sheet_name}”: {preview.matched_count} matched, {preview.unmatched_count} custom.
            </p>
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
            <p>
              <button className="primary" onClick={confirm} data-testid="import-confirm">Confirm</button>{" "}
              <button className="danger-outline" onClick={reject}>Reject</button>
            </p>
          </div>
        </div>
      )}
    </>
  );
}
