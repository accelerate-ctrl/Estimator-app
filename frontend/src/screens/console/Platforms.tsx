import { useState } from "react";
import { api } from "../../api";
import { Breadcrumbs } from "../../App";
import { useLoad } from "../../components/common";
import { DataTable, Feedback, KeyValue, PageHeader, useAction, when } from "../../console/components";

/** Access → Platforms: the GTM platform registry and the GSIM aliases
 * (migration 0019, PLAN.md §32.4). Each offering's tech stack is a set of
 * canonical platforms; a GSIM Platform is registered against one with ONE
 * alias row, and that alone makes links valid for every offering whose stack
 * has it. The allowed (offering, GSIM platform) pairs are a view over registry
 * × alias — never a loaded table. A row is registered once and never deleted
 * or rewritten from a screen; the first Scope Item on a newly registered
 * Platform still goes to a person until a routing rule exists for it. */
export default function Platforms() {
  const [data, reload, loadError] = useLoad<any>(() => api.get("/api/admin/platforms"), []);
  const { run, error, notice, busy, setError, setNotice } = useAction(reload);
  const [form, setForm] = useState({ gsim_platform: "", platform_id: "", note: "" });
  const platforms: any[] = data?.platforms ?? [];
  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Platforms" }]} />
      <PageHeader eyebrow="ACCESS" title="Platforms"
                  lede="The canonical GTM platforms each offering is built on, and which GSIM Platform stands for which. One alias row registers a Platform for every offering whose stack has it; nothing here is deleted from a screen." />
      <Feedback error={error ?? loadError} notice={notice} onDismissError={() => setError(null)} onDismissNotice={() => setNotice(null)} />

      <div className="tiles">
        <div className="stat" data-testid="pl-tile-pairs"><div className="v">{data?.tech_stack_pairs ?? "…"}</div><div className="k">allowed offering × platform pairs (derived)</div></div>
        <div className="stat"><div className="v">{platforms.length || "…"}</div><div className="k">canonical platforms · {platforms.filter((p) => !p.in_gsim).length} not yet in the GSIM</div></div>
        <div className="stat" data-testid="pl-tile-unregistered"><div className="v">{data?.unregistered_gsim_platforms?.length ?? "…"}</div><div className="k">GSIM Platforms not registered</div></div>
      </div>

      {data?.unregistered_gsim_platforms?.length > 0 && (
        <div className="card" data-testid="pl-unregistered">
          <div className="eyebrow quiet">GSIM PLATFORMS NOT REGISTERED · EVERY ITEM ON THEM GOES TO A PERSON</div>
          <ul className="small">{data.unregistered_gsim_platforms.map((u: any) => <li key={u.platform_name}><b>{u.platform_name}</b> <span className="muted">· {u.published_items} published item(s)</span></li>)}</ul>
        </div>
      )}

      <div className="card" data-testid="pl-register">
        <div className="eyebrow quiet">REGISTER A GSIM PLATFORM · ONE ROW, RECORDED UNDER YOUR NAME</div>
        <div className="inline-fields">
          <input placeholder="GSIM Platform (as the master names it)" value={form.gsim_platform} onChange={(e) => setForm({ ...form, gsim_platform: e.target.value })} data-testid="pl-gsim" />
          <select value={form.platform_id} onChange={(e) => setForm({ ...form, platform_id: e.target.value })} data-testid="pl-platform">
            <option value="">Canonical platform…</option>
            {platforms.map((p) => <option key={p.platform_id} value={p.platform_id}>{p.platform_id} · {p.platform_name}</option>)}
          </select>
          <input className="grow" placeholder="Note (optional)" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
          <button className="primary compact" disabled={busy || !form.gsim_platform.trim() || !form.platform_id} data-testid="pl-register-save"
                  onClick={() => run(() => api.post("/api/admin/platforms/aliases", { gsim_platform: form.gsim_platform.trim(), platform_id: form.platform_id, note: form.note.trim() || null }),
                                     (out: any) => `${out.gsim_platform} registered against ${out.platform_id}: links now valid for ${out.offerings_now_valid.join(", ") || "no offering yet"}. ${out.note}`)
                    .then(() => setForm({ gsim_platform: "", platform_id: "", note: "" }))}>
            Register
          </button>
        </div>
      </div>

      <div className="eyebrow quiet section">EACH OFFERING'S TECH STACK</div>
      <DataTable testid="pl-stacks" dense rows={data?.offering_stacks ?? []} rowKey={(r: any) => r.gtm_offering_id} empty="No offerings."
                 columns={[
                   { key: "offering", label: "Offering", render: (r: any) => <><b>{r.offering_name}</b> <span className="small muted">{r.gtm_offering_id}</span></> },
                   { key: "platforms", label: "Canonical platforms", render: (r: any) => <span className="small">{(r.platforms ?? []).join(", ")}</span> },
                   { key: "gsim", label: "GSIM Platforms whose items may link here", render: (r: any) => <span className="small" data-testid={`pl-stack-${r.gtm_offering_id}`}>{(r.gsim_platforms ?? []).join(", ") || <span className="muted">none registered</span>}</span> },
                 ]} />

      <div className="eyebrow quiet section">THE REGISTRY</div>
      <DataTable testid="pl-registry" dense rows={platforms} rowKey={(r: any) => r.platform_id} empty="No platforms."
                 columns={[
                   { key: "id", label: "Platform", render: (r: any) => <><b>{r.platform_id}</b> {r.platform_name}</> },
                   { key: "in_gsim", label: "In the GSIM", render: (r: any) => r.in_gsim ? "yes" : <span className="muted">not yet</span> },
                   { key: "aliases", label: "GSIM Platform(s)", render: (r: any) => <span className="small">{(r.gsim_platforms ?? []).join(", ") || <span className="muted">—</span>}</span> },
                   { key: "offerings", label: "In the stack of", render: (r: any) => <span className="small muted">{(r.offering_ids ?? []).join(", ")}</span> },
                 ]} />

      <div className="eyebrow quiet section">ALIAS ROWS · WHO REGISTERED WHAT</div>
      <DataTable testid="pl-aliases" dense rows={data?.aliases ?? []} rowKey={(r: any) => `${r.gsim_platform}:${r.platform_id}`} empty="No aliases."
                 columns={[
                   { key: "gsim", label: "GSIM Platform", render: (r: any) => <b>{r.gsim_platform}</b> },
                   { key: "platform", label: "Canonical platform", render: (r: any) => <>{r.platform_id} <span className="small muted">{r.platform_name}</span></> },
                   { key: "by", label: "Registered", render: (r: any) => <span className="small muted">{r.registered_by} · {when(r.registered_at)} · {r.source_version}</span> },
                 ]} />
      <KeyValue rows={[["Practice labels", `${(data?.practice_labels ?? []).join(" and ")} are GSIM practice labels, not technologies: their items may link to any offering.`]]} />
    </div>
  );
}
