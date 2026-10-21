import { useEffect, useRef, useState } from "react";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { Feedback, PageHeader, useAction, when } from "../../console/components";
import { PublishBox, money, slug } from "./estimating";

/** Admin › Estimating › Rate card (TRD-V2-ADM-005): the active card's roles with bill and cost
 * rates and a marker on the roles the rules use; a draft from an uploaded PSA export or from a
 * copy of the active card with edits; the diff, the impact, the publication. The rates of a
 * published card are never changed (0025 trigger). */
export default function EstimatingRateCard() {
  const [data, reload, loadError] = useLoad<any>(() => api.get("/api/admin/estimating/rate-cards"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [edits, setEdits] = useState<any[] | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const active = data?.active;
  const draft = data?.draft;
  const used: Record<string, string> = data?.used_roles ?? {};

  useEffect(() => {
    if (draft) setEdits((prev) => prev ?? draft.rates.map((r: any) => ({ ...r })));
    else setEdits(null);
  }, [draft?.rate_card_version]);

  const upload = (file: File) => {
    const form = new FormData();
    form.append("file", file);
    run(() => api.postForm("/api/admin/estimating/rate-cards/draft/upload", form),
        (out: any) => `Draft ${out.draft.rate_card_version} loaded from ${file.name}: ${out.draft.rates.length} roles.`)
      .finally(() => { if (fileRef.current) fileRef.current.value = ""; });
  };
  const startDraft = () => run(() => api.post("/api/admin/estimating/rate-cards/draft"), "Draft created as a copy of the active card.");
  const save = () => run(() => api.put("/api/admin/estimating/rate-cards/draft", { rates: edits }), "Draft saved.").then((out: any) => { if (out) setEdits(out.draft.rates.map((r: any) => ({ ...r }))); });
  const discard = () => run(() => api.del("/api/admin/estimating/rate-cards/draft"), "Draft discarded; the active card stands.").then(() => setEdits(null));
  const diff = draft?.diff;
  const changedRoles = new Set<string>((diff?.changed ?? []).map((c: any) => c.staffing_role));
  const failures: any[] = draft?.failures ?? [];

  return (
    <div data-testid="est-ratecard">
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Estimating · Rate card" }]} />
      <PageHeader eyebrow="ESTIMATING" title="Rate card"
                  lede="The Professional Services rate card every price and cost comes from. Upload a new export or edit a copy as a draft; the diff, the impact and the publication follow, and a published card is never changed."
                  actions={active && !draft ? (
                    <div className="inline-fields">
                      <label className="secondary compact" style={{ cursor: "pointer" }}>Upload new export
                        <input ref={fileRef} type="file" accept=".xlsx" style={{ display: "none" }} data-testid="est-ratecard-upload" disabled={busy}
                               onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
                      </label>
                      <button className="primary compact" disabled={busy} onClick={startDraft} data-testid="est-ratecard-edit">Edit as draft</button>
                    </div>) : null} />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      {active && (
        <div className="tiles">
          <div className="stat" data-testid="est-card-version"><div className="v">{active.rate_card_version}</div><div className="k">active card · effective {active.effective_from} · {active.rates.length} roles</div></div>
          <div className="stat" data-testid="est-card-draft-state"><div className="v">{draft ? draft.rate_card_version : "none"}</div><div className="k">{draft ? `draft · ${draft.rates.length} roles · ${(diff.changed?.length ?? 0) + (diff.added?.length ?? 0) + (diff.removed?.length ?? 0)} difference(s)` : "no draft open"}</div></div>
          <div className="stat" data-testid="est-older"><div className="v">{data.estimates_on_older_rules}</div><div className="k">estimates on older rules</div></div>
        </div>
      )}
      {active && <p className="small muted">{active.description}</p>}

      {draft && (
        <div className="card" data-testid="est-card-draft-bar">
          <div className="row">
            <div><b>Draft {draft.rate_card_version}</b> <span className="small muted">{draft.description}</span></div>
            <div className="inline-fields">
              <button className="primary compact" disabled={busy} onClick={save} data-testid="est-ratecard-save">Save draft</button>
              <button className="secondary compact" disabled={busy} onClick={discard} data-testid="est-ratecard-discard">Discard draft</button>
            </div>
          </div>
          <div className="small" data-testid="est-ratecard-diff">
            {(diff.changed ?? []).map((c: any) => <div key={c.staffing_role} data-testid={`est-diff-${slug(c.staffing_role)}`}><b>{c.staffing_role}</b>: bill {money(c.before.bill)} → <b>{money(c.after.bill)}</b>, cost {money(c.before.cost)} → <b>{money(c.after.cost)}</b></div>)}
            {(diff.added ?? []).map((c: any) => <div key={c.staffing_role}>added <b>{c.staffing_role}</b> ({money(c.bill)} / {money(c.cost)})</div>)}
            {(diff.removed ?? []).map((c: any) => <div key={c.staffing_role}>removed <b>{c.staffing_role}</b></div>)}
            {!(diff.changed?.length || diff.added?.length || diff.removed?.length) && <span className="muted">No rate differs from the active card yet.</span>}
          </div>
          {failures.length > 0 && <ul className="small error-list" data-testid="est-card-failures">{failures.map((f: any) => <li key={f.staffing_role}>{f.text}</li>)}</ul>}
        </div>
      )}

      <div className="eyebrow quiet section">{draft ? "THE DRAFT'S RATES" : "THE ACTIVE CARD'S RATES"} · USD PER HOUR · ★ USED BY THE RULES</div>
      <table className="grid params" data-testid="est-rates">
        <thead><tr><th>Role</th><th style={{ width: 160 }}>Bill rate</th><th style={{ width: 160 }}>Cost rate</th>{draft && <th style={{ width: 200 }}>Active</th>}</tr></thead>
        <tbody>
          {(edits ?? active?.rates ?? []).map((r: any, n: number) => {
            const activeRate = active?.rates?.find((a: any) => a.staffing_role === r.staffing_role);
            return (
              <tr key={r.staffing_role} className={changedRoles.has(r.staffing_role) ? "changed" : ""} data-testid={`est-rate-${r.staffing_role}`}>
                <td>{used[r.staffing_role] ? <span title={used[r.staffing_role]}>★ </span> : null}<b>{r.staffing_role}</b>{used[r.staffing_role] && <span className="small muted"> · {used[r.staffing_role]}</span>}</td>
                <td>{edits ? <input className={`param ${changedRoles.has(r.staffing_role) ? "changed" : ""}`} type="number" step="0.01" value={r.bill_rate} data-testid={`est-bill-${slug(r.staffing_role)}`}
                                   onChange={(e) => setEdits(edits.map((x, i) => i === n ? { ...x, bill_rate: e.target.value } : x))} />
                           : <span data-testid={`est-bill-${slug(r.staffing_role)}`}>{money(r.bill_rate)}</span>}</td>
                <td>{edits ? <input className={`param ${changedRoles.has(r.staffing_role) ? "changed" : ""}`} type="number" step="0.01" value={r.cost_rate} data-testid={`est-cost-${slug(r.staffing_role)}`}
                                   onChange={(e) => setEdits(edits.map((x, i) => i === n ? { ...x, cost_rate: e.target.value } : x))} />
                           : <span data-testid={`est-cost-${slug(r.staffing_role)}`}>{money(r.cost_rate)}</span>}</td>
                {draft && <td className="small muted">{activeRate ? `${money(activeRate.bill_rate)} / ${money(activeRate.cost_rate)}` : "not on the active card"}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>

      {draft && <PublishBox kind="rate card" base="/api/admin/estimating/rate-cards/draft" busy={busy} run={run} disabled={failures.length > 0}
                            onPublished={() => setEdits(null)} />}
      {data?.history?.length > 0 && <p className="small muted">Published cards: {data.history.map((h: any) => `${h.rate_card_version} (${h.effective_from}${h.effective_to ? ` → ${h.effective_to}` : ""})`).join(", ")}. The History area has each one's diff. Last publication {when(data.history[0].published_at)}.</p>}
    </div>
  );
}
