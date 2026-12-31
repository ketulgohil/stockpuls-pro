"""Pytest configuration for tests."""
import os
import tempfile
import pytest
from dotenv import load_dotenv

# Load .env before any module imports
load_dotenv()

# Ensure test environment
os.environ.setdefault("TESTING", "1")
os.environ.setdefault("DB_USAGE_PATH", os.path.join(tempfile.gettempdir(), f"stockpulse-test-db-usage-{os.getpid()}.json"))


@pytest.fixture
def approve_trial():
    """Register controlled test evidence and approve a version in an isolated desk."""
    from core.strategy_lab.eligibility import compute_config_hash

    def approve(desk, strategy_id):
        cfg = desk.strategy_configs.get(strategy_id)
        if cfg is None:
            cfg = desk.update_strategy_config(strategy_id, {"mode": "shadow"})
        artifact = desk.register_validation_artifact(
            strategy_id=strategy_id,
            artifact_id=f"test-{strategy_id}-v{cfg['version']}",
            artifact_hash="a" * 64,
            version=cfg["version"],
            config_hash=compute_config_hash(desk._config_hash_payload(cfg)),
        )
        return desk.approve_trial_strategy(
            strategy_id, approved_by="test-operator", verified=True,
            artifact_id=artifact["artifact_id"], artifact_hash=artifact["artifact_hash"],
        )

    return approve
