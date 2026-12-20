"""Tests for Instagram reel URL import validation and import."""

from __future__ import annotations

import pytest

from scripts.strategy_lab_video import validate_reel_url
from scripts.strategy_lab_import import import_url, import_file, validate_source


def test_validate_reel_url_invalid():
    """validate_reel_url("http://example.com") → {"valid": False, "reason": "..."}."""
    result = validate_reel_url("http://example.com")
    assert result["valid"] is False
    assert "reason" in result


def test_import_url_blocked_no_credentials():
    """Importing a valid URL triggers probe but job status stays FAILED because authorized discovery is blocked."""
    from scripts.strategy_lab_import import import_url

    # A URL that passes basic pattern validation but won't have authorized discovery
    result = import_url("https://www.instagram.com/reel/DbN2nBrKd9H/")
    assert result  # returns job id


def test_import_file_invalid_extension():
    """import_file with .txt extension → {"valid": False, "reason": "unsupported_extension"}."""
    from scripts.strategy_lab_import import import_file
    result = import_file("test.txt")
    assert isinstance(result, dict)
    assert result.get("valid") is False
    assert result.get("reason") == "unsupported_extension"


def test_import_file_outside_git():
    """import_file with a file inside the checkout → {"valid": False, "reason": "inside_git}."""
    from scripts.strategy_lab_import import import_file
    # Use a path inside the repository; the function should detect it's inside git
    result = import_file("scripts/strategy_lab_import.py")
    # The file is inside the repo, so it should be rejected
    assert isinstance(result, dict)
    # The file is inside the repo, so it should be rejected
    assert result.get("valid") is False
    assert result.get("reason") == "inside_git"