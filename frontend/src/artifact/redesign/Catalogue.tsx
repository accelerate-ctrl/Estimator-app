import { useEffect, useMemo, useState } from "react";
import { api } from "../../api";
import { factorMode, useLoad } from "../../components/common";
import { LEVELS, hrs, levelName } from "./shared";

/** The scope catalogue, classified four ways, one level at a time, as cards:
 *   Platform → feature group → items
 *   Capability (L1) → sub-capability (L2) → items
 *   Offering → (Data Modernization: data-product offering) → items
 *   Delivery services → items
 * The counts and the classification are the database's (the same routes the web catalogue's rails read); the screen
 * computes nothing. A search looks across the library and lists matches flat. An item is one row: its name, how it is
 * estimated, and its Low, Medium and High hours; everything else is in Details.
 *
 * mode "add": a level button adds a line at that level (the person always chooses it). mode "browse": read-only. */

export const factorText = (f: any) => (factorMode(f) === "PER_UNIT" ? `Per unit · ${String(f).trim()}` : factorMode(f) === "FIXED" ? "Fixed estimate" : "Estimating factor not set");
export const PLATFORM_COLOURS = ["#27bbaf", "#3d81f6", "#fe9732", "#b19cd8", "#62d7b8", "#8094c0", "#1c4a4d", "#a5c6ff", "#ffcb99", "#c7d3ec", "#185f60", "#fe9732"];
const SIZES = ["Up to 8 h", "9–16 h", "Over 16 h"] as const;
const sizeOf = (m: number) => (m <= 8 ? "Up to 8 h" : m <= 16 ? "9–16 h" : "Over 16 h");
const PAGE = 30;

type By = "platform" | "capability" | "offering" | "service";
type Pick = { by: By; a?: { key: string; name: string } | null; b?: { key: string; name: string } | null };

type Props = {
  mode: "add" | "browse";
  platforms: any[];
  lines?: any[];
  editable?: boolean;
  onAdd?: (item: any, level: number) => void;
  /** add an item to the estimate; its level and quantity are chosen next, on the line */
  onPick?: (item: any) => void;
  /** the SI_IDs picked and waiting for a level */
  picked?: string[];
  onDetails: (item: any) => void;
  onLine?: (line: any) => void;
  onCustom?: () => void;
  compact?: boolean;
};

export default function Catalogue({ mode, platforms, lines = [], editable = true, onAdd, onPick, picked = [], onDetails, onLine, onCustom, compact }: Props) {
  const [pick, setPick] = useState<Pick>({ by: "platform" });
  const [q, setQ] = useState("");
  const [dq, setDq] = useState("");
  const [fOpen, setFOpen] = useState(false);
  const [counts, setCounts] = useState("");
  const [size, setSize] = useState("");
  const [shown, setShown] = useState(PAGE);
  useEffect(() => { const t = window.setTimeout(() => setDq(q.trim()), 250); return () => window.clearTimeout(t); }, [q]);

  // the classifications, as the database counts them
  const [caps] = useLoad<any>(() => (pick.by === "capability" || pick.by === "service" ? api.get("/api/capabilities/l1") : Promise.resolve(null)), [pick.by]);
  const [l2s] = useLoad<any>(() => (pick.by === "capability" && pick.a ? api.get(`/api/capabilities/l1/${pick.a.key}/l2`) : Promise.resolve(null)), [pick.by, pick.a?.key]);
  const [offs] = useLoad<any>(() => (pick.by === "offering" ? api.get("/api/offerings") : Promise.resolve(null)), [pick.by]);
  const dmod = pick.by === "offering" && pick.a?.key === "OFF-DMOD";
  const [dps] = useLoad<any>(() => (dmod ? api.get("/api/offerings/OFF-DMOD/data-products") : Promise.resolve(null)), [dmod]);

  // which items to read: one classification at a time (the API refuses a mix), or a search
  const searching = dq.length > 0;
  const itemQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (pick.by === "platform") { if (pick.a) p.set("platform", pick.a.key); if (pick.b) p.set("group", pick.b.key); if (!pick.b && !searching) return null; }
    if (pick.by === "capability") { if (pick.b) p.set("l2", pick.b.key); else if (pick.a?.key && pick.a.key.startsWith("all:")) p.set("l1", pick.a.key.slice(4)); else if (!searching) return null; }
    if (pick.by === "offering") {
      if (pick.b) p.set("offering", pick.b.key);
      else if (pick.a && (pick.a.key !== "OFF-DMOD" || pick.a.name.startsWith("All "))) p.set("offering", pick.a.key);
      else if (!searching) return null;
    }
    if (pick.by === "service") p.set("delivery_service", "true");
    if (dq) p.set("q", dq);
    p.set("limit", "500"); p.set("offset", "0");
    return p.toString();
  }, [pick, dq, searching]);
  const [found, , findError] = useLoad<any>(() => (itemQuery ? api.get(`/api/scope-items?${itemQuery}`).then((d: any) => ({ ...d, key: itemQuery })) : Promise.resolve(null)), [itemQuery]);
  useEffect(() => { setShown(PAGE); }, [itemQuery, counts, size]);
  const items: any[] = useMemo(() => (found?.items ?? []).filter((it: any) => {
    if (counts && (factorMode(it.estimating_factor) === "PER_UNIT" ? "Per unit" : "Fixed estimate") !== counts) return false;
    if (size && sizeOf(Number(it.level_2_hours ?? 0)) !== size) return false;
    return true;
  }), [found, counts, size]);
  const loadingItems = !!itemQuery && (!found || found.key !== itemQuery);
  const filters = (counts ? 1 : 0) + (size ? 1 : 0);
  const total = platforms.reduce((s, p) => s + (p.item_count ?? 0), 0);
  const inScope = (siId: string) => lines.filter((l: any) => l.si_id === siId);
  const colour = (i: number) => PLATFORM_COLOURS[i % PLATFORM_COLOURS.length];
  const go = (p: Pick) => { setPick(p); setQ(""); };

  // the cards for the level in view
  type Card = { key: string; name: string; n: number; sub: string; tag?: string; colour?: string; on: () => void; muted?: boolean };
  let cards: Card[] | null = null;
  let cardsLoading = false;
  if (!searching) {
    if (pick.by === "platform" && !pick.a) {
      cards = [...platforms].sort((x, y) => y.item_count - x.item_count).map((p, i) => ({ key: p.platform_name, name: p.platform_name, n: p.item_count, colour: colour(i),
        sub: `items in ${p.groups.length} feature ${p.groups.length === 1 ? "group" : "groups"}`,
        tag: mode === "add" ? inScopeTag(lines.filter((l: any) => l.snap_platform === p.platform_name).length) : undefined,
        on: () => go({ by: "platform", a: { key: p.platform_name, name: p.platform_name } }) }));
    } else if (pick.by === "platform" && pick.a && !pick.b) {
      const meta = platforms.find((p) => p.platform_name === pick.a!.key);
      cards = [...(meta?.groups ?? [])].sort((x: any, y: any) => y.item_count - x.item_count).map((g: any) => ({ key: g.group_name, name: g.group_name, n: g.item_count, sub: g.item_count === 1 ? "item" : "items",
        tag: mode === "add" ? inScopeTag(lines.filter((l: any) => l.snap_platform === pick.a!.key && l.snap_group === g.group_name).length) : undefined,
        on: () => go({ by: "platform", a: pick.a, b: { key: g.group_name, name: g.group_name } }) }));
    } else if (pick.by === "capability" && !pick.a) {
      cardsLoading = !caps;
      cards = (caps?.l1 ?? []).filter((r: any) => r.item_count > 0).sort((x: any, y: any) => y.item_count - x.item_count).map((r: any, i: number) => ({ key: r.l1_key, name: r.l1_name, n: r.item_count, colour: colour(i),
        sub: `items · ${r.l1_key}`, on: () => go({ by: "capability", a: { key: r.l1_key, name: r.l1_name } }) }));
    } else if (pick.by === "capability" && pick.a && !pick.a.key.startsWith("all:") && !pick.b) {
      cardsLoading = !l2s;
      cards = l2s ? [
        { key: `all:${pick.a.key}`, name: `All of ${pick.a.name}`, n: (caps?.l1 ?? []).find((r: any) => r.l1_key === pick.a!.key)?.item_count ?? 0, sub: "items at every sub-capability",
          on: () => go({ by: "capability", a: { key: `all:${pick.a!.key}`, name: pick.a!.name } }) },
        ...(l2s.l2 ?? []).filter((s: any) => s.item_count > 0).map((s: any) => ({ key: s.sub_cap_id, name: s.sub_cap_name, n: s.item_count, sub: `items · ${s.sub_cap_id}`,
          on: () => go({ by: "capability", a: pick.a, b: { key: s.sub_cap_id, name: s.sub_cap_name } }) })),
      ] : [];
    } else if (pick.by === "offering" && !pick.a) {
      cardsLoading = !offs;
      cards = [...(offs?.offerings ?? [])].sort((x: any, y: any) => y.item_count - x.item_count).map((o: any, i: number) => ({ key: o.offering_id, name: o.offering_name, n: o.item_count, colour: colour(i),
        sub: o.offering_id === "OFF-DMOD" ? "items · by data-product offering" : "items", on: () => go({ by: "offering", a: { key: o.offering_id, name: o.offering_name } }) }));
    } else if (dmod && !pick.b && !pick.a?.name.startsWith("All ")) {
      cardsLoading = !dps;
      cards = dps ? [
        { key: "all", name: "All of Data Modernization", n: (offs?.offerings ?? []).find((o: any) => o.offering_id === "OFF-DMOD")?.item_count ?? 0, sub: "items in every data product",
          on: () => go({ by: "offering", a: { key: "OFF-DMOD", name: "All of Data Modernization" } }) },
        ...(dps.data_products ?? []).map((d: any) => ({ key: d.offering_id, name: d.offering_name, n: d.item_count, sub: d.estimable ? `items · ${d.category}` : `items · ${d.category} · not estimable yet`, muted: !d.estimable,
          on: () => go({ by: "offering", a: pick.a, b: { key: d.offering_id, name: d.offering_name } }) })),
      ] : [];
    }
  }

  const crumbs: Array<{ label: string; on?: () => void }> = [];
  const BY_LABEL: Record<By, string> = { platform: "All platforms", capability: "All capabilities", offering: "All offerings", service: "Delivery services" };
  crumbs.push({ label: BY_LABEL[pick.by], on: pick.a || searching ? () => go({ by: pick.by }) : undefined });
  if (pick.a && !searching) crumbs.push({ label: pick.a.name.replace(/^All of /, ""), on: pick.b || pick.a.key.startsWith("all:") || (dmod && pick.a.name.startsWith("All ")) ? () => go({ by: pick.by, a: pick.a!.key.startsWith("all:") ? { key: pick.a!.key.slice(4), name: pick.a!.name } : dmod ? { key: "OFF-DMOD", name: "Data Modernization" } : pick.a }) : undefined });
  if (pick.b && !searching) crumbs.push({ label: pick.b.name });
  if (searching) crumbs.push({ label: `Matches for “${dq}”` });

  return (
    <div className={`zc${compact ? " compact" : ""}`} data-testid={`zc-${mode}`}>
      <div className="zc-by" role="tablist" aria-label="Classify the catalogue by">
        {([["platform", "Platform"], ["capability", "Capability"], ["offering", "Offering"], ["service", "Delivery services"]] as Array<[By, string]>).map(([k, label]) => (
          <button key={k} type="button" role="tab" aria-selected={pick.by === k} className={pick.by === k ? "on" : ""} onClick={() => go({ by: k })} data-testid={`zc-by-${k}`}>{label}</button>
        ))}
      </div>
      <div className="zc-top">
        <label className="zc-search">
          <span aria-hidden="true">⌕</span>
          <input type="search" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search the scope catalogue" data-testid="zr-search" placeholder={`Search ${total || ""} scope items`} />
          {q && <button type="button" aria-label="Clear the search" onClick={() => setQ("")}>×</button>}
        </label>
        <button type="button" className={`zc-fbtn${fOpen || filters ? " on" : ""}`} onClick={() => setFOpen(!fOpen)} aria-expanded={fOpen} data-testid="zr-filters">Filters{filters ? ` · ${filters}` : ""}</button>
        {mode === "add" && onCustom && <button type="button" className="zc-custom" onClick={onCustom} disabled={!editable} data-testid="zr-open-custom">+ Custom line</button>}
      </div>
      <div className={`exp${fOpen ? " open" : ""}`}><div>
        <div className="zc-filters">
          <div><span>Estimated</span>{["Fixed estimate", "Per unit"].map((x) => <button key={x} type="button" className={counts === x ? "on" : ""} aria-pressed={counts === x} onClick={() => setCounts(counts === x ? "" : x)} tabIndex={fOpen ? 0 : -1}>{x}</button>)}</div>
          <div><span>Medium-level hours</span>{SIZES.map((x) => <button key={x} type="button" className={size === x ? "on" : ""} aria-pressed={size === x} onClick={() => setSize(size === x ? "" : x)} tabIndex={fOpen ? 0 : -1}>{x}</button>)}</div>
          {filters > 0 && <button type="button" className="clr" onClick={() => { setCounts(""); setSize(""); }} tabIndex={fOpen ? 0 : -1}>Clear</button>}
        </div>
      </div></div>
      <nav className="zc-crumbs" aria-label="Where you are in the catalogue">
        {crumbs.map((c, i) => (
          <span key={i} className="cr">{i > 0 && <span className="sep">›</span>}{c.on ? <button type="button" onClick={c.on}>{c.label}</button> : <span className="here">{c.label}</span>}</span>
        ))}
        {pick.by === "service" && caps?.delivery_service?.note && <span className="note">{caps.delivery_service.note}</span>}
      </nav>

      <div className="zc-body">
        {cards && (
          <div className="zc-cards" key={`${pick.by}-${pick.a?.key ?? ""}`}>
            {cardsLoading && <p className="zc-note"><i className="dot" /> Reading the catalogue…</p>}
            {!cardsLoading && cards.length === 0 && <p className="zc-note">Nothing is classified here yet.</p>}
            {cards.map((c, i) => (
              <button key={c.key} type="button" className={`zc-card card in${c.muted ? " muted" : ""}`} style={{ animationDelay: `${Math.min(i, 12) * 25}ms` }} onClick={c.on} data-testid={`zc-card-${c.key}`}>
                <span className="t">{c.colour && <i style={{ background: c.colour }} />}<b>{c.name}</b></span>
                <span className="n">{c.n}</span>
                <span className="s">{c.sub}</span>
                {c.tag && <span className="tag">{c.tag}</span>}
              </button>
            ))}
          </div>
        )}

        {itemQuery && (
          <div className="zc-items" key={`items-${itemQuery}`}>
            {findError && <p className="zc-note err">{findError.message}</p>}
            {loadingItems && <p className="zc-note"><i className="dot" /> Reading the catalogue…</p>}
            {!loadingItems && !findError && items.length === 0 && (
              <p className="zc-note">Nothing matches{dq ? ` “${dq}”` : ""}.{mode === "add" && onCustom && <> Not in the catalogue? Add a <button type="button" className="lk" onClick={onCustom}>custom line</button>.</>}</p>
            )}
            {!loadingItems && items.length > 0 && <p className="zc-count">{items.length} {items.length === 1 ? "item" : "items"}{found && items.length !== found.items.length ? ` (filtered from ${found.items.length})` : ""}{mode === "add" ? (onPick ? " · press + Add, then choose its tier and quantity on the line" : " · choose a level to add one") : ""}</p>}
            {!loadingItems && items.slice(0, shown).map((it: any, i: number) => {
              const mine = inScope(it.si_id);
              return (
                <div key={it.si_id} className={`zc-item in${mine.length ? " has" : ""}`} style={{ animationDelay: `${Math.min(i, 12) * 18}ms` }} data-testid={`zr-item-${it.si_id}`}>
                  <button type="button" className="nm" onClick={() => onDetails(it)} title="See everything about this item">
                    <b>{it.template_name}</b>
                    <small>{searching || pick.by !== "platform" ? `${it.platform_name} · ${it.group_name} · ` : ""}{factorText(it.estimating_factor)}</small>
                    {it.description && <span className="desc">{it.description}</span>}
                  </button>
                  {mode === "add" && onPick && picked.includes(it.si_id) ? (
                    <span className="picked" title="Choose its complexity tier on the line">In the lines · choose a tier</span>
                  ) : mode === "add" && onPick && mine.length === 0 ? (
                    <button type="button" className="plus" disabled={!editable} onClick={() => onPick(it)} aria-label={`Add ${it.template_name} to the estimate`} data-testid={`zr-pick-${it.si_id}`}>+ Add</button>
                  ) : mode === "add" && mine.length > 0 ? (
                    <button type="button" className="inscope" onClick={() => onLine?.(mine[0])} title="Show the line">
                      ✓ In scope at {levelName(mine[0].selected_complexity)}{Number(mine[0].quantity) !== 1 ? ` × ${hrs(mine[0].quantity)}` : ""}{mine.length > 1 ? ` · ${mine.length} lines` : ""}
                    </button>
                  ) : (
                    <span className="lv" role="group" aria-label={mode === "add" ? `Add ${it.template_name} at a level` : "Hours by level"}>
                      {LEVELS.map((lv) => mode === "add"
                        ? <button key={lv.n} type="button" disabled={!editable || it[lv.key] == null} onClick={() => onAdd?.(it, lv.n)} title={`Add at ${lv.short}`} data-testid={`zr-add-${it.si_id}-${lv.n}`}><small>{lv.short}</small>{hrs(it[lv.key])} h</button>
                        : <span key={lv.n}><small>{lv.short}</small>{hrs(it[lv.key])} h</span>)}
                    </span>
                  )}
                  <button type="button" className="info" onClick={() => onDetails(it)} data-testid={`zr-details-${it.si_id}`}>Details</button>
                </div>
              );
            })}
            {!loadingItems && items.length > shown && <button type="button" className="zc-more" onClick={() => setShown(shown + PAGE)}>Show {Math.min(PAGE, items.length - shown)} more</button>}
          </div>
        )}
      </div>
    </div>
  );
}

function inScopeTag(n: number) { return n ? `${n} in scope` : undefined; }
