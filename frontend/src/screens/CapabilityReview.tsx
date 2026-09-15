import { Fragment, useMemo, useState } from "react";
import { api } from "../api";
import { Breadcrumbs } from "../App";
import { Badge, ErrorNotice, Notice, Origin, useLoad } from "../components/common";
import { Pager, clampOffset, paged } from "../components/Pager";

/** Capability Mapping Review (UI brief §5.8): By Group, then the three row
 * lists — Platform bridges, Group bridges, Item feature links.
 *
 * The three lists used to be queues: proposed and stale rows only. After the
 * bulk approval every row is APPROVED, so a queue reads as empty and says
 * nothing about the 889 rows it is not showing. Each is now a browser: every
 * status is a filter with its count, awaiting-a-decision is the default, and
 * long lists page. A refused decision still surfaces the database rule in its
 * own words. */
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

const DECIDABLE = ["PROPOSED", "IN_REVIEW", "STALE"];
const STATUSES = ["AWAITING", "APPROVED", "REJECTED", "STALE", "RETIRED", "ALL"] as const;
type StatusFilter = (typeof STATUSES)[number];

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

/** The status filter every row list shares: each status with its count, so a
 * list showing nothing says what it is not showing. AWAITING is the queue the
 * brief describes (proposed, in review, stale); the rest is the record. */
function useStatusFilter(rows: any[] | undefined) {
  const [filter, setFilter] = useState<StatusFilter>("AWAITING");
  const [offset, setOffset] = useState(0);
  const counts = useMemo(() => {
    const c: Record<string, number> = { AWAITING: 0, APPROVED: 0, REJECTED: 0, STALE: 0, RETIRED: 0, ALL: 0 };
    for (const r of rows ?? []) {
      c.ALL++;
      if (DECIDABLE.includes(r.mapping_status)) c.AWAITING++;
      if (r.mapping_status in c && r.mapping_status !== "ALL") c[r.mapping_status]++;
    }
    return c;
  }, [rows]);
  const visible = useMemo(() => (rows ?? []).filter((r) =>
    filter === "ALL" ? true : filter === "AWAITING" ? DECIDABLE.includes(r.mapping_status) : r.mapping_status === filter,
  ), [rows, filter]);
  const safeOffset = clampOffset(offset, visible.length);
  const bar = (
    <div className="statusbar" role="group" aria-label="Status">
      {STATUSES.map((s) => (
        <button key={s} className={filter === s ? "pill role" : "pill quiet"} data-testid={`status-${s}`}
                onClick={() => { setFilter(s); setOffset(0); }}>
          {s === "AWAITING" ? "Awaiting a decision" : s.charAt(0) + s.slice(1).toLowerCase()}
          <span className="count">{counts[s]}</span>
        </button>
      ))}
    </div>
  );
  return { filter, bar, visible, page: paged(visible, safeOffset), offset: safeOffset, setOffset, counts };
}

/** Rows chosen for one decision. Only decidable rows can be chosen; the bar
 * sends them as one request, and the API applies all or nothing — a locked
 * row refuses and the rest stay as they were (PLAN.md §19.3). */
function useSelection(page: any[], keyOf: (r: any) => string) {
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const decidable = page.filter((r) => DECIDABLE.includes(r.mapping_status));
  const allOn = decidable.length > 0 && decidable.every((r) => selected.has(keyOf(r)));
  const toggleAll = () => {
    const next = new Set(selected);
    if (allOn) decidable.forEach((r) => next.delete(keyOf(r))); else decidable.forEach((r) => next.add(keyOf(r)));
    setSelected(next);
  };
  const toggle = (r: any) => { const k = keyOf(r); const next = new Set(selected); if (next.has(k)) next.delete(k); else next.add(k); setSelected(next); };
  const header = <th className="sel"><input type="checkbox" aria-label="Select every decidable row on this page" checked={allOn} onChange={toggleAll} disabled={!decidable.length} /></th>;
  const cell = (r: any) => (
    <td className="sel">
      {DECIDABLE.includes(r.mapping_status) && <input type="checkbox" aria-label={`Select ${keyOf(r)}`} checked={selected.has(keyOf(r))} onChange={() => toggle(r)} />}
    </td>
  );
  return { selected, clear: () => setSelected(new Set()), header, cell };
}

function BulkDecide({ count, onDecide, onClear, testid }: { count: number; onDecide: (d: "APPROVE" | "REJECT") => void; onClear: () => void; testid: string }) {
  if (!count) return null;
  return (
    <div className="bulkbar" data-testid={testid}>
      <b>{count} selected</b>
      <button className="primary compact" onClick={() => onDecide("APPROVE")} data-testid={`${testid}-approve`}>Approve selected</button>
      <button className="danger-outline compact" onClick={() => onDecide("REJECT")}>Reject selected</button>
      <span className="small muted">one request, all or nothing: a locked row refuses and the rest stay as they were</span>
      <button className="linklike" onClick={onClear}>clear</button>
    </div>
  );
}

function EmptyLine({ filter, counts, noun }: { filter: StatusFilter; counts: Record<string, number>; noun: string }) {
  return (
    <div className="empty" data-testid="rows-empty">
      {filter === "AWAITING"
        ? `Nothing awaiting a decision. ${counts.APPROVED} ${noun} are approved${counts.STALE ? `, ${counts.STALE} stale` : ""}; choose a status above to see them.`
        : `No ${noun} with this status.`}
    </div>
  );
}

function PlatformTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState("");
  const [data] = useLoad<any>(
    () => api.get(`/api/mapping/platform-links?limit=1000${platform ? `&platform=${encodeURIComponent(platform)}` : ""}`),
    [platform, reloadKey],
  );
  const f = useStatusFilter(data?.links);
  const sel = useSelection(f.page, (l) => `${l.platform_name}|${l.l3_id}`);
  const bulk = (d: "APPROVE" | "REJECT") => act(() => api.post("/api/mapping/platform-links/bulk-decision", {
    decision: d, keys: [...sel.selected].map((k) => { const [platform_name, l3_id] = k.split("|"); return { platform_name, l3_id }; }),
  }), `${sel.selected.size} Platform bridge(s) ${d === "APPROVE" ? "approved" : "rejected"}.`).then((ok: boolean) => ok && sel.clear());
  return (
    <div>
      <input placeholder="Filter by platform" value={platform} onChange={(e) => { setPlatform(e.target.value); f.setOffset(0); }} data-testid="platform-filter" />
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
      {f.bar}
      <BulkDecide count={sel.selected.size} onDecide={bulk} onClear={sel.clear} testid="bulk-platform" />
      {data && f.visible.length === 0 && <EmptyLine filter={f.filter} counts={f.counts} noun="Platform bridges" />}
      <table className="grid">
        <thead><tr>{sel.header}<th>Platform</th><th>L3</th><th>Origin</th><th>Status</th><th>Reviewed</th><th>Rationale</th><th></th></tr></thead>
        <tbody>
          {f.page.map((l: any) => (
            <tr key={`${l.platform_name}|${l.l3_id}`} data-testid={`plink-${l.platform_name}-${l.l3_id}`}>
              {sel.cell(l)}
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
                {DECIDABLE.includes(l.mapping_status) && (
                  <DecisionButtons id={`${l.platform_name}-${l.l3_id}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/platform-links/${encodeURIComponent(l.platform_name)}/${encodeURIComponent(l.l3_id)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager total={f.visible.length} offset={f.offset} onOffset={f.setOffset} noun="bridges" testid="pager-platform" />
    </div>
  );
}

function GroupTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState(""); // every platform, not one
  const [group, setGroup] = useState("");
  const params = new URLSearchParams();
  if (platform) params.set("platform", platform);
  if (group) params.set("group", group);
  params.set("limit", "1000");
  const [data] = useLoad<any>(() => api.get(`/api/mapping/group-links?${params.toString()}`), [platform, group, reloadKey]);
  const f = useStatusFilter(data?.links);
  const sel = useSelection(f.page, (l) => `${l.platform_name}|${l.group_name}|${l.l4_key}`);
  const bulk = (d: "APPROVE" | "REJECT") => act(() => api.post("/api/mapping/group-links/bulk-decision", {
    decision: d, keys: [...sel.selected].map((k) => { const [platform_name, group_name, l4_key] = k.split("|"); return { platform_name, group_name, l4_key }; }),
  }), `${sel.selected.size} Group bridge row(s) ${d === "APPROVE" ? "approved" : "rejected"}.`).then((ok: boolean) => ok && sel.clear());
  return (
    <div>
      <div className="inline-fields">
        <input placeholder="Platform" value={platform} onChange={(e) => { setPlatform(e.target.value); f.setOffset(0); }} data-testid="group-platform-filter" />
        <input placeholder="Group" value={group} onChange={(e) => { setGroup(e.target.value); f.setOffset(0); }} data-testid="group-group-filter" />
      </div>
      {f.bar}
      <BulkDecide count={sel.selected.size} onDecide={bulk} onClear={sel.clear} testid="bulk-group" />
      {data && f.visible.length === 0 && <EmptyLine filter={f.filter} counts={f.counts} noun="Group bridge rows" />}
      <table className="grid">
        <thead><tr>{sel.header}<th>Group</th><th>Candidate L4 row</th><th>Implies</th><th>Witness evidence</th><th>Status</th><th></th></tr></thead>
        <tbody>
          {f.page.map((l: any) => (
            <tr key={`${l.platform_name}|${l.group_name}|${l.l4_key}`}>
              {sel.cell(l)}
              <td>{l.platform_name} / {l.group_name}</td>
              <td className="small">{l.feature_name}</td>
              <td className="small">
                {l.l1_key} {l.l1_name} → {l.sub_cap_id} {l.sub_cap_name}
                <div className="muted">L3 {l.l3_id}</div>
              </td>
              <td className="small muted">{l.evidence}</td>
              <td>
                <Badge status={l.mapping_status} />
                {!l.approvable && DECIDABLE.includes(l.mapping_status) && (
                  <div className="warn small" data-testid={`locked-${l.l4_key}`}>
                    locked: the Platform bridge for {l.l3_id} is {l.platform_bridge_status ?? "absent"}
                  </div>
                )}
              </td>
              <td>
                {DECIDABLE.includes(l.mapping_status) && (
                  <DecisionButtons id={`group-${l.l4_key}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/group-links/${encodeURIComponent(l.platform_name)}/${encodeURIComponent(l.group_name)}/${encodeURIComponent(l.l4_key)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager total={f.visible.length} offset={f.offset} onOffset={f.setOffset} noun="rows" testid="pager-group" />
    </div>
  );
}

function ItemTab({ act, reloadKey }: any) {
  const [siId, setSiId] = useState("");
  // every row, whatever its status: the filter below decides what is shown,
  // and says how many rows each status holds
  const [data] = useLoad<any>(
    () => api.get(`/api/mapping/item-links?limit=1000${siId ? `&si_id=${encodeURIComponent(siId)}` : ""}`),
    [siId, reloadKey],
  );
  const f = useStatusFilter(data?.links);
  const sel = useSelection(f.page, (l) => `${l.si_id}|${l.l4_key}`);
  const bulk = (d: "APPROVE" | "REJECT") => act(() => api.post("/api/mapping/item-links/bulk-decision", {
    decision: d, keys: [...sel.selected].map((k) => { const [si_id, l4_key] = k.split("|"); return { si_id, l4_key }; }),
  }), `${sel.selected.size} item link(s) ${d === "APPROVE" ? "approved" : "rejected"}.`).then((ok: boolean) => ok && sel.clear());
  return (
    <div>
      <input placeholder="Filter by SI_ID (e.g. SI-DC-037)" value={siId} onChange={(e) => { setSiId(e.target.value); f.setOffset(0); }} data-testid="item-filter" />
      <p className="small muted">An item's own rows narrow it to a subset of its Group's bridge; they never widen it.</p>
      {f.bar}
      <BulkDecide count={sel.selected.size} onDecide={bulk} onClear={sel.clear} testid="bulk-item" />
      {data && f.visible.length === 0 && <EmptyLine filter={f.filter} counts={f.counts} noun="item feature links" />}
      <table className="grid">
        <thead><tr>{sel.header}<th>Item</th><th>L4 feature</th><th>L2 / L3</th><th>Status</th><th>Decided by</th><th></th></tr></thead>
        <tbody>
          {f.page.map((l: any) => (
            <tr key={`${l.si_id}|${l.l4_key}`}>
              {sel.cell(l)}
              <td>{l.si_id}</td>
              <td className="small">{l.feature_name}</td>
              <td className="small">{l.sub_cap_id} · {l.l3_id}</td>
              <td>
                <Badge status={l.mapping_status} />
                {!l.approvable && DECIDABLE.includes(l.mapping_status) && (
                  <div className="warn small">locked: the Group bridge row is {l.group_bridge_status ?? "absent"}</div>
                )}
              </td>
              <td className="small muted">{l.reviewed_by ?? ""}</td>
              <td>
                {DECIDABLE.includes(l.mapping_status) && (
                  <DecisionButtons id={`item-${l.si_id}-${l.l4_key}`} onDecide={(d) =>
                    act(() => api.post(`/api/mapping/item-links/${encodeURIComponent(l.si_id)}/${encodeURIComponent(l.l4_key)}/decision`, { decision: d }))} />
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <Pager total={f.visible.length} offset={f.offset} onOffset={f.setOffset} noun="links" testid="pager-item" />
    </div>
  );
}

/** Stage D — reviewing the linkage a Group at a time.
 *
 * Two facts, kept apart on purpose. "Approved" is the status on each linkage
 * row, and the bulk approval put 889 rows onto the rails in one act without
 * reading one of them. "Confirmed" is a named person opening THIS Group, reading
 * the catalogue's evidence beside every row, and saying either "this is right"
 * or "this is right now that I have corrected it". The worklist shows both, so
 * that "everything is approved" and "nobody has looked" can both be true and
 * both be read. */
function GroupReviewTab({ act, reloadKey }: any) {
  const [platform, setPlatform] = useState("");
  const [filter, setFilter] = useState<"all" | "awaiting" | "reviewed">("awaiting");
  const [open, setOpen] = useState<{ platform: string; group: string } | null>(null);
  const [offset, setOffset] = useState(0);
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
  const safeOffset = clampOffset(offset, groups.length);
  const when = (iso: string) => new Date(iso).toLocaleDateString();

  return (
    <div className="groupreview">
      <div className="progress" data-testid="group-review-progress">
        <div className="bar">
          <span style={{ width: data ? `${((data.total - data.awaiting_review) / Math.max(1, data.total)) * 100}%` : "0%" }} />
        </div>
        <div className="label">
          {data
            ? <><b>{data.total - data.awaiting_review}</b> of <b>{data.total}</b> Groups{scope} confirmed by a person for this catalogue release
              {data.approved_not_confirmed > 0 && <> · <b>{data.approved_not_confirmed}</b> approved in bulk and not yet confirmed</>}
              {data.awaiting_review === 0 && <span className="done"> · every Group{scope} has been looked at</span>}</>
            : "…"}
        </div>
      </div>
      <p className="small muted">
        <b>Approved</b> and <b>confirmed</b> are different facts. The bulk approval put every seeded row onto a rail in
        one act and could not look at any of them. Confirming is the looking: one person, one Group, the catalogue's own
        evidence beside each row — and either "this is right" or "this is right now that I have corrected it".
      </p>

      <div className="inline-fields">
        <input placeholder="Filter by platform" value={platform} onChange={(e) => { setPlatform(e.target.value); setOffset(0); }}
               data-testid="gr-platform-filter" />
        <div className="segmented">
          {(["awaiting", "reviewed", "all"] as const).map((f) => (
            <button key={f} className={filter === f ? "active" : ""} onClick={() => { setFilter(f); setOffset(0); }}
                    data-testid={`gr-filter-${f}`}>
              {f === "awaiting" ? "Not yet confirmed" : f === "reviewed" ? "Confirmed" : "All"}
            </button>
          ))}
        </div>
      </div>

      {groups.length === 0 && (
        <div className="empty" data-testid="gr-empty">
          {filter === "awaiting" ? "Every Group here has been confirmed by a person." : "No Groups match this filter."}
        </div>
      )}

      <table className="grid">
        <thead>
          <tr><th>Group</th><th>Items</th><th>Approved L4 rows</th><th>Sub-capabilities</th>
              <th>Narrowed items</th><th>Confirmed by a person</th><th></th></tr>
        </thead>
        <tbody>
          {paged(groups, safeOffset).map((g: any) => {
            const isOpen = open?.platform === g.platform_name && open?.group === g.group_name;
            return (
              <Fragment key={`${g.platform_name}|${g.group_name}`}>
                <tr data-testid={`gr-row-${g.group_name}`}>
                  <td>
                    <b>{g.group_name}</b>
                    <div className="muted small">{g.platform_name}</div>
                  </td>
                  <td>{g.items}</td>
                  <td>
                    {g.approved_l4_rows}
                    {g.approved_l4_rows === 0 && <div className="warn small">no approved bridge</div>}
                    {g.approved_l4_rows > 0 && g.approved_by && (
                      <div className="muted small" data-testid={`gr-approved-by-${g.group_name}`}>
                        approved by {g.approved_by}{g.approved_at ? ` on ${when(g.approved_at)}` : ""}
                      </div>
                    )}
                  </td>
                  <td>{g.sub_capabilities}</td>
                  <td>{g.narrowed_items}</td>
                  <td className="small">
                    {g.reviewed_at
                      ? <><Badge status={g.verdict} /><div className="muted">{g.reviewed_by} · {when(g.reviewed_at)}</div></>
                      : <span className="warn" data-testid={`gr-unconfirmed-${g.group_name}`}>
                          {g.approved_l4_rows > 0 ? "approved in bulk · not yet confirmed" : "not yet"}
                        </span>}
                  </td>
                  <td>
                    <button className={g.reviewed_at ? "secondary" : "primary compact"} data-testid={`gr-open-${g.group_name}`}
                            onClick={() => setOpen(isOpen ? null : { platform: g.platform_name, group: g.group_name })}>
                      {isOpen ? "Close" : g.reviewed_at ? "Open" : "Confirm…"}
                    </button>
                  </td>
                </tr>
                {isOpen && (
                  <tr>
                    <td colSpan={7} className="detailcell">
                      <GroupDetail platform={g.platform_name} group={g.group_name} act={act}
                                   onReviewed={() => { setOpen(null); bump(); }} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      <Pager total={groups.length} offset={safeOffset} onOffset={setOffset} noun="Groups" testid="pager-groups" />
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
  const pairRows = d.l4_rows.filter((r: any) => r.resolved_by_pair).length;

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
      {pairRows > 0 && (
        <p className="small warn" data-testid="gr-pair-note">
          {pairRows} of {d.l4_rows.length} rows were not matched by feature name: the prototype's witness named a
          feature the catalogue does not have, so the seed took every feature of that sub-capability on that
          platform. They are listed first — they are the rows most worth a person's eye.
        </p>
      )}
      <table className="grid tight">
        <tbody>
          {d.l4_rows.map((r: any) => (
            <tr key={r.l4_key} data-testid={r.resolved_by_pair ? "gr-row-pair" : "gr-row-exact"}>
              <td>
                <div>
                  {r.feature_name}
                  {r.resolved_by_pair && <span className="chip pair" title={`witnessed by ${r.pair_witnesses.join(", ")}`}>resolved by pair</span>}
                </div>
                {/* No reference link. The catalogue's Reference_URL is source data and
                    it is still in the workbooks and the database — but it is largely
                    dead, and the product owner's judgement is that showing a dead
                    address is worse than showing none: it reads as evidence and is not.
                    45 addresses answer 404 outright, covering 1,887 catalogue rows, and
                    a rendered check put every Salesforce Help address in the same
                    condition. Measure before restoring any of them:
                    qa/links/check_reference_links.py, then render_check.mjs. */}
                {r.customization_level && (
                  <div className="muted small">{r.customization_level}</div>
                )}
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
          Last confirmed by {d.review.reviewed_by} · {new Date(d.review.reviewed_at).toLocaleString()} ·{" "}
          {d.review.verdict}{d.review.note ? ` — ${d.review.note}` : ""}
        </p>
      )}
    </div>
  );
}
