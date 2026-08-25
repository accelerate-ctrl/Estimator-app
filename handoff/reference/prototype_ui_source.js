
class Component extends DCLogic {
  state = {
    ready: false, screen: "login", user: null, libCustom: [], index: [],
    meta: { id: null, name: "", client: "" }, cart: [], dirty: false, savedAt: null,
    settings: { complexity: "Medium", size: "Medium", risk: "Medium", newLogo: "No", location: "Onshore" },
    result: null, settingsOpen: false, notice: "",
    authStep: "landing", authEmail: "", authErr: "",
    dim: "platform", plat: null, group: null, capL1: null, cap: null, off: null, q: "", openLine: null, openTrace: null, shown: 40,
    customOpen: false, gsimOpen: false, cardQty: {},
    cf: { name: "", group: "", platform: "", role: "Consultant", factorType: "Fixed Estimate", unit: "", qty: 1, hours: "", assumptions: "" },
    gf: { name: "", platform: "", group: "", description: "", assumptions: "", factorType: "Fixed Estimate", unit: "", role: "Consultant", h1: "", h2: "", h3: "", alsoCart: true, svc: 0, subs: [], scq: "" },
  };
  fileRef = React.createRef();
  fileRefHome = React.createRef();
  ROLES = ["Consultant", "Developer", "Solution Architect", "Data Architect", "Data Migration Consultant", "Mulesoft Developer", "Change Management Consultant"];
  PHASE_COLORS = { "Pre-Kickoff": "#9fb6b7", Discovery: "#567a7c", "Sprint 0": "#2f6366", Build: "#185f60", UAT: "#c76b12", Training: "#3d81f6", "Go Live": "#b03a3a", "Post Go-Live": "#8094c0" };

  componentDidMount() {
    const s = { ...this.state.settings };
    if (this.props.defaultComplexity) s.complexity = this.props.defaultComplexity;
    if (this.props.defaultSize) s.size = this.props.defaultSize;
    if (this.props.defaultLocation) s.location = this.props.defaultLocation;
    this.setState({ settings: s });
    this.tick();
  }
  tick = () => {
    if (window.EST && window.XLSX) { this.setState({ ready: true }); this.loadLib(); }
    else setTimeout(this.tick, 60);
  };
  store() {
    if (window.storage) return window.storage;
    if (!this._mem) {
      const m = new Map();
      this._mem = { get: async (k) => (m.has(k) ? { value: m.get(k) } : null), set: async (k, v) => { m.set(k, v); }, delete: async (k) => { m.delete(k); } };
    }
    return this._mem;
  }
  async loadLib() { try { const r = await this.store().get("lib-custom", true); if (r) this.setState({ libCustom: JSON.parse(r.value).map(window.EST.normLib) }); } catch (e) {} }
  async loadIndex(u) { try { const r = await this.store().get("idx:" + u); this.setState({ index: r ? JSON.parse(r.value) : [] }); } catch (e) { this.setState({ index: [] }); } }

  allItems() { const E = window.EST; return E ? [...E.DATA.items, ...this.state.libCustom] : []; }
  lh(l) { return window.EST.lineHours(l); }

  /* ---- auth (mocked Google, Zennify workspace only) ---- */
  signIn = (email) => {
    const key = String(email || "").trim().toLowerCase();
    if (!key) { this.setState({ authErr: "Enter a Google account email." }); return; }
    if (!/^[a-z0-9._%+-]+@zennify\.com$/.test(key)) {
      this.setState({ authErr: "This workspace is restricted to Zennify accounts. Sign in with your @zennify.com email." });
      return;
    }
    this.setState({ user: key, authErr: "", notice: "", authEmail: "", authStep: "landing", screen: "home" });
    this.loadIndex(key);
  };

  /* ---- persistence (identical keys and payloads) ---- */
  async saveEstimate(silent, withResult) {
    const { meta, cart, settings, index, user, result } = this.state;
    if (!meta.name.trim()) { if (!silent) this.setState({ notice: "Name the estimate before saving." }); return false; }
    const E = window.EST;
    const id = meta.id || E.uid();
    const rec = { id, name: meta.name.trim(), client: meta.client.trim(), owner: user, updated: new Date().toISOString(), cart, settings, result: withResult !== undefined ? withResult : result };
    try {
      await this.store().set("est:" + user + ":" + id, JSON.stringify(rec));
      const idx = index.filter((e) => e.id !== id);
      const hours = cart.reduce((s, l) => s + this.lh(l), 0);
      idx.unshift({ id, name: rec.name, client: rec.client, updated: rec.updated, lines: cart.length, hours });
      await this.store().set("idx:" + user, JSON.stringify(idx));
      this.setState({ index: idx, meta: { ...meta, id }, savedAt: new Date(), dirty: false });
      this.logDataset(rec);
      return true;
    } catch (e) { this.setState({ notice: "Save failed — storage unavailable." }); return false; }
  }
  async openEstimate(id) {
    try {
      const r = await this.store().get("est:" + this.state.user + ":" + id);
      if (!r) return;
      const rec = JSON.parse(r.value);
      this.setState({ meta: { id: rec.id, name: rec.name, client: rec.client }, cart: rec.cart || [],
        settings: rec.settings || this.state.settings, screen: "build", dirty: false,
        savedAt: new Date(rec.updated), result: rec.result || null, notice: "" });
    } catch (e) { this.setState({ notice: "Could not open that estimate." }); }
  }
  async deleteEstimate(id) {
    try { await this.store().delete("est:" + this.state.user + ":" + id); } catch (e) {}
    const idx = this.state.index.filter((e) => e.id !== id);
    try { await this.store().set("idx:" + this.state.user, JSON.stringify(idx)); } catch (e) {}
    this.setState({ index: idx });
  }
  async logDataset(rec) {
    try {
      const entry = { ts: rec.updated, user: rec.owner, estimate: rec.name, client: rec.client, settings: rec.settings,
        lines: rec.cart.map((l) => ({ si: l.siId, custom: !!l.custom, name: l.name, platform: l.platform, role: l.role,
          level: l.level, qty: l.qty, master: l.custom ? Number(l.baseHours) || 0 : Number(l.h[l.level - 1]) || 0,
          hours: this.lh(l), override: l.override != null && l.override !== "" ? Number(l.override) : null, reason: l.overrideReason || "" })),
        result: rec.result ? { weeks: rec.result.totalWeeks, sprints: rec.result.sprints, scope: rec.result.scope, alloc: rec.result.alloc, rev: rec.result.rev, cost: rec.result.cost, margin: rec.result.margin } : null };
      let log = [];
      try { const r = await this.store().get("dataset-log", true); if (r) log = JSON.parse(r.value); } catch (e) {}
      log.unshift(entry); if (log.length > 200) log = log.slice(0, 200);
      await this.store().set("dataset-log", JSON.stringify(log), true);
    } catch (e) {}
  }
  async addToGSIM(item, alsoCart) {
    const E = window.EST;
    const pc = E.DATA.pcode[item.platform] || "";
    const wit = E.DATA.wit[pc] || {};
    const subs = item.svc ? [] : (item.subs || []).map((sc) => [sc, wit[sc] || "", ""]);
    const offs = item.svc ? [] : E.deriveOfferings(item.subs || []).map(([o, pri]) => [o, pri]);
    const it = { i: "SIC-" + E.uid().slice(0, 5).toUpperCase(), pc, p: item.platform, g: item.group || "Custom (team-added)",
      n: item.name, d: item.description || "", a: item.assumptions || "", f: item.factor, r: item.role,
      h: [Number(item.h1) || 0, Number(item.h2) || 0, Number(item.h3) || 0],
      svc: item.svc ? 1 : 0, subs, offs, cust: 1, pend: 0, by: this.state.user };
    const next = [...this.state.libCustom, it];
    this.setState({ libCustom: next, notice: "'" + it.n + "' added to the Global Scope Item library as " + it.i +
      (item.svc ? " (service activity — no capability binding)." : " — " + subs.length + " capability binding(s), " + offs.length + " derived offering(s).") });
    try { await this.store().set("lib-custom", JSON.stringify(next), true); } catch (e) {}
    if (alsoCart) this.addItem(it);
  }
  async promoteToLibrary(l) {
    const E = window.EST;
    const it = { i: "SIC-" + E.uid().slice(0, 5).toUpperCase(), pc: E.DATA.pcode[l.platform] || "", p: l.platform,
      g: l.group && l.group !== "Custom" ? l.group : "Custom (team-added)", n: l.name,
      d: l.assumptions || "Team-added custom scope item", a: l.assumptions || "", f: "Fixed Estimate", r: l.role,
      h: [Number(l.baseHours) || 0, Number(l.baseHours) || 0, Number(l.baseHours) || 0],
      svc: 0, subs: [], offs: [], cust: 1, pend: 1, by: this.state.user };
    const next = [...this.state.libCustom, it];
    this.setState({ libCustom: next });
    try { await this.store().set("lib-custom", JSON.stringify(next), true); this.setState({ notice: "'" + l.name + "' added to the shared library." }); }
    catch (e) { this.setState({ notice: "Could not write to the shared library." }); }
  }
  addItem(it, qty) {
    const E = window.EST;
    const q = Math.max(1, Number(qty) || 1);
    this.setState((s) => {
      const cardQty = { ...s.cardQty }; delete cardQty[it.i];
      return { dirty: true, cardQty, cart: [...s.cart, { uid: E.uid(), custom: false, siId: it.i, name: it.n, platform: it.p,
        group: it.g, role: it.r, factor: it.f, h: it.h, level: 2, qty: q, assumptions: it.a, override: null, overrideReason: "", story: "" }] };
    });
  }
  updLine(u, p) { this.setState((s) => ({ dirty: true, cart: s.cart.map((l) => (l.uid === u ? { ...l, ...p } : l)) })); }
  delLine(u) { this.setState((s) => ({ dirty: true, cart: s.cart.filter((l) => l.uid !== u) })); }

  onSDWFile = (e) => {
    const f = e.target.files[0]; if (!f) return;
    const reader = new FileReader();
    const E = window.EST;
    reader.onload = (ev) => {
      try {
        const wb = window.XLSX.read(ev.target.result, { type: "array" });
        const parsed = E.parseSDW(wb);
        if (parsed.error) { this.setState({ notice: "SDW import: " + parsed.error }); return; }
        const items = this.allItems();
        const byKey = {}; items.forEach((it) => { byKey[(it.p + "||" + it.n).toLowerCase()] = it; });
        const byName = {}; items.forEach((it) => { byName[it.n.toLowerCase()] = it; });
        let matched = 0, custom = 0;
        const lines = parsed.rows.map((r) => {
          const clean = r.item.replace(/^new\s*[–-]\s*/i, "");
          const hit = byKey[(r.platform + "||" + clean).toLowerCase()] || byName[clean.toLowerCase()];
          if (hit) {
            matched++;
            const master = (Number(hit.h[r.level - 1]) || 0) * r.qty;
            const ov = Math.abs(master - r.hours) > 0.01 && r.hours > 0;
            return { uid: E.uid(), custom: false, siId: hit.i, name: hit.n, platform: hit.p, group: hit.g, role: hit.r,
              factor: hit.f, h: hit.h, level: r.level, qty: r.qty, assumptions: r.assumptions || hit.a,
              override: ov ? r.hours : null, overrideReason: ov ? "from worksheet" : "", story: r.story };
          }
          custom++;
          return { uid: E.uid(), custom: true, siId: null, name: clean || "Unnamed item", platform: r.platform, group: "Custom", role: r.role,
            factor: r.factor || "Fixed Estimate", h: [null, null, null], baseHours: r.qty > 1 ? r.hours / r.qty : r.hours, level: r.level, qty: r.qty,
            assumptions: r.assumptions, override: null, overrideReason: "", story: r.story };
        });
        this.setState((s) => ({ cart: [...s.cart, ...lines], dirty: true, result: null,
          notice: "SDW imported: " + matched + " rows matched to the library, " + custom + " brought in as custom lines. Hour differences from the master were kept as overrides." }));
      } catch (err) { this.setState({ notice: "Couldn't read that file — is it a valid .xlsx or .csv?" }); }
      if (this.fileRef.current) this.fileRef.current.value = "";
      if (this.fileRefHome.current) this.fileRefHome.current.value = "";
    };
    reader.readAsArrayBuffer(f);
  };
  doCalc = () => {
    const E = window.EST;
    const lines = this.state.cart.map((l) => ({ ...l, hoursFinal: this.lh(l) }));
    const r = E.runEngine(lines, this.state.settings);
    if (r.error) { this.setState({ notice: r.error, settingsOpen: false }); return; }
    this.setState({ settingsOpen: false, result: r, screen: "results" });
    this.saveEstimate(true, r);
  };
  exportExcel = () => {
    const XLSX = window.XLSX, E = window.EST;
    const { result, meta } = this.state;
    const wb = XLSX.utils.book_new();
    const hdr = ["Role", "Platform", ...Array.from({ length: result.totalWeeks }, (_, i) => "W" + (i + 1)), "Total Hours", "Rate", "Revenue"];
    const rows = result.summary.map((s) => [s.role, s.platform, ...s.weeks.map((h) => h || ""), s.total, s.rate, Math.round(s.revenue)]);
    rows.push(["TOTALS", "", ...Array.from({ length: result.totalWeeks }, () => ""), result.alloc, "", Math.round(result.rev)]);
    const ws1 = XLSX.utils.aoa_to_sheet([[(meta.client || "Zennify") + ": " + (meta.name || "Estimate")],
      ["Generated: " + new Date().toISOString().slice(0, 10) + " · " + result.totalWeeks + " weeks · " + result.sprints + " sprints · margin " + (result.margin * 100).toFixed(1) + "% · SAMPLE RATES"], [], hdr, ...rows]);
    XLSX.utils.book_append_sheet(wb, ws1, "Full Estimate");
    const ws2 = XLSX.utils.aoa_to_sheet([["Phase", "Weeks"], ...result.phases]);
    XLSX.utils.book_append_sheet(wb, ws2, "Phases");
    XLSX.writeFile(wb, ((meta.client || "Zennify") + "_" + (meta.name || "Estimate") + "_FullEstimate.xlsx").replace(/[^A-Za-z0-9_.-]/g, "_"));
  };

  renderVals() {
    const E = window.EST, st = this.state;
    const T = "#185f60", TD = "#1c4a4d", LINE = "#d6e4e4", GOLD = "#fe9732", GOLDD = "#c76b12", INK = "#1c4a4d";
    const v = {
      isLogin: st.screen === "login", isHome: st.screen === "home" && st.ready,
      isBuild: st.screen === "build" && st.ready, isResults: st.screen === "results" && !!st.result,
      authLanding: st.authStep === "landing", authChooser: st.authStep === "chooser",
      authEmail: st.authEmail, authErr: st.authErr, user: st.user, notice: st.notice,
      onGoogle: () => this.setState({ authStep: "chooser", authErr: "" }),
      onAuthBack: () => this.setState({ authStep: "landing", authErr: "", authEmail: "" }),
      onAuthEmail: (e) => this.setState({ authEmail: e.target.value }),
      onAuthKey: (e) => { if (e.key === "Enter") this.signIn(this.state.authEmail); },
      onAuthSubmit: () => this.signIn(this.state.authEmail),
      onSignOut: () => this.setState({ user: null, screen: "login", authStep: "landing", index: [], notice: "" }),
      onClearNotice: () => this.setState({ notice: "" }),
    };
    const accEmails = String(this.props.mockAccounts || "dana.reyes@zennify.com, sam.okafor@zennify.com").split(",").map((s) => s.trim()).filter(Boolean);
    const bgs = ["#185f60", "#3d81f6", "#2f6366", "#fe9732"];
    v.accounts = accEmails.map((em, i) => {
      const local = em.split("@")[0];
      const name = local.split(/[._]/).map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" ");
      return { email: em, name, initial: (name[0] || "Z").toUpperCase(), bg: bgs[i % bgs.length], pick: () => this.signIn(em) };
    });
    if (!E) return v;

    const items = this.allItems();
    /* ---- home ---- */
    v.greeting = "Your estimates, built from scope Zennify already knows how to deliver.";
    v.libraryLine = items.length + " scope items in the shared library. Build a new estimate, import a Scope Definition Worksheet, or reopen one of yours.";
    v.savedUnder = "MY ESTIMATES · SAVED UNDER " + String(st.user || "").toUpperCase();
    v.noEstimates = st.index.length === 0;
    v.estimates = st.index.map((e) => ({ name: e.name, sub: (e.client || "No client") + " · " + new Date(e.updated).toLocaleString(),
      stat: e.lines + " lines · " + E.fmt(e.hours) + " h", open: () => this.openEstimate(e.id), del: () => this.deleteEstimate(e.id) }));
    v.fileRef = this.fileRef; v.fileRefHome = this.fileRefHome;
    v.onNewEstimate = () => this.setState({ meta: { id: null, name: "", client: "" }, cart: [], result: null, screen: "build", dirty: false, savedAt: null, notice: "" });
    v.onHomeImport = () => this.fileRefHome.current && this.fileRefHome.current.click();
    v.onHomeFile = (e) => { this.setState({ meta: { id: null, name: "Imported estimate", client: "" }, cart: [], result: null, screen: "build", dirty: true }); this.onSDWFile(e); };
    v.onGoHome = () => { this.setState({ screen: "home" }); this.loadIndex(st.user); };
    v.onSDWFile = this.onSDWFile;
    v.onBuildImport = () => this.fileRef.current && this.fileRef.current.click();

    /* ---- builder top bar ---- */
    v.metaName = st.meta.name; v.metaClient = st.meta.client;
    v.onMetaName = (e) => this.setState({ meta: { ...this.state.meta, name: e.target.value }, dirty: true });
    v.onMetaClient = (e) => this.setState({ meta: { ...this.state.meta, client: e.target.value }, dirty: true });
    v.dirtyLabel = st.dirty ? "unsaved" : st.savedAt ? "saved " + st.savedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "";
    v.dirtyColor = st.dirty ? GOLDD : "#567a7c";
    v.hasResult = !!st.result; v.noCart = st.cart.length === 0;
    v.proceedCursor = st.cart.length ? "pointer" : "default";
    v.proceedBg = st.cart.length ? T : "#d6e4e4"; v.proceedFg = st.cart.length ? "#fff" : "#567a7c";
    v.stripBg = st.cart.length ? GOLD : "rgba(255,255,255,.18)"; v.stripFg = st.cart.length ? "#1c4a4d" : "rgba(255,255,255,.5)";
    v.onSave = async () => { const ok = await this.saveEstimate(false); if (ok) { this.setState({ notice: "Saved — find it under My estimates.", screen: "home" }); this.loadIndex(this.state.user); } };
    v.onViewResult = () => this.setState({ screen: "results" });
    v.onProceed = () => { if (this.state.cart.length) this.setState({ settingsOpen: true }); };

    /* ---- facets ---- */
    const dimDef = [["platform", "Platform"], ["capability", "Capability"], ["offering", "Offering"]];
    v.dims = dimDef.map(([k, label]) => {
      const a = st.dim === k;
      return { label, disabled: false, cursor: "pointer", bd: a ? T : LINE, bg: a ? T : "#fff", fg: a ? "#fff" : INK, fw: a ? "600" : "400", onClick: () => this.setState({ dim: k, shown: 40 }) };
    }).concat([{ label: "Sales Play", disabled: true, cursor: "default", bd: LINE, bg: "#e8f7f6", fg: "#9fb6b7", fw: "400", onClick: null }]);
    v.dimPlatform = st.dim === "platform"; v.dimCapability = st.dim === "capability"; v.dimOffering = st.dim === "offering";

    const pm = {}; items.forEach((it) => (pm[it.p] = (pm[it.p] || 0) + 1));
    const platformList = Object.entries(pm).sort((a, b) => b[1] - a[1]);
    v.platformNames = platformList.map(([p]) => ({ v: p }));
    v.roles = this.ROLES.map((r) => ({ v: r }));
    v.platforms = platformList.map(([p, n]) => {
      const open = st.plat === p;
      let groups = [];
      if (open) {
        const gm = {}; items.filter((i) => i.p === p).forEach((it) => (gm[it.g] = (gm[it.g] || 0) + 1));
        groups = Object.entries(gm).sort((a, b) => a[0].localeCompare(b[0])).map(([g, gn]) => ({
          name: g, count: gn, fg: st.group === g ? TD : "#2f6366", fw: st.group === g ? "700" : "400",
          onClick: () => this.setState({ group: this.state.group === g ? null : g, shown: 40 }) }));
      }
      return { name: p, count: n, open, groups, bg: open ? "#fff" : "transparent", bd: open ? LINE : "transparent",
        fw: open ? "600" : "400", onClick: () => this.setState({ plat: this.state.plat === p ? null : p, group: null, shown: 40 }) };
    });
    const SCL1 = E.DATA.scl1, SCN = E.DATA.scn;
    const l1m = {};
    items.forEach((it) => {
      const seenL1 = new Set(), seenSc = new Set();
      (it.subs || []).forEach((sp) => {
        const sc = sp[0], l1 = SCL1[sc] || "(uncategorised)";
        if (!l1m[l1]) l1m[l1] = { n: 0, subs: {} };
        if (!seenL1.has(l1)) { l1m[l1].n++; seenL1.add(l1); }
        if (!seenSc.has(sc)) { l1m[l1].subs[sc] = (l1m[l1].subs[sc] || 0) + 1; seenSc.add(sc); }
      });
    });
    v.capabilities = Object.entries(l1m).sort((a, b) => b[1].n - a[1].n || a[0].localeCompare(b[0])).map(([l1, dat]) => {
      const open = st.capL1 === l1;
      return { name: (open ? "▾ " : "▸ ") + l1, count: dat.n, open,
        bg: open ? "#fff" : "transparent", bd: open ? LINE : "transparent", fg: open ? TD : "#2f6366", fw: open ? "600" : "400",
        onClick: () => this.setState((s) => ({ capL1: s.capL1 === l1 ? null : l1, cap: null, shown: 40 })),
        subs: open ? Object.entries(dat.subs).sort((a, b) => a[0].localeCompare(b[0])).map(([sc, n]) => {
          const on = st.cap === sc;
          return { id: sc, label: (SCN[sc] || sc).slice(0, 26), count: n, title: SCN[sc] || sc,
            idFg: on ? TD : "#567a7c", fg: on ? TD : "#2f6366", fw: on ? "600" : "400",
            onClick: () => this.setState((s) => ({ cap: s.cap === sc ? null : sc, shown: 40 })) };
        }) : [] };
    });
    const offCount = {}; items.forEach((it) => (it.offs || []).forEach((o) => (offCount[o[0]] = (offCount[o[0]] || 0) + 1)));
    v.offerings = Object.entries(E.DATA.off).sort((a, b) => a[1].localeCompare(b[1])).map(([id, nm]) => {
      const a = st.off === id;
      return { name: nm, count: offCount[id] || 0, bg: a ? "#fff" : "transparent", bd: a ? LINE : "transparent", fg: a ? TD : "#2f6366", fw: a ? "600" : "400",
        onClick: () => this.setState({ off: this.state.off === id ? null : id, shown: 40 }) };
    });
    v.railNote = st.dim === "capability"
      ? "CAPABILITY = catalogue v7.1 L1 capability → sub-capability (L2) → scope items. Pick an L1 for all its items, or open it and pick one L2. Every link is witnessed by a real L4 feature."
      : st.dim === "offering" ? "OFFERING tags are derived from the capability mapping through the offering matrix — the two filters always agree."
      : "SALES PLAY: reserved — no definitions yet";

    /* ---- catalogue ---- */
    const q = st.q.trim().toLowerCase();
    let results;
    if (q.length >= 2) results = items.filter((i) => (i.n + " " + i.g + " " + i.d + " " + i.a).toLowerCase().includes(q));
    else if (st.dim === "platform") { results = st.plat ? items.filter((i) => i.p === st.plat && (!st.group || i.g === st.group)) : []; }
    else if (st.dim === "capability") {
      if (st.cap) results = items.filter((i) => (i.subs || []).some((s) => s[0] === st.cap));
      else if (st.capL1) results = items.filter((i) => (i.subs || []).some((s) => (SCL1[s[0]] || "(uncategorised)") === st.capL1));
      else results = [];
    }
    else if (st.dim === "offering") results = st.off ? items.filter((i) => (i.offs || []).some((o) => o[0] === st.off)) : [];
    else results = [];
    const inCart = new Set(st.cart.filter((l) => !l.custom).map((l) => l.siId));
    v.q = st.q; v.hasQ = !!st.q;
    v.searchPlaceholder = "Search all " + items.length + " scope items by name…";
    v.onQ = (e) => this.setState({ q: e.target.value, shown: 40 });
    v.onClearQ = () => this.setState({ q: "" });
    v.emptyCatalogue = results.length === 0;
    v.emptyMsg = st.q.trim().length === 1 ? "Keep typing…" : st.dim === "platform" ? "Search above, or pick a platform (then optionally a group) on the left."
      : st.dim === "capability" ? "Search above, or pick an L1 capability — then optionally one sub-capability." : "Search above, or pick a solution offering.";
    const shown = st.shown || 40;
    v.resultCount = results.length;
    v.hasMore = results.length > shown;
    v.moreLabel = "Show " + Math.min(40, results.length - shown) + " more · " + shown + " of " + results.length + " shown";
    v.onMore = () => this.setState((s) => ({ shown: (s.shown || 40) + 40 }));
    v.catalogue = results.slice(0, shown).map((it) => {
      const added = inCart.has(it.i);
      const subs = it.subs || [], offs = it.offs || [];
      const traceOpen = st.openTrace === it.i;
      return { i: it.i, n: it.n, d: it.d, f: it.f, meta: it.p + " · " + it.g + " · " + it.r,
        teamAdded: !!it.cust, service: !!it.svc, pending: !!(it.cust && it.pend && !it.svc),
        traceOpen, traceCaret: traceOpen ? "▾" : "▸",
        traceLabel: subs.length + " capability · " + offs.length + " offering",
        onTrace: () => this.setState((s) => ({ openTrace: s.openTrace === it.i ? null : it.i })),
        traceService: !!it.svc, traceUnbound: !it.svc && !subs.length, traceBound: !it.svc && subs.length > 0,
        bindings: subs.map((s) => ({ id: s[0], name: SCN[s[0]] || "", via: s[1] ? " · via " + s[1] : "" })),
        derived: offs.map((o) => ({ label: (o[1] ? "★ " : "") + o[0].replace("OFF-", ""),
          bg: o[1] ? "#e8f7f6" : "#f5faf9", bd: o[1] ? "#27bbaf" : LINE, fg: o[1] ? TD : "#567a7c" })),
        noDerived: !offs.length,
        chips: [0, 1, 2].map((k) => ({ lb: "L" + (k + 1), v: E.fmt(it.h[k]) })),
        added, addLabel: added ? "In estimate" : "Add", addBg: added ? "#d6e4e4" : T, addFg: added ? "#567a7c" : "#fff",
        addBd: added ? "1px solid " + LINE : "none", addCursor: added ? "default" : "pointer",
        qty: st.cardQty[it.i] ?? 1, qtyBg: added ? "#f5faf9" : "#fff", qtyFg: added ? "#9fb6b7" : "#1c4a4d",
        onQty: (e) => { const n = Math.max(1, Number(e.target.value) || 1); this.setState((s) => ({ cardQty: { ...s.cardQty, [it.i]: n } })); },
        onAdd: () => { if (!added) this.addItem(it, this.state.cardQty[it.i]); } };
    });

    /* ---- cart ---- */
    v.cartEmpty = st.cart.length === 0 && !st.customOpen;
    v.customOpen = st.customOpen; v.gsimOpen = st.gsimOpen; v.settingsOpen = st.settingsOpen;
    v.onToggleCustom = () => this.setState((s) => ({ customOpen: !s.customOpen, gsimOpen: false,
      cf: { ...s.cf, platform: s.cf.platform || (platformList[0] && platformList[0][0]) || "Financial Services Cloud" } }));
    v.onOpenGsim = () => this.setState((s) => ({ gsimOpen: true, customOpen: false,
      gf: { ...s.gf, platform: s.gf.platform || (platformList[0] && platformList[0][0]) || "Financial Services Cloud" } }));
    v.cartLines = st.cart.map((l) => {
      const hrs = this.lh(l);
      const base = l.custom ? Number(l.baseHours) || 0 : Number(l.h[l.level - 1]) || 0;
      const master = base * (Number(l.qty) || 1);
      const overridden = l.override !== null && l.override !== "" && l.override !== undefined;
      const open = st.openLine === l.uid;
      return { name: l.name, custom: !!l.custom, notCustom: !l.custom, open,
        headBg: open ? "#e8f7f6" : "#fff",
        sub: (l.custom ? "" : l.siId + " · ") + l.platform + " · L" + l.level + " · qty " + l.qty,
        hrsLabel: E.fmt(hrs) + " h" + (overridden ? " *" : ""), hrsColor: overridden ? GOLDD : TD,
        onToggle: () => this.setState((s) => ({ openLine: s.openLine === l.uid ? null : l.uid })),
        levels: [1, 2, 3].map((lv) => ({ label: "L" + lv + " · " + E.fmt(l.h[lv - 1]) + "h", bd: l.level === lv ? T : LINE,
          bg: l.level === lv ? T : "#fff", fg: l.level === lv ? "#fff" : INK, onClick: () => this.updLine(l.uid, { level: lv }) })),
        qty: l.qty, qtyLabel: "QUANTITY" + (l.factor && l.factor !== "Fixed Estimate" ? " · " + String(l.factor).toUpperCase() : ""),
        onDec: () => this.updLine(l.uid, { qty: Math.max(1, (Number(l.qty) || 1) - 1) }),
        onInc: () => this.updLine(l.uid, { qty: (Number(l.qty) || 1) + 1 }),
        onQty: (e) => this.updLine(l.uid, { qty: Math.max(1, Number(e.target.value) || 1) }),
        arith: E.fmt(base) + "h × " + l.qty + " = ", arithTotal: E.fmt(master) + "h",
        assumptions: l.assumptions || "", onAssumptions: (e) => this.updLine(l.uid, { assumptions: e.target.value }),
        overridden, override: l.override == null ? "" : l.override, overrideReason: l.overrideReason || "",
        masterTxt: E.fmt(master), adjLabel: "ADJUST HOURS (OPTIONAL) · LIBRARY VALUE " + E.fmt(master) + "H",
        adjBg: overridden ? "#ffe9d1" : "#fff", adjBd: overridden ? "#ffcb99" : LINE, adjLblColor: overridden ? GOLDD : "#567a7c",
        onOverride: (e) => this.updLine(l.uid, { override: e.target.value === "" ? null : e.target.value }),
        onReason: (e) => this.updLine(l.uid, { overrideReason: e.target.value }),
        onReset: () => this.updLine(l.uid, { override: null, overrideReason: "" }),
        onPromote: () => this.promoteToLibrary(l), onRemove: () => this.delLine(l.uid) };
    });
    let sum = 0; const byRole = {};
    st.cart.forEach((l) => { const h = this.lh(l); sum += h; byRole[l.role] = (byRole[l.role] || 0) + h; });
    v.scopeTotal = E.fmt(sum);
    v.byRole = Object.entries(byRole).sort((a, b) => b[1] - a[1]).map(([role, h]) => ({ role, hours: E.fmt(h) }));
    v.lineCount = st.cart.length + (st.cart.length === 1 ? " line" : " lines");

    /* ---- custom form ---- */
    const cf = st.cf;
    v.cfName = cf.name; v.cfPlatform = cf.platform || (platformList[0] && platformList[0][0]) || ""; v.cfRole = cf.role; v.cfHours = cf.hours; v.cfAssumptions = cf.assumptions;
    v.cfGroup = cf.group; v.cfUnit = cf.unit; v.cfQty = cf.qty;
    const cfPerUnit = cf.factorType === "Per unit";
    v.cfPerUnit = cfPerUnit;
    v.cfHoursLabel = cfPerUnit ? "HOURS PER UNIT" : "HOURS";
    v.cfFactorOpts = ["Fixed Estimate", "Per unit"].map((m) => ({
      label: m, active: cf.factorType === m,
      bg: cf.factorType === m ? "#185f60" : "#fff", fg: cf.factorType === m ? "#fff" : "#2f6366",
      bd: cf.factorType === m ? "#185f60" : LINE,
      onClick: () => this.setState((s) => ({ cf: { ...s.cf, factorType: m } })) }));
    const cfSubtotal = (Number(cf.hours) || 0) * (Number(cf.qty) || 1);
    v.cfSubtotal = E.fmt(cfSubtotal);
    const setCf = (p) => this.setState((s) => ({ cf: { ...s.cf, ...p } }));
    v.onCfName = (e) => setCf({ name: e.target.value });
    v.onCfGroup = (e) => setCf({ group: e.target.value });
    v.onCfPlatform = (e) => setCf({ platform: e.target.value });
    v.onCfRole = (e) => setCf({ role: e.target.value });
    v.onCfUnit = (e) => setCf({ unit: e.target.value });
    v.onCfQty = (e) => setCf({ qty: Math.max(1, Number(e.target.value) || 1) });
    v.onCfHours = (e) => setCf({ hours: e.target.value });
    v.onCfAssumptions = (e) => setCf({ assumptions: e.target.value });
    v.onCfCancel = () => this.setState({ customOpen: false });
    v.onCfAdd = () => {
      const f = this.state.cf;
      if (!f.name.trim() || !f.hours) return;
      const perUnit = f.factorType === "Per unit";
      const line = { uid: E.uid(), custom: true, siId: null, name: f.name.trim(), platform: f.platform || v.cfPlatform,
        group: f.group.trim() || "Custom", role: f.role,
        factor: perUnit ? (f.unit.trim() || "Per unit") : "Fixed Estimate",
        h: [null, null, null], baseHours: Number(f.hours), level: 2, qty: Math.max(1, Number(f.qty) || 1),
        assumptions: f.assumptions, override: null, overrideReason: "", story: "" };
      this.setState((s) => ({ cart: [...s.cart, line], dirty: true, customOpen: false,
        cf: { name: "", group: "", platform: s.cf.platform, role: "Consultant", factorType: "Fixed Estimate", unit: "", qty: 1, hours: "", assumptions: "" } }));
    };

    /* ---- GSIM form ---- */
    const gf = st.gf;
    const setGf = (p) => this.setState((s) => ({ gf: { ...s.gf, ...p } }));
    v.gfName = gf.name; v.gfPlatform = gf.platform || (platformList[0] && platformList[0][0]) || ""; v.gfGroup = gf.group;
    v.gfDescription = gf.description; v.gfAssumptions = gf.assumptions; v.gfFactorType = gf.factorType;
    v.gfPerUnit = gf.factorType === "Per unit"; v.gfUnit = gf.unit; v.gfRole = gf.role;
    v.gfH1 = gf.h1; v.gfH2 = gf.h2; v.gfH3 = gf.h3; v.gfAlsoCart = gf.alsoCart;
    v.gfHoursLabel = "HOURS BY COMPLEXITY LEVEL *" + (gf.factorType === "Per unit" ? " (PER UNIT)" : "");
    const gpc = E.DATA.pcode[v.gfPlatform] || "";
    const gwit = E.DATA.wit[gpc] || {};
    const gwitKeys = Object.keys(gwit);
    const isSvcPlat = gwitKeys.length === 0;
    const gsvc = !!(gf.svc || isSvcPlat);
    v.gfIsSvcPlat = isSvcPlat; v.gfSvc = gsvc; v.gfBuild = !gsvc;
    v.gfBuildBg = !gsvc ? T : "#fff"; v.gfBuildFg = !gsvc ? "#fff" : INK; v.gfBuildBd = !gsvc ? T : LINE;
    v.gfSvcBg = gsvc ? T : "#fff"; v.gfSvcFg = gsvc ? "#fff" : INK; v.gfSvcBd = gsvc ? T : LINE;
    v.gfSvcNote = (isSvcPlat ? v.gfPlatform + " is a service platform — items here are always service activities. " : "") +
      "A service activity is sold as delivery work: it carries no capability binding and no offering tag, and never appears under the Capability or Offering filters.";
    const gsubs = gf.subs || [];
    v.gfSubs = gsubs.map((sc) => ({ id: sc, name: SCN[sc] || "", l1: SCL1[sc] || "", via: gwit[sc] || "",
      onRemove: () => this.setState((s) => ({ gf: { ...s.gf, subs: s.gf.subs.filter((x) => x !== sc) } })) }));
    v.gfSubCount = gsubs.length;
    v.gfBindLabel = "CAPABILITY BINDING * · " + gsubs.length + " of 1–6 chosen · legal set fixed by " + (v.gfPlatform || "platform");
    v.gfHasSubs = gsubs.length > 0;
    v.gfScq = gf.scq || "";
    v.onGfScq = (e) => setGf({ scq: e.target.value });
    const gq = (gf.scq || "").toLowerCase();
    v.gfCands = gsvc ? [] : gwitKeys
      .filter((sc) => !gsubs.includes(sc) && (!gq || (sc + " " + (SCN[sc] || "")).toLowerCase().includes(gq)))
      .sort().slice(0, 30)
      .map((sc) => ({ id: sc, name: SCN[sc] || "", sub: (SCL1[sc] || "") + " · witness: " + (gwit[sc] || ""),
        onAdd: () => this.setState((s) => (s.gf.subs.length >= 6 ? { notice: "Six capability bindings is the ceiling — remove one first." } : { gf: { ...s.gf, subs: [...s.gf.subs, sc] } })) }));
    v.gfNoCands = !gsvc && v.gfCands.length === 0;
    const gdefKey = gpc + "||" + gf.group.trim();
    v.gfHasDefaults = !gsvc && !!E.DATA.gdef[gdefKey];
    v.onGfDefaults = () => {
      const dd = E.DATA.gdef[gdefKey];
      if (dd) setGf({ subs: dd.filter((sc) => gwit[sc]).slice(0, 6) });
    };
    const gderived = gsvc ? [] : E.deriveOfferings(gsubs);
    v.gfDerived = gderived.map(([o, pri, ov]) => ({ label: (pri ? "★ " : "") + (E.DATA.off[o] || o) + " (" + ov + ")",
      bg: pri ? "#e8f7f6" : "#f5faf9", bd: pri ? "#27bbaf" : LINE, fg: pri ? TD : "#567a7c" }));
    v.gfNoDerived = gderived.length === 0;
    const gh1 = Number(gf.h1), gh2 = Number(gf.h2), gh3 = Number(gf.h3);
    const hoursOk = gf.h1 !== "" && gf.h2 !== "" && gf.h3 !== "" && gh1 <= gh2 && gh2 <= gh3;
    const bindOk = gsvc || (gsubs.length >= 1 && gsubs.length <= 6);
    const gok = gf.name.trim() && gf.group.trim() && gf.description.trim() && hoursOk && (gf.factorType === "Fixed Estimate" || gf.unit.trim()) && bindOk;
    v.gfDisabled = !gok; v.gfCursor = gok ? "pointer" : "default";
    v.gfBg = gok ? T : "#d6e4e4"; v.gfFg = gok ? "#fff" : "#567a7c";
    v.gfRequired = !hoursOk && gf.h1 !== "" && gf.h2 !== "" && gf.h3 !== ""
      ? "Level hours must rise: L1 ≤ L2 ≤ L3."
      : "Required: name, group, description, three rising level hours" + (gf.factorType === "Per unit" ? ", unit label" : "") +
        (gsvc ? "." : ", and 1–6 capability bindings.");
    v.onGfName = (e) => setGf({ name: e.target.value });
    v.onGfPlatform = (e) => setGf({ platform: e.target.value, subs: [] });
    v.onGfBuild = () => setGf({ svc: 0 });
    v.onGfService = () => setGf({ svc: 1, subs: [] });
    v.onGfGroup = (e) => setGf({ group: e.target.value });
    v.onGfDescription = (e) => setGf({ description: e.target.value });
    v.onGfAssumptions = (e) => setGf({ assumptions: e.target.value });
    v.onGfFactorType = (e) => setGf({ factorType: e.target.value });
    v.onGfUnit = (e) => setGf({ unit: e.target.value });
    v.onGfRole = (e) => setGf({ role: e.target.value });
    v.onGfH1 = (e) => setGf({ h1: e.target.value });
    v.onGfH2 = (e) => setGf({ h2: e.target.value });
    v.onGfH3 = (e) => setGf({ h3: e.target.value });
    v.onGfAlsoCart = (e) => setGf({ alsoCart: e.target.checked });
    v.onGfCancel = () => this.setState({ gsimOpen: false });
    v.onGfSubmit = () => {
      const f = this.state.gf;
      if (!gok) return;
      this.addToGSIM({ name: f.name.trim(), platform: f.platform || v.gfPlatform, group: f.group.trim(), description: f.description.trim(),
        assumptions: f.assumptions.trim(), factor: f.factorType === "Fixed Estimate" ? "Fixed Estimate" : f.unit.trim(),
        role: f.role, h1: f.h1, h2: f.h2, h3: f.h3, svc: gsvc ? 1 : 0, subs: f.subs }, f.alsoCart);
      this.setState({ gsimOpen: false, gf: { name: "", platform: f.platform, group: "", description: "", assumptions: "", factorType: "Fixed Estimate", unit: "", role: "Consultant", h1: "", h2: "", h3: "", alsoCart: true, svc: 0, subs: [], scq: "" } });
    };

    /* ---- settings modal ---- */
    v.settingRows = [["complexity", "OVERALL COMPLEXITY", ["Low", "Medium", "High"]], ["size", "OVERALL SIZE", ["Small", "Medium", "Large"]],
      ["risk", "RISK LEVEL (REFERENCE ONLY)", ["Low", "Medium", "High"]], ["newLogo", "NEW LOGO CLIENT?", ["Yes", "No"]],
      ["location", "DEVELOPMENT TEAM LOCATION", ["Onshore", "Nearshore", "Offshore"]]].map(([k, label, opts]) => ({
      label, opts: opts.map((o) => { const a = st.settings[k] === o;
        return { label: o, bd: a ? T : LINE, bg: a ? T : "#fff", fg: a ? "#fff" : INK,
          onClick: () => this.setState((s) => ({ settings: { ...s.settings, [k]: o } })) }; }) }));
    v.onCloseSettings = () => this.setState({ settingsOpen: false });
    v.onDoCalc = this.doCalc;

    /* ---- results ---- */
    const r = st.result;
    if (r) {
      v.resultTitle = (st.meta.name || "Estimate") + (st.meta.client ? " · " + st.meta.client : "");
      v.resDirtyLabel = st.dirty ? "unsaved" : st.savedAt ? "saved" : "";
      v.resDirtyColor = st.dirty ? GOLD : "rgba(255,255,255,.6)";
      v.headline = r.totalWeeks + " weeks · " + r.sprints + " sprints" + (r.harden ? " (incl. hardening)" : "") + " · " + E.fmt(r.scope) + " scope hrs · " + E.money(r.rev);
      v.settingsRecap = st.settings.complexity + " complexity · " + st.settings.size + " size · " + st.settings.risk + " risk (reference only) · new logo " + st.settings.newLogo + " · " + st.settings.location;
      v.driving = r.driveKey.replace("||", " / ") + " @ " + E.fmt(r.maxHours) + "h";
      v.stats = [["DURATION", r.totalWeeks + " wks"], ["SPRINTS", String(r.sprints)], ["SCOPE HOURS", E.fmt(r.scope)],
        ["ALLOCATED HOURS", E.fmt(r.alloc)], ["REVENUE", E.money(r.rev)], ["INTERNAL COST", E.money(r.cost)],
        ["GROSS MARGIN", (r.margin * 100).toFixed(1) + "%"]].map(([k, val]) => ({ k, v: val }));
      v.phases = r.phases.map(([n, w]) => ({ name: n, wk: w + "w", flex: String(w), bg: this.PHASE_COLORS[n] }));
      v.summaryRows = r.summary.map((s) => ({ role: s.role, platform: s.platform, span: s.span, total: E.fmt(s.total), rate: E.money(s.rate) + "/h", revenue: E.money(s.revenue) }));
      v.totalAlloc = E.fmt(r.alloc); v.totalRev = E.money(r.rev);
      const weekPhase = (w) => { for (const [n] of r.phases) { const b = r.bounds[n]; if (w >= b[0] && w < b[1]) return n; } return ""; };
      v.weekHeads = Array.from({ length: r.totalWeeks }, (_, w) => { const p = weekPhase(w);
        return { n: String(w + 1), phase: p, bg: this.PHASE_COLORS[p] + "22", bd: this.PHASE_COLORS[p] }; });
      v.heatRows = r.summary.map((s) => ({ role: s.role, platform: s.platform,
        cells: s.weeks.map((h) => ({ v: h ? String(h) : "", bg: h ? "rgba(24,95,96," + Math.min(0.12 + h / 55, 0.85) + ")" : "transparent",
          fg: h > 22 ? "#fff" : h ? TD : "#d6e4e4" })) }));
      v.onBackToBuild = () => this.setState({ screen: "build" });
      v.onExport = this.exportExcel;
      v.onSaveResult = async () => { const ok = await this.saveEstimate(false, this.state.result);
        if (ok) { this.setState({ notice: "Saved — find it under My estimates.", screen: "home" }); this.loadIndex(this.state.user); } };
    }
    return v;
  }
}
