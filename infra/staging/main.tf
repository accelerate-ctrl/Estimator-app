# Staging environment: zonal Cloud SQL at Production's size, scale to zero, and
# stopped outside office hours. It exists to prove a promotion, not to be
# available, so it keeps the shape and gives up the uptime (PLAN.md §20).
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
  default     = "run_url"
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
  environment           = "staging"
  sql_tier              = "db-custom-1-3840" # 1 vCPU, 3.75 GB (document 01 §13.3): the shape Production is promoted from
  sql_availability_type = "ZONAL"
  run_min_instances     = 0
  # Staging keeps Production's SIZE, because that is what promotion is tested
  # against, and gives up its UPTIME, because it is used less than Development
  # (PLAN.md §20). Start it by hand for an out-of-hours release: RUNBOOK.md §2.
  sql_office_hours = {
    enabled   = true
    start     = "0 7 * * 1-5"
    stop      = "0 20 * * 1-5"
    time_zone = "America/Los_Angeles"
  }
  job_schedules = {
    catalogue-sync   = "0 16 * * 1"
    insight-nightly  = "0 16 * * 1-5"
    dataset-snapshot = "" # Production-only by the application's guard
  }
  sql_point_in_time_recovery = false # reseeded from the source files by the gate job
  sql_retained_backups       = 7
  image                      = var.image
  iap_client_id              = var.iap_client_id
  iap_client_secret          = var.iap_client_secret
  iap_members                = var.iap_members
  domain                     = var.domain
  iap_audience               = var.iap_audience
  auth_mode                  = var.auth_mode

  # Who the alert policies tell. An empty list means they fire into nowhere,
  # which is what every environment did until this was wired through at all.
  alert_notification_channels = var.alert_notification_channels

  owner_email                = var.owner_email
  database_users             = var.database_users
  ingress_mode               = var.ingress_mode
  public_url                 = var.public_url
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
