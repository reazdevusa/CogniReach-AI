# CogniReach AI — one-command GCE deployment.
# Provisions: static IP, firewall (80/443/22), e2 VM, and cloud-init that
# installs Docker, clones the repo, writes env files, runs deploy/deploy.sh.
#
#   cp terraform.tfvars.example terraform.tfvars   # fill in
#   terraform init && terraform apply
#
terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.40"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# --- static external IP (survives VM recreation) ---
resource "google_compute_address" "cognireach" {
  name   = "cognireach-ip"
  region = var.region
}

# --- firewall ---
resource "google_compute_firewall" "web" {
  name    = "cognireach-web"
  network = var.network
  allow {
    protocol = "tcp"
    ports    = ["80", "443"]
  }
  source_ranges = ["0.0.0.0/0"]
  target_tags   = ["cognireach"]
}

resource "google_compute_firewall" "ssh" {
  name    = "cognireach-ssh"
  network = var.network
  allow {
    protocol = "tcp"
    ports    = ["22"]
  }
  source_ranges = var.ssh_source_ranges
  target_tags   = ["cognireach"]
}

# --- the VM ---
resource "google_compute_instance" "cognireach" {
  name         = var.instance_name
  machine_type = var.machine_type
  zone         = var.zone
  tags         = ["cognireach"]

  boot_disk {
    initialize_params {
      image = "ubuntu-os-cloud/ubuntu-2404-lts-amd64"
      size  = var.disk_size_gb
      type  = "pd-ssd"
    }
  }

  network_interface {
    network = var.network
    access_config {
      nat_ip = google_compute_address.cognireach.address
    }
  }

  metadata = merge(
    {
      # Ubuntu images run cloud-init on this key.
      user-data = templatefile("${path.module}/cloud-init.yaml.tftpl", {
        repo_url             = var.repo_url
        app_domain           = var.app_domain
        api_domain           = var.api_domain
        postgres_password    = var.postgres_password
        backend_env_b64      = base64encode(var.backend_env_content)
      })
    },
    var.ssh_public_key != "" ? { "ssh-keys" = "${var.ssh_user}:${var.ssh_public_key}" } : {},
  )

  allow_stopping_for_update = true
}

# --- optional: Cloud DNS records (only when your domain lives in Cloud DNS) ---
resource "google_dns_record_set" "app" {
  count        = var.dns_managed_zone != "" ? 1 : 0
  name         = "${var.app_domain}."
  managed_zone = var.dns_managed_zone
  type         = "A"
  ttl          = 300
  rrdatas      = [google_compute_address.cognireach.address]
}

resource "google_dns_record_set" "api" {
  count        = var.dns_managed_zone != "" ? 1 : 0
  name         = "${var.api_domain}."
  managed_zone = var.dns_managed_zone
  type         = "A"
  ttl          = 300
  rrdatas      = [google_compute_address.cognireach.address]
}
