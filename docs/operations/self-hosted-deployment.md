# StockPulse Pro — Self-Hosted Deployment Guide (Dell Home Server)

This guide matches the existing Dell home server deployment (Intel Core i5-2450M, 2 cores / 4 threads, 9.6 GiB usable RAM, 240 GB SSD) using Docker Compose, **PostgreSQL 18.7**, **Redis 7.4**, Cloudflare Tunnel, Inngest cloud workflows, and GHCR images — **from the exact same codebase** as Railway cloud deployments.

> **Never commit `.env`, API keys, tokens, or database credentials to Git.**  
> **Never run `docker compose down -v` or delete/recreate existing database volumes.**

---

## 1. Provider-Aware Environment Configuration

Add these variables to your server's `.env` (staging values shown — keep workers and Inngest **disabled** during staging):

```dotenv
# Deployment mode (cloud | self_hosted | hybrid)
HOSTING_PROVIDER=self_hosted
DATABASE_PROVIDER=local
REDIS_PROVIDER=local

# Existing local PostgreSQL 18.7 & password-protected Redis 7.4
POSTGRES_PASSWORD=<existing-strong-password>
REDIS_PASSWORD=<existing-strong-redis-password>
DATABASE_URL=postgresql://stockpulse:${POSTGRES_PASSWORD}@postgres:5432/stockpulse
REDIS_URL=redis://:${REDIS_PASSWORD}@redis:6379/0
REDIS_ENABLED=true

# Staging safety: keep trading workers & Inngest DISABLED until cutover approval
STOCKPULSE_DISABLE_WORKERS=1
INNGEST_ENABLED=false
INNGEST_TARGET_EXECUTIONS_LIMIT=10000
INNGEST_WORKFLOW_RESOURCE_MONITORING_ENABLED=true
INNGEST_WORKFLOW_MAINTENANCE_ENABLED=true
SCHEDULER_OWNER_RESOURCE_MONITORING=legacy
SCHEDULER_OWNER_MAINTENANCE=legacy

# Local infrastructure monitoring thresholds (defaults shown)
LOCAL_METRICS_INTERVAL_SECONDS=15
LOCAL_METRICS_STALE_SECONDS=60
LOCAL_DISK_PATH=/app/data
LOCAL_RAM_WARNING_PCT=75
LOCAL_RAM_CRITICAL_PCT=90
LOCAL_CPU_WARNING_PCT=70
LOCAL_CPU_CRITICAL_PCT=90
LOCAL_CPU_SUSTAINED_SAMPLES=3
LOCAL_RECOVERY_WINDOW_SECONDS=60
LOCAL_TEMP_WARNING_C=75
LOCAL_TEMP_CRITICAL_C=85
LOCAL_DISK_WARNING_PCT=75
LOCAL_DISK_CRITICAL_PCT=90
LOCAL_REDIS_MEM_WARNING_PCT=70
LOCAL_REDIS_MEM_CRITICAL_PCT=90
LOCAL_PG_CONN_WARNING_PCT=70
LOCAL_PG_CONN_CRITICAL_PCT=90

APP_API_KEY=<strong-random-operator-key>
```

### Hybrid Mode Support
Providers are validated independently (invalid values fail fast at startup with `ProviderConfigError`):
- **Cloud (Railway default when unset):** `HOSTING_PROVIDER=railway`, `DATABASE_PROVIDER=neon`, `REDIS_PROVIDER=upstash`
- **Full self-hosted (Dell):** `HOSTING_PROVIDER=self_hosted`, `DATABASE_PROVIDER=local`, `REDIS_PROVIDER=local`
- **Hybrid:** e.g., `HOSTING_PROVIDER=self_hosted`, `DATABASE_PROVIDER=neon`, `REDIS_PROVIDER=local`

---

## 2. Docker Compose Configuration (Existing Dell Layout)

> Preserve existing `postgres_data` and `redis_data` volumes and `./data:/app/data` storage. Do not recreate volumes.

```yaml
services:
  postgres:
    image: postgres:18.7
    restart: unless-stopped
    environment:
      POSTGRES_DB: stockpulse
      POSTGRES_USER: stockpulse
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    command:
      - postgres
      - -c
      - shared_buffers=512MB
      - -c
      - work_mem=8MB
      - -c
      - max_connections=50
    volumes:
      - postgres_data:/var/lib/postgresql
    mem_limit: 2g
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U stockpulse -d stockpulse"]
      interval: 15s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7.4-alpine
    restart: unless-stopped
    command:
      - redis-server
      - --requirepass
      - ${REDIS_PASSWORD}
      - --appendonly
      - "yes"
      - --maxmemory
      - 256mb
      - --maxmemory-policy
      - noeviction
    volumes:
      - redis_data:/data
    mem_limit: 512m
    healthcheck:
      test: ["CMD-SHELL", "redis-cli -a ${REDIS_PASSWORD} --no-auth-warning ping | grep -q PONG"]
      interval: 15s
      timeout: 5s
      retries: 5

  app:
    image: ghcr.io/ketulgohil/stockpuls-pro:${APP_IMAGE_TAG:-latest}
    restart: unless-stopped
    env_file: .env
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    ports:
      - "127.0.0.1:8000:8000"
    volumes:
      - ./data:/app/data
    mem_limit: 3g
    cpus: "3.0"
    healthcheck:
      test:
        - CMD
        - python
        - -c
        - "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).read()"
      interval: 30s
      timeout: 5s
      retries: 3

  cloudflared:
    image: cloudflare/cloudflared:latest
    restart: unless-stopped
    command: tunnel --no-autoupdate run --token ${CLOUDFLARE_TUNNEL_TOKEN}
    depends_on:
      - app
    mem_limit: 256m

volumes:
  postgres_data:
    external: false
  redis_data:
    external: false
```

- **No `curl` assumption:** App healthcheck uses Python stdlib `urllib.request`.
- **No privileged mode or Docker socket:** Local monitor reads `/sys/fs/cgroup` (CPU & memory), `/proc/stat`, `/proc/meminfo`, `/sys/class/thermal`, and `shutil.disk_usage('/app/data')`.
- **Local monitoring operates even when `STOCKPULSE_DISABLE_WORKERS=1`.**

---

## 3. Backups, Encryption & Off-Device Sync

### Daily Encrypted Database Backup
```bash
# /etc/cron.d/stockpulse-backup (daily at 02:30 IST)
set -euo pipefail
STAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR=/var/backups/stockpulse
mkdir -p "$BACKUP_DIR"

# 1. Dump PostgreSQL custom format
docker compose exec -T postgres pg_dump -U stockpulse -Fc stockpulse \
  > "$BACKUP_DIR/stockpulse_${STAMP}.dump"

# 2. Encrypt dump before off-device upload (example using age)
age -r "$BACKUP_AGE_PUBLIC_KEY" -o "$BACKUP_DIR/stockpulse_${STAMP}.dump.age" \
  "$BACKUP_DIR/stockpulse_${STAMP}.dump"
rm -f "$BACKUP_DIR/stockpulse_${STAMP}.dump"

# 3. Also back up ./data recovery snapshots & execution-block markers
tar -czf - ./data | age -r "$BACKUP_AGE_PUBLIC_KEY" -o "$BACKUP_DIR/app_data_${STAMP}.tar.gz.age"

# 4. Sync encrypted archives off-device (example using rclone)
rclone copy "$BACKUP_DIR" "remote-encrypted:stockpulse-backups" --include "*.age"

# 5. Retain 14 days locally
find "$BACKUP_DIR" -name "*.age" -mtime +14 -delete
```

### Restore & Reconciliation Check
```bash
# Decrypt and restore into a disposable database first when verifying backups
age -d -i "$BACKUP_AGE_PRIVATE_KEY" stockpulse_YYYYMMDD.dump.age > /tmp/restore.dump
pg_restore -U stockpulse -d stockpulse --clean --if-exists /tmp/restore.dump
rm -f /tmp/restore.dump

# Confirm Alembic revision (expected: a9f3e21b4c8d)
docker compose exec app python -m alembic current
```

---

## 4. Cloudflare Tunnel & Inngest

1. Route your Cloudflare Tunnel hostname to `http://app:8000` (keep port `8000` bound to `127.0.0.1`).
2. Keep `INNGEST_ENABLED=false` during staging. After production cutover approval, sync `https://<your-domain>/api/inngest` and enable only approved workflows (`resource_monitoring`, `maintenance`).

---

## 5. Safe Cutover, Execution Suspension & Rollback

### Single Active Production Worker Ownership
**Never run active background workers on both Railway and Dell at the same time.**

1. Deploy Dell with `STOCKPULSE_DISABLE_WORKERS=1` and `INNGEST_ENABLED=false`.
2. Verify `/health`, `/ready`, and `GET /api/resources/status` (with `X-API-Key`):
   - `deployment.mode == "self_hosted"`
   - `local_resources` actively updating even with `STOCKPULSE_DISABLE_WORKERS=1`
   - `policy.states.neon_transfer == "not_applicable"`
   - `policy.states.upstash_redis == "not_applicable"`
   - `policy.states.railway == "not_applicable"`
3. Confirm database revision matches `a9f3e21b4c8d` and paper positions/balances reconcile against committed PostgreSQL records.
4. Disable Railway workers (`STOCKPULSE_DISABLE_WORKERS=1` or scale down Railway) **before** enabling Dell workers (`STOCKPULSE_DISABLE_WORKERS=0`).
5. Preserve any `.execution-block` suspension markers inside `./data`. Never delete suspension markers automatically — if paper trading is suspended, run explicit operator reconciliation:
   - `POST /api/upstox/paper/reconcile-resume` (manual desk)
   - `POST /api/paper-trading/auto-trial/reconcile-resume` (auto trial desk)
6. **Rollback:**
   - Set `STOCKPULSE_DISABLE_WORKERS=1` on Dell and restart only the `app` container (`docker compose up -d --no-deps app`). Never touch `postgres_data` or `redis_data`.
   - Re-enable Railway workers only after verifying Dell workers have stopped.
   - Switch Cloudflare/DNS back to Railway.
