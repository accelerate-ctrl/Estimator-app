/* Where estimates are saved.
 *
 * Three places, tried in this order, behind one interface (init, subscribe, put, remove):
 *
 *   1. "Google Cloud": the Estimator's own Cloud SQL database, through the viewer's "Estimator app"
 *      connector (tools list/save/delete_prototype_estimate). Used when the connector offers them.
 *   2. "Claude storage": this artifact's own document store, private to each person.
 *   3. "this browser": localStorage, when neither is available (for example a local preview).
 *
 * An estimate is saved whole, as one JSON document, under the person who made it.
 */
(function (root) {
  "use strict";
  const SERVER = "Estimator app";
  const listeners = new Set();
  let docs = new Map();
  const emit = () => listeners.forEach((f) => f(Array.from(docs.values())));
  const setAll = (list) => { docs = new Map(list.map((d) => [d.id, d])); emit(); };

  const Store = {
    kind: "starting", label: "…", error: "",
    subscribe(fn) { listeners.add(fn); fn(Array.from(docs.values())); return () => listeners.delete(fn); },
    all: () => Array.from(docs.values()),
    get: (id) => docs.get(id) || null,
    // while a write is on its way, a list read from before it must not put the old copy back
    async put(doc) { docs.set(doc.id, doc); emit(); this._busy = (this._busy || 0) + 1; try { await this._put(doc); } finally { this._busy--; } },
    async remove(id) { docs.delete(id); emit(); this._busy = (this._busy || 0) + 1; try { await this._remove(id); } finally { this._busy--; } },

    async init() {
      const claude = root.claude && root.claude.use ? root.claude : null;
      const mcp = claude ? await claude.use("mcp") : null;
      if (mcp && await this._tryCloud(mcp)) return;
      const db = claude ? await claude.use("db") : null;
      const user = claude ? await claude.use("user") : null;
      const uid = user ? await user.id() : null;
      if (db && uid) return this._useClaude(db, uid);
      this._useBrowser();
    },

    /* 1. Google Cloud, through the connector */
    async _tryCloud(mcp) {
      try {
        const first = await mcp.callTool(SERVER, "list_prototype_estimates", {}, { cache: false });
        const read = (r) => ((r && r.payload && r.payload.estimates) || []).map((e) => e.body).filter(Boolean);
        setAll(read(first));
        this.kind = "cloud"; this.label = "Google Cloud (Estimator database)";
        this._put = async (doc) => { await mcp.callTool(SERVER, "save_prototype_estimate", { doc_id: doc.id, body: doc }, { cache: false }); };
        this._remove = async (id) => { await mcp.callTool(SERVER, "delete_prototype_estimate", { doc_id: id }, { cache: false }); };
        // other devices and other sessions: read the list again every 30 seconds while the page is visible
        mcp.watchTool(SERVER, "list_prototype_estimates", {}, (ev) => {
          if (ev.type === "data" && !this._busy) setAll(read(ev.result));
        }, { refetchInterval: 30000 });
        return true;
      } catch (e) {
        this.error = (e && e.code) || "unavailable";   // not offered yet, or no connector: use the next place
        return false;
      }
    },

    /* 2. Claude storage: one document per estimate under the person's private path */
    _useClaude(db, uid) {
      const col = db.collection("data/users/" + uid);
      this.kind = "claude"; this.label = "Claude storage";
      const key = (id) => "est_" + String(id).replace(/[^A-Za-z0-9_.~:@+-]/g, "_");
      this._put = (doc) => col.doc(key(doc.id)).set(JSON.parse(JSON.stringify(doc)));
      this._remove = (id) => col.doc(key(id)).delete();
      col.onSnapshot((snap) => {
        if (snap.metadata && snap.metadata.hasPendingWrites) return;
        setAll(snap.docs.map((d) => JSON.parse(JSON.stringify(d.data()))).filter((d) => d && d.id));
      }, (err) => { this.error = err && err.code; });
    },

    /* 3. This browser only */
    _useBrowser() {
      this.kind = "browser"; this.label = "this browser only";
      const KEY = "estimator-prototype";
      const write = () => { try { localStorage.setItem(KEY, JSON.stringify(Array.from(docs.values()))); } catch (_) {} };
      try { setAll(JSON.parse(localStorage.getItem(KEY) || "[]")); } catch (_) { setAll([]); }
      this._put = async () => write();
      this._remove = async () => write();
    },
  };
  root.EstimatorStore = Store;
})(window);
