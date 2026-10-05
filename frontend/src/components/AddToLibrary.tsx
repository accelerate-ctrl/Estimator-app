import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { TIER_LABELS, useLoad } from "./common";

/** "+ Add to library" — the prototype's form, control for control.
 *
 * It creates a candidate, never a GSIM row: publication remains the GSIM
 * Steward's decision. Two things make it more than a form: the DESIGNATION
 * decides whether the item binds to capabilities at all, and the CAPABILITY
 * BINDING picker offers only what is legal for this Platform and Group — an
 * item is never linked wider than its Group, so where the Group already has an
 * approved bridge that bridge is the legal set. The offering is previewed from
 * the routing rule and the linker as the fields are typed, and decided at
 * publication (PLAN.md §31.2.8 d); there is nothing to tag by hand.
 */
// Roles come from /api/reference/vocabulary — the database's list, not one
// typed here. A hardcoded list is how this form came to offer a role the
// database does not have and to miss one it does (QA 2026-08-28, F3).

export default function AddToLibrary({ revisionId, ensureRevision, onClose, act }: any) {
  const [platforms] = useLoad<any>(() => api.get("/api/scope-items/platforms"), []);
  const [vocab] = useLoad<any>(() => api.get("/api/reference/vocabulary"), []);
  const [form, setForm] = useState<any>({
    platform_name: "", group_name: "", template_name: "", description: "", assumptions: "",
    estimating_factor: "Fixed Estimate", unit_label: "", role_name: "Consultant",
    level_1_hours: "", level_2_hours: "", level_3_hours: "",
    scoping_guidance: "", scoping_questions: "",
  });
  const [designation, setDesignation] = useState<"PLATFORM_BUILD" | "SERVICE_ACTIVITY">("PLATFORM_BUILD");
  const [subs, setSubs] = useState<string[]>([]);
  const [query, setQuery] = useState("");
  // Ticked by default only where there is already an estimate to add to. On an
  // unsaved workspace the Administrator came here to propose to the library, so
  // creating an estimate is opt-in, not a side effect of proposing.
  const [alsoCart, setAlsoCart] = useState(!!revisionId);
  const [derived, setDerived] = useState<any[]>([]);
  const set = (k: string, v: any) => setForm({ ...form, [k]: v });
  const groups = platforms?.platforms.find((p: any) => p.platform_name === form.platform_name)?.groups ?? [];

  // The legal set is decided by the Platform and the Group, so it is refetched
  // when either settles — after typing stops, not on every keystroke: the Group
  // is a free-text field and a request per character is a request per character.
  const [settled, setSettled] = useState({ platform: "", group: "" });
  useEffect(() => {
    const t = setTimeout(() => setSettled({ platform: form.platform_name, group: form.group_name }), 250);
    return () => clearTimeout(t);
  }, [form.platform_name, form.group_name]);
  const [legal] = useLoad<any>(
    () => (settled.platform
      ? api.get(`/api/capabilities/legal-set?platform=${encodeURIComponent(settled.platform)}` +
                `&group=${encodeURIComponent(settled.group)}`)
      : Promise.resolve(null)),
    [settled.platform, settled.group],
  );
  const candidates: any[] = legal?.sub_capabilities ?? [];
  const byId = useMemo(() => Object.fromEntries(candidates.map((c: any) => [c.sub_cap_id, c])), [candidates]);
  const defaults = candidates.filter((c: any) => c.in_group_default).map((c: any) => c.sub_cap_id);

  // a Platform with no bridged L3 at all cannot carry a capability binding:
  // its items are service activity, and the form says so instead of offering an
  // empty picker
  const servicePlatform = !!legal && candidates.length === 0;
  const service = designation === "SERVICE_ACTIVITY" || servicePlatform;

  // The offering is previewed, not tagged (PLAN.md §31.2.8 d): the routing
  // rule's offering and the linker's status and capability for these four
  // fields, asked once typing has settled. Nothing is recorded until the item
  // is published, and the offering always comes from the rule.
  useEffect(() => {
    if (!settled.platform || !settled.group || !form.template_name.trim()) { setDerived([]); return; }
    let live = true;
    const t = setTimeout(() => {
      api.post("/api/offerings/preview-link", {
        platform: settled.platform, group: settled.group, template_name: form.template_name.trim(),
        description: form.description.trim() || null,
      })
        .then((r: any) => live && setDerived([r]))
        .catch(() => live && setDerived([]));
    }, 400);
    return () => { live = false; clearTimeout(t); };
  }, [settled.platform, settled.group, form.template_name, form.description]);

  // when the Platform or the Group changes the legal set changes under the
  // choices, so they go: a Group with a bridge narrows the set to that bridge
  useEffect(() => { setSubs([]); }, [form.platform_name, settled.group]);

  const h1 = Number(form.level_1_hours), h2 = Number(form.level_2_hours), h3 = Number(form.level_3_hours);
  const hoursGiven = form.level_1_hours !== "" && form.level_2_hours !== "" && form.level_3_hours !== "";
  const hoursRise = hoursGiven && h1 <= h2 && h2 <= h3;
  const perUnit = form.estimating_factor === "Per unit";
  const bindingOk = service || (subs.length >= 1 && subs.length <= 6);
  const ok = form.platform_name && form.group_name.trim() && form.template_name.trim() && form.description.trim()
    && hoursRise && (!perUnit || form.unit_label.trim()) && bindingOk;

  const requirement = hoursGiven && !hoursRise
    ? "Complexity hours must rise: Low ≤ Medium ≤ High."
    : "Required: platform, group, name, description, three rising complexity hours" +
      (perUnit ? ", unit label" : "") + (service ? "." : ", and 1–6 capability bindings.");

  const submit = () =>
    act(async () => {
      // The estimate comes first when a line is wanted: a proposal that had
      // already been written could not be taken back if creating the estimate
      // then failed for want of a name.
      let rid = revisionId;
      if (alsoCart && !rid && ensureRevision) rid = await ensureRevision();
      await api.post("/api/candidates", {
        platform_name: form.platform_name, group_name: form.group_name.trim(),
        template_name: form.template_name.trim(), description: form.description.trim(),
        assumptions: form.assumptions.trim() || null,
        estimating_factor: perUnit ? (form.unit_label.trim() || "Per unit") : (form.estimating_factor || null),
        role_name: form.role_name,
        level_1_hours: h1, level_2_hours: h2, level_3_hours: h3,
        scoping_guidance: form.scoping_guidance.trim() || null,
        scoping_questions: form.scoping_questions.trim() || null,
        designation: service ? "SERVICE_ACTIVITY" : "PLATFORM_BUILD",
        sub_cap_ids: service ? [] : subs,
      });
      if (alsoCart && rid) {
        await api.post(`/api/revisions/${rid}/lines/custom`, {
          template_name: form.template_name.trim(), platform: form.platform_name, group: form.group_name.trim(),
          description: form.description.trim(), assumptions: form.assumptions.trim() || null,
          estimating_factor: perUnit ? (form.unit_label.trim() || "Per unit") : (form.estimating_factor || null),
          role: form.role_name, level_1_hours: h1, level_2_hours: h2, level_3_hours: h3, quantity: 1,
        });
      }
      return true;
    }, "Proposed for the library. An Administrator reviews it under Candidates; nothing is added to the master until it is published.").then((ok: any) => ok && onClose());

  const visible = candidates.filter((c: any) =>
    !subs.includes(c.sub_cap_id) &&
    (!query.trim() || `${c.sub_cap_id} ${c.sub_cap_name}`.toLowerCase().includes(query.trim().toLowerCase())),
  ).slice(0, 30);

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal wide" onClick={(e) => e.stopPropagation()} data-testid="add-to-library">
        <h2>Add a reusable item to the Global Scope Item library</h2>
        <p className="small muted">
          Fill every required field so the item is estimatable by anyone — and mapped like every other library item.
          Offerings are computed from the capability bindings; there is nothing to tag by hand. This is a proposal:
          an Administrator publishes it, and on publication it takes the next identifier for its Platform.
        </p>

        <div className="eyebrow quiet">SCOPE ITEM NAME *</div>
        <input data-testid="gf-name" value={form.template_name} onChange={(e) => set("template_name", e.target.value)} />

        <div className="two">
          <div>
            <div className="eyebrow quiet">PLATFORM * · FIXES THE LEGAL L3 SET</div>
            <select data-testid="gf-platform" value={form.platform_name}
                    onChange={(e) => set("platform_name", e.target.value)}>
              <option value="">choose…</option>
              {platforms?.platforms.map((p: any) => <option key={p.platform_name}>{p.platform_name}</option>)}
            </select>
          </div>
          <div>
            <div className="eyebrow quiet">SCOPE ITEM GROUP * · THE L4 UNIT</div>
            <input list="known-groups" data-testid="gf-group" value={form.group_name}
                   placeholder="e.g. Case Management" onChange={(e) => set("group_name", e.target.value)} />
            <datalist id="known-groups">
              {groups.map((g: any) => <option key={g.group_name} value={g.group_name} />)}
            </datalist>
          </div>
        </div>

        <div className="eyebrow quiet">DESCRIPTION *</div>
        <textarea rows={2} data-testid="gf-description" value={form.description}
                  onChange={(e) => set("description", e.target.value)} />
        <div className="eyebrow quiet">ASSUMPTIONS</div>
        <textarea rows={2} placeholder="Use <X> where the quantity should appear" value={form.assumptions}
                  onChange={(e) => set("assumptions", e.target.value)} />

        <div className="two">
          <div>
            <div className="eyebrow quiet">ESTIMATING FACTOR *</div>
            <select data-testid="gf-factor" value={form.estimating_factor}
                    onChange={(e) => set("estimating_factor", e.target.value)}>
              <option>Fixed Estimate</option><option>Per unit</option>
            </select>
          </div>
          {perUnit && (
            <div>
              <div className="eyebrow quiet">UNIT LABEL *</div>
              <input data-testid="gf-unit" placeholder="e.g. Record Types, # of Dashboards" list="gf-known-units"
                     value={form.unit_label} onChange={(e) => set("unit_label", e.target.value)} />
              <datalist id="gf-known-units">
                {(vocab?.units ?? []).map((u: string) => <option key={u} value={u} />)}
              </datalist>
            </div>
          )}
          <div>
            <div className="eyebrow quiet">ROLE *</div>
            <select value={form.role_name} onChange={(e) => set("role_name", e.target.value)} data-testid="gf-role">
              {(vocab?.roles ?? ["Consultant"]).map((r: string) => <option key={r}>{r}</option>)}
            </select>
          </div>
        </div>

        {/* complexity tiers — the L3 named above this is the catalogue's
            platform level, and the two must not read as the same thing */}
        <div className="eyebrow quiet">HOURS BY COMPLEXITY TIER *{perUnit ? " (PER UNIT)" : ""}</div>
        <div className="three">
          <input type="number" min={0} step="any" placeholder={TIER_LABELS[1]} aria-label={`${TIER_LABELS[1]} complexity hours`}
                 data-testid="gf-h1" value={form.level_1_hours} onChange={(e) => set("level_1_hours", e.target.value)} />
          <input type="number" min={0} step="any" placeholder={TIER_LABELS[2]} aria-label={`${TIER_LABELS[2]} complexity hours`}
                 data-testid="gf-h2" value={form.level_2_hours} onChange={(e) => set("level_2_hours", e.target.value)} />
          <input type="number" min={0} step="any" placeholder={TIER_LABELS[3]} aria-label={`${TIER_LABELS[3]} complexity hours`}
                 data-testid="gf-h3" value={form.level_3_hours} onChange={(e) => set("level_3_hours", e.target.value)} />
        </div>

        <div className="two">
          <div>
            <div className="eyebrow quiet">SCOPING GUIDANCE</div>
            <textarea rows={2} data-testid="gf-guidance" value={form.scoping_guidance}
                      onChange={(e) => set("scoping_guidance", e.target.value)} />
          </div>
          <div>
            <div className="eyebrow quiet">SCOPING QUESTIONS</div>
            <textarea rows={2} data-testid="gf-questions" value={form.scoping_questions}
                      onChange={(e) => set("scoping_questions", e.target.value)} />
          </div>
        </div>

        <div className="eyebrow quiet">DESIGNATION * · EXACTLY ONE PATH</div>
        <div className="designation">
          <button className={!service ? "active" : ""} disabled={servicePlatform} data-testid="gf-build"
                  onClick={() => setDesignation("PLATFORM_BUILD")}>
            Platform build · maps to capabilities
          </button>
          <button className={service ? "active" : ""} data-testid="gf-service"
                  onClick={() => { setDesignation("SERVICE_ACTIVITY"); setSubs([]); }}>
            Service activity · no binding
          </button>
        </div>
        {service && (
          <p className="service-note small" data-testid="gf-service-note">
            {servicePlatform && form.platform_name
              ? `${form.platform_name} has no bridged catalogue platform, so items here are always service activities. `
              : ""}
            A service activity is sold as delivery work: it carries no capability binding and no offering, and never
            appears under the Capability or Offering filters.
          </p>
        )}

        {!service && (
          <div className="binding">
            <div className="binding-head">
              <div className="eyebrow quiet" data-testid="gf-bind-label">
                CAPABILITY BINDING * · {subs.length} OF 1–6 CHOSEN · LEGAL SET{" "}
                {legal?.source === "GROUP_BRIDGE" ? `FIXED BY THE ${legal.group_name?.toUpperCase()} GROUP BRIDGE`
                                                  : `FIXED BY ${form.platform_name?.toUpperCase() || "PLATFORM"}`}
              </div>
              {defaults.length > 0 && (
                <button className="dashed tiny" data-testid="gf-defaults"
                        onClick={() => setSubs(defaults.slice(0, 6))}>
                  Use group defaults
                </button>
              )}
            </div>

            {subs.length > 0 && (
              <div className="chosen">
                {subs.map((id) => (
                  <div className="chosen-row" key={id} data-testid={`gf-chosen-${id}`}>
                    <div className="grow">
                      <div><span className="siid">{id}</span> {byId[id]?.sub_cap_name}</div>
                      <div className="small muted">
                        {byId[id]?.l1_name} · justified by {byId[id]?.l3_id} · evidence: {byId[id]?.witness_feature}
                      </div>
                    </div>
                    <button className="linklike" aria-label={`Remove ${id}`}
                            onClick={() => setSubs(subs.filter((x) => x !== id))}>×</button>
                  </div>
                ))}
              </div>
            )}

            <input placeholder="Search sub-capabilities legal for this platform…" data-testid="gf-subsearch"
                   value={query} onChange={(e) => setQuery(e.target.value)} />
            <div className="candlist">
              {visible.map((c: any) => (
                <button key={c.sub_cap_id} className="cand" data-testid={`gf-pick-${c.sub_cap_id}`}
                        onClick={() => subs.length < 6 && setSubs([...subs, c.sub_cap_id])}>
                  <div className="grow">
                    <div><span className="siid">{c.sub_cap_id}</span> {c.sub_cap_name}</div>
                    <div className="small muted ellipsis">
                      {c.l1_name} · witness: {c.witness_feature}
                    </div>
                  </div>
                  <span className="plus">+</span>
                </button>
              ))}
              {legal && visible.length === 0 && (
                <div className="small muted pad">No legal sub-capability matches that search for this platform.</div>
              )}
              {!legal && <div className="small muted pad">Choose a Platform to see its legal set.</div>}
            </div>
            {subs.length >= 6 && <p className="small muted">Six capability bindings is the ceiling — remove one first.</p>}

          </div>
        )}

        <div className="eyebrow quiet">OFFERING · PREVIEWED FROM THE ROUTING RULE, NOT TAGGED</div>
        <div className="derived" data-testid="gf-derived">
          {derived.map((o: any) => (
            <span key="preview" className="small">
              {o.routed_offering_id
                ? <>Would route to <b>{o.routed_offering_name}</b> via rule {o.rule_id}
                    {o.status === "PRODUCTISED" && o.capability_name && <> · suggested capability <b>{o.capability_name}</b></>}
                    {o.status === "ENABLING" && <> · the linker reads this as <b>enabling</b> (set-up work)</>}
                    {o.status === "GAP" && <> · the linker reads this as <b>not productised</b> ({o.gap_candidate_offering})</>}
                    {o.status && <> · confidence {o.confidence} → {o.action === "AUTO_LINK" ? "would be linked automatically" : o.action === "AUTO_OFFERING_CONFIRM_CAPABILITY" ? "offering automatic, capability to confirm" : "would wait for a reviewer"}</>}
                    {!o.status && <> · no linked precedent yet for this Platform — a reviewer decides</>}
                  </>
                : <>No routing rule decides an offering for this Platform — a reviewer decides at publication.</>}
              <span className="muted"> Recorded only when the item is published.</span>
            </span>
          ))}
          {derived.length === 0 && (
            <span className="small muted">Name the platform, group and scope item and the offering it would route to appears here.</span>
          )}
        </div>

        {(revisionId || ensureRevision) && (
          <label className="check">
            <input type="checkbox" checked={alsoCart} onChange={(e) => setAlsoCart(e.target.checked)} />
            Also add it to this estimate
          </label>
        )}
        <div className="modal-foot">
          <button className="primary" disabled={!ok} data-testid="gf-submit" onClick={submit}>
            Add to Global Scope Item library
          </button>
          <button className="secondary" onClick={onClose}>Cancel</button>
        </div>
        {!ok && <p className="small muted" data-testid="gf-required">{requirement}</p>}
      </div>
    </div>
  );
}
