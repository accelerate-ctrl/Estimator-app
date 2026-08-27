import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, useLoad } from "../components/common";

/** Capability Mapping Review (UI brief §5.8): three tabs — Platform bridges,
 * Group bridges, Item feature links. Rows that cannot be approved because the
 * prerequisite is not approved are shown locked with the reason; a refused
 * decision surfaces the database rule in its own words. */
export default function CapabilityReview() {
  const [tab, setTab] = useState<"platform" | "group" | "item">("platform");
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      await fn();
      if (message) setNotice(message);
      setReloadKey((k) => k + 1);
    } catch (e) {
      setError(e);
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Administration", to: "/admin" }, { label: "Capability Mapping Review" }]} />
      <h1>Capability Mapping Review</h1>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <div className="tabs">
        <button className={tab === "platform" ? "active" : ""} onClick={() => setTab("platform")} data-testid="tab-platform">
          Platform bridges
        </button>
        <button className={tab === "group" ? "active" : ""} onClick={() => setTab("group")} data-testid="tab-group">
          Group bridges
        </button>
        <button className={tab === "item" ? "active" : ""} onClick={() => setTab("item")} data-testid="tab-item">
          Item feature links
        </button>
      </div>
      {tab === "platform" && <PlatformTab act={act} reloadKey={reloadKey} />}
      {tab === "group" && <GroupTab act={act} reloadKey={reloadKey} />}
      {tab === "item" && <ItemTab act={act} reloadKey={reloadKey} />}
    </div>
  );
}

function DecisionButtons({ onDecide, id }: { onDecide: (d: "APPROVE" | "REJECT") => void; id: string }) {
  return (
    <>
      <button className="primary" data-testid={`approve-${id}`} onClick={() => onDecide("APPROVE")}>
        Approve
      </button>{" "}
      <button className="danger-outline" onClick={() => onDecide("REJECT")}>
        Reject
      </button>
    </>
  );
}

function PlatformTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState("");
  const [data] = useLoad<any>(
    () => api.get(`/api/mapping/platform-links${platform ? `?platform=${encodeURIComponent(platform)}` : ""}`),
    [platform, reloadKey],
  );
  return (
    <div>
      <input placeholder="Filter by platform" value={platform} onChange={(e) => setPlatform(e.target.value)} data-testid="platform-filter" />
      <table className="grid">
        <thead><tr><th>Platform</th><th>L3</th><th>Origin</th><th>Status</th><th>Rationale</th><th></th></tr></thead>
        <tbody>
          {data?.links.map((l: any) => (
            <tr key={`${l.platform_name}|${l.l3_id}`} data-testid={`plink-${l.platform_name}-${l.l3_id}`}>
              <td>{l.platform_name}</td>
              <td>{l.l3_id} — {l.l3_platform_name}</td>
              <td className="small">{l.origin}</td>
              <td><Badge status={l.mapping_status} /></td>
              <td className="small muted">{l.rationale}</td>
              <td>
                {["PROPOSED", "IN_REVIEW", "STALE"].includes(l.mapping_status) && (
                  <DecisionButtons id={`${l.platform_name}-${l.l3_id}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/platform-links/${encodeURIComponent(l.platform_name)}/${encodeURIComponent(l.l3_id)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function GroupTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState(""); // every platform, not one
  const [group, setGroup] = useState("");
  const params = new URLSearchParams();
  if (platform) params.set("platform", platform);
  if (group) params.set("group", group);
  const [data] = useLoad<any>(() => api.get(`/api/mapping/group-links?${params.toString()}`), [platform, group, reloadKey]);
  return (
    <div>
      <div className="inline-fields">
        <input placeholder="Platform" value={platform} onChange={(e) => setPlatform(e.target.value)} data-testid="group-platform-filter" />
        <input placeholder="Group" value={group} onChange={(e) => setGroup(e.target.value)} data-testid="group-group-filter" />
      </div>
      <table className="grid">
        <thead><tr><th>Group</th><th>Candidate L4 row</th><th>Implies</th><th>Witness evidence</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {data?.links.map((l: any) => (
            <tr key={`${l.platform_name}|${l.group_name}|${l.l4_key}`}>
              <td>{l.platform_name} / {l.group_name}</td>
              <td className="small">{l.feature_name}</td>
              <td className="small">
                {l.l1_key} {l.l1_name} → {l.sub_cap_id} {l.sub_cap_name}
                <div className="muted">L3 {l.l3_id}</div>
              </td>
              <td className="small muted">{l.evidence}</td>
              <td>
                <Badge status={l.mapping_status} />
                {!l.approvable && ["PROPOSED", "IN_REVIEW", "STALE"].includes(l.mapping_status) && (
                  <div className="warn small" data-testid={`locked-${l.l4_key}`}>
                    locked: the Platform bridge for {l.l3_id} is {l.platform_bridge_status ?? "absent"}
                  </div>
                )}
              </td>
              <td>
                {["PROPOSED", "IN_REVIEW", "STALE"].includes(l.mapping_status) && (
                  <DecisionButtons id={`group-${l.l4_key}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/group-links/${encodeURIComponent(l.platform_name)}/${encodeURIComponent(l.group_name)}/${encodeURIComponent(l.l4_key)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function ItemTab({ act, reloadKey }: any) {
  const [siId, setSiId] = useState("");
  const [data] = useLoad<any>(
    () => api.get(`/api/mapping/item-links${siId ? `?si_id=${encodeURIComponent(siId)}` : "?status=PROPOSED"}`),
    [siId, reloadKey],
  );
  return (
    <div>
      <input placeholder="Filter by SI_ID (e.g. SI-DC-037)" value={siId} onChange={(e) => setSiId(e.target.value)} data-testid="item-filter" />
      <p className="small muted">An item's own rows narrow it to a subset of its Group's bridge; they never widen it.</p>
      <table className="grid">
        <thead><tr><th>Item</th><th>L4 feature</th><th>L2 / L3</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {data?.links.slice(0, 200).map((l: any) => (
            <tr key={`${l.si_id}|${l.l4_key}`}>
              <td>{l.si_id}</td>
              <td className="small">{l.feature_name}</td>
              <td className="small">{l.sub_cap_id} · {l.l3_id}</td>
              <td>
                <Badge status={l.mapping_status} />
                {!l.approvable && ["PROPOSED", "IN_REVIEW", "STALE"].includes(l.mapping_status) && (
                  <div className="warn small">locked: the Group bridge row is {l.group_bridge_status ?? "absent"}</div>
                )}
              </td>
              <td>
                {["PROPOSED", "IN_REVIEW", "STALE"].includes(l.mapping_status) && (
                  <DecisionButtons id={`item-${l.si_id}-${l.l4_key}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/item-links/${encodeURIComponent(l.si_id)}/${encodeURIComponent(l.l4_key)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
