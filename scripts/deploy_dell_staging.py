#!/usr/bin/env python3
"""Pull-based Dell staging deployer. Install a reviewed copy in the deployment directory.

Never executes scripts from a downloaded image on the host. Never applies migrations,
starts workers, touches database volumes, or changes Railway.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

ROOT = Path.home() / "deployments" / "stockpulse"
REPO = "ghcr.io/ketulgohil/stockpuls-pro"
CHANNEL = REPO + ":dell-staging"
OVERRIDE = ROOT / "compose.override.yaml"
MARKER = "# Managed exclusively by deploy_dell_staging.py\n"
PENDING = ROOT / ".dell-deploy-pending.json"
FAILED = ROOT / ".dell-deploy-failed"
CONTAINER = "stockpulse-pro"


class Refuse(RuntimeError):
    pass


def run(*args, capture=False, timeout=300):
    result = subprocess.run(
        args, cwd=ROOT, check=True, text=True, timeout=timeout,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
    )
    return result.stdout.strip() if capture else ""


def atomic_write(path, content):
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(content)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def image_info(ref):
    return json.loads(run("docker", "image", "inspect", ref, capture=True))[0]


def container_info():
    return json.loads(run("docker", "inspect", CONTAINER, capture=True))[0]


def compose_config():
    cfg = json.loads(run("docker", "compose", "config", "--format", "json", capture=True))
    services = cfg.get("services", {})
    if not {"stockpulse", "postgres", "redis"} <= services.keys():
        raise Refuse("Unexpected Compose services; no deployment attempted")
    if any(services[name].get("restart") != "unless-stopped" for name in ("stockpulse", "postgres", "redis")):
        raise Refuse("Set restart: unless-stopped in compose.yaml for stockpulse, postgres and redis before deploying")
    return services["stockpulse"]


def assert_staging():
    if (ROOT / "compose.override.yml").exists():
        raise Refuse("Existing alternate Compose override; review manually")
    if OVERRIDE.exists() and not OVERRIDE.read_text().startswith(MARKER):
        raise Refuse("Existing unmanaged compose.override.yaml; refusing to overwrite")
    cfg = compose_config()
    env = cfg.get("environment", {})
    required = {
        "HOSTING_PROVIDER": "self_hosted",
        "DATABASE_PROVIDER": "local",
        "REDIS_PROVIDER": "local",
        "REDIS_ENABLED": "true",
        "STOCKPULSE_DISABLE_WORKERS": "1",
        "STOCKPULSE_AUTO_MIGRATE": "0",
        "INNGEST_ENABLED": "false",
    }
    for name, value in required.items():
        if str(env.get(name, "")).strip().lower() != value.lower():
            raise Refuse("Staging guard failed for " + name)
    if urlsplit(env.get("DATABASE_URL") or env.get("POSTGRES_URL") or "").hostname != "postgres":
        raise Refuse("Database is not the local Compose PostgreSQL service")
    if urlsplit(env.get("REDIS_URL") or env.get("CACHE_REDIS_URL") or "").hostname != "redis":
        raise Refuse("Redis is not the local Compose Redis service")
    if env.get("STOCKPULSE_STATE_STORE", "db") != "db":
        raise Refuse("Expected database-backed state store")
    return cfg


def get_local(path):
    with urlopen("http://127.0.0.1:8000" + path, timeout=5) as response:
        return json.load(response)


def app_ok(image_id):
    try:
        info = container_info()
        health = get_local("/health")
        ready = get_local("/ready")
        return (
            info["Image"] == image_id
            and info["State"]["Health"]["Status"] == "healthy"
            and health["status"] == "ok"
            and health["worker_runtime_status"] == "disabled"
            and health["worker_is_owner"] is False
            and health["paper_trial_status"] == "paused"
            and ready["checks"]["database"]["ok"] is True
            and ready["checks"]["calendar"]["ok"] is True
            and set(ready.get("reasons", [])) <= {"market_data_unavailable"}
        )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def wait_healthy(image_id, seconds=150):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if app_ok(image_id):
            return
        time.sleep(5)
    raise Refuse("Application did not pass container, database and worker safety health checks")


def resource_ok():
    probe = """import json, os, urllib.request
req = urllib.request.Request("http://127.0.0.1:8000/api/resources/status",
    headers={"X-API-Key": os.environ["APP_API_KEY"]})
with urllib.request.urlopen(req, timeout=10) as r:
    s = json.load(r)
x = s["local_resources"]
print(json.dumps({"mode": s["deployment"]["mode"], "status": x["overall_status"],
    "stale": x["stale"], "outage": x["dependency_outage"],
    "temperature": x["temperature_c"], "thermal_state": x["component_states"]["temperature"]}))
"""
    try:
        data = json.loads(run("docker", "exec", CONTAINER, "python", "-c", probe, capture=True, timeout=20))
        return (
            data["mode"] == "self_hosted" and data["status"] == "healthy"
            and data["stale"] is False and data["outage"] is False
            and data["thermal_state"] == "healthy"
            and isinstance(data["temperature"], (int, float))
            and 0 < data["temperature"] < 75
        )
    except (OSError, ValueError, KeyError, subprocess.SubprocessError):
        return False


def resolve_digest(info):
    for ref in info.get("RepoDigests", []):
        if re.fullmatch(re.escape(REPO) + r"@sha256:[0-9a-f]{64}", ref):
            if image_info(ref)["Id"] == info["Id"]:
                return ref
    raise Refuse("Could not resolve candidate to a matching local registry digest")


def schema_signature(ref):
    probe = """import hashlib, json
from pathlib import Path
from alembic.script import ScriptDirectory
paths = sorted(set(Path("alembic/versions").rglob("*.py")) |
               {Path("alembic/env.py"), Path("alembic.ini")} |
               {p for p in Path("db").rglob("*.py") if p.name == "models.py" or "models" in p.parts})
h = hashlib.sha256()
for p in paths:
    h.update(str(p).encode() + b"\\0" + p.read_bytes() + b"\\0")
print(json.dumps({"heads": sorted(ScriptDirectory("alembic").get_heads()), "fingerprint": h.hexdigest()}))
"""
    return json.loads(run(
        "docker", "run", "--rm", "--pull", "never", "--network", "none",
        "--read-only", "--tmpfs", "/tmp", "--memory", "256m", "--cpus", "0.5",
        "-e", "PYTHONDONTWRITEBYTECODE=1", "--entrypoint", "python", ref,
        "-c", probe, capture=True, timeout=90,
    ))


def database_heads():
    sql = 'psql -X -At -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT version_num FROM alembic_version ORDER BY version_num"'
    return sorted(run("docker", "compose", "exec", "-T", "postgres", "sh", "-c", sql, capture=True).splitlines())


def start_app():
    run("docker", "compose", "up", "-d", "--no-deps", "--pull", "never", "stockpulse", timeout=180)


def rollback(record):
    assert_staging()
    old = record["previous_override"]
    if old is None:
        if OVERRIDE.exists():
            OVERRIDE.unlink()
    else:
        if not old.startswith(MARKER):
            raise Refuse("Previous override was not a managed override")
        atomic_write(OVERRIDE, old)
    cfg = assert_staging()
    if image_info(cfg["image"])["Id"] != record["previous_id"]:
        raise Refuse("Previous Compose image no longer resolves to recorded image; manual recovery required")
    start_app()
    wait_healthy(record["previous_id"])
    atomic_write(FAILED, record["candidate_id"] + "\n")
    PENDING.unlink()
    print("Previous application restored; candidate blocked until a different image is published", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true", help="Validate local staging conditions without pulling or deploying")
    parser.add_argument("--recover", action="store_true", help="Restore recorded previous image after an interrupted deployment")
    args = parser.parse_args()
    if args.check_only and args.recover:
        raise Refuse("Choose either --check-only or --recover")
    if os.geteuid() == 0:
        raise Refuse("Run as the deployment user, not root")
    os.umask(0o077)

    with (ROOT / ".dell-deploy.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another deployment is running; skipping")
            return
        cfg = assert_staging()
        if PENDING.exists():
            if args.recover:
                rollback(json.loads(PENDING.read_text()))
                return
            raise Refuse("Interrupted deployment recorded; inspect state and run --recover manually")
        if args.recover:
            raise Refuse("No interrupted deployment recorded")
        current = container_info()
        old_id = current["Image"]
        if image_info(cfg["image"])["Id"] != old_id:
            raise Refuse("Running image differs from Compose configuration; resolve drift first")
        if not app_ok(old_id):
            raise Refuse("Existing staging application is not ready/safe; no deployment attempted")
        if not resource_ok():
            if args.check_only:
                raise Refuse("Local resources not healthy yet (including thermal sensor)")
            print("Local resources not healthy yet (including thermal sensor); skipping")
            return
        if args.check_only:
            print("Local staging safety checks passed; no image pulled or deployed")
            return

        run("docker", "pull", CHANNEL, timeout=600)
        candidate = image_info(CHANNEL)
        new_id = candidate["Id"]
        if old_id == new_id:
            print("Already running the qualified staging image")
            return
        if FAILED.exists() and FAILED.read_text().strip() == new_id:
            print("Candidate previously failed; skipping until a new image is published")
            return
        labels = candidate.get("Config", {}).get("Labels") or {}
        if (labels.get("io.stockpulse.deployment.channel") != "dell-staging"
                or not re.fullmatch(r"[0-9a-f]{40}", labels.get("org.opencontainers.image.revision", ""))):
            raise Refuse("Image lacks expected staging release labels")
        digest = resolve_digest(candidate)
        current_schema = schema_signature(old_id)
        candidate_schema = schema_signature(digest)
        if not current_schema["heads"] or current_schema != candidate_schema or database_heads() != candidate_schema["heads"]:
            raise Refuse("Schema or migration sources changed/not aligned; manual migration review required")
        if not resource_ok():
            print("Resource pressure increased while pulling/checking; skipping")
            return

        previous_override = OVERRIDE.read_text() if OVERRIDE.exists() else None
        print("Creating verified encrypted pre-deployment database backup", flush=True)
        run(str(ROOT / "backup-and-upload.sh"), timeout=1800)
        cfg_after = assert_staging()
        if (image_info(cfg_after["image"])["Id"] != old_id
                or (OVERRIDE.read_text() if OVERRIDE.exists() else None) != previous_override
                or container_info()["Image"] != old_id or not app_ok(old_id) or not resource_ok()):
            raise Refuse("Application or hardware changed since preflight; retry later")
        record = {"previous_override": previous_override, "previous_id": old_id, "candidate_id": new_id, "candidate_digest": digest}
        atomic_write(PENDING, json.dumps(record, indent=2) + "\n")
        try:
            atomic_write(OVERRIDE, MARKER + "services:\n  stockpulse:\n    image: " + digest + "\n")
            cfg = assert_staging()
            if cfg["image"] != digest:
                raise Refuse("Effective Compose image did not match pinned digest")
            run("docker", "compose", "config", "--quiet", timeout=30)
            start_app()
            wait_healthy(new_id)
            PENDING.unlink()
            FAILED.unlink(missing_ok=True)
            print("Dell staging deployment passed: " + digest, flush=True)
        except BaseException:
            print("Deployment failed; attempting previous application rollback", flush=True)
            try:
                rollback(record)
            except BaseException:
                print("Rollback did not finish. Pending state retained; operator recovery required.", file=sys.stderr)
                raise
            raise


if __name__ == "__main__":
    def interrupt(signum, _frame):
        raise Refuse("Interrupted")
    signal.signal(signal.SIGTERM, interrupt)
    try:
        main()
    except (Refuse, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        # Do not print captured Compose configuration or subprocess stderr (may contain secrets).
        if isinstance(exc, Refuse):
            print(str(exc), file=sys.stderr)
        else:
            print("Deployment stopped: " + type(exc).__name__, file=sys.stderr)
        sys.exit(1)
