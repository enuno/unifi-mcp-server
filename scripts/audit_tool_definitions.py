"""Rank the live direct registry offline. Scores are local heuristics, not Glama grades."""

import argparse
import inspect
import json
import os
import re
import subprocess
import sys
import tempfile
from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


#: Verbs a tool name may start with. Established exceptions live in the baseline.
VERBS = frozenset(
    """activate adopt arm assign attach authorize block bounce bulk cancel clear collect compare
    configure create delete describe detach disable disarm download enable execute export filter
    find force get goto ingest limit list locate migrate move play query reconnect register remove
    restart restore resume revoke rotate run schedule search select send set start stop stream
    suspend test trigger unassign unblock update upgrade validate verify""".split()
)

#: Together these register every tool. The evidence collection tool is refused
#: when a fleet database is set, so no single configuration covers them all.
CONFIGURATIONS = {
    "local": {},
    "fleet": {
        "DEBUG": "true",
        "DATABASE_URL": "postgresql+asyncpg://192.0.2.1/offline",
        "UNIFI_FLEET_CREDENTIAL_KEY": "A" * 43 + "=",
        "UNIFI_MIXED_MODE": "true",
        "UNIFI_TOOL_MODE": "discovery",
    },
}


def collect(configuration):
    """Import the server in this process and describe the tools it registered."""
    sys.path.insert(0, str(ROOT))
    from scripts.generate_agent_card import ENVIRONMENT

    os.environ.update(ENVIRONMENT, UNIFI_PROFILE="all", **CONFIGURATIONS[configuration])
    import src.main as server
    from src.a2a.capabilities import iter_registered_tools

    # Registration silently keeps the first of two same-named tools, so count
    # the module definitions rather than the registry.
    counts = Counter(
        name
        for module in server._TOOL_MODULES
        for name, fn in inspect.getmembers(module, inspect.iscoroutinefunction)
        if not name.startswith("_") and fn.__module__ == module.__name__
    )
    tools = {t.name: t for m in (server.catalog, server.mcp) for t in iter_registered_tools(m)}
    missing = set(server.TOOL_TIERS) - set(tools)
    if not tools or missing:
        raise RuntimeError(f"Incomplete tool registry: {sorted(missing)}")
    rows = [
        {
            "name": name,
            "description": tool.description or "",
            "parameters": tool.parameters,
            # The discovery gateways are outside the tier table.
            "tier": server.TOOL_TIERS.get(name, "write" if "write" in name else "read"),
            "readOnlyHint": getattr(tool.annotations, "readOnlyHint", None),
            "module": tool.fn.__module__,
        }
        for name, tool in tools.items()
    ]
    return {"rows": rows, "duplicates": sorted(n for n, count in counts.items() if count > 1)}


def expected_tools():
    """Name every tool the server must register."""
    snapshot = json.loads((ROOT / "tests/unit/fleet/tool_tiers.json").read_text())
    # Stubs for endpoints that do not exist. src/main.py leaves them out on purpose.
    stubs = re.findall(r"^async def (\w+)", (ROOT / "src/tools/zbf_matrix.py").read_text(), re.M)
    return set(snapshot) - set(stubs)


def registry():
    """Merge every configuration. Settings bind at import, so each gets its own process."""
    # Keep the caller's controller settings and .env out of the inventory.
    env = {k: v for k, v in os.environ.items() if k in {"PATH", "HOME", "SYSTEMROOT", "LANG"}}
    rows, duplicates = {}, set()
    with tempfile.TemporaryDirectory() as directory:
        for configuration in CONFIGURATIONS:
            output = Path(directory) / configuration
            subprocess.run(
                [sys.executable, str(Path(__file__).resolve()), "--collect", configuration]
                + ["--output", str(output)],
                cwd=directory,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            found = json.loads(output.read_text())
            for row in found["rows"]:
                rows.setdefault(row["name"], row)
            duplicates.update(f"duplicate:{name}" for name in found["duplicates"])
    # The tier table is filled by registration, so it cannot reveal a module that
    # was never registered. The reviewed tier snapshot can.
    missing = expected_tools() - set(rows)
    if missing:
        raise RuntimeError(f"Tools missing from the registry: {sorted(missing)}")
    return list(rows.values()), duplicates


def audit(rows, minimum, similarity):
    """Return lowest scores first, plus exact finding keys independent of ranking."""
    issues = set()
    names = set()
    ranked = []
    for row in rows:
        name = row["name"]
        if name in names:
            issues.add(f"duplicate:{name}")
        names.add(name)
        # Agents pick by name: verb first, and the product named when it is Protect.
        if not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)+", name) or (
            name.split("_")[0] not in VERBS
            or (".protect_" in row.get("module", "") and "protect" not in name)
        ):
            issues.add(f"name:{name}")
        text = " ".join(row["description"].lower().split())
        props = row["parameters"].get("properties", {})
        missing = [k for k, v in props.items() if not (v.get("description") or "").strip()]
        issues.update(f"parameter:{name}:{key}" for key in missing)
        if len(text) < minimum:
            issues.add(f"short:{name}")
        effects = bool(
            re.search(
                r"\bside effects?:\s*\w|\b(?:modifies|deletes|writes|changes|creates|disrupts|restarts)\s+\w",
                text,
            )
        )
        if row["tier"] != "read" and not effects:
            issues.add(f"effects:{name}")
        dimensions = {
            "purpose": min(len(text.split(". ")[0]) / 60, 1),
            "usage": float(bool(re.search(r"\b(?:use when|use this|instead|use for)\b", text))),
            "behavior": float(effects or (row["tier"] == "read" and "return" in text)),
            "params": 1 - len(missing) / max(1, len(props)),
            "conciseness": float(minimum <= len(text) <= 1500),
            "completeness": float("return" in text and ("instead" in text or "do not use" in text)),
        }
        ranked.append(
            dict(
                row,
                dimensions=dimensions,
                score=round(100 * sum(dimensions.values()) / len(dimensions), 2),
            )
        )
    # Near names are fine once each description names the other tool.
    docs = {row["name"]: row["description"] for row in rows}
    for a, b in combinations(sorted(names), 2):
        if re.search(rf"\b{a}\b", docs[b]) and re.search(rf"\b{b}\b", docs[a]):
            continue
        match = SequenceMatcher(None, a, b, autojunk=False)
        if (
            match.real_quick_ratio() >= similarity
            and match.quick_ratio() >= similarity
            and match.ratio() >= similarity
        ):
            issues.add(f"near:{a}:{b}")
    return sorted(ranked, key=lambda r: (r["score"], r["name"])), issues


def main():
    """Write optional JSON and fail checks on unapproved findings."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--minimum", type=int, default=100)
    parser.add_argument("--similarity", type=float, default=0.94)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", type=Path, metavar="BASELINE")
    mode.add_argument("--write-baseline", type=Path)
    mode.add_argument("--collect", choices=CONFIGURATIONS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.minimum < 1 or not 0 < args.similarity <= 1:
        parser.error("minimum must be positive and similarity in (0,1]")
    if args.collect:
        args.output.write_text(json.dumps(collect(args.collect)))
        return 0
    rows, duplicates = registry()
    ranked, issues = audit(rows, args.minimum, args.similarity)
    issues.update(duplicates)
    print(f"{len(rows)} tools; {len(issues)} findings; lowest 20 local scores:")
    for r in ranked[:20]:
        print(r["score"], r["name"], r["module"])
    if args.output:
        args.output.write_text(json.dumps(ranked, indent=2, sort_keys=True) + "\n")
    if args.write_baseline:
        args.write_baseline.write_text("".join(f"{key}\n" for key in sorted(issues)))
    if args.check:
        baseline = set(args.check.read_text().splitlines())
        for key in sorted(issues - baseline):
            print("New:", key)
        for key in sorted(baseline - issues):
            print("Remove resolved exemption:", key)
        return int(issues != baseline)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
