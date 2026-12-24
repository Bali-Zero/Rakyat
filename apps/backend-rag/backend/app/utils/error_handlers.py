"""
Standardized error handling utilities for routers.

Provides consistent error handling across all API endpoints.

Error response envelope (all endpoints should use this format):
    {
        "detail": "Human-readable message",
        "code": "machine_readable_code",   # optional, for programmatic handling
        "field": "field_name"              # optional, for validation errors
    }
"""

import logging
import re
from typing import Any

import asyncpg
from fastapi import HTTPException

from backend.app.utils.exception_place import exception_kind, exception_place

logger = logging.getLogger(__name__)

# SQLSTATE prefixes. The database refused a value: the same request fails again.
_REFUSED_VALUE = ("22", "23")
# It passes by itself: connection lost, deadlock, no resources, server stopping or
# cancelling, system error, read-only during a failover, lock not available.
_PASSING = ("08", "40", "53", "57", "58", "25006", "55P03")
# The driver has one class for a lost connection and for a misuse of it.
_LOST = re.compile(r"\b(connection|pool) is clos(ed|ing)\b")
# The words when the server drops a connection of the pool between two queries of a
# route: the pool takes it back at once. A route that uses it after giving it back gets
# the same words, so this one is a 503 and still an error line, with its place.
_TAKEN_BACK = "connection has been released back to the pool"


def api_error(
    status_code: int,
    message: str,
    code: str | None = None,
    field: str | None = None,
) -> HTTPException:
    """
    Create a standardized HTTPException with consistent detail envelope.

    Args:
        status_code: HTTP status code
        message: Human-readable error message
        code: Machine-readable error code (e.g. "not_found", "forbidden")
        field: Field name for validation errors

    Returns:
        HTTPException with structured detail dict
    """
    detail: dict[str, Any] = {"message": message}
    if code:
        detail["code"] = code
    if field:
        detail["field"] = field
    return HTTPException(status_code=status_code, detail=detail)


def handle_database_error(e: Exception) -> HTTPException:
    """
    Handle database errors consistently across all routers.

    Args:
        e: The exception that occurred

    Returns:
        HTTPException: Appropriate HTTP exception with user-friendly message
    """
    if isinstance(e, asyncpg.UniqueViolationError):
        logger.warning("Unique constraint violation: %s", type(e).__name__)
        return HTTPException(
            status_code=400,
            detail="A record with this information already exists",
        )

    if isinstance(e, asyncpg.ForeignKeyViolationError):
        logger.warning("Foreign key violation: %s", type(e).__name__)
        return HTTPException(status_code=400, detail="Referenced record does not exist")

    if isinstance(e, asyncpg.CheckViolationError):
        logger.warning("Check constraint violation: %s", type(e).__name__)
        return HTTPException(status_code=400, detail="Invalid data provided")

    if isinstance(e, asyncpg.PostgresError):
        state = e.sqlstate or ""
        if state.startswith(_REFUSED_VALUE):
            logger.warning("Value refused by the database: %s", exception_place(e))
            return HTTPException(status_code=400, detail="Invalid data provided")
        if not state or state.startswith(_PASSING):
            logger.error(f"Database error: {exception_kind(e)}")
            return HTTPException(status_code=503, detail="Database service temporarily unavailable")

    # Happens on the first request after a Fly.io cold start: a stale pool connection.
    # 503 so that the client tries again; the next request gets a fresh connection.
    taken_back = isinstance(e, asyncpg.InterfaceError) and _TAKEN_BACK in str(e)
    if taken_back or (isinstance(e, asyncpg.InterfaceError) and _LOST.search(str(e))):
        if taken_back:
            logger.error(f"DB connection lost, or used after its release: {exception_place(e)}")
        else:
            logger.warning("Stale DB connection (likely cold start): %s", exception_kind(e))
        return HTTPException(
            status_code=503,
            detail="Database connection temporarily unavailable. Please retry.",
            headers={"Retry-After": "3"},
        )

    # A defect: a missing column, a misused connection, any other exception. A 500 sends
    # an alert, a 503 does not. The place is in the message, not an argument: Sentry
    # groups by the template, and one template would be one issue for every defect.
    logger.error(f"Unexpected error: {exception_place(e)}")
    return HTTPException(status_code=500, detail="Internal server error")
