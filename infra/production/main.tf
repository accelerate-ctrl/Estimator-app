# Production environment: regional (HA) Cloud SQL, 2 vCPU / 7.5 GB, min one instance.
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
  default     = "load_balancer"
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
  source      = "../modules/estimator"
  project_id  = var.project_id
  environment = "production"
  # Production is deliberately NOT cost-reduced: it keeps document 01 §13.3's
  # sizing, regional high availability, a full fortnight of backups, point in
  # time recovery and a warm instance. Dropping regional availability roughly
  # halves the database line and is the largest remaining lever, but it trades
  # away the recovery posture of the system of record — a business decision,
  # recorded in PLAN.md §20 and not taken here. The retention and disk limits
  # below it does take, because they cost nothing.
  sql_tier              = "db-custom-2-7680" # 2 vCPU, 7.5 GB (document 01 §13.3)
  sql_availability_type = "REGIONAL"
  run_min_instances     = 1
  image                 = var.image
  iap_client_id         = var.iap_client_id
  iap_client_secret     = var.iap_client_secret
  iap_members           = var.iap_members
  domain                = var.domain
  iap_audience          = var.iap_audience
  auth_mode             = var.auth_mode

  # Who the alert policies tell. An empty list means they fire into nowhere,
  # which is what every environment did until this was wired through at all.
  alert_notification_channels = var.alert_notification_channels

  owner_email           = var.owner_email
  database_users        = var.database_users
  ingress_mode          = var.ingress_mode
  public_url            = var.public_url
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
