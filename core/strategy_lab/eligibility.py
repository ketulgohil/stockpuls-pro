"""Centralized strategy execution eligibility policy for Strategy Lab and Paper Trial.

Pure Python (no numpy/pandas/network/api/trading imports) so it imports cleanly
under ``python -S`` and stays completely isolated from live broker stores.

Explicitly separates three distinct concepts:
1. ``research_approved`` — a strategy version passed OOS backtest and approval gates
   without unresolved indicator open questions.
2. ``shadow_eligible`` — safe to observe and log candidate signals without filling orders.
3. ``paper_execution_allowed`` — eligible to submit simulated paper fills.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional

from .media import LabError

SHADOW_ONLY_STRATEGIES = frozenset({"agp123r"})
STRATEGY_STATUSES = ("draft", "approved", "deprecated")
EXECUTION_MODES = ("shadow", "live")


def parse_strict_bool(
    value: Any,
    *,
    default: Optional[bool] = None,
    field: str = "invalid_input",
) -> bool:
    """Parse a boolean strictly without truthy/string coercion.

    Rejects strings like ``"false"`` or ``"true"``, ints like ``0``/``1``,
    and any non-bool value.
    """
    if value is None:
        if default is not None:
            if type(default) is not bool:
                raise LabError(field)
            return default
        raise LabError(field)
    if type(value) is not bool:
        raise LabError(field)
    return value


def resolve_approver(
    authenticated_identity: Optional[str],
    caller_supplied: Optional[str] = None,
) -> str:
    """Return the effective approver identity.

    When an authenticated identity is available (e.g. from SP-03 auth context),
    it always replaces any caller-supplied ``approved_by`` value.
    """
    if isinstance(authenticated_identity, str) and authenticated_identity.strip():
        return authenticated_identity.strip()
    if isinstance(caller_supplied, str) and caller_supplied.strip():
        return caller_supplied.strip()
    raise LabError("invalid_input")


def compute_config_hash(config: Dict[str, Any]) -> str:
    """Compute a deterministic SHA-256 hex digest for a canonical JSON config."""
    canonical = json.dumps(config, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _decode_json_field(value: Any, fallback: Any):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return fallback
    return fallback if value is None else value


def strategy_version_config_payload(version: Any) -> Dict[str, Any]:
    """Extract the immutable configuration payload from a strategy version row or dict."""
    row = dict(version) if not isinstance(version, dict) else version
    return {
        "indicator_version_id": row.get("indicator_version_id"),
        "rules": _decode_json_field(row.get("rules"), {}),
        "session": _decode_json_field(row.get("session"), {}),
        "exits": _decode_json_field(row.get("exits"), {}),
        "sizing": _decode_json_field(row.get("sizing"), {}),
        "costs": _decode_json_field(row.get("costs"), {}),
    }


def compute_strategy_version_hash(version: Any) -> str:
    """Compute the immutable SHA-256 config hash for a strategy version row or dict."""
    return compute_config_hash(strategy_version_config_payload(version))


def is_shadow_only_strategy(strategy_id: Optional[str]) -> bool:
    """Return True if ``strategy_id`` is locked to shadow-only observation by default."""
    if not strategy_id:
        return False
    return str(strategy_id).strip().lower() in SHADOW_ONLY_STRATEGIES


def evaluate_indicator_eligibility(indicator_version: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Evaluate shadow vs. paper execution eligibility for an indicator version."""
    if indicator_version is None:
        return {
            "research_verified": False,
            "shadow_eligible": False,
            "paper_execution_allowed": False,
            "reasons": ["indicator_not_found"],
        }

    row = dict(indicator_version) if not isinstance(indicator_version, dict) else indicator_version
    status = row.get("status")
    fidelity = row.get("fidelity")
    open_questions = _decode_json_field(row.get("open_questions"), [])
    if not isinstance(open_questions, list):
        open_questions = ["invalid_open_questions"]

    reasons: List[str] = []
    if status == "deprecated":
        reasons.append("indicator_deprecated")
    if len(open_questions) > 0:
        reasons.append("open_questions_unresolved")
    if status != "verified":
        reasons.append("indicator_not_verified")
    if fidelity != "exact":
        reasons.append("indicator_not_exact")

    research_verified = status == "verified" and len(open_questions) == 0
    shadow_eligible = status != "deprecated"
    paper_execution_allowed = research_verified and fidelity == "exact"

    return {
        "research_verified": research_verified,
        "shadow_eligible": shadow_eligible,
        "paper_execution_allowed": paper_execution_allowed,
        "reasons": reasons,
    }


def check_strategy_approval_eligibility(
    db,
    version_row: Any,
    *,
    confirm_approximate: Any = False,
) -> Dict[str, Any]:
    """Validate whether a draft strategy version may transition to ``approved``.

    Guarantees:
    - ``confirm_approximate`` is parsed strictly (no ``bool("false")`` coercion).
    - Approved versions are immutable (raises ``version_immutable``).
    - Deprecated versions cannot be approved (raises ``version_deprecated``).
    - Out-of-sample backtest is mandatory (raises ``backtest_required``).
    - Unresolved indicator ``open_questions`` can NEVER be bypassed, even with
      ``confirm_approximate=True`` (raises ``open_questions_unresolved``).
    """
    confirm = parse_strict_bool(confirm_approximate, default=False, field="invalid_input")
    ver = dict(version_row)

    status = ver.get("status")
    if status == "approved":
        raise LabError("version_immutable")
    if status == "deprecated":
        raise LabError("version_deprecated")

    from .validation import evaluate_validation_evidence

    config_hash = compute_strategy_version_hash(ver)

    oos_exists = db.execute(
        "SELECT 1 FROM strategy_backtests WHERE strategy_version_id=? AND split='out_of_sample' LIMIT 1",
        (ver["id"],),
    ).fetchone()
    if oos_exists is None:
        raise LabError("backtest_required")

    indicator_version_id = ver.get("indicator_version_id")
    if indicator_version_id:
        iv = db.execute(
            "SELECT status, fidelity, open_questions FROM indicator_versions WHERE id=?",
            (indicator_version_id,),
        ).fetchone()
        if iv is None:
            raise LabError("not_found")
        open_questions = _decode_json_field(iv["open_questions"], [])
        if not isinstance(open_questions, list) or len(open_questions) > 0:
            raise LabError("open_questions_unresolved")
        if iv["status"] == "deprecated":
            raise LabError("indicator_deprecated")
        if iv["status"] != "verified":
            raise LabError("indicator_not_verified")
        if iv["fidelity"] != "exact" and not confirm:
            raise LabError("indicator_not_exact")

    evidence = evaluate_validation_evidence(db, ver, config_hash)

    return {
        "eligible": True,
        "research_approved": True,
        "config_hash": config_hash,
        "validation_backtest_id": evidence["backtest_id"],
        "data_hash": evidence["data_hash"],
        "validation_artifact": evidence["validation_artifact"],
    }


def evaluate_strategy_execution_eligibility(
    db,
    strategy_version_id: Optional[str],
    *,
    strategy_id: Optional[str] = None,
    expected_config_hash: Optional[str] = None,
) -> Dict[str, Any]:
    """Centralized execution eligibility check for Strategy Lab paper orders."""
    if not strategy_version_id:
        return {
            "research_approved": False,
            "shadow_eligible": is_shadow_only_strategy(strategy_id),
            "paper_execution_allowed": False,
            "reject_reason": "approval_required",
            "config_hash": None,
        }

    sv = db.execute(
        """SELECT sv.*, ts.slug AS strategy_slug
           FROM strategy_versions sv
           LEFT JOIN trading_strategies ts ON ts.id = sv.strategy_id
           WHERE sv.id=?""",
        (strategy_version_id,),
    ).fetchone()
    if sv is None:
        return {
            "research_approved": False,
            "shadow_eligible": False,
            "paper_execution_allowed": False,
            "reject_reason": "approval_required",
            "config_hash": None,
        }

    sv_dict = dict(sv)
    config_hash = compute_strategy_version_hash(sv_dict)
    slug = sv_dict.get("strategy_slug") or strategy_id

    if sv_dict.get("status") == "deprecated":
        return {
            "research_approved": False,
            "shadow_eligible": False,
            "paper_execution_allowed": False,
            "reject_reason": "approval_deprecated",
            "config_hash": config_hash,
        }
    if sv_dict.get("status") != "approved":
        return {
            "research_approved": False,
            "shadow_eligible": True,
            "paper_execution_allowed": False,
            "reject_reason": "approval_required",
            "config_hash": config_hash,
        }

    if expected_config_hash is not None and expected_config_hash != config_hash:
        return {
            "research_approved": True,
            "shadow_eligible": True,
            "paper_execution_allowed": False,
            "reject_reason": "config_hash_mismatch",
            "config_hash": config_hash,
        }

    indicator_version_id = sv_dict.get("indicator_version_id")
    if indicator_version_id:
        iv = db.execute(
            "SELECT status, fidelity, open_questions FROM indicator_versions WHERE id=?",
            (indicator_version_id,),
        ).fetchone()
        if iv is None:
            return {
                "research_approved": False,
                "shadow_eligible": False,
                "paper_execution_allowed": False,
                "reject_reason": "indicator_not_found",
                "config_hash": config_hash,
            }
        ind_elig = evaluate_indicator_eligibility(dict(iv))
        if not ind_elig["paper_execution_allowed"]:
            return {
                "research_approved": False,
                "shadow_eligible": ind_elig["shadow_eligible"],
                "paper_execution_allowed": False,
                "reject_reason": ind_elig["reasons"][0],
                "config_hash": config_hash,
            }
    elif is_shadow_only_strategy(slug):
        return {
            "research_approved": True,
            "shadow_eligible": True,
            "paper_execution_allowed": False,
            "reject_reason": "shadow_only_strategy",
            "config_hash": config_hash,
        }

    # Re-verify current persisted validation artifact at execution/fill time
    # so post-approval tampering, deletion, or fixture substitution blocks fills.
    from .validation import evaluate_validation_evidence

    try:
        evidence = evaluate_validation_evidence(db, sv_dict, config_hash)
    except LabError as exc:
        return {
            "research_approved": False,
            "shadow_eligible": True,
            "paper_execution_allowed": False,
            "reject_reason": exc.code,
            "config_hash": config_hash,
        }

    return {
        "research_approved": True,
        "shadow_eligible": True,
        "paper_execution_allowed": True,
        "reject_reason": None,
        "config_hash": config_hash,
        "validation_backtest_id": evidence["backtest_id"],
        "data_hash": evidence["data_hash"],
    }


def evaluate_trial_strategy_eligibility(
    strategy_id: str,
    *,
    requested_mode: str = "shadow",
    config: Optional[Dict[str, Any]] = None,
    approved_config_hash: Optional[str] = None,
    verified: bool = False,
    approved: bool = False,
    deprecated: bool = False,
    is_exit: bool = False,
) -> Dict[str, Any]:
    """Centralized eligibility check for the intraday paper trial engine.

    Every automated strategy entry requires explicit verification, approval,
    non-deprecated status, and an exact matching ``approved_config_hash``.
    Risk-reducing position exits (``is_exit=True``) remain permitted even if
    a strategy's approval has been revoked or deprecated.
    """
    config_hash = compute_config_hash(config) if isinstance(config, dict) else None
    shadow_only = is_shadow_only_strategy(strategy_id)
    shadow_eligible = not deprecated

    if is_exit:
        return {
            "strategy_id": strategy_id,
            "shadow_only": shadow_only,
            "research_approved": bool(approved and not deprecated),
            "shadow_eligible": shadow_eligible,
            "paper_execution_allowed": True,
            "risk_reducing_exit": True,
            "effective_mode": requested_mode,
            "config_hash": config_hash,
            "reasons": [],
        }

    reasons: List[str] = []
    if deprecated:
        reasons.append("approval_deprecated")
    if not verified:
        reasons.append("indicator_not_verified")
    if not approved:
        reasons.append("approval_required")
    if approved_config_hash is None:
        reasons.append("approval_hash_required")
    elif config_hash != approved_config_hash:
        reasons.append("config_hash_mismatch")

    paper_execution_allowed = len(reasons) == 0
    if requested_mode == "live" and paper_execution_allowed:
        effective_mode = "live"
    else:
        effective_mode = "shadow"

    return {
        "strategy_id": strategy_id,
        "shadow_only": shadow_only,
        "research_approved": bool(approved and not deprecated),
        "shadow_eligible": shadow_eligible,
        "paper_execution_allowed": paper_execution_allowed,
        "risk_reducing_exit": False,
        "effective_mode": effective_mode,
        "config_hash": config_hash,
        "reasons": reasons,
    }
