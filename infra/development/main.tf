# Development environment: zonal Cloud SQL on a shared-core tier, stopped
# outside office hours, scale to zero (PLAN.md §19.6: the instance was 72% of a
# $48/month bill at 12% CPU). Staging keeps the document 01 §13.3 sizing so that
# what is promoted was tested at production shape.
terraform {
  backend "gcs" {} # configure: terraform init -backend-config="bucket=<state bucket>"
}

variable "project_id" { type = string }
variable "image" { type = string }
variable "iap_client_id" {
  type    = string
  default = null # null = Google-managed OAuth client
}
variable "iap_client_secret" {
  type      = string
  sensitive = true
  default   = null
}
variable "iap_members" { type = list(string) }
variable "domain" {
  type    = string
  default = "" # unused when ingress_mode is "run_url"
}
variable "iap_audience" {
  type    = string
  default = null # set from `terraform output iap_audience` after the first apply
}
variable "alert_notification_channels" {
  description = "Monitoring notification channel ids the alert policies notify. Empty means they fire into nowhere."
  type        = list(string)
  default     = []
}
variable "auth_mode" {
  description = "oauth (this application signs people in) or iap (the proxy does). See the module variable."
  type        = string
  default     = "oauth"
}
variable "owner_email" {
  description = "The workspace owners, comma-separated, protected from every Administrator. See the module variable."
  type        = string
  default     = ""
}

variable "ingress_mode" {
  description = "load_balancer, domain_mapping or run_url. See the module variable and PLAN.md §21: two of the three do without the load balancer and its monthly charge."
  type        = string
  default     = "domain_mapping"
}

variable "public_url" {
  description = "Only for ingress_mode \"run_url\", supplied on a second apply from `terraform output run_service_uri`."
  type        = string
  default     = ""
}

variable "database_users" {
  description = "People with a database login, keyed by address: { \"name@zennify.com\" = { level = \"READ\" } }. READ or READ_WRITE. See the module variable and RUNBOOK.md §6."
  type        = map(object({ level = string }))
  default     = {}
}

module "estimator" {
  source                = "../modules/estimator"
  project_id            = var.project_id
  environment           = "development"
  sql_tier              = "db-g1-small" # shared core, 1.7 GB: enough for one pooled connection and the gate (PLAN.md §19.6)
  sql_max_connections   = "50"          # the tier's memory holds 50 comfortably; the service uses a handful
  sql_availability_type = "ZONAL"
  run_min_instances     = 0
  # AROUND THE CLOCK, DELIBERATELY. This ran on a 07:00–20:00 Pacific weekday
  # window until v1.17.5, which is the cheaper arrangement and was the wrong
  # one: the people who use this environment work outside those hours and at
  # weekends, so the window was shut precisely when they arrived, and a stopped
  # instance takes the whole service down with it. An environment nobody can
  # reach saves nothing worth having. Re-enabling it is this block, and the
  # window must then match the hours actually worked, not the region's.
  sql_office_hours = { enabled = false }
  # 16:00 UTC is a quiet hour for both the Pacific and East African working
  # days; nothing now forces the jobs into a window. The dataset snapshot is
  # left unscheduled because it fires on the 1st and the application refuses it
  # outside Production anyway. It stays runnable on demand from the console.
  job_schedules = {
    catalogue-sync   = "0 16 * * 1"
    insight-nightly  = "0 16 * * 1-5"
    dataset-snapshot = ""
  }
  # This database is reseeded from the source files by the gate job, so a
  # point in time between two daily backups is worth nothing here and the
  # transaction log retention it needs is not free (PLAN.md §20).
  sql_point_in_time_recovery = false
  sql_retained_backups       = 7
  # Already provisioned at 20 GB and a Cloud SQL disk cannot shrink. New
  # environments take the module default of 10, which is still three hundred
  # times the working set.
  sql_disk_size     = 20
  image             = var.image
  iap_client_id     = var.iap_client_id
  iap_client_secret = var.iap_client_secret
  iap_members       = var.iap_members
  domain            = var.domain
  iap_audience      = var.iap_audience
  auth_mode         = var.auth_mode
  # Who the alert policies tell. Empty until a channel exists, and an empty list
  # means the policies below fire into nowhere — which is what every
  # environment did, silently, because this variable was never passed at all.
  alert_notification_channels = var.alert_notification_channels
  owner_email       = var.owner_email
  database_users    = var.database_users
  ingress_mode      = var.ingress_mode
  public_url        = var.public_url
}

# module outputs are not root outputs unless re-exported
output "sql_connection_name" { value = module.estimator.sql_connection_name }
output "run_service_uri" { value = module.estimator.run_service_uri }
output "api_service_account" { value = module.estimator.api_service_account }
output "jobs_service_account" { value = module.estimator.jobs_service_account }
output "buckets" { value = module.estimator.buckets }
output "load_balancer_ip" { value = module.estimator.load_balancer_ip }
output "iap_audience" { value = module.estimator.iap_audience }
# what this environment is running: read by infra/scripts/release.sh when promoting
# it to the next environment, so the image moves rather than being rebuilt
output "deployed_image" { value = var.image }
output "database_users" { value = module.estimator.database_users }
output "ingress_mode" { value = module.estimator.ingress_mode }
output "public_url" { value = module.estimator.public_url }
