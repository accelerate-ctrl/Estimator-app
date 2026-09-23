import { useState } from "react";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { startDownload, useLoad } from "../../components/common";
import { DataTable, Feedback, PAGE, PageHeader, StatusPill, useAction, when } from "../../console/components";

/** Exports and worksheet uploads: what was produced, for whom, and a fresh
 * link when the ten-minute one has expired. */
export default function Files() {
  const [tab, setTab] = useState<"exports" | "imports">("exports");
  const [offset, setOffset] = useState(0);
  const [data, reload, loadError] = useLoad<any>(
    () => api.get(`/api/admin/files/${tab}?limit=${PAGE}&offset=${offset}`), [tab, offset]);
  const { run, error, notice, setError, setNotice } = useAction(reload);
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Files" }]} />
      <PageHeader eyebrow="ESTIMATES" title="Files" lede="Every Excel export and every Scope Definition Worksheet upload, newest first." />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />
      <div className="tabs">
        <button className={tab === "exports" ? "active" : ""} onClick={() => { setTab("exports"); setOffset(0); }} data-testid="files-exports">Exports</button>
        <button className={tab === "imports" ? "active" : ""} onClick={() => { setTab("imports"); setOffset(0); }} data-testid="files-imports">Worksheet uploads</button>
      </div>
      {tab === "exports" ? (
        <DataTable testid="files-table" rows={data?.exports} total={data?.total} offset={offset} onOffset={setOffset} error={loadError}
                   rowKey={(x: any) => x.export_id} empty="No exports yet."
                   columns={[
                     { key: "created_at", label: "When", render: (x: any) => <span className="small">{when(x.created_at)}</span> },
                     { key: "estimate_name", label: "Estimate", render: (x: any) => <><b>{x.estimate_name}</b><div className="small muted">{x.client_name || "no client"} · revision {x.revision_no}</div></> },
                     { key: "owner_user_id", label: "Owner" },
                     { key: "created_by", label: "Exported by" },
                     { key: "status", label: "Status", render: (x: any) => <StatusPill value={x.status} /> },
                     { key: "link", label: "", render: (x: any) => x.status === "DONE" && (
                       <button className="secondary compact" onClick={() => run(async () => {
                         const link = await api.post(`/api/admin/files/exports/${x.export_id}/link`);
                         startDownload(link.download_url);
                       }, "A fresh link; the download starts now, it expires in ten minutes and is recorded in Audit.")}>Download</button>) },
                   ]} />
      ) : (
        <DataTable testid="files-table" rows={data?.imports} total={data?.total} offset={offset} onOffset={setOffset} error={loadError}
                   rowKey={(x: any) => x.import_id} empty="No worksheet uploads yet."
                   columns={[
                     { key: "created_at", label: "When", render: (x: any) => <span className="small">{when(x.created_at)}</span> },
                     { key: "file_name", label: "File", render: (x: any) => <><b>{x.file_name}</b><div className="small muted">sheet {x.sheet_name ?? "—"} · sha256 {String(x.file_checksum).slice(0, 12)}…</div></> },
                     { key: "estimate_name", label: "Estimate", render: (x: any) => x.estimate_name ? <>{x.estimate_name}<div className="small muted">revision {x.revision_no} · {x.owner_user_id}</div></> : "—" },
                     { key: "matched", label: "Matched / unmatched", className: "num", render: (x: any) => `${x.matched_count ?? 0} / ${x.unmatched_count ?? 0}` },
                     { key: "status", label: "Status", render: (x: any) => <StatusPill value={x.status} /> },
                     { key: "created_by", label: "Uploaded by" },
                   ]} />
      )}
    </div>
  );
}
