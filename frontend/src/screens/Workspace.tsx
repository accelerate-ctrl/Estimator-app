import { forwardRef, useEffect, useImperativeHandle, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { canUseLibrary, type Me } from "../App";
import AddToLibrary from "../components/AddToLibrary";
import ScopeItemRecord, { fromLineSnapshot } from "../components/ScopeItemRecord";
import CatalogueBrowser from "../components/CatalogueBrowser";
import { resolutionLabel, Badge, ErrorNotice, Notice, TIERS, TIER_LABELS, factorLabel, factorMode, isFixedWithQuantity, startDownload, useLoad } from "../components/common";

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
  const [customOpen, setCustomOpen] = useState(false);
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
      ? setAdds((prev) => prev.map((d) => (d.line_id === id ? { ...d, ...patch } : d)))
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
        await api.patch(`/api/lines/${id}`, patch);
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
      await api.patch(`/api/lines/${id}`, body);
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
    if (pending > 0 && !window.confirm(
        `${pending} unsaved change${pending === 1 ? "" : "s"} will be lost. Leave anyway?`)) {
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
      .map((l: any) => (edits[l.line_id] ? { ...l, ...edits[l.line_id], edited: true } : l)),
    ...adds,
  ].map((l: any, i: number) => ({ ...l, line_no: l.line_no ?? `d${i + 1}` }));
  // what the catalogue's Add button reads: the panel as it stands, drafts and
  // removals included, so it never claims an item is added that Discard took back
  const inEstimate = new Set<string>(lines.map((l: any) => l.si_id).filter(Boolean));
  const workingTotal = lines.reduce((sum: number, l: any) => sum + hoursNow(l), 0);
  const runCurrent = !!run && !stale && pending === 0;

  return (
    <div className="build">
      <div className="workbar">
        <button className="linklike" onClick={leave} data-testid="back" aria-label="Back to my estimates">← My estimates</button>
        <span className="divider" />
        <span className="name">{estimate.estimate_name}</span>
        <span className="spacer" />
        <span className="client" data-testid="revision-heading">
          Revision {revision.revision_no} <Badge status={revision.status} />
        </span>
      </div>

      {/* the estimate's own bar: what it is called, who it is for, and every
          action that belongs to the scope you are building */}
      <div className="estbar">
        <EstimateHeader
          ref={headerRef}
          estimate={estimate}
          editable={editable}
          act={act}
          onSaved={() => setSavedAt(new Date())}
          onDirty={setHeaderEdits}
        />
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
        {pending > 0 && editable && (
          <button className="secondary" data-testid="discard-changes" onClick={discard}>
            Discard
          </button>
        )}
        <button
          className={pending || (isNew && !madeId) ? "primary" : "secondary"}
          disabled={!editable || saving}
          data-testid="save-estimate"
          onClick={async () => {
            const n = pending;
            // My estimates lists estimates that have lines and were saved, so
            // promising it will be findable there is only true once it has any.
            // Saying so is the point: an estimate with no scope on it is not
            // hidden by accident, and the way to put it on the list is named.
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
              ". They are estimate lines now — edit them like any other.");
          }}
          onError={setError}
          disabled={!editable}
        />
        <button
          className="secondary"
          disabled={lines.length === 0 || pending > 0 || (isNew && !madeId)}
          title={pending || (isNew && !madeId) ? "Save your changes first — the export reads what is saved" : undefined}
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
            className="secondary"
            data-testid="view-full-estimate"
            onClick={() => nav(`/estimates/${estimateId}/results/${revision.revision_id}`)}
          >
            View full estimate
          </button>
        )}
        {revision.lead_offering_prompt && lines.length > 0 && !isNew && (
          <span className="small muted lead-prompt" data-testid="lead-prompt" title="Enabling and delivery-service lines are attributed to the lead offering; without one they land in an Unallocated row. The total is unaffected.">
            No lead offering set — set-up and delivery-service hours will show as Unallocated.
          </span>
        )}
        <button
          className="proceed compact"
          disabled={lines.length === 0}
          data-testid="proceed-top"
          onClick={() => setSettingsOpen(true)}
        >
          Proceed to full estimate →
        </button>
      </div>

      <div className="build-body">
        <ErrorNotice error={error} onDismiss={() => setError(null)} />
        <Notice text={notice} onDismiss={() => setNotice(null)} />
        {warnings && (
          <div className={warnings.length ? "error-notice" : "notice"} data-testid="validation-summary">
            {warnings.length === 0 && "Validation passed with no warnings."}
            {warnings.map((w, i) => (
              <div key={i}>
                Line {w.line_no} ({w.si_id ?? "custom"}): {w.warning}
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
            {/* the offerings this deal is sold as (migration 0016, PLAN.md
                §31.2.5): optional, one of them the lead; every editable line
                re-resolves against them, and the Results total by them */}
            {(!isNew || madeId) && (
              <DealOfferings estimateId={(isNew ? madeId : estimateId) as string} editable={editable}
                             current={revision.deal_offerings ?? []} act={act} onChanged={reloadAll} />
            )}
            <div className="cart-head">
              <div className="title">Estimate lines</div>
              <span className="spacer" />
              <button className="dashed" onClick={() => setCustomOpen(!customOpen)} data-testid="open-custom">
                + Custom (this estimate)
              </button>
              {canUseLibrary(me) && (
                // An Administrator proposing a reusable item to the shared
                // library is not doing anything to this estimate: the candidate
                // records no line (candidates.create_candidate writes
                // origin_line_id NULL). This used to wait for a saved estimate
                // on a rule that does not exist, which read as a dead control.
                <button
                  className="primary compact"
                  onClick={() => setLibraryOpen(true)}
                  data-testid="open-library"
                >
                  + Add to library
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

            {lines.length === 0 && !customOpen && (
              <div className="cart-empty">Add items from the catalogue, import an SDW, or create a custom line.</div>
            )}
            <div className="cart-lines">
              {lines.map((line: any) => (
                <CartLine
                  key={line.line_id}
                  line={line}
                  editable={editable}
                  act={act}
                  me={me}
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
        {runCurrent
          ? <span className="v" data-testid="scope-total">{fmt(Number(run.scope_hours))}<i> hrs</i></span>
          : <span className="v working" data-testid="working-total">{fmt(workingTotal)}<i> hrs</i></span>}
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
            await act(async () => {
              if (editable) await api.put(`/api/revisions/${saved.revisionId}/settings`, form);
              await api.post(`/api/revisions/${saved.revisionId}/calculate`);
              nav(`/estimates/${saved.estimateId}/results/${saved.revisionId}`);
            });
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

/** Hours for reading: whole where whole, two decimals otherwise. */
export function fmt(n: number): string {
  if (!Number.isFinite(n)) return "—";
  const rounded = Math.round(n * 100) / 100;
  return Number.isInteger(rounded) ? String(rounded) : rounded.toFixed(2).replace(/0$/, "");
}

/** One line: the name and its hours as they stand, opening to an editor that
 * holds everything about the line at once — the complexity tier, the quantity,
 * the adjusted hours with their reason, and the deal assumptions.
 *
 * Tier and quantity change on the click. The three typed fields live in the
 * editor until APPLY stages them together as one change, or SAVE THIS LINE
 * writes them now — so a line can be edited and committed per Scope Item
 * without saving the whole estimate. The editor is re-derived from the line
 * whenever the line's values move (a staged apply, a save, a reload), so it
 * never shows text the line no longer holds. There is no "use library hours"
 * control: an empty adjusted box IS the library hours, and applying it on a
 * line that has an adjustment clears the adjustment. */
function CartLine({ line, editable, act, me, onStage, onSaveLine, onRemove, onSwap }:
                  { line: any; editable: boolean; act: any; me: Me;
                    onStage: (patch: any) => void; onSaveLine: (patch: any) => void; onRemove: () => void;
                    onSwap?: (siId: string) => Promise<void> }) {
  const [open, setOpen] = useState(false);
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

  const tierHours = [null, line.snap_level_1_hours, line.snap_level_2_hours, line.snap_level_3_hours][
    line.selected_complexity
  ];
  const now = hoursNow(line);
  const adjusted = line.adjusted_hours !== null && line.adjusted_hours !== undefined && line.adjusted_hours !== "";
  // a fixed estimate counted more than once: resolved as quantity × hours like
  // any row, and flagged so the reviewer sees it (FIXED_WITH_QUANTITY)
  const fixedWithQty = isFixedWithQuantity(line.snap_estimating_factor, line.quantity);
  const base = held();
  const dirty = draft.adjusted !== base.adjusted || draft.reason !== base.reason || draft.assumptions !== base.assumptions;
  const needsReason = draft.adjusted !== "" && !draft.reason.trim();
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

  return (
    <div className={`cart-line${line.draft ? " draft" : ""}${line.edited ? " edited" : ""}`}
         data-testid={`line-${line.line_no}`}>
      {/* Removing a line should cost one click, not three. The head stays a
          button that opens the row, and the × sits beside it as its own
          control — a button cannot be nested inside a button, and a remove
          hidden behind an expand is a remove you have to go looking for. */}
      <div className={`line-row ${open ? "open" : ""}`}>
      <button className={`line-head ${open ? "open" : ""}`} onClick={() => setOpen(!open)}>
        <span className="grow">
          <span className="nm">
            {line.si_id ? <span className="siid">{line.si_id}</span> : <span className="pill quiet">CUSTOM</span>}
            <span className="ellipsis">{line.snap_template_name}</span>
          </span>
          <span className="sub">
            {line.snap_platform} / {line.snap_group} · {line.snap_role} · {TIER_LABELS[line.selected_complexity]} ×{" "}
            {line.quantity}
            {adjusted && <span className="adjmark"> · adjusted</span>}
            {line.library_refresh && <span className="refreshmark" data-testid={`refreshmark-${line.line_no}`} title={`Library updated — ${line.library_refresh.reason}`}> · library updated</span>}
            {!line.draft && (
              <span className="offmark" data-testid={`offering-${line.line_no}`}> · {line.offering_label ?? resolutionLabel(line.offering_resolution, line.line_kind)}</span>
            )}
            {fixedWithQty && (
              <span className="flagmark" data-testid={`fixed-qty-flag-${line.line_no}`}
                    title="A fixed estimate counted more than once resolves as quantity × hours, and is flagged for review">
                {" "}· fixed × {line.quantity} — review
              </span>
            )}
          </span>
        </span>
        <span className={`hrs ${adjusted ? "adjusted" : ""}`} data-testid={`resolved-${line.line_no}`}
              title={adjusted ? `Adjusted from ${tierHours ?? "—"} × ${line.quantity}: ${line.adjustment_reason ?? ""}` : `${tierHours ?? "—"} × ${line.quantity}`}>
          {fmt(now)} h
        </span>
      </button>
        {editable && (
          <button
            className="line-remove"
            data-testid={`remove-${line.line_no}`}
            aria-label={`Remove ${line.snap_template_name} from this estimate`}
            title="Remove from this estimate"
            onClick={onRemove}
          >
            ×
          </button>
        )}
      </div>

      {open && (
        <div className="line-body">
          <div className="editor-grid">
            {line.line_kind !== "CUSTOM" && (
              <div className="field">
                <div className="eyebrow quiet">COMPLEXITY TIER</div>
                <div className="tierpills">
                  {TIERS.map((t) => (
                    <button
                      key={t}
                      className={line.selected_complexity === t ? "active" : ""}
                      disabled={!editable}
                      data-testid={t === 1 ? `tier-${line.line_no}` : undefined}
                      onClick={() => onStage({ selected_complexity: t })}
                    >
                      {TIER_LABELS[t]}
                    </button>
                  ))}
                </div>
              </div>
            )}
            <div className="field">
              {/* the prototype's own label: a per-unit quantity says what one unit
                  is, so adjusting it is never a guess about what is being counted */}
              <div className="eyebrow quiet" data-testid={`qty-label-${line.line_no}`}>
                {/* the factor says what the quantity counts: a per-unit line names
                    its unit, a fixed line says so, an undefined one says that */}
                QUANTITY · {factorLabel(line.snap_estimating_factor).toUpperCase()}
              </div>
              <div className="qtystep">
                <button
                  className="secondary"
                  disabled={!editable || Number(line.quantity) <= 1}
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
                  onBlur={(e) => {
                    const next = Number(e.target.value);
                    if (Number.isFinite(next) && next > 0 && next !== Number(line.quantity)) onStage({ quantity: next });
                  }}
                />
                <button
                  className="secondary"
                  disabled={!editable}
                  onClick={() => onStage({ quantity: Number(line.quantity) + 1 })}
                >
                  +
                </button>
              </div>
              {fixedWithQty && (
                <div className="small warn" data-testid={`fixed-qty-note-${line.line_no}`}>
                  Fixed estimate counted {line.quantity} times: {tierHours ?? "—"} h × {line.quantity}. Flagged for review.
                </div>
              )}
            </div>
          </div>

          {/* Adjusting the hours is ordinary work, not an exception: the library
              holds a typical figure and this deal is not always typical. The
              reason is still required — it is what tells the next person why the
              numbers differ, and it is what the override-trend detection reads —
              asked for beside the number rather than discovered as a rejection. */}
          <div className={`adjust ${draft.adjusted !== "" ? "on" : ""}`}>
            <div className="eyebrow quiet">ADJUSTED HOURS FOR THIS DEAL</div>
            <div className="inline-fields">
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
                placeholder="Why these hours? e.g. two legacy systems in scope"
                aria-label="Reason for the adjustment"
                disabled={!editable}
                value={draft.reason}
                data-testid={`override-reason-${line.line_no}`}
                onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
              />
            </div>
            <p className="small muted">
              Library figure at this tier: {tierHours ?? "—"} h × {line.quantity}.{" "}
              {adjusted ? `Adjusted to ${fmt(Number(line.adjusted_hours))} h for this deal.` : "Leave the box empty to use it."}
              {adjusted && draft.adjusted === "" && " Apply with the box empty to return to the library figure."}
            </p>
            {needsReason && (
              <p className="small warn" data-testid={`override-hint-${line.line_no}`}>
                Add a reason to apply this adjustment.
              </p>
            )}
            {badFigure && <p className="small warn">Adjusted hours must be a number of zero or more.</p>}
          </div>

          <div className="eyebrow quiet">ASSUMPTIONS · DEAL-SPECIFIC</div>
          <textarea
            rows={2}
            disabled={!editable}
            value={draft.assumptions}
            data-testid={`assumptions-${line.line_no}`}
            onChange={(e) => setDraft({ ...draft, assumptions: e.target.value })}
          />
          {line.snap_assumptions && <div className="small muted">Source assumptions kept: {line.snap_assumptions}</div>}

          {editable && (
            <div className="line-actions">
              <button
                className="primary compact"
                data-testid={`apply-override-${line.line_no}`}
                disabled={!dirty || needsReason || badFigure}
                title={dirty ? "Stage these values on the line" : "Nothing changed in the editor"}
                onClick={apply}
              >
                Apply
              </button>
              {!line.draft && (
                <button
                  className="secondary compact"
                  data-testid={`save-line-${line.line_no}`}
                  disabled={(!dirty && !line.edited) || needsReason || badFigure}
                  title="Write this line now, without saving the rest of the estimate"
                  onClick={() => onSaveLine(patchFromDraft())}
                >
                  Save this line
                </button>
              )}
              <span className="arith">
                {tierHours ?? "—"} × {line.quantity}
                {adjusted ? <> → adjusted <b>{fmt(now)} h</b></> : <> = <b>{fmt(now)} h</b></>}
              </span>
            </div>
          )}

          {factorMode(line.snap_estimating_factor) === "UNDEFINED" && (
            <div className="warn small">Estimating factor: Undefined — blank in the source</div>
          )}

          {line.draft && (
            <p className="small muted" data-testid={`draft-note-${line.line_no}`}>
              Not saved yet. Its thirteen fields are snapshotted and its attribution frozen when you press Save.
            </p>
          )}

          {!line.draft && (
            <OfferingOnThisDeal line={line} editable={editable} onSaveLine={onSaveLine} />
          )}

          {/* the snapshot's thirteen fields exactly as the line holds them (PLAN.md
              §31.4.1): a snapshot, so changed master text never appears here unless
              an Administrator's audited edit refreshed this line — which it then says */}
          <details className="frozen si-record-details" data-testid={`record-${line.line_no}`}>
            <summary>The Scope Item{line.draft ? " (as it will be snapshotted)" : " · as added to this estimate"}</summary>
            <ScopeItemRecord item={fromLineSnapshot(line)} compact testid={`scope-item-record-${line.line_no}`}
              note={line.library_refresh && (
                <span data-testid={`library-updated-${line.line_no}`}>
                  Library updated {new Date(line.library_refresh.at).toLocaleDateString()} by {line.library_refresh.by} — “{line.library_refresh.reason}”
                  {line.library_refresh.fields?.length ? ` (${line.library_refresh.fields.map((f: string) => f.replace("snap_", "").replaceAll("_", " ")).join(", ")})` : ""}
                </span>)} />
          </details>

          {!line.draft && (
          <details className="frozen">
            <summary>Frozen attribution</summary>
            <div className="small" data-testid={`attribution-${line.line_no}`}>
              <div>
                <b>Capability</b>:{" "}
                {line.capability_attribution.length
                  ? line.capability_attribution.map((a: any) => `${a.l1_key}→${a.sub_cap_id} via ${a.l3_id}`).join("; ")
                  : "none at add time"}
              </div>
              <div>
                <b>Productised offering</b>:{" "}
                {line.offering_label ?? "not resolved"}
                {line.offering_attribution.length > 1 && <span className="muted"> · also builds for {line.offering_attribution.filter((a: any) => !a.is_primary).map((a: any) => a.offering_id).join(", ")}</span>}
              </div>
            </div>
          </details>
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
          <div className="line-foot">
            {!line.draft && line.line_kind === "CUSTOM" && line.si_id === null && editable && !promoted && canUseLibrary(me) && (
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

/* The five settings the engine asks for, in the prototype's shape: one row of
 * option pills each, and one primary action that is the calculation itself.
 * They are the deal's shape, not the application's preferences — which is why
 * they belong here, in the way to the full estimate, and not behind a Settings
 * button in the bar. */
const SETTING_ROWS: Array<[string, string, string[]]> = [
  ["overall_complexity", "OVERALL COMPLEXITY", ["Low", "Medium", "High"]],
  ["overall_size", "OVERALL SIZE", ["Small", "Medium", "Large"]],
  ["risk_level", "RISK LEVEL (REFERENCE ONLY)", ["Low", "Medium", "High"]],
  ["new_logo", "NEW LOGO CLIENT?", ["Yes", "No"]],
  ["delivery_location", "DEVELOPMENT TEAM LOCATION", ["Onshore", "Nearshore", "Offshore"]],
];

/* the schema's own defaults (estimate.estimate_revision): what a revision holds
 * before anyone chooses, and what the modal shows for a revision that does not
 * exist yet — it used to post nothing for those and the calculation never ran */
const SETTING_DEFAULTS: Record<string, any> = {
  overall_complexity: "Medium", overall_size: "Medium", risk_level: "Medium",
  new_logo: false, delivery_location: "Onshore",
};

function SettingsModal({ revision, onClose, editable, onProceed }: any) {
  // The primary action writes lines, may create the estimate, and runs a
  // calculation. It had no in-flight state at all, so it stayed live through
  // all of that — and a double press on an unsaved workspace made two estimates.
  const [busy, setBusy] = useState(false);
  // THE REFUSAL IS SHOWN HERE, AND THE MODAL STAYS OPEN.
  //
  // Two wrong answers came before this one. First the error was set on the
  // screen behind and painted UNDER .modal-backdrop's scrim, so the commonest
  // refusal on this path — ESTIMATE_NEEDS_A_NAME, from an estimate nobody
  // named — was invisible and the button looked dead. Then the modal was
  // closed to reveal it, which threw away the five settings the person had
  // just chosen; they had to pick them all again after naming the estimate.
  // The settings live in this component's state, so the modal has to stay.
  const [refusal, setRefusal] = useState<any>(null);
  const [form, setForm] = useState<any>(() => {
    const held: any = {};
    for (const key of Object.keys(SETTING_DEFAULTS)) {
      held[key] = revision[key] === null || revision[key] === undefined ? SETTING_DEFAULTS[key] : revision[key];
    }
    return held;
  });
  const valueOf = (k: string) => (k === "new_logo" ? (form.new_logo ? "Yes" : "No") : form[k]);
  const set = (k: string, v: string) => setForm({ ...form, [k]: k === "new_logo" ? v === "Yes" : v });
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()} data-testid="settings-drawer">
        <h2>Project settings</h2>
        <p className="small muted">
          The five settings the estimation engine asks for. Risk is captured for reference and does not affect the
          calculation.
        </p>
        {SETTING_ROWS.map(([key, label, options]) => (
          <div className="setting-row" key={key}>
            <div className="eyebrow quiet">{label}</div>
            <div className="optionpills">
              {options.map((o) => (
                <button
                  key={o}
                  className={valueOf(key) === o ? "active" : ""}
                  disabled={!editable}
                  data-testid={`set-${key}-${o}`}
                  onClick={() => set(key, o)}
                >
                  {o}
                </button>
              ))}
            </div>
          </div>
        ))}
        <p className="small muted">
          Catalogue release {revision.capability_release_id} and rule {revision.rule_version} are in force (read-only).
        </p>
        {refusal && <ErrorNotice error={refusal} />}
        <div className="modal-foot">
          <button className="primary" data-testid="settings-proceed" disabled={busy}
                  onClick={async () => {
                    if (busy) return;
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
function CustomLineForm({ onClose, onAdd }: any) {
  const [form, setForm] = useState<any>({
    template_name: "", platform: "", group: "Custom", description: "", assumptions: "",
    scoping_guidance: "", scoping_questions: "",
    // STRINGS, for the same reason CatalogueBrowser holds its quantity as one:
    // a controlled number input whose state is Number(e.target.value) has the
    // decimal point eaten as it is typed, because the DOM returns "" for an
    // intermediate value like "2." and React writes the coerced number back
    // over it. The comment below promises 2.5 integrations and the column is
    // numeric(10,2); this is what lets anyone actually type one.
    factor_mode: "fixed", unit_label: "", hours: "", quantity: "1", role: "Consultant",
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
  const hoursOk = form.hours !== "" && Number.isFinite(hoursNum) && hoursNum > 0;
  const qtyOk = form.quantity !== "" && Number.isFinite(qtyNum) && qtyNum > 0;
  const total = hoursOk && qtyOk ? hoursNum * qtyNum : 0;
  const ready = form.template_name.trim() && form.platform && hoursOk && qtyOk
    && (!perUnit || form.unit_label.trim());
  // Say WHICH field is not ready. The readiness check gained the quantity when
  // "= 8 h" could be promised for a line the API would refuse — but a disabled
  // button with no reason is its own dead end, which is what a cleared box
  // used to produce.
  const notReady = !form.template_name.trim() ? "Name the work."
    : !form.platform ? "Choose a platform."
    : !hoursOk ? "Hours must be a number above zero."
    : !qtyOk ? "Quantity must be a number above zero."
    : perUnit && !form.unit_label.trim() ? "Name the unit."
    : null;

  const submit = () => {
    const hours = hoursNum;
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
        <select data-testid="cf-role" value={form.role} onChange={(e) => set("role", e.target.value)}>
          {(vocab?.roles ?? ["Consultant"]).map((r: string) => <option key={r}>{r}</option>)}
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


/** The offerings this deal is sold as, one of them the lead (PLAN.md §31.2.5).
 * Optional in version 1: with none set, every productised line resolves to
 * its own primary offering and the results say "not among this deal's
 * offerings" for nothing. Saving re-resolves every line of every editable
 * revision; a frozen revision keeps what it was frozen with. */
function DealOfferings({ estimateId, editable, current, act, onChanged }:
                       { estimateId: string; editable: boolean; current: any[]; act: any; onChanged: () => void }) {
  const [all] = useLoad<any>(() => api.get("/api/offerings"), []);
  const [open, setOpen] = useState(false);
  const [picked, setPicked] = useState<string[]>(current.map((d: any) => d.offering_id));
  const [lead, setLead] = useState<string | null>(current.find((d: any) => d.is_lead)?.offering_id ?? null);
  useEffect(() => {
    setPicked(current.map((d: any) => d.offering_id));
    setLead(current.find((d: any) => d.is_lead)?.offering_id ?? null);
  }, [current.map((d: any) => `${d.offering_id}:${d.is_lead}`).join(",")]);
  const toggle = (id: string) => {
    const next = picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id];
    setPicked(next);
    if (lead && !next.includes(lead)) setLead(null);
    if (!lead && next.length === 1) setLead(next[0]);
  };
  const save = () => act(async () => {
    await api.put(`/api/estimates/${estimateId}/offerings`, { offering_ids: picked, lead_offering_id: lead });
    setOpen(false);
    onChanged();
  }, picked.length ? "Deal offerings saved — every editable line was re-resolved against them." : "Deal offerings cleared — lines resolve to their own primary offering.");
  return (
    <div className="deal-offerings" data-testid="deal-offerings">
      <div className="small">
        <span className="eyebrow quiet">OFFERINGS ON THIS DEAL</span>{" "}
        {current.length === 0
          ? <span className="muted">none set — lines resolve to their own primary offering</span>
          : current.map((d: any) => <span key={d.offering_id} className={`pill ${d.is_lead ? "role fixed" : "quiet"}`}>{d.offering_name}{d.is_lead ? " · lead" : ""}</span>)}
        {editable && <button className="linklike" data-testid="deal-offerings-edit" onClick={() => setOpen(!open)}>{open ? "close" : "change"}</button>}
      </div>
      {open && (
        <div className="deal-offerings-editor">
          {(all?.offerings ?? []).map((o: any) => (
            <label key={o.offering_id} className="check small" data-testid={`deal-offering-${o.offering_id}`}>
              <input type="checkbox" checked={picked.includes(o.offering_id)} onChange={() => toggle(o.offering_id)} /> {o.offering_name}
              {picked.includes(o.offering_id) && (
                <button className={`linklike ${lead === o.offering_id ? "" : "muted"}`} onClick={(e) => { e.preventDefault(); setLead(o.offering_id); }}
                        data-testid={`deal-lead-${o.offering_id}`}>{lead === o.offering_id ? "lead" : "make lead"}</button>
              )}
            </label>
          ))}
          <div className="inline-fields">
            <button className="primary compact" data-testid="deal-offerings-save" onClick={save}>Save</button>
            <span className="small muted">Every line of this revision is re-resolved; a line you overrode keeps its override.</span>
          </div>
        </div>
      )}
    </div>
  );
}

/** One line's offering decision on this deal (PLAN.md §31.2.8 e, f; §33.5): the
 * resolver's answer in words, and the override — a capability of one of the
 * eight offerings, or a Data Modernization data product, with the reason, the
 * same rule as an hours override. */
function OfferingOnThisDeal({ line, editable, onSaveLine }: { line: any; editable: boolean; onSaveLine: (patch: any) => void }) {
  const [open, setOpen] = useState(false);
  const [offerings] = useLoad<any>(() => (open ? api.get("/api/offering-review/offerings").catch(() => api.get("/api/offerings")) : Promise.resolve(null)), [open]);
  const [offering, setOffering] = useState("");
  const [capability, setCapability] = useState("");
  const [reason, setReason] = useState("");
  const [caps] = useLoad<any>(() => (offering ? api.get(`/api/offerings/${encodeURIComponent(offering)}/capabilities`) : Promise.resolve(null)), [offering]);
  const [products] = useLoad<any>(() => (offering === "OFF-DMOD" ? api.get("/api/offerings/OFF-DMOD/data-products") : Promise.resolve(null)), [offering]);
  const res = line.offering_resolution;
  return (
    <div className="line-offering small" data-testid={`line-offering-${line.line_no}`}>
      <span className="eyebrow quiet">OFFERING ON THIS DEAL</span>{" "}
      <span>{line.offering_label ?? resolutionLabel(res, line.line_kind)}</span>
      {(res?.also_serves?.length ?? 0) > 0 && (
        <span className="muted" data-testid={`line-also-serves-${line.line_no}`}> · also builds for {res.also_serves.join(", ")} (no hours moved)</span>
      )}
      {editable && line.line_kind !== "CUSTOM" && (
        <>
          {" "}
          <button className="linklike" onClick={() => setOpen(!open)} data-testid={`offering-override-${line.line_no}`}>{open ? "close" : res?.method === "OVERRIDE" ? "change override" : "override"}</button>
          {res?.method === "OVERRIDE" && (
            <button className="linklike" onClick={() => onSaveLine({ clear_offering_override: true })} data-testid={`offering-override-clear-${line.line_no}`}>clear override</button>
          )}
        </>
      )}
      {open && (
        <div className="inline-fields">
          <select value={offering} onChange={(e) => { setOffering(e.target.value); setCapability(""); }} data-testid={`offering-override-offering-${line.line_no}`}>
            <option value="">Offering…</option>
            {(offerings?.offerings ?? []).map((o: any) => <option key={o.offering_id} value={o.offering_id}>{o.offering_name}</option>)}
          </select>
          {offering === "OFF-DMOD" ? (
            <select value={capability} onChange={(e) => setCapability(e.target.value)} data-testid={`offering-override-data-product-${line.line_no}`}>
              <option value="">Data-product offering…</option>
              {(products?.data_products ?? []).map((d: any) => <option key={d.offering_id} value={d.offering_id}>{d.offering_name}</option>)}
            </select>
          ) : (
            <select value={capability} onChange={(e) => setCapability(e.target.value)} disabled={!offering} data-testid={`offering-override-capability-${line.line_no}`}>
              <option value="">Capability…</option>
              {(caps?.capabilities ?? []).map((c: any) => <option key={c.capability_id} value={c.capability_id}>{c.capability_name}</option>)}
            </select>
          )}
          <input className="grow" placeholder="Why this offering on this deal?" value={reason} onChange={(e) => setReason(e.target.value)} data-testid={`offering-override-reason-${line.line_no}`} />
          <button className="primary compact" disabled={!capability || !reason.trim()} data-testid={`offering-override-save-${line.line_no}`}
                  onClick={() => { onSaveLine({ override_capability_id: capability, override_reason: reason.trim() }); setOpen(false); }}>Apply</button>
        </div>
      )}
    </div>
  );
}
