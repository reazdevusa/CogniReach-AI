variable "project_id" {
  description = "GCP project ID"
  type        = string
}

variable "region" {
  description = "GCP region"
  type        = string
  default     = "us-central1"
}

variable "zone" {
  description = "GCP zone"
  type        = string
  default     = "us-central1-a"
}

variable "network" {
  description = "VPC network name"
  type        = string
  default     = "default"
}

variable "instance_name" {
  type    = string
  default = "cognireach-prod"
}

variable "machine_type" {
  description = "e2-standard-2 (8GB) is the floor — Postgres+Redis+Qdrant+worker share it"
  type        = string
  default     = "e2-standard-2"
}

variable "disk_size_gb" {
  type    = number
  default = 50
}

variable "repo_url" {
  description = "Git URL to clone on the VM. For private repos use https://<token>@github.com/org/repo.git"
  type        = string
}

variable "app_domain" {
  description = "Dashboard hostname, e.g. app.example.com"
  type        = string
}

variable "api_domain" {
  description = "API hostname, e.g. api.example.com"
  type        = string
}

variable "postgres_password" {
  description = "Postgres password written into the compose .env"
  type        = string
  sensitive   = true
}

variable "backend_env_content" {
  description = "Full contents of backend/.env (SECRET_KEY, OPENAI_API_KEY, STRIPE_*, provider keys). Rendered verbatim onto the VM."
  type        = string
  sensitive   = true
}

variable "dns_managed_zone" {
  description = "Cloud DNS managed zone name to auto-create A records in. Leave empty if DNS is managed elsewhere (you'll add A records manually)."
  type        = string
  default     = ""
}

variable "ssh_user" {
  type    = string
  default = "deploy"
}

variable "ssh_public_key" {
  description = "SSH public key to install (optional — gcloud ssh works without it)"
  type        = string
  default     = ""
}

variable "ssh_source_ranges" {
  description = "CIDRs allowed to SSH. Restrict to your IP for production."
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
