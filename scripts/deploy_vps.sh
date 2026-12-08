#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${VPS_APP_DIR:-$HOME/dino-x}"
APP_DIR="${APP_DIR/#\~/$HOME}"
BRANCH="${DEPLOY_BRANCH:-main}"
export FRONTEND_PORT="${FRONTEND_PORT:-8080}"
DOMAIN_HEALTH_URL="${DOMAIN_HEALTH_URL:-https://timlai.io.vn/api/categories}"
REBUILD_AI="${REBUILD_AI:-false}"
RUN_MIGRATIONS="${RUN_MIGRATIONS:-true}"

echo "==> [1/6] Checking VPS repository and environment at $APP_DIR..."
if [ ! -d "$APP_DIR/.git" ]; then
  echo "ERROR: Git repository not found at $APP_DIR" >&2
  exit 1
fi
cd "$APP_DIR"

if [ ! -f "backend/.env" ]; then
  echo "ERROR: Missing $APP_DIR/backend/.env. Refusing to deploy without production secrets." >&2
  exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
  echo "ERROR: 'docker compose' is unavailable or permission denied for current user $(whoami)." >&2
  exit 1
fi

echo "==> [2/6] Pulling latest $BRANCH from origin..."
PREV_SHA="$(git rev-parse HEAD)"
git fetch --prune origin "$BRANCH"
git checkout "$BRANCH"
git reset --hard "origin/$BRANCH"
NEW_SHA="$(git rev-parse HEAD)"
echo "    Deployed commit range: ${PREV_SHA:0:7} -> ${NEW_SHA:0:7}"

echo "==> [3/6] Computing services to rebuild..."
declare -A BUILD_MAP=()

if [ "$PREV_SHA" = "$NEW_SHA" ]; then
  BUILD_MAP[backend]=1
  BUILD_MAP[worker]=1
  BUILD_MAP[frontend]=1
else
  CHANGED_FILES="$(git diff --name-only "$PREV_SHA" "$NEW_SHA")"
  while IFS= read -r file; do
    [ -z "$file" ] && continue
    case "$file" in
      backend/gdino_service/*)
        BUILD_MAP[gdino]=1
        ;;
      backend/ocr_service/*)
        BUILD_MAP[ocr]=1
        ;;
      backend/*)
        BUILD_MAP[backend]=1
        BUILD_MAP[worker]=1
        ;;
      frontend/*)
        BUILD_MAP[frontend]=1
        ;;
      docker-compose.yml)
        BUILD_MAP[backend]=1
        BUILD_MAP[worker]=1
        BUILD_MAP[frontend]=1
        ;;
    esac
  done <<< "$CHANGED_FILES"
fi

if [ "$REBUILD_AI" = "true" ]; then
  BUILD_MAP[gdino]=1
  BUILD_MAP[ocr]=1
fi

BUILD_SERVICES=()
for svc in gdino ocr backend worker frontend; do
  if [ "${BUILD_MAP[$svc]:-0}" = "1" ]; then
    BUILD_SERVICES+=("$svc")
  fi
done

if [ "${#BUILD_SERVICES[@]}" -gt 0 ]; then
  echo "    Building changed services: ${BUILD_SERVICES[*]}"
  docker compose build "${BUILD_SERVICES[@]}"
else
  echo "    No container image rebuild required for this commit."
fi

echo "==> [4/6] Starting stack with FRONTEND_PORT=$FRONTEND_PORT..."
docker compose up -d --remove-orphans

echo "    Waiting for timlai_backend to become healthy..."
BACKEND_READY=false
for _ in $(seq 1 30); do
  HEALTH="$(docker inspect --format='{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' timlai_backend 2>/dev/null || echo "missing")"
  if [ "$HEALTH" = "healthy" ]; then
    BACKEND_READY=true
    break
  fi
  sleep 3
done

if [ "$BACKEND_READY" != "true" ]; then
  echo "ERROR: timlai_backend did not become healthy in time (last state: ${HEALTH:-unknown})." >&2
  docker compose ps >&2 || true
  docker compose logs --tail=80 backend worker >&2 || true
  exit 1
fi

if [ "$RUN_MIGRATIONS" = "true" ]; then
  echo "==> [5/6] Running Alembic database migrations..."
  docker compose exec -T backend alembic upgrade head
else
  echo "==> [5/6] Skipping Alembic migrations (RUN_MIGRATIONS=$RUN_MIGRATIONS)."
fi

echo "==> [6/6] Running post-deploy smoke tests..."
LOCAL_URL="http://127.0.0.1:${FRONTEND_PORT}/api/categories"
SMOKE_OK=false
for _ in $(seq 1 15); do
  if curl -fsS --max-time 10 "$LOCAL_URL" >/dev/null 2>&1; then
    if [ -z "$DOMAIN_HEALTH_URL" ] || curl -fsS --max-time 15 "$DOMAIN_HEALTH_URL" >/dev/null 2>&1; then
      SMOKE_OK=true
      break
    fi
  fi
  sleep 4
done

if [ "$SMOKE_OK" != "true" ]; then
  echo "ERROR: Post-deploy smoke test failed ($LOCAL_URL / $DOMAIN_HEALTH_URL)." >&2
  docker compose ps >&2 || true
  docker compose logs --tail=80 backend worker frontend >&2 || true
  exit 1
fi

echo "    Pruning dangling Docker images..."
docker image prune -f >/dev/null 2>&1 || true

echo "==> Deploy completed cleanly at ${NEW_SHA:0:7}!"
