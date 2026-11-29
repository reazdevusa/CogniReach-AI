#!/usr/bin/env bash
# CogniReach AI — one-command VPS bootstrap (Ubuntu 22.04/24.04, Debian 12).
#
#   curl -fsSL https://get.docker.com | sh          # if Docker is missing
#   git clone <your-repo> cognireach && cd cognireach
#   cp deploy/.env.prod.example .env && $EDITOR .env
#   cp backend/.env.example backend/.env && $EDITOR backend/.env
#   bash deploy/deploy.sh
#
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== CogniReach production deploy ==="

# --- preflight ---
command -v docker >/dev/null || { echo "ERROR: docker not installed"; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "ERROR: docker compose plugin missing"; exit 1; }
[ -f .env ] || { echo "ERROR: copy deploy/.env.prod.example to .env and fill it in"; exit 1; }
[ -f backend/.env ] || { echo "ERROR: copy backend/.env.example to backend/.env and fill it in"; exit 1; }

# Sanity: placeholders must be replaced.
if grep -q "change-me" .env; then
  echo "ERROR: .env still contains placeholder values — edit it first."; exit 1
fi
for key in SECRET_KEY OPENAI_API_KEY; do
  grep -q "^${key}=$\|^${key}=\"*$\|^${key}='\''*$" backend/.env && {
    echo "WARN: backend/.env -> ${key} looks empty"; }
done

# --- build & up ---
echo "-> building images (first run takes a few minutes)"
docker compose -f docker-compose.prod.yml build

echo "-> starting stack (migrate runs first; api waits for it)"
docker compose -f docker-compose.prod.yml up -d

echo "-> waiting for API health"
for i in $(seq 1 30); do
  if docker compose -f docker-compose.prod.yml exec -T api \
       python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/healthz')" 2>/dev/null; then
    echo "   api healthy"; break
  fi
  [ "$i" -eq 30 ] && { echo "ERROR: api never became healthy — check: docker compose -f docker-compose.prod.yml logs api"; exit 1; }
  sleep 3
done

# --- summary ---
set -a; . ./.env; set +a
echo ""
echo "=== CogniReach is live ==="
echo "  App:      https://${APP_DOMAIN}"
echo "  API:      https://${API_DOMAIN}/api/docs"
echo "  Health:   https://${API_DOMAIN}/healthz"
echo ""
echo "Post-deploy checklist:"
echo "  1. Register the Stripe webhook:  https://${API_DOMAIN}/api/v1/webhooks/stripe"
echo "     (Stripe dashboard -> Developers -> Webhooks; set STRIPE_WEBHOOK_SECRET in backend/.env)"
echo "  2. Smoke test: curl https://${API_DOMAIN}/healthz"
echo "  3. First login: https://${APP_DOMAIN} -> sign up (first tenant)"
echo "  4. Logs:  docker compose -f docker-compose.prod.yml logs -f api worker beat"
echo "  5. Backup Postgres: docker compose -f docker-compose.prod.yml exec postgres \\"
echo "       pg_dump -U cognireach cognireach | gzip > backup-\$(date +%F).sql.gz"
