# CogniReach AI — production deployment

Single-VPS deployment via Docker Compose + Caddy (automatic HTTPS).
Target: any $10–20 Linux VPS (Ubuntu 22.04/24.04, Debian 12), ≥2 GB RAM,
≥20 GB disk.

## 1. Provision a server

**GCP one-command path**: [`deploy/terraform/`](terraform/) provisions the
VM + static IP + firewall + DNS and runs `deploy.sh` automatically via
cloud-init — `terraform apply` is the whole deploy.

**Manual path** (any VPS at Hetzner / DigitalOcean / Vultr / OVH / GCE):
create the VM, then point DNS:

| Record | Name              | Value      |
|--------|-------------------|------------|
| A      | `app.<domain>`    | server IP  |
| A      | `api.<domain>`    | server IP  |

## 2. Bootstrap

```bash
ssh root@<server>
apt update && apt install -y git
curl -fsSL https://get.docker.com | sh

git clone <your-repo-url> cognireach && cd cognireach

cp deploy/.env.prod.example .env          # domains + POSTGRES_PASSWORD
cp backend/.env.example backend/.env      # SECRET_KEY, OPENAI_API_KEY, STRIPE_*, providers
nano .env && nano backend/.env

bash deploy/deploy.sh
```

The script builds images, runs `alembic upgrade head` (one-shot `migrate`
service), starts api/worker/beat/frontend behind Caddy, and waits for the
API health check. Caddy provisions Let's Encrypt certs automatically —
just make sure DNS resolves before first `up`, or cert issuance will retry
until it does.

## 3. Post-deploy

- **Stripe webhook**: register `https://api.<domain>/api/v1/webhooks/stripe`
  in the Stripe dashboard → set `STRIPE_WEBHOOK_SECRET` in `backend/.env`
  → `docker compose -f docker-compose.prod.yml up -d` (env reload).
  The Stripe CLI listener used in dev is *not* needed in prod.
- **Register your first tenant**: `https://app.<domain>` → sign up.
- **Tracking domain per tenant**: tenant sets `tracking_domain` in settings
  and CNAMEs it to `api.<domain>`. For automatic certs on arbitrary tenant
  domains, enable the commented `on_demand` block in `deploy/Caddyfile`.

## Operations

```bash
docker compose -f docker-compose.prod.yml logs -f api worker beat   # tail logs
docker compose -f docker-compose.prod.yml up -d --build             # redeploy after git pull
docker compose -f docker-compose.prod.yml ps                        # service status

# Postgres backup (schedule via cron):
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U cognireach cognireach | gzip > backup-$(date +%F).sql.gz
```

## What about Terraform?

Terraform provisions **cloud infrastructure** (VPCs, VMs, managed
databases, DNS records) — it's not an app-deployment tool. For this
single-VPS setup, `deploy.sh` already gives you the one-command deploy;
Terraform would add a toolchain without buying you anything.

Terraform becomes worth it when you outgrow one box, e.g.:

- managed Postgres (RDS/Cloud SQL) + managed Redis + S3 backups
- separate worker nodes, autoscaling, load balancer
- staging + production environments that must stay identical
- multi-region for global deliverability

At that point the natural target is ECS/Fargate or GKE with Terraform
managing the surrounding infra. The compose file here remains your local
and small-prod path either way.

## Security checklist before real customers

- [ ] `SECRET_KEY` in `backend/.env` is a fresh 64-char random string
- [ ] `POSTGRES_PASSWORD` in root `.env` is strong and unique
- [ ] Stripe **live** keys (not `sk_test_*`) + live webhook secret
- [ ] `ufw` or cloud firewall: only 22/80/443 open (compose already
      publishes only 80/443 — Postgres/Redis/Qdrant are internal-only)
- [ ] Postgres backups scheduled (cron + off-box copy)
- [ ] Privacy policy + terms linked in the app footer
