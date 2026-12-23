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
    "Edges show only a runtime mark trigger or verb call followed by an observed nested state or output event; other dependencies may be missed.",
    "Isolated means no edge was observed, not that the event was independent. This trace cannot establish a complete history.",
    "This command is read-only: no repair or compensation is applied.",
)

_ALLOWED_TRACE_EFFECTS = frozenset({"user"})


def _has_disallowed_effects(effect_map):
    return bool(effect_map) and not (set(effect_map) <= _ALLOWED_TRACE_EFFECTS)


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
    candidates = []
    for proc in getattr(compiler, "procs", {}).values():
        candidates.append(proc)
        candidates.extend(getattr(proc, "shapes", ()))
    candidates.extend(getattr(compiler, "workouts", {}).values())
    candidates.extend(effects for _, effects in getattr(compiler, "reaction_effects", ()))
    for candidate in candidates:
        if (_has_disallowed_effects(getattr(candidate, "direct_effects", {}))
                or _has_disallowed_effects(getattr(candidate, "direct_unmocked_effects", {}))
                or getattr(candidate, "direct_reads_external", None) is not None
                or _has_disallowed_effects(getattr(candidate, "actual_unmocked_effects", {}))
                or getattr(candidate, "actual_reads_external", None) is not None
                or getattr(candidate, "direct_asks_user", None) is not None):
            return False
    return True


def _parse_compensators(raw_items):
    mapping = {}
    for raw in raw_items or ():
        if "=" not in raw:
            raise ValueError("Compensator bindings must use LINE=VERB_NAME.")
        left, right = raw.split("=", 1)
        line_no = int(left.strip())
        verb_name = " ".join(right.strip().lower().split())
        if line_no < 1 or not verb_name:
            raise ValueError("Compensator bindings need a positive line number and verb name.")
        mapping[line_no] = verb_name
    return mapping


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
            "basis": (
                "verb call followed by an observed nested state or output event"
                if "called verb" in edge.evidence
                else "runtime mark trigger followed by an observed nested state change"
            ),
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


def _proposal_report(observer, plan):
    by_id = {item.event_id: item for item in observer.observations}
    return {
        "kind": "englishscript.causal-repair-proposal",
        "version": 1,
        "read_only": True,
        "status": plan.status,
        "target": {"event": plan.target_id, "line": by_id[plan.target_id].line},
        "causal_cone": list(plan.event_ids),
        "reversible_actions": [
            {"event": action.event_id, "line": by_id[action.event_id].line,
             "changed_atoms": action.changed_atoms,
             "authorization_required": action.authorization_required}
            for action in plan.inverse_actions
        ],
        "compensation_handoffs": [
            {"event": handoff.event_id, "effect_id": handoff.effect_id,
             "description": handoff.description, "compensator": handoff.compensator,
             "status": handoff.status, "executed": handoff.executed}
            for handoff in plan.compensation_handoffs
        ],
        "reason": plan.reason,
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


def _format_proposal(report):
    lines = [
        f"Read-only repair proposal for {report['target']['event']} at line {report['target']['line']}.",
        f"Status: {report['status']}.",
        "Reversible internal actions (preview only, not applied):",
    ]
    if report["reversible_actions"]:
        for action in report["reversible_actions"]:
            lines.append(f"  Reverse {action['event']} (line {action['line']}): {action['changed_atoms']} state change(s).")
    else:
        lines.append("  None.")
    lines.append("External or output handoffs (cannot be undone):")
    if report["compensation_handoffs"]:
        for handoff in report["compensation_handoffs"]:
            comp = f" via {handoff['compensator']}" if handoff["compensator"] else ""
            lines.append(f"  {handoff['event']}: {handoff['description']} [{handoff['status']}{comp}].")
    else:
        lines.append("  None.")
    if report["reason"]:
        lines.append(f"Note: {report['reason']}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m englishscript causes",
        description="Run a bounded read-only local trace, inspect causal edges, and preview a causal repair proposal.",
    )
    parser.add_argument("file", metavar="FILE")
    parser.add_argument("--event", type=int, metavar="N",
                        help="one-based observed event; show its reachable causal edges or repair cone")
    parser.add_argument("--propose-repair", action="store_true",
                        help="preview a read-only causal repair proposal for --event without applying changes")
    parser.add_argument("--assume-complete", action="store_true",
                        help="assert that the observed causal edges are complete for repair previewing")
    parser.add_argument("--compensate", action="append", metavar="LINE=VERB",
                        help="declare a compensating verb for an output line in the read-only repair preview")
    parser.add_argument("--json", action="store_true", help="write the report as JSON")
    args = parser.parse_args(argv)
    if args.event is not None and args.event < 1:
        parser.error("--event must be a positive event number")
    if args.propose_repair and args.event is None:
        parser.error("--propose-repair requires --event N")
    path = Path(args.file).resolve()
    try:
        compensators = _parse_compensators(args.compensate)
        source = path.read_text(encoding="utf-8-sig")
        program = compile_source(source, str(path.parent), str(path))
        if not _safe_to_trace(program):
            print("Causes trace refused: this program has unsupported external effects, protected fields, or interactive behavior.",
                  file=sys.stderr)
            return 1
        classify = (lambda item: True) if args.propose_repair else None
        observer = TraceObserver(classify_internal=classify)

        async def run():
            world = await program.run_async(
                out=observer.observe_output,
                err=lambda *_: None,
                trace=observer,
                on_world=observer.bind_world,
                simulated=True,
            )
            observer.finish(world)
            return world

        asyncio.run(run())
        if not args.propose_repair:
            report = _report(observer, args.event)
            output = json.dumps(report, ensure_ascii=False, indent=2) if args.json else _format_report(report)
            print(output)
            return 0
        observations = observer.observations
        if args.event > len(observations):
            print(f"Causes trace refused: event {args.event} is outside the observed trace.", file=sys.stderr)
            return 1
        target_id = observations[args.event - 1].event_id
        plan = observer.plan_repair(
            target_id,
            caller_asserts_complete=args.assume_complete,
            compensators=compensators,
        )
        proposal = _proposal_report(observer, plan)
        output = json.dumps(proposal, ensure_ascii=False, indent=2) if args.json else _format_proposal(proposal)
        print(output)
        return 0
    except (OSError, UnicodeError, EnglishError, ValueError, RuntimeError, RecursionError):
        print("Causes trace refused: the source could not be safely compiled and traced.", file=sys.stderr)
        return 1
