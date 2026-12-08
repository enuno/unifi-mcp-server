"""Shared, stable response helpers for MCP tool calls."""

from typing import Any

from .audit import log_audit
from .sanitize import sanitize_log_message


def dry_run_update_result(
    logger: Any,
    operation: str,
    parameters: dict[str, Any],
    site_id: str,
    log_message: str,
) -> dict[str, Any]:
    """Log and audit the common ``would_update`` dry-run response."""
    logger.info(sanitize_log_message(log_message))
    log_audit(
        operation=operation,
        parameters=parameters,
        result="dry_run",
        site_id=site_id,
        dry_run=True,
    )
    return {"dry_run": True, "would_update": parameters}
