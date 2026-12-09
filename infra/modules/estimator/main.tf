# Zennify Estimator — one environment (document 01 §13, TRD §9-§11).
# Development, Staging and Production are separate projects instantiating this
# module; nothing is shared between them except the container image, promoted
# by tag (TRD-OPS-006).

terraform {
  required_providers {
    google      = { source = "hashicorp/google", version = "~> 6.0" }
    google-beta = { source = "hashicorp/google-beta", version = "~> 6.0" } # service identity
    random      = { source = "hashicorp/random", version = "~> 3.6" }
  }
}

locals {
  services = [
    "sqladmin.googleapis.com", "run.googleapis.com", "secretmanager.googleapis.com",
    "cloudscheduler.googleapis.com", "artifactregistry.googleapis.com", "cloudbuild.googleapis.com",
    "servicenetworking.googleapis.com", "compute.googleapis.com", "iap.googleapis.com",
    "monitoring.googleapis.com", "logging.googleapis.com",
  ]
}

resource "google_project_service" "apis" {
  for_each           = toset(local.services)
  project            = var.project_id
  service            = each.value
  disable_on_destroy = false
}

# ---------------- network: private services access, no public database IP ----------------

resource "google_compute_network" "vpc" {
  project                 = var.project_id
  name                    = "estimator-vpc"
  auto_create_subnetworks = true
  depends_on              = [google_project_service.apis]
}

resource "google_compute_global_address" "private_services" {
  project       = var.project_id
  name          = "estimator-private-services"
  purpose       = "VPC_PEERING"
  address_type  = "INTERNAL"
  prefix_length = 16
  network       = google_compute_network.vpc.id
}

resource "google_service_networking_connection" "private_vpc" {
  network                 = google_compute_network.vpc.id
  service                 = "servicenetworking.googleapis.com"
  reserved_peering_ranges = [google_compute_global_address.private_services.name]
}

# ---------------- Cloud SQL for PostgreSQL 16 (document 01 §13.3 steps 3-7) ----------------

resource "google_sql_database_instance" "estimator" {
  project             = var.project_id
  name                = "estimator-${var.environment}"
  database_version    = "POSTGRES_16"
  region              = var.region
  deletion_protection = true
  depends_on          = [google_service_networking_connection.private_vpc]
  # the office-hours schedule (below) sets the activation policy NEVER each
  # evening; an apply must not switch the instance back on because it noticed
  lifecycle {
    ignore_changes = [settings[0].activation_policy]
  }

  settings {
    edition           = "ENTERPRISE" # db-custom-* tiers (document 01 §13.3); the API now defaults new instances to ENTERPRISE_PLUS
    tier              = var.sql_tier
    availability_type = var.sql_availability_type # ZONAL dev/staging, REGIONAL production
    disk_type         = "PD_SSD"
    disk_size         = var.sql_disk_size
    disk_autoresize   = true
    # A disk that can only grow and never shrink needs a ceiling, or one
    # runaway table raises the floor of the bill permanently (PLAN.md §20).
    disk_autoresize_limit = var.sql_disk_autoresize_limit

    ip_configuration {
      ipv4_enabled    = false # private IP only (TRD-SEC-003)
      private_network = google_compute_network.vpc.id
    }

    backup_configuration {
      enabled                        = true
      start_time                     = "02:00"
      point_in_time_recovery_enabled = var.sql_point_in_time_recovery
      transaction_log_retention_days = 7
      backup_retention_settings {
        retained_backups = var.sql_retained_backups
      }
    }

    database_flags {
      name  = "cloudsql.iam_authentication"
      value = "on"
    }
    database_flags {
      name  = "log_min_duration_statement"
      value = "500"
    }
    database_flags {
      name  = "max_connections"
      value = var.sql_max_connections
    }
    database_flags {
      name  = "cloudsql.enable_pgaudit"
      value = "on"
    }
    database_flags {
      name  = "pgaudit.log"
      value = "ddl,write"
    }
  }
}

resource "google_sql_database" "estimator" {
  project  = var.project_id
  instance = google_sql_database_instance.estimator.name
  name     = "estimator"
}

# service accounts as IAM database users; in-database roles (estimator_app,
# estimator_sync, estimator_readonly) come from db/bootstrap/roles.sql applied
# by the migration pipeline, never by hand
resource "google_service_account" "api" {
  project      = var.project_id
  account_id   = "estimator-api"
  display_name = "Estimator API service"
}

resource "google_service_account" "jobs" {
  project      = var.project_id
  account_id   = "estimator-jobs"
  display_name = "Estimator synchronisation and insight jobs"
}

resource "google_sql_user" "api" {
  project  = var.project_id
  instance = google_sql_database_instance.estimator.name
  name     = trimsuffix(google_service_account.api.email, ".gserviceaccount.com")
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}

resource "google_sql_user" "jobs" {
  project  = var.project_id
  instance = google_sql_database_instance.estimator.name
  name     = trimsuffix(google_service_account.jobs.email, ".gserviceaccount.com")
  type     = "CLOUD_IAM_SERVICE_ACCOUNT"
}

resource "google_project_iam_member" "api_sql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "jobs_sql" {
  project = var.project_id
  role    = "roles/cloudsql.client"
  member  = "serviceAccount:${google_service_account.jobs.email}"
}

# IAM database authentication needs BOTH roles: cloudsql.client lets the
# proxy connect to the instance; actually logging in as an IAM database user
# needs cloudsql.instances.login, which only instanceUser carries. Without it
# every connection dies with "Cloud SQL IAM service account authentication
# failed" while password logins (the gate's postgres user) work fine.
resource "google_project_iam_member" "api_sql_login" {
  project = var.project_id
  role    = "roles/cloudsql.instanceUser"
  member  = "serviceAccount:${google_service_account.api.email}"
}

resource "google_project_iam_member" "jobs_sql_login" {
  project = var.project_id
  role    = "roles/cloudsql.instanceUser"
  member  = "serviceAccount:${google_service_account.jobs.email}"
}

# People with a database login (PLAN.md §19.5): each address in database_users
# is a Cloud SQL IAM user — no password exists; they authenticate as their own
# Google account through the Auth Proxy or Cloud SQL Studio, and pgaudit logs
# every write under that address. The in-database level (estimator_readonly or
# estimator_superuser) is granted by the gate job from the same map, so the
# database never holds a member this file does not name. The instance stays
# private-IP only: the product owner chose the proxy over a public address.
resource "google_sql_user" "people" {
  for_each = var.database_users
  project  = var.project_id
  instance = google_sql_database_instance.estimator.name
  name     = each.key
  type     = "CLOUD_IAM_USER"
}

resource "google_project_iam_member" "people_sql" {
  for_each = var.database_users
  project  = var.project_id
  role     = "roles/cloudsql.client"
  member   = "user:${each.key}"
}

resource "google_project_iam_member" "people_sql_login" {
  for_each = var.database_users
  project  = var.project_id
  role     = "roles/cloudsql.instanceUser"
  member   = "user:${each.key}"
}

locals {
  # "address=LEVEL,address=LEVEL": what db/bootstrap/apply_db_users.sh reads
  database_users_spec = join(",", [for e, u in var.database_users : "${e}=${u.level}"])

  # The load balancer exists in exactly one of the three ingress modes
  # (PLAN.md §21). Everything it owns is created behind this one flag.
  behind_lb = var.ingress_mode == "load_balancer"
  lb_count  = var.ingress_mode == "load_balancer" ? 1 : 0

  # The origin Google returns the sign-in round trip to. Two modes serve a
  # hostname and know it up front; run_url learns it from the service and is
  # supplied on the second apply.
  public_url = var.ingress_mode == "run_url" ? var.public_url : "https://${var.domain}"
}

# the migration/seed identity: the built-in postgres user, used only by the
# db-gate job (document 01 §13.3 — "the migration/seed role is the connection
# owner"); its password lives in Secret Manager and is never an app credential
resource "random_password" "postgres" {
  length  = 32
  special = false
}

resource "google_sql_user" "postgres" {
  project  = var.project_id
  instance = google_sql_database_instance.estimator.name
  name     = "postgres"
  password = random_password.postgres.result
}

resource "google_secret_manager_secret" "db_admin_password" {
  project   = var.project_id
  secret_id = "estimator-db-admin-password"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "db_admin_password" {
  secret      = google_secret_manager_secret.db_admin_password.id
  secret_data = random_password.postgres.result
}

resource "google_secret_manager_secret_iam_member" "gate_db_admin_password" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.db_admin_password.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.jobs.email}"
}

# ---------------- the three buckets (sources, uploads, exports) + datasets ----------------

locals {
  # The two buckets whose CURRENT objects are regenerable: an export is rebuilt
  # from the revision's own snapshot whenever anyone asks for it, and an
  # uploaded worksheet is consumed at import. sources holds the catalogue
  # releases and datasets holds the training snapshots; neither can be
  # regenerated, so neither expires (PLAN.md §20).
  transient_buckets = ["exports", "sdw-uploads"]
}

resource "google_storage_bucket" "buckets" {
  for_each                    = toset(["sources", "sdw-uploads", "exports", "datasets"])
  project                     = var.project_id
  name                        = "${var.project_id}-estimator-${each.value}"
  location                    = var.region
  uniform_bucket_level_access = true
  versioning {
    enabled = true # immutable, versioned source files (document 01 §13.1)
  }

  # Versioning without a lifecycle rule keeps every superseded object forever.
  # These two rules bound the archive; the third bounds the live objects of the
  # regenerable buckets. ARCHIVED means a superseded version, never the current
  # one, so a current object is untouched by either.
  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      with_state         = "ARCHIVED"
      num_newer_versions = var.bucket_retention.keep_versions
    }
  }
  lifecycle_rule {
    action {
      type = "Delete"
    }
    condition {
      with_state                 = "ARCHIVED"
      days_since_noncurrent_time = var.bucket_retention.noncurrent_days
    }
  }
  dynamic "lifecycle_rule" {
    for_each = contains(local.transient_buckets, each.value) ? [1] : []
    content {
      action {
        type = "Delete"
      }
      condition {
        with_state = "LIVE"
        age        = var.bucket_retention.transient_days
      }
    }
  }
}

resource "google_storage_bucket_iam_member" "api_buckets" {
  for_each = toset(["sdw-uploads", "exports"])
  bucket   = google_storage_bucket.buckets[each.value].name
  role     = "roles/storage.objectAdmin"
  member   = "serviceAccount:${google_service_account.api.email}"
}

# the Reference Synchronisation screen lists what the sources bucket holds
# before a run (app/modules/sync.py: sources); listing is all it needs
resource "google_storage_bucket_iam_member" "api_sources" {
  bucket = google_storage_bucket.buckets["sources"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.api.email}"
}

resource "google_storage_bucket_iam_member" "jobs_sources" {
  bucket = google_storage_bucket.buckets["sources"].name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:${google_service_account.jobs.email}"
}

resource "google_storage_bucket_iam_member" "jobs_datasets" {
  bucket = google_storage_bucket.buckets["datasets"].name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.jobs.email}"
}

# ---------------- secrets ----------------

resource "google_secret_manager_secret" "download_secret" {
  project   = var.project_id
  secret_id = "estimator-download-secret"
  replication {
    auto {}
  }
}

# the HMAC key the application signs download links with (app/storage.py).
# Generated once per environment: it authenticates links this deployment
# issued, so it must exist before the service starts and never be shared
# between environments.
resource "random_password" "download_secret" {
  length  = 48
  special = false
}

resource "google_secret_manager_secret_version" "download_secret" {
  secret      = google_secret_manager_secret.download_secret.id
  secret_data = random_password.download_secret.result
}

resource "google_secret_manager_secret_iam_member" "api_download_secret" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.download_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

# The key the training export pseudonymises its owner column with
# (insight.v_training_line, migration 0014). It replaced a bare SHA-256 of a
# @zennify.com address, which was reversible with one join against auth.app_user
# — the domain is the staff list (PLAN.md §25).
#
# STABLE FOR THE LIFE OF THE DEPLOYMENT. Two snapshots can only be joined on
# owner if they were formed with the same key, so this is generated once and
# kept: lifecycle.ignore_changes is deliberately NOT used, because nothing here
# rotates it, and a rotation would have to be a decision with its own migration
# of the snapshots already taken. Only the JOBS identity reads it; the service
# never forms a dataset.
resource "google_secret_manager_secret" "dataset_pepper" {
  project   = var.project_id
  secret_id = "estimator-dataset-pepper"
  replication {
    auto {}
  }
}

resource "random_password" "dataset_pepper" {
  length  = 48
  special = false
}

resource "google_secret_manager_secret_version" "dataset_pepper" {
  secret      = google_secret_manager_secret.dataset_pepper.id
  secret_data = random_password.dataset_pepper.result
}

resource "google_secret_manager_secret_iam_member" "jobs_dataset_pepper" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.dataset_pepper.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.jobs.email}"
}

# ---------------- artifact registry ----------------

resource "google_artifact_registry_repository" "images" {
  project       = var.project_id
  location      = var.region
  repository_id = "estimator"
  format        = "DOCKER"

  # Every release pushes another image and nothing ever expired one. A KEEP
  # policy takes precedence over a DELETE policy, so the most recent releases
  # survive whatever their age and stay available as rollback targets
  # (infra/README.md, "Deploying a change"); everything else ages out.
  cleanup_policy_dry_run = var.image_retention.dry_run
  cleanup_policies {
    id     = "keep-recent-releases"
    action = "KEEP"
    most_recent_versions {
      keep_count = var.image_retention.keep_count
    }
  }
  cleanup_policies {
    id     = "delete-superseded"
    action = "DELETE"
    condition {
      older_than = "${var.image_retention.older_than_days * 24 * 60 * 60}s"
    }
  }
}

# ---------------- Cloud Run service behind Identity-Aware Proxy ----------------

resource "google_cloud_run_v2_service" "api" {
  project  = var.project_id
  location = var.region
  name     = "estimator"
  # the container mounts the secret at version "latest", which resolves only
  # once a version exists; the secret_id reference alone creates no edge
  depends_on = [
    google_secret_manager_secret_version.download_secret,
    google_secret_manager_secret_iam_member.api_download_secret, # Cloud Run reports an unreadable secret as "not found"
  ]
  # stateless and rebuilt from the image by the pipeline: it must stay
  # replaceable (the database keeps its deletion protection)
  deletion_protection = false

  lifecycle {
    # The Identity-Aware Proxy attaches to a load balancer's backend service.
    # Without one there is nothing for it to attach to, so say so at plan time
    # rather than letting a deployed environment fail every sign-in.
    precondition {
      condition     = var.auth_mode != "iap" || var.ingress_mode == "load_balancer"
      error_message = "auth_mode \"iap\" requires ingress_mode \"load_balancer\": the proxy attaches to the backend service."
    }
    # Cloud Run keeps a service-level `scaling` block of its own — zeroes and
    # AUTOMATIC — that this configuration does not declare, so every plan
    # proposed removing it and the API put it straight back. A diff that never
    # settles is worse than the field it describes: it teaches whoever reads
    # the plan to skim, which is how a real change gets waved through. The
    # scaling this module actually sets is in the revision template below.
    # If a service-level block is ever wanted, declare it and delete this line.
    ignore_changes = [scaling]
  }
  # With a load balancer in front, nothing else may reach the service. Without
  # one, the service IS the front door and must accept traffic directly; the
  # application's own sign-in is then the whole of the gate (PLAN.md §21).
  ingress = local.behind_lb ? "INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER" : "INGRESS_TRAFFIC_ALL"

  template {
    service_account = google_service_account.api.email
    scaling {
      min_instance_count = var.run_min_instances
      max_instance_count = 4
    }
    max_instance_request_concurrency = 80

    # the instance has no public IP (TRD-SEC-003): the entrypoint's Cloud SQL
    # Auth Proxy (CLOUDSQL_INSTANCE, automatic IAM authentication) serves the
    # /cloudsql socket and reaches the private address through this VPC egress
    vpc_access {
      network_interfaces {
        network    = google_compute_network.vpc.name
        subnetwork = google_compute_network.vpc.name # auto-mode subnets carry the network's name
      }
      egress = "PRIVATE_RANGES_ONLY"
    }

    containers {
      image = var.image
      # Cloud Run's own defaults, written down, plus the one that matters for a
      # workload this size: cpu_idle bills CPU only while a request is in
      # flight. An instance lingering after a burst then costs nothing, and
      # with min_instance_count 0 an idle environment costs nothing at all.
      resources {
        cpu_idle = true
        # More CPU while the container starts, and only then. The interpreter has to import the whole
        # application (pandas, scipy and scikit-learn among it) from an image Cloud Run is still fetching, on one
        # CPU: on 2026-12-09 revision estimator-00060-fqv spent the probe's whole minute doing that, logged
        # nothing from uvicorn, and was refused. The boost ends when the startup probe passes.
        startup_cpu_boost = true
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
      }
      env {
        name  = "ESTIMATOR_ENV"
        value = var.environment
      }
      # The audience contains the backend-service id, which exists only after
      # this stack applies, so it cannot be referenced here without a cycle.
      # Supply it as a variable on the SECOND apply (terraform output
      # iap_audience) so Terraform owns it: setting it out of band works until
      # the next apply silently removes it again, leaving the app failing
      # closed with IAP_NOT_CONFIGURED and no trace of why.
      dynamic "env" {
        for_each = var.iap_audience == null ? [] : [var.iap_audience]
        content {
          name  = "ESTIMATOR_IAP_AUDIENCE"
          value = env.value
        }
      }
      env {
        name  = "DATABASE_URL"
        value = "host=/cloudsql/${google_sql_database_instance.estimator.connection_name} dbname=estimator user=${google_sql_user.api.name} sslmode=disable"
      }
      env {
        name  = "CLOUDSQL_INSTANCE"
        value = google_sql_database_instance.estimator.connection_name
      }
      env {
        name  = "CLOUDSQL_AUTO_IAM"
        value = "1"
      }
      # WHAT IS ACTUALLY SCHEDULED HERE, as the console sees it. The same map
      # that decides which Cloud Scheduler jobs exist below, handed to the
      # application so its Overview can tell "this job is late" from "this job
      # has no schedule in this environment". An empty entry means no scheduler
      # job was created; the console then never calls it overdue, which it used
      # to do for ever with no way to answer it (PLAN.md §25).
      env {
        name  = "ESTIMATOR_JOB_SCHEDULES"
        value = jsonencode(var.job_schedules)
      }
      # The catalogue-sync job, executed by the Reference Synchronisation
      # screen's button (app/modules/sync.py). Unset locally, where the
      # synchronisation runs in process.
      env {
        name  = "ESTIMATOR_SYNC_JOB"
        value = google_cloud_run_v2_job.jobs["catalogue-sync"].id
      }
      # The console's Jobs screen runs the nightly statistics and the dataset
      # snapshot the same way (app/modules/console.py); its Health and Database
      # console screens build links and commands from the project and the
      # sources bucket. Names only — never a credential (PLAN.md §19.3, §19.5).
      env {
        name  = "ESTIMATOR_INSIGHT_JOB"
        value = google_cloud_run_v2_job.jobs["insight-nightly"].id
      }
      env {
        name  = "ESTIMATOR_SNAPSHOT_JOB"
        value = google_cloud_run_v2_job.jobs["dataset-snapshot"].id
      }
      env {
        name  = "ESTIMATOR_SCOUT_JOB"
        value = google_cloud_run_v2_job.jobs["custom-scope-scout"].id
      }
      env {
        name  = "ESTIMATOR_GCP_PROJECT"
        value = var.project_id
      }
      env {
        name  = "ESTIMATOR_SOURCES_BUCKET"
        value = google_storage_bucket.buckets["sources"].name
      }
      # GET /healthz answers only once the database round trip succeeds, so an
      # instance that cannot reach the instance never receives traffic. A probe
      # runs against a starting instance only: it keeps nothing warm and costs
      # nothing (PLAN.md §19.6).
      # /api/startup, not /healthz: the probe decides whether this container may
      # serve at all, and /healthz opens the database. A probe on it makes a
      # stopped instance (var.sql_office_hours) mean no healthy container and a
      # bare 503 on every address, welcome page included. The database's own
      # state is reported by /api/healthz, which is a different question.
      startup_probe {
        http_get {
          path = "/api/startup"
          port = 8080
        }
        initial_delay_seconds = 5
        period_seconds        = 5
        # Two minutes, not one (see startup_cpu_boost above). A container that is going to start has done so
        # long before; one that is not is refused a minute later than it was, and the previous revision keeps
        # serving meanwhile.
        failure_threshold     = 24
        timeout_seconds       = 3
      }
      # Exports and uploads must outlive the instance that wrote them: a
      # download link is served by whichever instance answers, and an instance
      # scales to zero. Without this the files sat on the container's own disk.
      env {
        name  = "ESTIMATOR_STORAGE_DIR"
        value = "/gcs/storage"
      }
      volume_mounts {
        name       = "exports"
        mount_path = "/gcs/storage/exports"
      }
      volume_mounts {
        name       = "sdw-uploads"
        mount_path = "/gcs/storage/sdw-uploads"
      }
      env {
        name = "ESTIMATOR_DOWNLOAD_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.download_secret.secret_id
            version = "latest"
          }
        }
      }

      # ---- signing in, which this application now does itself (PLAN.md §12) ----
      env {
        name  = "ESTIMATOR_AUTH_MODE"
        value = var.auth_mode
      }
      # The origin Google redirects back to. From configuration, never from the
      # Host header: the redirect_uri is part of what Google checks, and a header
      # a caller supplies must not be able to choose where the round trip lands.
      env {
        name  = "ESTIMATOR_PUBLIC_URL"
        value = local.public_url
      }
      env {
        # the workspace owner, named where no one who signs in can change it
        name  = "ESTIMATOR_OWNER_EMAIL"
        value = var.owner_email
      }
      env {
        name  = "ESTIMATOR_OAUTH_CLIENT_ID"
        value = var.iap_client_id == null ? "" : trimspace(var.iap_client_id)
      }
      env {
        name = "ESTIMATOR_OAUTH_CLIENT_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.oauth_client_secret.secret_id
            version = "latest"
          }
        }
      }
      env {
        name = "ESTIMATOR_SESSION_SECRET"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.session_secret.secret_id
            version = "latest"
          }
        }
      }
    }
    volumes {
      name = "exports"
      gcs {
        bucket    = google_storage_bucket.buckets["exports"].name
        read_only = false
      }
    }
    volumes {
      name = "sdw-uploads"
      gcs {
        bucket    = google_storage_bucket.buckets["sdw-uploads"].name
        read_only = false
      }
    }
  }
}

# The OAuth client's secret, which the token exchange needs and which must never
# be a Terraform output, a container argument or a file in the repository. It is
# supplied as a variable from the environment's own gitignored terraform.tfvars
# and lands only here.
resource "google_secret_manager_secret" "oauth_client_secret" {
  project   = var.project_id
  secret_id = "estimator-oauth-client-secret"
  replication {
    auto {}
  }
}

resource "google_secret_manager_secret_version" "oauth_client_secret" {
  secret      = google_secret_manager_secret.oauth_client_secret.id
  secret_data = var.iap_client_secret == null ? "unset" : trimspace(var.iap_client_secret)
}

# The key this deployment's session cookies are signed with. Generated here and
# never seen by anyone: nothing needs to read it but the service. Rotating it
# signs everybody out at once, which is the only revocation a signed cookie has
# and is worth knowing before it is needed.
resource "google_secret_manager_secret" "session_secret" {
  project   = var.project_id
  secret_id = "estimator-session-secret"
  replication {
    auto {}
  }
}

resource "random_password" "session_secret" {
  length  = 64
  special = false
}

resource "google_secret_manager_secret_version" "session_secret" {
  secret      = google_secret_manager_secret.session_secret.id
  secret_data = random_password.session_secret.result
}

resource "google_secret_manager_secret_iam_member" "api_oauth_client_secret" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.oauth_client_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

resource "google_secret_manager_secret_iam_member" "api_session_secret" {
  project   = var.project_id
  secret_id = google_secret_manager_secret.session_secret.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = "serviceAccount:${google_service_account.api.email}"
}

# IAP calls Cloud Run as its own service agent, which does not exist in a
# project until it is asked for; without it every request fails with "The IAP
# service account is not provisioned"
resource "google_project_service_identity" "iap" {
  provider   = google-beta
  project    = var.project_id
  service    = "iap.googleapis.com"
  depends_on = [google_project_service.apis]
}

resource "google_cloud_run_v2_service_iam_member" "iap_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_project_service_identity.iap.email}"
}

data "google_project" "this" {
  project_id = var.project_id
}

# the HTTPS load balancer that fronts Cloud Run with IAP: only members of the
# Estimator Workspace group get past it (TRD-SEC-001/002)

resource "google_compute_region_network_endpoint_group" "api" {
  count                 = local.lb_count
  project               = var.project_id
  region                = var.region
  name                  = "estimator-neg"
  network_endpoint_type = "SERVERLESS"
  cloud_run {
    service = google_cloud_run_v2_service.api.name
  }
}

resource "google_compute_backend_service" "api" {
  count                 = local.lb_count
  project               = var.project_id
  name                  = "estimator-backend"
  protocol              = "HTTPS"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  backend {
    group = google_compute_region_network_endpoint_group.api[0].id
  }
  # THE PROXY IS OFF IN OAUTH MODE, WHICH IS THE POINT OF OAUTH MODE.
  #
  # The application signs people in itself and owns the session, so a proxy in
  # front would be a second sign-in nobody asked for — and it is precisely the
  # proxy's ownership of the session that made signing out land on Google and
  # signing in skip the address chooser (PLAN.md §12).
  #
  # Setting auth_mode = "iap" puts it back, with the same OAuth client, and the
  # application follows: config.auth_mode reads the same value through the
  # service's environment. That is the whole rollback.
  # ALWAYS PRESENT, WITH `enabled` AS THE SWITCH — never a block that appears and
  # disappears. An absent iap block does not turn IAP off: the provider reads it
  # as "not managed here" and leaves whatever is on the backend service alone.
  # v1.8.0's first apply learned that the hard way, producing no diff on this
  # resource at all while the member bindings below were destroyed — IAP still
  # in front, and nobody left who was allowed through it.
  iap {
    enabled = var.auth_mode == "iap"
    # trimmed: a client id pasted with trailing whitespace is accepted by the
    # API and then rejected at sign-in as "Error code 11"
    oauth2_client_id     = var.iap_client_id == null ? null : trimspace(var.iap_client_id)
    oauth2_client_secret = var.iap_client_secret == null ? null : trimspace(var.iap_client_secret)
  }
}

# A backend service without IAP presents no caller identity to Cloud Run, so the
# service must accept an anonymous invocation. In oauth mode that is not a
# concession, it is the design: the load balancer is a router, and the
# application is the gate. What bounds it:
#
#   1. With ingress_mode "load_balancer", ingress stays
#      INGRESS_TRAFFIC_INTERNAL_LOAD_BALANCER, so the run.app URL and the open
#      internet cannot reach the service — only a load balancer in this
#      project, and there is one. IN THE OTHER TWO MODES THIS BOUND IS GONE:
#      the service answers the internet directly, and 2 and 3 are the whole of
#      the gate. That is the trade ingress_mode names, and it is the reason
#      Production keeps the load balancer while the cheaper environments do not.
#   2. Every route under /api depends on identity.current_user, which requires
#      a session cookie this deployment signed and has not expired
#      (backend/app/session.py). A request without one gets 401 whatever reached
#      the service.
#   3. /auth/callback will not issue a session for an address that is not a
#      verified @zennify.com account, and will not act on a callback whose state
#      does not match the sign-in cookie that started it.
#
# The unauthenticated surface is therefore the welcome page, the bundle and the
# sign-in round trip — never data.
resource "google_cloud_run_v2_service_iam_member" "public_invoker" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_service.api.name
  role     = "roles/run.invoker"
  member   = "allUsers"
}

# ONE BACKEND, because there is nothing left to separate.
#
# v1.6.0 split this into a protected default and an unprotected front door,
# which was the only way to have an address the proxy was not sitting on. With
# the proxy gone the application decides what needs a session, path by path, and
# a second backend service would be two things to keep in step for no gain.
resource "google_compute_url_map" "api" {
  count           = local.lb_count
  project         = var.project_id
  name            = "estimator-lb"
  default_service = google_compute_backend_service.api[0].id
}

resource "google_compute_managed_ssl_certificate" "api" {
  count   = local.lb_count
  project = var.project_id
  # a managed certificate cannot be re-domained in place, and the proxy holds a
  # reference while it is in use: derive the name from the domain and create the
  # replacement before destroying the old one, so the proxy can switch over
  name = "estimator-cert-${substr(sha256(var.domain), 0, 8)}"
  managed {
    domains = [var.domain]
  }
  lifecycle {
    create_before_destroy = true
  }
}

resource "google_compute_target_https_proxy" "api" {
  count            = local.lb_count
  project          = var.project_id
  name             = "estimator-https"
  url_map          = google_compute_url_map.api[0].id
  ssl_certificates = [google_compute_managed_ssl_certificate.api[0].id]
}

resource "google_compute_global_address" "lb" {
  count   = local.lb_count
  project = var.project_id
  name    = "estimator-lb-ip"
}

resource "google_compute_global_forwarding_rule" "api" {
  count                 = local.lb_count
  project               = var.project_id
  name                  = "estimator-https-rule"
  load_balancing_scheme = "EXTERNAL_MANAGED"
  target                = google_compute_target_https_proxy.api[0].id
  ip_address            = google_compute_global_address.lb[0].id
  port_range            = "443"
}

# The same hostname and a managed certificate with no load balancer and no
# monthly charge (PLAN.md §21). The DNS records move from the load balancer's
# address to the ones Cloud Run publishes for this mapping, and the domain must
# already be verified for the project. If an apply refuses it — the region does
# not offer mappings — ingress_mode "run_url" is the fallback and costs nothing
# but the address people type.
resource "google_cloud_run_domain_mapping" "api" {
  count    = var.ingress_mode == "domain_mapping" ? 1 : 0
  project  = var.project_id
  location = var.region
  name     = var.domain
  metadata {
    namespace = var.project_id
  }
  spec {
    route_name = google_cloud_run_v2_service.api.name
  }
}

# Who the PROXY admits, and only in the mode where the proxy is in front. In
# oauth mode admission is the application's: any verified @zennify.com account
# signs in, and roles are granted inside the application by an Administrator
# (the product owner's decision, PLAN.md §12).
resource "google_iap_web_backend_service_iam_member" "estimator_users" {
  for_each            = var.auth_mode == "iap" && local.behind_lb ? toset(var.iap_members) : toset([])
  project             = var.project_id
  web_backend_service = one(google_compute_backend_service.api[*].name)
  role                = "roles/iap.httpsResourceAccessor"
  member              = each.value
}

# ---------------- jobs and their schedules ----------------

resource "google_cloud_run_v2_job" "jobs" {
  for_each = {
    # the sources bucket is mounted read-only; the sync job reads the same
    # files the bucket holds, exactly as it reads handoff/sources locally
    catalogue-sync   = ["python", "-m", "app.jobs.sync_catalogue", "/gcs/sources"]
    insight-nightly  = ["python", "-m", "app.jobs.insight_stats"]
    dataset-snapshot = ["python", "-m", "app.jobs.dataset_snapshot"]
    # the custom-scope scout on demand (PLAN.md §39). It has no schedule of its
    # own — the nightly runs it as its last step — but the console's "Run now"
    # could not run it in process here: the API's database user is a member of
    # estimator_app, not estimator_sync, so the SET ROLE was refused (the same
    # defect the catalogue sync had, app/modules/sync.py). Its entry point takes
    # the nightly's lock and writes its own register row.
    custom-scope-scout = ["python", "-m", "app.jobs.custom_scope_scout"]
  }
  project  = var.project_id
  location = var.region
  name     = "estimator-${each.key}"
  # Cloud Run reports a secret it cannot read as "not found", so the binding has
  # to exist before the job does — the same reason the service depends on
  # api_download_secret rather than only on the version.
  depends_on = [
    google_secret_manager_secret_version.dataset_pepper,
    google_secret_manager_secret_iam_member.jobs_dataset_pepper,
  ]
  # stateless and rebuilt from the image by the pipeline: it must stay
  # replaceable (the database keeps its deletion protection)
  deletion_protection = false

  template {
    template {
      service_account = google_service_account.jobs.email
      # EXPLICIT, BECAUSE CLOUD RUN'S DEFAULTS ARE NOT WHAT THESE JOBS WANT.
      # Unset, a job gets a 600s task timeout and THREE automatic retries. The
      # timeout is close: the catalogue sync stages the Pillar workbooks twice
      # and that measured ~60s against a 512 MiB ceiling at 223 MiB peak, with
      # the source files at 7.2 MB and growing. The retries are worse — these
      # jobs are not built to run concurrently (insight-nightly has no mutual
      # exclusion of its own), and a killed job never reaches register.finish,
      # so each silent retry opens another RUNNING row that nothing closes.
      # One bad night left four. The db_gate job below has always set both
      # explicitly, which is the tell that the defaults were never the intent.
      timeout     = "1800s"
      max_retries = 0
      vpc_access {
        network_interfaces {
          network    = google_compute_network.vpc.name
          subnetwork = google_compute_network.vpc.name
        }
        egress = "PRIVATE_RANGES_ONLY"
      }
      containers {
        image = var.image
        resources {
          limits = {
            cpu    = "1"
            memory = "1Gi"   # measured peak 223 MiB; 512 MiB left no headroom for a growing catalogue
          }
        }
        # args, not command: the image entrypoint must run first — it starts
        # the Cloud SQL Auth Proxy that serves the private-IP instance's socket
        args = each.value
        env {
          name  = "ESTIMATOR_ENV"
          value = var.environment
        }
        env {
          name  = "DATABASE_URL"
          value = "host=/cloudsql/${google_sql_database_instance.estimator.connection_name} dbname=estimator user=${google_sql_user.jobs.name} sslmode=disable"
        }
        env {
          name  = "CLOUDSQL_INSTANCE"
          value = google_sql_database_instance.estimator.connection_name
        }
        env {
          name  = "CLOUDSQL_AUTO_IAM"
          value = "1"
        }
        env {
          name  = "ESTIMATOR_STORAGE_DIR"
          value = "/gcs/storage"
        }
        # The dataset snapshot HMACs its owner column with this; the job refuses
        # to form an export without it (migration 0014, PLAN.md §25). Set on all
        # three jobs because they share one container definition; only
        # dataset-snapshot reads it.
        env {
          name = "ESTIMATOR_DATASET_PEPPER"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.dataset_pepper.secret_id
              version = "latest"
            }
          }
        }
        volume_mounts {
          name       = "sources"
          mount_path = "/gcs/sources"
        }
        volume_mounts {
          name       = "datasets"
          mount_path = "/gcs/storage/datasets"
        }
      }
      volumes {
        name = "sources"
        gcs {
          bucket    = google_storage_bucket.buckets["sources"].name
          read_only = true
        }
      }
      volumes {
        name = "datasets"
        gcs {
          bucket    = google_storage_bucket.buckets["datasets"].name
          read_only = false
        }
      }
    }
  }
}

# the migration pipeline as an in-VPC job (TRD-OPS-004): Cloud Build cannot
# reach the private-IP instance from its default pool, so the gate step
# executes this job instead. On an empty database it runs the whole pipeline —
# migrate, roles, IAM-user grants, seed, validation.sql, checker (the Phase 5
# gate, TRD-TST-007); on an initialised database it verifies migrations and
# re-applies roles, and never re-seeds. It authenticates as the built-in
# postgres user (the migration/seed identity, document 01 §13.3 step 7).
resource "google_cloud_run_v2_job" "db_gate" {
  project  = var.project_id
  location = var.region
  name     = "estimator-db-gate"
  depends_on = [
    google_secret_manager_secret_version.db_admin_password,
    google_secret_manager_secret_iam_member.gate_db_admin_password,
  ]
  # stateless and rebuilt from the image by the pipeline: it must stay
  # replaceable (the database keeps its deletion protection)
  deletion_protection = false

  template {
    template {
      service_account = google_service_account.jobs.email
      timeout         = "1800s"
      max_retries     = 0
      vpc_access {
        network_interfaces {
          network    = google_compute_network.vpc.name
          subnetwork = google_compute_network.vpc.name
        }
        egress = "PRIVATE_RANGES_ONLY"
      }
      containers {
        image = var.image
        # sh has no pipefail: a psql failure inside the tee pipe surfaces via
        # check_validation.py, which rejects any truncated or ERROR: output
        args = ["sh", "-c", <<-EOT
          set -e
          python db/migrate.py
          psql -v ON_ERROR_STOP=1 -f db/bootstrap/roles.sql
          psql -v ON_ERROR_STOP=1 \
            -c 'GRANT estimator_app TO "${google_sql_user.api.name}"' \
            -c 'GRANT estimator_sync TO "${google_sql_user.jobs.name}"'
          # the people in database_users: their level granted, every other
          # person's revoked — membership is exactly the map (PLAN.md §19.5)
          sh db/bootstrap/apply_db_users.sh
          # "Has the master ever been loaded here?", not "does it hold exactly
          # 387 items?". The count is not a seed marker: publishing a candidate
          # raises it and deleting a Scope Item lowers it, and on either the old
          # test the job re-ran the loader against a populated database, which
          # fails on the first duplicate key and stops the deploy. The loader
          # writes gsim.source_snapshot itself and nothing in the application
          # touches it, so it answers the question that was actually meant.
          python seed/verify_sources.py
          if [ "$(psql -tAc "SELECT count(*) FROM gsim.source_snapshot WHERE load_status = 'APPLIED'")" != "0" ]; then
            echo "the Global Scope Item Master has already been loaded here; not re-seeding"
          else
            python seed/extract_prototype_data.py
            python seed/load_backend.py
          fi
          # The offering layer (schema offering, migrations 0015 + 0016,
          # PLAN.md §33), whichever branch ran: idempotent. Reference rows go
          # in ON CONFLICT DO NOTHING; a reference decision is inserted where
          # the item has none, left alone where it is unchanged, replaced in
          # place where it is still an untouched PROPOSED reference row, and
          # where a person approved or edited it the loader writes one
          # PENDING row in offering.reference_change and changes nothing. It
          # ends on its own gates (rules_reproduce_reference, the two
          # integrity views empty) and fails the deploy if one does not hold.
          python seed/load_offering_map.py
          # The owner's amendments to the catalogue's offering matrix (PLAN.md
          # §45, migration 0024): governed rows from a checksummed source, ON
          # CONFLICT DO NOTHING, so a steward's later review is never overwritten.
          python seed/load_matrix_amendments.py
          # The version 2 rule set and rate card (PLAN.md §49, migration 0025): v2.0.0
          # from the Estimating Rule Model workbook and PSA-2026-10-16 from the rate card
          # export, both checksummed; idempotent, and it aborts on a changed source rather
          # than rewriting a published version.
          python seed/load_estimating_rules.py
          # Every editable estimate revision's library lines follow the mapping
          # of record the loader just asserted (PLAN.md §42): a decision
          # approved in bulk or replaced by the loader reaches the lines here,
          # not at the next header edit. Superseded revisions are not touched.
          python -m app.jobs.repair_line_resolutions
          # ... and the sync invariant holds: every editable line carries what the
          # rails show for its Scope Item (offering.v_line_sync_violations, 0023)
          n="$(psql -tAc "SELECT count(*) FROM offering.v_line_sync_violations")"
          if [ "$n" != "0" ]; then echo "ABORT: $n estimate line(s) disagree with the rails (offering.v_line_sync_violations)"; exit 1; fi
          # Re-assert the grounding, whichever branch ran. mapping.ground_provenance()
          # rewrites seeded rationales from the catalogue and returns a Platform
          # bridge the catalogue cannot corroborate to the review queue. It used
          # to run only when migration 0008 was applied, so a bulk seed approval
          # afterwards put the unverifiable bridges back to APPROVED and nothing
          # demoted them again — fourteen of them, on Development, until
          # 2026-09-07. Running it here closes that loop.
          #
          # Safe on every deploy because migration 0010 taught the demotion to
          # skip any bridge carrying a decision in the audit ledger: a bulk seed
          # approval leaves no audit trail and is re-asserted; a steward's
          # decision in Capability Mapping Review leaves one and is left alone.
          # A deploy asserts a rule about seeded data; it never overrules a person.
          psql -v ON_ERROR_STOP=1 -c "SELECT mapping.ground_provenance()"
          # Planner statistics, whichever branch ran: a freshly loaded database
          # has none, and the catalogue's sub-capability filter took 28 s
          # without them against 0.15 s with them. Cheap on a populated one.
          psql -v ON_ERROR_STOP=1 -c "ANALYZE"
          # The gate asserts the fresh-database pass list, so it applies only
          # while the database is still exactly what the seed made: no approvals
          # (stewards' decisions legitimately change the metrics) and a GSIM that
          # still holds the row count the snapshot recorded (a published or
          # deleted Scope Item legitimately changes the 387).
          # 2>&1: the three structural rejections and the one acceptance (an
          # hours override without a reason, PLAN.md §52.11) arrive as psql NOTICEs on
          # stderr, exactly as the Makefile captures them locally
          PRISTINE="$(psql -tAc "SELECT NOT EXISTS (SELECT 1 FROM mapping.platform_l3_link WHERE mapping_status = 'APPROVED') AND (SELECT count(*) FROM gsim.scope_item) = (SELECT max(row_count) FROM gsim.source_snapshot WHERE load_status = 'APPLIED')")"
          if [ "$PRISTINE" = "t" ]; then
            # The pepper, for the same reason the Makefile's validate target
            # supplies it: migration 0014 keys owner_hash with it, and a
            # session without it reads NULL there, which makes validation.sql's
            # last check answer NULL rather than true (PLAN.md §25.5). Not the
            # deployment's real pepper — this is a throwaway transaction that
            # ends in ROLLBACK, and the check only asks that the column be a
            # 64-character hash of something other than the address.
            PGOPTIONS="-c estimator.dataset_pepper=validation-gate-key" \
              psql -v ON_ERROR_STOP=1 -f handoff/database/validation.sql 2>&1 | tee /tmp/validation.txt
            python db/check_validation.py /tmp/validation.txt
            # the version 2 schema proofs (migration 0025, PLAN.md §49): one rolled-back
            # transaction, 8 checks true and 13 rejections raised, asserted the same way
            psql -v ON_ERROR_STOP=1 -f db/tests/v2_schema_tests.sql 2>&1 | tee /tmp/v2_schema_tests.txt
            python db/check_validation.py --v2 /tmp/v2_schema_tests.txt
          else
            echo "this database has been used (approvals, or Scope Items published or deleted); the fresh-database gate does not apply"
          fi
        EOT
        ]
        resources {
          limits = {
            cpu    = "1"
            memory = "2Gi"
          }
        }
        env {
          name  = "PGHOST"
          value = "/cloudsql/${google_sql_database_instance.estimator.connection_name}"
        }
        env {
          name  = "PGDATABASE"
          value = "estimator"
        }
        env {
          name  = "PGUSER"
          value = "postgres"
        }
        env {
          name = "PGPASSWORD"
          value_source {
            secret_key_ref {
              secret  = google_secret_manager_secret.db_admin_password.secret_id
              version = "latest"
            }
          }
        }
        # no CLOUDSQL_AUTO_IAM: this job authenticates with the postgres
        # password, so the proxy must pass the credential through untouched
        env {
          name  = "CLOUDSQL_INSTANCE"
          value = google_sql_database_instance.estimator.connection_name
        }
        env {
          name  = "ESTIMATOR_DB_USERS"
          value = local.database_users_spec
        }
      }
    }
  }
}

# The version 2 backfill (handoff_v2/docs/10 §6, BR-V2-43, TRD-V2-OPS-001/002): an
# on-demand job, run once per environment after the first version 2 deployment and
# never scheduled (no Cloud Scheduler entry, not in var.job_schedules):
#
#   gcloud run jobs execute estimator-recalculate-open --region REGION --wait \
#       --args=python,-m,app.jobs.recalculate_open,--reason,BACKFILL,--dry-run   # report, roll back
#   gcloud run jobs execute estimator-recalculate-open --region REGION --wait   # write
#
# It runs AS THE API'S IDENTITY because the command recalculates as estimator_app
# (`SET ROLE estimator_app`), which only the API's database user holds with the SET
# option. The gate job cannot do it: its postgres user created estimator_app in
# roles.sql and, on PostgreSQL 16, a role's non-superuser creator holds ADMIN on it
# but not SET; the scheduled jobs' user holds estimator_sync, which cannot write
# schema estimate (grant check G6). No grant changes for this job.
resource "google_cloud_run_v2_job" "recalculate_open" {
  project             = var.project_id
  location            = var.region
  name                = "estimator-recalculate-open"
  deletion_protection = false

  template {
    template {
      service_account = google_service_account.api.email
      # one transaction over every open revision; 500 measured at ~10 s (QA_REPORT §5)
      timeout     = "1800s"
      max_retries = 0
      vpc_access {
        network_interfaces {
          network    = google_compute_network.vpc.name
          subnetwork = google_compute_network.vpc.name
        }
        egress = "PRIVATE_RANGES_ONLY"
      }
      containers {
        image = var.image
        resources {
          limits = {
            cpu    = "1"
            memory = "1Gi"
          }
        }
        # args, not command: the image entrypoint starts the Cloud SQL Auth Proxy first
        args = ["python", "-m", "app.jobs.recalculate_open", "--reason", "BACKFILL"]
        env {
          name  = "ESTIMATOR_ENV"
          value = var.environment
        }
        env {
          name  = "DATABASE_URL"
          value = "host=/cloudsql/${google_sql_database_instance.estimator.connection_name} dbname=estimator user=${google_sql_user.api.name} sslmode=disable"
        }
        env {
          name  = "CLOUDSQL_INSTANCE"
          value = google_sql_database_instance.estimator.connection_name
        }
        env {
          name  = "CLOUDSQL_AUTO_IAM"
          value = "1"
        }
      }
    }
  }
}

resource "google_cloud_scheduler_job" "schedules" {
  # An empty schedule leaves a job unscheduled but still runnable on demand:
  # the dataset snapshot is Production-only by the application's own guard, so
  # scheduling it anywhere else only ever writes a failed run to the register.
  for_each  = { for name, cron in var.job_schedules : name => cron if cron != "" }
  project   = var.project_id
  region    = var.region
  name      = "estimator-${each.key}"
  schedule  = each.value
  time_zone = "Etc/UTC"

  http_target {
    http_method = "POST"
    uri         = "https://run.googleapis.com/v2/projects/${var.project_id}/locations/${var.region}/jobs/estimator-${each.key}:run"
    oauth_token {
      service_account_email = google_service_account.jobs.email
    }
  }
}

# scoped to the estimator's own jobs: a project-level grant would let this
# identity invoke every Cloud Run service in the project, which matters where
# the project hosts other applications
resource "google_cloud_run_v2_job_iam_member" "jobs_run_invoker" {
  for_each = google_cloud_run_v2_job.jobs
  project  = var.project_id
  location = var.region
  name     = each.value.name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.jobs.email}"
}

# The Reference Synchronisation screen's button executes the catalogue-sync job
# rather than synchronising in process: the API's database user is a member of
# estimator_app, not estimator_sync (TRD-SEC-004), and the image's copy of the
# Pillar files never changes — only the job, reading the sources bucket as the
# jobs account, can load a new release. run.invoker on this one job is the
# whole of what that needs.
resource "google_cloud_run_v2_job_iam_member" "api_runs_catalogue_sync" {
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.jobs["catalogue-sync"].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.api.email}"
}

# The console's Jobs screen runs the nightly statistics and the dataset
# snapshot on demand the same way (PLAN.md §19.3); each run lands in
# govern.job_run under the Administrator who pressed the button.
resource "google_cloud_run_v2_job_iam_member" "api_runs_console_jobs" {
  for_each = toset(["insight-nightly", "dataset-snapshot", "custom-scope-scout"])
  project  = var.project_id
  location = var.region
  name     = google_cloud_run_v2_job.jobs[each.key].name
  role     = "roles/run.invoker"
  member   = "serviceAccount:${google_service_account.api.email}"
}

# ---------------- office hours: stop the instance when nobody is using it ----------------
#
# The billing analysis (PLAN.md §19.6): the Development instance was 72% of the
# environment's cost at 12% CPU. A stopped Cloud SQL instance bills storage and
# backups only, so outside office hours Development is patched to
# activationPolicy NEVER and back to ALWAYS in the morning. Cloud Scheduler
# calls the Cloud SQL Admin API directly — no job, no container, no code —
# as an identity that may do exactly that and nothing else on the instance.
resource "google_service_account" "sql_schedule" {
  count        = var.sql_office_hours.enabled ? 1 : 0
  project      = var.project_id
  account_id   = "estimator-sql-schedule"
  display_name = "Estimator office-hours schedule for Cloud SQL"
}

resource "google_project_iam_member" "sql_schedule_editor" {
  count   = var.sql_office_hours.enabled ? 1 : 0
  project = var.project_id
  role    = "roles/cloudsql.editor" # instances.update, which the patch needs; no data access
  member  = "serviceAccount:${google_service_account.sql_schedule[0].email}"
}

resource "google_cloud_scheduler_job" "sql_office_hours" {
  for_each = {
    for k, v in {
      start = { schedule = var.sql_office_hours.start, policy = "ALWAYS" }
      stop  = { schedule = var.sql_office_hours.stop, policy = "NEVER" }
    } : k => v if var.sql_office_hours.enabled
  }
  project     = var.project_id
  region      = var.region
  name        = "estimator-sql-${each.key}"
  description = "Cloud SQL activation policy ${each.value.policy} (office hours, PLAN.md §19.6)"
  schedule    = each.value.schedule
  time_zone   = var.sql_office_hours.time_zone

  http_target {
    http_method = "PATCH"
    uri         = "https://sqladmin.googleapis.com/v1/projects/${var.project_id}/instances/${google_sql_database_instance.estimator.name}"
    body        = base64encode(jsonencode({ settings = { activationPolicy = each.value.policy } }))
    headers = {
      "Content-Type" = "application/json"
    }
    oauth_token {
      service_account_email = google_service_account.sql_schedule[0].email
      scope                 = "https://www.googleapis.com/auth/sqlservice.admin"
    }
  }
}

# ---------------- alerts: failed synchronisation runs and failed logins ----------------

resource "google_logging_metric" "failed_sync" {
  project = var.project_id
  name    = "estimator-failed-sync"
  filter  = "resource.type=\"cloud_run_job\" AND resource.labels.job_name=\"estimator-catalogue-sync\" AND severity>=ERROR"
}

resource "google_logging_metric" "failed_logins" {
  project = var.project_id
  name    = "estimator-failed-logins"
  filter  = "resource.type=\"cloud_run_revision\" AND resource.labels.service_name=\"estimator\" AND jsonPayload.code=\"NOT_AUTHENTICATED\""
}

resource "google_monitoring_alert_policy" "alerts" {
  # resource.type must be an exact match (Monitoring rejects negations) and
  # names the monitored resource each log-based metric draws from
  for_each = {
    failed-sync   = { metric = google_logging_metric.failed_sync.name, resource_type = "cloud_run_job" }
    failed-logins = { metric = google_logging_metric.failed_logins.name, resource_type = "cloud_run_revision" }
  }
  project      = var.project_id
  display_name = "Estimator ${each.key}"
  combiner     = "OR"
  conditions {
    display_name = each.key
    condition_threshold {
      filter          = "metric.type=\"logging.googleapis.com/user/${each.value.metric}\" AND resource.type=\"${each.value.resource_type}\""
      comparison      = "COMPARISON_GT"
      threshold_value = 0
      duration        = "0s"
      aggregations {
        alignment_period   = "300s"
        per_series_aligner = "ALIGN_SUM"
      }
    }
  }
  notification_channels = var.alert_notification_channels
}
