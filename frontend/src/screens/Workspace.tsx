import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../api";
import { canUseLibrary, type Me } from "../App";
import AddToLibrary from "../components/AddToLibrary";
import CatalogueBrowser from "../components/CatalogueBrowser";
import { Badge, ErrorNotice, Notice, TIERS, TIER_LABELS, useLoad } from "../components/common";

/** The estimate workspace in the prototype's build shape: the build bar, the
 * catalogue with its facet rail, the Estimate lines panel with its two ways of
 * adding scope of your own — a custom line for this estimate, or a proposal to
 * the shared library — and the scope summary along the bottom. */
export default function Workspace({ me }: { me: Me }) {
  const { estimateId } = useParams();
  const [search, setSearch] = useSearchParams();
  const nav = useNavigate();
  const [error, setError] = useState<any>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [customOpen, setCustomOpen] = useState(false);
  const [libraryOpen, setLibraryOpen] = useState(false);
  const [warnings, setWarnings] = useState<any[] | null>(null);
  const [savedAt, setSavedAt] = useState<Date | null>(null);
  const headerRef = useRef<{
    flush: () => Promise<void>;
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
  const [madeId, setMadeId] = useState<string | null>(null);   // set once materialise() has run

  const [loaded, reloadEstimate] = useLoad<any>(
    () => (isNew && !madeId ? Promise.resolve(null) : api.get(`/api/estimates/${madeId ?? estimateId}`)),
    [estimateId, madeId],
  );
  const estimate = loaded ?? (isNew ? {
    estimate_id: null,
    estimate_name: search.get("name") ?? "",
    client_name: search.get("client") ?? "",
    status: "DRAFT",
    revisions: [],
    unsaved: true,
  } : null);
  const latest = useMemo(
    () => loaded?.revisions?.filter((r: any) => r.status !== "SUPERSEDED").at(-1) ?? loaded?.revisions?.at(-1),
    [loaded],
  );
  const [loadedRevision, reloadRevision] = useLoad<any>(
    () => (latest ? api.get(`/api/revisions/${latest.revision_id}`) : Promise.resolve(null)),
    [latest?.revision_id],
  );
  const revision = loadedRevision ?? (isNew && !madeId ? {
    revision_id: null, revision_no: 1, status: "DRAFT", lines: [], latest_run: null, unsaved: true,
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

  const stage = (id: string, patch: any) =>
    id.startsWith("draft:")
      ? setAdds((prev) => prev.map((d) => (d.line_id === id ? { ...d, ...patch } : d)))
      : setEdits((prev) => ({ ...prev, [id]: { ...(prev[id] ?? {}), ...patch } }));

  const stageAdd = (item: any, qty: number) =>
    setAdds((prev) => [...prev, {
      line_id: `draft:${item.si_id}:${Date.now()}:${prev.length}`,
      draft: true, line_kind: "GSIM", si_id: item.si_id,
      snap_platform: item.platform_name, snap_group: item.group_name,
      snap_template_name: item.template_name, snap_description: item.description,
      snap_assumptions: item.assumptions ?? null, snap_estimating_factor: item.estimating_factor ?? null,
      snap_role: item.role_name,
      snap_level_1_hours: item.level_1_hours, snap_level_2_hours: item.level_2_hours,
      snap_level_3_hours: item.level_3_hours,
      selected_complexity: 2, quantity: qty, deal_assumptions: null,
      adjusted_hours: null, adjustment_reason: null, resolved_hours: null,
      capability_attribution: [], offering_attribution: [],
    }]);

  const stageAddCustom = (form: any) =>
    setAdds((prev) => [...prev, {
      line_id: `draft:custom:${Date.now()}:${prev.length}`,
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
    const header = headerRef.current?.read?.() ?? { name: "", client: "" };
    if (!header.name.trim()) {
      setError(new ApiError(422, {
        code: "ESTIMATE_NEEDS_A_NAME",
        rule: "Give this estimate a name before saving it — it is how you will find it again.",
      }));
      headerRef.current?.focusName?.();
      return null;
    }
    const created = await api.post("/api/estimates", {
      estimate_name: header.name.trim(),
      client_name: header.client.trim() || null,
    });
    setMadeId(created.estimate_id);
    // the address stops saying "new" the moment it stops being true; replace, so
    // Back does not lead to a workspace whose contents have moved
    nav(`/estimates/${created.estimate_id}`, { replace: true });
    return { estimateId: created.estimate_id, revisionId: created.revisions[0].revision_id };
  };

  const saveAll = async () => {
    if (!pending && !(isNew && !madeId)) return true;
    setSaving(true);
    setError(null);
    try {
      const made = await materialise();
      if (!made) return false;
      const revisionId = made.revisionId;
      for (const d of adds) {
        const created = d.custom
          ? await api.post(`/api/revisions/${revisionId}/lines/custom`, {
              ...d.custom, quantity: Number(d.quantity),
              selected_complexity: d.selected_complexity,
              description: d.custom.description || null,
              assumptions: d.custom.assumptions || null,
              estimating_factor: d.custom.estimating_factor || null,
            })
          : await api.post(`/api/revisions/${revisionId}/lines`, {
              si_id: d.si_id, quantity: Number(d.quantity),
              selected_complexity: d.selected_complexity,
              deal_assumptions: d.deal_assumptions ?? null,
            });
        // a draft can be opened and worked on before it is ever saved: the
        // adjustment made there is part of the line, not something to be typed
        // again after Save. The create endpoints take the line, so the
        // adjustment follows immediately on the line they returned.
        const after: any = {};
        if (d.adjusted_hours !== null && d.adjusted_hours !== undefined) {
          after.adjusted_hours = Number(d.adjusted_hours);
          after.adjustment_reason = d.adjustment_reason;
        }
        if (d.custom && (d.deal_assumptions ?? null) !== (d.custom.assumptions || null)) {
          after.deal_assumptions = d.deal_assumptions ?? null;
        }
        if (Object.keys(after).length) await api.patch(`/api/lines/${created.line_id}`, after);
      }
      for (const [id, patch] of Object.entries(edits)) {
        await api.patch(`/api/lines/${id}`, patch);
      }
      for (const id of removes) await api.del(`/api/lines/${id}`);
      await headerRef.current?.flush();
      discard();
      setSavedAt(new Date());
      reloadRevision();
      reloadEstimate();
      return revisionId;
    } catch (e) {
      setError(e);
      return false;
    } finally {
      setSaving(false);
    }
  };

  const act = async (fn: () => Promise<any>, message?: string) => {
    setError(null);
    try {
      const out = await fn();
      if (message) setNotice(message);
      reloadRevision();
      reloadEstimate();
      return out;
    } catch (e) {
      setError(e);
      return null;
    }
  };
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
            reloadRevision();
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
            window.open(job.download_url, "_blank");
          }, "Exported to Excel — the download opens in a new tab and the link is recorded in Audit.")}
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
                  onRemove={() => stageRemove(line.line_id)}
                />
              ))}
            </div>
          </div>
        </div>
      </div>

      <div className="scopebar">
        <span className="k">SCOPE TOTAL</span>
        <span className={`v ${stale ? "stale" : ""}`}>
          {run ? run.scope_hours : "—"}
          <i> hrs</i>
        </span>
        <span className="divider" />
        <div className="roles">
          {/* a total belongs to the run that produced it: once a line changes,
              the run describes lines that no longer exist, and saying so is the
              difference between an out-of-date figure and a wrong one */}
          {stale
            ? <span className="warn" data-testid="stale-total">
                Lines changed since this total was calculated — proceed to the full estimate to recalculate.
              </span>
            : run
              ? Object.entries(run.hours_by_role ?? {}).map(([role, hours]) => (
                  <span key={role}>
                    {role}: <b>{hours as number}</b>
                  </span>
                ))
              : <span className="quiet">Calculate to resolve hours from the frozen snapshots</span>}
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
            if (!saved) return;
            const revisionId = saved === true ? revision.revision_id : saved;
            const id = madeId ?? estimateId;
            await act(async () => {
              if (editable) await api.put(`/api/revisions/${revisionId}/settings`, form);
              await api.post(`/api/revisions/${revisionId}/calculate`);
              nav(`/estimates/${id}/results/${revisionId}`);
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
            return saved === true ? revision.revision_id : saved;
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
    if (!estimate.estimate_id || !editable || !changes || !name.trim()) return;
    await act(() => api.patch(`/api/estimates/${estimate.estimate_id}`, {
      estimate_name: name.trim(), client_name: client,
    }));
    onSaved?.();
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

/** One line, in the prototype's collapsed-row shape: the name and its hours,
 * opening to the complexity tier, the quantity, the deal assumptions and the
 * adjustment with its mandatory reason. */
function CartLine({ line, editable, act, me, onStage, onRemove }:
                  { line: any; editable: boolean; act: any; me: Me;
                    onStage: (patch: any) => void; onRemove: () => void }) {
  const [open, setOpen] = useState(false);
  const [override, setOverride] = useState<string>(line.adjusted_hours ?? "");
  const [reason, setReason] = useState<string>(line.adjustment_reason ?? "");
  const [assumptions, setAssumptions] = useState<string>(line.deal_assumptions ?? "");
  const [promoted, setPromoted] = useState(false);
  const tierHours = [null, line.snap_level_1_hours, line.snap_level_2_hours, line.snap_level_3_hours][
    line.selected_complexity
  ];
  /* Before any calculation the line shows its own arithmetic — base × units —
     so the reader sees what the quantity counts. Once a run has written
     resolved_hours, the line shows current_hours: itself as it stands now,
     resolved by the database's own rule, which goes on being right when a
     tier, quantity or override changes after the run. The run's total is the
     thing that then needs recalculating, not the line. */
  const hours = line.resolved_hours != null ? (line.current_hours ?? line.resolved_hours) : null;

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
          </span>
        </span>
        <span className={`hrs ${line.adjusted_hours != null ? "adjusted" : ""}`} data-testid={`resolved-${line.line_no}`}>
          {hours != null ? `${hours} h` : `${tierHours ?? "—"} × ${line.quantity}`}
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
          {line.line_kind !== "CUSTOM" && (
            <>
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
            </>
          )}

          {/* the prototype's own label: a per-unit quantity says what one unit
              is, so adjusting it is never a guess about what is being counted */}
          <div className="eyebrow quiet" data-testid={`qty-label-${line.line_no}`}>
            QUANTITY{line.snap_estimating_factor && line.snap_estimating_factor !== "Fixed Estimate"
              ? ` · ${String(line.snap_estimating_factor).toUpperCase()}` : ""}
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
                integrations. The column is numeric(10,2) and always has been;
                only this input insisted on integers. */}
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
            <span className="arith">
              {tierHours ?? "—"} × {line.quantity} = <b>{hours ?? Number(tierHours ?? 0) * Number(line.quantity)} h</b>
            </span>
          </div>

          <div className="eyebrow quiet">ASSUMPTIONS · DEAL-SPECIFIC</div>
          <textarea
            rows={2}
            disabled={!editable}
            value={assumptions}
            onChange={(e) => setAssumptions(e.target.value)}
            onBlur={() => assumptions !== (line.deal_assumptions ?? "") && onStage({ deal_assumptions: assumptions })}
          />
          {line.snap_assumptions && <div className="small muted">Source assumptions kept: {line.snap_assumptions}</div>}

          {/* Adjusting the hours is ordinary work, not an exception: the library
              holds a typical figure and this deal is not always typical. The
              reason is still required — it is what tells the next person why the
              numbers differ, and it is what the override-trend detection reads —
              but it is asked for up front, beside the number, instead of being
              discovered as a rejection after the fact. */}
          <div className={`adjust ${override !== "" ? "on" : ""}`}>
            <div className="eyebrow quiet">ADJUSTED HOURS FOR THIS DEAL</div>
            <p className="small muted">
              Leave blank to use the library hours ({tierHours ?? "—"} h). Enter your own figure when your judgement
              for this deal differs, and say why in a few words.
            </p>
            <div className="inline-fields">
              <input
                type="number"
                min={0}
                step="any"
                inputMode="decimal"
                placeholder={String(tierHours ?? "")}
                disabled={!editable}
                value={override}
                data-testid={`override-${line.line_no}`}
                onChange={(e) => setOverride(e.target.value)}
              />
              {override !== "" && (
                <input
                  className="grow"
                  placeholder="Why these hours? e.g. two legacy systems in scope"
                  disabled={!editable}
                  value={reason}
                  data-testid={`override-reason-${line.line_no}`}
                  onChange={(e) => setReason(e.target.value)}
                />
              )}
              {editable && (
                <button
                  className="primary compact"
                  data-testid={`apply-override-${line.line_no}`}
                  disabled={override !== "" && !reason.trim()}
                  onClick={() =>
                    override === ""
                      ? (onStage({ clear_override: true, adjusted_hours: null, adjustment_reason: null }),
                         setReason(""))
                      : onStage({ adjusted_hours: Number(override), adjustment_reason: reason.trim() })
                  }
                >
                  {override === "" ? "Use library hours" : "Apply"}
                </button>
              )}
            </div>
            {override !== "" && !reason.trim() && (
              <p className="small warn" data-testid={`override-hint-${line.line_no}`}>
                Add a reason to apply this adjustment.
              </p>
            )}
          </div>

          {line.snap_estimating_factor === null && (
            <div className="warn small">Estimating Factor is blank in the source</div>
          )}

          {line.draft && (
            <p className="small muted" data-testid={`draft-note-${line.line_no}`}>
              Not saved yet. Its thirteen fields are snapshotted and its attribution frozen when you press Save.
            </p>
          )}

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
                <b>Offerings</b>:{" "}
                {line.offering_attribution.length
                  ? line.offering_attribution.map((a: any) => a.offering_id).join(", ")
                  : "none at add time"}
              </div>
            </div>
          </details>
          )}

          <div className="line-foot">
            {!line.draft && line.line_kind === "CUSTOM" && line.si_id === null && editable && !promoted && canUseLibrary(me) && (
              <button
                className="linklike"
                data-testid={`promote-${line.line_no}`}
                onClick={() => act(async () => {
                  await api.post(`/api/lines/${line.line_id}/promote`, {});
                  setPromoted(true);
                }, "Candidate created; a GSIM Steward reviews it in Scope Item Administration.")}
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

function SettingsModal({ revision, onClose, editable, onProceed }: any) {
  const [form, setForm] = useState<any>({
    overall_complexity: revision.overall_complexity,
    overall_size: revision.overall_size,
    risk_level: revision.risk_level,
    new_logo: revision.new_logo,
    delivery_location: revision.delivery_location,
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
        <div className="modal-foot">
          <button className="primary" data-testid="settings-proceed" onClick={() => onProceed(form)}>
            Calculate full estimate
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
    factor_mode: "fixed", unit_label: "", hours: 0, quantity: 1, role: "Consultant",
  });
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const perUnit = form.factor_mode === "per_unit";
  const total = (Number(form.hours) || 0) * (Number(form.quantity) || 1);
  const ready = form.template_name.trim() && form.platform && Number(form.hours) > 0
    && (!perUnit || form.unit_label.trim());

  const submit = () => {
    const hours = Number(form.hours) || 0;
    onAdd({
      template_name: form.template_name, platform: form.platform, group: form.group,
      description: form.description, assumptions: form.assumptions,
      // the factor the line carries: the unit's name, or the fixed marker —
      // exactly what the source workbook itself does
      estimating_factor: perUnit ? form.unit_label.trim() : "Fixed Estimate",
      role: form.role, quantity: form.quantity,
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
                 value={form.quantity} onChange={(e) => set("quantity", Number(e.target.value))} />
        </div>
        <div>
          <div className="eyebrow quiet">{perUnit ? "HOURS PER UNIT" : "HOURS"}</div>
          <div className="hours-with-total">
            <input type="number" min={0} step="any" inputMode="decimal" data-testid="cf-hours"
                   value={form.hours} onChange={(e) => set("hours", Number(e.target.value))} />
            <span className="arith" data-testid="cf-total">= {Number.isFinite(total) ? total : 0} h</span>
          </div>
        </div>
      </div>

      <div className="form-foot">
        <button className="primary compact" data-testid="cf-add" disabled={!ready} onClick={submit}>
          Add to estimate
        </button>
        <button className="linklike" onClick={onClose}>Cancel</button>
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
