"""Audit logging for mutating operations.

Every record appended to the audit file is hash-chained: it carries the
writer's ``chain_id``, a ``seq`` number, the previous record's hash, and its
own ``hash`` over the stored (redacted, possibly encrypted) record. With
``UNIFI_AUDIT_CHAIN_KEY`` set the hash is an HMAC-SHA256, so the chain cannot
be recomputed by someone who can only edit the file. ``python -m
src.utils.audit_verify`` checks a file (docs/FLEET_SCALING_PLAN.md §3.7).
"""

import asyncio
import contextlib
import glob
import hashlib
import hmac
import json
import os
import re
import threading
import time
import uuid
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from cryptography.fernet import MultiFernet

from .audit_encryption import (
    AuditEncryptionError,
    decrypt_field,
    encrypt_field,
    resolve_audit_cipher,
)
from .exceptions import UniFiMCPException
from .helpers import get_iso_timestamp
from .logger import get_logger
from .sanitize import sanitize_credentials, sanitize_error_text

#: Environment variable holding the HMAC key for the audit hash chain.
CHAIN_KEY_ENV = "UNIFI_AUDIT_CHAIN_KEY"

#: ``prev_hash`` of the first record in a chain.
GENESIS_HASH = "0" * 64

#: Identifies this process's chain in a shared audit file.
INSTANCE_ID = uuid.uuid4().hex

#: Payload fields that carry operation data and are encrypted at rest.
_PAYLOAD_FIELDS = ("parameters", "error", "details")


class AuditUnavailableError(UniFiMCPException):
    """Raised when a required audit record cannot be written."""


def resolve_chain_key(env: dict[str, str] | None = None) -> bytes | None:
    """Return the audit chain HMAC key from the environment, if set."""
    raw = (os.environ if env is None else env).get(CHAIN_KEY_ENV, "").strip()
    return raw.encode("utf-8") if raw else None


def record_hash(record: dict[str, Any], key: bytes | None) -> str:
    """Hash a stored audit record (every field except ``hash`` itself).

    Args:
        record: The record as written to disk
        key: HMAC key; plain SHA-256 when None

    Returns:
        Hex digest
    """
    body = {k: v for k, v in record.items() if k != "hash"}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    if key is not None:
        return hmac.new(key, canonical.encode("utf-8"), hashlib.sha256).hexdigest()
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def seal_record(
    record: dict[str, Any], *, chain_id: str, seq: int, prev_hash: str, key: bytes | None
) -> None:
    """Add the chain fields and the record's own hash, in place."""
    record["chain_id"] = chain_id
    record["seq"] = seq
    record["prev_hash"] = prev_hash
    record["hash_alg"] = "hmac-sha256" if key is not None else "sha256"
    record["hash"] = record_hash(record, key)


class _Chain:
    """Position of this process's chain in one audit file."""

    def __init__(self) -> None:
        self.seq = 0
        self.prev_hash = GENESIS_HASH


#: Rotate the audit file once it reaches this many MB (unset: never).
ROTATE_MB_ENV = "UNIFI_AUDIT_LOG_ROTATE_MB"

#: Rotated files are ``<log>.<UTC time>Z``, so they sort oldest first.
_ROTATED_SUFFIX = re.compile(r"\.\d{8}T\d{12}Z(-\d+)?")


def resolve_rotate_bytes(env: dict[str, str] | None = None) -> int | None:
    """``UNIFI_AUDIT_LOG_ROTATE_MB`` in bytes, or None when unset or blank.

    Raises:
        ValueError: If the value is not a positive whole number
    """
    raw = (env if env is not None else os.environ).get(ROTATE_MB_ENV, "").strip()
    if not raw:
        return None
    if not raw.isdigit() or int(raw) < 1:
        raise ValueError(f"{ROTATE_MB_ENV} must be a whole number of MB, at least 1")
    return int(raw) * 1024 * 1024


def audit_files(log_file: str | Path) -> list[Path]:
    """The audit file's rotated files, oldest first, then the file itself if present.

    Verify them together, in this order: each chain continues across files.
    """
    active = Path(log_file)
    rotated = sorted(
        p
        for p in active.parent.glob(f"{glob.escape(active.name)}.*")
        if _ROTATED_SUFFIX.fullmatch(p.name[len(active.name) :])
    )
    return rotated + ([active] if active.exists() else [])


#: Chains by resolved audit file path; one lock orders seq numbers and writes.
_chains: dict[str, _Chain] = {}
_chain_lock = threading.Lock()

#: Detail reports collected for the wrapper-level record of the tool call in
#: progress; ``None`` outside such a call. See :class:`ToolCallRecorder`.
_active_tool_call: ContextVar[list[dict[str, Any]] | None] = ContextVar(
    "unifi_active_tool_call", default=None
)


class AuditLogger:
    """Audit logger for tracking mutating operations."""

    def __init__(
        self,
        log_file: str | Path | None = None,
        log_level: str = "INFO",
        encryption: MultiFernet | None = None,
    ):
        """Initialize audit logger.

        Args:
            log_file: Path to audit log file. If None, uses default location.
            log_level: Logging level
            encryption: Optional ``MultiFernet`` for at-rest encryption of
                sensitive payload fields (``parameters``, ``error``). When
                omitted, the key is resolved from the
                ``UNIFI_AUDIT_LOG_KEY`` environment variable; when neither
                is present, records are written in the historical plaintext
                format (backward compatible). When a key *is* configured
                but invalid, construction fails closed with
                :class:`AuditEncryptionError` rather than silently writing
                plaintext the operator believed was encrypted.

        Raises:
            AuditEncryptionError: If a key is configured but unusable.
        """
        self.log_file = Path(log_file) if log_file else Path("audit.log")
        self.logger = get_logger(__name__, log_level)
        # None means "not specified" → resolve from the environment.
        # Explicitly passing a cipher (including one built from env by a
        # caller) skips re-resolution so tests and embeddings control wiring.
        self.cipher = resolve_audit_cipher() if encryption is None else encryption
        self.chain_key = resolve_chain_key()
        self.rotate_bytes = resolve_rotate_bytes()
        # A Postgres sink (src/fleet/db/audit_store.py) replaces the file when
        # the fleet registry is configured; records then go there only.
        self.sink: Any = None
        # src/utils/siem.py: gets every record once it is stored.
        self.forwarder: Any = None
        self._pending: set[asyncio.Task[Any]] = set()

        # Ensure log directory exists
        self.log_file.parent.mkdir(parents=True, exist_ok=True)

    def retarget(self, log_file: str | Path) -> None:
        """Point this logger at ``log_file``.

        The process memoizes one logger, so the first caller fixes the file
        and a caller that passed no path got the relative ``audit.log``
        fallback. In a container the working directory is a read-only root
        filesystem, so that fallback cannot be written and every record is
        lost. This moves the existing instance onto the configured path
        instead of rebuilding it, because callers assign ``sink`` (the
        Postgres store) and ``forwarder`` (SIEM) on the object they were
        handed; a replacement would silently drop both.

        Takes ``_chain_lock``: :meth:`_write` resolves the chain key from
        ``self.log_file`` and then opens ``self.log_file``, both under that
        lock. Swapping the path without it could land between those two
        reads, appending a record sealed against the old file's chain to the
        new file and splitting the hash chain so ``audit_verify`` fails.

        Args:
            log_file: Path the audit records should be written to.
        """
        target = Path(log_file)
        with _chain_lock:
            if target == self.log_file:
                return
            self.log_file = target
            self.log_file.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _opener(path: str, flags: int) -> int:
        """Open the audit log owner-readable only.

        The record contains operation parameters, so it must not be created
        with the default 0644 an unrestricted umask would give it.
        """
        return os.open(path, flags, 0o600)

    def log_operation(
        self,
        operation: str,
        parameters: dict[str, Any],
        result: str,
        user: str | None = None,
        site_id: str | None = None,
        dry_run: bool = False,
        error: str | None = None,
    ) -> None:
        """Log a mutating operation.

        Args:
            operation: Name of the operation (e.g., "create_firewall_rule")
            parameters: Parameters passed to the operation
            result: Result of the operation ("success", "failed", "dry_run")
            user: User who performed the operation (optional)
            error: Error message if the operation failed (optional)
            site_id: Site ID where operation was performed
            dry_run: Whether this was a dry run
        """
        reports = _active_tool_call.get()
        if reports is not None:
            # Inside a wrapper-audited tool call: the wrapper writes one record
            # for the whole call; this report becomes part of it.
            report: dict[str, Any] = {
                "operation": operation,
                "result": result,
                "parameters": sanitize_credentials(parameters),
            }
            if site_id:
                report["site_id"] = site_id
            if error:
                report["error"] = sanitize_error_text(error)
            reports.append(report)
            return

        timestamp = get_iso_timestamp()

        # Redact credentials because tools pass their request payloads
        # straight through, and several carry secrets (RADIUS shared secrets,
        # WLAN passphrases, IPsec PSKs). The record is persisted, so this
        # cannot be left to call sites. Identifiers are deliberately kept: an
        # audit trail that cannot say which site or resource was touched has
        # lost its purpose.
        audit_record = {
            "timestamp": timestamp,
            "operation": operation,
            "parameters": sanitize_credentials(parameters),
            "result": result,
            "dry_run": dry_run,
        }

        if user:
            audit_record["user"] = user

        if site_id:
            audit_record["site_id"] = site_id

        if error:
            audit_record["error"] = sanitize_error_text(error)

        if self.sink is not None:
            self._schedule(audit_record)
        else:
            self._write(audit_record, strict=False)

        # Log to application logger
        log_message = f"AUDIT: {operation} - {result}"
        if dry_run:
            log_message += " (DRY RUN)"

        # Structured handlers can serialize every extra field. Keep the full
        # record exclusively in the audit pipeline, not the application log.
        if result == "failed":
            self.logger.warning(log_message)
        else:
            self.logger.info(log_message)

    def _event(
        self,
        event_type: str,
        operation: str,
        result: str,
        parameters: dict[str, Any] | None,
        error: str | None,
        fields: dict[str, Any],
    ) -> dict[str, Any]:
        record: dict[str, Any] = {
            "v": 2,
            "event_id": uuid.uuid4().hex,
            "timestamp": get_iso_timestamp(),
            "event_type": event_type,
            "operation": operation,
            "result": result,
            "instance_id": INSTANCE_ID,
        }
        if parameters is not None:
            record["parameters"] = sanitize_credentials(parameters)
        if error:
            # Controller errors quote what they were sent, credentials included.
            record["error"] = sanitize_error_text(error)
        record.update({key: value for key, value in fields.items() if value is not None})
        return record

    def prepare_event(
        self,
        event_type: str,
        operation: str,
        result: str,
        *,
        parameters: dict[str, Any] | None = None,
        error: str | None = None,
        **fields: Any,
    ) -> dict[str, Any]:
        """Build a record ready for a sink (redacted, payload encrypted, not yet sealed).

        For a caller that stores the record itself, e.g. inside its own
        database transaction (``PostgresAuditSink.append(..., conn=...)``).
        """
        record = self._event(event_type, operation, result, parameters, error, fields)
        self._encrypt_payload(record)
        return record

    def log_event(
        self,
        event_type: str,
        operation: str,
        result: str,
        *,
        parameters: dict[str, Any] | None = None,
        error: str | None = None,
        strict: bool = False,
        **fields: Any,
    ) -> dict[str, Any]:
        """Write one schema-v2 audit record to the file (see :meth:`alog_event`).

        Args:
            event_type: ``tool_call``, ``denied``, ``admin`` or ``system``
            operation: Tool or event name (kept as ``operation`` so v1 readers
                and filters still work)
            result: Outcome, e.g. ``attempt``, ``success``, ``error``,
                ``dry_run``, ``denied``
            parameters: Call arguments; credentials are redacted
            error: Error text, if any
            strict: Raise :class:`AuditUnavailableError` if the write fails
                instead of logging the failure
            **fields: Further record fields; ``None`` values are omitted

        Returns:
            The record as written
        """
        record = self._event(event_type, operation, result, parameters, error, fields)
        if self.sink is not None:
            self._schedule(record)
        else:
            self._write(record, strict=strict)
        self.logger.info(f"AUDIT: {event_type} {operation} - {result}")
        return record

    async def alog_event(
        self,
        event_type: str,
        operation: str,
        result: str,
        *,
        parameters: dict[str, Any] | None = None,
        error: str | None = None,
        strict: bool = False,
        **fields: Any,
    ) -> dict[str, Any]:
        """Write one schema-v2 audit record to the configured store.

        Same arguments as :meth:`log_event`; awaits the Postgres sink when one
        is configured, so ``strict`` can refuse a call whose record failed.
        """
        record = self._event(event_type, operation, result, parameters, error, fields)
        if self.sink is not None:
            self._encrypt_payload(record)
            if await self.sink.append(record, key=self.chain_key, strict=strict):
                self._forward(record)
        else:
            self._write(record, strict=strict)
        self.logger.info(f"AUDIT: {event_type} {operation} - {result}")
        return record

    def _schedule(self, record: dict[str, Any]) -> None:
        """Hand a record from synchronous code to the Postgres sink."""
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            self.logger.error("Audit record dropped: no event loop to reach the audit store")
            return
        self._encrypt_payload(record)
        task = loop.create_task(self.sink.append(record, key=self.chain_key, strict=False))
        self._pending.add(task)
        task.add_done_callback(self._pending.discard)
        task.add_done_callback(
            lambda done: (
                self._forward(record)
                if not done.cancelled() and done.exception() is None and done.result()
                else None
            )
        )

    def _forward(self, record: dict[str, Any]) -> None:
        """Hand a stored record to the SIEM forwarder, if one is configured."""
        if self.forwarder is not None:
            self.forwarder.forward(record)

    def _encrypt_payload(self, record: dict[str, Any]) -> None:
        # At-rest encryption for the sensitive payloads (issue #22). This
        # runs on the already-redacted record: encryption complements
        # redaction, it does not replace it, so a decrypted entry is exactly
        # the redacted record an operator would see without a key. Controller
        # error text is encrypted too — errors quote offending values back
        # (e.g. "api.err.MacUsed for aa:bb:cc:dd:ee:ff"), so encrypting
        # parameters alone would still leak identifiers to disk. The caller
        # passes the same ciphertext record to the application logger,
        # keeping plaintext payloads out of stdout/stderr logs when
        # encryption is enabled (CodeQL py/clear-text-logging).
        if self.cipher is not None:
            for field in _PAYLOAD_FIELDS:
                if field in record:
                    record[field] = encrypt_field(self.cipher, record[field])
                    record[f"{field}_encrypted"] = True

    def _write(self, record: dict[str, Any], *, strict: bool) -> None:
        """Encrypt payload fields, chain the record, and append it to the file.

        Args:
            record: The record; payload fields must already be redacted
            strict: Raise :class:`AuditUnavailableError` on failure instead
                of logging it

        Raises:
            AuditUnavailableError: When ``strict`` and the record was not written
        """
        self._encrypt_payload(record)
        with _chain_lock:
            chain = _chains.setdefault(str(self.log_file.resolve()), _Chain())
            seal_record(
                record,
                chain_id=INSTANCE_ID,
                seq=chain.seq,
                prev_hash=chain.prev_hash,
                key=self.chain_key,
            )
            try:
                with open(self.log_file, "a", encoding="utf-8", opener=self._opener) as f:
                    f.write(json.dumps(record) + "\n")
                    size = f.tell()
            except Exception as e:
                if strict:
                    raise AuditUnavailableError(f"Audit log unavailable: {e}") from e
                self.logger.error(f"Failed to write audit log: {e}")
                return
            chain.seq += 1
            chain.prev_hash = record["hash"]
            if self.rotate_bytes is not None and size >= self.rotate_bytes:
                self._rotate()
        self._forward(record)

    def _rotate(self) -> None:
        """Rename the full audit file aside (call with the chain lock held).

        The next record starts a new file; its chain carries on from the last
        record in the rotated one. A failed rename only logs: the record is
        written, and the next write tries again.
        """
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
        target = self.log_file.with_name(f"{self.log_file.name}.{stamp}")
        n = 0
        while target.exists():
            n += 1
            target = self.log_file.with_name(f"{self.log_file.name}.{stamp}-{n}")
        try:
            self.log_file.rename(target)
        except OSError as e:
            # e.g. EBUSY when the file itself is bind-mounted into a container:
            # retrying on every write would only repeat the error.
            self.rotate_bytes = None
            self.logger.error(
                f"Failed to rotate the audit log ({e}); rotation is off until restart. "
                "Rotation renames the file, so it must sit in a writable directory "
                "(for Docker, mount a directory, not the file)."
            )
            return
        # Start the next file at once, so the log always exists for verification.
        with contextlib.suppress(OSError):
            os.close(os.open(self.log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600))
        self.logger.info(f"Rotated the audit log to {target.name}")

    def _decrypt_entry(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Decrypt the encrypted payload fields of one audit entry, in place.

        Args:
            entry: A parsed audit record. Records without encryption
                markers are returned unchanged (historical plaintext stays
                readable after enabling encryption, and after rotation).

        Returns:
            The entry with ``parameters`` / ``error`` decrypted and the
            ``*_encrypted`` markers removed. If a field cannot be decrypted
            (wrong key, tampered token, or no key configured), the field is
            replaced with a ``<undecryptable: field>`` placeholder and a
            warning is logged — one bad line must not cost the rest of the
            trail, but it must not pass silently either.
        """
        for field in _PAYLOAD_FIELDS:
            if not entry.get(f"{field}_encrypted"):
                continue
            token = entry[field]
            try:
                if self.cipher is None:
                    raise AuditEncryptionError(
                        f"Audit log entry has encrypted {field} but no key is configured."
                    )
                entry[field] = decrypt_field(self.cipher, token)
            except AuditEncryptionError as e:
                self.logger.warning(f"Cannot decrypt audit log {field}: {e}")
                entry[field] = f"<undecryptable: {field}>"
            del entry[f"{field}_encrypted"]
        return entry

    def get_recent_operations(
        self, limit: int = 100, operation: str | None = None
    ) -> list[dict[str, Any]]:
        """Get recent audit log entries.

        Args:
            limit: Maximum number of entries to return
            operation: Filter by operation name (optional)

        Returns:
            List of audit log entries. Encrypted payload fields are
            decrypted when a usable key is configured; metadata stays
            readable either way.
        """
        entries: list[dict[str, Any]] = []
        try:
            # Newest first: the current file, then rotated ones back in time.
            for path in reversed(audit_files(self.log_file)):
                with open(path, encoding="utf-8") as f:
                    lines = f.readlines()
                for line in reversed(lines):
                    if not line.strip():
                        continue

                    try:
                        entry = json.loads(line)
                        if operation is None or entry.get("operation") == operation:
                            entries.append(self._decrypt_entry(entry))
                    except json.JSONDecodeError:
                        self.logger.warning(f"Invalid JSON in audit log: {line}")
                        continue
                    if len(entries) >= limit:
                        return entries

        except Exception as e:
            self.logger.error(f"Failed to read audit log: {e}")

        return entries


class ToolCallRecorder:
    """Writes the wrapper-level audit records of one mutating tool call.

    :meth:`attempt` writes a record before the tool contacts a controller;
    :meth:`outcome` writes the result. Manual ``log_audit`` calls the tool
    makes in between are folded into the outcome record's ``details`` instead
    of becoming records of their own, so each call yields one attempt and one
    outcome record that share a ``call_id``.
    """

    def __init__(
        self,
        logger: AuditLogger,
        *,
        fail_closed: bool,
        event_type: str = "tool_call",
        **fields: Any,
    ) -> None:
        """Prepare the records for one call.

        Args:
            logger: Where records are written
            fail_closed: Refuse the call if the attempt record cannot be written
            event_type: ``tool_call``, or ``admin`` for registry management tools
            **fields: Fields common to both records: ``operation``,
                ``parameters`` and context such as ``tool``, ``tier``,
                ``controller``, ``principal``, ``user``, ``site_id``,
                ``session_id``, ``request_id``
        """
        self._logger = logger
        self._fail_closed = fail_closed
        self._event_type = event_type
        self._fields = {"call_id": uuid.uuid4().hex, **fields}
        self._reports: list[dict[str, Any]] = []
        self._token: Any = None
        self._started = 0.0

    async def attempt(self) -> None:
        """Write the attempt record and start collecting tool reports.

        Raises:
            AuditUnavailableError: If the record cannot be written and the
                recorder fails closed
        """
        await self._logger.alog_event(
            self._event_type, result="attempt", strict=self._fail_closed, **self._fields
        )
        self._token = _active_tool_call.set(self._reports)
        self._started = time.perf_counter()

    async def outcome(self, result: str, error: str | None = None) -> None:
        """Write the outcome record.

        Args:
            result: ``success``, ``error`` or ``dry_run``
            error: Error text when the tool raised
        """
        if self._token is not None:
            _active_tool_call.reset(self._token)
            self._token = None
        duration_ms = round((time.perf_counter() - self._started) * 1000, 3)
        await self._logger.alog_event(
            self._event_type,
            result=result,
            error=error,
            details=self._reports or None,
            duration_ms=duration_ms,
            **self._fields,
        )


# Global audit logger instance
_audit_logger: AuditLogger | None = None
# Guards the check-then-assign below. Separate from ``_chain_lock`` because
# ``retarget`` takes that one: the order is always _singleton_lock →
# _chain_lock, and nothing acquires them the other way round.
_singleton_lock = threading.Lock()


def get_audit_logger(log_file: str | Path | None = None, log_level: str = "INFO") -> AuditLogger:
    """Get or create the global audit logger instance.

    The logger is memoized for the process. A caller that supplies a path
    retargets the existing instance, so a configured path still wins when an
    earlier no-argument call already created the logger with the relative
    ``audit.log`` fallback — unwritable under a read-only root filesystem.

    Args:
        log_file: Path to audit log file
        log_level: Logging level

    Returns:
        AuditLogger instance
    """
    global _audit_logger

    with _singleton_lock:
        # Double-checked: two concurrent first callers would otherwise each
        # build a logger, and the loser's sink and forwarder assignments
        # would be silently dropped along with its instance.
        if _audit_logger is None:
            _audit_logger = AuditLogger(log_file, log_level)
            return _audit_logger
        logger = _audit_logger

    if log_file is not None:
        logger.retarget(log_file)

    return logger


def log_audit(
    operation: str,
    parameters: dict[str, Any],
    result: str,
    user: str | None = None,
    site_id: str | None = None,
    dry_run: bool = False,
    error: str | None = None,
    log_file: str | Path | None = None,
) -> None:
    """Convenience function to log an audit entry.

    Args:
        operation: Name of the operation
        parameters: Parameters passed to the operation
        result: Result of the operation
        user: User who performed the operation
        site_id: Site ID where operation was performed
        dry_run: Whether this was a dry run
        error: Error message if the operation failed
        log_file: Path to audit log file
    """
    logger = get_audit_logger(log_file)
    logger.log_operation(operation, parameters, result, user, site_id, dry_run, error)


async def audit_action(
    settings: Any,
    action_type: str,
    resource_type: str,
    resource_id: str,
    site_id: str,
    details: dict[str, Any] | None = None,
) -> None:
    """Audit a mutating action.

    Args:
        settings: Application settings
        action_type: Type of action (e.g., "create_firewall_zone")
        resource_type: Type of resource (e.g., "firewall_zone")
        resource_id: Resource identifier
        site_id: Site identifier
        details: Additional details about the action
    """
    if not getattr(settings, "audit_log_enabled", True):
        return

    parameters = {
        "action_type": action_type,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "site_id": site_id,
    }

    params_to_log: dict[str, Any] = dict(parameters)
    if details:
        params_to_log["details"] = details

    # Get audit log file from settings if available
    log_file = getattr(settings, "audit_log_file", None)

    log_audit(
        operation=action_type,
        parameters=params_to_log,
        result="success",
        site_id=site_id,
        log_file=log_file,
    )
