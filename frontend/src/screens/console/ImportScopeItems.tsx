import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad, dialogs, files } from "../../components/common";
import { DataTable, Feedback, KeyValue, PAGE, PageHeader, StatusPill, useAction, when } from "../../console/components";

/** Adding Scope Items from a spreadsheet (PLAN.md §19.4): upload, check the
 * mapping and the rows, commit. Every committed row is a candidate that waits
 * for a person under Candidates; nothing reaches the master from here. */
export default function ImportScopeItems() {
  const [imp, setImp] = useState<any>(null);
  const [history, reloadHistory] = useLoad<any>(() => api.get("/api/admin/scope-items/imports?limit=20"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(reloadHistory);
  const fileRef = useRef<HTMLInputElement>(null);
  const [designation, setDesignation] = useState("PLATFORM_BUILD");
  const [map, setMap] = useState<Record<string, string>>({});
  const [rowStatus, setRowStatus] = useState<string>("");
  const [offset, setOffset] = useState(0);
  const [rows, reloadRows] = useLoad<any>(
    () => (imp ? api.get(`/api/admin/scope-items/imports/${imp.import_id}?limit=${PAGE}&offset=${offset}${rowStatus ? `&status=${rowStatus}` : ""}`) : Promise.resolve(null)),
    [imp?.import_id, imp?.status, imp?.valid_count, rowStatus, offset]);

  const upload = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    const out = await run(() => api.postForm(`/api/admin/scope-items/imports?designation_default=${designation}`, form),
                          (r: any) => `Staged ${r.row_count} rows from ${r.file_name}: ${r.valid_count} valid.`);
    if (out) { setImp(out); setMap(out.column_map); setOffset(0); setRowStatus(""); }
    if (fileRef.current) fileRef.current.value = "";
  };
  const recheck = async () => {
    const out = await run(() => api.put(`/api/admin/scope-items/imports/${imp.import_id}/mapping`, { column_map: map, designation_default: designation }),
                          (r: any) => `Re-checked: ${r.valid_count} of ${r.row_count} rows valid.`);
    if (out) { setImp(out); setMap(out.column_map); }
  };
  const commit = async () => {
    const out = await run(() => api.post(`/api/admin/scope-items/imports/${imp.import_id}/commit`, { designation_default: designation }),
                          (r: any) => `${r.candidates_created} candidate(s) created and waiting for review; ${r.skipped.length} row(s) skipped.`);
    if (out) { const rec = await api.get(`/api/admin/scope-items/imports/${imp.import_id}`); setImp(rec); }
  };
  const discard = async () => {
    const reason = await dialogs.prompt("Why discard this import? (recorded)");
    if (!reason) return;
    const out = await run(() => api.post(`/api/admin/scope-items/imports/${imp.import_id}/discard`, { reason }), "Import discarded; the record is kept.");
    if (out) setImp(null);
  };
  const openPast = async (id: string) => {
    const rec = await run(() => api.get(`/api/admin/scope-items/imports/${id}`));
    if (rec) { setImp(rec); setMap(rec.column_map); setOffset(0); setRowStatus(""); }
  };

  const fields: string[] = imp?.fields ?? [];
  const required: string[] = imp?.required ?? [];
  const columns: string[] = imp
    ? Array.from(new Set([...Object.values(imp.column_map as Record<string, string>), ...(imp.unmapped_columns ?? []), ...((imp.summary?.ignored as string[]) ?? [])]))
    : [];
  const closed = imp && ["COMMITTED", "DISCARDED"].includes(imp.status);
  const changed = imp && JSON.stringify(map) !== JSON.stringify(imp.column_map);
  const counts = imp?.summary?.issue_counts ?? {};

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Import from spreadsheet" }]} />
      <PageHeader eyebrow="SCOPE LIBRARY" title="Import Scope Items from a spreadsheet"
                  lede={<>Columns are matched to the master's thirteen fields by name; every row is checked the way the form checks one; the valid rows become candidates that <b>wait for a person</b> under <Link to="/admin/candidates">Candidates</Link>. Identifiers are minted on publication, never imported, and a blank cell stays blank.</>}
                  actions={<a className="secondary-btn" href="/api/admin/scope-items/imports/template" data-testid="imp-template"
                             onClick={(e) => { e.preventDefault(); files.download("/api/admin/scope-items/imports/template"); }}>Download the template</a>} />
      <Feedback error={error} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      {/* ---- 1. upload ---- */}
      <div className="card step">
        <div className="eyebrow quiet">1 · UPLOAD</div>
        <div className="inline-fields">
          <input ref={fileRef} type="file" accept=".xlsx,.xlsm,.csv" data-testid="imp-upload" disabled={busy}
                 onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
          <label className="small">Rows without a Designation are&nbsp;
            <select value={designation} onChange={(e) => setDesignation(e.target.value)} data-testid="imp-designation">
              <option value="PLATFORM_BUILD">platform builds</option>
              <option value="SERVICE_ACTIVITY">service activities</option>
            </select>
          </label>
          <span className="small muted">.xlsx, .xlsm or .csv up to 5 MB and 2,000 rows. Columns: Platform, Scope Item Group Name, Scope Item Template Name, Description, Assumptions, Estimating Factor, Role, Level 1/2/3 Hours, Scoping Guidance, Scoping Questions, and optionally Designation and Sub-capabilities.</span>
        </div>
      </div>

      {imp && (
        <>
          {/* ---- 2. map and check ---- */}
          <div className="card step" data-testid="imp-mapping">
            <div className="eyebrow quiet">2 · MAP AND CHECK · {imp.file_name} · <StatusPill value={imp.status} /></div>
            <KeyValue rows={[
              ["Sheet", imp.sheet_name ?? "—"], ["Header row", imp.header_row ?? "—"],
              ["Rows", `${imp.row_count} read · ${imp.valid_count} valid · ${counts.INVALID ?? 0} invalid · ${counts.DUPLICATE ?? 0} duplicate`],
              ["Ignored columns", imp.summary?.ignored?.length ? `${imp.summary.ignored.join(", ")} (identifiers are minted, never imported)` : "none"],
              ["Unmapped columns", imp.unmapped_columns?.length ? imp.unmapped_columns.join(", ") : "none"],
            ]} />
            {Object.keys(imp.summary?.ambiguous ?? {}).length > 0 && (
              <p className="small warn" data-testid="imp-ambiguous">
                Left for you to choose: {Object.entries(imp.summary.ambiguous).map(([f, cols]: any) => `${f} (${cols.join(" or ")})`).join("; ")}.
              </p>
            )}
            <div className="tablewrap">
              <table className="grid console-grid dense">
                <thead><tr><th>Field</th><th>Source column</th><th>Matched by</th></tr></thead>
                <tbody>
                  {fields.map((fld) => (
                    <tr key={fld}>
                      <td>{fld}{required.includes(fld) && <span className="req"> *</span>}</td>
                      <td>
                        <select value={map[fld] ?? ""} disabled={closed} data-testid={`imp-map-${fld}`}
                                onChange={(e) => { const next = { ...map }; if (e.target.value) next[fld] = e.target.value; else delete next[fld]; setMap(next); }}>
                          <option value="">— not in the file —</option>
                          {columns.map((c) => <option key={c} value={c}>{c}</option>)}
                        </select>
                      </td>
                      <td className="small muted">{imp.summary?.reasons?.[fld]?.via ?? (map[fld] ? "chosen by hand" : "")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            {!closed && (
              <div className="inline-fields">
                <button className="secondary compact" disabled={!changed || busy} onClick={recheck} data-testid="imp-recheck">Re-check with this mapping</button>
                {changed && <span className="small warn">the mapping changed — re-check before committing</span>}
              </div>
            )}
            {Object.keys(counts.by_code ?? {}).length > 0 && (
              <div className="issuebar" data-testid="imp-issues">
                {Object.entries(counts.by_code).sort().map(([code, n]: any) => <span key={code} className={`spill ${["BLANK", "NORMALISED", "SIMILAR_NAME", "NEW_GROUP", "NEW_FACTOR"].includes(code) ? "quiet" : "bad"}`}>{code.toLowerCase().replaceAll("_", " ")} {n}</span>)}
              </div>
            )}
          </div>

          {/* ---- rows ---- */}
          <div className="card step">
            <div className="eyebrow quiet">ROWS</div>
            <div className="segmented">
              {["", "VALID", "INVALID", "DUPLICATE", "CANDIDATE", "SKIPPED"].map((s) => (
                <button key={s || "all"} className={rowStatus === s ? "active" : ""} onClick={() => { setRowStatus(s); setOffset(0); }}>{s || "All"}</button>
              ))}
            </div>
            <DataTable
              testid="imp-rows" dense
              rows={rows?.rows?.items} total={rows?.rows?.total} offset={offset} onOffset={setOffset}
              rowKey={(r: any) => String(r.row_no)}
              columns={[
                { key: "row_no", label: "Row", className: "num" },
                { key: "status", label: "Status", render: (r: any) => <StatusPill value={r.status} /> },
                { key: "item", label: "Scope Item", render: (r: any) => <><b>{r.mapped.template_name ?? <span className="blank-marker">blank</span>}</b><div className="small muted">{r.mapped.platform_name} / {r.mapped.group_name}</div></> },
                { key: "hours", label: "L / M / H", className: "num", render: (r: any) => `${r.mapped.level_1_hours ?? "—"} / ${r.mapped.level_2_hours ?? "—"} / ${r.mapped.level_3_hours ?? "—"}` },
                { key: "role", label: "Role", render: (r: any) => r.mapped.role_name ?? "—" },
                { key: "issues", label: "Issues", render: (r: any) => (
                  <span className="small">{(r.issues ?? []).filter((i: any) => i.code !== "BLANK").map((i: any, k: number) => (
                    <span key={k} className={["NORMALISED", "SIMILAR_NAME", "NEW_GROUP", "NEW_FACTOR"].includes(i.code) ? "muted" : "warn"}>{i.field}: {i.message}{k < r.issues.length - 1 ? "; " : ""}</span>
                  ))}{(r.issues ?? []).some((i: any) => i.code === "BLANK") && <span className="muted"> · blanks: {r.issues.filter((i: any) => i.code === "BLANK").map((i: any) => i.field.replace("_", " ")).join(", ")}</span>}</span>) },
                { key: "candidate", label: "Became", render: (r: any) => r.candidate_id ? <Link to={`/admin/candidates?import_id=${imp.import_id}&status=`}>candidate</Link> : "—" },
              ]}
            />
          </div>

          {/* ---- 3. commit ---- */}
          <div className="card step">
            <div className="eyebrow quiet">3 · COMMIT</div>
            {closed ? (
              <p className="small">
                This import is <b>{imp.status.toLowerCase()}</b>{imp.committed_at ? ` at ${when(imp.committed_at)}` : ""}.
                {imp.status === "COMMITTED" && <> Its candidates are under <Link to={`/admin/candidates?import_id=${imp.import_id}&status=`} data-testid="imp-to-candidates">Candidates</Link>, waiting for review.</>}
              </p>
            ) : (
              <>
                <p className="small">
                  <b>{imp.valid_count}</b> valid row(s) become candidates that wait for review; {counts.INVALID ?? 0} invalid and {counts.DUPLICATE ?? 0} duplicate row(s) are skipped and named. Nothing is published from here.
                </p>
                <div className="inline-fields">
                  <button className="primary" disabled={busy || changed || imp.valid_count === 0} onClick={commit} data-testid="imp-commit">
                    Create {imp.valid_count} candidate(s) for review
                  </button>
                  <button className="danger-outline" disabled={busy} onClick={discard} data-testid="imp-discard">Discard this import</button>
                </div>
              </>
            )}
          </div>
        </>
      )}

      <div className="eyebrow quiet section">PAST IMPORTS</div>
      <DataTable
        testid="imp-history" dense
        rows={history?.imports} total={history?.total}
        rowKey={(r: any) => r.import_id}
        onRowClick={(r: any) => openPast(r.import_id)} activeKey={imp?.import_id}
        empty="No imports yet."
        columns={[
          { key: "created_at", label: "When", render: (r: any) => <span className="small">{when(r.created_at)}</span> },
          { key: "file_name", label: "File", render: (r: any) => <><b>{r.file_name}</b><div className="small muted">{r.source.toLowerCase()} · {r.created_by}</div></> },
          { key: "rows", label: "Rows", className: "num", render: (r: any) => `${r.row_count} · ${r.valid_count} valid` },
          { key: "candidates", label: "Candidates", className: "num", render: (r: any) => r.candidates },
          { key: "status", label: "Status", render: (r: any) => <StatusPill value={r.status} /> },
        ]}
      />
    </div>
  );
}
