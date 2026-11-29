"""Network diagnostics MCP tools."""

import re
import time
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from ..api import UniFiClient
from ..config import APIType, Settings
from ..models.diagnostics import (
    NetworkReference,
    RecentStatisticsSeries,
    SpeedTestResult,
    StatisticsSource,
    StatisticsSourceResult,
)
from ..utils import (
    STATISTICS_RESET_NOTE,
    APIError,
    ResourceNotFoundError,
    ValidationError,
    coerce_bool,
    get_logger,
    log_audit,
    sanitize_log_message,
    validate_confirmation,
    validate_mac_address,
    validate_site_id,
)
from ..utils.tool_kind import read_tool, write_tool


@read_tool
async def get_network_references(
    site_id: str, network_id: str, settings: Settings
) -> dict[str, Any]:
    """Get references to a network from other resources.

    Args:
        site_id: Site identifier
        network_id: Network identifier
        settings: Application settings

    Returns:
        Dictionary with network reference information
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        response = await client.get(f"/ea/sites/{site_id}/rest/networkconf/{network_id}/references")
        data = response.get("data", {}) if isinstance(response, dict) else {}
        if not isinstance(data, dict):
            data = {}

        references_data = data.get("referenceResources", []) if isinstance(data, dict) else []
        references = [NetworkReference(**ref).model_dump() for ref in references_data]

        logger.info(
            sanitize_log_message(f"Retrieved {len(references)} references for network {network_id}")
        )
        return {
            "network_id": network_id,
            "site_id": site_id,
            "references": references,
        }


@write_tool
async def run_speed_test(
    site_id: str,
    settings: Settings,
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Initiate a WAN speed test on the site.

    Args:
        site_id: Site identifier
        settings: Application settings
        confirm: Must be true to apply the change (required unless dry_run)
        dry_run: Preview the change without applying it

    Returns:
        Dictionary with speed test initiation status
    """
    validate_confirmation(confirm, "start a speed test", dry_run)
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    if coerce_bool(dry_run):
        return {"dry_run": True, "operation": "run_speed_test", "site_id": site_id}

    async with UniFiClient(settings) as client:
        await client.authenticate()

        response = await client.post(
            f"/ea/sites/{site_id}/cmd/devmgr",
            json_data={"cmd": "speedtest"},
        )
        data = response.get("data", {}) if isinstance(response, dict) else response
        if not isinstance(data, dict):
            data = {"status": "started"}

        logger.info(sanitize_log_message(f"Initiated speed test for site '{site_id}'"))
        return {
            "site_id": site_id,
            "status": data.get("status", "started"),
            "test_id": data.get("test_id"),
        }


@read_tool
async def get_speed_test_status(site_id: str, settings: Settings) -> dict[str, Any]:
    """Get the current status of a running or completed speed test.

    The state lives on the gateway's ``stat/device`` record: a
    ``speedtest-status`` object carries the last result
    (``xput_download``/``xput_upload`` in Mbps, ``latency`` in ms,
    ``rundate`` in epoch seconds, per-phase ``status_*`` codes), the
    ``uplink`` object carries the outcome string, and
    ``speedtest-pending-interfaces`` is non-empty while a test runs —
    verified live on Network 10.5.67. The
    ``cmd/devmgr/speedtest-status`` resource this tool previously GETed
    does not exist on any controller, so every call 404'd.

    Args:
        site_id: Site identifier
        settings: Application settings

    Returns:
        Dictionary with speed test status and results; fields the gateway
        does not report are omitted
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        # stat/device is the record that carries speedtest-status --
        # matching the docstring and the route verified live.
        response = await client.get(f"/ea/sites/{site_id}/stat/device")
        devices = response.get("data", []) if isinstance(response, dict) else response

        gateway = None
        for device in devices if isinstance(devices, list) else []:
            if not isinstance(device, dict):
                continue
            # Gateways report type "ugw"/"udm"/"uxg" -- the same set sites.py
            # counts. "usg" is a model-string token (helpers.py), never a
            # device type, so it matched nothing while a real USG went unfound
            # whenever it had no speedtest-status key to fall back on.
            if "speedtest-status" in device or device.get("type") in ("ugw", "udm", "uxg"):
                gateway = device
                break
        if gateway is None:
            raise APIError(
                "No gateway device on this site reports speed test state; "
                "speed tests run on the gateway."
            )

        status_obj = gateway.get("speedtest-status")
        if not isinstance(status_obj, dict) or not status_obj:
            logger.info(sanitize_log_message(f"No speed test recorded yet for site '{site_id}'"))
            return {
                "status": "no_result",
                "message": "The gateway has not recorded a speed test yet. "
                "Start one with run_speed_test.",
            }

        uplink = gateway.get("uplink") or {}
        running = bool(gateway.get("speedtest-pending-interfaces"))
        rundate = status_obj.get("rundate")
        server = status_obj.get("server") or {}

        speed_test = SpeedTestResult(
            status="running" if running else (uplink.get("speedtest_status") or "unknown"),
            download_speed_mbps=status_obj.get("xput_download"),
            upload_speed_mbps=status_obj.get("xput_upload"),
            ping_ms=status_obj.get("latency"),
            timestamp=(
                datetime.fromtimestamp(rundate, tz=UTC).isoformat()
                if isinstance(rundate, int | float)
                else None
            ),
            server_name=server.get("provider"),
        )
        logger.info(sanitize_log_message(f"Retrieved speed test status for site '{site_id}'"))
        return speed_test.model_dump(exclude_none=True)


@read_tool
async def get_speed_test_history(
    site_id: str, settings: Settings, hours: int = 168
) -> dict[str, Any]:
    """Get historical speed test results for a site.

    Reads the ``stat/report/archive.speedtest`` report — the route the
    controller actually stores results under. The previous
    ``rest/speedtest`` resource does not exist and failed every call with
    ``api.err.InvalidObject``.

    Args:
        site_id: Site identifier
        settings: Application settings
        hours: How far back to look (default 168 = 7 days)

    Returns:
        ``{"results": [...]}``, oldest first. An empty history adds
        ``statistics_note`` — after a UniFi Network 11 upgrade the
        statistics engine resets, so an empty archive is expected, not
        an outage (DEVELOPMENT_PLAN.md §4 Phase 8, N3).
    """
    site_id = validate_site_id(site_id)
    logger = get_logger(__name__, settings.log_level)

    try:
        hours = int(hours)
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"hours must be an integer, got {hours!r}") from exc
    if hours < 1:
        raise ValidationError(f"hours must be at least 1, got {hours}")

    end_ms = int(time.time() * 1000)
    start_ms = end_ms - hours * 3600 * 1000

    async with UniFiClient(settings) as client:
        await client.authenticate()

        response = await client.post(
            f"/ea/sites/{site_id}/stat/report/archive.speedtest",
            json_data={
                "attrs": ["time", "xput_download", "xput_upload", "latency"],
                "start": start_ms,
                "end": end_ms,
            },
        )
        data = response.get("data", []) if isinstance(response, dict) else response
        if not isinstance(data, list):
            data = []

        # Archive entries report xput_* in Mbps, latency in ms and time in
        # epoch milliseconds; translate to this module's result shape.
        # Sort explicitly: the docstring promises oldest first, and the
        # report's own ordering is not guaranteed.
        rows = sorted(
            (item for item in data if isinstance(item, dict)),
            key=lambda item: item.get("time") or 0,
        )
        results = []
        for item in rows:
            ts = item.get("time")
            results.append(
                SpeedTestResult(
                    id=item.get("_id"),
                    download_speed_mbps=item.get("xput_download"),
                    upload_speed_mbps=item.get("xput_upload"),
                    ping_ms=item.get("latency"),
                    timestamp=(
                        datetime.fromtimestamp(ts / 1000, tz=UTC).isoformat()
                        if isinstance(ts, int | float)
                        else None
                    ),
                ).model_dump(exclude_none=True)
            )

        logger.info(
            sanitize_log_message(
                f"Retrieved {len(results)} speed test results for site '{site_id}'"
            )
        )
        payload: dict[str, Any] = {"results": results}
        if not results:
            payload["statistics_note"] = STATISTICS_RESET_NOTE
        return payload


async def _spectrum_scan_targets(
    client: UniFiClient, site_id: str, ap_mac: str | None
) -> list[str]:
    """Resolve which access points to query for spectrum data.

    Args:
        client: Authenticated API client
        site_id: Site identifier
        ap_mac: Explicit AP MAC, or None to enumerate the site's APs

    Returns:
        List of AP MAC addresses
    """
    if ap_mac:
        return [ap_mac]
    response = await client.get(f"/ea/sites/{site_id}/devices")
    devices = response.get("data", []) if isinstance(response, dict) else response
    if not isinstance(devices, list):
        return []
    return [
        d["mac"] for d in devices if isinstance(d, dict) and d.get("type") == "uap" and d.get("mac")
    ]


@read_tool
async def get_spectrum_scan(
    site_id: str, settings: Settings, ap_mac: str | None = None
) -> dict[str, Any]:
    """Get RF spectrum scan state and results.

    Spectrum data is per access point: the route is
    ``stat/spectrum-scan/{ap_mac}``. The previous site-wide
    ``stat/spectrumscan`` path does not exist and 404'd on every call.
    Without ``ap_mac``, every AP on the site is queried.

    An AP that has never run an RF scan reports empty ``spectrum_table``
    lists — run a scan from the controller first if results are expected.

    Args:
        site_id: Site identifier
        settings: Application settings
        ap_mac: Optional single AP to query

    Returns:
        Dictionary with per-AP scan state and radio tables
    """
    site_id = validate_site_id(site_id)
    if ap_mac is not None:
        # Fail fast with a clear ValidationError rather than interpolating a
        # malformed value into the request path.
        ap_mac = validate_mac_address(ap_mac)
    logger = get_logger(__name__, settings.log_level)

    async with UniFiClient(settings) as client:
        await client.authenticate()

        aps: list[dict[str, Any]] = []
        for mac in await _spectrum_scan_targets(client, site_id, ap_mac):
            response = await client.get(f"/ea/sites/{site_id}/stat/spectrum-scan/{mac}")
            data = response.get("data", []) if isinstance(response, dict) else response
            for entry in data if isinstance(data, list) else []:
                if isinstance(entry, dict):
                    aps.append(entry)

        logger.info(
            sanitize_log_message(f"Retrieved spectrum state for {len(aps)} APs in '{site_id}'")
        )
        return {"site_id": site_id, "aps": aps}


@read_tool
async def list_spectrum_interference(
    site_id: str, settings: Settings, ap_mac: str | None = None
) -> list[dict[str, Any]]:
    """List spectrum interference entries from RF scans.

    Flattens each AP radio's ``spectrum_table`` (see
    :func:`get_spectrum_scan` for the route story). Entries are passed
    through as the controller reports them, annotated with the AP MAC and
    radio; an empty list usually means no RF scan has been run.

    Args:
        site_id: Site identifier
        settings: Application settings
        ap_mac: Optional single AP to query

    Returns:
        List of interference entries across all queried APs
    """
    site_id = validate_site_id(site_id)
    scan = await get_spectrum_scan(site_id, settings, ap_mac=ap_mac)

    logger = get_logger(__name__, settings.log_level)
    entries: list[dict[str, Any]] = []
    for ap in scan.get("aps", []):
        for radio_scan in ap.get("scans", []) or []:
            if not isinstance(radio_scan, dict):
                continue
            for row in radio_scan.get("spectrum_table", []) or []:
                if isinstance(row, dict):
                    # Annotations come last so a controller-provided key of
                    # the same name can never overwrite them.
                    entries.append(
                        {
                            **row,
                            "ap_mac": ap.get("mac"),
                            "radio": radio_scan.get("radio"),
                            "radio_name": radio_scan.get("name"),
                        }
                    )

    logger.info(
        sanitize_log_message(f"Retrieved {len(entries)} interference entries for '{site_id}'")
    )
    return entries


# Report archive intervals and subjects the controller maintains. Attrs
# differ by subject; "time" is always required for a usable series.
REPORT_INTERVALS = ("5minutes", "hourly", "daily", "monthly")
REPORT_SUBJECTS = ("site", "ap", "user", "gw")

_DEFAULT_REPORT_ATTRS: dict[str, list[str]] = {
    "site": [
        "time",
        "bytes",
        "wlan_bytes",
        "num_sta",
        "wlan-num_sta",
        "wan-tx_bytes",
        "wan-rx_bytes",
    ],
    # Airtime attrs are band-prefixed in the archives ("ng-"/"na-"); the
    # bare "cu_total" family exists in live stat/device blobs but comes
    # back empty from stat/report (verified live on Network 10.5).
    "ap": [
        "time",
        "bytes",
        "num_sta",
        "ng-cu_total",
        "ng-cu_self_rx",
        "ng-cu_self_tx",
        "na-cu_total",
        "na-cu_self_rx",
        "na-cu_self_tx",
    ],
    "user": ["time", "rx_bytes", "tx_bytes", "signal"],
    # Gateway latency is not archived on stat/report (verified live on
    # Network 10.5) — read it from live monitoring surfaces instead.
    "gw": ["time", "mem", "cpu", "wan-rx_bytes", "wan-tx_bytes"],
}


@read_tool
async def get_historical_stats(
    site_id: str,
    settings: Settings,
    subject: str = "ap",
    interval: str = "hourly",
    hours: int = 24,
    macs: list[str] | str | None = None,
    attrs: list[str] | None = None,
    source: str = "legacy",
) -> dict[str, Any]:
    """Read archived time-series statistics from the controller.

    The controller keeps rollup archives on
    ``stat/report/{interval}.{subject}`` — the only place historical
    airtime, per-client signal, and gateway latency live. Instantaneous
    tools answer "now"; this answers "since when" and "how often".

    Args:
        site_id: Site identifier
        settings: Application settings
        subject: What the series describes — "site", "ap" (per-AP
            airtime/clients), "user" (per-client traffic/signal), or
            "gw" (gateway cpu/mem/WAN latency)
        interval: Rollup granularity — "5minutes", "hourly", "daily",
            or "monthly" (5-minute archives are retained briefly;
            hourly/daily reach back much further)
        hours: Window ending now (default 24)
        macs: Optional MAC or list of MACs to filter to specific
            devices/clients (required in practice for "user" series)
        attrs: Report attributes to request; defaults per subject.
            "time" is always included
        source: Which statistics engine to read. "legacy" (default) reads
            the ``stat/report`` archive exactly as before. "auto" asks the
            controller (``stats/source``) and, when it reports MODERN and
            ``subject`` is "site", reads the MODERN ``wanBySite`` series
            instead. Any call the MODERN series cannot honour (another
            subject, ``macs``, ``attrs``, more than 720 hours, a non-local
            API mode, or a site UUID instead of the classic identifier)
            stays on the legacy archive, which Network 11 still serves, and
            the result's ``source_note`` says why. "modern" forces the MODERN
            series and refuses those same calls.

    Returns:
        Legacy: ``{"source": "LEGACY", "samples": [...]}``, oldest first,
        each sample carrying epoch-ms ``time``. An empty series adds
        ``statistics_note`` — after a UniFi Network 11 upgrade the
        statistics engine resets, so an empty archive is expected, not an
        outage (DEVELOPMENT_PLAN.md §4 Phase 8, N3).
        MODERN: ``{"source": "MODERN", "series": {...}}`` where ``series``
        is the :func:`get_recent_statistics_series` result for the
        ``wanBySite`` schema (``rxBytes``/``txBytes``) over the smallest
        period covering ``hours``. ``interval`` does not apply: the period
        fixes the bucket width.
    """
    site_id = validate_site_id(site_id)
    if interval not in REPORT_INTERVALS:
        raise ValidationError(f"interval must be one of {REPORT_INTERVALS}, got '{interval}'")
    if subject not in REPORT_SUBJECTS:
        raise ValidationError(f"subject must be one of {REPORT_SUBJECTS}, got '{subject}'")
    if not 1 <= hours <= 2160:
        raise ValidationError(f"hours must be between 1 and 2160, got {hours}")
    requested_source = str(source).strip().lower()
    if requested_source not in _HISTORICAL_SOURCES:
        raise ValidationError(
            f"source must be one of {sorted(_HISTORICAL_SOURCES)}, got '{source}'"
        )
    # Why the MODERN engine cannot serve this call, decided before any I/O.
    # "modern" refuses on it; "auto" stays on the legacy archive and says why.
    modern_blocker = _modern_blocker(site_id, settings, subject, hours, macs, attrs)
    if requested_source == "modern" and modern_blocker:
        raise ValidationError(f"source='modern' cannot serve this call: {modern_blocker}")
    if isinstance(macs, str):
        macs = [macs]
    if macs is not None:
        macs = [validate_mac_address(m) for m in macs]
    logger = get_logger(__name__, settings.log_level)

    requested = list(attrs) if attrs else list(_DEFAULT_REPORT_ATTRS[subject])
    if "time" not in requested:
        requested.insert(0, "time")

    now_ms = int(time.time() * 1000)
    body: dict[str, Any] = {
        "attrs": requested,
        "start": now_ms - hours * 3600 * 1000,
        "end": now_ms,
    }
    if macs:
        body["macs"] = macs

    async with UniFiClient(settings) as client:
        await client.authenticate()

        use_modern = requested_source == "modern" or (
            requested_source == "auto"
            and modern_blocker is None
            and await _probe_statistics_source(client, settings) == "MODERN"
        )
        if use_modern:
            series = await _read_recent_series(
                client,
                settings,
                site_id=site_id,
                schema=_MODERN_SUBJECT_SCHEMAS[subject],
                period=_modern_period_for(hours),
                end_ms=int(time.time() * 1000),
                projected=list(_DEFAULT_STATS_VALUES),
            )
            logger.info(
                sanitize_log_message(
                    f"Retrieved MODERN {series.series_schema} series for '{site_id}' "
                    f"(period {series.period}, last {hours}h)"
                )
            )
            modern: dict[str, Any] = {
                "source": "MODERN",
                "series": series.model_dump(by_alias=True),
            }
            if not series.data:
                modern["statistics_note"] = STATISTICS_RESET_NOTE
            return modern

        response = await client.post(
            f"/ea/sites/{site_id}/stat/report/{interval}.{subject}",
            json_data=body,
        )
        data = response.get("data", []) if isinstance(response, dict) else response
        samples = [s for s in (data if isinstance(data, list) else []) if isinstance(s, dict)]
        samples.sort(key=lambda s: s.get("time") or 0)

        logger.info(
            sanitize_log_message(
                f"Retrieved {len(samples)} {interval}.{subject} samples for '{site_id}' "
                f"(last {hours}h)"
            )
        )
        result: dict[str, Any] = {"source": "LEGACY", "samples": samples}
        if requested_source == "auto" and modern_blocker:
            result["source_note"] = f"Read from the legacy archive: {modern_blocker}"
        if not samples:
            result["statistics_note"] = STATISTICS_RESET_NOTE
        return result


@write_tool
async def start_spectrum_scan(
    site_id: str,
    settings: Settings,
    ap_mac: str = "",
    confirm: bool | str = False,
    dry_run: bool | str = False,
) -> dict[str, Any]:
    """Start an RF spectrum scan on an access point.

    DISRUPTIVE: the AP takes its radios offline for the duration of the
    scan (typically 5-10 minutes) and every client on it is dropped —
    they must roam elsewhere or wait. Run during a quiet window. Read
    results with :func:`get_spectrum_scan` /
    :func:`list_spectrum_interference`; the scan state reports
    ``spectrum_scanning`` true until the scan completes.

    Args:
        site_id: Site identifier
        settings: Application settings
        ap_mac: MAC address of the AP to scan
        confirm: Confirmation flag (required — clients will drop)
        dry_run: If True, preview without starting the scan

    Returns:
        Dictionary with the scan request status
    """
    site_id = validate_site_id(site_id)
    validate_confirmation(confirm, "spectrum scan", dry_run)
    dry_run = coerce_bool(dry_run)
    ap_mac = validate_mac_address(ap_mac)
    logger = get_logger(__name__, settings.log_level)

    if dry_run:
        return {"dry_run": True, "would_scan": ap_mac, "warning": "clients on this AP will drop"}

    async with UniFiClient(settings) as client:
        await client.authenticate()

        await client.post(
            f"/ea/sites/{site_id}/cmd/devmgr",
            json_data={"cmd": "spectrum-scan", "mac": ap_mac},
        )
        log_audit(
            operation="start_spectrum_scan",
            parameters={"site_id": site_id, "ap_mac": ap_mac},
            result="success",
            site_id=site_id,
        )
        logger.info(sanitize_log_message(f"Spectrum scan started on {ap_mac}"))
        return {"success": True, "ap_mac": ap_mac, "status": "scan started"}


_STATS_PERIODS = frozenset({"HOUR", "DAY", "WEEK", "MONTH"})
_STATS_IDENTIFIER_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{0,63}")
_DEFAULT_STATS_VALUES = ("rxBytes", "txBytes")

_HISTORICAL_SOURCES = frozenset({"legacy", "auto", "modern"})
#: Report subjects with a documented MODERN schema. Only the site-level WAN
#: series (``wanBySite``) is documented; ap/user/gw stay on ``stat/report``.
_MODERN_SUBJECT_SCHEMAS: dict[str, str] = {"site": "wanBySite"}
#: Smallest MODERN period whose window covers ``hours`` (HOUR, DAY, WEEK and
#: a 30-day MONTH). Wider windows have no MODERN period.
_MODERN_PERIOD_HOURS: tuple[tuple[int, str], ...] = (
    (1, "HOUR"),
    (24, "DAY"),
    (168, "WEEK"),
    (720, "MONTH"),
)
_MODERN_MAX_HOURS = _MODERN_PERIOD_HOURS[-1][0]


def _modern_blocker(
    site_id: str,
    settings: Settings,
    subject: str,
    hours: int,
    macs: list[str] | str | None,
    attrs: list[str] | None,
) -> str | None:
    """Return why the MODERN engine cannot serve a historical read, or None.

    Every refusal here is a property of the request, so it is decided before
    any I/O. The checks are the ones the MODERN ``wanBySite`` series cannot
    honour: it is site-wide (no ``macs``), projects ``rxBytes``/``txBytes``
    only (no legacy ``attrs``), covers at most a MONTH, is local-gateway
    only, and filters on the classic site identifier rather than the
    Integration API UUID. The UUID is refused rather than translated: which
    classic identifier the filter expects is not settled by any contract or
    live response, so translating it would be a guess.
    """
    if subject not in _MODERN_SUBJECT_SCHEMAS:
        return (
            f"no MODERN schema is documented for subject '{subject}' "
            f"(supported: {sorted(_MODERN_SUBJECT_SCHEMAS)})"
        )
    if settings.api_type != APIType.LOCAL:
        return "the MODERN statistics engine is served only by the local gateway (UNIFI_API_TYPE='local')"
    if hours > _MODERN_MAX_HOURS:
        return (
            f"the MODERN statistics engine covers at most {_MODERN_MAX_HOURS} hours (period MONTH)"
        )
    if macs:
        return "the MODERN wanBySite series is site-wide and cannot apply a macs filter"
    if attrs:
        return "attrs names legacy report attributes; the MODERN series projects rxBytes and txBytes only"
    try:
        UUID(site_id)
    except ValueError:
        return None
    return (
        "the MODERN series filters on the classic site identifier (for example 'default'), "
        "not the Integration API site UUID"
    )


def _modern_period_for(hours: int) -> str:
    for limit, period in _MODERN_PERIOD_HOURS:
        if hours <= limit:
            return period
    raise ValidationError(
        f"the MODERN statistics engine covers at most {_MODERN_MAX_HOURS} hours "
        f"(period MONTH), got {hours}"
    )


def _normalize_statistics_source(response: Any) -> StatisticsSource:
    if isinstance(response, str):
        source = response.strip().upper()
    elif isinstance(response, dict):
        raw = response.get("source", response.get("data", response))
        if isinstance(raw, dict):
            raw = raw.get("source", raw)
        source = str(raw).strip().upper()
    else:
        source = str(response).strip().upper()
    if source == "LEGACY":
        return "LEGACY"
    if source == "MODERN":
        return "MODERN"
    raise ValidationError(f"Unexpected statistics source {source!r}; expected LEGACY or MODERN")


async def _probe_statistics_source(client: UniFiClient, settings: Settings) -> StatisticsSource:
    """Read ``stats/source``; a controller without the route is LEGACY.

    Network 10.6.111 answers ``"LEGACY"`` (observed live). A release that
    predates the route answers 404, which can only mean the legacy engine.
    """
    try:
        response = await client.get(settings.get_v2_global_api_path("stats/source"))
    except ResourceNotFoundError:
        return "LEGACY"
    return _normalize_statistics_source(response)


async def _read_recent_series(
    client: UniFiClient,
    settings: Settings,
    *,
    site_id: str,
    schema: str,
    period: str,
    end_ms: int,
    projected: list[str],
) -> RecentStatisticsSeries:
    params = {
        "schema": schema,
        "period": period,
        "end": str(end_ms),
        "filter": f"siteId.eq('{site_id}')",
        "projection": f"values({','.join(projected)})",
    }
    response = await client.get(
        settings.get_v2_global_api_path("stats/recent/series"), params=params
    )
    if isinstance(response, list):
        rows = response
    elif isinstance(response, dict):
        data = response.get("data", response)
        rows = data if isinstance(data, list) else [data]
    else:
        rows = []
    return RecentStatisticsSeries.model_validate(
        {
            "schema": schema,
            "period": period,
            "end_ms": end_ms,
            "site_id": site_id,
            "values": projected,
            "data": [row for row in rows if isinstance(row, dict)],
        }
    )


@read_tool
async def get_statistics_source(settings: Settings) -> dict[str, Any]:
    """Read the controller-wide Network 11 statistics engine source.

    GET /proxy/network/v2/api/stats/source. Network 10 reports LEGACY;
    Network 11 reports MODERN. This path is not site-scoped: a
    ``/site/{id}/stats/source`` request 404s. Local gateway only.

    Args:
        settings: Application settings
    """
    logger = get_logger(__name__, settings.log_level)
    path = settings.get_v2_global_api_path("stats/source")
    async with UniFiClient(settings) as client:
        await client.authenticate()
        response = await client.get(path)
    result = StatisticsSourceResult(source=_normalize_statistics_source(response))
    logger.info(sanitize_log_message(f"Statistics source is {result.source}"))
    return result.model_dump()


@read_tool
async def get_recent_statistics_series(
    site_id: str,
    settings: Settings,
    schema: str = "wanBySite",
    period: str = "HOUR",
    end_ms: int | None = None,
    values: list[str] | str | None = None,
) -> dict[str, Any]:
    """Read recent Network 11 statistics series (MODERN engine).

    GET /proxy/network/v2/api/stats/recent/series. ``site_id`` is the
    classic site ``_id`` used in the filter, not a path segment. HOUR and
    DAY return 5-minute buckets, WEEK hourly, MONTH 8-hour buckets.
    Byte totals are additive per bucket. Local gateway only. Mock-tested;
    rival-documented against Network 11, not live-verified here.

    Args:
        site_id: Classic site identifier for the ``siteId.eq`` filter
        settings: Application settings
        schema: Statistics schema name (default wanBySite)
        period: HOUR, DAY, WEEK, or MONTH
        end_ms: End timestamp in milliseconds; defaults to now
        values: Attribute names to project (default rxBytes, txBytes)
    """
    site_id = validate_site_id(site_id)
    period = period.strip().upper()
    if period not in _STATS_PERIODS:
        raise ValidationError(f"period must be one of {sorted(_STATS_PERIODS)}")
    if not isinstance(schema, str) or not _STATS_IDENTIFIER_RE.fullmatch(schema):
        raise ValidationError("schema must be an identifier such as wanBySite")
    if end_ms is None:
        end_ms = int(time.time() * 1000)
    if type(end_ms) is not int or end_ms < 0:
        raise ValidationError("end_ms must be a nonnegative integer millisecond timestamp")
    if values is None:
        projected = list(_DEFAULT_STATS_VALUES)
    elif isinstance(values, str):
        projected = [part.strip() for part in values.split(",") if part.strip()]
    else:
        projected = [str(part).strip() for part in values if str(part).strip()]
    if not projected:
        raise ValidationError("values must not be empty")
    if len(set(projected)) != len(projected):
        raise ValidationError("values must contain unique identifiers")
    if any(not _STATS_IDENTIFIER_RE.fullmatch(value) for value in projected):
        raise ValidationError("each value must be an identifier such as rxBytes")

    logger = get_logger(__name__, settings.log_level)
    async with UniFiClient(settings) as client:
        await client.authenticate()
        series = await _read_recent_series(
            client,
            settings,
            site_id=site_id,
            schema=schema,
            period=period,
            end_ms=end_ms,
            projected=projected,
        )

    logger.info(
        sanitize_log_message(
            f"Retrieved {len(series.data)} statistics series for schema {schema} period {period}"
        )
    )
    return series.model_dump(by_alias=True)
