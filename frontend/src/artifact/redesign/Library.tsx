import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../../api";
import type { Me } from "../../App";
import { useLoad } from "../../components/common";
import Catalogue from "./Catalogue";
import { ItemDetails } from "./Studio";

/** The Scope catalogue page: the same one-level-at-a-time browser the estimate uses, read-only. An item's record opens
 * in the details drawer; adding happens inside an estimate. */
export default function Library({ me: _me }: { me: Me }) {
  const nav = useNavigate();
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [item, setItem] = useState<any>(null);
  const list: any[] = platforms?.platforms ?? [];
  const total = list.reduce((s, p) => s + (p.item_count ?? 0), 0);
  return (
    <div className="zr" data-testid="zr-library">
      <section className="zr-dark">
        <div className="zw-hero in">
          <span className="eb">Scope catalogue</span>
          <h1>{total ? `${total} scope items` : "The scope items"} Zennify knows how to deliver</h1>
          <p>Browse by platform, capability, offering or delivery service, or search. Each item shows its hours at Low, Medium and High; Details has the rest. To scope an estimate, start one from My estimates.</p>
          <span><button type="button" className="b pri" onClick={() => nav("/?new=1")}>+ New estimate</button></span>
        </div>
      </section>
      <main className="zw-libmain">
        <section className="zw-pane in">
          {platforms ? <Catalogue mode="browse" platforms={list} onDetails={setItem} /> : <p className="zc-note"><i className="dot" /> Reading the catalogue…</p>}
        </section>
      </main>
      {item && <ItemDetails item={item} editable={false} inScope={[]} browse onClose={() => setItem(null)} onAdd={() => {}} />}
    </div>
  );
}
