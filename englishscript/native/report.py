from __future__ import annotations

import re
from collections import Counter
from pathlib import Path

from .._thread_status import render_thread_status
from ._coaching import render_loops


_REMARK = re.compile(r"^(?P<location>.*?):\s*(?:remark|warning|note):\s*(?P<detail>.*)$", re.I)
_PASS_TAG = re.compile(r"\[-Rpass(?:-(?:missed|analysis))?=([^\]]+)\]")
_WIDTH = re.compile(r"vectorization width:\s*(\d+)", re.I)
_INTERLEAVE = re.compile(r"interleaved count:\s*(\d+)", re.I)
_PERFORMANCE_PASSES = {"loop-vectorize", "slp-vectorizer", "loop-parallelize"}
_SOURCE_POSITION = re.compile(r"^(?P<path>.*):\d+:\d+$")
_SOURCE_LINE = re.compile(r"^(?P<path>.*):\d+$")


def _instructions(module):
    for function in module.functions:
        for block in function.blocks:
            yield from block.instructions
            yield block.terminator


def _control_flow_loop_headers(function):
    blocks = {block.id: block for block in function.blocks}
    if not blocks:
        return ()
    edges = {}
    for block in function.blocks:
        term = block.terminator
        targets = [operand.value for operand in term.operands
                   if getattr(operand, "type", None) == "block"]
        edges[block.id] = [target for target in targets if target in blocks]
    entry = function.blocks[0].id
    reachable = set()
    pending = [entry]
    while pending:
        current = pending.pop()
        if current in reachable:
            continue
        reachable.add(current)
        pending.extend(edges[current])
    predecessors = {block_id: set() for block_id in reachable}
    for source in reachable:
        for target in edges[source]:
            if target in reachable:
                predecessors[target].add(source)
    dominators = {block_id: ({block_id} if block_id == entry else set(reachable))
                  for block_id in reachable}
    changed = True
    while changed:
        changed = False
        for block_id in reachable - {entry}:
            incoming = predecessors[block_id]
            common = set.intersection(*(dominators[parent] for parent in incoming)) if incoming else set()
            updated = {block_id} | common
            if updated != dominators[block_id]:
                dominators[block_id] = updated
                changed = True
    headers = {target for source in reachable for target in edges[source]
               if target in dominators[source]}
    return tuple(blocks[header] for header in sorted(headers))


def _remark_lines(diagnostics, generated_source=None):
    remarks = []
    expected = Path(generated_source).resolve(strict=False) if generated_source else None
    seen = set()
    for line in (diagnostics or "").splitlines():
        if "remark:" not in line.casefold() and "warning:" not in line.casefold():
            continue
        match = _REMARK.match(line.strip())
        if match:
            location = match.group("location")
            detail = match.group("detail")
            position = _SOURCE_POSITION.match(location) or _SOURCE_LINE.match(location)
            location_path = position.group("path") if position else location
            if expected and Path(location_path).resolve(strict=False) != expected:
                continue
            pass_tag = _PASS_TAG.search(detail)
            if pass_tag and pass_tag.group(1) not in _PERFORMANCE_PASSES:
                continue
            if not pass_tag and not any(word in detail.casefold() for word in ("vector", "loop", "parallel")):
                continue
            item = (location, detail)
            if item not in seen:
                remarks.append(item)
                seen.add(item)
        else:
            if expected is None and any(word in line.casefold() for word in ("vector", "loop", "parallel")):
                remarks.append(("compiler", line.strip()))
    return remarks


def _plain_remark(detail):
    lowered = detail.casefold()
    missed = "not vectorized" in lowered or "missed" in lowered
    if missed:
        reason = detail.split(":", 1)[-1].strip()
        translations = (
            ("cannot identify array bounds", "The compiler could not establish safe array bounds."),
            ("could not determine number of loop iterations", "The compiler could not prove how many times the loop runs."),
            ("value that could not be identified as reduction", "The compiler could not prove the repeated update is a reduction."),
            ("unsafe dependent memory operations", "The compiler found memory operations whose order it could not safely change."),
            ("cannot prove it is safe to reorder", "The compiler could not prove that changing the operation order is safe."),
        )
        for phrase, translation in translations:
            if phrase in lowered:
                return translation
        return f"The compiler declined a vector optimization: {reason}"
    width = _WIDTH.search(detail)
    interleave = _INTERLEAVE.search(detail)
    if "vectorized loop" in lowered and width:
        text = f"The compiler processed loop values in groups of {width.group(1)}."
        if interleave:
            text += f" It interleaved {interleave.group(1)} such groups."
        return text
    if "vectorized" in lowered:
        return "The compiler reports that it applied a vector optimization."
    if "parallel" in lowered:
        return "The compiler reported a parallelization result."
    return f"The compiler reported: {detail}"


def render_performance_report(
    module,
    *,
    backend: str,
    optimize: str,
    compiler: str | None = None,
    diagnostics: str | None = None,
    compiled: bool = False,
    generated_source: str | None = None,
    program=None,
) -> str:
    instructions = list(_instructions(module))
    opcodes = Counter(instruction.opcode for instruction in instructions)
    blocks = [block for function in module.functions for block in function.blocks]
    branches = sum(block.terminator.opcode == "branch" for block in blocks)
    phis = sum(instruction.opcode == "phi" for instruction in instructions)
    may_fail = sum("may_fail" in instruction.effects for instruction in instructions)
    explicit_loops = sum(instruction.opcode in {"loop", "for_each", "iterate", "parallel_sum"} for instruction in instructions)
    loop_headers = tuple(header for function in module.functions
                         for header in _control_flow_loop_headers(function))
    loops = max(explicit_loops, len(loop_headers))
    remarks = _remark_lines(diagnostics, generated_source)

    lines = [
        "Performance report",
        "",
        f"Built with {backend.upper()} at optimization level {optimize}." if compiled
        else f"No native build was run; requested backend is {backend.upper()} at optimization level {optimize}.",
        "These findings come from the verified native IR and compiler messages. They are not runtime benchmarks.",
        "",
        *([*render_loops(program, module), ""] if program is not None else ()),
        "What the program contains",
        f"- {len(module.functions)} function(s) and {len(blocks)} basic block(s) in native IR.",
        f"- {branches} conditional branch(es) and {phis} merged value(s).",
        f"- {may_fail} instruction(s) marked as able to fail by the IR.",
        f"- Native IR operations: {', '.join(f'{name} ({count})' for name, count in sorted(opcodes.items())) or 'none'}.",
    ]
    if loops:
        lines.append(f"- {loops} loop(s) are represented in native IR, including loops encoded as control-flow cycles.")
        if loop_headers:
            locations = ", ".join(f"{header.terminator.span.source}:{header.terminator.span.line}"
                                    for header in loop_headers)
            lines.append(f"- Native loop headers originate at EnglishScript source line(s): {locations}.")
        lines.append("- These are scalar control-flow loops in this IR; they do not establish a collection row layout or distinct list items.")
    else:
        lines.append("- No loop operation is represented in native IR.")

    lines.extend(["", "Compiler feedback"])
    if not compiled:
        lines.append("- No compiler ran, so optimization remarks are unavailable.")
    elif remarks:
        if compiler:
            lines.append(f"- Compiler: {compiler}.")
        for location, detail in remarks:
            lines.append(f"- {_plain_remark(detail)}")
            lines.append(f"  Compiler detail at {location}: {detail}")
    else:
        if compiler:
            lines.append(f"- Compiler: {compiler}.")
        lines.append("- The compiler emitted no vectorization or parallelization remarks. This does not prove that no optimization occurred.")
    if compiled:
        lines.append("Only remarks located in the generated program source are listed; bundled runtime and system-header remarks are omitted.")
        lines.append("Compiler locations point to generated native files and are not mapped to EnglishScript lines.")

    lines.extend(["", render_thread_status()])

    lines.extend([
        "",
        "What this report cannot establish",
        "- This native IR has no collection, row-layout, or reaction model, so it cannot assess array-of-structures versus structure-of-arrays layout, aliasing between list items, or reaction-driven serialization.",
        "- Compiler vectorization remarks describe generated native code only; without collection and effect evidence they cannot justify a data-layout, aliasing, or reaction-serialization recommendation.",
        "- Vector width, parallel scheduling, thread count, GPU offload, and hot/cold column placement are unknown unless the compiler reports them explicitly.",
        "- The IR's failure effects do not prove that bounds checks or overflow checks were removed. No speedup or cost estimate is inferred.",
    ])
    return "\n".join(lines)
