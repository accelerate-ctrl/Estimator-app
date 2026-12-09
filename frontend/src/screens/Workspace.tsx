import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { canUseLibrary, type Me } from "../App";
import AddToLibrary from "../components/AddToLibrary";
import ScopeItemRecord, { fromLineSnapshot } from "../components/ScopeItemRecord";
import CatalogueBrowser from "../components/CatalogueBrowser";
import { resolutionLabel, Badge, ErrorNotice, Notice, TIERS, TIER_LABELS, factorLabel, factorMode, isFixedWithQuantity, startDownload, useLoad, dialogs } from "../components/common";

/** The estimate workspace in the prototype's build shape: the build bar, the
 * catalogue with its facet rail, the Estimate lines panel with its two ways of
 * adding scope of your own — a custom line for this estimate, or a proposal to
 * the shared library — and the scope summary along the bottom. */
/** The id a staged line will carry when it reaches the server.
 *
 * Generated on the client, before the line is ever sent, so the create call can
 * pass it as an idempotency key: the backend's two line-create endpoints and
 * POST /estimates all accept a client-supplied id and return the existing row
 * instead of making a second one (estimates.py). saveAll never used them, which
 * is what turned one mid-sequence refusal into duplicated lines on the next
 * Save. crypto.randomUUID is available in every browser this application
 * supports; the fallback keeps the dev server usable over plain http, where
 * older browsers withhold it. */
function newLineId(): string {
  const c: any = globalThis.crypto;
  if (c?.randomUUID) return c.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    return (ch === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export default function Workspace({ me }: { me: Me }) {
  const { estimateId } = useParams();
  const [search, setSearch] = useSearchParams();
  const nav = useNavigate();
  const [errorState, setErrorState] = useState<any>(null);
  /** The same error, readable synchronously.
   *
   * State is not: an async caller that sets an error and then wants to hand it
   * to something else would read the value from its own closure, which is the
   * one from before. The settings modal needs exactly that — saveAll refuses,
   * and the modal has to render the reason rather than close itself. */
  const errorRef = useRef<any>(null);
  const error = errorState;
  const setError = (e: any) => { errorRef.current = e; setErrorState(e); };
  const [notice, setNotice] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  // the library's roles and platforms: what an incomplete custom line is completed from
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const [platformList] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [customOpen, setCustomOpen] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [warnings, setWarnings] = useState<any[] | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const headerRef = useRef<{
    flush: () => Promise<boolean>;
    reset: () => void;
    read: () => { name: string; client: string };
    focusName: () => void;
  } | null>(null);

  /* THE UNSAVED ESTIMATE.
   *
   * /estimates/new is a workspace with nothing behind it. No estimate row, no
   * revision, nothing on anyone's list — you build in it, press Save, and that
   * is the moment it is stored. Until then this screen is the only place it
   * exists, which is what "draft" has to mean for the word to be worth anything.
   *
   * The estimate and revision are synthesised locally so the rest of this screen
   * does not have to know: the catalogue, the lines panel, the working set and
   * the summary all read the same shapes they always did. What does have to know
   * is anything that talks to the server about a revision — Save, Import, Export
   * and Calculate — and each of those calls materialise() first, which is the
   * one place the estimate comes into existence.
   */
  const isNew = estimateId === "new";
  // set once materialise() has run: the ids the row was given, and the name and
  // client it was given them under
  const [made, setMade] = useState<{ estimateId: string; revisionId: string; name: string; client: string } | null>(null);
  const madeId = made?.estimateId ?? null;
  /** The in-flight creation, if there is one. See materialise. */
  const creating = useRef<Promise<{ estimateId: string; revisionId: string } | null> | null>(null);
  /** The id this workspace's estimate will have. Fixed for the life of the
   * screen so every attempt to create it is the same request. */
  // `null!` then filled on first use: useRef(newLineId()) would mint a fresh
  // UUID on every render and throw all but the first away.
  const newEstimateId = useRef<string | null>(null);
  if (newEstimateId.current === null) newEstimateId.current = newLineId();

  /* One loader for the estimate and its working revision, so a caller can wait
   * for the pair: Save waits for the server's copy before it clears the draft,
   * and nothing on screen goes blank in between.
   *
   * The synthetic estimate stays on screen from the moment the row is created
   * until its first load lands. The address changes underneath the workspace
   * at that moment (materialise replaces /estimates/new with the real id), and
   * a screen that went to "Loading…" there unmounted the settings modal and
   * swallowed the click that had just been made on it (PLAN.md §19.1, D1). */
  const [loaded, reloadAll, loadError] = useLoad<any>(async () => {
    if (isNew && !madeId) return null;
    const est = await api.get(`/api/estimates/${madeId ?? estimateId}`);
    const latest = est.revisions?.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? est.revisions?.at(-1);
    const rev = latest ? await api.get(`/api/revisions/${latest.revision_id}`) : null;
    return { estimate: est, revision: rev };
  }, [estimateId, madeId]);
  const unsaved = isNew && !madeId;
  const estimate = loaded?.estimate ?? ((isNew || madeId) ? {
    estimate_id: madeId,
    estimate_name: made?.name ?? search.get("name") ?? "",
    client_name: made?.client ?? search.get("client") ?? "",
    status: "DRAFT",
    revisions: [],
    unsaved,
  } : null);
  const revision = loaded?.revision ?? ((isNew || madeId) ? {
    revision_id: made?.revisionId ?? null, revision_no: 1, status: "DRAFT", lines: [], latest_run: null, unsaved,
  } : null);

  /* Nothing you type here reaches the database until you press Save.
   *
   * The panel is a working set: adding from the catalogue, changing a tier or a
   * quantity, writing an adjustment and removing a line all change what is in
   * front of you and nothing else. Save commits the whole set in one go. That is
   * what "draft" has to mean for the word to be worth anything — an estimate you
   * are still thinking about should not already be on the record. */
  const [edits, setEdits] = useState<Record<string, any>>({});
  const [adds, setAdds] = useState<any[]>([]);
  const [showIncomplete, setShowIncomplete] = useState(false);        // the list of lines to complete, folded by default
  const [removes, setRemoves] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [headerEdits, setHeaderEdits] = useState(0);
  const pending = Object.keys(edits).length + adds.length + removes.length + headerEdits;

  // NOTHING HERE HAS REACHED THE DATABASE YET. The working set is deliberately
  // client-side — "Nothing you type here reaches the database until you press
  // Save" — which means leaving the page destroys it, and there was no warning
  // of any kind: thirty staged lines went with one click, with nothing on the
  // server to come back to (PLAN.md §25).
  //
  // WHAT THIS COVERS, EXACTLY: closing the tab, reloading, and typing a new
  // address. It does NOT cover navigation inside the application — the top
  // bar's links and the browser's Back button are react-router transitions and
  // never reach beforeunload. The workspace's own "← My estimates" asks in
  // leave(); the top bar does not, and cannot without a router blocker, which
  // needs a data router this application does not use. That gap is real and is
  // recorded rather than papered over.
  //
  // Deliberately not registered when nothing is staged, so an ordinary exit
  // stays silent.
  useEffect(() => {
    if (!pending) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = "";        // the string is ignored by modern browsers; the cancel is what counts
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [pending]);

  const stage = (id: string, patch: any) =>
    id.startsWith("draft:")
      ? setAdds((prev) => prev.map((d) => (d.line_id === id
          ? { ...d, ...patch, ...(d.custom ? { ...shownOwnFields(patch), custom: { ...d.custom, ...ownFields(patch) } } : {}) }
          : d)))
      : setEdits((prev) => ({ ...prev, [id]: { ...(prev[id] ?? {}), ...patch } }));

  const stageAdd = (item: any, qty: number) =>
    setAdds((prev) => [...prev, {
      line_id: `draft:${item.si_id}:${Date.now()}:${prev.length}`,
      // The id this line will have on the server. Sent as the create call's
      // idempotency key so a retried Save cannot create the line twice — see
      // saveAll. The `draft:` line_id above stays the client-side key, because
      // the panel and the editors already index by it.
      new_line_id: newLineId(),
      draft: true, line_kind: "GSIM", si_id: item.si_id,
      snap_platform: item.platform_name, snap_group: item.group_name,
      snap_template_name: item.template_name, snap_description: item.description,
      snap_assumptions: item.assumptions ?? null, snap_estimating_factor: item.estimating_factor ?? null,
      snap_role: item.role_name,
      snap_level_1_hours: item.level_1_hours, snap_level_2_hours: item.level_2_hours,
      snap_level_3_hours: item.level_3_hours,
      // the record block shows a draft "as it will be snapshotted", guidance and questions included
      snap_scoping_guidance: item.scoping_guidance ?? null, snap_scoping_questions: item.scoping_questions ?? null,
      selected_complexity: 2, quantity: qty, deal_assumptions: null,
      adjusted_hours: null, adjustment_reason: null, resolved_hours: null,
      capability_attribution: [], offering_attribution: [],
    }]);

  const stageAddCustom = (form: any) =>
    setAdds((prev) => [...prev, {
      line_id: `draft:custom:${Date.now()}:${prev.length}`,
      new_line_id: newLineId(),
      draft: true, custom: form, line_kind: "CUSTOM", si_id: null,
      snap_platform: form.platform, snap_group: form.group, snap_template_name: form.template_name,
      snap_description: form.description || null, snap_assumptions: form.assumptions || null,
      snap_estimating_factor: form.estimating_factor || null, snap_role: form.role,
      snap_level_1_hours: form.level_1_hours, snap_level_2_hours: form.level_2_hours,
      snap_level_3_hours: form.level_3_hours,
      selected_complexity: 2, quantity: form.quantity, deal_assumptions: null,
      adjusted_hours: null, adjustment_reason: null, resolved_hours: null,
      capability_attribution: [], offering_attribution: [],
    }]);

  const stageRemove = (id: string) =>
    id.startsWith("draft:")
      ? setAdds((prev) => prev.filter((d) => d.line_id !== id))
      : (setRemoves((prev) => [...prev, id]),
         setEdits((prev) => { const { [id]: _drop, ...rest } = prev; return rest; }));

  const discard = () => {
    setEdits({}); setAdds([]); setRemoves([]);
    headerRef.current?.reset();      // the name and client are in the set too
  };

  /** THE ONE PLACE AN ESTIMATE COMES INTO EXISTENCE.
   *
   * Returns the revision every server call needs, creating the estimate first if
   * this workspace has never been saved. On an estimate that already exists it
   * is a no-op that hands back what is already there, so every caller can ask
   * without knowing which kind of workspace it is in.
   *
   * A name is required at this moment and not before: the button that opened
   * this screen must stay clickable, so the ask belongs at the point where a row
   * is actually written, not at the point where someone wanted to start. */
  const materialise = async (): Promise<{ estimateId: string; revisionId: string } | null> => {
    if (!isNew || madeId) return { estimateId: (madeId ?? estimateId)!, revisionId: revision.revision_id };
    // THE GUARD IS A REF, NOT THE `madeId` STATE. madeId is only set after the
    // POST resolves, so two clicks inside that window both saw null and both
    // created an estimate — two estimates, the lines split between them, and
    // nav() landing on whichever finished last. A ref is written synchronously,
    // so the second caller joins the first call instead of starting another.
    if (creating.current) return creating.current;
    const header = headerRef.current?.read?.() ?? { name: "", client: "" };
    if (!header.name.trim()) {
      setError(new ApiError(422, {
        code: "ESTIMATE_NEEDS_A_NAME",
        rule: "Give this estimate a name before saving it — it is how you will find it again.",
      }));
      headerRef.current?.focusName?.();
      return null;
    }
    const attempt = (async () => {
    const created = await api.post("/api/estimates", {
      estimate_id: newEstimateId.current,   // idempotency key: a retry returns the same estimate
      estimate_name: header.name.trim(),
      client_name: header.client.trim() || null,
    });
    setMade({ estimateId: created.estimate_id, revisionId: created.revisions[0].revision_id,
              name: header.name.trim(), client: header.client.trim() });
    // the address stops saying "new" the moment it stops being true; replace, so
    // Back does not lead to a workspace whose contents have moved
    nav(`/estimates/${created.estimate_id}`, { replace: true });
    return { estimateId: created.estimate_id, revisionId: created.revisions[0].revision_id };
    })();
    creating.current = attempt;
    try {
      return await attempt;
    } catch (e) {
      // a failed creation must not wedge the workspace: the next Save may try
      // again, and the same estimate_id makes that attempt idempotent
      creating.current = null;
      throw e;
    }
  };

  /** Commit the working set. Returns the ids every later call needs — the
   * estimate and the revision the lines now live in — or null when nothing was
   * written (a refused name, a failed request; the message is on screen). One
   * shape for every caller: an earlier version answered `true` on one path and
   * a revision id on another, and the callers had to know which. */
  const saveAll = async (): Promise<{ estimateId: string; revisionId: string } | null> => {
    if (!pending && !(isNew && !madeId)) return { estimateId: (madeId ?? estimateId)!, revisionId: revision.revision_id };
    setSaving(true);
    setError(null);
    // WHAT THIS SAVE IS RESPONSIBLE FOR, FIXED NOW.
    //
    // Two things used to go wrong here and both came from the same omission:
    // this is a multi-request commit with no transaction behind it, and it kept
    // no account of what it had already done.
    //
    // On failure it did `setError(e); return null` and left the working set
    // exactly as it was, so the next Save replayed it from the top — four lines
    // written, a fifth refused, and the retry wrote the first four AGAIN. On
    // success it called discard(), which wiped everything staged INCLUDING
    // whatever the person had typed while the save was in flight (only the Save
    // button is disabled during a save; the tier pills and quantity boxes are
    // not), and then told them "All changes saved".
    //
    // So: hand each create the id its line will have, so a retry is idempotent,
    // and keep an account of every item that actually landed — clearing only
    // those, whichever way the save ends.
    const doneAdds = new Set<string>();
    const doneEdits = new Set<string>();
    const doneRemoves = new Set<string>();
    let headerSaved = false;
    try {
      const made = await materialise();
      if (!made) return null;
      const revisionId = made.revisionId;
      for (const d of adds) {
        const created = d.custom
          ? await api.post(`/api/revisions/${revisionId}/lines/custom`, {
              ...d.custom, quantity: Number(d.quantity),
              selected_complexity: d.selected_complexity,
              description: d.custom.description || null,
              assumptions: d.custom.assumptions || null,
              estimating_factor: d.custom.estimating_factor || null,
              line_id: d.new_line_id,
            })
          : await api.post(`/api/revisions/${revisionId}/lines`, {
              si_id: d.si_id, quantity: Number(d.quantity),
              selected_complexity: d.selected_complexity,
              deal_assumptions: d.deal_assumptions ?? null,
              line_id: d.new_line_id,
              // the role chosen upfront for this library line on this estimate; the library item is never changed
              ...(d.chosen_role ? { role: d.chosen_role } : {}),
            });
        // a draft can be opened and worked on before it is ever saved: the
        // adjustment made there is part of the line, not something to be typed
        // again after Save. The create endpoints take the line, so the
        // adjustment follows immediately on the line they returned.
        const after: any = {};
        if (d.adjusted_hours !== null && d.adjusted_hours !== undefined && d.adjusted_hours !== "") {
          after.adjusted_hours = Number(d.adjusted_hours);
          after.adjustment_reason = d.adjustment_reason;
        }
        if (d.custom && (d.deal_assumptions ?? null) !== (d.custom.assumptions || null)) {
          after.deal_assumptions = d.deal_assumptions ?? null;
        }
        // THE CREATE IS DONE THE MOMENT IT RETURNS, whatever happens next.
        // Marking the add complete only after the follow-up PATCH looked
        // tidier and was wrong: a create that lands and a PATCH that is
        // refused left the draft staged AND the written row on the server, so
        // reloadAll() brought the server copy in beside the draft — the same
        // item twice, the scope total doubled, and the next Save creating it a
        // second time. The idempotency key makes a re-create harmless, but the
        // doubled line on screen is not, and on a PATCH that fails every time
        // (an adjustment whose reason the database refuses) it never resolved.
        doneAdds.add(d.line_id);
        if (Object.keys(after).length) {
          // the adjustment now belongs to a REAL line, so it is staged as an
          // edit: a retry patches the line that exists rather than making
          // another one.
          setEdits((prev) => ({ ...prev, [created.line_id]: { ...(prev[created.line_id] ?? {}), ...after } }));
          await api.patch(`/api/lines/${created.line_id}`, after);
          doneEdits.add(created.line_id);
        }
      }
      for (const [id, patch] of Object.entries(edits)) {
        await api.patch(`/api/lines/${id}`, toRequest(patch));
        doneEdits.add(id);
      }
      for (const id of removes) {
        try {
          await api.del(`/api/lines/${id}`);
        } catch (e: any) {
          // A line that is already gone is the outcome this asked for. Without
          // this the whole workspace jammed: one DELETE that succeeded and one
          // that failed left both ids staged, so every later Save re-sent the
          // first and got 404 LINE_NOT_FOUND, for good — the only way out was
          // Discard or a reload, and both threw the working set away.
          if (e?.status !== 404) throw e;
        }
        doneRemoves.add(id);
      }
      // `false` means it declined to write (nothing staged, or a blank name);
      // only a real write clears the header's pending count.
      headerSaved = (await headerRef.current?.flush()) === true;
      // the server's copy first, then the draft goes: the panel never shows
      // fewer lines than it did a moment ago
      await reloadAll();
      settle();
      setSavedAt(new Date());
      return { estimateId: made.estimateId, revisionId };
    } catch (e) {
      setError(e);
      // RECONCILE, ALWAYS. What succeeded before the failure is on the server
      // now, and leaving it staged is what made the next Save write it twice.
      // Same order as the success path, and for the same reason: the server's
      // copy arrives first, then the draft goes, so the panel never shows
      // fewer lines than it did a moment ago. Clearing first made the saved
      // lines flash out of the list until the reload landed.
      await reloadAll();
      settle();
      return null;
    } finally {
      setSaving(false);
    }

    /** Drop the items this save completed, and nothing else.
     *
     * Not discard(): that cleared the whole working set, including anything
     * staged while the save was in flight, and then reported "Saved N changes."
     * over the top of the change it had just thrown away. */
    function settle() {
      setAdds((prev) => prev.filter((d) => !doneAdds.has(d.line_id)));
      setEdits((prev) => {
        const next = { ...prev };
        for (const id of doneEdits) delete next[id];
        return next;
      });
      setRemoves((prev) => prev.filter((id) => !doneRemoves.has(id)));
      // The header is its own thing: flush() either wrote it or threw, and it
      // runs AFTER the lines — so "every line landed" is not the same as "the
      // rename landed", and clearing the count on the line result alone would
      // lose a rename that failed at the last step.
      if (headerSaved) setHeaderEdits(0);
    }
  };

  /** Save one line on its own: what the editor holds for it, on top of anything
   * already staged for it, written now — so a line can be edited and committed
   * per Scope Item without saving the whole estimate. */
  const saveLine = async (id: string, patch: any) => {
    const body = { ...(edits[id] ?? {}), ...patch };
    if (!Object.keys(body).length) return;
    await act(async () => {
      await api.patch(`/api/lines/${id}`, toRequest(body));
      setEdits((prev) => { const { [id]: _drop, ...rest } = prev; return rest; });
      setSavedAt(new Date());
    }, "Line saved.");
  };

  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      const out = await fn();
      if (message) setNotice(message);
      await reloadAll();
      return out;
    } catch (e) {
      setError(e);
      return null;
    }
  };
  // A FAILED LOAD IS NOT A SLOW ONE. useLoad leaves `data` null when the fetch
  // fails and never retries, so dropping its error meant a bookmarked link to a
  // deleted estimate, someone else's estimate (403), or one network blip sat on
  // "Loading…" for ever, with nothing said and no way forward (PLAN.md §25).
  if (loadError && !loaded) {
    return (
      <div className="content">
        <ErrorNotice error={loadError} />
        <button className="secondary" onClick={() => { void reloadAll(); }}>Try again</button>
      </div>
    );
  }
  if (!estimate || !revision) return <div className="content">Loading…</div>;
  /** Walking out of an estimate nothing was ever put into takes it back.
   *
   * The row has to exist before you can build in it — the catalogue, the import
   * and the line endpoints all write against a revision — so opening the
   * workspace writes one. My estimates already refuses to list an estimate with
   * no saved lines, which is the rule the product owner set. This is the other
   * half: what is not listed must not linger either, or the table fills with
   * rows nobody can see and nobody can reach.
   *
   * Leaving is the one safe moment to do it. An earlier attempt reclaimed
   * empties whenever anyone started a new estimate, and the contract tests
   * caught it destroying an estimate whose workspace was still open — a Save
   * that lands on nothing. Here the person has just walked out, so there is no
   * such workspace, and it is their own estimate, deleted through the ordinary
   * endpoint with the ordinary ownership and blocker rules.
   *
   * Unsaved changes are not a reason to keep it: leaving discards them anyway,
   * so the estimate is empty either way. And if the delete is refused — a
   * candidate was proposed from it, an outcome recorded — the estimate simply
   * stays, which is what the refusal is for. Leaving must never fail because of
   * housekeeping, so the navigation happens whatever the answer.
   */
  // an unsaved workspace has nothing behind it to take back; a saved one that
  // was never built in does (v1.6.2)
  const untouched = !isNew && !madeId
    && revision.lines.length === 0 && !revision.latest_run && estimate.status === "DRAFT";
  const leave = async () => {
    // The working set exists only here, so walking out destroys it. This is the
    // one exit this screen owns; see the beforeunload effect for what the rest
    // of the interface does and does not cover.
    if (pending > 0 && !(await dialogs.confirm(
        `${pending} unsaved change${pending === 1 ? "" : "s"} will be lost. Leave anyway?`))) {
      return;
    }
    if (untouched) {
      try {
        await api.del(`/api/estimates/${estimateId}`);
      } catch {
        /* refused, or already gone: either way the way out is still the way out */
      }
    }
    nav("/");
  };


  const editable = ["DRAFT", "CALCULATED"].includes(revision.status) && estimate.status !== "ARCHIVED";
  const run = revision.latest_run;
  const stale = !!revision.calculation_stale;
  const lines = [
    ...revision.lines
      .filter((l: any) => !removes.includes(l.line_id))
      .map((l: any) => (edits[l.line_id]
        // a custom line's own fields show under their snapshot names; a library line's snapshot is never edited (its role
        // on this estimate is `chosen_role`, PLAN.md §53.9 answer 12)
        ? { ...l, ...edits[l.line_id], ...(l.line_kind === "CUSTOM" ? shownOwnFields(edits[l.line_id]) : {}), edited: true, staged: Object.keys(edits[l.line_id]) }
        : l)),
    ...adds,
  ].map((l: any, i: number) => ({ ...l, line_no: l.line_no ?? `d${i + 1}` }))
    // incomplete lines come first, each in its own order (document 12 §9.1)
    .map((l: any) => ({ ...l, missing: missingOf(l) }))   // missingOf reads the server's own list first, then replaces it
    .sort((a: any, b: any) => Number(b.missing.length > 0) - Number(a.missing.length > 0));
  const incomplete = lines.filter((l: any) => l.missing.length > 0);
  // the gates the lines themselves cannot show (an unrecognised role, a platform outside the rule set,
  // no build hours): the server's answer for the saved lines. G5 is asked only by Calculate (PLAN.md §53.9 answer 17).
  // only G4 and G5 withhold the full estimate (PLAN.md §53.9 answer 16); G5 is the factors step, asked on the way
  const otherGates: any[] = pending ? [] : (revision.gates ?? []).filter((g: any) => !g.ok && g.blocks !== false && g.id !== "G5");
  const scopeComplete = lines.length > 0 && otherGates.length === 0;
  // lines whose role the estimating rules do not count: their hours are in no part of the estimate, and the estimator is
  // told so on the line and here (PLAN.md §53.9 answer 9). The roles and the reason are the server's, read from the rule set.
  const scopeRules = revision.scope_rules ?? null;
  const leftOut = lines.filter((l: any) => notCounted(l, scopeRules));
  const leftOutHours = leftOut.reduce((sum: number, l: any) => sum + (hoursNow(l) || 0), 0);
  // what the catalogue's Add button reads: the panel as it stands, drafts and
  // removals included, so it never claims an item is added that Discard took back
  const inEstimate = new Set<string>(lines.map((l: any) => l.si_id).filter(Boolean));
  const workingTotal = lines.reduce((sum: number, l: any) => sum + hoursNow(l), 0);
  const runCurrent = !!run && !stale && pending === 0;

  /** Clear all (TRD-V2-API-004): every saved line through POST /lines/clear, every staged
   * addition dropped, every staged edit forgotten — the list is empty either way. On a
   * workspace that was never saved there is nothing on the server, so only the draft goes. */
  const clearAll = async () => {
    const n = lines.length;
    setClearing(true);
    setError(null);
    try {
      const savedCount = revision.lines.filter((l: any) => !removes.includes(l.line_id)).length;
      if (savedCount > 0 && revision.revision_id) {
        await api.post(`/api/revisions/${revision.revision_id}/lines/clear`, { confirm: true });
      }
      setAdds([]); setEdits({}); setRemoves([]);
      setClearOpen(false);
      await reloadAll();
      setNotice(`${n} ${n === 1 ? "line" : "lines"} removed`);
    } catch (e) {
      setError(e);
    } finally {
      setClearing(false);
    }
  };

  return (
    <div className="build">
      {/* ONE estimate header (PLAN.md §47): back, the name and client editable in
          place, the revision, the save state, and every action that belongs to the
          scope you are building. The dark work bar and the estimate bar it replaces
          stacked three bars above the catalogue. */}
      <header className="esthead">
        <button className="linklike back" onClick={leave} data-testid="back" aria-label="Back to my estimates">← My estimates</button>
        <span className="divider" />
        <div className="title">
          <EstimateHeader
            ref={headerRef}
            estimate={estimate}
            editable={editable}
            act={act}
            onSaved={() => setSavedAt(new Date())}
            onDirty={setHeaderEdits}
          />
        </div>
        {/* version 2 (document 12 §2): no revision label on the build screen; the status stays,
            and the revision number is read on My estimates and in the history */}
        <span className="rev" data-testid="revision-status"><Badge status={revision.status} /></span>
        <span className="spacer" />
        {revision.lines_refreshed_from_library > 0 && (
          <span className="small refreshmark" data-testid="library-updated-count"
                title="An Administrator edited the library item; these lines' snapshots were refreshed and say so in their editor">
            {revision.lines_refreshed_from_library} line{revision.lines_refreshed_from_library === 1 ? "" : "s"} updated from the library
          </span>
        )}
        <span className={pending ? "saved-hint unsaved" : "saved-hint"} data-testid="saved-hint">
          {pending
            ? `${pending} unsaved change${pending === 1 ? "" : "s"}`
            : savedAt
              ? `saved ${savedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`
              : "All changes saved"}
        </span>
        <div className="group">
          {pending > 0 && editable && (
            <button className="secondary compact" data-testid="discard-changes" onClick={discard}>
              Discard
            </button>
          )}
          <button
            className={pending || (isNew && !madeId) ? "primary compact" : "secondary compact"}
            disabled={!editable || saving}
            data-testid="save-estimate"
            onClick={async () => {
              const n = pending;
              // My estimates lists estimates that have lines and were saved, so
              // promising it will be findable there is only true once it has any.
              const willList = lines.length > 0;
              if (await saveAll()) {
                const what = n ? `Saved ${n} change${n === 1 ? "" : "s"}.` : "Saved.";
                setNotice(willList
                  ? `${what} Find it again under My estimates.`
                  : `${what} Add scope to it and save again — My estimates lists estimates that have lines.`);
              }
            }}
          >
            {saving ? "Saving…" : "Save"}
          </button>
        </div>
        <div className="group">
          <ImportControl
            revisionId={revision.revision_id}
            // choosing a worksheet is a commitment, not browsing, and the file has
            // to land in a revision that exists — so this is the one control that
            // brings the estimate into being before it acts
            materialise={materialise}
            autoOpen={search.get("import") === "1"}
            onOpened={() => { search.delete("import"); setSearch(search, { replace: true }); }}
            onDone={(out: any) => {
              reloadAll();
              setNotice(
                `Imported ${out.lines_created} line${out.lines_created === 1 ? "" : "s"} from the worksheet` +
                (out.unmatched_count ? ` (${out.unmatched_count} had no match in the library and arrived as custom lines)` : "") +
                ". They are estimate lines now — edit them like any other." +
                (out.incomplete_count ? ` ${out.incomplete_count} ${out.incomplete_count === 1 ? "row is" : "rows are"} incomplete and listed first.` : "") +
                ((out.rows_skipped ?? []).length
                  ? ` ${out.rows_skipped.length} ${out.rows_skipped.length === 1 ? "row was" : "rows were"} not scope and not imported (a total, or no scope item, label or description): sheet row${out.rows_skipped.length === 1 ? "" : "s"} ${out.rows_skipped.map((x: any) => x.sheet_row).join(", ")}.`
                  : "") +
                ((out.role_differences ?? []).length
                  ? ` The library's role is used where the worksheet named another: ${out.role_differences.map((x: any) => `line ${x.line_no} (${x.worksheet} in the worksheet, ${x.library} in the library)`).join("; ")}.`
                  : ""));
            }}
            onError={setError}
            disabled={!editable}
          />
          <button
            className="secondary compact"
            disabled={lines.length === 0 || pending > 0 || (isNew && !madeId)}
            title={pending || (isNew && !madeId) ? "Save your changes first — the export reads what is saved" : "Exports the saved lines; a calculated total is cited when one matches them"}
            data-testid="export-lines"
            onClick={() => act(async () => {
              const job = await api.post(`/api/revisions/${revision.revision_id}/export`);
              startDownload(job.download_url);
            }, "Exported to Excel — the download starts now and the link is recorded in Audit.")}
          >
            Export to Excel
          </button>
          {run && (
            <button
              className="secondary compact"
              data-testid="view-full-estimate"
              onClick={() => nav(`/estimates/${estimateId}/results/${revision.revision_id}`)}
            >
              View full estimate
            </button>
          )}
        </div>
        {/* release 2.0.0's flow, restored 2026-11-19 (PLAN.md §53.9 answer 19): both "Proceed to full estimate" buttons open the
            adjusting factors; the full estimate is generated only by the pop-up's "Calculate full estimate" */}
        <div className="group">
          <button
            className="proceed compact"
            disabled={lines.length === 0}
            data-testid="proceed-top"
            onClick={() => setSettingsOpen(true)}
          >
            Proceed to full estimate →
          </button>
        </div>
      </header>

      <div className="build-body">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />
        {warnings && (
          <div className={warnings.length ? "error-notice" : "notice"} data-testid="validation-summary">
            {warnings.length === 0 && "Validation passed with no warnings."}
            {warnings.map((w, i) => (
              <div key={i}>
                {w.text ? w.text : <>Line {w.line_no} ({w.si_id ?? "custom"}): {w.warning}</>}
              </div>
            ))}
            <button className="secondary" onClick={() => setWarnings(null)}>Dismiss</button>
          </div>
        )}

        <div className="workspace">
          <div className="catalogue">
            <CatalogueBrowser
              inEstimate={inEstimate}
              onAdd={editable ? (item, qty) => {
                stageAdd(item, qty);
                setNotice(`${item.si_id} added to the draft — press Save to commit it.`);
              } : undefined}
            />
          </div>

          <div className="cart">
            {/* no deal header since v1.33.0 (PLAN.md §43): a line's offering and capability come from
                its Scope Item's mapping of record, whichever rail found it */}
            <div className="cart-head">
              <div className="title">Estimate lines</div>
              <span className="count">{lines.length} · <b>{fmt(workingTotal)} h</b></span>
              <span className="spacer" />
              <button className="secondary compact" onClick={() => setCustomOpen(!customOpen)} data-testid="open-custom">
                + Custom
              </button>
              <button className="danger-outline compact" data-testid="clear-lines"
                      disabled={!editable || lines.length === 0 || clearing}
                      title="Remove every line from this estimate"
                      onClick={() => setClearOpen(true)}>
                Clear all
              </button>
              {canUseLibrary(me) && (
                // An Administrator proposing a reusable item to the shared
                // library is not doing anything to this estimate: the candidate
                // records no line (candidates.create_candidate writes
                // origin_line_id NULL).
                <button
                  className="linklike"
                  onClick={() => setLibraryOpen(true)}
                  data-testid="open-library"
                >
                  + Library
                </button>
              )}
            </div>

            {customOpen && (
              <CustomLineForm
                onClose={() => setCustomOpen(false)}
                onAdd={(form: any) => {
                  stageAddCustom(form);
                  setNotice("Custom line added to the draft — press Save to commit it.");
                }}
              />
            )}

            {clearOpen && (
              /* document 12 §2: the confirmation sits in place, names the count, and cannot be undone */
              <div className="confirm-clear" role="alertdialog" aria-label="Remove all lines" data-testid="confirm-clear-lines">
                <span>Remove all {lines.length} {lines.length === 1 ? "line" : "lines"} from this estimate? This cannot be undone.</span>
                <button className="danger-outline compact" data-testid="confirm-clear-yes" disabled={clearing} onClick={clearAll}>
                  {clearing ? "Removing…" : "Remove all"}
                </button>
                <button className="secondary compact" data-testid="confirm-clear-keep" disabled={clearing} onClick={() => setClearOpen(false)}>Keep</button>
              </div>
            )}
            {lines.length === 0 && !customOpen && (
              <div className="cart-empty" data-testid="cart-empty">Add items from the catalogue, import an SDW, or create a custom line.</div>
            )}
            {lines.length > 0 && (
              otherGates.length > 0 ? (
                <div className="stopbar" role="status" data-testid="gate-message">
                  No full estimate yet. {otherGates.flatMap((g: any) => g.problems.map((p: any) => p.text)).join(" ")}
                </div>
              ) : (
                <div className="gobar" role="status" data-testid="gate-clear">
                  <span>{incomplete.length ? "The scope is ready for the full estimate." : "The scope is complete: every line has a role."}</span>
                </div>
              )
            )}
            {lines.length > 0 && incomplete.length > 0 && (
              <div className="noticebar" role="status" data-testid="incomplete-bar">
                {/* information, never a block (PLAN.md §53.9 answer 16): a count by what is missing, the lines on request
                    (answer 14), each line marked below. The estimate is calculated with the hours the lines have. */}
                {incompleteSummary(incomplete)} The estimate is calculated with the hours {incomplete.length === 1 ? "it has" : "they have"}, 0 where there are none.
                {incomplete.length > 1 && (
                  <>
                    {" "}
                    <button className="linklike" data-testid="incomplete-toggle" aria-expanded={showIncomplete}
                            onClick={() => setShowIncomplete(!showIncomplete)}>
                      {showIncomplete ? "Hide the lines" : "Show the lines"}
                    </button>
                    {showIncomplete && (
                      <ul className="gate-lines" data-testid="incomplete-lines">
                        {incomplete.map((l: any) => (
                          <li key={l.line_id}>line {String(l.line_no).replace(/^d/, "")}: needs {needsWords(l.missing)}</li>
                        ))}
                      </ul>
                    )}
                  </>
                )}
              </div>
            )}
            {leftOut.length > 0 && (
              <div className="noticebar" role="status" data-testid="not-counted-bar">
                <b>{leftOut.length} {leftOut.length === 1 ? "line" : "lines"}, {fmt(leftOutHours)} {leftOutHours === 1 ? "hour" : "hours"} in all,
                  {leftOut.length === 1 ? " is" : " are"} not in the estimate:</b>{" "}
                {leftOut.map((l: any) => `line ${String(l.line_no).replace(/^d/, "")}`).join(", ")}. {whyNotCounted(leftOut, scopeRules)} {scopeRules.what_to_do}
              </div>
            )}
            <div className="cart-lines">
              {lines.map((line: any) => (
                <CartLine
                  key={line.line_id}
                  line={line}
                  scopeRules={notCounted(line, scopeRules) ? scopeRules : null}
                  counted={scopeRules?.counted_roles ?? []}
                  editable={editable}
                  act={act}
                  me={me}
                  roles={vocab?.roles ?? []}
                  platforms={(platformList?.platforms ?? []).map((x: any) => x.platform_name)}
                  onStage={(patch: any) => stage(line.line_id, patch)}
                  onSaveLine={(patch: any) => saveLine(line.line_id, patch)}
                  onRemove={() => stageRemove(line.line_id)}
                  onSwap={async (siId: string) => {
                    // "this looks like SI-X": the library line takes the custom one's
                    // place — the existing add and remove, staged, nothing new saved
                    const item = await api.get(`/api/scope-items/${siId}`);
                    stageAdd(item, Number(line.quantity) || 1);
                    stageRemove(line.line_id);
                  }}
                />
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="scopebar">
        <span className="k">SCOPE TOTAL</span>
        {/* A total belongs to the run that produced it. While the lines still
            match that run it is the recorded figure; the moment a line changes
            — staged, saved or adjusted — the bar shows the lines' own figure,
            by the same rule the calculation applies, and says it is working. */}
        <span className="total">
          {runCurrent
            ? <span className="v" data-testid="scope-total">{fmt(Number(run.scope_hours))}<i> hrs</i></span>
            : <span className="v working" data-testid="working-total">{fmt(workingTotal)}<i> hrs</i></span>}
          {/* the total is every line's hours; the part on lines the rules do not count is said beneath it, as the Scope sheet does */}
          {leftOut.length > 0 && (
            <small className="not-in" data-testid="total-not-counted">
              of which not in the estimate: {fmt(leftOutHours)} {leftOutHours === 1 ? "hour" : "hours"}
            </small>
          )}
        </span>
        <span className="divider" />
        <div className="roles">
          {runCurrent
            ? Object.entries(run.hours_by_role ?? {}).map(([role, hours]) => (
                <span key={role}>
                  {role}: <b>{hours as number}</b>
                </span>
              ))
            : stale
              ? <span className="warn" data-testid="stale-total">
                  Lines changed since this total was calculated — proceed to the full estimate to recalculate.
                </span>
              : <span className="quiet" data-testid="working-note">
                  {pending
                    ? "Working total of the lines as they stand — save, then proceed to calculate and record it."
                    : "Working total from the lines' own figures — proceed to the full estimate to calculate and record it."}
                </span>}
        </div>
        <span className="lines">{lines.length} {lines.length === 1 ? "line" : "lines"}{pending ? " · unsaved" : ""}</span>
        <button
          className="proceed"
          disabled={lines.length === 0}
          data-testid="calculate"
          onClick={() => setSettingsOpen(true)}
        >
          {pending ? "Save & proceed →" : "Proceed to full estimate →"}
        </button>
      </div>

      {settingsOpen && (
        <SettingsModal
          revision={revision}
          onClose={() => setSettingsOpen(false)}
          act={act}
          editable={editable}
          onProceed={async (form: any) => {
            // The calculation reads what is saved, so the draft is committed
            // first — deliberately, on a press you just made, not behind your
            // back. On an unsaved workspace that commit is also what creates the
            // estimate, so the ids to calculate against come back from the save
            // rather than from the synthetic revision this screen was showing.
            const saved = await saveAll();
            // Hand the refusal back for the modal to render. It cannot be shown
            // on the screen behind: that sits under .modal-backdrop's scrim,
            // which is how ESTIMATE_NEEDS_A_NAME used to be invisible and this
            // button looked dead (PLAN.md §25). Closing the modal to reveal it
            // was the other wrong answer — it discarded the settings.
            if (!saved) return errorRef.current ?? new ApiError(422, {
              code: "NOT_SAVED", rule: "The estimate could not be saved, so there is nothing to calculate yet.",
            });
            // The four adjusting factors travel with the Calculate itself (PLAN.md §52.5): they are
            // chosen at this step, never pre-filled, and a refusal (a gate that still fails) is handed
            // back to the step to show, with the choices kept.
            try {
              await api.post(`/api/revisions/${saved.revisionId}/calculate`, {
                complexity: form.overall_complexity, risk: form.risk_level, new_logo: form.new_logo, location: form.delivery_location });
              nav(`/estimates/${saved.estimateId}/results/${saved.revisionId}`);
            } catch (e) {
              await reloadAll();
              return e;
            }
          }}
        />
      )}
      {libraryOpen && (
        <AddToLibrary
          revisionId={revision.revision_id}
          // The proposal itself needs no estimate; only "also add it to this
          // estimate" does, so that is the single path that brings one into
          // existence — and it saves the staged lines with it, rather than
          // creating an estimate that silently leaves them behind.
          ensureRevision={async () => {
            const saved = await saveAll();
            if (!saved) {
              throw new ApiError(422, {
                code: "ESTIMATE_NEEDS_A_NAME",
                rule: "Give this estimate a name before adding a line to it — the proposal itself does not need one.",
              });
            }
            return saved.revisionId;
          }}
          onClose={() => setLibraryOpen(false)}
          act={act}
        />
      )}
    </div>
  );
}

/** The estimate's name and client, editable in the bar as the prototype has
 * them. They are part of the same working set as the lines: typing here changes
 * what is in front of you and nothing else, the bar counts the change, Save
 * commits it and Discard puts it back. A field that wrote itself the moment you
 * tabbed out of it would contradict everything the panel below says. */
const EstimateHeader = forwardRef(function EstimateHeader(
  { estimate, editable, act, onSaved, onDirty }:
  { estimate: any; editable: boolean; act: any; onSaved?: () => void; onDirty?: (n: number) => void },
  ref,
) {
  const [name, setName] = useState(estimate.estimate_name);
  const [client, setClient] = useState(estimate.client_name ?? "");
  const nameRef = useRef<HTMLInputElement | null>(null);
  useEffect(() => {
    setName(estimate.estimate_name);
    setClient(estimate.client_name ?? "");
  }, [estimate.estimate_name, estimate.client_name]);

  const changes =
    (name.trim() !== estimate.estimate_name ? 1 : 0) + (client !== (estimate.client_name ?? "") ? 1 : 0);
  useEffect(() => {
    onDirty?.(changes);
  }, [changes]);

  const flush = async () => {
    // an estimate that has not been created yet has nothing to patch: its name
    // and client went in with the row itself (Workspace.materialise)
    if (!estimate.estimate_id || !editable || !changes) return false;
    // A BLANK NAME IS NOT A SAVE. Returning `false` rather than `true` is what
    // stops saveAll's settle() zeroing headerEdits over a name that was never
    // written: the box stayed empty, the server kept the old name, nothing
    // pushed the count back up, and the hint read "saved".
    if (!name.trim()) return false;
    // THE PATCH IS AWAITED DIRECTLY, NOT THROUGH `act`. act catches and shows
    // the error and then resolves, so a failed rename did not abort saveAll:
    // it went on to clear the working set, called reset() — which restored the
    // SERVER's name over the one just typed — and reported "Saved N changes."
    // beside the red error. The rename was lost with nothing saying which half
    // had failed (PLAN.md §25). Letting it throw puts saveAll's catch in
    // charge, which keeps the working set and reconciles.
    await api.patch(`/api/estimates/${estimate.estimate_id}`, {
      estimate_name: name.trim(), client_name: client,
    });
    onSaved?.();
    return true;
  };
  const reset = () => {
    setName(estimate.estimate_name);
    setClient(estimate.client_name ?? "");
  };
  useImperativeHandle(ref, () => ({ flush, reset, read: () => ({ name, client }), focusName: () => nameRef.current?.focus() }));

  return (
    <>
      <input
        ref={nameRef}
        className="est-name"
        placeholder="Estimate name"
        disabled={!editable}
        value={name}
        data-testid="estimate-name"
        onChange={(e) => setName(e.target.value)}
      />
      <input
        className="est-client"
        placeholder="Client"
        disabled={!editable}
        value={client}
        data-testid="estimate-client"
        onChange={(e) => setClient(e.target.value)}
      />
    </>
  );
});

/** What a line's hours are as it stands in front of you: the adjusted figure
 * where one is applied, else the tier's hours × quantity. It is the rule
 * estimate.line_resolved_hours applies when the estimate is calculated, shown
 * here as a preview so a change is visible the moment it is made rather than
 * after a save and a calculation (PLAN.md §19.1, D2). The run remains the
 * figure of record; the scope bar says which it is showing. */
export function hoursNow(line: any): number {
  if (line.adjusted_hours !== null && line.adjusted_hours !== undefined && line.adjusted_hours !== "") {
    return Number(line.adjusted_hours);
  }
  const tier = [null, line.snap_level_1_hours, line.snap_level_2_hours, line.snap_level_3_hours][line.selected_complexity];
  return Number(tier ?? 0) * Number(line.quantity ?? 0);
}

/* What a line still lacks before the estimate can be priced: the rule of gate G1 (backend
 * gates.missing_fields), applied to the line as it stands in front of you, staged changes
 * included, so completing a line lifts the message at once. */
const PLACEHOLDER_NAMES = ["new", "unnamed item"];
const keyOf = (v: any) => String(v ?? "").trim().replace(/\s+/g, " ").toLowerCase();
/* A line whose role is chosen and is not one the rules count (the rule set's four scope roles, as the server lists them). */
/* The role a line counts as: the one chosen on the estimate for a library line, else its own (migration 0028). */
export function roleUsed(line: any): string {
  return line.chosen_role || line.snap_role;
}

/* A staged line change as the API takes it: the role chosen for a library line travels as `role`. */
function toRequest(patch: any): any {
  const { chosen_role: _shown, ...body } = patch;
  return body;
}

export function notCounted(line: any, scopeRules: any): boolean {
  if (!scopeRules || !keyOf(roleUsed(line))) return false;
  return !scopeRules.counted_roles.some((r: string) => keyOf(r) === keyOf(roleUsed(line)));
}

/* The reason: the roles the rules count; and, only where a line left out names the Solution Architect itself, where that
 * role does come from. Both sentences are the server's. */
function whyNotCounted(lines: any[], scopeRules: any): string {
  const architect = lines.some((l: any) => keyOf(roleUsed(l)) === keyOf(scopeRules.architect_role));
  return architect ? `${scopeRules.why} ${scopeRules.why_architect}` : scopeRules.why;
}

function orList(items: string[]): string {
  return items.length < 2 ? items.join("") : `${items.slice(0, -1).join(", ")} or ${items[items.length - 1]}`;
}

/* The name a line goes by (backend line_name.py; PLAN.md §53.9 answer 15): its own name, else the story the worksheet
 * gave, else its description, skipping a placeholder ("NEW"); its own name when none of them is there. */
export function nameOf(line: any): string {
  for (const v of [line.snap_template_name, line.story_name, line.snap_description]) {
    if (keyOf(v) && !PLACEHOLDER_NAMES.includes(keyOf(v))) return String(v).trim();
  }
  return line.snap_template_name ?? "";
}

/* A custom line with no name, no story and no description: an earlier worksheet import made it from a row that was not
 * scope. It is left out of the gates and the calculation, so it lacks nothing. */
export function isNotScope(line: any): boolean {
  return line.line_kind === "CUSTOM" && ![line.snap_template_name, line.story_name, line.snap_description].some((v) => keyOf(v));
}

export function missingOf(line: any): string[] {
  const missing: string[] = [];
  if (isNotScope(line)) return missing;
  if (!keyOf(line.snap_role)) missing.push("role");
  // zero is a number (PLAN.md §53.9 answer 17): 0 hours are complete. A worksheet's blank hours cell is not zero: the
  // server lists "hours" as information (line_name.hours_blank) until hours are set on the line here
  const setHours = (line.staged ?? []).some((k: string) => k.startsWith("level_") || k === "adjusted_hours" || k === "clear_override");
  if ((line.missing ?? []).includes("hours") && !setHours) missing.push("hours");
  if (line.line_kind === "CUSTOM") {
    if (!keyOf(nameOf(line)) || PLACEHOLDER_NAMES.includes(keyOf(nameOf(line)))) missing.push("name");
    if (!keyOf(line.snap_platform)) missing.push("platform");
  }
  // a worksheet row that left the Level or the quantity blank: still to be chosen (the server says so),
  // until the field is set on the line here
  const staged: string[] = line.staged ?? [];
  if ((line.missing ?? []).includes("level") && !staged.includes("selected_complexity")) missing.push("level");
  if ((line.missing ?? []).includes("quantity") && !staged.includes("quantity")) missing.push("quantity");
  return missing;
}
const NEED_WORDS: Record<string, string> = { role: "a role", hours: "hours", name: "a name", platform: "a platform", level: "a level", quantity: "a quantity" };
/* "1 line to complete: line 11 needs a role." for one line; for more, a count by what is missing, largest first:
 * "89 lines to complete: 52 need a name, 37 need hours and a name." */
export function incompleteSummary(incomplete: any[]): string {
  if (incomplete.length === 1) {
    const l = incomplete[0];
    return `1 line to complete: line ${String(l.line_no).replace(/^d/, "")} needs ${needsWords(l.missing)}.`;
  }
  const groups = new Map<string, number>();
  for (const l of incomplete) {
    const words = needsWords(l.missing);
    groups.set(words, (groups.get(words) ?? 0) + 1);
  }
  const parts = [...groups.entries()].sort((a, b) => b[1] - a[1])
    .map(([words, n]) => `${n} ${n === 1 ? "needs" : "need"} ${words}`);
  return `${incomplete.length} lines to complete: ${parts.join(", ")}.`;
}

export function needsWords(missing: string[]): string {
  const words = missing.map((m) => NEED_WORDS[m] ?? m);
  return words.length <= 1 ? words.join("") : `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]}`;
}

/* A custom line's own fields (PATCH /lines: template_name, platform, role, the level hours), and the
 * same values under the names the panel reads them by. */
const OWN_FIELDS = ["template_name", "platform", "role", "level_1_hours", "level_2_hours", "level_3_hours"];
function ownFields(patch: any): any {
  return Object.fromEntries(Object.entries(patch).filter(([k]) => OWN_FIELDS.includes(k)));
}
function shownOwnFields(patch: any): any {
  const out: any = {};
  for (const k of OWN_FIELDS) if (patch[k] !== undefined) out[`snap_${k}`] = patch[k];
  return out;
}

/** Hours for reading: whole where whole, two decimals otherwise. */
export function fmt(n: number): string {
  if (!Number.isFinite(n)) return "—";
  const rounded = Math.round(n * 100) / 100;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/0$/, "");
}

/** One estimate line (PLAN.md §47, §48).
 *
 * The row does the common work, in three lines that never cut a word off: the
 * Scope Item's name (wrapping, not truncated), then where it lives — its SI-ID,
 * platform and the offering of record with a state dot — then the complexity
 * tier, the quantity stepper with the unit named, and two labelled controls.
 * DETAILS opens the Scope Item's record (the thirteen fields the line was
 * snapshotted from); ADJUST opens what is particular to this deal — the
 * adjusted hours with their reason and the deal assumptions. The name opens
 * Details too. One of the two is open at a time.
 *
 * An unsaved or edited line carries no badge (product owner, 2026-10-13: the
 * draft tag read as a warning): a thin edge in the margin marks it, with a
 * tooltip, and the estimate header counts the unsaved changes. Its number is
 * its position, not "d4".
 *
 * Tier and quantity change on the click. The three typed fields live in the
 * editor until APPLY stages them together as one change, or SAVE LINE writes
 * them now — so a line can be edited and committed per Scope Item without
 * saving the whole estimate. The editor is re-derived from the line whenever
 * the line's values move, so it never shows text the line no longer holds.
 * There is no "use library hours" control: an empty adjusted box IS the
 * library hours, and applying it on a line that has an adjustment clears it.
 *
 * Not on the screen any more (the data stays, and the workbook prints it): the
 * frozen attribution and the per-line offering override. A line's offering is
 * the mapping of record (§43) and the reviewer's screen is where it changes. */
export function CartLine({ line, editable, act, me, roles, platforms, scopeRules, counted, onStage, onSaveLine, onRemove, onSwap }:
                  { line: any; editable: boolean; act: any; me: Me; roles: string[]; platforms: string[]; scopeRules?: any; counted: string[];
                    onStage: (patch: any) => void; onSaveLine: (patch: any) => void; onRemove: () => void;
                    onSwap?: (siId: string) => Promise<void> }) {
  // which panel is open under the row: the Scope Item's record, or the deal adjustments
  const [panel, setPanel] = useState<null | "details" | "adjust">(null);
  const toggle = (which: "details" | "adjust") => setPanel(panel === which ? null : which);
  const [promoted, setPromoted] = useState(false);
  const [promoting, setPromoting] = useState(false);
  const held = () => ({
    adjusted: line.adjusted_hours === null || line.adjusted_hours === undefined ? "" : String(line.adjusted_hours),
    reason: line.adjustment_reason ?? "",
    assumptions: line.deal_assumptions ?? "",
  });
  const [draft, setDraft] = useState(held);
  useEffect(() => {
    setDraft(held());
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [line.line_id, line.adjusted_hours, line.adjustment_reason, line.deal_assumptions]);

  const tiers = [null, line.snap_level_1_hours, line.snap_level_2_hours, line.snap_level_3_hours];
  const tierHours = tiers[line.selected_complexity];
  const now = hoursNow(line);
  const adjusted = line.adjusted_hours !== null && line.adjusted_hours !== undefined && line.adjusted_hours !== "";
  // a fixed estimate counted more than once: resolved as quantity × hours like
  // any row, and flagged so the reviewer sees it (FIXED_WITH_QUANTITY)
  const fixedWithQty = isFixedWithQuantity(line.snap_estimating_factor, line.quantity);
  const custom = line.line_kind === "CUSTOM";
  const base = held();
  const dirty = draft.adjusted !== base.adjusted || draft.reason !== base.reason || draft.assumptions !== base.assumptions;
  // a reason is optional (PLAN.md §52.5, decision D30): the adjustment is accepted with or without one
  const needsReason = false;
  const missing: string[] = line.missing ?? [];
  const tierWord = TIER_LABELS[line.selected_complexity] ?? "";
  // a custom line's hours are its own: one figure for the unit, held at every level
  const setOwnHours = (text: string) => {
    const h = Number(text);
    if (text !== "" && Number.isFinite(h) && h >= 0) onStage({ level_1_hours: h, level_2_hours: h, level_3_hours: h });
  };
  const badFigure = draft.adjusted !== "" && !(Number.isFinite(Number(draft.adjusted)) && Number(draft.adjusted) >= 0);

  /* the editor's values as one patch against the line; clear_override is set
     explicitly either way, because staged patches merge and an earlier clear
     must not outlive a later figure */
  const patchFromDraft = () => {
    const patch: any = {};
    if (draft.assumptions !== base.assumptions) patch.deal_assumptions = draft.assumptions;
    if (draft.adjusted === "") {
      if (adjusted) { patch.clear_override = true; patch.adjusted_hours = null; patch.adjustment_reason = null; }
    } else if (Number(draft.adjusted) !== Number(line.adjusted_hours) || draft.reason.trim() !== base.reason) {
      patch.clear_override = false;
      patch.adjusted_hours = Number(draft.adjusted);
      patch.adjustment_reason = draft.reason.trim();
    }
    return patch;
  };
  const apply = () => {
    const patch = patchFromDraft();
    if (Object.keys(patch).length) onStage(patch);
  };

  // the offering of record in words (components/common.tsx), and the state its dot carries
  const res = line.offering_resolution;
  const offeringLabel = line.offering_label ?? resolutionLabel(res, line.line_kind);
  const dot = custom && !line.si_id ? "none"
    : !res || !res.method || res.method === "NEW_ROW" || res.method === "NOT_PRODUCTISED" ? "none"
    : ["DELIVERY_SERVICE", "ENABLING", "HEADER_ENABLING"].includes(res.method) ? "service"
    : "record";
  // the unit, when the factor names one: "# of Segments" reads "Segments" beside the number
  const unit = factorMode(line.snap_estimating_factor) === "PER_UNIT"
    ? String(line.snap_estimating_factor).replace(/^#\s*(of\s*)?/i, "").trim() : null;

  // `cart-line` stays on the element: the name the acceptance suite finds a line by
  const shownNo = String(line.line_no).replace(/^d/, "");
  const state = line.draft ? "Not saved yet — Save commits it" : line.edited ? "Changed since the last save" : undefined;
  return (
    <div className={`ln cart-line${line.draft ? " draft" : ""}${line.edited ? " edited" : ""}${panel ? " open" : ""}${missing.length ? " incomplete" : ""}`}
         data-testid={`line-${line.line_no}`}>
      <div className="ln-row">
        <span className="ln-no" title={state}>{shownNo}</span>
        {/* the name opens the Scope Item's details; the × beside it is its own control */}
        <button className={`line-head${panel === "details" ? " open" : ""}`} onClick={() => toggle("details")}
                aria-expanded={panel === "details"} title="Scope item details">
          <span className="nm">{nameOf(line)}</span>
          {isNotScope(line) && <span className="small muted" data-testid={`not-scope-${line.line_no}`}> no scope details: left out of the estimate</span>}
        </button>
        <span className="ln-hrs">
          <span className={`v${adjusted ? " adjusted" : ""}`} data-testid={`resolved-${line.line_no}`}
                title={adjusted ? `Adjusted from ${tierHours ?? "—"} × ${line.quantity}: ${line.adjustment_reason ?? ""}` : `${tierHours ?? "—"} × ${line.quantity}`}>
            {fmt(now)} h
          </span>
          <small className="calc">{adjusted ? `library ${tierHours ?? "—"}` : `${tierHours ?? "—"} × ${line.quantity}`}</small>
        </span>
        {editable ? (
          <button
            className="ln-x"
            data-testid={`remove-${line.line_no}`}
            aria-label={`Remove ${nameOf(line)} from this estimate`}
            title="Remove from this estimate"
            onClick={onRemove}
          >
            ×
          </button>
        ) : <span />}
        <div className="ln-meta">
          {line.si_id ? <span className="siid">{line.si_id}</span> : <span className="pill quiet">CUSTOM</span>}
          <span className="plat">{line.snap_platform}</span>
          {!custom && line.chosen_role && (
            <span className="rolemark" data-testid={`role-used-${line.line_no}`}
                  title="The role this line counts as on this estimate; the library item keeps its own">
              {line.chosen_role} · library role {line.snap_role}
            </span>
          )}
          <span className="offer">
            <span className={`dot ${dot}`} aria-hidden="true" />
            {line.draft
              ? <span className="off muted">offering resolved on save</span>
              : <span className="off" data-testid={`offering-${line.line_no}`} title={offeringLabel}>{offeringLabel}</span>}
          </span>
          {line.library_refresh && (
            <span className="refreshmark" data-testid={`refreshmark-${line.line_no}`}
                  title={`Library updated — ${line.library_refresh.reason}`}>library updated</span>
          )}
          {missing.length > 0 && (
            <span className="flagmark needs" data-testid={`needs-${line.line_no}`}>Needs {needsWords(missing)}</span>
          )}
          {!missing.length && adjusted && !custom && (
            <span className="flagmark" data-testid={`adjusted-flag-${line.line_no}`}>
              Adjusted{String(line.adjustment_reason ?? "").trim() ? "" : " · no reason"}
            </span>
          )}
          {fixedWithQty && (
            <span className="flagmark" data-testid={`fixed-qty-flag-${line.line_no}`}
                  title="A fixed estimate counted more than once resolves as quantity × hours, and is flagged for review">
              fixed × {line.quantity} — review
            </span>
          )}
        </div>
        {scopeRules && (
          <div className="ln-notice" role="note" data-testid={`not-counted-${line.line_no}`}>
            <b>{now === 1 ? "This 1 hour is" : `These ${fmt(now)} hours are`} not in the estimate.</b>{" "}
            {whyNotCounted([line], scopeRules)}{" "}
            {`Change the role on this line to ${orList(scopeRules.counted_roles)} if the work should be estimated.`}
          </div>
        )}
        <div className="ln-r3">
          <div className="ln-ctl">
            {!custom && (
              <select
                className="ln-tier"
                value={line.selected_complexity}
                disabled={!editable}
                data-testid={`tier-${line.line_no}`}
                aria-label="Complexity tier"
                title="Complexity tier — the library hours it carries"
                onChange={(e) => onStage({ selected_complexity: Number(e.target.value) })}
              >
                {TIERS.map((t) => (
                  <option key={t} value={t}>{TIER_LABELS[t]} · {tiers[t]} h</option>
                ))}
              </select>
            )}
            {/* the role this library line counts as on this estimate (PLAN.md §53.9 answer 12): the rule set's scope roles, or
                the library's own. Chosen here, never in the library; no reason is asked */}
            {!custom && counted.length > 0 && (
              <select
                className="ln-role"
                value={roleUsed(line)}
                disabled={!editable}
                data-testid={`role-${line.line_no}`}
                aria-label="Role on this estimate"
                title="The role this line counts as on this estimate. The library item keeps its own."
                onChange={(e) => onStage({ role: e.target.value, chosen_role: e.target.value === line.snap_role ? null : e.target.value })}
              >
                {[...counted.filter((r) => keyOf(r) !== keyOf(line.snap_role)), line.snap_role].map((r) => (
                  <option key={r} value={r}>{r === line.snap_role ? `Library role (${r})` : r}</option>
                ))}
              </select>
            )}
            <div className="qtystep" title={`Quantity · ${factorLabel(line.snap_estimating_factor)}`}>
              <button
                className="secondary"
                disabled={!editable || Number(line.quantity) <= 1}
                aria-label="One fewer"
                onClick={() => onStage({ quantity: Math.max(0.01, Number(line.quantity) - 1) })}
              >
                −
              </button>
              {/* a quantity is not always whole: half a day of configuration, 2.5
                  integrations. The column is numeric(10,2) and always has been. */}
              <input
                type="number"
                min={0.01}
                step="any"
                inputMode="decimal"
                disabled={!editable}
                key={`qty-${line.line_id}-${line.quantity}`}
                defaultValue={line.quantity}
                data-testid={`qty-${line.line_no}`}
                aria-label="Quantity"
                onBlur={(e) => {
                  const next = Number(e.target.value);
                  if (Number.isFinite(next) && next > 0 && next !== Number(line.quantity)) onStage({ quantity: next });
                }}
              />
              {unit && <span className="unit ellipsis" title={unit}>{unit}</span>}
              <button
                className="secondary"
                disabled={!editable}
                aria-label="One more"
                onClick={() => onStage({ quantity: Number(line.quantity) + 1 })}
              >
                +
              </button>
            </div>
          </div>
          {/* the factor says what the quantity counts: read to assistive technology,
              shown as the stepper's unit and its tooltip */}
          <span className="sr-only" data-testid={`qty-label-${line.line_no}`}>
            QUANTITY · {factorLabel(line.snap_estimating_factor).toUpperCase()}
          </span>
          <span className="spacer" />
          <button className={`ln-toggle${panel === "details" ? " on" : ""}`} data-testid={`details-${line.line_no}`}
                  aria-expanded={panel === "details"} onClick={() => toggle("details")}>
            Details <span aria-hidden="true">{panel === "details" ? "▴" : "▾"}</span>
          </button>
          <button className={`ln-toggle${panel === "adjust" ? " on" : ""}${adjusted || line.deal_assumptions ? " set" : ""}`}
                  data-testid={`adjust-${line.line_no}`} aria-expanded={panel === "adjust"} onClick={() => toggle("adjust")}
                  title="Adjusted hours and deal assumptions for this estimate">
            Adjust <span aria-hidden="true">{panel === "adjust" ? "▴" : "▾"}</span>
          </button>
        </div>
      </div>

      {missing.length > 0 && editable && (
        <div className="ln-complete" data-testid={`complete-${line.line_no}`}>
          {custom ? (
            <>
              {missing.includes("name") && (
                <input className="miss grow" placeholder="Name the work" aria-label={`Name, line ${shownNo}`}
                       key={`nm-${line.line_id}`} defaultValue={PLACEHOLDER_NAMES.includes(keyOf(line.snap_template_name)) ? "" : line.snap_template_name ?? ""}
                       data-testid={`complete-name-${line.line_no}`}
                       onBlur={(e) => { if (e.target.value.trim()) onStage({ template_name: e.target.value.trim() }); }} />
              )}
              {missing.includes("platform") && (
                <select className="miss" aria-label={`Platform, line ${shownNo}`} value="" data-testid={`complete-platform-${line.line_no}`}
                        onChange={(e) => e.target.value && onStage({ platform: e.target.value })}>
                  <option value="">Select a platform</option>
                  {platforms.map((x) => <option key={x}>{x}</option>)}
                </select>
              )}
              {missing.includes("role") && (
                <select className="miss" aria-label={`Role, line ${shownNo}`} value="" data-testid={`complete-role-${line.line_no}`}
                        onChange={(e) => e.target.value && onStage({ role: e.target.value })}>
                  <option value="">Select a role</option>
                  {roles.map((x) => <option key={x}>{x}</option>)}
                </select>
              )}
              {missing.includes("hours") && (
                <input className="miss hrs" type="number" min={0} step="any" inputMode="decimal" placeholder="Hours"
                       aria-label={`Hours, line ${shownNo}`} data-testid={`complete-hours-${line.line_no}`}
                       onBlur={(e) => setOwnHours(e.target.value)} />
              )}
              <span className="small muted">The hours are the line's own; no reason is asked for.</span>
            </>
          ) : (
            <>
              {missing.includes("level") && (
                <select className="miss" aria-label={`Level, line ${shownNo}`} value="" data-testid={`complete-level-${line.line_no}`}
                        onChange={(e) => e.target.value && onStage({ selected_complexity: Number(e.target.value) })}>
                  <option value="">Select a level</option>
                  {TIERS.map((t) => <option key={t} value={t}>{TIER_LABELS[t]} · {tiers[t]} h</option>)}
                </select>
              )}
              {missing.includes("quantity") && (
                <input className="miss hrs" type="number" min={0.01} step="any" inputMode="decimal" placeholder="Quantity"
                       aria-label={`Quantity, line ${shownNo}`} data-testid={`complete-quantity-${line.line_no}`}
                       onBlur={(e) => { const q = Number(e.target.value); if (e.target.value !== "" && Number.isFinite(q) && q > 0) onStage({ quantity: q }); }} />
              )}
              <span className="small">
                {line.adjustment_reason
                  ? line.adjustment_reason
                  : missing.includes("hours") ? "This line carries no hours. Choose its level and quantity, or enter the hours under Adjust."
                  : missing.includes("level") || missing.includes("quantity") ? "The worksheet did not say. Nothing is assumed: choose it here."
                  : "This library line has no role in the library."}
              </span>
            </>
          )}
        </div>
      )}

      {panel === "details" && (
        // the snapshot's thirteen fields exactly as the line holds them (PLAN.md
        // §31.4.1): a snapshot, so changed master text never appears here unless
        // an Administrator's audited edit refreshed this line — which it then says
        <div className="ln-details" data-testid={`record-${line.line_no}`}>
          {line.line_kind === "GSIM" && line.story_name && (
            /* the worksheet's own name for a library item, kept where it differs from the library's (PLAN.md §54.10) */
            <p className="small" data-testid={`scope-item-label-${line.line_no}`}><b>Scope Item Label:</b> {line.story_name}</p>
          )}
          <div className="ln-details-head">
            <span className="t">Scope item details</span>
            <span className="hint">{line.draft ? "As it will be added when you save" : "As added to this estimate"}</span>
          </div>
          <ScopeItemRecord item={fromLineSnapshot(line)} compact nameless testid={`scope-item-record-${line.line_no}`}
            note={line.library_refresh && (
              <span data-testid={`library-updated-${line.line_no}`}>
                Library updated {new Date(line.library_refresh.at).toLocaleDateString()} by {line.library_refresh.by} — “{line.library_refresh.reason}”
                {line.library_refresh.fields?.length ? ` (${line.library_refresh.fields.map((f: string) => f.replace("snap_", "").replaceAll("_", " ")).join(", ")})` : ""}
              </span>)} />
          {line.draft && (
            <p className="small muted" data-testid={`draft-note-${line.line_no}`}>
              Not saved yet. These fields are recorded on the estimate when you press Save.
            </p>
          )}
          {line.scout && (line.scout.other_estimates > 0 || line.scout.matched_si_id || line.scout.published_si_id) && (
            <div className="scout-note small" data-testid={`scout-note-${line.line_no}`}>
              {line.scout.status === "MATCHES_EXISTING" && line.scout.matched_si_id ? (
                <>
                  This looks like <b>{line.scout.matched_si_id}</b> · {line.scout.matched_template_name}
                  {line.scout.other_estimates ? ` — estimated as custom in ${line.scout.other_estimates} other engagement${line.scout.other_estimates === 1 ? "" : "s"}` : ""}.
                  {editable && onSwap && (
                    <button className="linklike" data-testid={`scout-swap-${line.line_no}`} onClick={() => void onSwap(line.scout.matched_si_id)}>
                      Use the library line instead
                    </button>
                  )}
                </>
              ) : line.scout.published_si_id ? (
                <>Published to the library as <b>{line.scout.published_si_id}</b>; this line keeps its own figures.</>
              ) : (
                <>
                  Estimated in {line.scout.other_estimates} other engagement{line.scout.other_estimates === 1 ? "" : "s"}
                  {line.scout.status === "PROPOSED" ? "; proposed for the library" : line.scout.status === "DISMISSED" ? "; a library proposal was declined" : line.scout.status === "BLOCKED_DUPLICATE" ? "; a proposal with this name is already in the queue" : ""}.
                </>
              )}
            </div>
          )}
          {!line.draft && custom && line.si_id === null && editable && !promoted && canUseLibrary(me) && (
            <button
              className="linklike"
              data-testid={`promote-${line.line_no}`}
              disabled={promoting}
              onClick={() => {
                // setPromoted(true) only runs after the POST resolves, so two
                // clicks made TWO candidates from one line — promote_line has
                // no dedupe — and an Administrator had to reject one by hand.
                if (promoting) return;
                setPromoting(true);
                void act(async () => {
                  await api.post(`/api/lines/${line.line_id}/promote`, {});
                  setPromoted(true);
                }, "Candidate created; an Administrator reviews it under Scope library → Candidates.")
                  .finally(() => setPromoting(false));
              }}
            >
              ↑ Add to shared library
            </button>
          )}
        </div>
      )}

      {panel === "adjust" && (
        <div className="ln-editor">
          {/* Adjusting the hours is ordinary work, not an exception: the library
              holds a typical figure and this deal is not always typical. A reason is
              optional (PLAN.md §52.5): it tells the next person why the numbers differ. */}
          {custom && (
            <div className="field">
              <div className="ln-title">Role and hours</div>
              <div className="adjrow on">
                <select aria-label="Role" disabled={!editable} value={roles.includes(line.snap_role) ? line.snap_role : ""}
                        data-testid={`own-role-${line.line_no}`} onChange={(e) => e.target.value && onStage({ role: e.target.value })}>
                  <option value="">Select a role</option>
                  {roles.map((x) => <option key={x}>{x}</option>)}
                </select>
                <input type="number" min={0} step="any" inputMode="decimal" aria-label="Hours for one unit" disabled={!editable}
                       key={`own-${line.line_id}-${tierHours}`} defaultValue={tierHours ?? ""} data-testid={`own-hours-${line.line_no}`}
                       onBlur={(e) => { if (Number(e.target.value) !== Number(tierHours)) setOwnHours(e.target.value); }} />
                <span className="small muted">hours{Number(line.quantity) !== 1 ? ` × ${line.quantity}` : ""} · the line's own, no reason asked for</span>
              </div>
            </div>
          )}
          {!custom && (
          <div className="field">
            <div className="ln-title">Adjusted hours for this deal</div>
            <p className="small muted" data-testid={`library-hours-${line.line_no}`}>
              Library: {fmt(Number(tierHours ?? 0) * Number(line.quantity ?? 0))} hours ({tierWord} × {line.quantity})
            </p>
            <div className={`adjrow${draft.adjusted !== "" ? " on" : ""}`}>
              <input
                type="number"
                min={0}
                step="any"
                inputMode="decimal"
                placeholder={`library: ${tierHours ?? "—"}`}
                aria-label="Adjusted hours"
                disabled={!editable}
                value={draft.adjusted}
                data-testid={`override-${line.line_no}`}
                onChange={(e) => setDraft({ ...draft, adjusted: e.target.value })}
              />
              <input
                className="grow"
                placeholder="Reason (optional)"
                aria-label="Reason for the adjustment (optional)"
                disabled={!editable}
                value={draft.reason}
                data-testid={`override-reason-${line.line_no}`}
                onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
              />
            </div>
            {badFigure && <p className="small warn">Adjusted hours must be a number of zero or more.</p>}
            {adjusted && draft.adjusted === "" && (
              <p className="small muted">Apply with the box empty to return to the library figure.</p>
            )}
            {fixedWithQty && (
              <p className="small warn" data-testid={`fixed-qty-note-${line.line_no}`}>
                Fixed estimate counted {line.quantity} times: {tierHours ?? "—"} h × {line.quantity}. Flagged for review.
              </p>
            )}
            {factorMode(line.snap_estimating_factor) === "UNDEFINED" && (
              <p className="small warn">Estimating factor: Undefined — blank in the source</p>
            )}
          </div>
          )}

          <div className="field">
            <div className="ln-title">Deal assumptions</div>
            <textarea
              rows={2}
              disabled={!editable}
              placeholder="Specific to this deal"
              value={draft.assumptions}
              data-testid={`assumptions-${line.line_no}`}
              onChange={(e) => setDraft({ ...draft, assumptions: e.target.value })}
            />
            <p className="small muted">
              Source: {line.snap_assumptions ? line.snap_assumptions : <span className="blank-marker">blank in the source</span>}
            </p>
          </div>

          <div className="ln-foot">
            {editable && (
              <button
                className="primary compact"
                data-testid={`apply-override-${line.line_no}`}
                disabled={!dirty || needsReason || badFigure}
                title={dirty ? "Stage these values on the line" : "Nothing changed in the editor"}
                onClick={apply}
              >
                Apply
              </button>
            )}
            {editable && !line.draft && (
              <button
                className="secondary compact"
                data-testid={`save-line-${line.line_no}`}
                disabled={(!dirty && !line.edited) || needsReason || badFigure}
                title="Write this line now, without saving the rest of the estimate"
                onClick={() => onSaveLine(patchFromDraft())}
              >
                Save line
              </button>
            )}
            <span className="arith">
              {tierHours ?? "—"} × {line.quantity}
              {adjusted ? <> → adjusted <b>{fmt(now)} h</b></> : <> = <b>{fmt(now)} h</b></>}
            </span>
            <span className="spacer" />
            {editable && (
              <button className="linklike danger" data-testid={`remove-expanded-${line.line_no}`} onClick={onRemove}>
                Remove
              </button>
            )}
          </div>

        </div>
      )}
    </div>
  );
}

/* The adjusting factors (PLAN.md §52.5; document 12 §9.2): the four choices the rules use, made at
 * the full-estimate step and never pre-selected. Calculate is available only when all four are
 * chosen, and carries them. The size is derived by the calculation and is never chosen. Once an
 * estimate has been calculated the step shows the choices saved with it. */
const SETTING_ROWS: Array<[string, string, string[]]> = [
  ["overall_complexity", "OVERALL COMPLEXITY", ["Low", "Medium", "High"]],
  ["new_logo", "NEW LOGO CLIENT", ["Yes", "No"]],
  ["delivery_location", "DEVELOPMENT TEAM LOCATION", ["Onshore", "Nearshore", "Offshore"]],
  ["risk_level", "RISK LEVEL · SETS CONTINGENCY", ["Low", "Medium", "High"]],
];
const SETTING_KEYS = SETTING_ROWS.map(([key]) => key);

const pctOf = (v: any) => (v == null ? "" : `${(Number(v) * 100).toLocaleString("en-US", { maximumFractionDigits: 2 })} %`);

/* one sentence of effect for each choice, as the approved screen words them */
const FACTOR_EFFECTS: Record<string, Record<string, string>> = {
  overall_complexity: {
    Low: "Low complexity: role tier follows size alone.",
    Medium: "Medium complexity: role tier is at least Medium, so a Technical Director and QA are staffed.",
    High: "High complexity: role tier is High, and UAT gains a week.",
  },
  new_logo: {
    Yes: "New logo: one extra pre-kickoff week, only if complexity is High.",
    No: "Not a new logo: pre-kickoff stays at one week.",
  },
  delivery_location: {
    Onshore: "Build lanes use the onshore Developer and Consultant roles.",
    Nearshore: "Build lanes use Nearshore Developer and Nearshore Config Specialist. Hours and timeline do not change.",
    Offshore: "Both build lanes use Offshore Developer. Hours and timeline do not change.",
  },
};

export function SettingsModal({ revision, onClose, editable, onProceed }: any) {
  // The primary action writes lines, may create the estimate, and runs a
  // calculation. It had no in-flight state at all, so it stayed live through
  // all of that — and a double press on an unsaved workspace made two estimates.
  const [busy, setBusy] = useState(false);
  // THE REFUSAL IS SHOWN HERE, AND THE STEP STAYS OPEN, so the choices are kept
  // (an estimate nobody named, a gate that still fails).
  const [refusal, setRefusal] = useState<any>(null);
  // chosen before? Gate G5 says so: it passes once the owner has calculated this revision
  const chosenBefore = (revision.gates ?? []).some((g: any) => g.id === "G5" && g.ok);
  const [form, setForm] = useState<any>(() => {
    const held: any = {};
    for (const key of SETTING_KEYS) held[key] = chosenBefore && revision[key] !== undefined ? revision[key] : null;
    return held;
  });
  const valueOf = (k: string) => (form[k] === null ? null : k === "new_logo" ? (form.new_logo ? "Yes" : "No") : form[k]);
  const set = (k: string, v: string) => setForm({ ...form, [k]: k === "new_logo" ? v === "Yes" : v });
  const rulesInForce = revision.rules_in_force;
  const contingency: Record<string, any> = rulesInForce?.contingency_pct ?? {};
  const left = SETTING_KEYS.filter((k) => form[k] === null).length;
  const effectOf = (key: string): string | null => {
    const v = valueOf(key);
    if (v === null) return null;
    if (key !== "risk_level") return FACTOR_EFFECTS[key][v];
    if (contingency[v] == null) return `${v} risk sets the contingency.`;
    return Number(contingency[v]) > 0
      ? `${v} risk: contingency would be ${pctOf(contingency[v])}, added only when the box is ticked.`
      : `${v} risk: contingency would be ${pctOf(contingency[v])}.`;
  };
  const size = revision.full_estimate?.derived?.size;
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal factors" role="dialog" aria-modal="true" aria-label="Adjusting factors" onClick={(e) => e.stopPropagation()} data-testid="settings-drawer">
        <div className="eyebrow quiet">BEFORE THE FULL ESTIMATE</div>
        <h2>Adjusting factors</h2>
        <p className="small muted" data-testid="factors-intro">
          {chosenBefore
            ? "The choices saved with this estimate. Change one to calculate with it."
            : "Chosen here, when the full estimate is produced. Nothing is pre-selected."}
        </p>
        {SETTING_ROWS.map(([key, label, options]) => (
          <div className="setting-row" key={key} role="group" aria-label={label}>
            <div className="eyebrow quiet">{label}</div>
            <div className="optionpills">
              {options.map((o) => (
                <button
                  key={o}
                  className={valueOf(key) === o ? "active" : ""}
                  aria-pressed={valueOf(key) === o}
                  disabled={!editable}
                  data-testid={`set-${key}-${o}`}
                  onClick={() => set(key, o)}
                >
                  {o}{key === "risk_level" && contingency[o] != null ? <span className="pct"> {pctOf(contingency[o])}</span> : null}
                </button>
              ))}
            </div>
          </div>
        ))}
        <div className="setting-row derived" data-testid="settings-size-readonly">
          <div className="eyebrow quiet">SIZE</div>
          <div className="small">
            {size && <><b>{size}</b> <span className="muted">when last calculated. </span></>}
            <span className="muted">Derived from the scoped build hours when the estimate is calculated. It is never chosen.</span>
          </div>
        </div>
        <div className="small factor-effects" data-testid="factor-effects" aria-live="polite">
          {SETTING_KEYS.map((key) => effectOf(key)).filter(Boolean).map((text) => <div key={text!}>{text}</div>)}
        </div>
        <p className="small muted" data-testid="settings-rules-in-force">
          {rulesInForce?.rule_version
            ? <>Rules {rulesInForce.rule_version}{rulesInForce.rate_card_version ? ` and rate card ${rulesInForce.rate_card_version}` : ""} are in force.</>
            : <>Catalogue release {revision.capability_release_id} is in force.</>}
        </p>
        {refusal && <ErrorNotice error={refusal} />}
        {refusal?.detail?.gates && (
          <ul className="checks" data-testid="factors-gates">
            {refusal.detail.gates.filter((g: any) => !g.ok).map((g: any) => (
              <li key={g.id}><span className="okbadge fix">Fix</span><span>{g.problems.map((x: any) => x.text).join(" ")}</span></li>
            ))}
          </ul>
        )}
        <div className="modal-foot">
          <button className="primary" data-testid="settings-proceed" disabled={busy || left > 0}
                  onClick={async () => {
                    if (busy || left > 0) return;
                    setBusy(true);
                    setRefusal(null);
                    try {
                      const failure = await onProceed(form);
                      if (failure) setRefusal(failure);
                    } finally {
                      setBusy(false);
                    }
                  }}>
            {busy ? "Calculating…" : "Calculate full estimate"}
          </button>
          <button className="secondary" onClick={onClose}>Cancel</button>
          <span className="small muted" data-testid="factors-left" aria-live="polite">
            {left ? `${left} still to choose.` : "All four chosen."}
          </span>
        </div>
      </div>
    </div>
  );
}

/** A custom line for this estimate only — the prototype's inline form.
 *
 * The estimating factor is a MODE, not a label (QA 2026-08-28, F1). A custom
 * line is either a Fixed Estimate — the hours are the whole item — or Per unit,
 * where the hours are per unit of a named thing and the quantity is how many
 * units. Either way there is ONE hours number; the prototype stores it at every
 * complexity level, and so does this (the level buttons on a custom line all
 * show the same figure, which is the honest rendering of "this line has no
 * complexity tiers of its own").
 *
 * Roles and known units come from /api/reference/vocabulary — the database's
 * own lists — because a list typed into this component is how the form came to
 * offer a role the database does not have. A unit not yet in the list is
 * allowed: publication grows the vocabulary (product owner decision 1).
 */
export function CustomLineForm({ onClose, onAdd, chooseLevel }: any) {
  const [form, setForm] = useState<any>({
    template_name: "", platform: "", group: "Custom", description: "", assumptions: "",
    scoping_guidance: "", scoping_questions: "",
    // STRINGS, for the same reason CatalogueBrowser holds its quantity as one:
    // a controlled number input whose state is Number(e.target.value) has the
    // decimal point eaten as it is typed, because the DOM returns "" for an
    // intermediate value like "2." and React writes the coerced number back
    // over it. The comment below promises 2.5 integrations and the column is
    // numeric(10,2); this is what lets anyone actually type one.
    factor_mode: "fixed", unit_label: "", hours: "", quantity: "1", role: "", level: null,
  });
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const perUnit = form.factor_mode === "per_unit";
  // THE TOTAL SHOWN IS THE TOTAL THAT WILL BE STAGED, and the quantity is part
  // of readiness. Clearing the QTY box yields 0; `|| 1` made the form promise
  // "= 8 h" while staging a line that immediately rendered "× 0 … 0 h", and the
  // API then refused it (quantity must be > 0), landing a 422 in the middle of
  // saveAll's add loop — which was the easiest way to produce the duplicate
  // lines that failure used to cause (PLAN.md §25).
  const hoursNum = Number(form.hours);
  const qtyNum = Number(form.quantity);
  // hours and a role may be left for later: the line is saved incomplete and says what it needs
  const hoursGiven = form.hours !== "" && Number.isFinite(hoursNum) && hoursNum >= 0;      // 0 is a number (PLAN.md §53.9 answer 17)
  const hoursOk = form.hours === "" || (Number.isFinite(hoursNum) && hoursNum >= 0);
  const qtyOk = form.quantity !== "" && Number.isFinite(qtyNum) && qtyNum > 0;
  const total = hoursGiven && qtyOk ? hoursNum * qtyNum : 0;
  const ready = form.template_name.trim() && form.platform && hoursOk && qtyOk
    && (!perUnit || form.unit_label.trim()) && (!chooseLevel || form.level);
  // Say WHICH field is not ready. The readiness check gained the quantity when
  // "= 8 h" could be promised for a line the API would refuse — but a disabled
  // button with no reason is its own dead end, which is what a cleared box
  // used to produce.
  const notReady = !form.template_name.trim() ? "Name the work."
    : !form.platform ? "Choose a platform."
    : !hoursOk ? "Hours must be a number of zero or more."
    : !qtyOk ? "Quantity must be a number above zero."
    : perUnit && !form.unit_label.trim() ? "Name the unit."
    : chooseLevel && !form.level ? "Choose the level."
    : null;

  const stillNeeds = [!form.role && "a role"].filter(Boolean) as string[];
  const submit = () => {
    const hours = hoursGiven ? hoursNum : 0;
    onAdd({
      template_name: form.template_name, platform: form.platform, group: form.group,
      description: form.description, assumptions: form.assumptions,
      // optional (PLAN.md §31.3, D-A5): guidance the scout can read across
      // estimates and promotion carries into the candidate; blank stays blank
      scoping_guidance: form.scoping_guidance.trim() || null, scoping_questions: form.scoping_questions.trim() || null,
      // the factor the line carries: the unit's name, or the fixed marker —
      // exactly what the source workbook itself does
      estimating_factor: perUnit ? form.unit_label.trim() : "Fixed Estimate",
      role: form.role, quantity: qtyNum,
      level_1_hours: hours, level_2_hours: hours, level_3_hours: hours,
      ...(chooseLevel ? { selected_complexity: form.level } : {}),
    });
    onClose();
  };

  return (
    <div className="custom-form" data-testid="custom-line-form">
      <div className="eyebrow quiet">CUSTOM SCOPE ITEM · THIS ESTIMATE</div>
      <input placeholder="What's the work?" data-testid="cf-name" value={form.template_name}
             onChange={(e) => set("template_name", e.target.value)} />
      <input placeholder="Scope item group (e.g. Case Management)" data-testid="cf-group" value={form.group}
             onChange={(e) => set("group", e.target.value)} />
      <div className="two">
        <select data-testid="cf-platform" value={form.platform} onChange={(e) => set("platform", e.target.value)}>
          <option value="">Platform…</option>
          {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
        </select>
        <select data-testid="cf-role" aria-label="Role" className={form.role ? "" : "miss"} value={form.role} onChange={(e) => set("role", e.target.value)}>
          <option value="">Select a role</option>
          {(vocab?.roles ?? []).map((r: string) => <option key={r}>{r}</option>)}
        </select>
      </div>
      <textarea rows={2} placeholder="Description" data-testid="cf-description" value={form.description}
                onChange={(e) => set("description", e.target.value)} />
      <input placeholder="Assumptions (optional)" value={form.assumptions}
             onChange={(e) => set("assumptions", e.target.value)} />
      <details className="small">
        <summary className="muted">Scoping guidance and questions (optional)</summary>
        <textarea rows={2} placeholder="Scoping guidance — what to confirm before estimating this" data-testid="cf-guidance"
                  value={form.scoping_guidance} onChange={(e) => set("scoping_guidance", e.target.value)} />
        <textarea rows={2} placeholder="Scoping questions to ask the client" data-testid="cf-questions"
                  value={form.scoping_questions} onChange={(e) => set("scoping_questions", e.target.value)} />
      </details>

      <div className="eyebrow quiet">ESTIMATING FACTOR</div>
      <div className="factor-row">
        <div className="segmented" role="tablist">
          <button type="button" className={perUnit ? "" : "active"} data-testid="cf-fixed"
                  onClick={() => set("factor_mode", "fixed")}>Fixed Estimate</button>
          <button type="button" className={perUnit ? "active" : ""} data-testid="cf-per-unit"
                  onClick={() => set("factor_mode", "per_unit")}>Per unit</button>
        </div>
        {perUnit && (
          <>
            <input placeholder="Unit (e.g. Record Types)" data-testid="cf-unit" list="known-units"
                   value={form.unit_label} onChange={(e) => set("unit_label", e.target.value)} />
            <datalist id="known-units">
              {(vocab?.units ?? []).map((u: string) => <option key={u} value={u} />)}
            </datalist>
          </>
        )}
      </div>
      {chooseLevel && (
        <>
          <div className="eyebrow quiet">LEVEL ON THIS ESTIMATE</div>
          <div className="segmented" role="group" aria-label="Level" data-testid="cf-level">
            {["Low", "Medium", "High"].map((name, i) => (
              <button key={name} type="button" className={form.level === i + 1 ? "active" : ""} aria-pressed={form.level === i + 1}
                      onClick={() => set("level", i + 1)}>{name}</button>
            ))}
          </div>
        </>
      )}
      <div className="two arith-row">
        <div>
          <div className="eyebrow quiet">QUANTITY</div>
          <input type="number" min={0.01} step="any" inputMode="decimal" data-testid="cf-qty"
                 value={form.quantity} onChange={(e) => set("quantity", e.target.value)} />
        </div>
        <div>
          <div className="eyebrow quiet">{perUnit ? "HOURS PER UNIT" : "HOURS"}</div>
          <div className="hours-with-total">
            <input type="number" min={0} step="any" inputMode="decimal" data-testid="cf-hours"
                   value={form.hours} onChange={(e) => set("hours", e.target.value)} />
            <span className="arith" data-testid="cf-total">= {Number.isFinite(total) ? total : 0} h</span>
          </div>
        </div>
      </div>

      <div className="form-foot">
        <button className="primary compact" data-testid="cf-add" disabled={!ready} onClick={submit}
                title={notReady ?? undefined}>
          Add to estimate
        </button>
        <button className="linklike" onClick={onClose}>Cancel</button>
        {notReady && <span className="small muted" data-testid="cf-not-ready">{notReady}</span>}
        {!notReady && stillNeeds.length > 0 && (
          <span className="small warn" data-testid="cf-incomplete">Added as incomplete: it still needs {stillNeeds.join(" and ")}.</span>
        )}
      </div>
      <p className="small muted">
        Belongs to this estimate. Once added you can propose it for the shared library from the line.
      </p>
    </div>
  );
}

/** Import a Scope Definition Worksheet.
 *
 * A worksheet is the agreed output of requirements and scoping — it is the
 * scope, not a proposal about it. So it becomes estimate lines directly and you
 * read and edit them in the panel where every other line lives, rather than in a
 * modal that could not scroll and asked you to retype, row by row, a reason the
 * file itself already gives. Where its hours differ from the library's, the line
 * arrives with the adjustment already made and the worksheet recorded as its
 * reason; change it like any other line.
 */
function ImportControl({ revisionId, materialise, onDone, onError, disabled, autoOpen, onOpened }: any) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const opened = useRef(false);

  if (autoOpen && !opened.current) {
    opened.current = true;
    setTimeout(() => {
      fileRef.current?.click();
      onOpened?.();
    }, 0);
  }

  const upload = async (file: File) => {
    const form = new FormData();
    form.append("file", file);
    setBusy(true);
    try {
      // on an unsaved workspace there is no revision yet: the worksheet is the
      // commitment, so the estimate is created to receive it
      const made = await materialise?.();
      if (materialise && !made) return;          // refused (no name): the message is already on screen
      const target = made?.revisionId ?? revisionId;
      const out = await api.postForm(`/api/revisions/${target}/imports`, form);
      onDone(out);
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  return (
    <>
      <input ref={fileRef} type="file" accept=".xlsx" style={{ display: "none" }}
             onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} data-testid="import-file" />
      <button className="secondary" disabled={disabled || busy}
              onClick={() => fileRef.current?.click()} data-testid="import">
        {busy ? "Importing…" : "Import SDW…"}
      </button>
    </>
  );
}
