"""
Error Monitoring Middleware
Captures 4xx/5xx HTTP errors and sends alerts
"""

import logging
import time
import traceback
import uuid
from collections.abc import Callable
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from backend.app.utils.logging_utils import sanitize_log_path
from backend.middleware.visa_oracle_privacy import (
    get_or_create_private_request_id,
    is_private_visa_evaluation,
)

logger = logging.getLogger(__name__)

# Cooldown period for latency alerts (seconds) — one alert per path per period
LATENCY_ALERT_COOLDOWN_SECONDS = 300  # 5 min per path (digest hourly gestisce throttling)

TRACE_FRAMES = 15
TRACE_CAUSES = 3


def exception_kind(exc: BaseException) -> str:
    """The class of an exception, with the SQLSTATE of a database error."""
    sqlstate = getattr(exc, "sqlstate", None)
    name = f"{type(exc).__module__}.{type(exc).__qualname__}"
    return f"{name} (SQLSTATE {sqlstate})" if isinstance(sqlstate, str) else name


def _own_frames(exc: BaseException) -> str:
    """The frames outside the installed libraries and the one that raised, innermost last."""
    frames = traceback.extract_tb(exc.__traceback__)
    kept = [
        frame for frame in frames if frame is frames[-1] or "site-packages" not in frame.filename
    ]
    return "".join(traceback.format_list(kept[-TRACE_FRAMES:]))


def exception_place(exc: BaseException) -> str:
    """Where an exception and what caused it come from, the first cause last.

    Frames only: the exception's text is left out because it can carry row values.
    """
    parts: list[str] = []
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen and len(parts) < TRACE_CAUSES:
        seen.add(id(current))
        members = current.exceptions if isinstance(current, BaseExceptionGroup) else ()  # noqa: F821
        # The server puts a route's exception in a group and takes it out again: that
        # group shows up as the context of its own member and says nothing.
        if not any(id(member) in seen for member in members):
            parts.append(f"{exception_kind(current)}\n{_own_frames(current)}")
            if members:
                current = members[0]
                continue
        current = current.__cause__ or (
            None if current.__suppress_context__ else current.__context__
        )
    return "caused by ".join(parts)


class ErrorMonitoringMiddleware(BaseHTTPMiddleware):
    """
    Middleware to monitor HTTP errors and send alerts for 4xx/5xx responses
    """

    def __init__(self, app, alert_service=None) -> None:
        super().__init__(app)
        self.alert_service = alert_service
        self._latency_alert_last_sent: dict[str, float] = {}
        # enabled is evaluated per-request to support startup/lazy init via app.state
        if alert_service is not None:
            logger.info("✅ ErrorMonitoringMiddleware initialized with AlertService")
        else:
            logger.info(
                "ℹ️ ErrorMonitoringMiddleware initialized without AlertService (will use app.state if available)",
            )

    def _resolve_alert_service(self, request: Request):
        if self.alert_service is not None:
            return self.alert_service
        return getattr(request.app.state, "alert_service", None)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        """
        Process request and monitor for errors.

        Request ID is owned by RequestTracingMiddleware (runs earlier in the
        stack). We only generate a new UUID when this middleware is used in
        isolation (e.g., a minimal test harness without the tracing layer).
        """

        def _as_id(value: Any) -> str | None:
            return value if isinstance(value, str) and value else None

        private_evaluation = is_private_visa_evaluation(request.method, request.url.path)
        request_id = (
            get_or_create_private_request_id(request)
            if private_evaluation
            else (
                _as_id(getattr(request.state, "request_id", None))
                or _as_id(getattr(request.state, "correlation_id", None))
                or str(uuid.uuid4())
            )
        )
        request.state.request_id = request_id
        log_path = sanitize_log_path(request.url.path)

        # Record start time
        start_time = time.time()

        try:
            # Process request
            response = await call_next(request)

            # Calculate duration
            duration_ms = (time.time() - start_time) * 1000

            # Check if response is an error (4xx or 5xx)
            if response.status_code >= 400:
                await self._handle_error_response(
                    request=request,
                    response=response,
                    request_id=request_id,
                    duration_ms=duration_ms,
                )

            # Check for high latency
            alert_service = self._resolve_alert_service(request)
            if alert_service is not None:
                from backend.app.core.config import settings

                # Webhook paths do AI processing (15-30s normal), skip latency alerts
                # Webhook paths do AI processing (15-30s normal), skip latency alerts
                skip_latency = request.url.path in (
                    "/health",
                    "/webhook/instagram",
                    "/webhook/whatsapp",
                    "/webhook/telegram",
                    "/webhook/twitter",
                )
                if duration_ms > settings.latency_alert_threshold_ms and not skip_latency:
                    # Cooldown: only send one alert per path per 5 minutes
                    now = time.time()
                    path_key = log_path
                    last_sent = self._latency_alert_last_sent.get(path_key, 0)
                    if now - last_sent >= LATENCY_ALERT_COOLDOWN_SECONDS:
                        self._latency_alert_last_sent[path_key] = now
                        try:
                            await alert_service.send_latency_alert(
                                duration_ms=duration_ms,
                                method=request.method,
                                path=log_path,
                                threshold_ms=settings.latency_alert_threshold_ms,
                                request_id=request_id,
                                user_agent=(
                                    None
                                    if private_evaluation
                                    else request.headers.get("user-agent")
                                ),
                            )
                        except Exception as e:
                            logger.error("Failed to send latency alert: %s", e)

            # Add request ID to response headers
            response.headers["X-Request-ID"] = request_id

            return response

        except Exception as exc:
            # Handle unhandled exceptions
            if private_evaluation:
                logger.error("Visa Oracle evaluation raised an unhandled exception")
            else:
                # In the message, not as arguments: Sentry groups by the template, and one
                # template would make a single issue of every unexpected error.
                logger.error(
                    f"Unhandled exception in request {request_id} "
                    f"({request.method} {log_path}): {exception_place(exc)}",
                )

            # Calculate duration
            duration_ms = (time.time() - start_time) * 1000

            # Send alert for server error
            alert_service = self._resolve_alert_service(request)
            if alert_service is not None:
                try:
                    await alert_service.send_http_error_alert(
                        status_code=500,
                        method=request.method,
                        path=log_path,
                        error_detail=(
                            "Visa Oracle evaluation failed"
                            if private_evaluation
                            else exception_kind(exc)
                        ),
                        request_id=request_id,
                        user_agent=(
                            None if private_evaluation else request.headers.get("user-agent")
                        ),
                    )
                except Exception as alert_exc:
                    logger.error("Failed to send alert for exception: %s", alert_exc)

            # Return error response
            return JSONResponse(
                status_code=500,
                content={
                    "detail": "Internal server error",
                    "request_id": request_id,
                    "error": (
                        str(exc)
                        if logger.level == logging.DEBUG and not private_evaluation
                        else "Internal server error"
                    ),
                },
                headers={"X-Request-ID": request_id},
            )

    async def _handle_error_response(
        self,
        request: Request,
        response: Response,
        request_id: str,
        duration_ms: float,
    ):
        """
        Handle error response (4xx/5xx)
        """
        status_code = response.status_code
        method = request.method
        raw_path = request.url.path
        path = sanitize_log_path(raw_path)
        private_evaluation = is_private_visa_evaluation(method, raw_path)
        user_agent = None if private_evaluation else request.headers.get("user-agent", "Unknown")

        # Suppress noisy logs for known non-critical patterns
        _suppressed_patterns = {
            401: ("/api/dashboard/",),  # Browser tabs with expired JWT
            404: ("/api/drive/",),  # Deleted Drive folders
        }
        is_suppressed = any(path.startswith(p) for p in _suppressed_patterns.get(status_code, ()))

        if is_suppressed:
            logger.debug("[%s] %s %s → %s (suppressed)", request_id, method, path, status_code)
            return

        # Log error
        if private_evaluation:
            logger.warning(
                "Visa Oracle evaluation returned %s in %.2fms",
                status_code,
                duration_ms,
            )
        else:
            logger.warning(
                f"[{request_id}] {method} {path} → {status_code} "
                f"({duration_ms:.2f}ms) | UA: {user_agent[:50]}",
            )

        # Send alert if enabled and if it's a server error (5xx) or critical client error
        alert_service = self._resolve_alert_service(request)
        if alert_service is not None:
            # Only alert for:
            # - All 5xx errors (except 503 transient)
            # - 403 (Forbidden) - potential security issue
            # A 429 is the rate limiter doing its job: it is counted there, by
            # threshold (`get_rate_limit_stats`), and never paged.
            should_alert = (status_code >= 500 and status_code != 503) or status_code == 403

            if should_alert:
                try:
                    # Try to extract error detail from response body
                    error_detail = "Visa Oracle evaluation failed" if private_evaluation else None
                    import json as _json

                    if not private_evaluation:
                        try:
                            if hasattr(response, "body"):
                                body = response.body
                                if isinstance(body, bytes):
                                    body_json = _json.loads(body.decode())
                                    error_detail = body_json.get("detail", body_json.get("message"))
                        except (
                            _json.JSONDecodeError,
                            UnicodeDecodeError,
                            AttributeError,
                        ) as parse_exc:
                            logger.debug("could not parse error response body: %s", parse_exc)

                    await alert_service.send_http_error_alert(
                        status_code=status_code,
                        method=method,
                        path=path,
                        error_detail=error_detail,
                        request_id=request_id,
                        user_agent=user_agent,
                    )
                except Exception as exc:
                    logger.error("Failed to send error alert: %s", exc)


def create_error_monitoring_middleware(alert_service: Any = None) -> Any:
    """
    Factory function to create ErrorMonitoringMiddleware

    Args:
        alert_service: Optional AlertService instance

    Returns:
        ErrorMonitoringMiddleware instance
    """

    def middleware_factory(app: Any) -> Any:
        return ErrorMonitoringMiddleware(app, alert_service)

    return middleware_factory
