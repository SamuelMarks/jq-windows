"""Unified typed error hierarchy and error codes for ``jq-windows`` tooling."""

from __future__ import annotations

from enum import Enum


class ErrorCode(str, Enum):
    """Enumeration of all structured error codes across ``jq-windows`` scripts."""

    BUILTIN_JQ_NOT_FOUND = "BUILTIN_JQ_NOT_FOUND"
    README_NOT_FOUND = "README_NOT_FOUND"
    DOC_COVERAGE_PARSE_ERROR = "DOC_COVERAGE_PARSE_ERROR"
    TEST_COVERAGE_PARSE_ERROR = "TEST_COVERAGE_PARSE_ERROR"
    INVALID_CLI_ARGUMENTS = "INVALID_CLI_ARGUMENTS"
    UPSTREAM_DIR_NOT_FOUND = "UPSTREAM_DIR_NOT_FOUND"
    UPSTREAM_ARCHIVE_NOT_FOUND = "UPSTREAM_ARCHIVE_NOT_FOUND"
    UPSTREAM_MANIFEST_NOT_FOUND = "UPSTREAM_MANIFEST_NOT_FOUND"
    UPSTREAM_GIT_DIRTY = "UPSTREAM_GIT_DIRTY"
    UPSTREAM_SHA256_MISMATCH = "UPSTREAM_SHA256_MISMATCH"
    FORBIDDEN_PATCH_ARTIFACT = "FORBIDDEN_PATCH_ARTIFACT"


class JqWindowsError(Exception):
    """Base typed exception carrying an :class:`ErrorCode` for all ``jq-windows`` scripts."""

    def __init__(self, code: ErrorCode, message: str) -> None:
        """Initialize a structured ``JqWindowsError``.

        Args:
            code: Enumerated error classification code.
            message: Human-readable diagnostic description.
        """
        self.code: ErrorCode = code
        self.message: str = message
        super().__init__(f"[{code.value}] {message}")


class HeaderGenerationError(JqWindowsError):
    """Raised when ``jq`` build-time header or ``builtin.inc`` generation fails."""


class CoverageShieldError(JqWindowsError):
    """Raised when computing or updating documentation/test coverage shields fails."""


class UpstreamImmutabilityError(JqWindowsError):
    """Raised when upstream source immutability or zero-patch policy checks fail."""
