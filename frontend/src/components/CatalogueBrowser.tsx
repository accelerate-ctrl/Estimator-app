import { useEffect, useState } from "react";
import { api } from "../api";
import { FactorLabel, TIER_SHORT, useLoad } from "./common";
import { PAGE_SIZE, Pager, clampOffset } from "./Pager";
import TracePanel from "./TracePanel";

/** The Scope Catalogue in the prototype's build layout: the facets and the
 * rail on the left, the search and the item cards on the right, and each
 * card's traceability opening inside the card itself. Four rails — Platform
 * (with Group), Capability (L1 then L2), Offering, and Sales Play (reserved).
 * Counts are the database's distinct identifiers; the interface computes
 * nothing. */
type Rail = "platform" | "capability" | "offering" | "salesplay";

/* the small pill the prototype puts on a card: nothing at all when the item's
 * linkage is approved — only an exception is worth saying out loud */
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
  // THE RAW STRING, NOT A NUMBER. These are controlled inputs whose state was
  // replaced on every keystroke with Number(e.target.value), so React wrote the
  // coerced value straight back into the field — and the HTML value-sanitization
  // algorithm returns "" for an intermediate string like "2.", which meant the
  // decimal point was swallowed as it was typed. The comment below promises
  // 2.5 integrations and the column is numeric(10,2); the field would not let
  // anyone type it (PLAN.md §25). Held as text, coerced once on Add.
  const [qty, setQty] = useState<Record<string, string>>({});

  /** The quantity in a card's box, or null when it is not a usable one.
   *  Default 1 when untouched, so Add works without visiting the box at all. */
  const quantityFor = (siId: string): number | null => {
    const raw = qty[siId];
    if (raw === undefined || raw.trim() === "") return raw === undefined ? 1 : null;
    const n = Number(raw);
    return Number.isFinite(n) && n > 0 ? n : null;
  };
  // a page at a time, with a way back and a position: the prototype showed 40
  // and offered the rest, which had no way back and looked complete when it
  // was not. Fifty per page, the same control as every other list.
  const [offset, setOffset] = useState(0);

  /* THE REQUEST CARRIES THE RAIL YOU ARE ON, AND NOTHING FROM A RAIL YOU ARE NOT.
   *
   * The API filters by one rail at a time and refuses any combination with 422
   * ONE_RAIL_AT_A_TIME — the rails are different questions, and an item set that
   * answered two of them at once would answer neither. This used to build the
   * query from every piece of state at once, so picking a Platform and then
   * switching to Capability sent both, and every request after that was refused.
   * With the error swallowed (see below) the previous rail's cards simply stayed
   * on screen — which is exactly what "the capability filter does nothing" looked
   * like from the outside.
   *
   * Reading the rail here, rather than trusting the state to have been cleared,
   * is deliberate: it is one place, it sits next to the rule it enforces, and it
   * cannot be defeated by a later change somewhere else. Clearing on switch is
   * still done below — that is about a rail not showing a stale selection — but
   * the request no longer depends on it having happened. */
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
    () => (rail === "salesplay"
      ? Promise.resolve(null)
      : api.get(`/api/scope-items?${params.toString()}`).then((d: any) => ({ ...d, key }))),
    [rail, platform, group, l1, l2, offering, service, q, offset],
  );
  /* What is on screen is the answer to the question being asked now. The loader
   * keeps the previous answer while the next one is in flight, so without this
   * a freshly picked Offering showed the last rail's cards and pager as if they
   * were its own — and paging through them ran past the end of a list that had
   * not arrived yet. */
  const result = loaded && loaded.key === key ? loaded : null;
  useEffect(() => {
    if (result && offset > 0 && offset >= result.total) setOffset(clampOffset(offset, result.total));
  }, [result, offset]);

  /* changing what is being asked for goes back to the first page */
  const reset = <T,>(setter: (v: T) => void) => (v: T) => { setOffset(0); setter(v); };

  /* Picking in one rail puts down whatever was picked in another. Without this
   * the rail you left keeps its selection lit, which reads as two filters in
   * force at once — and it is what fed the two-rail request above. */
  const clearSelections = () => {
    setPlatform(null); setGroup(null); setL1(null); setL2(null); setOffering(null); setService(false);
  };
  const pick = (apply: () => void) => { setOffset(0); clearSelections(); apply(); };

  const railNote =
    rail === "platform"
      ? "Platform is the catalogue L3 level; a Group is its L4 feature area."
      : rail === "capability"
        ? (service
            ? "Delivery and service activities carry hours and belong in an estimate; they deliver no capability and are not obliged to."
            : "Capability filters through L1 and L2; each item's L3 platform is its justification.")
        : rail === "offering"
          ? "The eight Productised Offerings. An item is in one because a reviewer approved that it delivers one of its capabilities."
          : "Sales Play is reserved and not developed in version 1.";

  return (
    <div className="catalogue-panes">
      <div className="rail">
        <div className="eyebrow quiet" style={{ marginBottom: "9px" }}>FIND SCOPE BY</div>
        <div className="segmented" role="tablist">
          {(["platform", "capability", "offering", "salesplay"] as Rail[]).map((r) => (
            <button
              key={r}
              className={rail === r ? "active" : ""}
              disabled={r === "salesplay"}
              onClick={() => pick(() => setRail(r))}
              data-testid={`rail-${r}`}
            >
              {r === "salesplay" ? "Sales Play" : r[0].toUpperCase() + r.slice(1)}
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
        {rail === "salesplay" && (
          <div className="reserved-note" data-testid="salesplay-reserved">
            <span className="pill quiet">RESERVED</span>
            <p className="muted small">Sales Play definitions arrive in a later version; nothing is invented here.</p>
          </div>
        )}
        <div className="rail-note">{railNote}</div>
      </div>

      <div className="results-grid">
        <div className="searchrow">
          <input
            placeholder="Search template name, description, guidance, questions"
            value={q}
            onChange={(e) => reset(setQ)(e.target.value)}
            data-testid="catalogue-search"
          />
          {q && <button className="secondary" onClick={() => reset(setQ)("")}>Clear</button>}
        </div>
        {rail !== "salesplay" && (
          <>
            {/* A FAILED REQUEST MUST NOT LOOK LIKE AN EMPTY RESULT.
                useLoad keeps the last good data when a request fails, which is
                right for a flicker and wrong for a refusal: the previous rail's
                cards stayed on screen and the filter appeared to do nothing. The
                one it hid was ONE_RAIL_AT_A_TIME, which is now impossible to
                send — so if this ever renders again it is a new fault, and it
                will say so instead of lying quietly. */}
            {loadError && (
              <div className="error-notice" data-testid="catalogue-error">
                {loadError.message}
                {loadError.code ? <span className="muted small"> ({loadError.code})</span> : null}
              </div>
            )}
            <div className="countline">
              <b data-testid="distinct-count">{loadError ? "—" : result?.total ?? "…"}</b>{" "}
              <span className="muted">distinct Scope Items</span>
            </div>
            {!loadError && result && (
              <Pager total={result.total} offset={offset} onOffset={setOffset} noun="Scope Items" testid="catalogue-pager" />
            )}
            {!loadError && result?.items.length === 0 && (
              <div className="empty">
                Nothing matches this filter. Only approved linkage reaches the Capability and Offering rails.
              </div>
            )}
            {!loadError && result?.items.map((item: any) => {
              const pill = item.delivery_service_agreement === "OFFERING_ONLY"
                ? { label: "DELIVERY SERVICE · CAPABILITY RAIL DISAGREES", cls: "stale" }
                : LINKAGE_PILL[item.linkage_status as string];
              const traceOpen = openTrace === item.si_id;
              return (
                <div className="item-card" key={item.si_id} data-testid={`card-${item.si_id}`}>
                  <div className="body">
                    <div className="main">
                      <div className="titleline">
                        <span className="siid">{item.si_id}</span>
                        <span className="nm">{item.template_name}</span>
                        {pill && <span className={`pill ${pill.cls}`}>{pill.label}</span>}
                      </div>
                      <div className="meta">
                        {item.platform_name} / {item.group_name} · {item.role_name} ·{" "}
                        <span className="factor">
                          <FactorLabel value={item.estimating_factor} />
                        </span>
                      </div>
                      {item.description && <div className="desc">{item.description}</div>}
                      <button
                        className="tracetoggle"
                        onClick={() => setOpenTrace(traceOpen ? null : item.si_id)}
                        data-testid={`open-${item.si_id}`}
                      >
                        {traceOpen ? "▾" : "▸"} Traceability · {(item.sub_cap_ids?.length ?? 0)} sub-capabilities ·{" "}
                        {(item.offering_ids?.length ?? 0)} offerings
                      </button>
                    </div>
                    <div className="side">
                      {/* complexity tiers, not catalogue levels: this card sits
                          beside a rail whose L1/L2/L3 mean capability, sub-
                          capability and platform */}
                      <div className="chips" title="Hours by complexity tier">
                        <span className="chip"><i>{TIER_SHORT[1]}</i> {item.level_1_hours}</span>
                        <span className="chip"><i>{TIER_SHORT[2]}</i> {item.level_2_hours}</span>
                        <span className="chip"><i>{TIER_SHORT[3]}</i> {item.level_3_hours}</span>
                      </div>
                      {onAdd && (
                        <>
                          <button
                            className={inEstimate?.has(item.si_id) ? "secondary" : "primary compact"}
                            // No silent substitution. This used to fall back to
                            // 1 when the box held anything unusable, so clearing
                            // the box and pressing Add gave a line of quantity 1
                            // while the field on screen read 0 — neither number
                            // being the one that was asked for.
                            onClick={() => { const q = quantityFor(item.si_id); if (q !== null) onAdd(item, q); }}
                            disabled={inEstimate?.has(item.si_id) || quantityFor(item.si_id) === null}
                            data-testid={`add-${item.si_id}`}
                            title={inEstimate?.has(item.si_id) ? "Already on this estimate" : undefined}
                          >
                            {inEstimate?.has(item.si_id) ? "Added" : "Add"}
                          </button>
                          <div className="qtyrow">
                            <span className="lbl">QTY</span>
                            {/* half a day of configuration, 2.5 integrations: the
                                column is numeric(10,2) and always has been */}
                            <input
                              type="number"
                              min={0.01}
                              step="any"
                              inputMode="decimal"
                              value={qty[item.si_id] ?? "1"}
                              onChange={(e) => setQty({ ...qty, [item.si_id]: e.target.value })}
                              aria-label={`Quantity for ${item.si_id}`}
                            />
                          </div>
                        </>
                      )}
                    </div>
                  </div>
                  {traceOpen && (
                    <div className="tracewrap">
                      <TracePanel siId={item.si_id} onClose={() => setOpenTrace(null)} />
                    </div>
                  )}
                </div>
              );
            })}
            {result && result.items.length > 0 && (
              <Pager total={result.total} offset={offset} onOffset={(o) => { setOffset(o); window.scrollTo({ top: 0 }); }}
                     noun="Scope Items" testid="catalogue-pager-foot" />
            )}
          </>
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
 * drills into its twenty-one data-product offerings (PLAN.md §33.4). Picking
 * a data product narrows the rail to the items that build it. */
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
