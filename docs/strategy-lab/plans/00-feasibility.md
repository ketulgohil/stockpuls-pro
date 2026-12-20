# Strategy Lab Phase 0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Determine whether the same permitted reel produces trustworthy local evidence on macOS and headless Linux, and which Instagram and indicator workflows can proceed.

**Architecture:** Run a local, offline experiment against a controlled input. Compare each host independently with a human-reviewed reference. Check authorized profile access and market coverage separately so an access failure cannot invalidate offline measurements.

**Tech Stack:** Project Python environment and pytest; benchmark FFmpeg, local multilingual Whisper and OCR as candidates. Record actual versions before choosing production dependencies.

**Spec:** [Master plan](../MASTER_PLAN.md), [architecture](../ARCHITECTURE.md), [sample evidence](../INDICATOR_RESEARCH.md). Update the [tracker](../IMPLEMENTATION_TRACKER.md).

## Global Constraints

- CPU-only baseline on macOS and headless Linux. Target ₹0 in additional monthly software subscriptions. Record any unknown cost.
- No application startup, database access, portfolio changes, orders or automatic approvals. Use local files for analysis; only the authorized access and data checks require network access.
- Keep media, transcripts, signed URLs, credentials and model files outside Git in a private directory. Remove temporary copies after review or earlier if permission expires. Commit only permitted derived results.
- Run commands from the repository root. Set `LAB` to a private absolute directory outside the checkout on each host. Use a clean test environment with `TESTING=1`; `tests/conftest.py` loads `.env`.

## Review Focus

1. A transient value while typing must never replace a later confirmed value (Task 1).
2. Missing or unreadable settings must surface for review (Task 1).
3. Gold text and a possible BTC chart must leave the instrument unresolved (Task 2).
4. Different input files or two runs on the same operating system cannot establish parity (Task 3).
5. A profile listing without accessible video must lead to manual import (Task 4).

## File map and evidence contract

Create `scripts/strategy_lab_probe.py` for the disposable local experiment and `tests/strategy_lab/test_probe.py` for offline tests. Keep these independent of application imports. Update `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` and `docs/strategy-lab/INDICATOR_RESEARCH.md` for results. No production dependency changes.

Use `DbN2nBrKd9H` only with permission. Place the same file at `$LAB/sample.mp4` on both hosts; record a matching SHA-256 digest locally. If unavailable, use an authorized equivalent for pipeline testing and leave the specific reel comparison blocked. Never use the expected values as extraction inputs.

## Task 1: Validate observed settings

**Files:** Create `tests/strategy_lab/test_probe.py` and `scripts/strategy_lab_probe.py`.

**Interfaces:** `final_values(rows: list[tuple[str, float, float]]) -> dict[str, float]` consumes `(label, seconds, value)` observations from complete readable fields. `differences(actual: dict[str, float], expected: dict[str, float]) -> list[str]` returns sorted missing or mismatched reference labels.

- [ ] **Write failing tests** in `tests/strategy_lab/test_probe.py`:

```python
from scripts.strategy_lab_probe import final_values, differences

def test_last_readable_edit():
    rows = [("max", 24.0, 0.9), ("max", 22.0, 0.92)]
    assert final_values(rows) == {"max": 0.9}

def test_missing_and_wrong():
    assert differences({"hold": 0.05}, {"hold": 0.2, "min": 0.1}) == ["hold", "min"]
    assert differences({"min": 0.10}, {"min": 0.1}) == []
```

- [ ] Run `TESTING=1 venv/bin/python -m pytest -q tests/strategy_lab/test_probe.py`. Expect collection failure for the missing probe module.
- [ ] Implement both functions. Choose by timestamp, omit ambiguous observations, and compare normalized decimal values exactly. Leave absent fields absent.
- [ ] Repeat the command. Expect `2 passed`.
- [ ] Commit only the two files: `git commit -m "Validate observed reel settings against reviewed values" -- scripts/strategy_lab_probe.py tests/strategy_lab/test_probe.py` after staging those paths.

## Task 2: Produce local evidence

**Files:** Modify `scripts/strategy_lab_probe.py` and `tests/strategy_lab/test_probe.py`; record the tested setup in `docs/strategy-lab/IMPLEMENTATION_TRACKER.md`.

**Interfaces:** `probe(source: Path, output: Path) -> None` writes `run.json` and timestamped frame and transcript evidence beneath `output`. `resolve_symbol(candidates: set[str]) -> str | None` accepts only one unambiguous symbol. The module command `extract INPUT OUTPUT` calls `probe`.

- [ ] Add imports for `probe`, `resolve_symbol` and these tests:

```python
def test_conflicting_market():
    assert resolve_symbol({"GOLD", "BTCUSD"}) is None
    assert resolve_symbol(set()) is None
    assert resolve_symbol({"BTCUSD"}) == "BTCUSD"

def test_missing_input(tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        probe(tmp_path / "missing.mp4", tmp_path)
    assert not (tmp_path / "run.json").exists()
```

- [ ] Run `TESTING=1 venv/bin/python -m pytest -q tests/strategy_lab/test_probe.py`. Expect missing imports.
- [ ] Implement the CLI and functions. Reject missing input before loading models. Decode audio and frames locally, transcribe on CPU, and record OCR label/value observations with timestamps and frame references. Inspect 16–17 s and 22–24.2 s closely for this sample. Preserve raw predictions separately from human corrections. Never infer a market from hashtags alone.
- [ ] Write `run.json` with `os` (`Darwin` or `Linux`), `sha256`, `device`, `values` from Task 1, `symbol`, `uncertainties`, `transcript_path`, `frames`, and `approved: false`. Do not read a reference answer during extraction.
- [ ] Repeat the test command. Expect `4 passed`. Run `venv/bin/python -m scripts.strategy_lab_probe extract "$LAB/sample.mp4" "$LAB/run"` on each host. Expect a readable report and timestamped evidence; an unavailable dependency or host is a recorded blocker.
- [ ] Record exact installation commands, dependency/model versions, CPU, available RAM, elapsed time, peak memory and disk use for each host in the tracker. Record failures without substituting estimates.
- [ ] Stage the two Python files and tracker by path; commit as `Measure local CPU reel extraction`.

## Task 3: Compare the hosts and the reference

**Files:** Modify `scripts/strategy_lab_probe.py`, `tests/strategy_lab/test_probe.py` and `docs/strategy-lab/IMPLEMENTATION_TRACKER.md`.

**Interfaces:** `comparable(a: dict, b: dict) -> bool` checks run identity. `compare MAC_JSON LINUX_JSON EXPECTED_JSON` reads the two Task 2 reports and a private label-to-number reference; use `differences` independently on each.

- [ ] Import `comparable` and add:

```python
def test_pair_identity():
    a = dict(os="Darwin", sha256="a"*64, device="cpu")
    b = dict(a, os="Linux")
    assert comparable(a, b)
    assert not comparable(a, a)
    assert not comparable(a, dict(b, sha256="b"*64))
    assert not comparable(a, dict(b, device="gpu"))
```

- [ ] Run `TESTING=1 venv/bin/python -m pytest -q tests/strategy_lab/test_probe.py`. Expect missing `comparable`.
- [ ] Implement `comparable` and the comparison command. Reject absent digests or evidence, differing media, wrong hosts, non-CPU runs and approved reports. Print differing labels per host. Exit 0 only for matching, complete observations; exit 1 for discrepancies and 2 for invalid inputs.
- [ ] Repeat the tests. Expect `5 passed`. Prepare `$LAB/expected.json` from the eight **last visible** [reference values](../INDICATOR_RESEARCH.md), using the table labels. Copy the two reports and supporting evidence privately to the review host.
- [ ] Run `venv/bin/python -m scripts.strategy_lab_probe compare "$LAB/mac/run.json" "$LAB/linux/run.json" "$LAB/expected.json"`. Expect exit 0 and zero differences for full automated parity. Record discrepancies before manual corrections. Matching mistakes on both hosts still fail.
- [ ] Listen to the narration and review all prices, quantities, trading terms and edited settings against timestamps. Record raw score out of eight, missed speech, incorrect numbers and unresolved fields per host. Mark partial extraction as **review required**. A failed comparison can support a manual workflow only.
- [ ] Stage the two Python files and tracker by path; commit as `Compare CPU evidence across Mac and Linux`.

## Task 4: Decide collection and indicator scope

**Files:** Modify `docs/strategy-lab/IMPLEMENTATION_TRACKER.md` and `docs/strategy-lab/INDICATOR_RESEARCH.md`. These are manual evidence checks; no production connector or trading logic.

**Interfaces:** Record `check | date | environment | observed evidence | pass / blocked / failed | next action` for each check below.

- [ ] With authorized credentials, check discovery of `@tradingtalkss` and an eligible recent reel. Record account eligibility, permissions, pricing and whether video is actually retrievable. Missing authorization means **blocked**. A listing alone never proves video access.
- [ ] Apply the decision table: discovery + usable video + confirmed cost within budget → candidate for Phase 3 unattended testing; listing only → notify for manual upload; no discovery → submitted links/uploads only. No paid signup or access workaround.
- [ ] Review narration and chart evidence for instrument, venue, timeframe, formula rights, breakout/retest inputs, entries, exits and target. Record unknowns explicitly. Verify historical and current coverage for that exact instrument and interval with dated sample bars if identified. Otherwise mark coverage blocked.
- [ ] Record separate decisions for CPU extraction, profile monitoring and indicator replication. Keep AGP123R disabled pending formula and signal verification, even if extraction passes. Update only tracker items backed by evidence.
- [ ] Run `git diff --check -- docs/strategy-lab` and review the two documents for secrets and raw media links. Expect no whitespace errors or sensitive data. Stage only reviewed documents and commit as `Record Strategy Lab feasibility decisions`.

## Exit and handoff

Close Phase 0 only with reviewable evidence from both hosts on the same permitted sample, a documented access decision, and explicit limitations. Record missing hosts, permissions or inputs as blocked. A manual-only outcome may unblock the import design; it cannot enable automatic monitoring or trading. Revisit estimates and write Phase 1 from the measured results.
