"""Idempotent migration script to import non-secret data/*.json files into PostgreSQL.

Usage:
    ./venv/bin/python scripts/migrate_json_to_db.py [--dry-run]

Secret files (auth_config.json, telegram_config.json, gemini_config.json) are
explicitly excluded and never copied into app_state_records.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path
from typing import List

from sqlalchemy import select

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

EXCLUDED_FILES = {
    "auth_config.json",
    "telegram_config.json",
    "gemini_config.json",
    "upstox_instruments.json",
    "upstox_instruments_full.json",
    "paper_trial_review.json",  # Migrated per-session under namespace="paper_trial_review"
}


def discover_state_files(data_dir: Path = DATA_DIR) -> List[Path]:
    if not data_dir.exists():
        return []
    return sorted(
        p for p in data_dir.glob("*.json")
        if p.is_file() and p.name not in EXCLUDED_FILES
    )


async def migrate_files(files: List[Path], *, dry_run: bool = False) -> dict:
    summary = {"discovered": len(files), "migrated": 0, "skipped": 0, "errors": []}
    if dry_run:
        return {**summary, "files": [f.name for f in files]}

    from db.database import async_session_factory
    from db.models import AppStateRecord

    async with async_session_factory() as session:
        for path in files:
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                payload = raw if isinstance(raw, dict) else {"items": raw}
                key = path.stem
                result = await session.execute(
                    select(AppStateRecord).where(
                        AppStateRecord.namespace == "data_json",
                        AppStateRecord.key == key,
                    )
                )
                existing = result.scalar_one_or_none()
                if existing:
                    existing.payload_json = payload
                    existing.updated_at = datetime.utcnow()
                else:
                    session.add(
                        AppStateRecord(
                            namespace="data_json",
                            key=key,
                            payload_json=payload,
                        )
                    )
                summary["migrated"] += 1
            except Exception as exc:
                summary["errors"].append({"file": path.name, "error": str(exc)})
        await session.commit()
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description="Migrate non-secret data/*.json files to PostgreSQL.")
    parser.add_argument("--dry-run", action="store_true", help="List candidate files without writing to DB.")
    args = parser.parse_args()

    files = discover_state_files()
    result = asyncio.run(migrate_files(files, dry_run=args.dry_run))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
