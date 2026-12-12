import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../../api";
import { canUseLibrary, type Me } from "../../App";
import { dialogs, factorMode, useLoad } from "../../components/common";
import { CartLine, CustomLineForm, SettingsModal, fmt, hoursNow, incompleteSummary, missingOf, nameOf, notCounted, roleUsed } from "../../screens/Workspace";
import AddToLibrary from "../../components/AddToLibrary";
import ScopeItemRecord from "../../components/ScopeItemRecord";
import Catalogue from "./Catalogue";
import { timelineOf } from "./TimelineAdjust";
import { LEVELS, hrs, levelName, newId, usd0, useBump } from "./shared";

/** The estimate workspace: the catalogue beside the estimate lines on one screen, then Proceed to full estimate.
 *
 * A NEW ESTIMATE IS SCOPED FIRST AND NAMED WHEN IT IS SAVED. On /estimates/new nothing is written: the lines live on this
 * screen until Save estimate, which creates the estimate (POST /api/estimates) and every line (POST .../lines and
 * .../lines/custom), each with an id minted here so a retried save returns what it already made.
 *
 * A SAVED ESTIMATE IS WRITTEN AS IT IS CHANGED, through the same routes the web workspace commits with: POST lines,
 * PATCH /lines/{id}, DELETE /lines/{id}. Writes go one at a time, in order; once they settle, the revision is read back
 * from the server and that copy is what the screen shows. A removal waits a few seconds so it can be undone, and is
 * sent at once before anything that reads the saved lines (Calculate, leaving). */

export default function Studio({ me }: { me: Me }) {
  const { estimateId } = useParams();
  const isNew = estimateId === "new";
  const [sp] = useSearchParams();
  const nav = useNavigate();

  const [loaded, reload, loadError] = useLoad<any>(async () => {
    if (isNew) return null;
    const est = await api.get(`/api/estimates/${estimateId}`);
    const latest = est.revisions?.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? est.revisions?.at(-1);
    const rev = latest ? await api.get(`/api/revisions/${latest.revision_id}`) : null;
    return { estimate: est, revision: rev };
  }, [estimateId]);
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const [platformData] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);

  // ---------- the unsaved estimate (/estimates/new) ----------
  const [drafts, setDrafts] = useState<any[]>([]);
  const [draftName, setDraftName] = useState("");
  const [draftClient, setDraftClient] = useState("");
  const [saving, setSaving] = useState(false);
  const newEstimateId = useRef(newId());
  const savedDrafts = useRef<Set<string>>(new Set());
  // once saved, the drafts stay on screen until the server's copy of the estimate has arrived
  useEffect(() => { if (!isNew && loaded?.revision && drafts.length) setDrafts([]); }, [isNew, loaded, drafts.length]);

  // ---------- the write queue (a saved estimate) ----------
  const queue = useRef<Promise<any>>(Promise.resolve());
  const inFlight = useRef(0);
  const [busy, setBusy] = useState(0);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const [error, setError] = useState<any>(null);
  const [opt, setOpt] = useState<{ patches: Record<string, any>; adds: any[] }>({ patches: {}, adds: [] });
  const settle = useCallback(async () => { await reload(); if (inFlight.current === 0) setOpt({ patches: {}, adds: [] }); }, [reload]);
  const write = useCallback(<T,>(fn: () => Promise<T>): Promise<T | null> => {
    inFlight.current += 1; setBusy((b) => b + 1);
    const p = queue.current.then(fn).then((r) => { setSavedAt(new Date()); return r; })
      .catch((e) => { setError(e); return null; })
      .finally(() => { inFlight.current -= 1; setBusy((b) => b - 1); if (inFlight.current === 0) void settle(); });
    queue.current = p.catch(() => null);
    return p;
  }, [settle]);

  // ---------- removals that can be undone ----------
  const [hidden, setHidden] = useState<Record<string, true>>({});
  const timers = useRef<Record<string, number>>({});
  const [undo, setUndo] = useState<{ name: string; go: () => void } | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const sendDelete = useCallback((id: string) => {
    window.clearTimeout(timers.current[id]); delete timers.current[id];
    return write(async () => { try { await api.del(`/api/lines/${id}`); } catch (e: any) { if (e?.status !== 404) throw e; } })
      .then(() => setHidden((h) => { const { [id]: _d, ...rest } = h; return rest; }));
  }, [write]);
  const flushDeletes = useCallback(async () => { await Promise.all(Object.keys(timers.current).map((id) => sendDelete(id))); await queue.current; }, [sendDelete]);
  useEffect(() => () => { for (const id of Object.keys(timers.current)) { window.clearTimeout(timers.current[id]); void api.del(`/api/lines/${id}`).catch(() => {}); } }, []);
  useEffect(() => { if (!undo) return; const t = window.setTimeout(() => setUndo(null), 6000); return () => window.clearTimeout(t); }, [undo]);
  useEffect(() => { if (!toast) return; const t = window.setTimeout(() => setToast(null), 3200); return () => window.clearTimeout(t); }, [toast]);
  // the unsaved estimate exists only here: closing the page would lose it
  useEffect(() => {
    if (!isNew || !drafts.length) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [isNew, drafts.length]);

  const [detail, setDetail] = useState<{ item?: any } | null>(null);
  // items added with +, waiting for their level and quantity; nothing is written until a level is chosen
  const [picked, setPicked] = useState<Array<{ key: string; item: any }>>([]);
  const pick = (item: any) => { if (!picked.some((p) => p.item.si_id === item.si_id)) setPicked((p) => [{ key: newId(), item }, ...p]); window.setTimeout(() => document.getElementById("zr-newlines")?.scrollIntoView({ behavior: "smooth", block: "nearest" }), 60); };
  const [customOpen, setCustomOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [calcOpen, setCalcOpen] = useState(false);
  const [last, setLast] = useState<string | null>(null);

  const estimate = isNew ? { estimate_id: null, estimate_name: draftName, client_name: draftClient, status: "DRAFT" } : loaded?.estimate;
  const revision = isNew ? null : loaded?.revision;
  const editable = isNew || (!!revision && ["DRAFT", "CALCULATED"].includes(revision.status) && estimate?.status !== "ARCHIVED");
  const scopeRules = revision?.scope_rules ?? null;
  const counted: string[] = scopeRules?.counted_roles ?? [];
  const roles: string[] = vocab?.roles ?? [];
  const platformList: any[] = platformData?.platforms ?? [];
  const platformNames: string[] = platformList.map((p) => p.platform_name);

  const lines: any[] = useMemo(() => {
    if (isNew || (!revision && drafts.length)) return drafts;
    if (!revision) return [];
    const base = revision.lines.filter((l: any) => !hidden[l.line_id]).map((l: any) => (opt.patches[l.line_id] ? { ...l, ...opt.patches[l.line_id] } : l));
    const known = new Set(base.map((l: any) => l.line_id));
    return [...base, ...opt.adds.filter((a) => !known.has(a.line_id))];
  }, [isNew, revision, drafts, hidden, opt]);
  const scopeHours = lines.reduce((s, l) => s + hoursNow(l), 0);
  const incomplete = lines.filter((l) => missingOf(l).length).map((l) => ({ ...l, missing: missingOf(l) }));
  const fe = revision?.full_estimate;
  const settling = busy > 0 || Object.keys(hidden).length > 0 || opt.adds.length > 0 || Object.keys(opt.patches).length > 0;
  const priced = !isNew && !!fe && !revision?.calculation_stale && !settling;
  const bump = useBump(`${lines.length}|${Math.round(scopeHours * 100)}`);

  // ---------- the actions ----------
  const nextNo = () => Math.max(0, ...lines.map((l) => Number(l.line_no) || 0)) + 1;
  const flash = (id: string) => { setLast(id); window.setTimeout(() => setLast((x) => (x === id ? null : x)), 1300); };
  const libraryLine = (item: any, level: number, quantity: number, id: string) => ({
    line_id: id, line_no: nextNo(), line_kind: "GSIM", si_id: item.si_id, pending: !isNew, draft: isNew,
    snap_platform: item.platform_name, snap_group: item.group_name, snap_template_name: item.template_name, snap_description: item.description,
    snap_assumptions: item.assumptions, snap_estimating_factor: item.estimating_factor, snap_role: item.role_name,
    snap_level_1_hours: item.level_1_hours, snap_level_2_hours: item.level_2_hours, snap_level_3_hours: item.level_3_hours,
    snap_scoping_guidance: item.scoping_guidance, snap_scoping_questions: item.scoping_questions, offering_label: item.primary_offering_name ?? null,
    selected_complexity: level, quantity, deal_assumptions: null, adjusted_hours: null, adjustment_reason: null, chosen_role: null, missing: [],
  });
  const addItem = (item: any, level: number, quantity = 1) => {
    if (!editable) return;
    const id = newId();
    const line = libraryLine(item, level, quantity, id);
    flash(id);
    if (isNew) { setDrafts((d) => [...d, line]); return; }
    setOpt((o) => ({ ...o, adds: [...o.adds, line] }));
    void write(() => api.post(`/api/revisions/${revision.revision_id}/lines`, { si_id: item.si_id, quantity, selected_complexity: level, deal_assumptions: null, line_id: id }));
  };
  const addCustom = (form: any) => {
    if (!editable) return;
    const id = newId();
    const line = {
      line_id: id, line_no: nextNo(), line_kind: "CUSTOM", si_id: null, pending: !isNew, draft: isNew,
      snap_platform: form.platform, snap_group: form.group, snap_template_name: form.template_name, snap_description: form.description,
      snap_assumptions: form.assumptions, snap_estimating_factor: form.estimating_factor, snap_role: form.role,
      snap_level_1_hours: form.level_1_hours, snap_level_2_hours: form.level_2_hours, snap_level_3_hours: form.level_3_hours,
      snap_scoping_guidance: null, snap_scoping_questions: null, selected_complexity: form.selected_complexity, quantity: form.quantity,
      deal_assumptions: null, adjusted_hours: null, adjustment_reason: null, missing: [],
    };
    flash(id);
    if (isNew) { setDrafts((d) => [...d, line]); return; }
    setOpt((o) => ({ ...o, adds: [...o.adds, line] }));
    void write(() => api.post(`/api/revisions/${revision.revision_id}/lines/custom`, { ...form, line_id: id }));
  };
  const patchLine = (line: any, patch: any) => {
    if (!editable) return;
    if (isNew) { setDrafts((d) => d.map((l) => (l.line_id === line.line_id ? { ...l, ...shown(patch, l) } : l))); return; }
    setOpt((o) => ({ ...o, patches: { ...o.patches, [line.line_id]: { ...(o.patches[line.line_id] ?? {}), ...shown(patch, line) } } }));
    const { chosen_role: _screen, ...body } = patch;
    void write(() => api.patch(`/api/lines/${line.line_id}`, body));
  };
  const duplicate = (l: any) => {
    if (!editable) return;
    const id = newId();
    flash(id);
    if (isNew) { setDrafts((d) => [...d, { ...l, line_id: id, line_no: nextNo() }]); return; }
    void write(() => createOnServer(revision.revision_id, l, id));
  };
  const removeLine = (l: any) => {
    if (!editable || l.pending) return;
    if (isNew) {
      const at = drafts.findIndex((d) => d.line_id === l.line_id);
      setDrafts((d) => d.filter((x) => x.line_id !== l.line_id));
      setUndo({ name: nameOf(l), go: () => { setDrafts((d) => { const n = [...d]; n.splice(Math.min(at, n.length), 0, l); return n; }); setUndo(null); } });
      return;
    }
    setHidden((h) => ({ ...h, [l.line_id]: true }));
    timers.current[l.line_id] = window.setTimeout(() => { void sendDelete(l.line_id); }, 6000);
    setUndo({ name: nameOf(l), go: () => { window.clearTimeout(timers.current[l.line_id]); delete timers.current[l.line_id]; setHidden((h) => { const { [l.line_id]: _d, ...rest } = h; return rest; }); setUndo(null); } });
  };
  const swapToLibrary = async (l: any, siId: string) => {
    try { const item = await api.get(`/api/scope-items/${siId}`); addItem(item, l.selected_complexity ?? 2, Number(l.quantity) || 1); removeLine(l); }
    catch (e) { setError(e); }
  };
  const promote = (l: any) => void write(async () => { await api.post(`/api/lines/${l.line_id}/promote`, {}); setToast(`${nameOf(l)} proposed to the shared library.`); });

  /** Save estimate: the unsaved estimate and every line, written now. Returns the ids, or null (the reason is on screen). */
  const saveNew = async (): Promise<{ estimateId: string; revisionId: string } | null> => {
    if (!draftName.trim()) { setError({ message: "Name the estimate to save it." }); return null; }
    setSaving(true); setError(null);
    try {
      const est = await api.post("/api/estimates", { estimate_id: newEstimateId.current, estimate_name: draftName.trim(), client_name: draftClient.trim() || null });
      const revisionId = est.revisions[0].revision_id;
      for (const d of drafts) {
        if (savedDrafts.current.has(d.line_id)) continue;
        await createOnServer(revisionId, d, d.line_id);
        savedDrafts.current.add(d.line_id);
      }
      setSavedAt(new Date());
      nav(`/estimates/${est.estimate_id}`, { replace: true });
      return { estimateId: est.estimate_id, revisionId };
    } catch (e) { setError(e); return null; } finally { setSaving(false); }
  };

  const leave = async () => {
    if (isNew) {
      if (drafts.length && !(await dialogs.confirm(`This estimate is not saved. Leave and lose its ${drafts.length} ${drafts.length === 1 ? "line" : "lines"}?`))) return;
      nav("/"); return;
    }
    await flushDeletes();
    const left = (revision?.lines.length ?? 0) - Object.keys(hidden).length + opt.adds.length;
    if (revision && left <= 0 && !revision.latest_run && estimate?.status === "DRAFT") {
      try { await api.del(`/api/estimates/${estimateId}`); } catch { /* refused or gone: the way out is still the way out */ }
    }
    nav("/");
  };
  // the preview and the calculation read the saved lines, so whatever is still on its way is sent first
  const openCalc = async () => { if (picked.length) { setError({ message: `Choose a complexity tier for ${picked.length === 1 ? "the new line" : `the ${picked.length} new lines`}, or remove ${picked.length === 1 ? "it" : "them"}, before the full estimate.` }); document.getElementById("zr-newlines")?.scrollIntoView({ behavior: "smooth", block: "start" }); return; } if (!isNew) await flushDeletes(); setCalcOpen(true); };
  // the adjusting factors last chosen for this estimate: kept on this device when a calculation succeeds, and read from an earlier
  // calculated revision; they fill the dialog when this revision has none of its own yet
  const factorKey = `zr-factors:${estimateId}`;
  const remembered = (() => {
    try { const v = JSON.parse(window.localStorage.getItem(factorKey) ?? "null"); if (v && v.overall_complexity) return v; } catch { /* nothing kept */ }
    const prior = (estimate?.revisions ?? []).filter((r: any) => r.revision_id !== revision?.revision_id && r.status !== "DRAFT" && r.overall_complexity).at(-1);
    return prior ? { overall_complexity: prior.overall_complexity, risk_level: prior.risk_level, new_logo: prior.new_logo, delivery_location: prior.delivery_location } : null;
  })();
  const chosenHere = (revision?.gates ?? []).some((g: any) => g.id === "G5" && g.ok);
  const factorsRevision = revision && !chosenHere && remembered
    ? { ...revision, ...remembered, gates: [...(revision.gates ?? []).filter((g: any) => g.id !== "G5"), { id: "G5", ok: true, problems: [] }] }
    : revision;
  const toResults = () => nav(`/estimates/${estimateId}/results/${revision.revision_id}`);

  if (!isNew && loadError && !loaded) {
    return <div className="zr"><main className="zr-wrap"><div className="zr-note err" role="alert">{loadError.message}<button className="b sm" onClick={() => void reload()}>Try again</button></div>
      <p><button className="lk" onClick={() => nav("/")}>← My estimates</button></p></main></div>;
  }
  if (!isNew && (!estimate || (!revision && !drafts.length))) return <div className="zr"><main className="zr-wrap"><div className="zr-empty">Opening the estimate…</div></main></div>;

  const saveText = isNew ? (drafts.length ? "Not saved yet" : "Nothing to save yet")
    : error ? "A change was not saved" : busy ? "Saving…" : savedAt ? `All changes saved · ${since(savedAt)}` : "All changes saved";
  // the gates the lines cannot show for themselves (the server's answer for the saved lines); G5 is asked by Calculate
  const otherGates: any[] = isNew || settling ? [] : (revision?.gates ?? []).filter((g: any) => !g.ok && g.blocks !== false && g.id !== "G5");
  const shownLines = lines.map((l: any) => ({ ...l, missing: missingOf(l) })).sort((a: any, b: any) => Number(b.missing.length > 0) - Number(a.missing.length > 0));
  const leftOut = shownLines.filter((l: any) => notCounted(l, scopeRules));
  const leftOutHours = leftOut.reduce((s: number, l: any) => s + (hoursNow(l) || 0), 0);
  const architect = scopeRules && leftOut.some((l: any) => String(roleUsed(l)).trim().toLowerCase() === String(scopeRules.architect_role).trim().toLowerCase());
  const clearAll = async () => {
    setClearOpen(false);
    if (isNew) { setDrafts([]); return; }
    await flushDeletes();
    await write(() => api.post(`/api/revisions/${revision.revision_id}/lines/clear`, { confirm: true }));
  };
  const stubRevision = { gates: [], rules_in_force: null, full_estimate: null };

  return (
    <div className="zr zw" data-testid="zr-studio">
      {/* the build bar: where you are, what is in it, whether it is saved, and the one way forward */}
      <section className="zr-dark zw-bar">
        <div className="zw-bar-in">
          <button type="button" className="zw-back" onClick={() => void leave()} data-testid="zr-back-home">‹ My estimates</button>
          <div className="zw-name">
            {isNew ? (
              <form className="zw-nameform" onSubmit={(e) => { e.preventDefault(); void saveNew(); }}>
                <input value={draftName} onChange={(e) => setDraftName(e.target.value)} placeholder="Untitled estimate" aria-label="Estimate name" data-testid="zr-draft-name" />
                <input value={draftClient} onChange={(e) => setDraftClient(e.target.value)} placeholder="Client" aria-label="Client" className="c" />
                <button type="submit" className="b pri sm" disabled={saving || !draftName.trim() || !drafts.length} data-testid="zr-save-new"
                        title={!drafts.length ? "Add scope first" : !draftName.trim() ? "Name the estimate to save it" : undefined}>{saving ? "Saving…" : "Save estimate"}</button>
              </form>
            ) : <Rename estimate={estimate} editable={editable} onRename={(n, c) => write(async () => { await api.patch(`/api/estimates/${estimate.estimate_id}`, { estimate_name: n, client_name: c || null }); })} />}
            <span className={`zw-saved${busy ? " busy" : ""}${error ? " err" : ""}${isNew ? " draft" : ""}`} aria-live="polite" data-testid="zr-saved"><i />{saveText}{isNew && drafts.length > 0 && !draftName.trim() ? " · name it to save" : ""}</span>
          </div>
          <div className="zw-figs">
            <div><span>Lines</span><b className={bump} data-testid="zr-line-count">{lines.length}</b></div>
            <div><span>Scope hours</span><b className={bump} data-testid="zr-scope-hours">{hrs(scopeHours)}</b></div>
            <div className="pr"><span>Price {settling && !isNew && <i className="dot" />}</span>
              {priced ? <b data-testid="zr-price">{usd0(revision.include_contingency ? fe.totals.revenue_with_contingency : fe.totals.revenue)}<small> · {timelineOf(fe).totalWeeks} wk</small></b>
                : <em data-testid="zr-price">{lines.length ? (fe && !isNew ? "Changed · recalculate" : "When you calculate") : "—"}</em>}</div>
          </div>
          <div className="zw-acts">
            {priced && <button type="button" className="b ghost-d" onClick={toResults} data-testid="zr-view-fe">View full estimate</button>}
            <button type="button" className="b pri" disabled={!lines.length || !editable} onClick={() => void openCalc()} data-testid="zr-calculate">{priced ? "Recalculate" : "Proceed to full estimate"} →</button>
          </div>
        </div>
      </section>

      {(error || !editable) && (
        <div className="zw-notes">
          {error && <div className="zr-note err" role="alert">{error.message}{!isNew && " The screen shows what the Estimator holds now."}<button className="b sm" onClick={() => setError(null)}>Dismiss</button></div>}
          {!editable && <div className="zr-note">This revision is {String(revision?.status).toLowerCase()} and cannot be changed. Open the full estimate to start a new revision.{fe && <button className="b sm" onClick={toResults}>Open the full estimate</button>}</div>}
        </div>
      )}

      <div className="zw-panes">
        <section className="zw-pane left in" aria-label="Add scope">
          <div className="zw-ph"><b>Add scope</b><span>Browse by platform, capability, offering or delivery service, or search. Press + Add on an item, then choose its complexity tier and quantity in the estimate lines. Details has everything about it.</span></div>
          <Catalogue mode="add" platforms={platformList} lines={lines} editable={editable} compact
                     onAdd={(it, lv) => addItem(it, lv)} onPick={pick} picked={picked.map((p) => p.item.si_id)} onDetails={(item) => setDetail({ item })}
                     onLine={(l) => document.getElementById(`ln-${l.line_id}`)?.scrollIntoView({ behavior: "smooth", block: "center" })}
                     onCustom={() => { setCustomOpen(true); window.setTimeout(() => document.getElementById("zr-custom")?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); }} />
        </section>

        {/* the estimate lines: the application's own line, its Details and Adjust panels, unchanged */}
        <section className="zw-pane right cart in" aria-label="Estimate lines" style={{ animationDelay: "60ms" }}>
          <div className="cart-head">
            <div className="title">Estimate lines</div>
            <span className="count">{lines.length} · <b>{fmt(scopeHours)} h</b></span>
            <span className="spacer" />
            <button className="secondary compact" onClick={() => setCustomOpen(!customOpen)} disabled={!editable} data-testid="open-custom">+ Custom</button>
            <button className="danger-outline compact" data-testid="clear-lines" disabled={!editable || lines.length === 0} title="Remove every line from this estimate" onClick={() => setClearOpen(true)}>Clear all</button>
            {canUseLibrary(me) && <button className="linklike" onClick={() => setLibraryOpen(true)} data-testid="open-library">+ Library</button>}
          </div>
          <div id="zr-custom" />
          {customOpen && <CustomLineForm chooseLevel onClose={() => setCustomOpen(false)} onAdd={(form: any) => addCustom(form)} />}
          {clearOpen && (
            <div className="confirm-clear" role="alertdialog" aria-label="Remove all lines" data-testid="confirm-clear-lines">
              <span>Remove all {lines.length} {lines.length === 1 ? "line" : "lines"} from this estimate?{isNew ? "" : " This cannot be undone."}</span>
              <button className="danger-outline compact" data-testid="confirm-clear-yes" onClick={() => void clearAll()}>Remove all</button>
              <button className="secondary compact" onClick={() => setClearOpen(false)}>Keep</button>
            </div>
          )}
          {lines.length === 0 && !customOpen && !picked.length && (
            <div className="cart-empty" data-testid="cart-empty">Add items from the catalogue{isNew ? "" : ", import an SDW"}, or create a custom line. Every line's level is your choice.</div>
          )}
          {lines.length > 0 && (otherGates.length > 0
            ? <div className="stopbar" role="status" data-testid="gate-message">No full estimate yet. {otherGates.flatMap((g: any) => g.problems.map((p: any) => p.text)).join(" ")}</div>
            : <div className="gobar" role="status" data-testid="gate-clear"><span>{incomplete.length ? "The scope is ready for the full estimate." : "The scope is complete: every line has a role."}</span></div>)}
          {incomplete.length > 0 && (
            <div className="noticebar" role="status" data-testid="incomplete-bar">
              {incompleteSummary(incomplete)} The estimate is calculated with the hours {incomplete.length === 1 ? "it has" : "they have"}, 0 where there are none.
            </div>
          )}
          {leftOut.length > 0 && scopeRules && (
            <div className="noticebar" role="status" data-testid="not-counted-bar">
              <b>{leftOut.length} {leftOut.length === 1 ? "line" : "lines"}, {fmt(leftOutHours)} {leftOutHours === 1 ? "hour" : "hours"} in all, {leftOut.length === 1 ? "is" : "are"} not in the estimate:</b>{" "}
              {leftOut.map((l: any) => `line ${l.line_no}`).join(", ")}. {architect ? `${scopeRules.why} ${scopeRules.why_architect}` : scopeRules.why} {scopeRules.what_to_do}
            </div>
          )}
          <div id="zr-newlines" />
          <div className="cart-lines">
            {picked.map((p) => (
              <PendingLine key={p.key} item={p.item} onRemove={() => setPicked((x) => x.filter((y) => y.key !== p.key))}
                           onChoose={(level, qty) => { addItem(p.item, level, qty); setPicked((x) => x.filter((y) => y.key !== p.key)); }} />
            ))}
            {shownLines.map((line: any) => (
              <div key={line.line_id} id={`ln-${line.line_id}`} className={line.line_id === last ? "zr-land" : undefined}>
                <CartLine line={line} scopeRules={notCounted(line, scopeRules) ? scopeRules : null} counted={counted} editable={editable && !line.pending}
                          act={(fn: () => Promise<any>, message?: string) => write(async () => { const r = await fn(); if (message) setToast(message); return r; })}
                          me={me} roles={roles} platforms={platformNames}
                          onStage={(patch: any) => patchLine(line, patch)} onSaveLine={(patch: any) => patchLine(line, patch)}
                          onRemove={() => removeLine(line)} onSwap={(siId: string) => swapToLibrary(line, siId)} />
              </div>
            ))}
          </div>
          {undo && <div className="zr-undo in" style={{ margin: "10px 16px" }}>Removed {undo.name}<button type="button" onClick={undo.go} data-testid="zr-undo">Undo</button></div>}
          {lines.length > 0 && (
            <div className="zw-cartfoot">
              <span>Scope total <b className={bump}>{fmt(scopeHours)} h</b></span>
              <button type="button" className="b pri" disabled={!editable} onClick={() => void openCalc()}>{priced ? "Recalculate" : "Proceed to full estimate"} →</button>
            </div>
          )}
        </section>
      </div>

      {detail?.item && <ItemDetails item={detail.item} editable={editable} onPick={(item: any) => { pick(item); setDetail(null); }} inScope={lines.filter((l) => l.si_id === detail.item.si_id)}
                                    onClose={() => setDetail(null)} onAdd={(item, level, qty) => { addItem(item, level, qty); setDetail(null); }} />}
      {libraryOpen && (
        <AddToLibrary revisionId={revision?.revision_id ?? null}
                      ensureRevision={async () => { if (!isNew) return revision.revision_id; const ids = await saveNew(); if (!ids) throw new Error("Name the estimate and save it before adding a line to it."); return ids.revisionId; }}
                      onClose={() => setLibraryOpen(false)}
                      act={(fn: () => Promise<any>, message?: string) => write(async () => { const r = await fn(); if (message) setToast(message); return r; })} />
      )}
      {calcOpen && (
        <SettingsModal revision={factorsRevision ?? stubRevision} editable={editable} onClose={() => setCalcOpen(false)}
                       onProceed={async (form: any) => {
                         let ids: { estimateId: string; revisionId: string } | null = null;
                         if (isNew) {
                           if (!draftName.trim()) return { message: "Name the estimate in the bar above first: it is saved before it is calculated." };
                           ids = await saveNew(); if (!ids) return { message: "The estimate could not be saved, so there is nothing to calculate yet." };
                         } else { await flushDeletes(); await queue.current; ids = { estimateId: estimateId!, revisionId: revision.revision_id }; }
                         try {
                           await api.post(`/api/revisions/${ids.revisionId}/calculate`, { complexity: form.overall_complexity, risk: form.risk_level, new_logo: form.new_logo, location: form.delivery_location });
                           try { window.localStorage.setItem(`zr-factors:${ids.estimateId}`, JSON.stringify({ overall_complexity: form.overall_complexity, risk_level: form.risk_level, new_logo: form.new_logo, delivery_location: form.delivery_location })); } catch { /* not kept */ }
                           nav(`/estimates/${ids.estimateId}/results/${ids.revisionId}`);
                           return null;
                         } catch (e) { if (!isNew) await reload(); return e; }
                       }} />
      )}
      {toast && <div className="zr-toast" role="status">{toast}</div>}
    </div>
  );
}

/** One line written to the server: a library line or a custom one, then what was changed on it (an override, notes,
 * a role chosen for a library line). Used to save an unsaved estimate and to duplicate a line. */
async function createOnServer(revisionId: string, l: any, id: string) {
  if (l.line_kind === "CUSTOM") {
    await api.post(`/api/revisions/${revisionId}/lines/custom`, {
      template_name: l.snap_template_name, platform: l.snap_platform, group: l.snap_group || "Custom", description: l.snap_description || null,
      assumptions: l.snap_assumptions || null, scoping_guidance: l.snap_scoping_guidance || null, scoping_questions: l.snap_scoping_questions || null,
      estimating_factor: l.snap_estimating_factor || null, role: l.snap_role || "", quantity: Number(l.quantity),
      level_1_hours: l.snap_level_1_hours, level_2_hours: l.snap_level_2_hours, level_3_hours: l.snap_level_3_hours,
      selected_complexity: l.selected_complexity, line_id: id,
    });
  } else {
    await api.post(`/api/revisions/${revisionId}/lines`, {
      si_id: l.si_id, quantity: Number(l.quantity), selected_complexity: l.selected_complexity, deal_assumptions: l.deal_assumptions ?? null, line_id: id,
      ...(l.chosen_role ? { role: l.chosen_role } : {}),
    });
  }
  const after: any = {};
  if (l.adjusted_hours != null && l.adjusted_hours !== "") { after.adjusted_hours = Number(l.adjusted_hours); after.adjustment_reason = l.adjustment_reason ?? ""; after.clear_override = false; }
  if (l.line_kind === "CUSTOM" && l.deal_assumptions) after.deal_assumptions = l.deal_assumptions;
  if (Object.keys(after).length) await api.patch(`/api/lines/${id}`, after);
}

/** The fields a PATCH sends, as the line shows them (while the write is on its way, or on an unsaved estimate). */
function shown(patch: any, line: any): any {
  const out: any = {};
  for (const [k, v] of Object.entries(patch)) {
    if (k === "clear_override") continue;
    if (k === "role") { if (line.line_kind === "CUSTOM") out.snap_role = v; else out.chosen_role = v === line.snap_role ? null : v; continue; }
    if (["template_name", "platform", "level_1_hours", "level_2_hours", "level_3_hours"].includes(k)) { out[`snap_${k}`] = v; continue; }
    out[k] = v;
  }
  const miss = (line.missing ?? []).filter((m: string) => !(m === "hours" && patch.level_1_hours !== undefined) && !(m === "level" && patch.selected_complexity !== undefined) && !(m === "quantity" && patch.quantity !== undefined));
  out.missing = miss;
  if (patch.selected_complexity !== undefined || patch.quantity !== undefined) out.staged = [...(line.staged ?? []), ...Object.keys(patch)];
  return out;
}

function since(d: Date) {
  const s = Math.round((Date.now() - d.getTime()) / 1000);
  return s < 30 ? "just now" : d.toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function Rename({ estimate, editable, onRename }: { estimate: any; editable: boolean; onRename: (name: string, client: string) => Promise<any> }) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(estimate.estimate_name);
  const [client, setClient] = useState(estimate.client_name ?? "");
  useEffect(() => { if (!editing) { setName(estimate.estimate_name); setClient(estimate.client_name ?? ""); } }, [estimate, editing]);
  if (!editing) return <span className="nm" data-testid="zr-estimate-name">{estimate.estimate_name}{editable && <button className="ed" onClick={() => setEditing(true)}>Rename</button>}</span>;
  return (
    <form className="zr-save" onSubmit={async (e) => { e.preventDefault(); if (!name.trim()) return; setEditing(false); await onRename(name.trim(), client.trim()); }}>
      <input value={name} onChange={(e) => setName(e.target.value)} aria-label="Estimate name" autoFocus />
      <input value={client} onChange={(e) => setClient(e.target.value)} aria-label="Client" placeholder="Client" className="c" />
      <button className="b pri sm" type="submit" disabled={!name.trim()}>Save</button>
      <button className="b ghost-d sm" type="button" onClick={() => setEditing(false)}>Cancel</button>
    </form>
  );
}

// =====================================================================================================
// Details of a catalogue item: the application's own record (the 13 source fields, verbatim), and in an estimate the
// three levels to add it at. Nothing is chosen for the person: the level is theirs.
// =====================================================================================================

export function ItemDetails({ item, editable, inScope, onClose, onAdd, onPick, browse }:
  { item: any; editable: boolean; inScope: any[]; onClose: () => void; onAdd: (item: any, level: number, qty: number) => void; onPick?: (item: any) => void; browse?: boolean }) {
  const [qty, setQty] = useState<number>(1);
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [onClose]);
  const status = item.linkage_status ?? item.offering_link_state;
  return (
    <div className="zr-scrim" onClick={onClose}>
      <div className="zr-recmodal" role="dialog" aria-modal="true" aria-label={`Details of ${item.template_name}`} onClick={(e) => e.stopPropagation()}>
        <div className="zr-rechd"><span className="t">Description, guidance &amp; questions</span><span className="s">the 13 source fields, verbatim</span></div>
        <div className="zr-recbd">
          <ScopeItemRecord item={item} badges={status ? <span className={`badge ${String(status).toLowerCase()}`}>{String(status).replace(/_/g, " ")}</span> : undefined} />
          {(item.primary_offering_name || item.offering_link_status) && (
            <p className="zr-recoff"><b>Offering</b> {item.primary_offering_name
              ? `${item.primary_offering_name}${item.primary_data_product_offering_name ? ` · ${item.primary_data_product_offering_name}` : ""}`
              : item.offering_link_status === "DELIVERY_SERVICE" ? "Delivery service" : item.offering_link_status === "ENABLING" ? "Enabling work (platform set-up)" : "No productised offering"}
              {item.aligned_sub_cap_name ? <> · <b>Capability</b> {item.aligned_sub_cap_name}</> : null}</p>
          )}
          {!browse && inScope.length > 0 && <p className="zr-recnote">Already in this estimate at {inScope.map((l) => `${levelName(l.selected_complexity)} × ${hrs(l.quantity)}`).join(", ")}.</p>}
        </div>
        <div className="zr-recft">
          {!browse && onPick && <button type="button" className="primary" disabled={!editable} onClick={() => onPick(item)} data-testid="zr-details-pick">+ Add to estimate</button>}
          {!browse && !onPick && (
            <>
              <span className="lab">Quantity</span>
              <span className="zr-step"><button type="button" aria-label="Less" disabled={qty <= 1} onClick={() => setQty(Math.max(1, Math.ceil(qty) - 1))}>−</button><b>{hrs(qty)}</b><button type="button" aria-label="More" onClick={() => setQty(Math.floor(qty) + 1)}>+</button></span>
              <span className="lab">Add at</span>
              {LEVELS.map((lv) => (
                <button key={lv.n} type="button" className="zr-addlv" disabled={!editable || item[lv.key] == null} onClick={() => onAdd(item, lv.n, qty)} data-testid={`zr-drawer-add-${lv.n}`}>
                  {lv.short} · {hrs(Number(item[lv.key] ?? 0) * qty)} h
                </button>
              ))}
            </>
          )}
          <span style={{ flex: 1 }} />
          <button type="button" className="secondary" onClick={onClose}>Close</button>
        </div>
      </div>
    </div>
  );
}

// =====================================================================================================
// An item added with +: a line in the estimate's own markup whose complexity tier is still to be chosen. Choosing the tier
// adds it (POST .../lines); nothing is chosen for the person and nothing is written before then.
// =====================================================================================================

function PendingLine({ item, onChoose, onRemove }: { item: any; onChoose: (level: number, qty: number) => void; onRemove: () => void }) {
  const [qty, setQty] = useState<number>(1);
  const unit = factorMode(item.estimating_factor) === "PER_UNIT" ? String(item.estimating_factor).trim() : null;
  return (
    <div className="ln cart-line incomplete zr-pending" data-testid={`zr-pending-${item.si_id}`}>
      <div className="ln-row">
        <span className="ln-no">+</span>
        <span className="line-head"><span className="nm">{item.template_name}</span></span>
        <span className="ln-hrs"><span className="v">— h</span><small className="calc">choose a tier</small></span>
        <button className="ln-x" aria-label={`Remove ${item.template_name}`} title="Remove" onClick={onRemove}>×</button>
        <div className="ln-meta">
          <span className="siid">{item.si_id}</span>
          <span className="plat">{item.platform_name}</span>
          <span className="flagmark needs">Needs a complexity tier</span>
        </div>
      <div className="ln-r3">
        <div className="ln-ctl">
          <select className="ln-tier" value="" aria-label="Complexity tier" data-testid={`zr-pending-tier-${item.si_id}`}
                  onChange={(e) => { const n = Number(e.target.value); if (n) onChoose(n, qty); }}>
            <option value="" disabled>Choose a tier…</option>
            {LEVELS.map((lv) => <option key={lv.n} value={lv.n} disabled={item[lv.key] == null}>{lv.short} · {hrs(item[lv.key])} h</option>)}
          </select>
          <div className="qtystep" title={unit ? `Quantity · ${unit}` : "Quantity"}>
            <button className="secondary" disabled={qty <= 1} aria-label="One fewer" onClick={() => setQty(Math.max(1, Math.ceil(qty) - 1))}>−</button>
            <input type="number" min={1} step="any" inputMode="decimal" aria-label="Quantity" key={`q-${qty}`} defaultValue={qty}
                   onBlur={(e) => { const n = Number(e.target.value); if (Number.isFinite(n) && n > 0) setQty(n); }} />
            {unit && <span className="unit ellipsis" title={unit}>{unit}</span>}
            <button className="secondary" aria-label="One more" onClick={() => setQty(Math.floor(qty) + 1)}>+</button>
          </div>
        </div>
      </div>
      </div>
    </div>
  );
}
