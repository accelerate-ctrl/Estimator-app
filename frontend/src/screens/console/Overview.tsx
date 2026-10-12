import { Link } from "react-router-dom";
import { api } from "../../api";
import { ADMIN_AREAS, Breadcrumbs, SECTIONS, areasFor, type Me } from "../../App";
import { useLoad } from "../../components/common";
import { Feedback, PageHeader, StatTile, StatusPill, ago, when } from "../../console/components";

/** The console's front page: the counts, the jobs, what needs attention, and
 * every screen — the same list the sidebar reads, so a screen can never be
 * reachable without being listed here. */
export default function Overview({ me }: { me: Me }) {
  const [data, , error] = useLoad<any>(() => api.get("/api/admin/overview"), [me.user_id]);
  const c = data?.counts;
  const mine = areasFor(me);
  return (
    <div className="overview">
      <Breadcrumbs trail={[{ label: "Admin Console" }]} />
      <PageHeader eyebrow="ADMIN CONSOLE" title="Overview"
                  lede={<>The master, the queue, the people and the jobs, as the database counts them. Signed in as <b>{me.email}</b>.</>} />
      <Feedback error={error} notice={null} />

      {data?.attention?.length > 0 && (
        <div className="attention" data-testid="ov-attention">
          <div className="eyebrow quiet">NEEDS ATTENTION</div>
          <ul>
            {data.attention.map((a: any, i: number) => (
              <li key={i}><Link to={a.to}>{a.what}</Link></li>
            ))}
          </ul>
        </div>
      )}

      <div className="eyebrow quiet section">THE MASTER</div>
      <div className="tiles">
        <StatTile label="Scope Items published" value={c?.items_published ?? "…"} sub={c ? `${c.items_retired} retired` : ""} to="/admin/scope-items" testid="ov-tile-items" />
        <StatTile label="Groups confirmed" value={c ? `${c.groups_confirmed} / ${c.groups_total}` : "…"} sub="by a person, this release" to="/admin/capability" testid="ov-tile-groups" tone={c && c.groups_confirmed < c.groups_total ? "gold" : undefined} />
        <StatTile label="Candidates awaiting review" value={c?.candidates_awaiting_review ?? "…"} sub={c ? `${c.candidates_approved} approved · ${c.candidates_published} published` : ""} to="/admin/candidates" testid="ov-tile-candidates" tone={c?.candidates_awaiting_review ? "gold" : undefined} />
        <StatTile label="Scouted candidates awaiting review" value={c?.scouted_candidates_awaiting_review ?? "…"}
                  sub={c ? `${c.scout_clusters_watching} cluster(s) forming · ${c.scout_clusters_matching_existing} match an existing item` : ""}
                  to="/admin/candidates?scouted=true" testid="ov-tile-scouted" tone={c?.scouted_candidates_awaiting_review ? "gold" : undefined} />
        {/* the breakdown names every part of the figure above it: it used to stop at the
            three bridge kinds, so the number and its own sub-line disagreed whenever a
            classification or an offering exception was waiting */}
        <StatTile label="Linkage rows awaiting a decision" value={c ? c.platform_links_pending + c.group_links_pending + c.item_links_pending + c.classifications_pending + c.offering_exceptions_pending : "…"}
                  sub={c ? `${c.platform_links_pending} platform · ${c.group_links_pending} group · ${c.item_links_pending} item · ${c.classifications_pending} classification`
                           + (c.offering_exceptions_pending ? ` · ${c.offering_exceptions_pending} offering exception` : "") : ""}
                  to="/admin/capability" testid="ov-tile-pending" tone={c && (c.platform_links_pending + c.group_links_pending) ? "gold" : undefined} />
        {/* the Data Quality tiles open their view: the address names it (DataQuality reads ?view=) */}
        <StatTile label="Items without a capability" value={c?.items_without_capability ?? "…"} to="/admin/data-quality?view=v_items_without_capability" testid="ov-tile-nocap" />
        <StatTile label="Offering decisions awaiting approval" value={c?.offering_links_pending ?? "…"}
                  sub={c ? `${c.offering_links_approved} approved · ${c.offering_links_unconfirmed} automatic, unconfirmed` : ""}
                  to="/admin/offering" testid="ov-tile-offering" tone={c?.offering_links_pending || c?.offering_links_unconfirmed ? "gold" : undefined} />
        <StatTile label="Offering rulings pending" value={c?.offering_rulings_pending ?? "…"}
                  sub={c ? `${c.offering_rows_pending_ruling} rows · ${c.offering_links_delivery_service} delivery services · ${c.offering_targets_not_estimable} targets not estimable · ${c.offering_delivery_service_disagreements} two-list disagreements` : ""}
                  to="/admin/offering?panel=rulings" testid="ov-tile-rulings" tone={c?.offering_rulings_pending ? "gold" : undefined} />
        <StatTile label="Gap register" value={c?.offering_gap_items ?? "…"}
                  sub={c ? `${c.offering_gap_estimate_lines} estimate line(s) resolve to a gap · ${c.offering_catalogue_to_align} catalogue bridge(s) to align · ${c.offering_catalogue_offerings_uncontracted} catalogue offering(s) not in the contract` : ""}
                  to="/admin/offering?panel=gaps" testid="ov-tile-gaps" tone={c?.offering_gap_estimate_lines ? "gold" : undefined} />
        <StatTile label="Offering proposals waiting" value={c ? c.offering_reference_changes_pending + c.offering_companion_proposals_pending : "…"}
                  sub={c ? `${c.offering_reference_changes_pending} from a later reference · ${c.offering_companion_proposals_pending} companion link(s)` : ""}
                  to="/admin/offering?panel=reference-changes" testid="ov-tile-offering-proposals" tone={c && (c.offering_reference_changes_pending || c.offering_companion_proposals_pending) ? "gold" : undefined} />
        <StatTile label="Items without an offering decision" value={c?.items_without_offering_link ?? "…"} to="/admin/data-quality?view=v_dq_items_without_decision" testid="ov-tile-nooff"
                  sub={c ? `${c.offering_integrity_violations} integrity violation(s) — the gate every save checks` : ""} tone={c?.offering_integrity_violations ? "gold" : undefined} />
        <StatTile label="Blank estimating factors" value={c?.blank_estimating_factors ?? "…"} sub="stay blank until the business knows" to="/admin/data-quality?view=v_blank_estimating_factor" testid="ov-tile-blank" />
        <StatTile label="Open pattern changes" value={c?.pattern_changes_open ?? "…"} to="/admin/patterns" testid="ov-tile-patterns" />
      </div>

      <div className="eyebrow quiet section">PEOPLE AND ESTIMATES</div>
      <div className="tiles">
        <StatTile label="Active accounts" value={c?.users_active ?? "…"} sub={c ? `${c.users_inactive} deactivated` : ""} to="/admin/access" testid="ov-tile-users" />
        {/* everyone's estimates are the workspace owner's to read (PLAN.md §28):
            a tile that led an Administrator to a screen they cannot open would
            be the dead link v1.17.3 removed */}
        {me.is_owner && (
          <StatTile label="Estimates" value={c?.estimates_active ?? "…"} sub={c ? `${c.estimates_archived} archived` : ""} to="/admin/estimates" testid="ov-tile-estimates" />
        )}
        <StatTile label="Imports staged" value={c?.imports_staged ?? "…"} sub="uploaded and not yet committed" to="/admin/scope-items/import" testid="ov-tile-imports" tone={c?.imports_staged ? "gold" : undefined} />
        <StatTile label="Database access requests" value={c?.db_access_requests_open ?? "…"} sub="open" to="/admin/database/access" testid="ov-tile-dbaccess" tone={c?.db_access_requests_open ? "gold" : undefined} />
      </div>

      <div className="eyebrow quiet section">JOBS</div>
      <div className="jobcards">
        {(data?.jobs ?? []).map((j: any) => (
          <Link to="/admin/jobs" className={`jobcard ${j.status === "FAILED" || j.status === "STALE_RUNNING" ? "bad" : ""}`} key={j.job_name} data-testid={`ov-job-${j.job_name}`}>
            <div className="t">{j.job_name} <StatusPill value={j.status} /></div>
            <div className="s">{j.schedule}</div>
            <div className="s">
              {j.last_run
                ? <>last {ago(j.last_run.started_at)} · {when(j.last_run.started_at)}{j.last_run.seconds != null ? ` · ${Math.round(j.last_run.seconds)} s` : ""}</>
                : "never run here"}
            </div>
            {j.last_run?.error && <div className="s bad">{j.last_run.error}</div>}
          </Link>
        ))}
      </div>

      <div className="eyebrow quiet section">SCREENS</div>
      {SECTIONS.map((section) => {
        const areas = mine.filter((a) => a.section === section);
        if (!areas.length) return null;
        return (
          <div key={section} className="screen-section">
            <div className="side-title">{section}</div>
            <div className="admin-grid">
              {areas.map((a) => (
                <Link key={a.to} className="admin-card" to={a.to} data-testid={`admin-card-${a.to}`}>
                  <div className="t"><span className="ic">{a.icon}</span> {a.label}</div>
                  <div className="b">{a.blurb}</div>
                </Link>
              ))}
            </div>
          </div>
        );
      })}
      {ADMIN_AREAS.length > mine.length && (
        <p className="small muted">Some screens are not open to your account.</p>
      )}
      <div className="foot">
        IDENTITY IS YOUR ZENNIFY GOOGLE ACCOUNT, SIGNED IN BY THIS APPLICATION · IT HOLDS NO PASSWORDS ·
        EVERY GOVERNED ACTION IS RECORDED AGAINST THE ACCOUNT THAT TOOK IT, WITH THE CHANNEL IT CAME THROUGH
      </div>
    </div>
  );
}
