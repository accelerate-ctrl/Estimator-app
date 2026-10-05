variable "project_id" { type = string }
variable "region" {
  type    = string
  default = "us-central1"
}
variable "environment" {
  type = string
  validation {
    condition     = contains(["development", "staging", "production"], var.environment)
    error_message = "environment is development, staging or production"
  }
}

# document 01 §13.3: zonal 1 vCPU / 3.75 GB for Development and Staging,
# regional 2 vCPU / 7.5 GB for Production
variable "sql_tier" { type = string }
variable "sql_availability_type" { type = string }

variable "domain" {
  description = "Hostname this environment is served on, e.g. estimator-dev.zennify.com. Required unless ingress_mode is \"run_url\", which serves on Cloud Run's own address and needs no domain."
  type        = string
  default     = ""
}
variable "iap_members" {
  description = "The Estimator Workspace group(s) allowed through IAP, e.g. [\"group:estimator-users@zennify.com\"]"
  type        = list(string)
}
# IAP uses a Google-managed OAuth client when these are null (recommended): a
# hand-created client is not registered with the project's IAP brand and is
# rejected with "Error code 11". Set both only to force a custom client.
variable "iap_client_id" {
  type    = string
  default = null
}
variable "iap_client_secret" {
  type      = string
  sensitive = true
  default   = null
}
variable "auth_mode" {
  description = <<-EOT
    How people sign in. "oauth" (the default from v1.8.0) means this application
    signs them in with Google itself and owns the session — which is what lets
    signing out land on the welcome page and signing in offer the address
    chooser. "iap" puts the Identity-Aware Proxy back in front of the load
    balancer instead; the application code still supports it, so this variable
    is the whole rollback.

    The OAuth client is the same one either way: iap_client_id and
    iap_client_secret are reused, so only the client's authorised redirect URI
    differs between the two modes.
  EOT
  type        = string
  default     = "oauth"
  validation {
    condition     = contains(["oauth", "iap"], var.auth_mode)
    error_message = "auth_mode must be \"oauth\" or \"iap\"."
  }
}
variable "owner_email" {
  description = <<-EOT
    The workspace owners: one address, or several separated by commas
    (PLAN.md §30). Each is an account whose Administrator role no
    Administrator can revoke and whose account none can deactivate, and the
    owners are the only accounts that read everyone's estimates (§28). It lives
    here, in the deployment, and not in the database on purpose — an
    Administrator can reach every row of auth.* through the application, so an
    owner flag stored there would be exactly as removable as the powers it is
    meant to protect. Changing it takes an apply.

    An owner is also the only account that may delete another outright, and
    only one that holds no estimates and no library proposals.

    Empty means no owner and the access screen behaves as it did before.
  EOT
  type        = string
  default     = ""
  validation {
    condition     = var.owner_email == "" || alltrue([for e in split(",", var.owner_email) : endswith(lower(trimspace(e)), "@zennify.com")])
    error_message = "owner_email must be one or more @zennify.com addresses separated by commas, or empty for no owner."
  }
}
variable "image" {
  description = "Container image tag promoted into this environment"
  type        = string
}
variable "run_min_instances" {
  type    = number
  default = 0
}
# AN ALERT WITH NO CHANNEL FIRES INTO NOWHERE. This defaulted to [] and no
# environment passed it — the variable was not even in the module call — so
# every alert policy in every environment was decoration. Terraform cannot
# create the channel (it needs a verified address or an existing channel id),
# so the environment supplies it; what changed is that the environment now CAN,
# and that an empty list says so out loud on every plan.
variable "alert_notification_channels" {
  type        = list(string)
  default     = []
  description = "Monitoring notification channel ids the alert policies notify. Empty means the policies fire into nowhere: create a channel and pass its id, e.g. projects/P/notificationChannels/123."
}

# Set on the second apply from `terraform output iap_audience`. Until it is
# set the service fails closed; once set, Terraform keeps it in place.
variable "iap_audience" {
  type    = string
  default = null
}

# ---------------- the console release (PLAN.md §19.5, §19.6) ----------------

variable "database_users" {
  description = <<-EOT
    The people who may log in to the database directly, as their own Google
    account, keyed by address. level is READ (a member of estimator_readonly:
    SELECT on every schema) or READ_WRITE (a member of estimator_superuser:
    every schema readable; gsim, mapping, estimate, govern and auth writable;
    never the audit ledger, the insight events, a deletion record or the
    catalogue projections). Each entry becomes a Cloud SQL IAM user with
    cloudsql.client and cloudsql.instanceUser; the gate job grants the role.
    Membership is exactly this map: an address removed here loses the login
    and, on the next gate run, the role. The console records the request
    (Access → Database access) and shows this entry; it never creates the user.
  EOT
  type = map(object({
    level = string
  }))
  default = {}
  validation {
    condition     = alltrue([for e, u in var.database_users : endswith(e, "@zennify.com") && contains(["READ", "READ_WRITE"], u.level)])
    error_message = "database_users keys must be @zennify.com addresses and level must be READ or READ_WRITE."
  }
}

variable "sql_max_connections" {
  description = "The instance's max_connections flag. 100 on the custom tiers; 50 on the shared-core Development tier, which has 1.7 GB to hold them in."
  type        = string
  default     = "100"
}

variable "sql_point_in_time_recovery" {
  description = "Point-in-time recovery (7-day transaction log retention). On everywhere by default; a knob for a tier that refuses it."
  type        = bool
  default     = true
}

variable "sql_office_hours" {
  description = <<-EOT
    Stop the instance outside office hours (PLAN.md §19.6). When enabled, two
    Cloud Scheduler jobs patch the instance's activation policy: ALWAYS at
    `start`, NEVER at `stop` (5-field cron in `time_zone`). A stopped instance
    bills storage only. Development only: the service answers "database
    unavailable" while it is stopped, a deploy's gate job fails, and the
    scheduled jobs are moved inside the window by `job_schedules`.
  EOT
  type = object({
    enabled   = bool
    start     = optional(string, "0 7 * * 1-5")
    stop      = optional(string, "0 20 * * 1-5")
    time_zone = optional(string, "America/Los_Angeles")
  })
  default = { enabled = false }
}

variable "job_schedules" {
  description = "Cron (UTC) for the three scheduled jobs. Overridden in Development so they run while the instance is up."
  type        = map(string)
  default = {
    catalogue-sync   = "0 6 * * 1" # weekly (document 01 §14.3)
    insight-nightly  = "0 3 * * *" # nightly statistics (TRD-INT-020)
    dataset-snapshot = "0 4 1 * *" # monthly snapshot (document 07 §9)
  }
  validation {
    condition     = length(var.job_schedules) == 3 && length(setsubtract(keys(var.job_schedules), ["catalogue-sync", "insight-nightly", "dataset-snapshot"])) == 0
    error_message = "job_schedules must name exactly catalogue-sync, insight-nightly and dataset-snapshot. An empty string leaves that job unscheduled."
  }
}

# ---------------- keeping a small workload small (PLAN.md §20) ----------------

variable "bucket_retention" {
  description = <<-EOT
    How long objects live. Versioning is on for every bucket, so without these
    rules each superseded object is kept forever and the bill only ever grows.

    keep_versions / noncurrent_days apply to superseded versions in every
    bucket. transient_days applies to the CURRENT objects of the two buckets
    whose contents are regenerated on demand: exports (the workbook is rebuilt
    from the revision's own snapshot whenever anyone asks) and sdw-uploads (a
    worksheet is consumed at import). The sources and datasets buckets keep
    their current objects indefinitely: those are the catalogue releases and
    the pseudonymised training snapshots, and neither can be regenerated.
  EOT
  type = object({
    keep_versions   = optional(number, 3)
    noncurrent_days = optional(number, 30)
    transient_days  = optional(number, 180)
  })
  default = {}
  validation {
    condition     = var.bucket_retention.transient_days >= 30 && var.bucket_retention.noncurrent_days >= 7
    error_message = "transient_days must be at least 30 and noncurrent_days at least 7."
  }
}

variable "image_retention" {
  description = <<-EOT
    Artifact Registry keeps every image ever pushed unless told otherwise, and
    this image carries a Node build, Python, pandas and the Auth Proxy. The
    KEEP policy wins over the DELETE policy, so the most recent keep_count
    releases survive however old they are; anything older than older_than_days
    and outside that set is removed. Rollback targets are what keep_count
    protects, so do not set it below the number of releases you would ever
    roll back through.
  EOT
  type = object({
    keep_count      = optional(number, 10)
    older_than_days = optional(number, 60)
    dry_run         = optional(bool, false)
  })
  default = {}
  validation {
    condition     = var.image_retention.keep_count >= 3
    error_message = "keep_count must be at least 3 so a rollback target always exists."
  }
}

variable "sql_disk_size" {
  description = <<-EOT
    Provisioned storage in GB. The seeded database is 32 MB and grows with
    estimates and the audit ledger, so 10 GB is roughly three hundred times the
    working set and autoresize covers the rest. A Cloud SQL disk can GROW but
    never SHRINK: an instance already provisioned larger must keep its size,
    which is why Development still passes 20.
  EOT
  type        = number
  default     = 10
}

variable "sql_disk_autoresize_limit" {
  description = "Ceiling for automatic disk growth, in GB. 0 means no limit, which is how a runaway table permanently raises the floor of the bill."
  type        = number
  default     = 50
}

variable "sql_retained_backups" {
  description = "Daily backups retained. Production keeps the full fortnight; an environment that is reseeded from the source files does not need it."
  type        = number
  default     = 14
}

# ---------------- how the outside reaches the service (PLAN.md §21) ----------------

variable "ingress_mode" {
  description = <<-EOT
    How people reach this environment. The external HTTPS load balancer is the
    single largest fixed line on a small environment's bill, and two of these
    three modes do without it.

      load_balancer   An external HTTPS load balancer with a managed
                      certificate, and the only mode in which the service
                      accepts traffic from nothing else. Required for
                      auth_mode "iap", because the proxy attaches to the
                      backend service. Costs a forwarding rule every month
                      whether anyone uses the environment or not.

      domain_mapping  A Cloud Run domain mapping on var.domain: the same
                      hostname and a Google-managed certificate, with no load
                      balancer and no monthly charge. The DNS records change
                      from the load balancer's address to the ones Cloud Run
                      gives, and the domain must be verified for the project.
                      Region availability is narrower than the load balancer's
                      and Google still labels it a preview, so run_url is the
                      fallback if an apply refuses it.

      run_url         The service's own run.app address. Free, instant, no DNS
                      and no domain. The address is only known once the service
                      exists, so public_url is supplied on a second apply, the
                      way iap_audience already is.

    In the two modes without a load balancer the service must accept traffic
    directly, so ingress opens to all. That is a real reduction: it removes the
    network boundary and leaves the application's own sign-in as the only gate.
    What still holds is stated beside google_cloud_run_v2_service_iam_member
    "public_invoker" in main.tf. Whoever chooses a mode is choosing that trade.
  EOT
  type        = string
  default     = "load_balancer"
  validation {
    condition     = contains(["load_balancer", "domain_mapping", "run_url"], var.ingress_mode)
    error_message = "ingress_mode must be load_balancer, domain_mapping or run_url."
  }
  validation {
    condition     = var.ingress_mode == "run_url" || var.domain != ""
    error_message = "ingress_mode load_balancer and domain_mapping both serve a hostname: set domain."
  }
}

variable "public_url" {
  description = <<-EOT
    The origin Google returns the sign-in round trip to, for ingress_mode
    "run_url" only; the other two modes derive it from var.domain. The service's
    address exists only after the service does, so this is supplied on a SECOND
    apply from `terraform output run_service_uri`, exactly as iap_audience is
    (infra/README.md, "First deployment order"). Until it is set the application
    cannot complete a sign-in, which is the same fail-closed behaviour as an
    unset audience.

    Whatever is set here must ALSO be an authorised redirect URI on the OAuth
    client, as <public_url>/auth/callback. Google checks the redirect against
    its own list, so an address the client does not know fails at sign-in.
  EOT
  type        = string
  default     = ""
  validation {
    condition     = var.public_url == "" || startswith(var.public_url, "https://")
    error_message = "public_url is an origin including the scheme, e.g. https://estimator-abc123-uc.a.run.app."
  }
}
