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
  description = "Hostname served by the IAP load balancer, e.g. estimator-dev.zennify.com"
  type        = string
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
variable "image" {
  description = "Container image tag promoted into this environment"
  type        = string
}
variable "run_min_instances" {
  type    = number
  default = 0
}
variable "alert_notification_channels" {
  type    = list(string)
  default = []
}

# Set on the second apply from `terraform output iap_audience`. Until it is
# set the service fails closed; once set, Terraform keeps it in place.
variable "iap_audience" {
  type    = string
  default = null
}
