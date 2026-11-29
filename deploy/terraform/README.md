# Terraform — one-command GCP deployment

Provisions a complete CogniReach environment on a single Compute Engine VM:

- static external IP
- firewall rules (80/443 public, 22 restricted)
- Ubuntu 24.04 VM (e2-standard-2, 50 GB SSD by default)
- cloud-init first boot: Docker → firewall → clone repo → write env → `deploy.sh`
- optional Cloud DNS A records for `app.`/`api.` domains

## Usage

```bash
gcloud auth application-default login        # or use a service account
cd deploy/terraform
cp terraform.tfvars.example terraform.tfvars # fill in (secrets included)
terraform init
terraform apply
```

`terraform apply` finishes in ~1 min; the VM then spends ~5–10 min building
images on first boot. Watch progress:

```bash
gcloud compute ssh cognireach-prod --zone=us-central1-a
sudo tail -f /var/log/cognireach-deploy.log
```

When it completes: `https://app.<domain>` is live.

## Security notes

- `backend_env_content` and `postgres_password` land in the instance's
  `user-data` metadata — readable by anyone with `compute.instances.get` on
  the project. For a solo project that's acceptable; for a team, either
  lock IAM down, or set `backend_env_content = ""`, SSH in, write
  `/opt/cognireach/backend/.env` yourself, and re-run `deploy.sh`.
- If `backend_env_content` is empty the deploy script fails its preflight —
  that's intended; fill `backend/.env` on the VM and re-run it.
- Restrict `ssh_source_ranges` to your own IP for production.
- `.tfvars` and `.tfstate` contain secrets — never commit them.

## After apply

```bash
terraform output external_ip   # if DNS is managed elsewhere, point A records here
```

Then the usual post-deploy checklist in `../README.md` (Stripe webhook,
first tenant signup).
