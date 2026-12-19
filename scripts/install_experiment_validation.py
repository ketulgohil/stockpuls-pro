"""Install per-user macOS validation agents. No forward account or orders."""
import os
import plistlib
import subprocess
import sys
from pathlib import Path


def install():
    root = Path(__file__).resolve().parents[1]
    output = root / "data" / "experiment"
    output.mkdir(parents=True, exist_ok=True)
    agents = Path.home() / "Library" / "LaunchAgents"
    agents.mkdir(parents=True, exist_ok=True)
    python = root / "venv" / "bin" / "python"
    if not python.is_file():
        raise RuntimeError("Project venv missing")
    # Initialize WAL and schema once before the two agents start concurrently.
    sys.path.insert(0, str(root))
    from core.experiment.ledger import ExperimentLedger
    from core.experiment.strategy import STRATEGY_VERSION

    db = ExperimentLedger(str(output / "validation.db"))
    try:
        db.ensure_account(STRATEGY_VERSION, mode="validation")
    finally:
        db.close()
    for name in ("worker", "watchdog"):
        label = f"local.stockpulse.validation.{name}"
        path = agents / f"{label}.plist"
        args = [str(python), "-m", "core.experiment", name]
        schedule = {"KeepAlive": True}
        if name == "worker":
            args.append("--today")
            schedule = {"StartCalendarInterval": {"Hour": 8, "Minute": 55},
                        "KeepAlive": {"SuccessfulExit": False}}
        spec = {
            "Label": label, "WorkingDirectory": str(root), "ProgramArguments": args,
            "EnvironmentVariables": {
                "EXPERIMENT_VALIDATION_ONLY": "1",
                "EXPERIMENT_DB_PATH": str(output / "validation.db"),
                "EXPERIMENT_ALERT_LOG": str(output / "validation.jsonl"),
                "EXPERIMENT_DESKTOP_ALERTS": "1",
                "PYTHONUNBUFFERED": "1",
            },
            "RunAtLoad": True, "ThrottleInterval": 120,
            "StandardOutPath": str(output / f"{name}.log"),
            "StandardErrorPath": str(output / f"{name}-errors.log"),
            **schedule,
        }
        with path.open("xb") as stream:
            plistlib.dump(spec, stream)
        subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(path)], check=True)
        print(f"Installed {label}")


if __name__ == "__main__":
    install()
