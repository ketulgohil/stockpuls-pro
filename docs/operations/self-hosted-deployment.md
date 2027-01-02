# StockPulse Pro — Self-Hosted Deployment Guide (Dell Home Server)

This guide covers running StockPulse Pro v5.0.0 on a self-hosted Linux server (Intel Core i5-2450M, 2 cores / 4 threads, 9.6 GiB usable RAM, 240 GB SSD) using Docker Compose, PostgreSQL 18.7, Redis 7.4, Cloudflare Tunnel, Inngest cloud workflows, and GHCR images — **using the exact same codebase and branch** as Railway cloud deployments.

> **Never commit `.env`, API keys, tokens, or database credentials to Git.**

---

## 1. Provider-Aware Configuration

Add these variables to your server's `.env`:

```dotenv
# Deployment mode (cloud | self_hosted | hybrid)
HOSTING_PROVIDER=self_hosted
DATABASE_PROVIDER=local
REDIS_PROVIDER=local

# Local PostgreSQL 18.7 & Redis 7.4 (never use Upstash/Neon URLs in local mode)
DATABASE_URL=postgresql://stockpulse:<strong-password>@postgres:5432/stockpulse
REDIS_URL=redis://redis:6379/0
REDIS_ENABLED=true

# Optional: Inngest cloud workflows (keep false until ready)
INNGEST_ENABLED=false
INNGEST_TARGET_EXECUTIONS_LIMIT=10000
INNGEST_WORKFLOW_RESOURCE_MONITORING_ENABLED=true
INNGEST_WORKFLOW_MAINTENANCE_ENABLED=true
SCHEDULER_OWNER_RESOURCE_MONITORING=legacy
SCHEDULER_OWNER_MAINTENANCE=legacy

# Local resource thresholds (defaults shown)
LOCAL_METRICS_INTERVAL_SECONDS=15
LOCAL_METRICS_STALE_SECONDS=60
LOCAL_DISK_PATH=/app/data
LOCAL_RAM_WARNING_PCT=75
LOCAL_RAM_CRITICAL_PCT=90
LOCAL_CPU_WARNING_PCT=70
LOCAL_CPU_CRITICAL_PCT=90
LOCAL_TEMP_WARNING_C=75
LOCAL_TEMP_CRITICAL_C=85
LOCAL_DISK_WARNING_PCT=75
LOCAL_DISK_CRITICAL_PCT=90
LOCAL_REDIS_MEM_WARNING_PCT=70
LOCAL_REDIS_MEM_CRITICAL_PCT=90
LOCAL_PG_CONN_WARNING_PCT=70
LOCAL_PG_CONN_CRITICAL_PCT=90

# Safety & worker ownership (keep paper-only)
STOCKPULSE_DISABLE_WORKERS=0
APP_API_KEY=<generate-strong-random-key>
```

### Supported Hybrid Combinations
Each provider is configured independently:
- **Cloud (Railway default when unset):** `HOSTING_PROVIDER=railway`, `DATABASE_PROVIDER=neon`, `REDIS_PROVIDER=upstash`
- **Full self-hosted:** `HOSTING_PROVIDER=self_hosted`, `DATABASE_PROVIDER=local`, `REDIS_PROVIDER=local`
- **Hybrid example:** `HOSTING_PROVIDER=self_hosted`, `DATABASE_PROVIDER=neon`, `REDIS_PROVIDER=local`

Invalid provider values fail fast at startup with `ProviderConfigError`.

---

## 2. Docker Compose Reference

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
      - pg_data:/var/lib/postgresql/data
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
      - --maxmemory
      - 256mb
      - --maxmemory-policy
      - allkeys-lru
      - --appendonly
      - "yes"
    volumes:
      - redis_data:/data
    mem_limit: 512m
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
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
      - app_data:/app/data
    mem_limit: 3g
    cpus: "3.0"
    healthcheck:
      test: ["CMD", "curl", "-fsS", "http://127.0.0.1:8000/health"]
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
  pg_data:
  redis_data:
  app_data:
```

> **No Docker socket or privileged container mode is required.** The built-in monitor reads `/sys/fs/cgroup`, `/proc/stat`, `/proc/meminfo`, `/sys/class/thermal`, and `shutil.disk_usage('/app/data')` directly.

---

## 3. Persistent Volumes & Backups

### Volumes
- `pg_data` — authoritative PostgreSQL 18.7 database (current restored Alembic revision: `a9f3e21b4c8d`).
- `redis_data` — optional Redis 7.4 AOF persistence (never authoritative for paper trading).
- `app_data` — `/app/data` read-only portfolio recovery snapshots, usage checkpoints, and deny-only execution-block markers.

### Daily Database Backup (cron)
```bash
# /etc/cron.d/stockpulse-backup (run daily at 02:30 IST)
docker exec stockpulse-postgres-1 pg_dump -U stockpulse -Fc stockpulse \
  > /var/backups/stockpulse/stockpulse_$(date +\%Y\%m\%d).dump
# Retain 14 days locally
find /var/backups/stockpulse -name "*.dump" -mtime +14 -delete
```

### Restore Procedure
```bash
pg_restore -U stockpulse -d stockpulse --clean --if-exists /path/to/stockpulse_YYYYMMDD.dump
# Verify Alembic revision matches expected version
docker exec stockpulse-app-1 python -m alembic current
```

### Off-Device Backups
Sync `/var/backups/stockpulse/` nightly to encrypted off-device storage (e.g., `rclone` to S3/Backblaze B2/Google Drive with client-side encryption). Test a restore on a disposable database quarterly.

---

## 4. Cloudflare Tunnel & Inngest

1. Route your public hostname (e.g., `https://stockpulse.example.com`) to `http://app:8000` via Cloudflare Tunnel — keep port `8000` bound to `127.0.0.1` only.
2. When enabling Inngest, point your Inngest app sync URL to `https://<your-domain>/api/inngest`.
3. Enable workflows incrementally using `INNGEST_WORKFLOW_*_ENABLED=true` and `SCHEDULER_OWNER_*=inngest`.

---

## 5. Safe Migration from Railway & Preventing Duplicate Workers

**Critical rule: Never run active background workers on both Railway and the Dell server simultaneously.**

1. Keep `STOCKPULSE_DISABLE_WORKERS=1` on the Dell server while verifying `/health`, `/ready`, DB reads, and `/api/resources/status`.
2. Stop/scale down Railway **or** set `STOCKPULSE_DISABLE_WORKERS=1` on Railway before flipping `STOCKPULSE_DISABLE_WORKERS=0` on the Dell server.
3. Verify `GET /api/resources/status` shows:
   - `deployment.mode == "self_hosted"`
   - `policy.states.neon_transfer == "not_applicable"`
   - `policy.states.upstash_redis == "not_applicable"`
   - `policy.states.railway == "not_applicable"`
   - `local_resources.overall_status` populated (`healthy` / `warning` / `critical`)
4. **Rollback:** Set `STOCKPULSE_DISABLE_WORKERS=1` on Dell, re-enable Railway workers, and point DNS/Cloudflare back to Railway. No database schema migration is introduced by self-hosted mode.
