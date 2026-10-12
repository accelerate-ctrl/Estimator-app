import { useEffect, useState } from "react";
import { api } from "../api";
import { FactorLabel, TIER_SHORT, serviceWords, useLoad } from "./common";
import { PAGE_SIZE, Pager, clampOffset } from "./Pager";
import TracePanel from "./TracePanel";

/** The Scope Catalogue (PLAN.md §47): the rail on the left, the search and the
 * cards on the right. Three rails — Platform (with Group), Capability (L1 then
 * L2, with the delivery and service activities beside them), Offering. Sales
 * Play is reserved and says so in the rail note. Counts are the database's
 * distinct identifiers; the interface computes nothing. */
type Rail = "platform" | "capability" | "offering";

/* The capability side's state, when it is anything but approved — printed in
 * the Sub-capability tile where the names would otherwise be. Nothing at all
 * when the linkage is approved; only an exception is worth saying out loud. */
const LINKAGE_PILL: Record<string, { label: string; cls: string } | null> = {
  APPROVED: null,
  PROPOSED: { label: "LINK PENDING REVIEW", cls: "pending" },
  STALE: { label: "LINK STALE", cls: "stale" },
  DELIVERY_SERVICE: { label: "DELIVERY / SERVICE", cls: "service" },
  NO_CAPABILITY_LINK: { label: "NO CAPABILITY LINK", cls: "quiet" },
  // the capability side says service activity while the offering side still gives it an offering (PLAN.md §36):
  // printed as a disagreement, never as a delivery service
  SERVICE_ACTIVITY: { label: "SERVICE ACTIVITY · OFFERING RAIL DISAGREES", cls: "stale" },
  NONE: { label: "NOT LINKED", cls: "quiet" },
};

/** The Primary productised offering tile: what the card establishes about
 * mapping, from the reviewed decision the list payload carries. The dot is the
 * state — teal for a productised offering of record, amber while the decision
 * is still proposed, blue-grey for a delivery service or enabling work. */
function offeringTile(item: any): { cls: string; name: string; sub: string | null; state: string | null } {
  const status = item.offering_link_status;
  const pending = ["PROPOSED", "IN_REVIEW"].includes(item.offering_link_state);
  const state = pending ? "AWAITING REVIEW" : item.offering_link_state === "REJECTED" ? "REJECTED" : null;
  if (!status) return { cls: "none", name: "No offering decision yet", sub: null, state: null };
  if (status === "PRODUCTISED") {
    const off = item.decision_offering_name ?? item.decision_offering_id;
    const dp = item.decision_data_product_offering_name;
    const cap = item.decision_capability_name;
    return { cls: pending || state ? "pending" : "record", name: off,
             sub: dp ?? (cap && cap !== off ? cap : null), state };
  }
  if (status === "DELIVERY_SERVICE") return { cls: "service", name: "Delivery service", sub: serviceWords(item.service_type), state };
  if (status === "ENABLING") return { cls: "service", name: "Enabling", sub: "platform set-up", state };
  if (status === "GAP") return { cls: "pending", name: "Not productised", sub: item.gap_candidate_offering ?? null, state };
  return { cls: "none", name: String(status), sub: null, state };
}

/** `inEstimate` is the set of SI_IDs the estimate panel is holding right now —
 * saved lines and unsaved additions alike, minus anything staged for removal.
 * The Add button reads that set rather than remembering its own clicks, so
 * discarding a draft puts the button back to "Add" along with everything else. */
export default function CatalogueBrowser({ onAdd, inEstimate }:
                                         { onAdd?: (item: any, qty: number) => void;
                                           inEstimate?: Set<string> }) {
  const [rail, setRail] = useState<Rail>("platform");
  const [platform, setPlatform] = useState<string | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [l1, setL1] = useState<string | null>(null);
  const [l2, setL2] = useState<string | null>(null);
  const [offering, setOffering] = useState<string | null>(null);
  // the fourth thing you can ask the catalogue for, and the only one that is
  // not a level of anything: work that is delivered rather than built
  const [service, setService] = useState(false);
  const [q, setQ] = useState("");
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  // THE RAW STRING, NOT A NUMBER: a controlled number input whose state is
  // Number(e.target.value) eats the decimal point as it is typed (PLAN.md §25).
  // Held as text, coerced once on Add.
  const [qty, setQty] = useState<Record<string, string>>({});

  /** The quantity in a card's box, or null when it is not a usable one.
   *  Default 1 when untouched, so Add works without visiting the box at all. */
  const quantityFor = (siId: string): number | null => {
    const raw = qty[siId];
    if (raw === undefined || raw.trim() === "") return raw === undefined ? 1 : null;
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  };
  const stepQty = (siId: string, delta: number) => {
    const cur = quantityFor(siId) ?? 1;
    const next = Math.max(1, Math.round((cur + delta) * 100) / 100);
    setQty({ ...qty, [siId]: String(next) });
  };
  const [offset, setOffset] = useState(0);

  /* THE REQUEST CARRIES THE RAIL YOU ARE ON, AND NOTHING FROM A RAIL YOU ARE NOT.
   * The API filters by one rail at a time and refuses any combination with 422
   * ONE_RAIL_AT_A_TIME. Reading the rail here, rather than trusting the state to
   * have been cleared, is deliberate (PLAN.md §25). */
  const params = new URLSearchParams();
  if (rail === "platform") {
    if (platform) params.set("platform", platform);
    if (group) params.set("group", group);
  } else if (rail === "capability") {
    if (service) params.set("delivery_service", "true");
    else if (l2) params.set("l2", l2);
    else if (l1) params.set("l1", l1);
  } else if (rail === "offering") {
    if (offering) params.set("offering", offering);
  }
  if (q) params.set("q", q);
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));
  const key = `${rail}?${params.toString()}`;

  const [loaded, , loadError] = useLoad<any>(
    () => api.get(`/api/scope-items?${params.toString()}`).then((d: any) => ({ ...d, key })),
    [rail, platform, group, l1, l2, offering, service, q, offset],
  );
  /* What is on screen is the answer to the question being asked now: the loader
   * keeps the previous answer while the next one is in flight. */
  const result = loaded && loaded.key === key ? loaded : null;
  useEffect(() => {
    if (result && offset > 0 && offset >= result.total) setOffset(clampOffset(offset, result.total));
  }, [result, offset]);

  /* changing what is being asked for goes back to the first page */
  const reset = <T,>(setter: (v: T) => void) => (v: T) => { setOffset(0); setter(v); };
  /* picking in one rail puts down whatever was picked in another */
  const clearSelections = () => {
    setPlatform(null); setGroup(null); setL1(null); setL2(null); setOffering(null); setService(false);
  };
  const pick = (apply: () => void) => { setOffset(0); clearSelections(); apply(); };

  const railNote =
    rail === "platform"
      ? "Platform is where an item lives; a Group is its feature area. Sales Play arrives in a later version."
      : rail === "capability"
        ? (service
            ? "Delivery and service activities carry hours and belong in an estimate; they deliver no capability and are not obliged to."
            : "Capability filters through L1 and L2; each item's L3 platform is its justification.")
        : "The eight productised offerings. An item is in one because a reviewer approved that it delivers one of its capabilities.";

  // where you are, in words, above the cards
  const crumb =
    rail === "platform" && platform ? <>{platform}{group && <> › <b>{group}</b></>}</>
    : rail === "capability" && service ? <>Delivery &amp; service activities</>
    : rail === "capability" && l1 ? <>Capability{l2 && <> › <b>{l2}</b></>}</>
    : rail === "offering" && offering ? <>Offering › <b>{offering}</b></>
    : null;

  return (
    <div className="catalogue-panes">
      <div className="rail">
        <div className="eyebrow quiet" style={{ marginBottom: "9px" }}>FIND SCOPE BY</div>
        <div className="segmented rail-seg" role="tablist">
          {(["platform", "capability", "offering"] as Rail[]).map((r) => (
            <button
              key={r}
              className={rail === r ? "active" : ""}
              onClick={() => pick(() => setRail(r))}
              data-testid={`rail-${r}`}
            >
              {r[0].toUpperCase() + r.slice(1)}
            </button>
          ))}
        </div>
        {rail === "platform" && (
          <PlatformRail platform={platform} group={group}
                        onPick={(p, g) => pick(() => { setPlatform(p); setGroup(g); })} />
        )}
        {rail === "capability" && (
          <CapabilityRail
            l1={l1} l2={l2} service={service}
            onPick={(a, b) => pick(() => { setL1(a); setL2(b); })}
            onPickService={(on: boolean) => pick(() => setService(on))}
          />
        )}
        {rail === "offering" && <OfferingRail offering={offering} onPick={(o) => pick(() => setOffering(o))} />}
        <div className="rail-note">{railNote}</div>
      </div>

      <div className="results-grid">
        <div className="searchrow">
          <input
            placeholder="Search scope items…"
            value={q}
            onChange={(e) => reset(setQ)(e.target.value)}
            data-testid="catalogue-search"
          />
          {q && <button className="secondary" onClick={() => reset(setQ)("")}>Clear</button>}
          <span className="countline">
            <b data-testid="distinct-count">{loadError ? "—" : result?.total ?? "…"}</b>{" "}
            <span className="muted">scope items</span>
          </span>
        </div>
        {/* A FAILED REQUEST MUST NOT LOOK LIKE AN EMPTY RESULT (PLAN.md §25). */}
        {loadError && (
          <div className="error-notice" data-testid="catalogue-error">
            {loadError.message}
            {loadError.code ? <span className="muted small"> ({loadError.code})</span> : null}
          </div>
        )}
        {crumb && <div className="crumbline">{crumb}</div>}
        {!loadError && result && (
          <Pager total={result.total} offset={offset} onOffset={setOffset} noun="scope items" testid="catalogue-pager" />
        )}
        {!loadError && result?.items.length === 0 && (
          <div className="empty">
            Nothing matches this filter. Only approved linkage reaches the Capability and Offering rails.
          </div>
        )}
        <div className="cards">
          {!loadError && result?.items.map((item: any) => {
            const linkPill = item.delivery_service_agreement === "OFFERING_ONLY"
              ? { label: "DELIVERY SERVICE · CAPABILITY RAIL DISAGREES", cls: "stale" }
              : LINKAGE_PILL[item.linkage_status as string];
            const off = offeringTile(item);
            const names: string[] = item.sub_cap_names ?? [];
            const aligned: string | null = item.aligned_sub_cap_name ?? names[0] ?? null;
            const others = aligned ? names.filter((n) => n !== aligned).length : 0;
            const traceOpen = openTrace === item.si_id;
            const added = inEstimate?.has(item.si_id) ?? false;
            const q = quantityFor(item.si_id);
            return (
              <article className={`sc-card${added ? " added" : ""}${traceOpen ? " open" : ""}`} key={item.si_id} data-testid={`card-${item.si_id}`}>
                <div className="sc-top">
                  <span className="plat">{item.platform_name}</span>
                  <span className="grp ellipsis">› {item.group_name}</span>
                  <span className="id">{item.si_id}</span>
                </div>
                <div className="sc-tiers" title="Hours by complexity tier">
                  <div><i>{TIER_SHORT[1]}</i><b>{item.level_1_hours}</b></div>
                  <div><i>{TIER_SHORT[2]}</i><b>{item.level_2_hours}</b></div>
                  <div><i>{TIER_SHORT[3]}</i><b>{item.level_3_hours}</b></div>
                </div>
                <h3 className="sc-name">{item.template_name}</h3>
                {item.description && <p className="sc-desc">{item.description}</p>}
                <div className="sc-facts">
                  <div className={`sc-fact off-${off.cls}`} data-testid={`primary-offering-${item.si_id}`}>
                    <i>Primary productised offering</i>
                    <div className="v">
                      <span className="dot" aria-hidden="true" />
                      <b className={off.cls === "none" ? "none" : undefined}>{off.name}</b>
                      {off.sub && <span className="sub ellipsis">{off.sub}</span>}
                      {off.state && <span className="state">{off.state}</span>}
                    </div>
                  </div>
                  <div className="sc-fact" data-testid={`sub-capability-${item.si_id}`}>
                    <i>Sub-capability</i>
                    <div className="v">
                      {aligned
                        ? <><span className="nm ellipsis">{aligned}</span>{others > 0 && <span className="more">+{others} more</span>}</>
                        : linkPill
                          ? <span className={`pill ${linkPill.cls}`}>{linkPill.label}</span>
                          : <span className="none">none</span>}
                      {aligned && linkPill && item.delivery_service_agreement === "OFFERING_ONLY" && (
                        <span className={`pill ${linkPill.cls}`}>{linkPill.label}</span>
                      )}
                    </div>
                  </div>
                </div>
                <div className="sc-foot">
                  <button
                    className={`sc-more${traceOpen ? " open" : ""}`}
                    onClick={() => setOpenTrace(traceOpen ? null : item.si_id)}
                    data-testid={`open-${item.si_id}`}
                  >
                    Details &amp; mapping {traceOpen ? "▾" : "▸"}
                  </button>
                  <span className="spacer" />
                  {/* what the quantity counts, and who does the work — the factor is a mode, marked when undefined */}
                  <span className="sc-meta"><FactorLabel value={item.estimating_factor} /> · {item.role_name}</span>
                  {onAdd ? (
                    added ? (
                      <button className="secondary compact" disabled data-testid={`add-${item.si_id}`} title="Already on this estimate">
                        ✓ Added
                      </button>
                    ) : (
                      <div className="sc-actions">
                        <span className="qlab">Qty</span>
                        <div className="qtystep">
                          <button className="secondary" onClick={() => stepQty(item.si_id, -1)} disabled={(q ?? 1) <= 1} aria-label="One fewer">−</button>
                          <input
                            type="number" min={0.01} step="any" inputMode="decimal"
                            value={qty[item.si_id] ?? "1"}
                            onChange={(e) => setQty({ ...qty, [item.si_id]: e.target.value })}
                            aria-label={`Quantity for ${item.si_id}`}
                          />
                          <button className="secondary" onClick={() => stepQty(item.si_id, 1)} aria-label="One more">+</button>
                        </div>
                        <button
                          className="primary compact"
                          // No silent substitution: a box holding nothing usable disables Add
                          onClick={() => { if (q !== null) onAdd(item, q); }}
                          disabled={q === null}
                          data-testid={`add-${item.si_id}`}
                        >
                          Add
                        </button>
                      </div>
                    )
                  ) : null}
                </div>
                {traceOpen && <TracePanel item={item} onClose={() => setOpenTrace(null)} />}
              </article>
            );
          })}
        </div>
        {result && result.items.length > 0 && (
          <Pager total={result.total} offset={offset} onOffset={(o) => { setOffset(o); window.scrollTo({ top: 0 }); }}
                 noun="scope items" testid="catalogue-pager-foot" />
        )}
      </div>
    </div>
  );
}

function PlatformRail({ platform, group, onPick }: { platform: string | null; group: string | null; onPick: (p: string | null, g: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  return (
    <div>
      <button className={`node ${!platform ? "active" : ""}`} onClick={() => onPick(null, null)}>
        <span>All platforms</span>
      </button>
      {data?.platforms.map((p: any) => (
        <div key={p.platform_name}>
          <button
            className={`node ${platform === p.platform_name && !group ? "active" : ""}`}
            onClick={() => onPick(platform === p.platform_name ? null : p.platform_name, null)}
            data-testid={`platform-${p.platform_name}`}
          >
            <span>{p.platform_name}</span>
            <span className="count">{p.item_count}</span>
          </button>
          {platform === p.platform_name && (
            <div className="children">
              {p.groups.map((g: any) => (
                <button
                  key={g.group_name}
                  className={`node ${group === g.group_name ? "active" : ""}`}
                  onClick={() => onPick(p.platform_name, group === g.group_name ? null : g.group_name)}
                  data-testid={`group-${g.group_name}`}
                >
                  <span>{g.group_name}</span>
                  <span className="count">{g.item_count}</span>
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

function CapabilityRail({ l1, l2, service, onPick, onPickService }:
                       { l1: string | null; l2: string | null; service: boolean;
                         onPick: (l1: string | null, l2: string | null) => void;
                         onPickService: (on: boolean) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/capabilities/l1"), []);
  const [l2s] = useLoad<any>(() => (l1 ? api.get(`/api/capabilities/l1/${l1}/l2`) : Promise.resolve(null)), [l1]);
  const ds = data?.delivery_service;
  return (
    <div className="scroll-rail">
      {/* Beside the capabilities, not inside them, and above them because an
          absence you have to scroll to find reads as an oversight. */}
      {ds && (ds.item_count > 0 || ds.awaiting_review > 0) && (
        <button
          className={`node service ${service ? "active" : ""}`}
          onClick={() => onPickService(!service)}
          title={ds.note}
          data-testid="rail-delivery-service"
        >
          <span className="ellipsis">
            <span className="id">SERVICE</span> {ds.label}
          </span>
          <span className="count">
            {ds.item_count}
            {ds.awaiting_review > 0 && <em title={`${ds.awaiting_review} awaiting review`}> +{ds.awaiting_review}</em>}
          </span>
        </button>
      )}
      {data?.l1
        .filter((r: any) => r.item_count > 0)
        .map((r: any) => (
          <div key={r.l1_key}>
            <button
              className={`node ${l1 === r.l1_key && !l2 ? "active" : ""}`}
              onClick={() => onPick(l1 === r.l1_key ? null : r.l1_key, null)}
              data-testid={`l1-${r.l1_key}`}
            >
              <span className="ellipsis">
                <span className="id">{r.l1_key}</span> {r.l1_name}
              </span>
              <span className="count">{r.item_count}</span>
            </button>
            {l1 === r.l1_key && (
              <div className="children">
                {l2s?.l2
                  .filter((s: any) => s.item_count > 0)
                  .map((s: any) => (
                    <button
                      key={s.sub_cap_id}
                      className={`node ${l2 === s.sub_cap_id ? "active" : ""}`}
                      onClick={() => onPick(r.l1_key, l2 === s.sub_cap_id ? null : s.sub_cap_id)}
                      data-testid={`l2-${s.sub_cap_id}`}
                    >
                      <span className="ellipsis">
                        <span className="id">{s.sub_cap_id}</span> {s.sub_cap_name}
                      </span>
                      <span className="count">{s.item_count}</span>
                    </button>
                  ))}
              </div>
            )}
          </div>
        ))}
      {data && data.l1.every((r: any) => r.item_count === 0) && (
        <div className="muted small">
          No bridges approved yet — the Capability rail fills as reviews approve them.
          {ds?.awaiting_review > 0 &&
            ` ${ds.awaiting_review} delivery and service activities are waiting on the same review.`}
        </div>
      )}
    </div>
  );
}

/** The Offering rail: the eight productised offerings; Data Modernization
 * drills into its data-product offerings (PLAN.md §33.4). */
function OfferingRail({ offering, onPick }: { offering: string | null; onPick: (o: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/offerings"), []);
  const dmodOpen = offering === "OFF-DMOD" || (offering?.startsWith("OFF-DMOD-") ?? false);
  const [products] = useLoad<any>(() => (dmodOpen ? api.get("/api/offerings/OFF-DMOD/data-products") : Promise.resolve(null)), [dmodOpen]);
  return (
    <div className="scroll-rail">
      {data?.offerings.map((o: any) => {
        const active = offering === o.offering_id || (o.offering_id === "OFF-DMOD" && dmodOpen);
        return (
          <div key={o.offering_id}>
            <button
              className={`node ${active ? "active" : ""}`}
              onClick={() => onPick(offering === o.offering_id ? null : o.offering_id)}
              data-testid={`offering-${o.offering_id}`}
            >
              <span className="ellipsis">{o.offering_name}</span>
              <span className="count">{o.item_count}</span>
            </button>
            {o.offering_id === "OFF-DMOD" && dmodOpen && (
              <div className="rail-children" data-testid="offering-data-products">
                {(products?.data_products ?? []).map((d: any) => (
                  <button key={d.offering_id} className={`node child ${offering === d.offering_id ? "active" : ""} ${d.estimable ? "" : "muted"}`}
                          onClick={() => onPick(offering === d.offering_id ? "OFF-DMOD" : d.offering_id)} data-testid={`offering-${d.offering_id}`}
                          title={d.estimable ? d.category : `${d.category} · not estimable yet`}>
                    <span className="ellipsis">{d.offering_name}</span>
                    <span className="count">{d.item_count}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
