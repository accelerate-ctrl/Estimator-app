import { Fragment, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Badge, BlankAware, ErrorNotice, FactorLabel, Notice, decisionLabel, useLoad } from "../components/common";
import ScopeItemRecord from "../components/ScopeItemRecord";
import { PAGE_SIZE, Pager } from "../components/Pager";
import { Breadcrumbs } from "../App";

/** Scope Item Maintenance — the Administrator's hands on an item that is already
 * in the Global Scope Item Master.
 *
 * Two things happen here and nowhere else: an item is mapped by hand onto the
 * sub-capabilities it actually delivers, and an item that should not be in the
 * master is removed. Both are stated the way the database states them — a
 * binding is never wider than the item's Group, a removal is refused while
 * anything still points at the item, and neither happens without a reason.
 */
export default function ScopeItemMaintenance() {
  const [tab, setTab] = useState<"LIBRARY" | "DELETED">("LIBRARY");
  const [q, setQ] = useState("");
  const [lifecycle, setLifecycle] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<any>(null);

  const [offset, setOffset] = useState(0);
  const [found, reload, loadError] = useLoad<any>(
    () => api.get(`/api/admin/scope-items?limit=${PAGE_SIZE}&offset=${offset}${q.trim() ? `&q=${encodeURIComponent(q.trim())}` : ""}` +
                  (lifecycle ? `&lifecycle=${lifecycle}` : "")),
    [q, lifecycle, tab, offset]);

  return (
    <div className="simaint">
      <Breadcrumbs trail={[{ label: "Admin Console", to: "/admin" }, { label: "Scope Item Maintenance" }]} />
      <div className="eyebrow">ADMIN CONSOLE</div>
      <h1>Scope Item Maintenance</h1>
      <p className="lede">
        Map an item onto the sub-capabilities it actually delivers, retire one that should no longer be offered, or
        delete one that should never have been in the master. Its offering is a reviewed decision of its own — status,
        offering, capability and the rule behind it — shown here beside the mapping and decided under{" "}
        <Link to="/admin/offering">Offering Mapping Review</Link>. New items are proposed and published under{" "}
        <Link to="/admin/gsim">Scope Item Administration</Link>.
      </p>

      <ErrorNotice error={error ?? loadError} onDismiss={() => setError(null)} />
      <Notice text={notice} onDismiss={() => setNotice(null)} />

      <div className="tabs">
        <button className={tab === "LIBRARY" ? "active" : ""} data-testid="tab-library"
                onClick={() => { setTab("LIBRARY"); setOpen(null); }}>
          The library
        </button>
        <button className={tab === "DELETED" ? "active" : ""} data-testid="tab-deleted"
                onClick={() => { setTab("DELETED"); setOpen(null); }}>
          Deleted permanently
        </button>
      </div>

      {tab === "DELETED" ? <Deletions /> : (
        <>
          <div className="searchrow">
            <input placeholder="Search by identifier, template name or description…" data-testid="si-search"
                   value={q} onChange={(e) => { setQ(e.target.value); setOpen(null); setOffset(0); }} />
          </div>
          <div className="segmented">
            {[["", "All"], ["PUBLISHED", "Published"], ["RETIRED", "Retired"]].map(([v, label]) => (
              <button key={v || "all"} className={lifecycle === v ? "active" : ""}
                      data-testid={`life-${v || "ALL"}`}
                      onClick={() => { setLifecycle(v); setOpen(null); setOffset(0); }}>{label}</button>
            ))}
          </div>


          {found && (
            <div className="countline" data-testid="si-count">
              <b>{found.total}</b> Scope Item{found.total === 1 ? "" : "s"}
            </div>
          )}
          {found && <Pager total={found.total} offset={offset} onOffset={(o) => { setOffset(o); setOpen(null); }} noun="Scope Items" testid="pager-maintenance" />}

          <div className="tablewrap">
            <table className="grid">
              <thead>
                <tr>
                  <th>Identifier</th><th>Template</th><th>Platform / Group</th>
                  <th>Mapping</th><th>State</th><th></th>
                </tr>
              </thead>
              <tbody>
                {found?.scope_items.map((s: any) => (
                  <Fragment key={s.si_id}>
                    <tr data-testid={`si-row-${s.si_id}`}>
                      <td className="siid">{s.si_id}</td>
                      <td>{s.template_name}</td>
                      <td className="small muted">{s.platform_name} / {s.group_name}</td>
                      <td className="small">
                        {s.classification
                          ? <Badge status={s.classification} />
                          : s.manually_mapped
                            ? <span className="pill quiet">{s.narrowing_covers_whole_group ? "mapped by hand · whole Group" : "mapped by hand"}</span>
                            : <span className="muted">inherits its Group</span>}
                      </td>
                      <td><Badge status={s.lifecycle_status} /></td>
                      <td>
                        <button className="secondary small" data-testid={`si-open-${s.si_id}`}
                                onClick={() => setOpen(open === s.si_id ? null : s.si_id)}>
                          {open === s.si_id ? "Close" : "Open"}
                        </button>
                      </td>
                    </tr>
                    {open === s.si_id && (
                      <tr>
                        <td className="detailcell" colSpan={6}>
                          <ItemDetail
                            siId={s.si_id}
                            onDone={(m) => { setNotice(m); reload(); }}
                            onGone={(m) => { setNotice(m); setOpen(null); reload(); }}
                            onError={setError}
                          />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
                {found && found.scope_items.length === 0 && (
                  <tr><td colSpan={6} className="muted" data-testid="si-empty">
                    No Scope Item matches that search.
                  </td></tr>
                )}
              </tbody>
            </table>
          </div>
        </>
      )}
    </div>
  );
}

/** One item: what it is, what it maps to, and what removing it would mean. */
function ItemDetail({ siId, onDone, onGone, onError }:
                    { siId: string; onDone: (m: string) => void; onGone: (m: string) => void; onError: (e: any) => void }) {
  const [detail, reloadDetail] = useLoad<any>(() => api.get(`/api/admin/scope-items/${siId}`), [siId]);
  const [mapping, reloadMapping] = useLoad<any>(() => api.get(`/api/admin/scope-items/${siId}/mapping`), [siId]);
  const reload = () => { reloadDetail(); reloadMapping(); };

  const act = async (fn: () => Promise<any>, message: (r: any) => string, gone = false) => {
    try {
      const out = await fn();
      (gone ? onGone : onDone)(message(out));
      if (!gone) reload();
      return true;
    } catch (e) {
      onError(e);
      return false;
    }
  };

  if (!detail || !mapping) return <div className="muted small">Loading…</div>;
  const item = detail.scope_item;

  return (
    <div className="si-detail" data-testid="si-detail">
      <div className="eyebrow">THE ITEM AS THE SOURCE HAS IT</div>
      <ScopeItemRecord item={item} badges={<Badge status={item.lifecycle_status} />}
        note={detail.provenance && (
          <span data-testid="si-provenance">Published from{" "}
            {detail.provenance.scout_cluster_id
              ? `the custom-scope scout — the same custom scope in ${detail.provenance.scout_estimates} estimates by ${detail.provenance.scout_owners} builder(s), first seen ${new Date(detail.provenance.scout_first_seen_at).toLocaleDateString()}`
              : detail.provenance.import_id ? "a spreadsheet import" : detail.provenance.from_line ? "a custom estimate line, promoted by its builder" : "the Add a Scope Item form"}
            {` · proposed by ${detail.provenance.created_by}`}
          </span>)} />
      <EditFields siId={siId} item={item} edits={detail.edits ?? []} act={act} />

      <Mapping
        key={`${siId}:${item.lifecycle_status}:${mapping.mapping.basis}:${(mapping.mapping.sub_cap_ids ?? []).join(",")}`}
        siId={siId} mapping={mapping} act={act}
      />
      <Removal siId={siId} detail={detail} act={act} />
    </div>
  );
}

/** The capability binding, and the offerings that follow from it. */
function Mapping({ siId, mapping, act }:
                 { siId: string; mapping: any; act: (fn: () => Promise<any>, m: (r: any) => string, gone?: boolean) => Promise<boolean> }) {
  const legal: any[] = mapping.legal_set ?? [];
  const current: string[] = mapping.mapping.sub_cap_ids ?? [];
  const [chosen, setChosen] = useState<string[]>(current);
  const [reason, setReason] = useState("");
  const [widening, setWidening] = useState(false);
  const changed = useMemo(
    () => JSON.stringify([...chosen].sort()) !== JSON.stringify([...current].sort()),
    [chosen, current]);
  // only an APPROVED classification is in effect; one awaiting review is a
  // request, and saying "Classified service activity" for it would be a lie
  const classification = mapping.mapping.classification?.classification ?? null;
  const pendingClass = mapping.mapping.pending_classification?.classification ?? null;
  const pending: string[] = mapping.mapping.pending_sub_cap_ids ?? [];
  // a service activity reaches nothing however its Group is bridged, so a
  // binding written here would be a row with no effect and a screen that lies
  const inert = classification === "SERVICE_ACTIVITY";
  // a retired item is out of every view, so what it "resolves to" is nothing
  // until it is restored — the picker still works, it just is not live yet
  const retired = mapping.scope_item.lifecycle_status === "RETIRED";

  const toggle = (id: string) =>
    !inert && setChosen(chosen.includes(id) ? chosen.filter((x) => x !== id) : [...chosen, id]);

  return (
    <>
      <div className="eyebrow section">CAPABILITY MAPPING</div>
      <p className="small muted maprule">
        The item's Group bridges to {legal.length} sub-capabilit{legal.length === 1 ? "y" : "ies"}; an item is never
        mapped wider than its Group, so that is the set it can be bound to. Choosing none returns it to its Group's
        defaults, which is a different statement from "no capability".
        {mapping.group_siblings > 0 && ` ${mapping.group_siblings} other item${mapping.group_siblings === 1 ? "" : "s"} sit${mapping.group_siblings === 1 ? "s" : ""} in this Group.`}
      </p>

      {retired && (
        <div className="service-note small" data-testid="retired-note">
          This item is <b>retired</b>, so it is out of the catalogue, the rails and every derived view. A mapping saved
          here is recorded and takes effect when the item is restored below.
        </div>
      )}

      {pending.length > 0 && (
        <div className="service-note small" data-testid="mapping-pending">
          A binding to <b>{pending.join(", ")}</b> is waiting for a reviewer. Linkage is reviewed, not declared: until
          it is confirmed under Capability Mapping Review the item goes on resolving to its Group's approved bridge.
        </div>
      )}

      {pendingClass && (
        <div className="service-note small" data-testid="classification-pending">
          A classification of <b>{pendingClass.replaceAll("_", " ").toLowerCase()}</b> is waiting for a reviewer, and
          does not take effect until it is confirmed.
        </div>
      )}

      {classification && (
        <div className={mapping.mapping.contradiction ? "service-note small contradiction" : "service-note small"}
             data-testid="classification-note">
          Classified <b>{classification.replaceAll("_", " ").toLowerCase()}</b>
          {inert && " — it is sold as delivery work, so it reaches no capability and no offering however its Group is bridged. Clear the classification below to map it."}
          {classification === "NO_CAPABILITY_LINK" && !mapping.mapping.contradiction &&
            " — the record that this item genuinely maps to nothing."}
          {mapping.mapping.contradiction && (
            <span data-testid="classification-contradiction">
              {" "}— and it wins: the Group's approved bridge would give this item{" "}
              <b>{mapping.mapping.would_resolve_to.join(", ")}</b>, and the classification keeps it off both rails.
              If the item really delivers those, clear the classification below; if not, leave it and this note is the
              record of why.
            </span>
          )}
        </div>
      )}

      <div className="binding">
        <div className="binding-head">
          <div className="eyebrow quiet" data-testid="map-basis">
            {inert
              ? `CLASSIFIED SERVICE ACTIVITY · IT REACHES NOTHING`
              : `${chosen.length} OF ${legal.length} CHOSEN · CURRENTLY ${
                mapping.mapping.basis !== "ITEM_SUBSET" ? "INHERITING ITS GROUP"
                : mapping.mapping.narrowing_covers_whole_group ? "MAPPED BY HAND ONTO EVERY ROW OF ITS GROUP"
                : "MAPPED BY HAND"}`}
          </div>
          {/* one control, named for what saving it would do: an item that has its
              own rows goes back to its Group; an item that has none is being
              narrowed, and picking three of ten should not mean unticking seven */}
          {!inert && chosen.length > 0 && (
            <button className="dashed tiny" data-testid="map-clear" onClick={() => setChosen([])}>
              {mapping.mapping.basis === "ITEM_SUBSET" ? "Return to group defaults" : "Start from none"}
            </button>
          )}
        </div>

        <div className="candlist">
          {legal.map((c: any) => (
            <button key={c.sub_cap_id} className="cand" data-testid={`map-sub-${c.sub_cap_id}`}
                    disabled={inert} aria-pressed={chosen.includes(c.sub_cap_id)}
                    onClick={() => toggle(c.sub_cap_id)}>
              <span className={chosen.includes(c.sub_cap_id) ? "tick on" : "tick"} aria-hidden="true">
                {chosen.includes(c.sub_cap_id) ? "✓" : ""}
              </span>
              <div className="grow">
                <div><span className="siid">{c.sub_cap_id}</span> {c.sub_cap_name}</div>
                <div className="small muted ellipsis">
                  {c.l1_name} · {c.l4_rows} catalogue feature{c.l4_rows === 1 ? "" : "s"} in this Group
                  {!c.group_approved && <span className="warn"> · the Group's rows here are not approved yet</span>}
                </div>
              </div>
            </button>
          ))}
          {legal.length === 0 && (
            <div className="small muted pad" data-testid="map-nolegal">
              This item's Group has no bridge at all, so there is nothing it can be bound to yet. Bring a
              sub-capability into the Group below, or approve its bridge under Capability Mapping Review.
            </div>
          )}
        </div>

        <div className="eyebrow quiet">OFFERINGS · COMPUTED FROM THE MAPPING, NOT TAGGED</div>
        <div className="derived" data-testid="map-offerings">
          {mapping.mapping.offering_decision && (
            <div className="small" style={{ flexBasis: "100%" }} data-testid="map-offering-decision">
              <b>{decisionLabel(mapping.mapping.offering_decision)}</b>
              {mapping.mapping.offering_decision.rule_id && <span className="muted"> · rule {mapping.mapping.offering_decision.rule_id}</span>}
              {" · "}<Link to={`/admin/offering?si_id=${encodeURIComponent(siId)}`}>review</Link>
            </div>
          )}
          {mapping.mapping.offerings.map((o: any) => (
            <span key={o.offering_id} className={o.is_primary ? "off primary" : "off"}>
              {o.is_primary ? "★ " : ""}{o.offering_name}{o.data_product_offering_name ? ` › ${o.data_product_offering_name}` : ""}
            </span>
          ))}
          {mapping.mapping.offerings.length === 0 && !mapping.mapping.offering_decision?.link_status && (
            <span className="small muted">This item has no offering decision yet.</span>
          )}
        </div>

        <div className="saverow">
          <input placeholder="Why this mapping? Recorded on every row." data-testid="map-reason"
                 value={reason} onChange={(e) => setReason(e.target.value)} />
          <button className="primary" data-testid="map-save" disabled={inert || !changed || !reason.trim()}
                  onClick={() => act(
                    () => api.put(`/api/admin/scope-items/${siId}/mapping`,
                                  { sub_cap_ids: chosen, reason: reason.trim() }),
                    (r) => r.reset_to_group_defaults
                      ? `${siId} returns to its Group's defaults; it now resolves to ${r.mapping.sub_cap_ids.length} sub-capabilities.`
                      : `${siId} is proposed for ${chosen.length} sub-capabilit${chosen.length === 1 ? "y" : "ies"} across ${r.l4_rows_proposed} catalogue features. It waits for Capability Mapping Review; until then it resolves as it did.`)
                    .then((ok) => ok && setReason(""))}>
            Save mapping
          </button>
        </div>
        {!inert && !changed && <p className="small muted">Nothing to save — this is what it already resolves to.</p>}
      </div>

      <div className="eyebrow section">WHEN THE RIGHT CAPABILITY IS NOT IN THE GROUP</div>
      {widening
        ? <Widen siId={siId} mapping={mapping} act={act} onClose={() => setWidening(false)} />
        : (
          <p className="small muted">
            An item cannot be bound outside its Group's bridge. Bringing a sub-capability into the Group is the way —
            and it changes the Group, so it reaches the Group's other items too.{" "}
            <button className="linklike" data-testid="widen-open" onClick={() => setWidening(true)}>
              Bring a sub-capability into this Group
            </button>
          </p>
        )}

      <div className="eyebrow section">WHEN IT IS NOT A CAPABILITY AT ALL</div>
      <Classify siId={siId} current={classification} pending={pendingClass} act={act} />
    </>
  );
}

/** Widening the Group's bridge — a Group decision, taken from the item's screen,
 * with its reach stated before it is taken. */
function Widen({ siId, mapping, act, onClose }:
               { siId: string; mapping: any; act: (fn: () => Promise<any>, m: (r: any) => string, gone?: boolean) => Promise<boolean>; onClose: () => void }) {
  const platform = mapping.scope_item.platform_name;
  const [candidates] = useLoad<any>(
    () => api.get(`/api/capabilities/legal-set?platform=${encodeURIComponent(platform)}`), [platform]);
  const [query, setQuery] = useState("");
  const [picked, setPicked] = useState<string[]>([]);
  const [reason, setReason] = useState("");

  const already = new Set((mapping.legal_set ?? []).map((c: any) => c.sub_cap_id));
  const visible = (candidates?.sub_capabilities ?? [])
    .filter((c: any) => !already.has(c.sub_cap_id))
    .filter((c: any) => !query.trim() ||
      `${c.sub_cap_id} ${c.sub_cap_name} ${c.l1_name}`.toLowerCase().includes(query.trim().toLowerCase()))
    .slice(0, 40);

  return (
    <div className="widen" data-testid="widen-panel">
      <p className="small muted">
        Only a sub-capability sitting on an L3 already approved-bridged to <b>{platform}</b> can be brought in — a Group
        cannot claim a capability its Platform does not carry. Approving a Platform bridge is{" "}
        <Link to="/admin/capability">Capability Mapping Review</Link>'s decision.
      </p>
      <input placeholder={`Search sub-capabilities carried by ${platform}…`} data-testid="widen-search"
             value={query} onChange={(e) => setQuery(e.target.value)} />
      <div className="candlist">
        {visible.map((c: any) => (
          <button key={c.sub_cap_id} className="cand" data-testid={`widen-pick-${c.sub_cap_id}`}
                  aria-pressed={picked.includes(c.sub_cap_id)}
                  onClick={() => setPicked(picked.includes(c.sub_cap_id)
                    ? picked.filter((x) => x !== c.sub_cap_id) : [...picked, c.sub_cap_id])}>
            <span className={picked.includes(c.sub_cap_id) ? "tick on" : "tick"} aria-hidden="true">
              {picked.includes(c.sub_cap_id) ? "✓" : ""}
            </span>
            <div className="grow">
              <div><span className="siid">{c.sub_cap_id}</span> {c.sub_cap_name}</div>
              <div className="small muted ellipsis">{c.l1_name} · witness: {c.witness_feature}</div>
            </div>
          </button>
        ))}
        {candidates && visible.length === 0 && (
          <div className="small muted pad">
            Nothing else on {platform}'s approved bridges matches that search.
          </div>
        )}
        {!candidates && <div className="small muted pad">Loading what {platform} carries…</div>}
      </div>
      <div className="saverow">
        <input placeholder="Why does this Group cover it?" data-testid="widen-reason"
               value={reason} onChange={(e) => setReason(e.target.value)} />
        <button className="primary" data-testid="widen-save" disabled={!picked.length || !reason.trim()}
                onClick={() => act(
                  () => api.post(`/api/admin/scope-items/${siId}/mapping/group-bridge`,
                                 { sub_cap_ids: picked, reason: reason.trim() }),
                  (r) => `${r.group_name} now bridges to ${r.sub_cap_ids.join(", ")} across ${r.l4_rows_added} catalogue features` +
                         (r.siblings_inheriting
                           ? `; ${r.siblings_inheriting} other item${r.siblings_inheriting === 1 ? "" : "s"} in the Group inherit${r.siblings_inheriting === 1 ? "s" : ""} them.`
                           : "."))
                  .then((ok) => { if (ok) { setPicked([]); setReason(""); onClose(); } })}>
          Bring into the Group
        </button>
        <button className="secondary" onClick={onClose}>Cancel</button>
      </div>
      {picked.length > 0 && (
        <p className="small warn" data-testid="widen-warning">
          This changes the Group, not just {siId}: every item in it without a mapping of its own inherits the new rows.
        </p>
      )}
    </div>
  );
}

/** The two things an item can be instead of a capability binding. */
function Classify({ siId, current, pending, act }:
                  { siId: string; current: string | null; pending?: string | null; act: (fn: () => Promise<any>, m: (r: any) => string, gone?: boolean) => Promise<boolean> }) {
  // "clear it" removes the row whatever its status, so a proposal waiting for a
  // reviewer can be withdrawn here as well as an approved classification cleared
  const held = current ?? pending ?? null;
  const [reason, setReason] = useState("");
  const set = (value: string | null) => act(
    () => api.put(`/api/admin/scope-items/${siId}/classification`, { classification: value, reason: reason.trim() }),
    () => value
      ? `${siId} is proposed as ${value.replaceAll("_", " ").toLowerCase()}; a reviewer confirms it before it takes effect.`
      : `${siId} is no longer classified; it resolves through its mapping again.`)
    .then((ok) => ok && setReason(""));

  return (
    <div className="classify">
      <div className="designation">
        <button className={current === "SERVICE_ACTIVITY" ? "active" : ""} data-testid="classify-SERVICE_ACTIVITY"
                disabled={!reason.trim() || held === "SERVICE_ACTIVITY"} onClick={() => set("SERVICE_ACTIVITY")}>
          Service activity
        </button>
        <button className={current === "NO_CAPABILITY_LINK" ? "active" : ""} data-testid="classify-NO_CAPABILITY_LINK"
                disabled={!reason.trim() || held === "NO_CAPABILITY_LINK"} onClick={() => set("NO_CAPABILITY_LINK")}>
          No capability link
        </button>
        <button className={!held ? "active" : ""} data-testid="classify-CLEAR"
                disabled={!reason.trim() || !held} onClick={() => set(null)}>
          Neither — clear it
        </button>
      </div>
      <input placeholder="Why? A classification without a reason is not reviewable." data-testid="classify-reason"
             value={reason} onChange={(e) => setReason(e.target.value)} />
      <p className="small muted">
        A <b>service activity</b> is sold as delivery work: the derived views drop it, so it reaches no capability and
        no offering however its Group is bridged. <b>No capability link</b> records that an item genuinely maps to
        nothing, so it is refused while the item still resolves to something.
      </p>
    </div>
  );
}

/** Retire, restore, delete — and what each of them means. */
function Removal({ siId, detail, act }:
                 { siId: string; detail: any; act: (fn: () => Promise<any>, m: (r: any) => string, gone?: boolean) => Promise<boolean> }) {
  const [reason, setReason] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [confirm, setConfirm] = useState("");
  const retired = detail.scope_item.lifecycle_status === "RETIRED";
  const blocking: any[] = detail.blocking_deletion ?? [];
  const removes = detail.removes_with_it ?? {};
  const goesWithIt = Object.entries(removes).filter(([, n]) => (n as number) > 0);

  return (
    <>
      <div className="eyebrow section">REMOVAL</div>
      <input className="removal-reason" placeholder="Why is this item being removed? Required for either."
             data-testid="removal-reason" value={reason} onChange={(e) => setReason(e.target.value)} />
      <div className="removal">
        <div className="opt">
          <div className="t">{retired ? "Restore it" : "Retire it"}</div>
          <p className="small muted">
            {retired
              ? "It returns to the catalogue, the rails and the estimate picker."
              : "It leaves the catalogue, the rails and the estimate picker at once. The row stays, so every estimate line, import match and publication event that points at it still resolves — and it can be restored."}
          </p>
          <button className={retired ? "primary" : "secondary"} data-testid={retired ? "restore-btn" : "retire-btn"}
                  disabled={!reason.trim()}
                  onClick={() => act(
                    () => api.post(`/api/admin/scope-items/${siId}/lifecycle`,
                                   { status: retired ? "PUBLISHED" : "RETIRED", reason: reason.trim() }),
                    () => retired ? `${siId} is published again.` : `${siId} is retired; it has left the catalogue and the rails.`)
                    .then((ok) => ok && setReason(""))}>
            {retired ? "Restore" : "Retire"}
          </button>
        </div>

        <div className="opt danger">
          <div className="t">Delete it permanently</div>
          {blocking.length > 0 ? (
            <div className="blocked small" data-testid="delete-blocked">
              <b>Cannot be deleted.</b>
              <ul>
                {blocking.map((b) => (
                  <li key={b.kind}>{b.count} {b.kind.replaceAll("_", " ")} — {b.because}</li>
                ))}
              </ul>
              Retire it instead: it leaves the catalogue and the rails, and what points at it still resolves.
            </div>
          ) : (
            <>
              <p className="small muted">
                The row goes, and with it{" "}
                {goesWithIt.length
                  ? goesWithIt.map(([k, n]) => `${n} ${k.replaceAll("_", " ")}`).join(", ")
                  : "no mapping rows — it has none"}
                . Nothing points at this item, so nothing breaks. What it was and why it went is recorded and cannot be
                rewritten. This is not undone by a second click.
              </p>
              {!confirming ? (
                <button className="danger-outline" data-testid="delete-open" disabled={!reason.trim()}
                        onClick={() => setConfirming(true)}>
                  Delete permanently…
                </button>
              ) : (
                <div className="confirm">
                  <input placeholder={`Type ${siId} to confirm`} data-testid="delete-confirm-input"
                         value={confirm} onChange={(e) => setConfirm(e.target.value)} />
                  <button className="danger-outline" data-testid="delete-confirm"
                          disabled={confirm.trim().toUpperCase() !== siId.toUpperCase() || !reason.trim()}
                          onClick={() => act(
                            () => api.del(`/api/admin/scope-items/${siId}`,
                                          { reason: reason.trim(), confirm_si_id: confirm.trim() }),
                            (r) => `${siId} is deleted permanently.` +
                                   (r.group_left_empty ? " Its Group now holds no items." : ""),
                            true)}>
                    Delete {siId}
                  </button>
                  <button className="secondary" onClick={() => { setConfirming(false); setConfirm(""); }}>Cancel</button>
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </>
  );
}

/** What has been deleted, and why. The record the application can write once. */
function Deletions() {
  const [data] = useLoad<any>(() => api.get("/api/admin/scope-items/deletions"), []);
  if (!data) return <div className="muted small">Loading…</div>;
  if (data.deletions.length === 0) {
    return (
      <div className="empty" data-testid="deletions-empty">
        Nothing has been deleted permanently. Removal is normally retirement, which keeps the row.
      </div>
    );
  }
  return (
    <div className="tablewrap">
      <table className="grid">
        <thead>
          <tr><th>Identifier</th><th>Template</th><th>Platform / Group</th><th>Reason</th><th>By</th><th>When</th></tr>
        </thead>
        <tbody>
          {data.deletions.map((d: any) => (
            <tr key={d.deletion_id} data-testid={`deletion-${d.si_id}`}>
              <td className="siid">{d.si_id}</td>
              <td>{d.template_name}</td>
              <td className="small muted">{d.platform_name} / {d.group_name}</td>
              <td className="small">{d.reason}</td>
              <td className="small muted">{d.deleted_by}</td>
              <td className="small muted">{new Date(d.deleted_at).toLocaleString()}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}


/** Editing a published item (PLAN.md §31.4.2): the editable fields with a
 * reason; Platform and Group are not offered — the identifier carries the
 * Platform and a Group move is a mapping decision. By default every line in a
 * revision still being built is refreshed from the edit; a frozen revision is
 * never touched, and the response says how many of each there were. */
function EditFields({ siId, item, edits, act }:
                    { siId: string; item: any; edits: any[]; act: (fn: () => Promise<any>, m: (r: any) => string) => Promise<boolean> }) {
  const [open, setOpen] = useState(false);
  const blank = (v: any) => (v === null || v === undefined ? "" : String(v));
  const initial = () => ({
    template_name: item.template_name, description: item.description ?? "", assumptions: blank(item.assumptions),
    estimating_factor: blank(item.estimating_factor), role_name: item.role_name,
    level_1_hours: blank(item.level_1_hours), level_2_hours: blank(item.level_2_hours), level_3_hours: blank(item.level_3_hours),
    scoping_guidance: blank(item.scoping_guidance), scoping_questions: blank(item.scoping_questions),
    reason: "", refresh: true,
  });
  const [form, setForm] = useState<any>(initial);
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const changed = (["template_name", "description", "assumptions", "estimating_factor", "role_name",
                    "level_1_hours", "level_2_hours", "level_3_hours", "scoping_guidance", "scoping_questions"] as const)
    .filter((k) => ["level_1_hours", "level_2_hours", "level_3_hours"].includes(k)
      ? Number(form[k]) !== Number((item as any)[k])                     // "16.0" is still 16
      : String(form[k]).trim() !== blank((item as any)[k]).trim());
  const monotonic = Number(form.level_1_hours) <= Number(form.level_2_hours) && Number(form.level_2_hours) <= Number(form.level_3_hours);
  const ready = changed.length > 0 && form.reason.trim() && monotonic && form.template_name.trim() && form.description.trim();
  const submit = () => {
    const body: any = { reason: form.reason.trim(), refresh_editable_lines: form.refresh };
    for (const k of changed) body[k] = ["level_1_hours", "level_2_hours", "level_3_hours"].includes(k) ? Number(form[k]) : (String(form[k]).trim() || null);
    void act(() => api.put(`/api/admin/scope-items/${siId}/fields`, body), (r: any) => `${siId} edited (${r.changed_fields.join(", ")}). ${r.message}`)
      .then((ok) => { if (ok) { setOpen(false); setForm({ ...initial(), reason: "" }); } });
  };
  return (
    <div className="si-edit" data-testid="si-edit">
      <div className="eyebrow section">EDIT THE ITEM</div>
      {!open ? (
        <div className="small">
          <button className="secondary compact" data-testid="si-edit-open" onClick={() => { setForm(initial()); setOpen(true); }}>Edit fields…</button>
          <span className="muted"> Platform and Group are not edited here; a Group move is a mapping decision.</span>
        </div>
      ) : (
        <div className="si-edit-form">
          <label>Template name<input data-testid="ef-template" value={form.template_name} onChange={(e) => set("template_name", e.target.value)} /></label>
          <label>Description<textarea rows={3} data-testid="ef-description" value={form.description} onChange={(e) => set("description", e.target.value)} /></label>
          <label>Assumptions <span className="muted">(blank stays blank)</span><textarea rows={2} data-testid="ef-assumptions" value={form.assumptions} onChange={(e) => set("assumptions", e.target.value)} /></label>
          <div className="three">
            <label>Role<select data-testid="ef-role" value={form.role_name} onChange={(e) => set("role_name", e.target.value)}>
              {(vocab?.roles ?? [form.role_name]).map((r: string) => <option key={r}>{r}</option>)}</select></label>
            <label>Estimating factor<input data-testid="ef-factor" list="ef-units" value={form.estimating_factor} onChange={(e) => set("estimating_factor", e.target.value)} placeholder="blank in the source" />
              <datalist id="ef-units">{["Fixed Estimate", ...(vocab?.units ?? [])].map((u: string) => <option key={u} value={u} />)}</datalist></label>
          </div>
          <div className="three">
            <label>Low hours<input type="number" min={0} step="any" data-testid="ef-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", e.target.value)} /></label>
            <label>Medium hours<input type="number" min={0} step="any" data-testid="ef-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", e.target.value)} /></label>
            <label>High hours<input type="number" min={0} step="any" data-testid="ef-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", e.target.value)} /></label>
          </div>
          {!monotonic && <div className="warn small">Low must not exceed Medium, which must not exceed High.</div>}
          <label>Scoping guidance<textarea rows={2} data-testid="ef-guidance" value={form.scoping_guidance} onChange={(e) => set("scoping_guidance", e.target.value)} /></label>
          <label>Scoping questions<textarea rows={2} data-testid="ef-questions" value={form.scoping_questions} onChange={(e) => set("scoping_questions", e.target.value)} /></label>
          <label>Why <span className="muted">(required — recorded with the edit)</span><input data-testid="ef-reason" value={form.reason} onChange={(e) => set("reason", e.target.value)} placeholder="what changed in the business, or what was wrong" /></label>
          <label className="check"><input type="checkbox" data-testid="ef-refresh" checked={form.refresh} onChange={(e) => set("refresh", e.target.checked)} />
            Refresh this item's lines in estimates still being built (DRAFT or CALCULATED). Frozen revisions are never touched.</label>
          <div className="form-foot">
            <button className="primary compact" data-testid="ef-save" disabled={!ready} onClick={submit}
                    title={changed.length === 0 ? "Nothing changed" : !form.reason.trim() ? "Say why" : undefined}>Save the edit</button>
            <button className="linklike" onClick={() => setOpen(false)}>Cancel</button>
            {changed.length > 0 && <span className="small muted">changing {changed.join(", ")}</span>}
          </div>
        </div>
      )}
      {edits.length > 0 && (
        <details className="small si-edit-history" data-testid="si-edit-history">
          <summary className="muted">{edits.length} edit{edits.length === 1 ? "" : "s"} on record</summary>
          {edits.map((e: any) => (
            <div key={e.edit_id} className="edit-row">
              <b>{new Date(e.edited_at).toLocaleString()}</b> · {e.edited_by} · {e.changed_fields.join(", ")} — “{e.reason}”
              <div className="muted">{e.lines_refreshed} line(s) in {e.revisions_refreshed} editable revision(s) refreshed; {e.lines_frozen_kept} frozen kept</div>
              <div className="muted">{e.changed_fields.map((f: string) => `${f}: ${e.before[f] ?? "blank"} → ${e.after[f] ?? "blank"}`).join(" · ")}</div>
            </div>
          ))}
        </details>
      )}
    </div>
  );
}
