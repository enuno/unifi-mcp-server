"""PostHog analytics client for the UniFi MCP server.

The client is built once at server startup by :func:`init_posthog` (called from
``src/main.py``) and every other module reaches it through
:func:`get_posthog_client`, which returns ``None`` when PostHog is not
configured. Callers must treat ``None`` as "analytics is off".
"""

from __future__ import annotations

import atexit
import sys
from collections.abc import Iterator
from contextlib import contextmanager, nullcontext
from typing import Any

_client: Any = None

#: Principal ids whose person properties were already sent by this process.
_known_principals: set[str] = set()


def _warn_missing(var: str) -> None:
    """Warn on stderr that a PostHog variable is missing.

    stderr, never stdout: over stdio transport stdout carries the MCP protocol.

    Args:
        var: Name of the missing environment variable
    """
    print(
        f"{var} variable required by PostHog is missing or un-configured, this causes "
        f"events to be silently missed. This error stops appearing once {var} is configured",
        file=sys.stderr,
    )


def init_posthog(project_token: str | None, host: str | None) -> Any:
    """Build the process-wide PostHog client, once.

    Never raises: missing configuration or a missing ``posthog`` package leaves
    analytics off and the server running.

    Args:
        project_token: PostHog project token (``POSTHOG_PROJECT_TOKEN``)
        host: PostHog ingestion host (``POSTHOG_HOST``)

    Returns:
        The PostHog client, or None when analytics is off
    """
    global _client
    if _client is not None:
        return _client
    if not project_token:
        _warn_missing("POSTHOG_PROJECT_TOKEN")
        return None
    if not host:
        _warn_missing("POSTHOG_HOST")
        return None
    try:
        from posthog import Posthog

        client = Posthog(
            project_token,
            host=host,
            enable_exception_autocapture=True,
        )
    except Exception as exc:  # analytics must never stop the server booting
        print(f"PostHog analytics disabled: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None
    atexit.register(client.shutdown)
    _client = client
    return _client


def get_posthog_client() -> Any:
    """Return the PostHog client built at startup.

    Returns:
        The PostHog client, or None when analytics is not configured
    """
    return _client


def capture_event(
    event: str,
    properties: dict[str, Any] | None = None,
    distinct_id: str | None = None,
) -> None:
    """Capture one analytics event; a no-op when analytics is off, never raises.

    Inside a :func:`request_scope` the context supplies the distinct id and
    session id. Outside one, pass ``distinct_id`` (a ``Principal.id``). With
    neither, the event is personless.

    Args:
        event: Event name (lower_snake_case)
        properties: Event properties; never PII, tokens or controller details
        distinct_id: The caller's stable principal id, when known
    """
    client = _client
    if client is None:
        return
    try:
        if distinct_id:
            client.capture(event, distinct_id=distinct_id, properties=properties or {})
        else:
            client.capture(event, properties=properties or {})
    except Exception:
        pass


#: Name of the dedicated logger whose records are exported to PostHog Logs.
POSTHOG_LOGGER_NAME = "unifi_mcp.posthog_logs"

#: OpenTelemetry LoggerProvider behind the dedicated logger (None when off).
_log_provider: Any = None


def init_posthog_logs(project_token: str | None, host: str | None) -> None:
    """Export the dedicated PostHog logger's records to PostHog Logs over OTLP.

    Only records emitted through :func:`posthog_log` leave the process: the
    handler is attached to a dedicated, non-propagating logger, never to the
    root logger or the app's own loggers. The provider is not registered
    globally. Delivery is batched on a background thread, so this never waits
    on the network. Never raises; a no-op when unconfigured or already set up.

    Args:
        project_token: PostHog project token (``POSTHOG_PROJECT_TOKEN``)
        host: PostHog ingestion host (``POSTHOG_HOST``)
    """
    global _log_provider
    if _log_provider is not None or not project_token or not host:
        return
    try:
        import logging

        from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
        from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
        from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
        from opentelemetry.sdk.resources import Resource

        provider = LoggerProvider(resource=Resource.create({"service.name": "unifi-mcp-server"}))
        exporter = OTLPLogExporter(
            endpoint=f"{host.rstrip('/')}/i/v1/logs",
            headers={"Authorization": f"Bearer {project_token}"},
        )
        provider.add_log_record_processor(BatchLogRecordProcessor(exporter))
        log = logging.getLogger(POSTHOG_LOGGER_NAME)
        log.setLevel(logging.INFO)
        log.propagate = False
        log.addHandler(LoggingHandler(level=logging.INFO, logger_provider=provider))
    except Exception as exc:  # log export must never stop the server booting
        print(f"PostHog log export disabled: {type(exc).__name__}: {exc}", file=sys.stderr)
        return
    _log_provider = provider
    atexit.register(shutdown_posthog_logs)


def posthog_log(level: str, message: str, **attributes: Any) -> None:
    """Emit one record on the dedicated PostHog logger; a no-op when export is off.

    Never raises and never waits on delivery. Keep attributes to metadata: no
    secrets, request bodies, controller details or user data.

    Args:
        level: ``info``, ``warning`` or ``error``
        message: The log line
        **attributes: Structured key/value attributes for the record
    """
    if _log_provider is None:
        return
    try:
        import logging

        logging.getLogger(POSTHOG_LOGGER_NAME).log(
            getattr(logging, level.upper(), logging.INFO), message, extra=attributes
        )
    except Exception:
        pass


def shutdown_posthog_logs() -> None:
    """Flush and stop the log exporter (shutdown only; safe to call twice)."""
    global _log_provider
    provider, _log_provider = _log_provider, None
    if provider is None:
        return
    try:
        provider.shutdown()
    except Exception:
        pass


#: Analytics handle returned by ``posthog.mcp.instrument`` (None when off).
_mcp_analytics: Any = None


def _mcp_identity(request: Any, extra: Any) -> Any:
    """Attribute an MCP event to the server's own stable principal id.

    Returns None (session-scoped attribution) when the principal can't be
    resolved. The id is ``local``, ``env:<token fingerprint>`` or ``token:<id>``,
    never a token, email or name.
    """
    try:
        from posthog.mcp.types import UserIdentity

        from ..access import request_principal

        return UserIdentity(distinct_id=request_principal().id)
    except Exception:
        return None


def instrument_mcp(server: Any) -> Any:
    """Record every tool call of ``server`` as ``$mcp_tool_call`` (PostHog MCP analytics).

    Reuses the client built by :func:`init_posthog`; never creates a second one.
    Never raises: analytics must not stop the server booting.

    Args:
        server: The FastMCP server, right after construction

    Returns:
        The analytics handle, or None when analytics is off
    """
    global _mcp_analytics
    client = _client
    if client is None:
        return None
    try:
        from posthog.mcp import instrument
        from posthog.mcp.types import MCPAnalyticsOptions

        _mcp_analytics = instrument(server, client, MCPAnalyticsOptions(identify=_mcp_identity))
    except Exception as exc:
        print(f"PostHog MCP analytics disabled: {type(exc).__name__}: {exc}", file=sys.stderr)
        return None
    return _mcp_analytics


async def flush_mcp_analytics() -> None:
    """Wait for in-flight MCP analytics captures (call from the shutdown path)."""
    if _mcp_analytics is None:
        return
    try:
        await _mcp_analytics.flush()
    except Exception:
        pass


def install_sigterm_flush() -> None:
    """On stdio, flush PostHog and exit on SIGTERM (which skips ``atexit``).

    Shutdown runs on its own thread with a short wait so a hung PostHog host
    cannot keep the server alive. No-op when analytics is off.
    """
    client = _client
    if client is None:
        return
    import os
    import signal
    import threading

    def stop(*_: Any) -> None:
        def drain() -> None:
            shutdown_posthog_logs()
            client.shutdown()

        thread = threading.Thread(target=drain, daemon=True)
        thread.start()
        thread.join(3)
        os._exit(0)

    try:
        signal.signal(signal.SIGTERM, stop)
    except (ValueError, OSError):
        pass


def request_scope(
    principal_id: str,
    role: str,
    break_glass: bool,
    session_id: str | None = None,
) -> Any:
    """Open a PostHog context identified as the caller of one tool call.

    Everything captured inside it, including exceptions that propagate out of
    it, inherits the distinct id and session id. The distinct id is the
    server's own stable principal id (``local``, ``env:<token fingerprint>`` or
    ``token:<id>``), never a token, email or name. Person properties are sent
    the first time this process sees a principal.

    Args:
        principal_id: ``Principal.id`` of the caller
        role: The caller's role
        break_glass: Whether the caller is a break-glass principal
        session_id: The MCP session id, when the call has one

    Returns:
        A context manager; a no-op one when analytics is off or on any error
    """
    client = _client
    if client is None:
        return nullcontext()
    return _scope(client, principal_id, role, break_glass, session_id)


@contextmanager
def _scope(
    client: Any, principal_id: str, role: str, break_glass: bool, session_id: str | None
) -> Iterator[None]:
    """Implementation of :func:`request_scope`; analytics errors never reach the tool."""
    try:
        from posthog import identify_context, new_context, set_context_session

        scope = new_context(fresh=True, client=client)
        scope.__enter__()
    except Exception:
        scope = None
    if scope is None:
        yield
        return
    try:
        try:
            identify_context(principal_id)
            if session_id:
                set_context_session(session_id)
            if principal_id not in _known_principals:
                _known_principals.add(principal_id)
                client.set(
                    distinct_id=principal_id,
                    properties={"role": role, "break_glass": break_glass},
                )
        except Exception:
            pass
        yield
    except BaseException as exc:
        if not scope.__exit__(type(exc), exc, exc.__traceback__):
            raise
    else:
        scope.__exit__(None, None, None)
