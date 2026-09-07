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
    The workspace owner: the one account whose Administrator role no
    Administrator can revoke and whose account none can deactivate. It lives
    here, in the deployment, and not in the database on purpose — an
    Administrator can reach every row of auth.* through the application, so an
    owner flag stored there would be exactly as removable as the powers it is
    meant to protect. Changing it takes an apply.

    It is also the only account that may delete another outright, and only one
    that holds no estimates and no library proposals.

    Empty means no owner and the access screen behaves as it did before.
  EOT
  type        = string
  default     = ""
  validation {
    condition     = var.owner_email == "" || endswith(var.owner_email, "@zennify.com")
    error_message = "owner_email must be a @zennify.com address, or empty for no owner."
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
