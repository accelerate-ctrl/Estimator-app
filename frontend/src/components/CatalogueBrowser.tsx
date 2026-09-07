import { useState } from "react";
import { api } from "../api";
import { TIER_SHORT, useLoad } from "./common";
import { PAGE_SIZE, Pager } from "./Pager";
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
  NO_CAPABILITY_LINK: { label: "NO CAPABILITY LINK", cls: "quiet" },
  SERVICE_ACTIVITY: { label: "SERVICE ACTIVITY", cls: "quiet" },
  NONE: { label: "NOT LINKED", cls: "quiet" },
};

export default function CatalogueBrowser({ onAdd, inCart }: {
  onAdd?: (item: any, qty: number) => void;
  /** the identifiers already on the estimate: "Added" follows the cart, not a
      click that happened once in this session */
  inCart?: Set<string>;
}) {
  const [rail, setRail] = useState<Rail>("platform");
  const [platform, setPlatform] = useState<string | null>(null);
  const [group, setGroup] = useState<string | null>(null);
  const [l1, setL1] = useState<string | null>(null);
  const [l2, setL2] = useState<string | null>(null);
  const [offering, setOffering] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [openTrace, setOpenTrace] = useState<string | null>(null);
  const [qty, setQty] = useState<Record<string, number>>({});
  // a page at a time, with a way back and a position: the prototype showed 40
  // and offered the rest, which had no way back and looked complete when it
  // was not. Fifty per page, the same control as every other list.
  const [offset, setOffset] = useState(0);

  const params = new URLSearchParams();
  params.set("rail", rail);
  if (platform) params.set("platform", platform);
  if (group) params.set("group", group);
  if (l2) params.set("l2", l2);
  else if (l1) params.set("l1", l1);
  if (offering) params.set("offering", offering);
  if (q) params.set("q", q);
  params.set("limit", String(PAGE_SIZE));
  params.set("offset", String(offset));

  const [result] = useLoad<any>(
    () => (rail === "salesplay" ? Promise.resolve(null) : api.get(`/api/scope-items?${params.toString()}`)),
    [rail, platform, group, l1, l2, offering, q, offset],
  );

  /* changing what is being asked for goes back to the first page */
  const reset = <T,>(setter: (v: T) => void) => (v: T) => { setOffset(0); setter(v); };

  const railNote =
    rail === "platform"
      ? "Platform is the catalogue L3 level; a Group is its L4 feature area."
      : rail === "capability"
        ? "Capability filters through L1 and L2; each item's L3 platform is its justification."
        : rail === "offering"
          ? "An offering reaches every item whose sub-capabilities the catalogue maps to it."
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
              onClick={() => reset(setRail)(r)}
              data-testid={`rail-${r}`}
            >
              {r === "salesplay" ? "Sales Play" : r[0].toUpperCase() + r.slice(1)}
            </button>
          ))}
        </div>
        {rail === "platform" && (
          <PlatformRail platform={platform} group={group} onPick={(p, g) => (reset(setPlatform)(p), reset(setGroup)(g))} />
        )}
        {rail === "capability" && <CapabilityRail l1={l1} l2={l2} onPick={(a, b) => (reset(setL1)(a), reset(setL2)(b))} />}
        {rail === "offering" && <OfferingRail offering={offering} onPick={reset(setOffering)} />}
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
            <div className="countline">
              <b data-testid="distinct-count">{result?.total ?? "…"}</b>{" "}
              <span className="muted">distinct Scope Items</span>
            </div>
            {result && <Pager total={result.total} offset={offset} onOffset={setOffset} noun="Scope Items" testid="catalogue-pager" />}
            {result?.items.length === 0 && (
              <div className="empty">
                Nothing matches this filter. Only approved linkage reaches the Capability and Offering rails.
              </div>
            )}
            {result?.items.map((item: any) => {
              const pill = LINKAGE_PILL[item.linkage_status as string];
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
                          {item.estimating_factor ?? <span className="blank-marker">factor blank</span>}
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
                            className={inCart?.has(item.si_id) ? "secondary" : "primary compact"}
                            onClick={() => onAdd(item, qty[item.si_id] ?? 1)}
                            data-testid={`add-${item.si_id}`}
                            title={inCart?.has(item.si_id) ? "Already on this estimate — adds another line" : undefined}
                          >
                            {inCart?.has(item.si_id) ? "Added · add again" : "Add"}
                          </button>
                          <div className="qtyrow">
                            <span className="lbl">QTY</span>
                            <input
                              type="number"
                              min={1}
                              value={qty[item.si_id] ?? 1}
                              onChange={(e) => setQty({ ...qty, [item.si_id]: Number(e.target.value) })}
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

function CapabilityRail({ l1, l2, onPick }: { l1: string | null; l2: string | null; onPick: (l1: string | null, l2: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/capabilities/l1"), []);
  const [l2s] = useLoad<any>(() => (l1 ? api.get(`/api/capabilities/l1/${l1}/l2`) : Promise.resolve(null)), [l1]);
  return (
    <div className="scroll-rail">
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
        <div className="muted small">No bridges approved yet — the Capability rail fills as reviews approve them.</div>
      )}
    </div>
  );
}

function OfferingRail({ offering, onPick }: { offering: string | null; onPick: (o: string | null) => void }) {
  const [data] = useLoad<any>(() => api.get("/api/offerings"), []);
  return (
    <div className="scroll-rail">
      {data?.offerings.map((o: any) => (
        <button
          key={o.offering_id}
          className={`node ${offering === o.offering_id ? "active" : ""}`}
          onClick={() => onPick(offering === o.offering_id ? null : o.offering_id)}
          data-testid={`offering-${o.offering_id}`}
        >
          <span className="ellipsis">{o.offering_name}</span>
          <span className="count">{o.item_count}</span>
        </button>
      ))}
    </div>
  );
}
