"""Logs and OpenTelemetry spans for the `OAuthSteps` methods that `OAuthApp` calls."""

import logging
import time
from collections.abc import Generator
from contextlib import contextmanager

from opentelemetry.trace import SpanKind, StatusCode

from mcp.client.oauth._errors import OAuthError, wrap_errors
from mcp.client.oauth._models import AuthContext
from mcp.client.oauth._urls import origin
from mcp.shared._otel import otel_span

logger = logging.getLogger("mcp.client.oauth")


def log_fields(context: AuthContext) -> dict[str, str | None]:
    return {
        "oauth_server": origin(context.server_url),  # The rest of the URL may contain a secret.
        "oauth_user_id": context.user_id,
        "oauth_account": context.account,
    }


@contextmanager
def traced_step(name: str, context: AuthContext) -> Generator[None]:
    """Record one log message and one span for a step, and wrap its exceptions in `OAuthError`."""
    server = origin(context.server_url)
    started_at = time.monotonic()
    reason, error_code = "interrupted", None
    with otel_span(
        f"oauth {name}",
        kind=SpanKind.INTERNAL,
        attributes={"mcp.server.origin": server},
        record_exception=False,
        set_status_on_exception=False,
    ) as span:
        try:
            with wrap_errors(f"OAuthSteps.{name}"):
                yield
            reason = None
        except OAuthError as exc:
            reason, error_code = exc.reason, exc.error_code
            raise
        finally:
            if reason:
                span.set_attribute("error.type", reason)
                span.set_status(StatusCode.ERROR)
            fields = {
                **log_fields(context),
                "oauth_step": name,
                "oauth_reason": reason,
                "oauth_error_code": error_code,
                "oauth_seconds": time.monotonic() - started_at,
            }
            logger.info("OAuth %s for %s: %s", name, server, reason or "ok", extra=fields)
