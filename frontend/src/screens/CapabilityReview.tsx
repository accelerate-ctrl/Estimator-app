import { useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, Origin, useLoad } from "../components/common";

/** Capability Mapping Review (UI brief §5.8): three tabs — Platform bridges,
 * Group bridges, Item feature links. Rows that cannot be approved because the
 * prerequisite is not approved are shown locked with the reason; a refused
 * decision surfaces the database rule in its own words. */
export default function CapabilityReview() {
  const [tab, setTab] = useState<"group-review" | "platform" | "group" | "item">("group-review");
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  /** Returns true only when the action actually succeeded, so a caller can tell
   * the difference — a refused decision must leave the panel open with what was
   * typed in it, not close as though it had worked. */
  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      await fn();
      if (message) setNotice(message);
      setReloadKey((k) => k + 1);
      return true;
    } catch (e) {
      setError(e);
      return false;
    }
  };

  return (
    <div>
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Capability Mapping Review" }]} />
      <h1>Capability Mapping Review</h1>
      <ErrorNotice error={error} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />
      <div className="tabs">
        <button className={tab === "group-review" ? "active" : ""} onClick={() => setTab("group-review")} data-testid="tab-group-review">
          By Group
        </button>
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
      {tab === "group-review" && <GroupReviewTab act={act} reloadKey={reloadKey} />}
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
      {/* The bridge is a proposal until a person says otherwise, and "where did
          this come from" and "has anyone checked it" are two different
          questions. The screen answers both, side by side, rather than leaving
          the origin to carry a meaning it does not have. */}
      {data && (
        <p className="small muted" data-testid="platform-review-progress">
          {data.links.filter((l: any) => l.mapping_status === "APPROVED").length} of {data.links.length} reviewed
          and approved. An unapproved row feeds no filter and no estimate — the database refuses it.
        </p>
      )}
      <table className="grid">
        <thead><tr><th>Platform</th><th>L3</th><th>Origin</th><th>Status</th><th>Reviewed</th><th>Rationale</th><th></th></tr></thead>
        <tbody>
          {data?.links.map((l: any) => (
            <tr key={`${l.platform_name}|${l.l3_id}`} data-testid={`plink-${l.platform_name}-${l.l3_id}`}>
              <td>{l.platform_name}</td>
              <td>{l.l3_id} — {l.l3_platform_name}</td>
              <td className="small"><Origin value={l.origin} /></td>
              <td><Badge status={l.mapping_status} /></td>
              <td className="small muted">
                {l.reviewed_by
                  ? <>{l.reviewed_by}<div>{new Date(l.reviewed_at).toLocaleDateString()}</div></>
                  : <span className="warn">not yet reviewed</span>}
              </td>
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

/** Stage D — reviewing the linkage a Group at a time.
 *
 * The bulk approval put 889 rows onto the rails in one act; it could not look at
 * any of them. This is the looking: one Group, its Platform's L3 bridges as the
 * justification, its L4 rows as the evidence with the catalogue's own words
 * beside each, and each item's narrowing onto a subset of them. A reviewer
 * confirms it or corrects it and says what they corrected — and the worklist
 * shrinks by one, which is how "every Group has been looked at once" becomes a
 * number rather than a hope.
 */
function GroupReviewTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState("");
  const [filter, setFilter] = useState<"all" | "awaiting" | "reviewed">("awaiting");
  const [open, setOpen] = useState<{ platform: string; group: string } | null>(null);
  const [localKey, setLocalKey] = useState(0);
  const bump = () => setLocalKey((k) => k + 1);
  const [data] = useLoad<any>(
    () => api.get(`/api/mapping/groups${platform ? `?platform=${encodeURIComponent(platform)}` : ""}`),
    [platform, reloadKey, localKey],
  );
  // the progress figure follows the filter, so it has to say when it is filtered
  const scope = platform.trim() ? ` under ${platform.trim()}` : "";
  const groups = (data?.groups ?? []).filter((g: any) =>
    filter === "all" ? true : filter === "awaiting" ? !g.reviewed_at : !!g.reviewed_at,
  );

  return (
    <div className="groupreview">
      <div className="progress" data-testid="group-review-progress">
        <div className="bar">
          <span style={{ width: data ? `${((data.total - data.awaiting_review) / Math.max(1, data.total)) * 100}%` : "0%" }} />
        </div>
        <div className="label">
          {data
            ? <><b>{data.total - data.awaiting_review}</b> of <b>{data.total}</b> Groups{scope} reviewed for this catalogue release
              {data.awaiting_review === 0 && <span className="done"> · every Group{scope} has been looked at</span>}</>
            : "…"}
        </div>
      </div>
      <p className="small muted">
        The bulk approval put every seeded row onto a rail in one act. It could not look at any of them — this is
        where a person does, one Group at a time, with the catalogue's own evidence beside each row.
      </p>

      <div className="inline-fields">
        <input placeholder="Filter by platform" value={platform} onChange={(e) => setPlatform(e.target.value)}
               data-testid="gr-platform-filter" />
        <div className="segmented">
          {(["awaiting", "reviewed", "all"] as const).map((f) => (
            <button key={f} className={filter === f ? "active" : ""} onClick={() => setFilter(f)}
                    data-testid={`gr-filter-${f}`}>
              {f === "awaiting" ? "Awaiting review" : f === "reviewed" ? "Reviewed" : "All"}
            </button>
          ))}
        </div>
      </div>

      {groups.length === 0 && (
        <div className="empty" data-testid="gr-empty">
          {filter === "awaiting" ? "Nothing awaiting review here." : "No Groups match this filter."}
        </div>
      )}

      <table className="grid">
        <thead>
          <tr><th>Group</th><th>Items</th><th>Approved L4 rows</th><th>Sub-capabilities</th>
              <th>Narrowed items</th><th>Reviewed</th><th></th></tr>
        </thead>
        <tbody>
          {groups.map((g: any) => {
            const isOpen = open?.platform === g.platform_name && open?.group === g.group_name;
            return (
              <>
                <tr key={`${g.platform_name}|${g.group_name}`} data-testid={`gr-row-${g.group_name}`}>
                  <td>
                    <b>{g.group_name}</b>
                    <div className="muted small">{g.platform_name}</div>
                  </td>
                  <td>{g.items}</td>
                  <td>
                    {g.approved_l4_rows}
                    {g.approved_l4_rows === 0 && <div className="warn small">no approved bridge</div>}
                  </td>
                  <td>{g.sub_capabilities}</td>
                  <td>{g.narrowed_items}</td>
                  <td className="small">
                    {g.reviewed_at
                      ? <><Badge status={g.verdict} /><div className="muted">{g.reviewed_by}</div></>
                      : <span className="muted">not yet</span>}
                  </td>
                  <td>
                    <button className="secondary" data-testid={`gr-open-${g.group_name}`}
                            onClick={() => setOpen(isOpen ? null : { platform: g.platform_name, group: g.group_name })}>
                      {isOpen ? "Close" : "Review"}
                    </button>
                  </td>
                </tr>
                {isOpen && (
                  <tr key={`${g.platform_name}|${g.group_name}|detail`}>
                    <td colSpan={7} className="detailcell">
                      <GroupDetail platform={g.platform_name} group={g.group_name} act={act}
                                   onReviewed={() => { setOpen(null); bump(); }} />
                    </td>
                  </tr>
                )}
              </>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function GroupDetail({ platform, group, act, onReviewed }: any) {
  const [d] = useLoad<any>(
    () => api.get(`/api/mapping/groups/${encodeURIComponent(platform)}/${encodeURIComponent(group)}`),
    [platform, group],
  );
  const [note, setNote] = useState("");
  if (!d) return <div className="small muted">Loading the evidence…</div>;

  const record = (verdict: "CONFIRMED" | "CORRECTED") =>
    act(() => api.post(`/api/mapping/groups/${encodeURIComponent(platform)}/${encodeURIComponent(group)}/review`,
                       { verdict, note: note.trim() || null }))
      .then((ok: boolean) => ok && onReviewed());

  return (
    <div className="gr-detail" data-testid="gr-detail">
      <div className="eyebrow quiet">JUSTIFICATION · THE PLATFORM'S CATALOGUE L3s</div>
      <div className="l3strip">
        {d.platform_links.map((p: any) => (
          <span key={p.l3_id} className={p.mapping_status === "APPROVED" ? "l3 on" : "l3"}>
            {p.l3_id} <i>{p.vendor}</i> <Badge status={p.mapping_status} />
          </span>
        ))}
        {d.platform_links.length === 0 && (
          <span className="small warn">This Platform has no catalogue L3 at all — its items are service activity.</span>
        )}
      </div>

      <div className="eyebrow quiet">EVIDENCE · THE GROUP'S L4 FEATURES, AND WHAT EACH IMPLIES</div>
      {d.l4_rows.length === 0 && (
        <div className="warn small" data-testid="gr-no-bridge">
          No L4 row is bridged to this Group, so its items carry no capability. That is a finding, not a blank:
          confirm it if the Group really is unmapped, or add the rows in the Group bridges tab first.
        </div>
      )}
      <table className="grid tight">
        <tbody>
          {d.l4_rows.map((r: any) => (
            <tr key={r.l4_key}>
              <td>
                <div>{r.feature_name}</div>
                <div className="muted small">
                  {r.customization_level && <>{r.customization_level} · </>}
                  {r.reference_url && <a href={r.reference_url} target="_blank" rel="noreferrer">catalogue reference</a>}
                </div>
              </td>
              <td className="small">
                <b>{r.sub_cap_id}</b> {r.sub_cap_name}
                <div className="muted">{r.l1_key} {r.l1_name} · justified by {r.l3_id}</div>
              </td>
              <td className="small">{r.items_narrowed_onto_it} of {d.items.length} items</td>
              <td><Badge status={r.mapping_status} /></td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="eyebrow quiet">THE ITEMS, AND WHAT EACH ENDS UP CARRYING</div>
      <table className="grid tight">
        <tbody>
          {d.items.map((it: any) => (
            <tr key={it.si_id} data-testid={`gr-item-${it.si_id}`}>
              <td className="small"><span className="siid">{it.si_id}</span> {it.template_name}</td>
              <td className="small">
                {it.effective_sub_cap_ids?.length
                  ? it.effective_sub_cap_ids.join(", ")
                  : <span className="muted">nothing — it reaches no rail</span>}
              </td>
              <td className="small muted">
                {it.narrowing.length
                  ? `narrowed onto ${it.narrowing.length} of the Group's rows`
                  : "inherits the whole Group"}
              </td>
            </tr>
          ))}
        </tbody>
      </table>

      <div className="gr-verdict">
        <input placeholder="What did you change? (required to record a correction)" value={note}
               onChange={(e) => setNote(e.target.value)} data-testid="gr-note" />
        <button className="primary" data-testid="gr-confirm" onClick={() => record("CONFIRMED")}>
          Confirm this Group
        </button>
        <button className="secondary" data-testid="gr-corrected" onClick={() => record("CORRECTED")}>
          Record a correction
        </button>
      </div>
      {d.review && (
        <p className="small muted">
          Last reviewed by {d.review.reviewed_by} · {new Date(d.review.reviewed_at).toLocaleString()} ·{" "}
          {d.review.verdict}{d.review.note ? ` — ${d.review.note}` : ""}
        </p>
      )}
    </div>
  );
}
