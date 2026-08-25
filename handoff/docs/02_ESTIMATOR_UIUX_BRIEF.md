# Estimator UI/UX Brief

## 1. Purpose

This brief defines the user interface and experience of the Zennify Estimator, version 1. It uses the existing prototype as the mock-up for information architecture, screen layout and visual tokens, and improves it where the prototype hid decisions, mixed source data with generated data, or lacked the governance the product now requires. Every screen described here reads from and writes to the objects named in the Estimator Backend Schema (document 1) and follows the flows in document 6.

## 2. Experience principles

1. The catalogue is the product. Finding the right scope must be faster and more trustworthy than a spreadsheet.
2. Source is sacred. The 13 GSIM fields are always shown verbatim and visually separated from anything derived or reviewed.
3. Every link explains itself. A capability or offering shown on an item always carries its justification (the L3 platform), its evidence (the L4 features), its status and its release.
4. Absence is a state, not a gap. An item with no capability link or no offering says so, with the reviewed classification.
5. Nothing changes silently. Saved estimates, superseded revisions and stale bridges are visibly labelled.
6. Version 2 is visible but honest. Timeline, staffing and financial panels exist, are disabled, and say why.

## 3. What is kept from the prototype and what is improved

| Prototype element | Kept | Improved |
|---|---|---|
| Three-screen structure: home, build, results | Yes | Adds review and administration screens reachable from the same shell |
| Four catalogue rails: Platform, Capability, Offering, Sales Play | Yes | Rail counts are distinct identifiers and agree across rails; Sales Play is labelled reserved |
| Scope Item cards with quantity and add | Yes | Cards separate source fields from linkage and show mapping status and release |
| Trace panel (L1, L2, L4 witness, offerings) | Yes | Adds L3 justification, basis (inherited from Group or the item's own mapping), alignment status, evidence and status badges |
| Cart with tier, quantity, override, reason | Yes | Reason is mandatory in the interface and the database; validation warnings shown inline |
| Settings modal (complexity, size, risk, new logo, location) | Yes | Risk labelled reference only, as in the prototype; release in force displayed |
| Custom line and Add to GSIM form | Yes | Becomes a candidate with review; no random keys; blanks stay blank; Group bridge proposal for new Groups |
| Scope Definition Worksheet import | Yes | Preview with match method per row and explicit override confirmation |
| Excel export | Yes | Export recorded and served by signed link |
| Mocked Google sign-in restricted to zennify.com | Replaced | Real Workspace sign-in through Identity-Aware Proxy |
| Sample rates and financials on the results screen | Removed for version 1 | Panel present, disabled, labelled version 2 |
| Shared custom library with random keys | Removed | Governed publication |

## 4. Information architecture and navigation

The shell has a left navigation with role-based visibility.

| Entry | Roles | Content |
|---|---|---|
| My Estimates | All | List of the user's estimates with latest revision, status and scope hours |
| New Estimate | Estimator and above | Creates an estimate and opens the workspace |
| Scope Catalogue | All | The four rails, search, cards, trace panel |
| Imports | Estimator and above | Worksheet upload and previews |
| GSIM Administration | GSIM Steward, Administrator | Candidates, publication, source snapshots |
| Capability Mapping Review | Capability Mapping Reviewer, Administrator | Platform and Group bridges, item feature link queue |
| Productised Offering Mapping Review | Offering Mapping Reviewer, Administrator | Primaries, exceptions, classifications |
| Data Quality | GSIM Steward and above | The ten data-quality views with owner routing |
| Reference Synchronisation | Administrator | Releases, runs, impact reports |
| Audit | Auditor, Administrator | Audit event log |
| Settings | All | Profile, roles (read-only), preferences |

A persistent header shows the current catalogue release (for example v7.1) and, inside an estimate, the estimate name, revision number and status.

## 5. Screens

### 5.1 Sign-in

A single landing panel with the Zennify mark and one action, Sign in with Google Workspace. Users outside the Estimator group see a clear access-denied page with the contact for access. No email field, no mock chooser.

### 5.2 My Estimates

A table of estimates: name, client, latest revision, status (draft, calculated, submitted, approved), scope hours from the latest run, updated by and when. Actions: open, new revision, archive. A New Estimate button opens the workspace with the estimate name and client fields in the header.

### 5.3 Scope Catalogue

Layout: a left rail column, a centre results grid, and a right trace panel that opens on card selection.

Rail column: a segmented control switches between Platform, Capability, Offering and Sales Play. The Platform rail lists the 10 Platforms with distinct item counts, expanding to Groups. The Capability rail lists L1 capabilities with distinct counts, expanding to L2 sub-capabilities; selecting an L1 selects all its L2s, selecting an L2 narrows. The Offering rail lists the 13 offerings with distinct counts. The Sales Play rail shows a reserved message and no filters. A rail note under the control explains the path in one sentence, replacing the prototype's note about L4 witnesses with: Capability filters through L1 and L2; each item's L3 platform is its justification.

Search: a single field matching template name, description, scoping guidance and scoping questions; results respect the active rail selection.

Results grid: cards showing identifier, template name, Platform and Group, Role, the three tier hours with Low, Moderate and High labels, Estimating Factor (or a blank marker), a quantity field defaulting to one, and an Add button. A linkage strip on the card shows the offerings in display order (or none), the number of sub-capabilities, and a status badge (approved, proposed, stale, no capability link). Counts in the grid header are distinct identifiers.

Trace panel: opens on the right and has three sections. Source shows the 13 fields verbatim under the heading From the GSIM, including Assumptions, Scoping Guidance and Scoping Questions with blank markers where the source is blank. Capability shows L1 to L2 rows, each with the L3 platform labelled Justification, the feature names labelled Evidence, and the basis (inherited from Group, or the item's own mapping), with the release. Offerings shows every offering the item belongs to, in display order (highest overlap first, then code, as in the prototype), with alignment status and the overlapping sub-capabilities, and any exception with its rationale; where no offering exists it shows the classification.

### 5.4 Estimate workspace

Layout: the catalogue on the left two-thirds and the cart on the right third, as in the prototype, with the settings drawer and the actions bar (Validate, Calculate, Save, Import, Export, Submit) along the top.

Cart line: identifier or Custom badge, template name, Platform and Group, Role, tier selector (Low, Moderate, High), quantity, resolved hours, deal assumptions (editable, with a link to view the source assumptions), an override field that reveals a mandatory reason field, the capability trace and offering attribution in a collapsed row, and inline validation warnings (blank Estimating Factor, custom line, override present).

Settings drawer: overall complexity (Low, Medium, High), overall size (Small, Medium, Large), risk level labelled Reference only, new logo (Yes, No), development team location (Onshore, Nearshore, Offshore); the catalogue release and rule version in force are shown read-only.

Custom line form: the 13 GSIM fields with Platform and Group selectors, a Fixed Estimate or unit toggle for the Estimating Factor, three tier hours with monotonic validation, and an Add to GSIM action that opens the candidate form.

### 5.5 Results

Version 1 shows scope hours, hours by role and hours by platform as cards and a table, with the run identifier, rule version and input hash for reproducibility. A second panel titled Timeline, staffing and financials is present, disabled, and labelled Available in version 2, with no sample figures. Export to Excel is enabled once a run exists.

### 5.6 Imports

An upload area, then a preview table: worksheet row, Platform, item, matched identifier or Custom, match method (Platform and name, name only, none), tier, quantity, worksheet hours, master hours, override flag. Overrides require a reason before confirmation. Confirm writes the lines; Reject discards the job.

### 5.7 GSIM Administration

A candidate queue with status filters. The candidate view shows the 13 proposed fields beside the checks (duplicate composite key, possible existing identifier), the originating estimate and line, and, for a new Group, the proposed Group-to-L4 rows with suggestions from sibling groups. Actions: approve, return with comment, reject, publish. Publication shows the new identifier and the inherited linkage or the NO_CAPABILITY_LINK notice.

### 5.8 Capability Mapping Review

Three tabs: Platform bridges, Group bridges, Item feature links. Each is a queue of proposed and stale rows with origin and evidence. The Group view shows the Group, its Platform, the candidate L4 rows with feature name, L3 platform, L2 and L1, the items that witnessed the row, and the structural check result. A row that cannot be approved because the Platform bridge is not approved is shown locked with the reason. Approve and reject require no free text but are audited; a rejection may carry a comment.

### 5.9 Productised Offering Mapping Review

A list of items with their derived offerings and each offering's overlapping sub-capabilities. The owner records include or exclude exceptions with a rationale and classifies items that reach no offering. Effective results are previewed before saving.

### 5.10 Data Quality

Cards for each view with counts, expanding to tables: blank Estimating Factors (13), Platforms and Groups without a bridge, items without capability or offering, pending reviews, stale rows, duplicate L4 triples, failed synchronisation runs. Each row shows its owner and a link to the screen where it is resolved.

### 5.11 Reference Synchronisation

Releases with file names and checksums, runs with status and duration, and the impact report of the latest run (added, removed, renamed entries and alias changes). A Run synchronisation action requires confirmation and shows progress.

### 5.12 Audit

A filterable log of events by actor, action, entity and date.

## 6. States and feedback

Empty states name the next action (for example, no bridges approved yet for this Platform). Loading states keep the rail and header visible. Errors from the database rules are shown as the rule, not as a code: for example, this L4 feature sits on Salesforce Financial Services Cloud, which is not bridged to Data Cloud. Notices confirm saves and publications with the identifier created. Warnings from validation are inline on the line and summarised before calculation.

## 7. Visual design tokens

Taken from the prototype's stylesheet and consistent with the Zennify document palette.

| Token | Value | Use |
|---|---|---|
| Background | #faf9f5 | Page background |
| Dark teal | #1c4a4d | Body text, header, primary buttons |
| Deep teal | #185f60 | Secondary emphasis |
| Brand teal | #139f94 | Headings, table headers, active rail |
| Bright teal | #27bbaf | Links, selected states, approved badges |
| Light teal | #e8f7f6 | Selected card background, alternating rows |
| Pale | #f5faf9 | Card background |
| Line | #d6e4e4 | Borders and dividers |
| Muted blue | #8094c0 | Labels, bullet markers |
| Gold | #fe9732 | Decision and warning accents, proposed badges |
| Deep gold | #c76b12 | Warning text |
| Typography | DM Sans | Regular, Medium, SemiBold, Bold as in the document template |

Badges: approved (bright teal), proposed (gold outline), stale (deep gold), rejected (grey), no capability link (grey with label), custom (muted blue).

## 8. Accessibility and responsiveness

All controls are keyboard reachable; rail selections and badges carry text labels, not colour alone; contrast meets WCAG AA on the tokens above. The workspace is designed for desktop; the catalogue and My Estimates degrade to a single column on narrow screens, and review screens are desktop-only.

## 9. Alignment with the backend

Each screen reads the views and calls the functions listed in document 1 section 15. The interface never computes counts, linkage or resolved hours itself; it displays what the database returns, which is why the rails always agree.
