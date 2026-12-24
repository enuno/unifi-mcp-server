"""Unit tests for tool registry behavior."""

from __future__ import annotations

import importlib.util
import sys
from collections.abc import Callable
from types import ModuleType
from typing import Any
from unittest.mock import MagicMock

import pytest

if importlib.util.find_spec("fastmcp") is None:
    fastmcp_stub = ModuleType("fastmcp")

    class FastMCP:  # type: ignore[too-many-ancestors]
        pass

    fastmcp_stub.FastMCP = FastMCP
    sys.modules["fastmcp"] = fastmcp_stub

from src.tool_registry import check_tool_declaration, is_mutating_tool, register_module_tools
from src.tools import dpi_tools, reference_data
from src.utils.tool_kind import UndeclaredToolError, read_tool, write_tool


class FakeMCP:
    """Minimal FastMCP stand-in for registry tests."""

    def __init__(self) -> None:
        self.registered: list[str] = []

    def tool(self, *, annotations: Any = None) -> Callable[[Any], Any]:
        def decorator(fn: Any) -> Any:
            self.registered.append(fn.__name__)
            return fn

        return decorator


@pytest.fixture
def settings() -> MagicMock:
    """Create mock settings for registry tests."""
    mock = MagicMock()
    mock.log_level = "INFO"
    # Explicit: a bare MagicMock attribute is truthy, which would silently
    # enable read-only, dry-run, and metrics mode for every test here.
    mock.read_only = False
    mock.dry_run = False
    mock.metrics_enabled = False
    return mock


@pytest.fixture
def read_only_settings() -> MagicMock:
    """Mock settings with read-only mode enabled.

    Deliberately a separate instance from the ``settings`` fixture so a test can
    request both and compare them.
    """
    mock = MagicMock()
    mock.log_level = "INFO"
    mock.read_only = True
    mock.dry_run = False
    mock.metrics_enabled = False
    return mock


@pytest.fixture
def dry_run_settings() -> MagicMock:
    """Mock settings with global dry-run mode enabled."""
    mock = MagicMock()
    mock.log_level = "INFO"
    mock.read_only = False
    mock.dry_run = True
    mock.metrics_enabled = False
    return mock


def test_register_module_tools_skips_duplicate_names(settings: MagicMock) -> None:
    """Duplicate public tool names should only be registered once per MCP instance."""
    mcp: Any = FakeMCP()

    first = register_module_tools(mcp, reference_data, settings)
    second = register_module_tools(mcp, dpi_tools, settings)

    assert "list_countries" in first
    assert "list_radius_profiles" in first
    assert "list_countries" not in second
    assert "list_radius_profiles" not in second

    assert mcp.registered.count("list_countries") == 1
    assert mcp.registered.count("list_radius_profiles") == 1
    assert mcp.registered.count("list_dpi_categories") == 1
    assert mcp.registered.count("list_dpi_applications") == 1
    assert len(mcp.registered) == len(set(mcp.registered))


def test_register_module_tools_tracks_names_on_mcp_instance(settings: MagicMock) -> None:
    """The registry should persist per FastMCP instance."""
    mcp: Any = FakeMCP()

    register_module_tools(mcp, reference_data, settings)

    assert hasattr(mcp, "_registered_tool_names")
    assert "list_countries" in mcp._registered_tool_names
    assert "list_radius_profiles" in mcp._registered_tool_names


# ---------------------------------------------------------------------------
# Read-only mode
# ---------------------------------------------------------------------------


@read_tool
async def _read_tool(site_id: str, settings: Any = None) -> dict[str, Any]:
    """Stand-in for a non-mutating tool."""
    return {}


@write_tool
async def _confirm_tool(site_id: str, confirm: bool | str = False, settings: Any = None) -> dict:
    """Stand-in for a tool gated by ``confirm``."""
    return {}


@write_tool
async def _dry_run_tool(site_id: str, dry_run: bool | str = False, settings: Any = None) -> dict:
    """Stand-in for a tool gated by ``dry_run``."""
    return {}


def _iter_tool_modules() -> list[ModuleType]:
    """Import and return every public module under ``src.tools``."""
    import importlib
    import pkgutil

    import src.tools as tools_pkg

    modules = []
    for info in pkgutil.iter_modules(tools_pkg.__path__):
        if info.name.startswith("_"):
            continue
        modules.append(importlib.import_module(f"src.tools.{info.name}"))
    return modules


def test_is_mutating_tool_follows_the_declaration() -> None:
    """``@write_tool`` marks a tool as mutating and ``@read_tool`` does not."""
    assert is_mutating_tool(_confirm_tool) is True
    assert is_mutating_tool(_dry_run_tool) is True
    assert is_mutating_tool(_read_tool) is False


def test_is_mutating_tool_treats_an_undeclared_tool_as_mutating() -> None:
    """No declaration can only hide a tool from read-only mode, never expose it."""

    async def bare(site_id: str) -> dict[str, Any]:
        return {}

    assert is_mutating_tool(bare) is True
    assert is_mutating_tool(MagicMock()) is True


def test_registration_refuses_an_undeclared_tool(
    settings: MagicMock, read_only_settings: MagicMock
) -> None:
    """A tool with no read/write declaration fails registration in every mode.

    This is the case the signature heuristic could not catch: a write tool
    with neither ``confirm`` nor ``dry_run`` would have been registered under
    ``UNIFI_READ_ONLY=true``.
    """

    async def set_led_colour(device_id: str, colour: str, settings: Any = None) -> dict:
        return {}

    module = _make_module("fake_tools_undeclared", [set_led_colour])

    for mode_settings in (settings, read_only_settings):
        mcp: Any = FakeMCP()
        with pytest.raises(UndeclaredToolError, match="set_led_colour"):
            register_module_tools(mcp, module, mode_settings)
        assert mcp.registered == []


def test_registration_refuses_a_read_tool_that_takes_a_gate(settings: MagicMock) -> None:
    """A tool declared read that takes ``confirm`` or ``dry_run`` contradicts itself."""

    @read_tool
    async def update_thing(thing_id: str, confirm: bool | str = False) -> dict:
        return {}

    with pytest.raises(UndeclaredToolError, match="confirm"):
        check_tool_declaration(update_thing)

    mcp: Any = FakeMCP()
    with pytest.raises(UndeclaredToolError):
        register_module_tools(
            mcp, _make_module("fake_tools_contradiction", [update_thing]), settings
        )


def test_a_tool_cannot_be_declared_both_read_and_write() -> None:
    """Stacking both decorators is an error, not last-one-wins."""
    with pytest.raises(UndeclaredToolError, match="both"):

        @read_tool
        @write_tool
        async def ambiguous() -> None:
            return None


def test_registration_accepts_an_ungated_write_tool_and_read_only_drops_it(
    read_only_settings: MagicMock,
) -> None:
    """A declared write tool is withheld in read-only mode even with no gate parameter."""

    @write_tool
    async def set_led_colour(device_id: str, settings: Any = None) -> dict:
        return {}

    module = _make_module("fake_tools_ungated_write", [_read_tool, set_led_colour])
    mcp: Any = FakeMCP()

    assert register_module_tools(mcp, module, read_only_settings) == ["read_tool"]


def test_every_tool_in_every_module_is_declared() -> None:
    """Every public tool carries ``@read_tool`` or ``@write_tool``."""
    import inspect as _inspect

    reads = writes = 0
    for module in _iter_tool_modules():
        for name, obj in _inspect.getmembers(module, _inspect.iscoroutinefunction):
            if name.startswith("_") or obj.__module__ != module.__name__:
                continue
            check_tool_declaration(obj)
            if is_mutating_tool(obj):
                writes += 1
            else:
                reads += 1

    # Review new declarations for non-controller effects before hinting them.
    # Count definitions, including variants that share a public name.
    assert (reads, writes) == (225, 156)


def test_read_only_mode_skips_mutating_tools(read_only_settings: MagicMock) -> None:
    """Read-only mode must not register tools that can change state."""
    module = ModuleType("fake_tools")
    for fn in (_read_tool, _confirm_tool, _dry_run_tool):
        fn.__module__ = "fake_tools"
        setattr(module, fn.__name__.lstrip("_"), fn)

    mcp: Any = FakeMCP()
    registered = register_module_tools(mcp, module, read_only_settings)

    assert registered == ["read_tool"]
    assert "confirm_tool" not in mcp.registered
    assert "dry_run_tool" not in mcp.registered


def test_default_mode_still_registers_mutating_tools(settings: MagicMock) -> None:
    """Read-only mode is opt-in: the default must not change behaviour."""
    module = ModuleType("fake_tools_default")
    for fn in (_read_tool, _confirm_tool, _dry_run_tool):
        fn.__module__ = "fake_tools_default"
        setattr(module, fn.__name__.lstrip("_"), fn)

    mcp: Any = FakeMCP()
    registered = register_module_tools(mcp, module, settings)

    assert sorted(registered) == ["confirm_tool", "dry_run_tool", "read_tool"]


def test_read_only_mode_exposes_no_mutating_tool_across_all_modules(
    read_only_settings: MagicMock,
) -> None:
    """Regression guard: no module may leak a mutating tool in read-only mode.

    Checks the registry against the declarations: a ``@write_tool`` must never
    reach the tool list in read-only mode. Whether each declaration is *true* is
    ``tests/unit/test_tool_declarations.py``.
    """
    import inspect as _inspect

    mcp: Any = FakeMCP()
    modules = _iter_tool_modules()
    assert modules, "expected to discover tool modules"

    for module in modules:
        register_module_tools(mcp, module, read_only_settings)

    registered = set(mcp.registered)
    assert registered, "expected at least some read-only tools to be registered"

    leaked = []
    for module in modules:
        for name, obj in _inspect.getmembers(module, _inspect.isfunction):
            if name in registered and obj.__module__ == module.__name__:
                if is_mutating_tool(obj):
                    leaked.append(f"{module.__name__}.{name}")

    assert not leaked, f"mutating tools registered in read-only mode: {sorted(leaked)}"


def test_every_mutating_tool_declares_dry_run() -> None:
    """Regression guard: UNIFI_DRY_RUN withholds any mutating tool it cannot gate.

    A new write tool without a ``dry_run`` parameter would silently vanish
    from dry-run sessions, so every mutating tool must declare one.
    """
    import inspect as _inspect

    ungated = [
        f"{module.__name__}.{name}"
        for module in _iter_tool_modules()
        for name, obj in _inspect.getmembers(module, _inspect.iscoroutinefunction)
        if obj.__module__ == module.__name__
        and not name.startswith("_")
        and is_mutating_tool(obj)
        and "dry_run" not in _inspect.signature(obj).parameters
    ]

    assert not ungated, f"mutating tools without a dry_run parameter: {sorted(ungated)}"


def test_read_only_mode_registers_fewer_tools_than_default(
    settings: MagicMock, read_only_settings: MagicMock
) -> None:
    """Sanity check that the filter actually removes a meaningful number of tools."""
    modules = _iter_tool_modules()

    full: Any = FakeMCP()
    for module in modules:
        register_module_tools(full, module, settings)

    limited: Any = FakeMCP()
    for module in modules:
        register_module_tools(limited, module, read_only_settings)

    assert len(limited.registered) < len(full.registered)
    assert set(limited.registered).issubset(set(full.registered))


# ---------------------------------------------------------------------------
# Global dry-run mode
# ---------------------------------------------------------------------------


def _make_module(name: str, fns: list[Any]) -> ModuleType:
    """Build a synthetic tool module from stand-in functions."""
    module = ModuleType(name)
    for fn in fns:
        fn.__module__ = name
        setattr(module, fn.__name__.lstrip("_"), fn)
    return module


def test_dry_run_mode_skips_mutating_tools_without_dry_run_gate(
    dry_run_settings: MagicMock,
) -> None:
    """Dry-run mode registers gated tools but drops mutating tools it cannot gate."""
    module = _make_module("fake_tools_dry_run_skip", [_read_tool, _confirm_tool, _dry_run_tool])

    mcp: Any = FakeMCP()
    registered = register_module_tools(mcp, module, dry_run_settings)

    assert sorted(registered) == ["dry_run_tool", "read_tool"]
    assert "confirm_tool" not in mcp.registered


async def test_dry_run_mode_forces_dry_run_on_gated_tools(dry_run_settings: MagicMock) -> None:
    """A gated tool must preview even when the caller explicitly passes dry_run=False."""
    seen: list[Any] = []

    @write_tool
    async def _spy_tool(site_id: str, dry_run: bool | str = False, settings: Any = None) -> dict:
        seen.append(dry_run)
        return {"dry_run": dry_run}

    from src.tool_registry import _make_tool_wrapper

    wrapped = _make_tool_wrapper(_spy_tool, dry_run_settings)
    result = await wrapped("default", dry_run=False)

    assert seen == [True]
    assert result == {"dry_run": True}


async def test_default_mode_respects_caller_dry_run(settings: MagicMock) -> None:
    """With the global mode off, a caller-supplied dry_run passes through unchanged."""
    seen: list[Any] = []

    @write_tool
    async def _spy_tool(site_id: str, dry_run: bool | str = False, settings: Any = None) -> dict:
        seen.append(dry_run)
        return {"dry_run": dry_run}

    from src.tool_registry import _make_tool_wrapper

    wrapped = _make_tool_wrapper(_spy_tool, settings)
    result = await wrapped("default", dry_run=False)

    assert seen == [False]
    assert result == {"dry_run": False}


@pytest.mark.parametrize(
    ("sent", "expected"),
    [("false", False), ("False", False), ("0", False), ("true", True), ("preview", True)],
)
async def test_string_dry_run_is_coerced_before_the_tool_sees_it(
    settings: MagicMock, sent: str, expected: bool
) -> None:
    """MCP clients may send dry_run as a string; tools test it with a bare ``if``.

    Without coercion ``"false"`` is truthy, so a confirmed call would return a
    preview while the wrapper's audit recorded it as a successful change.
    """
    seen: list[Any] = []

    @write_tool
    async def _spy_tool(site_id: str, dry_run: bool | str = False, settings: Any = None) -> dict:
        seen.append(dry_run)
        return {}

    from src.tool_registry import _make_tool_wrapper

    await _make_tool_wrapper(_spy_tool, settings)("default", dry_run=sent)

    assert seen == [expected]


def test_sync_wrapper_coerces_string_dry_run(settings: MagicMock) -> None:
    seen: list[Any] = []

    @write_tool
    def _spy_tool(site_id: str, dry_run: bool | str = False, settings: Any = None) -> dict:
        seen.append(dry_run)
        return {}

    from src.tool_registry import _make_tool_wrapper

    _make_tool_wrapper(_spy_tool, settings)("default", dry_run="false")

    assert seen == [False]


# ---------------------------------------------------------------------------
# Metrics recording
# ---------------------------------------------------------------------------


@pytest.fixture
def fresh_metrics(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Swap the tool-registry metrics singleton for an isolated registry."""
    from src.utils.metrics import MetricsRegistry

    registry = MetricsRegistry()
    monkeypatch.setattr("src.tool_registry.METRICS", registry)
    return registry


async def test_metrics_disabled_records_nothing(settings: MagicMock, fresh_metrics: Any) -> None:
    """metrics_enabled=False keeps the wrapper off the metrics path entirely."""

    @read_tool
    async def _spy_tool(site_id: str, settings: Any = None) -> dict:
        return {}

    from src.tool_registry import _make_tool_wrapper

    wrapped = _make_tool_wrapper(_spy_tool, settings)
    await wrapped("default")

    assert fresh_metrics.render(version="0.0.0", api_type="local").count("tool_calls") == 0


async def test_metrics_records_success_and_error(
    settings: MagicMock, fresh_metrics: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Successful calls count as success; exceptions count as error and re-raise."""

    @read_tool
    async def _ok_tool(site_id: str, settings: Any = None) -> dict:
        return {}

    @read_tool
    async def _fail_tool(site_id: str, settings: Any = None) -> dict:
        raise ValueError("boom")

    monkeypatch.setattr(settings, "metrics_enabled", True)

    from src.tool_registry import _make_tool_wrapper

    ok = _make_tool_wrapper(_ok_tool, settings)
    fail = _make_tool_wrapper(_fail_tool, settings)

    await ok("default")
    with pytest.raises(ValueError, match="boom"):
        await fail("default")

    body = fresh_metrics.render(version="0.0.0", api_type="local")
    assert 'unifi_mcp_tool_calls_total{tool="ok_tool",status="success"} 1' in body
    assert 'unifi_mcp_tool_calls_total{tool="fail_tool",status="error"} 1' in body
