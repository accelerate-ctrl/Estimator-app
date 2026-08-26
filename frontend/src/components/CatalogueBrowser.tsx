import { useState } from "react";
import { api } from "../api";
import { Badge, useLoad } from "./common";
import TracePanel from "./TracePanel";

/** The Scope Catalogue (UI brief §5.3): rail column, results grid, trace
 * panel. Four rails — Platform (with Group), Capability (L1 then L2),
 * Offering, and Sales Play (reserved). Counts are the database's distinct
 * identifiers; the interface computes nothing. */
type Rail = "platform" | "capability" | "offering" | "salesplay";

export default function CatalogueBrowser({ onAdd }: { onAdd?: (item: any, qty: number) => void }) {
  const [rail, setRail] = useState<Rail>("platform");
  const [platform, setPlatform] = useState<string | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [l1, setL1] = useState<string | null>(null);
  const [l2, setL2] = useState<string | null>(null);
  const [offering, setOffering] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  const [qty, setQty] = useState<Record<string, number>>({});

  const params = new URLSearchParams();
  if (rail === "platform" && platform) params.set("platform", platform);
  if (rail === "platform" && group) params.set("group", group);
  if (rail === "capability" && l2) params.set("l2", l2);
  else if (rail === "capability" && l1) params.set("l1", l1);
  if (rail === "offering" && offering) params.set("offering", offering);
  if (q) params.set("q", q);
  params.set("limit", "200");
  const [result] = useLoad<any>(
    () => (rail === "salesplay" ? Promise.resolve(null) : api.get(`/api/scope-items?${params.toString()}`)),
    [rail, platform, group, l1, l2, offering, q],
  );

  const railNote =
    rail === "platform"
      ? "Platform is the catalogue L3 level; a Group is its L4 feature area."
      : rail === "capability"
        ? "Capability filters through L1 and L2; each item's L3 platform is its justification."
        : rail === "offering"
          ? "An offering reaches every item whose sub-capabilities the catalogue maps to it."
          : "Sales Play is reserved and not developed in version 1.";

  return (
    <div>
      {/* the prototype's build layout: the facets and the rail on the left,
          the search and the item cards on the right */}
      <div className="catalogue-panes">
        <div className="rail">
          <div className="eyebrow quiet" style={{ marginBottom: "9px" }}>FIND SCOPE BY</div>
          <div className="segmented" role="tablist">
            {(["platform", "capability", "offering", "salesplay"] as Rail[]).map((r) => (
              <button
                key={r}
                className={rail === r ? "active" : ""}
                disabled={r === "salesplay"}
                onClick={() => setRail(r)}
                data-testid={`rail-${r}`}
              >
                {r === "salesplay" ? "Sales Play" : r[0].toUpperCase() + r.slice(1)}
              </button>
            ))}
          </div>
          {rail === "platform" && (
            <PlatformRail platform={platform} group={group} onPick={(p, g) => (setPlatform(p), setGroup(g))} />
          )}
          {rail === "capability" && <CapabilityRail l1={l1} l2={l2} onPick={(a, b) => (setL1(a), setL2(b))} />}
          {rail === "offering" && <OfferingRail offering={offering} onPick={setOffering} />}
          {rail === "salesplay" && (
            <div className="card" data-testid="salesplay-reserved">
              <Badge status="RESERVED" />
              <p className="muted small">Sales Play definitions arrive in a later version; nothing is invented here.</p>
            </div>
          )}
          <div className="small muted" style={{ marginTop: "14px", fontSize: "10.5px", lineHeight: 1.65 }}>{railNote}</div>
        </div>
        <div className="results-grid">
          <div style={{ display: "flex", gap: "8px", marginBottom: "12px" }}>
            <input
              placeholder="Search template name, description, guidance, questions"
              style={{ flex: 1, minWidth: 0, padding: "11px 14px", fontSize: "14px" }}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              data-testid="catalogue-search"
            />
            {q && (
              <button className="secondary" onClick={() => setQ("")}>Clear</button>
            )}
          </div>
          {rail !== "salesplay" && (
            <>
              <div style={{ marginBottom: "0.5rem" }}>
                <b data-testid="distinct-count">{result?.total ?? "…"}</b>{" "}
                <span className="muted">distinct Scope Items</span>
              </div>
              {result?.items.map((item: any) => (
                <div className="card" key={item.si_id} data-testid={`card-${item.si_id}`}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem" }}>
                    <div>
                      <b>{item.si_id}</b> — {item.template_name}
                      <div className="small muted">
                        {item.platform_name} / {item.group_name} · {item.role_name}
                      </div>
                    </div>
                    <Badge status={item.linkage_status} />
                  </div>
                  <div className="inline-fields small">
                    <span>Low {item.level_1_hours}h</span>
                    <span>Moderate {item.level_2_hours}h</span>
                    <span>High {item.level_3_hours}h</span>
                    <span className="muted">
                      {item.estimating_factor ?? <span className="blank-marker">factor blank</span>}
                    </span>
                  </div>
                  <div className="inline-fields small">
                    <span className="muted">
                      {(item.sub_cap_ids?.length ?? 0)} sub-capabilities ·{" "}
                      {item.offering_ids?.length
                        ? item.offering_ids.slice(0, 3).join(", ") +
                          (item.offering_ids.length > 3 ? ` +${item.offering_ids.length - 3} more` : "")
                        : "no offerings"}
                    </span>
                  </div>
                  <div className="inline-fields">
                    <button className="secondary" onClick={() => setOpenTrace(item.si_id)} data-testid={`open-${item.si_id}`}>
                      Trace
                    </button>
                    {onAdd && (
                      <>
                        <input
                          type="number"
                          min={1}
                          style={{ width: "70px" }}
                          value={qty[item.si_id] ?? 1}
                          onChange={(e) => setQty({ ...qty, [item.si_id]: Number(e.target.value) })}
                          aria-label={`Quantity for ${item.si_id}`}
                        />
                        <button className="primary" onClick={() => onAdd(item, qty[item.si_id] ?? 1)} data-testid={`add-${item.si_id}`}>
                          Add
                        </button>
                      </>
                    )}
                  </div>
                </div>
              ))}
            </>
          )}
        </div>
        {openTrace && <TracePanel siId={openTrace} onClose={() => setOpenTrace(null)} />}
      </div>
    </div>
  );
}

function PlatformRail({ platform, group, onPick }: { platform: string | null; group: string | null; onPick: (p: string | null, g: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  return (
    <div>
      <div className={`node ${!platform ? "active" : ""}`} onClick={() => onPick(null, null)}>
        <span>All platforms</span>
      </div>
      {data?.platforms.map((p: any) => (
        <div key={p.platform_name}>
          <div
            className={`node ${platform === p.platform_name && !group ? "active" : ""}`}
            onClick={() => onPick(p.platform_name, null)}
            data-testid={`platform-${p.platform_name}`}
          >
            <span>{p.platform_name}</span>
            <span className="count">{p.item_count}</span>
          </div>
          {platform === p.platform_name &&
            p.groups.map((g: any) => (
              <div
                key={g.group_name}
                className={`node ${group === g.group_name ? "active" : ""}`}
                style={{ paddingLeft: "1.2rem" }}
                onClick={() => onPick(p.platform_name, g.group_name)}
                data-testid={`group-${g.group_name}`}
              >
                <span>{g.group_name}</span>
                <span className="count">{g.item_count}</span>
              </div>
            ))}
        </div>
      ))}
    </div>
  );
}

function CapabilityRail({ l1, l2, onPick }: { l1: string | null; l2: string | null; onPick: (l1: string | null, l2: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/capabilities/l1"), []);
  const [l2s] = useLoad<any>(() => (l1 ? api.get(`/api/capabilities/l1/${l1}/l2`) : Promise.resolve(null)), [l1]);
  return (
    <div style={{ maxHeight: "70vh", overflowY: "auto" }}>
      {data?.l1
        .filter((r: any) => r.item_count > 0)
        .map((r: any) => (
          <div key={r.l1_key}>
            <div
              className={`node ${l1 === r.l1_key && !l2 ? "active" : ""}`}
              onClick={() => onPick(r.l1_key, null)}
              data-testid={`l1-${r.l1_key}`}
            >
              <span>
                {r.l1_key} {r.l1_name}
              </span>
              <span className="count">{r.item_count}</span>
            </div>
            {l1 === r.l1_key &&
              l2s?.l2
                .filter((s: any) => s.item_count > 0)
                .map((s: any) => (
                  <div
                    key={s.sub_cap_id}
                    className={`node ${l2 === s.sub_cap_id ? "active" : ""}`}
                    style={{ paddingLeft: "1.2rem" }}
                    onClick={() => onPick(r.l1_key, s.sub_cap_id)}
                    data-testid={`l2-${s.sub_cap_id}`}
                  >
                    <span>
                      {s.sub_cap_id} {s.sub_cap_name}
                    </span>
                    <span className="count">{s.item_count}</span>
                  </div>
                ))}
          </div>
        ))}
      {data && data.l1.every((r: any) => r.item_count === 0) && (
        <div className="muted small">No bridges approved yet — the Capability rail fills as reviews approve them.</div>
      )}
    </div>
  );
}

function OfferingRail({ offering, onPick }: { offering: string | null; onPick: (o: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/offerings"), []);
  return (
    <div>
      {data?.offerings.map((o: any) => (
        <div
          key={o.offering_id}
          className={`node ${offering === o.offering_id ? "active" : ""}`}
          onClick={() => onPick(o.offering_id)}
          data-testid={`offering-${o.offering_id}`}
        >
          <span>{o.offering_name}</span>
          <span className="count">{o.item_count}</span>
        </div>
      ))}
    </div>
  );
}
