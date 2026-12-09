import { useMemo, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api } from "../../api";
import type { Me } from "../../App";
import { useLoad } from "../../components/common";
import { canPassFiles, newId, Sheet, usd0 } from "./shared";

/** My estimates: the first page. The ways in are New estimate and Import SDW; below them, the estimates saved under
 * this account, read from GET /api/estimates. Creating writes the estimate (POST /api/estimates with an id minted
 * here, so a repeated press returns the same row); the studio takes an estimate that never gets a line back. */
export default function Home({ me }: { me: Me }) {
  const nav = useNavigate();
  const loc = useLocation();
  const [key, setKey] = useState(0);
  const [data, , loadError] = useLoad<any>(() => api.get("/api/estimates"), [key]);
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const itemCount = useMemo(() => platforms?.platforms?.reduce((s: number, p: any) => s + (p.item_count ?? 0), 0) ?? null, [platforms]);
  const [error, setError] = useState<any>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [all, setAll] = useState(false);
  const [confirming, setConfirming] = useState<string | null>(null);
  // a new estimate is named first: the name and client are asked here, the estimate is created, and its lines are built next
  const [newOpen, setNewOpen] = useState(() => new URLSearchParams(loc.search).get("new") === "1");
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [creating, setCreating] = useState(false);
  const createId = useRef<string>(newId());
  const create = async () => {
    if (!name.trim() || creating) return;
    setCreating(true); setError(null);
    try {
      const made = await api.post("/api/estimates", { estimate_id: createId.current, estimate_name: name.trim(), client_name: client.trim() || null });
      nav(`/estimates/${made.estimate_id}`);
    } catch (e) { setError(e); } finally { setCreating(false); }
  };

  const remove = async (e: any) => {
    setError(null);
    try { await api.del(`/api/estimates/${e.estimate_id}`); setConfirming(null); setKey((k) => k + 1); }
    catch (err) { setError(err); }
  };

  const list: any[] = data?.estimates ?? [];
  const shown = all ? list : list.slice(0, 8);
  const greeting = (me.display_name || me.email.split("@")[0]).split(/[ .]/)[0];

  return (
    <div className="zr" data-testid="zr-home">
      <section className="zr-hero">
        <svg className="lines" width="760" height="340" viewBox="0 0 760 340" fill="none" aria-hidden="true">
          <path d="M10 290 C 180 110, 320 310, 470 150 S 700 50, 750 110" stroke="#27bbaf" strokeWidth="1.5" />
          <path d="M60 330 C 220 190, 360 350, 520 210 S 700 150, 750 200" stroke="#62d7b8" strokeWidth="1" style={{ animationDelay: ".3s" }} />
          <circle cx="470" cy="150" r="6" fill="#62d7b8" /><circle cx="520" cy="210" r="4" fill="#fe9732" />
        </svg>
        <div className="wrap">
          <p className="kick in">Scope &amp; estimation{greeting ? ` · Hello ${greeting.charAt(0).toUpperCase()}${greeting.slice(1)}` : ""}</p>
          <h1 className="in" style={{ animationDelay: "60ms" }}>Your estimates, built from scope Zennify already knows how to deliver.</h1>
          <p className="sub in" style={{ animationDelay: "120ms" }}>
            {itemCount != null ? `${itemCount} scope items in the shared library. ` : ""}Build a new estimate, import a Scope Definition Worksheet, or reopen one of yours.
          </p>
          <div className="acts in" style={{ animationDelay: "180ms" }}>
            <button type="button" className="b pri big" data-testid="new-estimate" aria-expanded={newOpen} onClick={() => setNewOpen(!newOpen)}>+ New estimate</button>
            {canPassFiles() && <button type="button" className="b ghost-d big" data-testid="import-sdw" onClick={() => setImportOpen(true)}>Import SDW</button>}
          </div>
          <div className={`exp${newOpen ? " open" : ""}`}><div>
            <form className="zr-newform" onSubmit={(e) => { e.preventDefault(); void create(); }}>
              <label>Estimate name<input value={name} onChange={(e) => setName(e.target.value)} data-testid="new-estimate-name" placeholder="For example, Data Cloud activation" tabIndex={newOpen ? 0 : -1} autoFocus={newOpen} /></label>
              <label className="c">Client<input value={client} onChange={(e) => setClient(e.target.value)} data-testid="new-estimate-client" placeholder="Optional" tabIndex={newOpen ? 0 : -1} /></label>
              <button type="submit" className="b" disabled={!name.trim() || creating} data-testid="create-estimate" tabIndex={newOpen ? 0 : -1}>{creating ? "Creating…" : "Create and start scoping"}</button>
              <p className="why">Name the estimate first; you build its lines next. Every change is saved as you make it, and an estimate you leave without any scope is taken back.</p>
            </form>
          </div></div>
        </div>
      </section>

      <main className="zr-main">
        {(error || loadError) && (
          <div className="zr-note err" role="alert">{(error || loadError)?.message}
            {error && <button className="b sm" onClick={() => setError(null)}>Dismiss</button>}
            {!error && loadError && <button className="b sm" onClick={() => setKey((k) => k + 1)}>Try again</button>}
          </div>
        )}
        <p className="eyebrow-z">My estimates · saved under your account{list.length ? ` · ${list.length}` : ""}</p>
        {!data && !loadError && <div className="zr-empty">Loading your estimates…</div>}
        {data && list.length === 0 && (
          <div className="zr-empty">Nothing saved yet. Start with <b>New estimate</b> or <b>Import SDW</b>: an estimate is listed here once it has scope on it.</div>
        )}
        {list.length > 0 && (
          <div className="zr-list" data-testid="est-list">
            {shown.map((e: any, i: number) => {
              const fix = !!e.to_complete;
              const status = fix ? "Scope to complete" : e.calculation_stale ? "Lines changed" : e.price != null ? (e.adjusted ? "Staffing adjusted" : "Priced") : "Draft";
              return (
                <div className="zr-rowwrap in" key={e.estimate_id} style={{ animationDelay: `${Math.min(i, 10) * 40}ms` }}>
                  <button type="button" className="zr-row" onClick={() => nav(`/estimates/${e.estimate_id}`)} data-testid={`open-${e.estimate_name}`}>
                    <span className="nm"><b>{e.estimate_name}</b><span>{e.client_name || "No client"} · Revision {e.latest_revision_no} · {new Date(e.updated_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}</span></span>
                    <span className={`st${fix || e.calculation_stale ? " fix" : ""}`}>{status}</span>
                    <span className="hw">
                      {e.scope_hours != null ? `${e.scope_hours} h` : "Not calculated"}{e.total_weeks != null ? ` · ${e.total_weeks} wk` : ""}
                      {e.rules_outdated && <small>Rules updated since</small>}
                    </span>
                    <span className="pr">{e.price != null ? usd0(e.price) : "–"}{e.price != null && <small>{e.include_contingency ? "with contingency" : "without contingency"}</small>}</span>
                    <span className="go" aria-hidden="true">→</span>
                  </button>
                  {confirming === e.estimate_id ? (
                    <span className="del on" style={{ display: "flex", gap: 6, background: "#fff", padding: 4, borderRadius: 4 }}>
                      <button className="b sm danger" onClick={() => void remove(e)} data-testid={`confirm-delete-${e.estimate_name}`}>Delete</button>
                      <button className="b sm" onClick={() => setConfirming(null)}>Keep</button>
                    </span>
                  ) : (
                    <button className="b sm del" aria-label={`Delete ${e.estimate_name}`} onClick={() => setConfirming(e.estimate_id)} data-testid={`delete-${e.estimate_name}`}>Delete</button>
                  )}
                </div>
              );
            })}
          </div>
        )}
        {list.length > 8 && <button className="lk zr-more" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${list.length} estimates`}</button>}
      </main>

      {importOpen && <ImportSheet onClose={() => setImportOpen(false)} onOpen={(id) => nav(`/estimates/${id}?step=review`)} />}
    </div>
  );
}

/** Import SDW: the worksheet becomes the estimate's lines (POST /api/revisions/{id}/imports). The estimate is created to
 * receive it, under the name given here; if the upload is refused, the empty estimate is taken back. */
function ImportSheet({ onClose, onOpen }: { onClose: () => void; onOpen: (estimateId: string) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [name, setName] = useState("");
  const [client, setClient] = useState("");
  const [stage, setStage] = useState<"choose" | "upload" | "done">("choose");
  const [out, setOut] = useState<any>(null);
  const [error, setError] = useState<any>(null);
  const made = useRef<{ estimate_id: string; revision_id: string } | null>(null);
  const id = useRef(newId());
  const fileRef = useRef<HTMLInputElement>(null);

  const pick = (f: File | undefined) => {
    if (!f) return;
    setFile(f);
    if (!name.trim()) setName(f.name.replace(/\.xlsx$/i, "").replace(/[_]+/g, " ").trim());
  };
  const upload = async () => {
    if (!file || !name.trim()) return;
    setStage("upload"); setError(null);
    let createdHere = false;
    try {
      if (!made.current) {
        const est = await api.post("/api/estimates", { estimate_id: id.current, estimate_name: name.trim(), client_name: client.trim() || null });
        made.current = { estimate_id: est.estimate_id, revision_id: est.revisions[0].revision_id };
        createdHere = true;
      }
      const form = new FormData();
      form.append("file", file);
      const res = await api.postForm(`/api/revisions/${made.current.revision_id}/imports`, form);
      setOut(res); setStage("done");
    } catch (e) {
      setError(e); setStage("choose");
      if (createdHere && made.current) {
        try { await api.del(`/api/estimates/${made.current.estimate_id}`); } catch { /* housekeeping only */ }
        made.current = null; id.current = newId();
      }
    }
  };

  return (
    <Sheet onClose={stage === "upload" ? () => {} : onClose} label="Import a Scope Definition Worksheet">
      <div style={{ display: "flex", alignItems: "flex-start", gap: 12 }}>
        <div><p className="eyebrow-z">Import SDW</p><h2>Bring in a Scope Definition Worksheet</h2></div>
        {stage !== "upload" && <button className="x" aria-label="Close" onClick={onClose}>×</button>}
      </div>
      {stage !== "done" && (<>
        <p style={{ margin: 0, color: "#4b6f71" }}>Each scope row becomes an estimate line. Rows that match a library item take its snapshot; where the worksheet's hours differ, the line arrives with an override and the worksheet as its reason. Rows with no match arrive as custom lines.</p>
        <input ref={fileRef} type="file" accept=".xlsx" style={{ display: "none" }} onChange={(e) => pick(e.target.files?.[0])} data-testid="import-file" />
        <button type="button" className="card" onClick={() => fileRef.current?.click()} disabled={stage === "upload"} style={{ alignItems: "flex-start" }}>
          <b>{file ? file.name : "Choose the worksheet (.xlsx)"}</b>
          <span>{file ? `${Math.max(1, Math.round(file.size / 1024))} KB · choose another` : "The file is sent through the Estimator connector."}</span>
        </button>
        <div className="zr-grid2">
          <label className="zr-field">Estimate name<input value={name} onChange={(e) => setName(e.target.value)} disabled={stage === "upload"} data-testid="import-name" /></label>
          <label className="zr-field">Client<input value={client} onChange={(e) => setClient(e.target.value)} disabled={stage === "upload"} placeholder="Optional" /></label>
        </div>
        {stage === "upload" && <div className="zr-progress wait" aria-label="Importing"><i /></div>}
        {error && <div className="zr-note err" role="alert">{error.message}</div>}
        <div style={{ display: "flex", gap: 10 }}>
          <button className="b pri" disabled={!file || !name.trim() || stage === "upload"} onClick={() => void upload()} data-testid="import-go">{stage === "upload" ? "Importing…" : "Import"}</button>
          <button className="b" disabled={stage === "upload"} onClick={onClose}>Cancel</button>
        </div>
      </>)}
      {stage === "done" && out && (<>
        <div className="zr-progress"><i /></div>
        <div className="zr-totals" style={{ marginTop: 0 }}>
          <div className="t"><span>Lines created</span><b>{out.lines_created}</b></div>
          <div className="t"><span>Matched in the library</span><b>{Number(out.lines_created) - Number(out.unmatched_count ?? 0)}</b></div>
          <div className="t"><span>Arrived as custom lines</span><b>{out.unmatched_count ?? 0}</b></div>
          {!!out.incomplete_count && <div className="t out"><span>Still to complete</span><b>{out.incomplete_count}</b></div>}
        </div>
        {!!(out.rows_skipped ?? []).length && <p style={{ margin: 0, fontSize: 14, color: "#4b6f71" }}>{out.rows_skipped.length} {out.rows_skipped.length === 1 ? "row was" : "rows were"} not scope and not imported (sheet row{out.rows_skipped.length === 1 ? "" : "s"} {out.rows_skipped.map((x: any) => x.sheet_row).join(", ")}).</p>}
        {!!(out.role_differences ?? []).length && <p style={{ margin: 0, fontSize: 14, color: "#4b6f71" }}>The library's role is used where the worksheet named another: {out.role_differences.map((x: any) => `line ${x.line_no} (${x.worksheet} in the worksheet, ${x.library} in the library)`).join("; ")}.</p>}
        {!!out.incomplete_count && <div className="zr-warn">Lines still to complete are listed first in Review lines, with what each needs.</div>}
        <div style={{ display: "flex", gap: 10 }}>
          <button className="b pri" onClick={() => onOpen(made.current!.estimate_id)} data-testid="import-open">Open the estimate →</button>
        </div>
      </>)}
    </Sheet>
  );
}
