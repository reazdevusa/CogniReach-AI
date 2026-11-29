output "external_ip" {
  description = "Static IP — point app./api. A records here if DNS isn't in Cloud DNS"
  value       = google_compute_address.cognireach.address
}

output "app_url" {
  value = "https://${var.app_domain}"
}

output "api_url" {
  value = "https://${var.api_domain}"
}

output "ssh_command" {
  value = "gcloud compute ssh ${var.instance_name} --zone=${var.zone} --project=${var.project_id}"
}

output "deploy_log_hint" {
  value = "First boot takes ~5-10 min (image builds). Watch: tail -f /var/log/cognireach-deploy.log"
}
