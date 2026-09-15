output "sql_connection_name" { value = google_sql_database_instance.estimator.connection_name }
output "run_service_uri" { value = google_cloud_run_v2_service.api.uri }
output "api_service_account" { value = google_service_account.api.email }
output "jobs_service_account" { value = google_service_account.jobs.email }
output "buckets" { value = { for k, b in google_storage_bucket.buckets : k => b.name } }
output "artifact_repository" { value = google_artifact_registry_repository.images.id }
# null unless ingress_mode is "load_balancer": the other two modes have no address to point DNS at.
output "load_balancer_ip" { value = local.behind_lb ? google_compute_global_address.lb[0].address : null }
output "iap_audience" {
  description = "Set as ESTIMATOR_IAP_AUDIENCE on the Cloud Run service after apply. null without a load balancer, where the proxy cannot be used at all."
  value       = local.behind_lb ? "/projects/${data.google_project.this.number}/global/backendServices/${google_compute_backend_service.api[0].generated_id}" : null
}
output "database_users" {
  description = "Who may log in to the database as themselves, and at which level (PLAN.md §19.5)"
  value       = { for e, u in var.database_users : e => u.level }
}
output "sql_office_hours" {
  description = "Whether the instance is stopped outside office hours, and when (PLAN.md §19.6)"
  value       = var.sql_office_hours
}

output "ingress_mode" {
  description = "How the outside reaches this environment, and therefore whether it pays for a load balancer (PLAN.md §21)"
  value       = var.ingress_mode
}

output "public_url" {
  description = "The origin the application signs people in against. Empty on the FIRST apply of an ingress_mode \"run_url\" environment: read run_service_uri, set public_url, apply again."
  value       = local.public_url
}
