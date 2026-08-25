;
const RATES = { // SAMPLE rates — replace with rate-card.md values
  "Consultant": [200, 95], "Developer": [190, 90], "Nearshore Config Specialist": [150, 60],
  "Nearshore Developer": [160, 65], "Offshore Developer": [120, 45], "Offshore QA Engineer": [110, 40],
  "Business Analyst Consultant": [200, 95], "Solution Architect": [250, 120], "Principal Consultant": [275, 130],
  "Technical Director": [290, 140], "Project Manager": [210, 100], "Data Architect": [250, 120],
  "Mulesoft Developer": [190, 90], "Change Mgmt Consultant": [195, 92],
};
const snap = (v) => { const o = [10, 20, 40]; let b = 10, d = 1e9; o.forEach((x) => { const dd = Math.abs(v - x); if (dd < d - 1e-9 || (Math.abs(dd - d) < 1e-9 && x < b)) { d = dd; b = x; } }); return b; };
function normRole(r) {
  const s = String(r || "").toLowerCase();
  if (["salesforce consultant", "consultant", "configuration consultant", "data consultant"].includes(s)) return "Consultant";
  if (["developer", "salesforce developer"].includes(s)) return "Developer";
  if (s === "data migration consultant") return "Data Migration Consultant";
  if (s === "data architect") return "Data Architect";
  if (["mulesoft developer", "mulesoft consultant"].includes(s)) return "Mulesoft Developer";
  if (["change management consultant", "change mgmt consultant"].includes(s)) return "Change Mgmt Consultant";
  if (s.includes("mulesoft")) return "Mulesoft Developer";
  if (s.includes("developer")) return "Developer";
  return "Consultant";
}
function runEngine(lines, settings) {
  const { complexity, size, newLogo, location } = settings;
  const rows = lines.map((l) => ({ platform: l.platform, role: normRole(l.role), hours: l.hoursFinal, name: l.name }))
    .filter((r) => r.hours > 0);
  const isMig = (r) => r.role === "Data Migration Consultant" || r.role === "Data Architect" || /data migration assessment/i.test(r.name);
  const isCM = (r) => r.role === "Change Mgmt Consultant";
  // Timeline
  const groups = {};
  rows.filter((r) => !isCM(r)).forEach((r) => { const k = r.platform + "||" + r.role; groups[k] = (groups[k] || 0) + r.hours; });
  const entries = Object.entries(groups);
  if (!entries.length) return { error: "No usable scope rows (need Role + non-zero hours)." };
  const [driveKey, maxHours] = entries.sort((a, b) => b[1] - a[1])[0];
  const fte = maxHours / 40;
  let sprints = maxHours <= 320 ? Math.ceil(fte / 2) : Math.round(fte / 4 + 1e-9);
  sprints = Math.max(sprints, 1);
  let buildWeeks = sprints * 2, harden = false;
  if (sprints > 6) { sprints += 1; buildWeeks += 2; harden = true; }
  const discovery = Math.max(Math.floor(sprints / 2), 2);
  const sprint0 = sprints <= 6 ? 1 : 2;
  const uat = discovery + (complexity === "High" ? 1 : 0);
  const training = sprints <= 3 ? 1 : sprints > 8 ? 3 : 2;
  const preKick = newLogo === "Yes" && complexity === "High" ? 2 : 1;
  const phases = [["Pre-Kickoff", preKick], ["Discovery", discovery], ["Sprint 0", sprint0], ["Build", buildWeeks], ["UAT", uat], ["Training", training], ["Go Live", 1], ["Post Go-Live", 2]];
  const totalWeeks = phases.reduce((s, p) => s + p[1], 0);
  let acc = 0; const bounds = {};
  phases.forEach(([n, w]) => { bounds[n] = [acc, acc + w]; acc += w; });
  const buildStart = bounds["Build"][0], buildEnd = bounds["Build"][1], goLiveEnd = bounds["Go Live"][1];

  const recs = []; // {role, platform, weeks:[hpw per week], rateKey}
  const mk = (role, platform, rateKey) => { const r = { role, platform, weeks: new Array(totalWeeks).fill(0), rateKey: rateKey || role }; recs.push(r); return r; };
  const locDev = location === "Onshore" ? "Developer" : location === "Nearshore" ? "Nearshore Developer" : "Offshore Developer";
  const locCC = location === "Onshore" ? "Consultant" : location === "Nearshore" ? "Nearshore Config Specialist" : "Offshore Developer";

  function allocBuildPool(roleLabel, rateKey, byPlat) {
    Object.entries(byPlat).forEach(([plat, total]) => {
      const hpw = snap(total / buildWeeks);
      const prim = mk(roleLabel, plat, rateKey);
      for (let w = buildStart; w < buildEnd; w++) prim.weeks[w] = hpw;
      let remaining = total - hpw * buildWeeks;
      let n = 2;
      while (remaining > 0.01) {
        let h2 = snap(remaining / buildWeeks); if (h2 === 0) h2 = 10;
        const need = Math.min(buildWeeks, Math.ceil(remaining / h2));
        const ov = mk(roleLabel + " (" + n + ")", plat, rateKey);
        for (let w = buildStart; w < buildStart + need; w++) ov.weeks[w] = h2;
        remaining -= h2 * need; n++;
        if (n > 6) break;
      }
    });
    // tail: records active in final build week continue at that rate
  }
  const build = rows.filter((r) => !isMig(r) && !isCM(r));
  const devByPlat = {}, muleTotal = { v: 0 }, ccByPlat = {};
  build.forEach((r) => {
    const mule = r.platform.toLowerCase().includes("mulesoft") || r.role === "Mulesoft Developer";
    if (mule) { muleTotal.v += r.hours; return; }
    if (r.role === "Developer") devByPlat[r.platform] = (devByPlat[r.platform] || 0) + r.hours;
    else if (r.role === "Consultant") ccByPlat[r.platform] = (ccByPlat[r.platform] || 0) + r.hours;
    else ccByPlat[r.platform] = (ccByPlat[r.platform] || 0) + r.hours; // safety: normalized set covers these
  });
  allocBuildPool(locDev, locDev, devByPlat);
  if (muleTotal.v > 0) allocBuildPool("Mulesoft Developer", "Mulesoft Developer", { MuleSoft: muleTotal.v });
  allocBuildPool(locCC, locCC, ccByPlat);
  // tails
  recs.forEach((r) => { const last = r.weeks[buildEnd - 1]; if (last > 0) for (let w = buildEnd; w < totalWeeks; w++) r.weeks[w] = last; });
  // peak build week (dev+CC incl mule dev)
  let peak = 0;
  for (let w = buildStart; w < buildEnd; w++) { let s = 0; recs.forEach((r) => (s += r.weeks[w])); peak = Math.max(peak, s); }
  const method25 = (base) => snap(base * 0.25);
  const fullProject = (rec, hpw, from, to) => { for (let w = from; w < to; w++) rec.weeks[w] = hpw; };
  // Rule 3 BA
  fullProject(mk("Business Analyst Consultant", "All", "Business Analyst Consultant"), method25(peak), 0, totalWeeks);
  // Rule 4 Principal
  if (complexity === "High" || size === "Large") fullProject(mk("Principal Consultant", "All"), 10, 0, totalWeeks);
  else if (complexity === "Medium" || size === "Medium") fullProject(mk("Principal Consultant", "All"), 5, 0, totalWeeks);
  // Rule 5 TD
  if (complexity === "Medium") fullProject(mk("Technical Director", "All"), 5, 0, totalWeeks);
  else if (complexity === "High") fullProject(mk("Technical Director", "All"), 10, 0, totalWeeks);
  // Rule 6 PM
  const pm = mk("Project Manager", "All"); pm.weeks[0] = 40; for (let w = 1; w < totalWeeks; w++) pm.weeks[w] = 20;
  // Rule 8 DA (Data Migration)
  const migRows = rows.filter(isMig);
  const hasDA = migRows.length > 0;
  if (hasDA) {
    const da = mk("Data Architect", "Data Migration", "Data Architect");
    const wk0 = Math.max(bounds["Pre-Kickoff"][1] - 1, 0); da.weeks[wk0] = 10;
    const migH = migRows.reduce((s, r) => s + r.hours, 0);
    const need = Math.ceil(migH / 20);
    for (let w = buildStart; w < Math.min(buildStart + need, totalWeeks); w++) da.weeks[w] = 20;
  }
  // Rule 7 SA — one per platform except MuleSoft, DM-with-DA, Change Mgmt
  const plats = [...new Set(rows.map((r) => r.platform))].filter((p) => {
    const pl = p.toLowerCase();
    if (pl.includes("mulesoft")) return false;
    if (pl.includes("change management")) return false;
    if (pl.includes("data migration") && hasDA) return false;
    return true;
  });
  plats.forEach((p) => fullProject(mk("Solution Architect", p), method25(peak), 0, totalWeeks));
  // Rule 9 DA MuleSoft
  if (muleTotal.v > 0) {
    let mp = 0;
    for (let w = buildStart; w < buildEnd; w++) { let s = 0; recs.filter((r) => r.role.startsWith("Mulesoft Developer")).forEach((r) => (s += r.weeks[w])); mp = Math.max(mp, s); }
    const dam = mk("Data Architect", "MuleSoft", "Data Architect");
    for (let w = buildStart; w < totalWeeks; w++) dam.weeks[w] = method25(mp);
  }
  // Rule 10 Change Mgmt
  const cmH = rows.filter(isCM).reduce((s, r) => s + r.hours, 0);
  if (cmH > 0) { const cm = mk("Change Mgmt Consultant", "All"); const need = Math.ceil(cmH / 20); for (let w = buildStart; w < Math.min(buildStart + need, totalWeeks); w++) cm.weeks[w] = 20; }
  // Rule 11 QA
  if (["Medium", "High"].includes(complexity) || ["Medium", "Large"].includes(size)) {
    const qa = mk("Offshore QA", "All", "Offshore QA Engineer");
    for (let w = buildStart; w < totalWeeks; w++) qa.weeks[w] = method25(peak);
  }
  // G4 post go-live 5-hr rule
  recs.forEach((r) => { const active = r.weeks.some((h) => h > 0); if (active) for (let w = goLiveEnd; w < totalWeeks; w++) r.weeks[w] = 5; });
  // totals
  let scope = rows.reduce((s, r) => s + r.hours, 0), alloc = 0, rev = 0, cost = 0;
  const summary = recs.filter((r) => r.weeks.some((h) => h > 0)).map((r) => {
    const th = r.weeks.reduce((s, h) => s + h, 0);
    const key = r.rateKey.replace(/ \(\d+\)$/, "");
    const [b, c] = RATES[key] || RATES["Consultant"];
    const first = r.weeks.findIndex((h) => h > 0) + 1;
    let last = 0; r.weeks.forEach((h, i) => { if (h > 0) last = i + 1; });
    alloc += th; rev += th * b; cost += th * c;
    return { role: r.role, platform: r.platform, weeks: r.weeks, total: th, rate: b, revenue: th * b, span: "Wk " + first + "–" + last };
  });
  return { phases, bounds, totalWeeks, sprints, harden, driveKey, maxHours, scope, alloc, rev, cost,
    margin: rev > 0 ? (rev - cost) / rev : 0, summary };
}

/* ===================== SDW PARSER ===================== */
function parseSDW(wb) {
  const name = wb.SheetNames.find((s) => s.toLowerCase().includes("scope")) || wb.SheetNames[0];
  const ws = wb.Sheets[name];
  const rows = XLSX.utils.sheet_to_json(ws, { header: 1, defval: "" });
  let hi = -1;
  for (let i = 0; i < Math.min(20, rows.length); i++) if (rows[i].some((c) => String(c).trim().toLowerCase() === "platform")) { hi = i; break; }
  if (hi < 0) return { error: "No 'Platform' header found in the first 20 rows." };
  const hdr = rows[hi].map((c) => String(c).trim().toLowerCase());
  const col = (fn) => hdr.findIndex(fn);
  const cP = col((h) => h === "platform"), cSI = col((h) => h === "scope item"),
    cRole = col((h) => h === "role"), cLvl = col((h) => h === "level"),
    cEF = col((h) => h.includes("estimating factor")), cQ = col((h) => h === "quantity"),
    cH = (() => { let i = col((h) => h === "total hours" || h === "build hours"); if (i < 0) i = col((h) => h.includes("hour")); return i; })(),
    cAss = col((h) => h === "assumptions"), cStory = col((h) => h.includes("story") && h.includes("name"));
  const out = [];
  for (let i = hi + 1; i < rows.length; i++) {
    const r = rows[i];
    const plat = String(r[cP] || "").trim();
    if (!plat) continue;
    const hrs = Number(r[cH]) || 0;
    const role = String(r[cRole] || "").trim();
    if (!role && !hrs) continue;
    out.push({ platform: plat, item: String(r[cSI] || "").trim(), role: role || "Consultant",
      level: Math.min(3, Math.max(1, Math.round(Number(r[cLvl]) || 2))),
      factor: String(cEF >= 0 ? r[cEF] : "").trim(), qty: Math.max(1, Number(r[cQ]) || 1),
      hours: hrs, assumptions: String(cAss >= 0 ? r[cAss] : "").trim(), story: String(cStory >= 0 ? r[cStory] : "").trim() });
  }
  return { rows: out, sheet: name };
}


const uid = () => Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-3);
const fmt = (n) => (n == null || isNaN(n) ? "—" : Math.round(n * 10) / 10 >= 1000 ? Math.round(n).toLocaleString() : String(Math.round(n * 10) / 10));
const money = (n) => "$" + Math.round(n).toLocaleString();
const lineHours = (l) => {
  if (l.override !== null && l.override !== "" && l.override !== undefined) return Number(l.override) || 0;
  const base = l.custom ? Number(l.baseHours) || 0 : Number(l.h[l.level - 1]) || 0;
  return base * (Number(l.qty) || 1);
};
/* ===================== DERIVATION HELPERS (same rule as the mapping database) ===================== */
function deriveOfferings(subIds) {
  const hits = [];
  Object.entries(DATA.matrix).forEach(([o, subs]) => {
    const ov = subIds.filter((s) => subs.includes(s)).length;
    if (ov) hits.push([ov, o]);
  });
  hits.sort((a, b) => b[0] - a[0] || (a[1] < b[1] ? -1 : 1));
  return hits.map(([ov, o], i) => [o, i === 0 ? 1 : 0, ov]);
}
function normLib(it) {
  if (!it.pc) it.pc = DATA.pcode[it.p] || "";
  if (!Array.isArray(it.subs)) it.subs = [];
  if (!Array.isArray(it.offs)) it.offs = [];
  if (it.svc === undefined) it.svc = 0;
  if (it.pend === undefined) it.pend = it.svc ? 0 : (it.subs.length ? 0 : 1);
  return it;
}

window.EST = { DATA, RATES, deriveOfferings, normLib, runEngine, parseSDW, normRole, snap, uid, fmt, money, lineHours };
})();