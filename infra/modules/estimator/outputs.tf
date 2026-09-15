output "sql_connection_name" { value = google_sql_database_instance.estimator.connection_name }
output "run_service_uri" { value = google_cloud_run_v2_service.api.uri }
output "api_service_account" { value = google_service_account.api.email }
output "jobs_service_account" { value = google_service_account.jobs.email }
output "buckets" { value = { for k, b in google_storage_bucket.buckets : k => b.name } }
output "artifact_repository" { value = google_artifact_registry_repository.images.id }
output "load_balancer_ip" { value = google_compute_global_address.lb.address }
output "iap_audience" {
  description = "Set as ESTIMATOR_IAP_AUDIENCE on the Cloud Run service after apply"
  value       = "/projects/${data.google_project.this.number}/global/backendServices/${google_compute_backend_service.api.generated_id}"
}
output "database_users" {
  description = "Who may log in to the database as themselves, and at which level (PLAN.md §19.5)"
  value       = { for e, u in var.database_users : e => u.level }
}
output "sql_office_hours" {
  description = "Whether the instance is stopped outside office hours, and when (PLAN.md §19.6)"
  value       = var.sql_office_hours
}
