# Error codes

Every code the Estimator's backend answers with, each listed once. Generated from the source by
`scripts/gen_error_codes.py`; do not edit the table by hand. `backend/tests/test_pipeline_gaps.py` fails when a
code is added to the source and not to this document, or the other way round.

## The shape of a refusal

A route refuses with an HTTP status and a body of this shape:

```json
{"detail": {"code": "OVERRIDE_AMBIGUOUS", "rule": "one sentence saying what was refused and why"}}
```

A validation refusal (HTTP 422, code `VALIDATION`) also names the fields:

```json
{"detail": {"code": "VALIDATION", "rule": "quantity: Input should be greater than 0",
            "fields": [{"field": "quantity", "message": "Input should be greater than 0"}]}}
```

Through the connector the same refusal is a tool result with `isError: true`, whose text is:

```json
{"status": 422, "refused": {"code": "VALIDATION", "rule": "...", "fields": [{"field": "quantity", "message": "..."}]}}
```

`status` is the HTTP status. `refused.code` and `refused.rule` are always there. `refused.fields` is there for
`VALIDATION`, and may be empty. A refusal may carry more members beside these (for example `gates` and
`settings_received` on `ESTIMATE_GATES_FAILED`); a client reads `code`, shows `rule`, and ignores what it does not
know. An argument the connector refuses itself (a missing required argument, a `detail` or `client` outside its
list) has the same shape and also keeps `error` and, for a missing argument, `missing`.

A code with no status in the table is not a refusal of a request: it names a check, a gate's problem, a row of an
import or a line of a report, and arrives inside a successful answer or inside another refusal's detail.

The six a client meets most while estimating: `VALIDATION` (422, an argument of the wrong kind or out of range,
such as quantity 0 or level 4), `SCOPE_ITEM_NOT_FOUND` (404), `NO_LINES` (409, nothing to calculate),
`OVERRIDE_AMBIGUOUS` (422, adjusted hours and clear-the-adjustment sent together), `ID_TAKEN` (409, an id that
belongs to someone else or to another revision) and `ESTIMATE_GATES_FAILED` (409, a blocking gate; the detail
lists every gate). Someone else's estimate answers `FORBIDDEN` (403) with nothing of the estimate in it.

## The codes

| Code | HTTP status | Raised in | What it says |
|---|---|---|---|
| `ACCOUNT_HAS_WORK` | 409 | `modules/admin.py` | … holds …; deactivate the account instead — deleting it would leave that |
| `ADJUSTED_ABOVE_WEEKLY_MAXIMUM` | — | `modules/adjustments.py` |  |
| `ALIAS_EXISTS` | 409 | `modules/platforms.py` | … is already registered against …. |
| `ALREADY_ACKNOWLEDGED` | 409 | `modules/console.py` | This run has already been answered. |
| `ALREADY_DECIDED` | 409 | `modules/pattern_changes.py` | This pattern change is already …; a decision is made once. |
| `ANOTHER_RUN_IN_PROGRESS` | 409 | `modules/console.py` | insight-nightly is already running. Wait for it to finish rather than |
| `API_REQUEST` | — | `mcp/passthrough.py` |  |
| `BAD_CONFIDENCE` | 422 | `modules/offering_review.py` | confidence is H, M or L. |
| `BAD_MONTH` | 422 | `modules/analytics.py` | … is a month written YYYY-MM. |
| `BAD_REQUEST` | 400 | `mcp/server.py` |  |
| `BINDING_OUTSIDE_LEGAL_SET` | 422 | `importing.py`, `modules/candidates.py`, `modules/scope_item_admin.py` | … is not legal for … / …; |
| `BLANK` | — | `importing.py` |  |
| `BLANK_PLATFORM` | — | `modules/gates.py` |  |
| `BUILD_BELOW_ONE_SPRINT` | 422 | `modules/timeline_adjustments.py` | Build cannot be shorter than one sprint (…). The rules calculate … |
| `CALCULATION_UNRECONCILED` | 500 | `modules/calculation.py` | The calculation did not reconcile and nothing was saved: |
| `CANDIDATE_NOT_APPROVED` | 409 | `modules/candidates.py` | Only APPROVED candidates publish; approve these first: |
| `CANDIDATE_NOT_FOUND` | 404 | `modules/candidates.py` | No such candidate. |
| `CANDIDATE_NOT_REVIEWABLE` | 409 | `modules/candidates.py` | A … candidate is not awaiting review. |
| `CANDIDATE_PUBLISHED` | 409 | `modules/candidates.py` | This candidate is already published. |
| `CANNOT_DELETE_SELF` | 409 | `modules/admin.py` | This is your own account; deleting it would end your access to the workspace. |
| `CHANGE_NOTE_REQUIRED` | 422 | `modules/estimating_admin.py` | Publishing a rule set needs a change note saying what changed and why. |
| `CHANGE_NOT_PENDING` | 409 | `modules/offering_governance.py` | Reference change … is …, not pending. |
| `CLASSIFICATION_CONTRADICTS_MAPPING` | 409 | `modules/scope_item_admin.py` | … resolves to …, so it does not have no capability link. |
| `CLUSTER_NOT_DISMISSED` | 409 | `modules/scout.py` | Only a DISMISSED cluster is re-opened; this one is …. |
| `CLUSTER_NOT_FOUND` | 404 | `modules/scout.py` | No such scout cluster. |
| `CONFIRMATION_DOES_NOT_MATCH` | 422 | `modules/scope_item_admin.py` | Type … to confirm — a permanent deletion is not undone by a second click. |
| `CONFIRM_REQUIRED` | 422 | `modules/estimates.py` | Removing every line must be confirmed. |
| `CONFLICT` | 409 | `mcp/server.py` |  |
| `CORRECTION_REQUIRES_A_NOTE` | 422 | `modules/mapping_review.py` | Say what you corrected — a correction without a reason is not reviewable by the next person. |
| `DATABASE_ERROR` | 500 | `errors.py` | The change was rejected by the database. |
| `DATA_PRODUCT_NOT_OF_OFFERING` | 422 | `modules/offering_review.py` | Only Data Modernization has data-product offerings; … is described by a capability. |
| `DATA_PRODUCT_REQUIRED` | 422 | `modules/offering_review.py` | A Data Modernization decision names the data-product offering the item builds (OFF-DMOD-D01 … D21); its capability is Data Modernization. |
| `DECISION_NOT_PENDING` | 409 | `modules/offering_review.py` | …'s offering decision is …, not awaiting a decision. Replace it with your own (PUT) instead. |
| `DESCRIPTION_REQUIRED` | 422 | `modules/candidates.py` | A candidate needs a Description; it is a required GSIM field. |
| `DOWNLOAD_LINK_EXPIRED` | 403 | `modules/exports.py` | This download link has expired; export again. |
| `DRAFT_EXISTS` | 409 | `modules/estimating_admin.py` | There is already a rule-set draft; open it or discard it. |
| `DUPLICATE_IN_FILE` | — | `importing.py` |  |
| `DUPLICATE_OF_CANDIDATE` | — | `importing.py` |  |
| `DUPLICATE_OF_MASTER` | — | `importing.py` |  |
| `EMAIL_NOT_ZENNIFY` | 403, 422 | `identity.py`, `modules/admin.py`, `modules/console.py` | This workspace is restricted to Zennify accounts. |
| `ENABLES_REQUIRED` | 422 | `modules/offering_review.py` | An enabling decision names the offering(s) its set-up work enables (enables_offering_ids); the item's Platform must be in each one's tech stack. |
| `ESTIMATE_ARCHIVED` | 409 | `modules/estimates.py` | An archived estimate is read-only. |
| `ESTIMATE_DATA` | — | `modules/console.py` | This statement read estimate data (…), so its answer is not shown. |
| `ESTIMATE_GATES_FAILED` | 409 | `modules/calculation.py` | This estimate has no timeline, staffing plan or price until the points listed are completed: |
| `ESTIMATE_NAME_REQUIRED` | 422 | `modules/estimates.py` | Name the estimate — it is how you find it again. |
| `ESTIMATE_NOT_FOUND` | 404 | `modules/console.py`, `modules/estimates.py` | No such estimate. |
| `ESTIMATE_STILL_REFERENCED` | 409 | `modules/estimates.py` | … Archive it instead — that keeps the estimate and its record, read-only. |
| `EXPORT_FILE_EXPIRED` | 410 | `modules/exports.py` | This export's file is no longer stored; export the revision again to rebuild it. |
| `EXPORT_NOT_FOUND` | 404 | `modules/console.py`, `modules/exports.py` | No such completed export. |
| `FIELD_NOT_EDITABLE` | 422 | `modules/scope_item_admin.py` | Platform and Group are not edited here: the identifier carries the Platform, and a Group move is a |
| `FIELD_REQUIRED` | 422 | `modules/scope_item_admin.py` | … is a required GSIM field; it cannot be emptied. |
| `FILE_TOO_LARGE` | 413 | `modules/estimating_admin.py`, `modules/imports.py`, `modules/scope_item_import.py` | The export is over 5 MB. |
| `FILE_TOO_MANY_ROWS` | 422 | `modules/imports.py` | The sheet has more than … rows; split it. |
| `FIXED_WITH_QUANTITY` | — | `modules/full_estimate.py` |  |
| `FORBIDDEN` | 403 | `errors.py`, `identity.py`, `mcp/server.py` and others | Not permitted. |
| `GAP_CLUSTER_REQUIRED` | 422 | `modules/offering_governance.py` | A GAP ruling names the active gap cluster the items fall under. |
| `GAP_CLUSTER_RETIRED` | 422 | `modules/offering_governance.py` | Gap cluster … is not an active cluster; a new gap decision names an active one. |
| `GATES_FAILED` | — | `modules/estimates.py` |  |
| `GROUP_BRIDGE_NOT_APPROVED` | 409 | `modules/scope_item_admin.py` | The Group's bridge rows for … are not approved yet, and an item's |
| `GROUP_NOT_FOUND` | 404 | `modules/mapping_review.py` | No Scope Item Group '…' under '…'. |
| `GROUP_NOT_NEW` | 409 | `modules/candidates.py` | Bridge proposals are only for a candidate whose Group is new; an existing Group's bridge is reviewed in Capability Mapping Review. |
| `HOURS_NOT_MONOTONIC` | 422 | `importing.py`, `modules/estimates.py`, `modules/scope_item_admin.py` | Complexity hours must rise: Low must not exceed Medium, which must not exceed High. |
| `IAP_NOT_CONFIGURED` | 500 | `identity.py` | ESTIMATOR_IAP_AUDIENCE must be set in iap auth mode. |
| `ID_TAKEN` | 409 | `modules/estimates.py` | This estimate id belongs to another owner. |
| `IMPORT_ALREADY_COMMITTED` | 409 | `modules/scope_item_import.py` | This import was already committed; its candidates are in the queue. |
| `IMPORT_ALREADY_DISCARDED` | 409 | `modules/scope_item_import.py` | This import was already discarded; the reason it was discarded for stands. |
| `IMPORT_CLOSED` | 409 | `modules/scope_item_import.py` | This import is …; upload the file again to start over. |
| `IMPORT_DISCARDED` | 409 | `modules/scope_item_import.py` | This import was discarded. |
| `IMPORT_NOT_FOUND` | 404 | `modules/imports.py`, `modules/scope_item_import.py` | No such import. |
| `INCOMPLETE_LINES` | — | `modules/full_estimate.py` |  |
| `INTEGRITY_VIOLATION` | 409 | `offering_link/integrity.py` | … would leave the offering layer inconsistent: |
| `JOB_NOT_RUNNABLE_IN_PROCESS` | 503 | `modules/console.py` | … cannot run inside the API here: its database user may not act as estimator_sync. |
| `LAST_ADMIN` | 409 | `modules/admin.py` | This is the last active Administrator; grant the role to someone else first. |
| `LIFECYCLE_UNCHANGED` | 409 | `modules/scope_item_admin.py` | … is already …. |
| `LINES_WITHOUT_SCOPE_DETAILS` | — | `line_name.py` |  |
| `LINE_NOT_FOUND` | 404 | `modules/candidates.py`, `modules/estimates.py` | No such line. |
| `MEASURE_NOT_PERMITTED` | 403 | `modules/analytics.py` | Cost is visible to Administrators and Margin Viewers only. |
| `METHOD_NOT_ALLOWED` | 405 | `mcp/server.py` |  |
| `MISCONFIGURED` | 503 | `main.py` |  |
| `NATURAL_KEY_TAKEN` | 409 | `modules/scope_item_admin.py` | Another Scope Item in … / … is already named '…'. |
| `NEGATIVE_HOURS` | — | `importing.py` |  |
| `NEW_FACTOR` | — | `importing.py` |  |
| `NEW_GROUP` | — | `importing.py` |  |
| `NORMALISED` | — | `importing.py` |  |
| `NOTHING_TO_ADD` | 422 | `modules/scope_item_admin.py` | Name at least one sub-capability to bring into the Group. |
| `NOTHING_TO_ADJUST` | 422 | `modules/calculation.py` | Give delta_weeks (any phase) or delta_sprints (Build): the phase's whole difference from the calculated timeline. |
| `NOTHING_TO_ANSWER` | 409 | `modules/console.py` | That run succeeded. Only a failure can be answered. |
| `NOTHING_TO_CHANGE` | 422 | `modules/estimates.py` | Send at least one line to add, change or remove. |
| `NOTHING_TO_CLEAR` | 409 | `modules/estimates.py` | This revision has no lines to remove. |
| `NOTHING_TO_CONFIRM` | 409 | `modules/offering_review.py` | … has no automatic or unconfirmed decision to confirm. |
| `NOTHING_TO_REVERT` | 409 | `modules/offering_governance.py` | … has no automatic decision awaiting confirmation. |
| `NOT_AUTHENTICATED` | 401 | `identity.py`, `mcp/server.py` | Sign in with your Zennify Google Workspace account. |
| `NOT_AWAITING_REVIEW` | 409 | `modules/mapping_review.py` | This row is not awaiting review. |
| `NOT_A_CUSTOM_LINE` | 409 | `modules/candidates.py` | Only a custom line can be promoted to a GSIM candidate. |
| `NOT_A_NUMBER` | — | `importing.py` |  |
| `NOT_CALCULATED` | 409 | `modules/calculation.py` | Calculate the full estimate first. A timeline can be adjusted only once the rules have calculated one. |
| `NOT_FOUND` | 404 | `main.py`, `mcp/server.py` | No such API path. |
| `NOT_ON_A_BRIDGED_PLATFORM_L3` | 409 | `modules/scope_item_admin.py` | … sits on no catalogue L3 that is approved-bridged to |
| `NOT_RUNNABLE_HERE` | 404 | `modules/console.py` | Only the nightly statistics run from here. The catalogue synchronisation runs from |
| `NOT_YET_APPLIED` | 409 | `modules/console.py` | The database does not show … as a member of …; apply the steps first, then mark it applied. |
| `NO_ACTIVE_RATE_CARD` | 409 | `modules/calculation.py`, `modules/estimating_admin.py` | No rate card is active; publish one in the Admin Console. |
| `NO_ACTIVE_RULES` | 409 | `modules/calculation.py`, `modules/estimating_admin.py` | No rule set is active; publish one in the Admin Console. |
| `NO_ALTERNATIVE_LINK` | 409 | `modules/offering_governance.py` | … has no Data Modernization or Contact Center DELIVERS link to make primary. |
| `NO_BUILD_HOURS` | — | `modules/gates.py` |  |
| `NO_BUILD_TO_ADJUST` | 422 | `modules/timeline_adjustments.py` | This estimate has no build hours in scope, so it has no Build phase to lengthen or shorten. |
| `NO_CHANGE` | 422 | `modules/scope_item_admin.py` | Nothing in the request differs from the item as it stands. |
| `NO_DRAFT` | 404 | `modules/estimating_admin.py` | There is no rule-set draft to publish; edit the active rule set as a draft first. |
| `NO_HOURS` | — | `modules/gates.py` |  |
| `NO_JOB_FOR_THIS_SYNC` | 409 | `modules/sync.py` | The offering drift report reads the source workbooks, which are mounted |
| `NO_LEVEL` | — | `modules/gates.py` |  |
| `NO_LINES` | 409 | `modules/calculation.py`, `modules/estimates.py`, `modules/exports.py` | This revision has no lines; add scope before calculating. |
| `NO_OFFERING_DECISION` | 404, 409 | `modules/offering_governance.py`, `modules/offering_review.py` | … has no decision row to replace. |
| `NO_PLATFORM` | — | `modules/gates.py` |  |
| `NO_QUANTITY` | — | `modules/gates.py` |  |
| `NO_REASON` | — | `modules/full_estimate.py` |  |
| `NO_ROLE` | — | `modules/gates.py` |  |
| `NO_SUCH_CHANGE` | 404 | `modules/offering_governance.py` | No reference change …. |
| `NO_SUCH_TABLE` | 404 | `modules/analytics.py` | The view has no table …. |
| `NO_SUCH_VIEW` | 404 | `modules/analytics.py` | Analytics views are …. |
| `OAUTH_NOT_CONFIGURED` | 500 | `modules/auth.py` | Sign-in is not configured on this deployment. An administrator has to set it up. |
| `OFFERING_LINK_SHAPE` | 422 | `modules/offering_review.py` | A productised decision names an offering and a capability (for Data Modernization, a data product); a gap, enabling or |
| `ONE_RAIL_AT_A_TIME` | 422 | `modules/scope_items.py` | Filter by one rail: Platform, Capability, Offering or Delivery & Service. |
| `OVERRIDE_AMBIGUOUS` | 422 | `modules/estimates.py` | clear_override and adjusted_hours ask for opposite things. Send one of them. |
| `OVERRIDE_NEEDS_REASON` | 422 | `modules/estimates.py` |  |
| `OWNER_ONLY` | 403 | `identity.py` | Only the workspace owner may do this. |
| `OWNER_PROTECTED` | 409 | `modules/admin.py` | … is the workspace owner; … is not something an Administrator can do. |
| `PATTERN_CHANGE_NOT_FOUND` | 404 | `modules/pattern_changes.py` | No such pattern change. |
| `PHASE_BELOW_ZERO` | 422 | `modules/timeline_adjustments.py` | … cannot be below zero weeks. The rules calculate … for it, |
| `PLACEHOLDER_NAME` | — | `modules/gates.py` |  |
| `PROTOTYPE_FULL` | — | `modules/prototype_store.py` | You hold … prototype estimates, the most one person may. Delete one first. |
| `PROTOTYPE_ID` | — | `modules/prototype_store.py` | A document id is 1 to 100 characters. |
| `PROTOTYPE_TOO_LARGE` | — | `modules/prototype_store.py` | A prototype estimate is at most … bytes of JSON. |
| `QUERY_BUSY` | — | `modules/console.py` | … queries are already running on this console. Try again in a moment. |
| `QUERY_FAILED` | — | `modules/console.py` |  |
| `QUERY_REFUSED` | 400 | `modules/console.py` | The statement changed the role it ran as (to …), so its answer is not shown. |
| `QUERY_UNAVAILABLE` | — | `modules/console.py` |  |
| `RATE_CARD_CURRENCY` | 422 | `modules/estimating_admin.py` | … is priced in …; this rate card is in USD only. |
| `RATE_CARD_INVALID` | 422 | `modules/estimating_admin.py` | The draft does not price every role the rules staff. |
| `RATIO_CAPPED` | — | `modules/full_estimate.py` |  |
| `REFERENCE_VIOLATION` | 409 | `errors.py` | This change refers to a row that does not exist, or something still depends on this row. |
| `REFUSED` | — | `modules/estimates.py` | …[…]: … Nothing in this request was applied. |
| `REQUEST_CLOSED` | 409 | `modules/console.py` | This request is already …. |
| `REQUEST_NOT_FOUND` | 404 | `modules/console.py` | No such access request. |
| `REQUIRED` | — | `importing.py` |  |
| `REVISION_IMMUTABLE` | 409 | `modules/estimates.py` | A … revision is never edited; create a new revision instead. |
| `REVISION_NOT_FOUND` | 404 | `modules/estimates.py` | No such revision. |
| `ROLE_NOT_OFFERED` | 422 | `modules/estimates.py` | A library line counts as one of … or its library role …; |
| `ROW_NOT_FOUND` | 404 | `modules/mapping_review.py` | No such mapping row. |
| `ROW_REQUIRED` | 422 | `modules/calculation.py` | Name the row whose week or weeks are to be cleared. |
| `RULES_INVALID` | 422 | `modules/estimating_admin.py` | The draft is not a valid rule set. |
| `RULES_SUPERSEDED` | — | `modules/estimates.py` |  |
| `RULES_WARNING` | — | `rule_params.py` |  |
| `RULING_ALREADY_DECIDED` | 409 | `modules/offering_governance.py` | No row is waiting on …; it was decided already. |
| `RUN_CHANGED` | 409 | `modules/console.py` | This run finished or was answered a moment ago; read it again before answering. |
| `RUN_NOT_FOUND` | 404 | `modules/console.py` | No such job run. |
| `SCOPED_NOT_STAFFED` | — | `modules/full_estimate.py` |  |
| `SCOPE_ITEM_IN_USE` | 409 | `modules/scope_item_admin.py` | … cannot be deleted because |
| `SCOPE_ITEM_NOT_FOUND` | 404 | `modules/estimates.py`, `modules/offering_review.py`, `modules/scope_item_admin.py` and others | No published Scope Item …. |
| `SDW_NO_PLATFORM_HEADER` | 422 | `modules/imports.py` | No scope table was found: a header row naming a platform and a scope item, label or description. |
| `SECONDARY_NOT_PENDING` | 409 | `modules/offering_governance.py` | Link … is not a non-primary link awaiting a decision. |
| `SERVICE_ACTIVITY_BINDS_NOTHING` | 422 | `importing.py`, `modules/candidates.py` | A service activity carries no capability binding; remove the sub-capabilities or designate it a platform build. |
| `SERVICE_BUSY` | 429, 503 | `errors.py`, `mcp/server.py` | The service is busy and could not get a database connection. Try again in a moment. |
| `SERVICE_TYPE_REQUIRED` | 422 | `modules/offering_governance.py` | No service rule names a type for … once the GTM-sold exception is set aside; pass service_type as the fallback. |
| `SETTINGS_NOT_CHOSEN` | — | `modules/gates.py` |  |
| `SIMILAR_NAME` | — | `importing.py` |  |
| `SIZE` | — | `modules/full_estimate.py` |  |
| `SIZE_IS_DERIVED` | 422 | `modules/estimates.py` | Overall size is derived from the build hours when the estimate is calculated; it is not a setting. |
| `SNAPSHOT_IS_THE_LIBRARYS` | 422 | `modules/estimates.py` | The name, platform and hours of a library line are the library's snapshot and are never rewritten; |
| `SPRINTS_ON_BUILD_ONLY` | 422 | `modules/calculation.py`, `modules/timeline_adjustments.py` | Sprints are adjusted on Build only. Change … in weeks (delta_weeks). |
| `STAFFING_ADJUSTED` | — | `modules/adjustments.py` |  |
| `STALE_TARGET_GONE` | 409 | `modules/mapping_review.py` | This row is STALE: its catalogue target no longer exists in the current release. Propose a replacement row; rejecting this one clears it from the queue. |
| `SYNC_JOB_NOT_STARTED` | 502 | `modules/sync.py` | Cloud Run refused to start the synchronisation job (…): |
| `SYNC_JOB_UNREACHABLE` | 502 | `modules/sync.py` | The synchronisation job could not be started: …. |
| `SYNC_RUN_NOT_FOUND` | 404 | `modules/sync.py` | No such capability synchronisation run. |
| `TABLE_REQUIRED` | 422 | `modules/analytics.py` | Name the table to download (table=…). |
| `TIMELINE_ADJUSTED` | — | `modules/timeline_adjustments.py` |  |
| `TIMELINE_EMPTY` | 422 | `modules/timeline_adjustments.py` | The project cannot be left without a single week. Keep at least one phase. |
| `TOO_LARGE` | 413 | `mcp/server.py` |  |
| `TOO_MANY_BINDINGS` | — | `importing.py` |  |
| `TOO_MANY_CHANGES` | 422 | `modules/estimates.py` | One request changes at most … lines; this one has …. Send them in parts. |
| `TOTALS` | — | `modules/full_estimate.py` |  |
| `UNKNOWN_ACCURACY` | 422 | `modules/offering_review.py` | accuracy must be one of …. |
| `UNKNOWN_CAPABILITY` | 422 | `modules/estimates.py` |  |
| `UNKNOWN_CLASSIFICATION` | 422 | `modules/scope_item_admin.py` | '…' is not a capability classification; |
| `UNKNOWN_COLUMN` | 422 | `modules/scope_item_import.py` | … is not a column of the file. |
| `UNKNOWN_DESIGNATION` | — | `importing.py` |  |
| `UNKNOWN_FIELD` | 422 | `modules/scope_item_import.py` | … is not a Scope Item field. |
| `UNKNOWN_FILTER` | 422 | `modules/analytics.py` | … is one of …. |
| `UNKNOWN_GSIM_PLATFORM` | 422 | `modules/platforms.py` | … is not a Platform of the Global Scope Item Master. |
| `UNKNOWN_GTM_PLATFORM` | 422 | `modules/platforms.py` | … is not one of the canonical GTM platforms in the registry. |
| `UNKNOWN_MEASURE` | 422 | `modules/analytics.py` | measure is one of …. |
| `UNKNOWN_OFFERING` | 404 | `modules/offerings.py` | … is not one of the eight productised offerings. |
| `UNKNOWN_PHASE` | 422 | `modules/timeline_adjustments.py` | There is no phase …. The phases are: …. |
| `UNKNOWN_PLATFORM` | 422 | `importing.py`, `modules/candidates.py`, `modules/estimates.py` and others | '…' is not one of the 10 GSIM Platforms; adding a Platform is a governance decision. |
| `UNKNOWN_REACH` | 422 | `modules/offering_review.py` | reach must be one of …. |
| `UNKNOWN_ROLE` | 422 | `importing.py`, `modules/admin.py`, `modules/candidates.py` and others | '…' is not one of the application's roles. |
| `UNKNOWN_RULE` | 404 | `modules/offering_governance.py` | … is neither a routing rule (R…) nor a service rule (S…). |
| `UNKNOWN_RULING` | 404 | `modules/offering_governance.py` | No ruling …. The rulings are …. |
| `UNKNOWN_RULING_OPTION` | 422 | `modules/offering_governance.py` | … is decided as one of …. |
| `UNKNOWN_SERVICE_TYPE` | 422 | `modules/offering_governance.py` | … is not one of the eight service types. |
| `UNKNOWN_STAFFING_ROW` | 422 | `modules/calculation.py` | The rules did not produce a staffing row … for this estimate. Only a row the rules produced can be adjusted; |
| `UNKNOWN_STATE` | 422 | `modules/offering_governance.py`, `modules/offering_review.py` | status is PENDING, APPLIED, DECLINED, SUPERSEDED or ALL. |
| `UNKNOWN_STATUS` | 422 | `modules/pattern_changes.py` | Status is one of …. |
| `UNKNOWN_VERDICT` | 422 | `modules/offering_review.py` | verdict must be one of …. |
| `UNKNOWN_VIEW` | 404 | `modules/data_quality.py` | No such data quality view. |
| `UNMAPPED_ROLE` | — | `modules/gates.py`, `modules/not_counted.py` |  |
| `UNREADABLE_FILE` | 422 | `modules/imports.py`, `modules/scope_item_import.py` | The workbook has no sheets. |
| `USER_INACTIVE` | 403 | `identity.py` | This account has been deactivated. |
| `USER_NOT_FOUND` | 404 | `modules/admin.py` | Register the account before granting it a role. |
| `VALIDATION` | 422 | `main.py`, `mcp/passthrough.py`, `mcp/server.py` | client is one of …. |
| `VERSIONS` | — | `modules/full_estimate.py` |  |
| `WEEK_OUTSIDE_PROJECT` | 422 | `modules/calculation.py` | A run of weeks needs both from_week and to_week. |
