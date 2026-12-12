from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
import sys

from . import compile_source
from ._causal_repair import TraceObserver
from .lexer import EnglishError


_LIMITS = (
    "Edges show only a runtime mark trigger followed by an observed nested state change; other dependencies may be missed.",
    "Isolated means no edge was observed, not that the event was independent. This trace cannot establish a complete history.",
    "No repair or compensation is attempted.",
)


def _safe_to_trace(program):
    compiler = program.compiler
    imported_chapters = any(unit is not compiler.main
                             for unit in getattr(compiler, "chapters", {}).values())
    if (imported_chapters or getattr(compiler, "library_units", {})
            or getattr(compiler, "libraries", {})):
        return False
    if getattr(compiler, "replay_barriers", {}):
        return False
    if (getattr(compiler, "asks", False) or getattr(compiler, "timed", False)
            or getattr(compiler, "strands_started", False) or compiler.uses_web()
            or getattr(compiler, "has_revisions", False)):
        return False
    kinds = getattr(compiler, "kinds", {})
    if any(getattr(kind, "private_fields", ()) for kind in kinds.values()):
        return False
    candidates = list(getattr(compiler, "procs", {}).values())
    candidates.extend(getattr(compiler, "workouts", {}).values())
    candidates.extend(effects for _, effects in getattr(compiler, "reaction_effects", ()))
    for candidate in candidates:
        if (getattr(candidate, "direct_effects", {})
                or getattr(candidate, "direct_unmocked_effects", {})
                or getattr(candidate, "direct_reads_external", None) is not None
                or getattr(candidate, "actual_unmocked_effects", {})
                or getattr(candidate, "actual_reads_external", None) is not None
                or getattr(candidate, "direct_asks_user", None) is not None):
            return False
    return True


def _report(observer, target_number=None):
    observations = observer.observations
    if target_number is not None and target_number > len(observations):
        raise ValueError("target event is outside the observed trace")
    ids = {item.event_id for item in observations}
    target = observations[target_number - 1] if target_number is not None else None
    outgoing = {event_id: set() for event_id in ids}
    incoming = {event_id: set() for event_id in ids}
    for edge in observer.causal_edges:
        outgoing[edge.cause_id].add(edge.consequence_id)
        incoming[edge.consequence_id].add(edge.cause_id)
    if target is None:
        reachable = set(ids)
    else:
        reachable = {target.event_id}
        pending = [target.event_id]
        while pending:
            current = pending.pop()
            for consequence in outgoing[current] - reachable:
                reachable.add(consequence)
                pending.append(consequence)
    by_id = {item.event_id: item for item in observations}
    edges = [
        {
            "cause": edge.cause_id,
            "cause_line": by_id[edge.cause_id].line,
            "consequence": edge.consequence_id,
            "consequence_line": by_id[edge.consequence_id].line,
            "basis": "runtime mark trigger followed by an observed nested state change",
        }
        for edge in observer.causal_edges
        if edge.cause_id in reachable and edge.consequence_id in reachable
    ]
    return {
        "kind": "englishscript.causal-trace",
        "version": 1,
        "target": ({"event": target.event_id, "line": target.line} if target else None),
        "events": [
            {"event": item.event_id, "line": item.line,
             "relation": ("isolated" if not incoming[item.event_id] and not outgoing[item.event_id] else
                          "reachable from target" if item.event_id in reachable and target else
                          "observed")}
            for item in observations
        ],
        "edges": edges,
        "limits": list(_LIMITS),
    }


def _format_report(report):
    target = report["target"]
    heading = (f"Causal trace from {target['event']} at line {target['line']}." if target
               else "Observed causal trace.")
    lines = [heading, "Observed events:"]
    for event in report["events"]:
        lines.append(f"  {event['event']} at line {event['line']}: {event['relation']}.")
    lines.append("Observed causal edges:" if target is None else
                 "Observed causal edges reachable from the target:")
    if report["edges"]:
        for edge in report["edges"]:
            lines.append(f"  {edge['cause']} (line {edge['cause_line']}) -> "
                         f"{edge['consequence']} (line {edge['consequence_line']}).")
    else:
        lines.append("  None.")
    lines.append("Limits:")
    lines.extend(f"  {limit}" for limit in report["limits"])
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m englishscript causes",
        description="Run a bounded local trace and report observed causal edges without state values.",
    )
    parser.add_argument("file", metavar="FILE")
    parser.add_argument("--event", type=int, metavar="N",
                        help="one-based observed event; show its reachable causal edges")
    parser.add_argument("--json", action="store_true", help="write the report as JSON")
    args = parser.parse_args(argv)
    if args.event is not None and args.event < 1:
        parser.error("--event must be a positive event number")
    path = Path(args.file).resolve()
    try:
        source = path.read_text(encoding="utf-8-sig")
        program = compile_source(source, str(path.parent), str(path))
        if not _safe_to_trace(program):
            print("Causes trace refused: this program has unsupported external effects, protected fields, or interactive behavior.",
                  file=sys.stderr)
            return 1
        observer = TraceObserver()

        async def run():
            world = await program.run_async(
                out=lambda *_: None,
                err=lambda *_: None,
                trace=observer,
                on_world=observer.bind_world,
                simulated=True,
            )
            observer.finish(world)

        asyncio.run(run())
        report = _report(observer, args.event)
    except (OSError, UnicodeError, EnglishError, ValueError, RuntimeError, RecursionError):
        print("Causes trace refused: the source could not be safely compiled and traced.", file=sys.stderr)
        return 1
    output = json.dumps(report, ensure_ascii=False, indent=2) if args.json else _format_report(report)
    print(output)
    return 0
