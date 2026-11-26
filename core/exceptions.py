"""Custom exception classes for StockPulse Pro.

Provides typed exceptions for different error categories to enable
specific error handling and proper HTTP response mapping.
"""
from __future__ import annotations

from typing import Optional, Any


class StockPulseError(Exception):
    """Base exception for all StockPulse errors."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        error_code: Optional[str] = None,
        details: Optional[dict] = None,
    ):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code or self.__class__.__name__
        self.details = details or {}

    def to_dict(self) -> dict:
        return {
            "error": self.error_code,
            "message": self.message,
            "details": self.details,
        }


class ValidationError(StockPulseError):
    """Raised when input validation fails."""
    def __init__(self, message: str, field: Optional[str] = None, **kwargs):
        super().__init__(message, status_code=400, error_code="VALIDATION_ERROR", **kwargs)
        if field:
            self.details["field"] = field


class NotFoundError(StockPulseError):
    """Raised when a resource is not found."""
    def __init__(self, resource: str, identifier: str, **kwargs):
        super().__init__(
            f"{resource} not found: {identifier}",
            status_code=404,
            error_code="NOT_FOUND",
            **kwargs,
        )
        self.details["resource"] = resource
        self.details["identifier"] = identifier


class AuthenticationError(StockPulseError):
    """Raised when authentication fails."""
    def __init__(self, message: str = "Authentication required", **kwargs):
        super().__init__(message, status_code=401, error_code="UNAUTHORIZED", **kwargs)


class AuthorizationError(StockPulseError):
    """Raised when user lacks permission for an action."""
    def __init__(self, message: str = "Insufficient permissions", **kwargs):
        super().__init__(message, status_code=403, error_code="FORBIDDEN", **kwargs)


class RateLimitError(StockPulseError):
    """Raised when rate limit is exceeded."""
    def __init__(self, message: str = "Rate limit exceeded", retry_after: Optional[int] = None, **kwargs):
        super().__init__(message, status_code=429, error_code="RATE_LIMITED", **kwargs)
        if retry_after:
            self.details["retry_after"] = retry_after


class ExternalServiceError(StockPulseError):
    """Raised when an external API (Upstox, Downstox, Gemini, etc.) fails."""
    def __init__(
        self,
        service: str,
        message: str,
        *,
        status_code: int = 502,
        original_error: Optional[Exception] = None,
        **kwargs,
    ):
        super().__init__(
            f"{service} error: {message}",
            status_code=status_code,
            error_code="EXTERNAL_SERVICE_ERROR",
            **kwargs,
        )
        self.details["service"] = service
        if original_error:
            self.details["original_error"] = str(original_error)


class UpstoxError(ExternalServiceError):
    """Specific error for Upstox API failures."""
    def __init__(self, message: str, original_error: Optional[Exception] = None, **kwargs):
        super().__init__("Upstox", message, original_error=original_error, **kwargs)


class DownstoxError(ExternalServiceError):
    """Specific error for Downstox API failures."""
    def __init__(self, message: str, original_error: Optional[Exception] = None, **kwargs):
        super().__init__("Downstox", message, original_error=original_error, **kwargs)


class GeminiError(ExternalServiceError):
    """Specific error for Google Gemini API failures."""
    def __init__(self, message: str, original_error: Optional[Exception] = None, **kwargs):
        super().__init__("Gemini", message, original_error=original_error, **kwargs)


class ConfigurationError(StockPulseError):
    """Raised when required configuration is missing or invalid."""
    def __init__(self, message: str, **kwargs):
        super().__init__(message, status_code=500, error_code="CONFIGURATION_ERROR", **kwargs)


class DatabaseError(StockPulseError):
    """Raised when database operations fail."""
    def __init__(self, message: str, original_error: Optional[Exception] = None, **kwargs):
        super().__init__(
            f"Database error: {message}",
            status_code=500,
            error_code="DATABASE_ERROR",
            **kwargs,
        )
        if original_error:
            self.details["original_error"] = str(original_error)


class MarketClosedError(StockPulseError):
    """Raised when attempting operations outside market hours."""
    def __init__(self, message: str = "Market is closed", **kwargs):
        super().__init__(message, status_code=409, error_code="MARKET_CLOSED", **kwargs)


class InsufficientDataError(StockPulseError):
    """Raised when there's not enough data to perform an operation."""
    def __init__(self, message: str = "Insufficient data", **kwargs):
        super().__init__(message, status_code=422, error_code="INSUFFICIENT_DATA", **kwargs)


# ---------------------------------------------------------------------------
# Exception to HTTP status mapping for FastAPI
# ---------------------------------------------------------------------------
EXCEPTION_STATUS_MAP = {
    ValidationError: 400,
    NotFoundError: 404,
    AuthenticationError: 401,
    AuthorizationError: 403,
    RateLimitError: 429,
    ExternalServiceError: 502,
    UpstoxError: 502,
    DownstoxError: 502,
    GeminiError: 502,
    ConfigurationError: 500,
    DatabaseError: 500,
    MarketClosedError: 409,
    InsufficientDataError: 422,
    StockPulseError: 500,
}