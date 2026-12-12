from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import PurePath
from collections.abc import Mapping
import hashlib
import json


class IRValidationError(ValueError):
    pass


class UnsupportedSemanticsError(ValueError):
    pass


@dataclass(frozen=True)
class Span:
    source: str
    line: int
    column: int
    end_column: int

    def to_dict(self):
        return {"source": self.source, "line": self.line, "column": self.column,
                "end_column": self.end_column}


@dataclass(frozen=True)
class Literal:
    type: str
    value: object

    def to_dict(self):
        value = self.value
        if isinstance(value, Fraction):
            value = {"numerator": value.numerator, "denominator": value.denominator}
        return {"literal": self.type, "value": value}


@dataclass(frozen=True)
class Value:
    id: str
    type: str

    def to_dict(self):
        return {"value": self.id, "type": self.type}


@dataclass(frozen=True)
class Instruction:
    opcode: str
    result: Value | None
    operands: tuple[Value | Literal, ...]
    span: Span
    effects: tuple[str, ...] = ()
    incoming: tuple[tuple[str, Value], ...] = ()
    proof_facts: tuple[dict, ...] = ()

    def to_dict(self):
        return {
            "opcode": self.opcode,
            "result": self.result.to_dict() if self.result is not None else None,
            "operands": [operand.to_dict() for operand in self.operands],
            "span": self.span.to_dict(),
            "effects": list(self.effects),
            "incoming": [[block, value.to_dict()] for block, value in self.incoming],
            "proof_facts": [dict(fact) for fact in self.proof_facts],
        }


@dataclass(frozen=True)
class Block:
    id: str
    instructions: tuple[Instruction, ...]
    terminator: Instruction

    def to_dict(self):
        return {"id": self.id, "instructions": [ins.to_dict() for ins in self.instructions],
                "terminator": self.terminator.to_dict()}


@dataclass(frozen=True)
class Function:
    id: str
    name: str
    params: tuple[Value, ...]
    return_type: str
    blocks: tuple[Block, ...]
    effects: tuple[str, ...] = ()
    span: Span | None = None

    def to_dict(self):
        return {"id": self.id, "name": self.name, "params": [v.to_dict() for v in self.params],
                "return_type": self.return_type, "blocks": [b.to_dict() for b in self.blocks],
                "effects": list(self.effects), "span": self.span.to_dict() if self.span else None}


@dataclass(frozen=True)
class Module:
    name: str
    functions: tuple[Function, ...]

    def to_dict(self):
        return {"name": self.name, "functions": [fn.to_dict() for fn in self.functions]}


def _plain(value):
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_plain(item) for item in value)
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _value_fingerprint(value, instructions):
    definitions = {instruction.result.id: instruction for instruction in instructions if instruction.result is not None}
    active = set()

    def encode(current):
        if current.id in active:
            raise IRValidationError("A cycle was found while fingerprinting an SSA value.")
        instruction = definitions.get(current.id)
        if instruction is None or instruction.result.type != current.type:
            raise IRValidationError(f"SSA value {current.id!r} has no matching definition.")
        active.add(current.id)
        operands = []
        for operand in instruction.operands:
            if isinstance(operand, Value):
                operands.append({"value": encode(operand)})
            else:
                operands.append(operand.to_dict())
        active.remove(current.id)
        return {"type": current.type, "opcode": instruction.opcode, "effects": list(instruction.effects),
                "operands": operands}

    payload = json.dumps(encode(value), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


_NUM = "number"
_MONEY = "money"
_PERCENT = "percent"
_BOOL = "yes or no"
_TEXT = "text"
_SUPPORTED = {_NUM, _MONEY, _PERCENT, _BOOL, _TEXT}
_BINARY_NUM = {"add", "sub", "mul", "div", "mod"}
_COMPARE = {"eq", "ne", "lt", "le", "gt", "ge"}
_TERMINATORS = {"jump", "branch", "return"}
_EFFECTS = {"io", "may_fail"}


def _span(line, source):
    number = getattr(line, "number", 1) if line is not None else 1
    text = getattr(line, "text", "") if line is not None else ""
    start = getattr(line, "indent", 0) if line is not None else 0
    return Span(str(source), number, start, len(text))


def _literal_type(type_):
    return type_ if type_ in _SUPPORTED else None


def lower_program(program, *, source_name=None, parallel_workers=0, fold_constants=False):
    if isinstance(parallel_workers, bool) or not isinstance(parallel_workers, int) or parallel_workers < 0 or parallel_workers > 64:
        raise ValueError("parallel_workers must be a whole number from 0 through 64.")
    source = source_name
    if source is None:
        main = getattr(getattr(program, "compiler", None), "main", None)
        source = getattr(main, "path", None) or getattr(main, "name", None) or "<memory>"
    source = str(source)
    module_name = PurePath(source).stem if source not in ("<memory>", "") else "program"
    from ..prover import SPromise
    promise_steps = {
        index: step.sym
        for index, step in enumerate(program.steps)
        if isinstance(getattr(step, "sym", None), SPromise)
    }
    if promise_steps:
        from .._proof_facts import export_verified_facts
        facts = export_verified_facts(program)
    else:
        facts = ()
    emitter = _Lowerer(source, promise_steps, facts, parallel_workers, fold_constants)
    emitter.lower_steps(program.steps)
    span = emitter.spans[0] if emitter.spans else Span(source, 1, 0, 0)
    emitter.finish(Instruction("return", None, (), span))
    fn = Function("main", "main", (), "nothing", tuple(emitter.blocks), tuple(sorted(emitter.effects)), span)
    module = Module(module_name, (fn,))
    verify_module(module)
    return module


class _Lowerer:
    def __init__(self, source, promise_steps=(), proof_facts=(), parallel_workers=0, fold_constants=False):
        self.fold_constants = fold_constants
        self.source = source
        self.instructions = []
        self.spans = []
        self.blocks = []
        self.block_id = "b0"
        self.next_block = 1
        self.effects = set()
        self.values = {}
        self.constant_values = {}
        self.next_value = 0
        self.promise_steps = promise_steps
        self.proof_facts = {fact.step_index: fact for fact in proof_facts}
        self.pending_facts = []
        self.current_step_index = -1
        self.control_depth = 0
        self.top_level_direct_if = False
        self.parallel_workers = parallel_workers

    def value(self, type_, span, opcode, operands=(), effects=()):
        if type_ not in _SUPPORTED:
            raise UnsupportedSemanticsError(f"Unsupported ES-IR value type {type_!r} at {span.source}:{span.line}.")
        value = Value(f"v{self.next_value}", type_)
        self.next_value += 1
        self.instructions.append(Instruction(opcode, value, tuple(operands), span, tuple(sorted(effects))))
        if opcode == "const" and type_ == _NUM and len(operands) == 1:
            literal = operands[0]
            if isinstance(literal, Literal) and literal.type == _NUM:
                self.constant_values[value.id] = literal.value
        elif opcode == "neg" and len(operands) == 1 and isinstance(operands[0], Value):
            if operands[0].id in self.constant_values:
                self.constant_values[value.id] = -self.constant_values[operands[0].id]
        self.spans.append(span)
        self.effects.update(effects)
        return value

    def expression(self, sym, span):
        from ..prover import SAbs, SBin, SCmp, SConst, SNeg, SNot, SVar

        if isinstance(sym, SConst):
            type_ = _literal_type(sym.type_)
            if type_ is None:
                raise UnsupportedSemanticsError(f"Unsupported constant type {sym.type_!r} at {span.source}:{span.line}.")
            if type_ in {_NUM, _MONEY, _PERCENT} and (not isinstance(sym.value, (int, Fraction)) or isinstance(sym.value, bool)):
                raise UnsupportedSemanticsError(f"Unsupported {type_} constant at {span.source}:{span.line}.")
            if type_ == _BOOL and not isinstance(sym.value, bool):
                raise UnsupportedSemanticsError(f"Unsupported yes-or-no constant at {span.source}:{span.line}.")
            if type_ == _TEXT and not isinstance(sym.value, str):
                raise UnsupportedSemanticsError(f"Unsupported text constant at {span.source}:{span.line}.")
            return self.value(type_, span, "const", (Literal(type_, sym.value),))
        if isinstance(sym, SVar):
            if sym.slot not in self.values:
                raise UnsupportedSemanticsError(f"Variable {sym.name!r} has no earlier supported SSA definition at {span.source}:{span.line}.")
            return self.values[sym.slot]
        if isinstance(sym, SBin):
            op = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}.get(sym.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported arithmetic operator {sym.op!r} at {span.source}:{span.line}.")
            if self.fold_constants and op in {"add", "sub"} and sym.type_ == _NUM:
                folded = _bounded_integer_result(sym.left, sym.right, op, self.values, self.constant_values)
                if folded is not None:
                    return self.value(_NUM, span, "const", (Literal(_NUM, folded),))
            left = self.expression(sym.left, span)
            right = self.expression(sym.right, span)
            if sym.type_ == _MONEY:
                if op in {"add", "sub"} and left.type == _MONEY and right.type == _MONEY:
                    pass
                elif op == "mul" and ((left.type == _MONEY and right.type in {_NUM, _PERCENT})
                                        or (right.type == _MONEY and left.type in {_NUM, _PERCENT})):
                    if right.type == _MONEY:
                        left, right = right, left
                elif op == "div" and left.type == _MONEY and right.type in {_NUM, _PERCENT}:
                    pass
                else:
                    raise UnsupportedSemanticsError(f"Unsupported money arithmetic shape for {op!r} at {span.source}:{span.line}.")
            elif _MONEY in {left.type, right.type}:
                raise UnsupportedSemanticsError(f"Mixed money and scalar arithmetic is not supported at {span.source}:{span.line}.")
            effects = ("may_fail",) if op in {"div", "mod"} else ()
            return self.value(sym.type_, span, op, (left, right), effects)
        if isinstance(sym, SCmp):
            op = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}.get(sym.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported comparison {sym.op!r} at {span.source}:{span.line}.")
            left = self.expression(sym.left, span)
            right = self.expression(sym.right, span)
            if _MONEY in {left.type, right.type} and (left.type != _MONEY or right.type != _MONEY):
                raise UnsupportedSemanticsError(f"Money comparisons require two USD money values at {span.source}:{span.line}.")
            return self.value(_BOOL, span, op, (left, right))
        if isinstance(sym, SNeg):
            return self.value(sym.type_, span, "neg", (self.expression(sym.inner, span),))
        if isinstance(sym, SAbs):
            if sym.type_ == _MONEY:
                raise UnsupportedSemanticsError(f"Money absolute value is not supported in native ES-IR at {span.source}:{span.line}.")
            return self.value(sym.type_, span, "abs", (self.expression(sym.inner, span),))
        if isinstance(sym, SNot):
            return self.value(_BOOL, span, "not", (self.expression(sym.inner, span),))
        raise UnsupportedSemanticsError(f"Unsupported compiled expression {type(sym).__name__} at {span.source}:{span.line}.")

    def lower_sym(self, sym, span):
        from ..compiler import SOutput
        from ..prover import SAssign, SIf, SLoop, SNoop, SPromise, SSeedRandom, SSeq

        own_span = _span(getattr(sym, "line", None), self.source) if getattr(sym, "line", None) is not None else span

        if isinstance(sym, SSeq):
            for child in sym.steps:
                self.lower_sym(child, own_span)
            return
        if isinstance(sym, SAssign):
            if sym.target_kind != "var":
                raise UnsupportedSemanticsError(f"Unsupported assignment target {sym.target_kind!r} at {span.source}:{span.line}.")
            if sym.expr is None:
                raise UnsupportedSemanticsError(f"Assignment without a compiled value at {span.source}:{span.line}.")
            result = self.expression(sym.expr, span)
            if sym.val_type and sym.val_type != result.type:
                raise UnsupportedSemanticsError(f"Assignment type mismatch at {span.source}:{span.line}: expected {sym.val_type}, got {result.type}.")
            self.values[sym.target] = result
            return
        if isinstance(sym, SIf):
            self.lower_if(sym, own_span)
            return
        if isinstance(sym, SLoop):
            if sym.kind != "repeat" or sym.count_expr is None:
                raise UnsupportedSemanticsError(f"Only deterministic counted Repeat loops are supported at {own_span.source}:{own_span.line}.")
            self.lower_repeat(sym, own_span)
            return
        if isinstance(sym, SPromise):
            fact = self.proof_facts.get(self.current_step_index)
            if (fact is None or self.promise_steps.get(self.current_step_index) is not sym
                    or fact.promise is not sym or fact.condition is not sym.cond
                    or fact.status != "holds" or fact.scope != "main" or fact.assumptions):
                raise UnsupportedSemanticsError(f"The compiled promise has no supported verified proof fact at {own_span.source}:{own_span.line}.")
            slots = dict(self.values)
            values = {slot: slots.get(slot) for slot in fact.subjects}
            if any(value is None for value in values.values()):
                raise UnsupportedSemanticsError(f"A verified proof subject has no compiled value at {own_span.source}:{own_span.line}.")
            instructions = [ins for block in self.blocks for ins in block.instructions] + self.instructions
            fingerprints = {slot: _value_fingerprint(value, instructions) for slot, value in values.items()}
            self.pending_facts.append((fact, values, fingerprints))
            return
        if isinstance(sym, SSeedRandom):
            raise UnsupportedSemanticsError(f"Random seed mutation is not supported in native ES-IR at {own_span.source}:{own_span.line}.")
        if isinstance(sym, SOutput):
            if sym.to_error:
                raise UnsupportedSemanticsError(f"Writing to the error stream is not supported at {span.source}:{span.line}.")
            if len(sym.exprs) != 1:
                raise UnsupportedSemanticsError(f"Only one scalar Say value is supported at {span.source}:{span.line}.")
            result = self.expression(sym.exprs[0], span)
            if sym.value_type != result.type:
                raise UnsupportedSemanticsError(f"Say type mismatch at {span.source}:{span.line}.")
            if result.type == _PERCENT:
                raise UnsupportedSemanticsError(f"Percent formatting is not supported in native ES-IR at {span.source}:{span.line}.")
            self.instructions.append(Instruction("output", None, (result,), span, ("io",)))
            self.spans.append(span)
            self.effects.add("io")
            return
        if isinstance(sym, SNoop):
            raise UnsupportedSemanticsError(f"An unclassified compiler no-op may have runtime effects; refusing native lowering at {own_span.source}:{own_span.line}.")
        raise UnsupportedSemanticsError(f"Unsupported compiled statement {type(sym).__name__} at {span.source}:{span.line}.")

    def new_block_id(self):
        block_id = f"b{self.next_block}"
        self.next_block += 1
        return block_id

    def start(self, block_id):
        self.block_id = block_id
        self.instructions = []

    def finish(self, terminator):
        self.blocks.append(Block(self.block_id, tuple(self.instructions), terminator))

    def jump_to(self, target, span):
        self.finish(Instruction("jump", None, (Literal("block", target),), span))

    def lower_if(self, sym, span):
        if not sym.branches:
            raise UnsupportedSemanticsError(f"An empty conditional is not supported at {span.source}:{span.line}.")
        if any(condition is None for condition, _ in sym.branches):
            raise UnsupportedSemanticsError(f"An unconditional or implicit conditional branch is not supported at {span.source}:{span.line}.")
        base_values = dict(self.values)
        merge_id = self.new_block_id()
        incoming = []
        branches = list(sym.branches)
        is_top_level = self.control_depth == 0 and self.top_level_direct_if
        for index, (condition, body) in enumerate(branches):
            cond_value = self.expression(condition, span)
            body_id = self.new_block_id()
            false_id = self.new_block_id()
            branch_span = _span(getattr(condition, "line", None), self.source) if getattr(condition, "line", None) else span
            proof_facts = self.matching_proof_facts(condition, branch_span) if is_top_level else ()
            self.finish(Instruction("branch", None,
                                    (cond_value, Literal("block", body_id), Literal("block", false_id)),
                                    branch_span, proof_facts=proof_facts))
            self.start(body_id)
            self.values = dict(base_values)
            self.control_depth += 1
            self.lower_children(body, span)
            self.control_depth -= 1
            body_values = dict(self.values)
            body_exit = self.block_id
            self.jump_to(merge_id, span)
            incoming.append((body_exit, body_values))
            self.start(false_id)
        self.values = dict(base_values)
        self.control_depth += 1
        self.lower_children(sym.else_steps, span)
        self.control_depth -= 1
        else_values = dict(self.values)
        else_exit = self.block_id
        self.jump_to(merge_id, span)
        incoming.append((else_exit, else_values))
        self.start(merge_id)
        merged = {}
        slots = set.intersection(*(set(values) for _, values in incoming)) if incoming else set()
        for slot in sorted(slots, key=str):
            values = [(pred, env[slot]) for pred, env in incoming]
            distinct = {value.id for _, value in values}
            if len(distinct) == 1:
                merged[slot] = values[0][1]
                continue
            type_ = values[0][1].type
            if any(value.type != type_ for _, value in values):
                raise UnsupportedSemanticsError(f"Conditional assigns incompatible types to {slot!r} at {span.source}:{span.line}.")
            phi = Value(f"v{self.next_value}", type_)
            self.next_value += 1
            self.instructions.append(Instruction("phi", phi, (), span, incoming=tuple(values)))
            self.spans.append(span)
            merged[slot] = phi
        self.values = merged
        if is_top_level:
            self.pending_facts.clear()

    def matching_proof_facts(self, condition, span):
        from .._proof_facts import canonical_predicate

        predicate = canonical_predicate(condition)
        if predicate is None or not _simple_proof_predicate(predicate):
            return ()
        matched = []
        for fact, original_values, original_fingerprints in self.pending_facts:
            if (fact.step_index >= self.current_step_index or fact.line >= span.line
                    or fact.source != span.source or fact.scope != "main" or fact.status != "holds"
                    or fact.assumptions or fact.predicate != predicate):
                continue
            if not fact.subjects or any(
                original_values.get(slot) is None
                or self.values.get(slot) is None
                or original_values[slot].id != self.values[slot].id
                or original_fingerprints.get(slot) != _value_fingerprint(
                    self.values[slot], [ins for block in self.blocks for ins in block.instructions] + self.instructions
                )
                for slot in fact.subjects
            ):
                continue
            matched.append({
                "source": fact.source,
                "scope": fact.scope,
                "step_index": fact.step_index,
                "line": fact.line,
                "status": fact.status,
                "assumptions": tuple(fact.assumptions),
                "subjects": tuple(fact.subjects),
                "value_ids": {slot: original_values[slot].id for slot in fact.subjects},
                "value_fingerprints": dict(original_fingerprints),
                "predicate": _plain(fact.predicate),
            })
        return tuple(matched)

    def lower_children(self, children, default_span):
        for child in children:
            child_span = _span(getattr(child, "line", None), self.source) if getattr(child, "line", None) is not None else default_span
            self.lower_sym(child, child_span)

    def lower_repeat(self, sym, span):
        from ..prover import SConst

        count_sym = sym.count_expr
        if not isinstance(count_sym, SConst):
            raise UnsupportedSemanticsError(f"Repeat count must be a compiled constant for native lowering at {span.source}:{span.line}.")
        count = count_sym.value
        if count_sym.type_ != _NUM or not isinstance(count, (int, Fraction)) or isinstance(count, bool):
            raise UnsupportedSemanticsError(f"Repeat count must be an exact number at {span.source}:{span.line}.")
        count = Fraction(count)
        if count.denominator != 1 or count < 0:
            raise UnsupportedSemanticsError(f"Repeat count must be a nonnegative whole number at {span.source}:{span.line}.")
        if self.parallel_workers > 1 and self._parallel_reduction(sym, count, span):
            return
        carried_slots = _assigned_slots(sym.body)
        base_values = dict(self.values)
        carried_slots = sorted((slot for slot in carried_slots if slot in base_values), key=str)
        count_value = self.expression(count_sym, span)
        zero = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),))
        one = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(1)),))
        preheader = self.block_id
        header = self.new_block_id()
        body = self.new_block_id()
        exit_block = self.new_block_id()
        self.jump_to(header, span)

        self.start(header)
        counter = Value(f"v{self.next_value}", _NUM)
        self.next_value += 1
        loop_values = {}
        phi_nodes = [Instruction("phi", counter, (), span)]
        for slot in carried_slots:
            value = Value(f"v{self.next_value}", base_values[slot].type)
            self.next_value += 1
            loop_values[slot] = value
            phi_nodes.append(Instruction("phi", value, (), span))
        self.values = {**base_values, **loop_values}
        condition = self.value(_BOOL, span, "lt", (counter, count_value))
        self.finish(Instruction("branch", None,
                                (condition, Literal("block", body), Literal("block", exit_block)), span))
        header_index = len(self.blocks) - 1

        self.start(body)
        self.values = {**base_values, **loop_values}
        self.control_depth += 1
        self.lower_children(sym.body, span)
        self.control_depth -= 1
        body_values = dict(self.values)
        latch = self.block_id
        next_counter = self.value(_NUM, span, "add", (counter, one))
        self.jump_to(header, span)
        if len(self.blocks) == 0 or self.blocks[header_index].id != header:
            raise IRValidationError("Internal loop block ordering failure.")
        backedge = [(latch, next_counter)]
        phis = [replace(phi_nodes[0], incoming=((preheader, zero), *backedge))]
        for slot, phi in zip(carried_slots, phi_nodes[1:]):
            next_value = body_values.get(slot)
            if next_value is None:
                raise UnsupportedSemanticsError(f"Loop body does not preserve carried value {slot!r} at {span.source}:{span.line}.")
            initial_value = base_values[slot]
            phis.append(replace(phi, incoming=((preheader, initial_value), (latch, next_value))))
        header_block = self.blocks[header_index]
        self.blocks[header_index] = replace(header_block, instructions=tuple(phis) + header_block.instructions)
        self.spans.extend(span for _ in phis)
        self.start(exit_block)
        self.values = {**base_values, **loop_values}
        self.pending_facts.clear()

    def _parallel_reduction(self, sym, count, span):
        from ..prover import SAssign, SBin, SConst, SVar

        if len(sym.body) != 1 or not isinstance(sym.body[0], SAssign):
            return False
        update = sym.body[0]
        if update.target_kind != "var" or update.target not in self.values or not isinstance(update.expr, SBin):
            return False
        if update.expr.op != "+" or not isinstance(update.expr.left, SVar) or update.expr.left.slot != update.target:
            return False
        step = update.expr.right
        if not isinstance(step, SConst) or step.type_ != _NUM:
            return False
        delta = Fraction(step.value)
        if delta.denominator != 1:
            return False
        initial = self._constant_value(self.values[update.target])
        if initial is None or initial.denominator != 1:
            return False
        initial = initial.numerator
        delta = delta.numerator
        iterations = count.numerator
        reduction = iterations * delta
        final = initial + reduction
        low, high = -(1 << 63), (1 << 63) - 1
        if not (0 <= iterations <= high and low <= initial <= high and low <= delta <= high
                and low <= reduction <= high and low <= final <= high):
            return False
        result = Value(f"v{self.next_value}", _NUM)
        self.next_value += 1
        self.instructions.append(Instruction(
            "parallel_sum", result,
            (Literal("i64", initial), Literal("i64", iterations), Literal("i64", delta),
             Literal("i64", self.parallel_workers)), span,
        ))
        self.spans.append(span)
        self.values[update.target] = result
        return True

    def _constant_value(self, value):
        return self.constant_values.get(value.id)

    def lower_steps(self, steps):
        from ..prover import SIf

        for index, step in enumerate(steps):
            sym = getattr(step, "sym", None)
            line = getattr(step, "line", None)
            span = _span(line, self.source)
            if sym is None:
                raise UnsupportedSemanticsError(f"Compiled step has no symbolic form at {span.source}:{span.line}.")
            self.current_step_index = index
            self.top_level_direct_if = isinstance(sym, SIf)
            self.lower_sym(sym, span)


def verify_module(module):
    if not isinstance(module, Module):
        raise IRValidationError("Expected an ES-IR Module.")
    function_ids = [fn.id for fn in module.functions]
    if len(function_ids) != len(set(function_ids)):
        raise IRValidationError("Function IDs must be unique.")
    if not module.functions:
        raise IRValidationError("An ES-IR module needs at least one function.")
    for fn in module.functions:
        _verify_function(fn)


def _verify_function(fn):
    if not fn.id or not fn.name or not fn.blocks:
        raise IRValidationError("A function needs an ID, name, and at least one block.")
    if fn.return_type not in _SUPPORTED | {"nothing"}:
        raise IRValidationError(f"Function {fn.name!r} has unsupported return type {fn.return_type!r}.")
    if any(effect not in _EFFECTS for effect in fn.effects):
        raise IRValidationError(f"Function {fn.name!r} has an unknown effect.")
    block_ids = [block.id for block in fn.blocks]
    if len(block_ids) != len(set(block_ids)):
        raise IRValidationError(f"Function {fn.name!r} has duplicate block IDs.")
    blocks = {block.id: block for block in fn.blocks}
    predecessors = {block_id: set() for block_id in block_ids}
    for block in fn.blocks:
        term = block.terminator
        if term.opcode not in _TERMINATORS or term.result is not None:
            raise IRValidationError(f"Block {block.id!r} must end in a jump, branch, or return.")
        if term.effects or term.incoming:
            raise IRValidationError(f"Terminator in block {block.id!r} cannot have effects or phi inputs.")
        if term.opcode == "jump":
            if len(term.operands) != 1:
                raise IRValidationError(f"Jump in block {block.id!r} needs exactly one target.")
            target = _block_operand(term.operands, 0, block.id)
            if target not in blocks:
                raise IRValidationError(f"Terminator in block {block.id!r} targets missing block {target!r}.")
            predecessors[target].add(block.id)
        elif term.opcode == "branch":
            if len(term.operands) != 3 or not isinstance(term.operands[0], Value) or term.operands[0].type != _BOOL:
                raise IRValidationError(f"Branch in block {block.id!r} needs a yes-or-no condition and two targets.")
            left = _block_operand(term.operands, 1, block.id)
            right = _block_operand(term.operands, 2, block.id)
            if left not in blocks or right not in blocks:
                raise IRValidationError(f"Branch in block {block.id!r} targets a missing block.")
            predecessors[left].add(block.id)
            predecessors[right].add(block.id)
        elif term.opcode == "return":
            if fn.return_type == "nothing":
                if term.operands:
                    raise IRValidationError(f"Void function {fn.name!r} returns a value.")
            elif len(term.operands) != 1 or not isinstance(term.operands[0], Value) or term.operands[0].type != fn.return_type:
                raise IRValidationError(f"Return type mismatch in function {fn.name!r}.")
    params = {}
    for param in fn.params:
        if param.type not in _SUPPORTED:
            raise IRValidationError(f"Parameter {param.id!r} has unsupported type {param.type!r}.")
        if param.id in params:
            raise IRValidationError(f"Duplicate parameter value {param.id!r}.")
        params[param.id] = param.type
    definitions = {param.id: (param, None, -1) for param in fn.params}
    instruction_defs = {}
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode in _TERMINATORS:
                raise IRValidationError(f"Terminator appears as an instruction in block {block.id!r}.")
            if ins.result is not None:
                if ins.result.id in definitions:
                    raise IRValidationError(f"SSA value {ins.result.id!r} is defined more than once.")
                definitions[ins.result.id] = (ins.result, block.id, index)
                instruction_defs[ins.result.id] = ins
            if any(effect not in _EFFECTS for effect in ins.effects):
                raise IRValidationError(f"Instruction {ins.opcode!r} has an unknown effect.")
            if not set(ins.effects).issubset(set(fn.effects)):
                raise IRValidationError(f"Function {fn.name!r} omits an instruction effect.")
            _verify_instruction(ins, fn.name)
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode == "phi":
                incoming_blocks = [pred for pred, _ in ins.incoming]
                if len(incoming_blocks) != len(set(incoming_blocks)) or set(incoming_blocks) != predecessors[block.id]:
                    raise IRValidationError(f"Phi in block {block.id!r} must have one input from each predecessor.")
                if not ins.result or any(value.type != ins.result.type for _, value in ins.incoming):
                    raise IRValidationError(f"Phi in block {block.id!r} has inconsistent value types.")
            elif ins.incoming:
                raise IRValidationError(f"Only phi instructions may have incoming values.")
            for operand in ins.operands:
                if isinstance(operand, Value):
                    if operand.id not in definitions:
                        raise IRValidationError(f"Use of undefined SSA value {operand.id!r}.")
                    if definitions[operand.id][0].type != operand.type:
                        raise IRValidationError(f"SSA value {operand.id!r} is used with a different type.")
        for operand in block.terminator.operands:
            if isinstance(operand, Value):
                if operand.id not in definitions:
                    raise IRValidationError(f"Use of undefined SSA value {operand.id!r}.")
                if definitions[operand.id][0].type != operand.type:
                    raise IRValidationError(f"SSA value {operand.id!r} is used with a different type.")
    dominators = _dominators(blocks, predecessors, fn.blocks[0].id)
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode == "phi":
                uses = ins.incoming
            else:
                uses = tuple((block.id, value) for value in ins.operands if isinstance(value, Value))
            for pred, value in uses:
                _verify_dominating_use(value, pred, definitions, dominators, len(blocks[pred].instructions))
        for value in block.terminator.operands:
            if isinstance(value, Value):
                _verify_dominating_use(value, block.id, definitions, dominators, len(block.instructions))


def _block_operand(operands, index, source):
    if len(operands) <= index or not isinstance(operands[index], Literal) or operands[index].type != "block":
        raise IRValidationError(f"Terminator in block {source!r} has an invalid target.")
    target = operands[index].value
    if not isinstance(target, str):
        raise IRValidationError(f"Terminator in block {source!r} has an invalid target ID.")
    return target


def _verify_proof_fact(fact, span, function):
    required = {"source", "scope", "step_index", "line", "status", "assumptions", "subjects", "predicate"}
    if not isinstance(fact, dict) or set(fact) != required | {"value_ids"}:
        raise IRValidationError("A branch proof fact has an invalid schema.")
    if (not isinstance(fact["source"], str) or not fact["source"] or fact["source"] != span.source
            or fact["scope"] != "main" or function.id != "main"
            or not isinstance(fact["step_index"], int) or fact["step_index"] < 0
            or not isinstance(fact["line"], int) or fact["line"] < 1 or fact["line"] >= span.line
            or fact["status"] != "holds" or fact["assumptions"] not in ((), [])
            or not isinstance(fact["subjects"], (tuple, list))
            or any(not isinstance(subject, str) or not subject for subject in fact["subjects"])
            or len(set(fact["subjects"])) != len(fact["subjects"])
            or not isinstance(fact["value_ids"], dict)
            or set(fact["value_ids"]) != set(fact["subjects"])
            or any(not isinstance(value_id, str) or not value_id for value_id in fact["value_ids"].values())
            or not _simple_proof_predicate(fact["predicate"])):
        raise IRValidationError("A branch proof fact is not a verified, unassumed main-scope fact from an earlier source line.")
    predicate_slots = {
        term["var"]["slot"] for term in (fact["predicate"]["left"], fact["predicate"]["right"])
        if "var" in term
    }
    if predicate_slots != set(fact["subjects"]):
        raise IRValidationError("A branch proof fact subject list does not match its predicate.")


def _simple_proof_predicate(predicate):
    if (not isinstance(predicate, Mapping) or set(predicate) != {"cmp", "left", "right"}
            or predicate["cmp"] not in {"eq", "ne", "lt", "le", "gt", "ge"}):
        return False

    def valid_term(term):
        if not isinstance(term, Mapping) or len(term) != 1:
            return False
        if "var" in term:
            value = term["var"]
            return (isinstance(value, Mapping) and set(value) == {"slot", "type"}
                    and isinstance(value["slot"], str) and value["slot"]
                    and value["type"] in {_NUM, _BOOL, _TEXT})
        if "const" in term:
            value = term["const"]
            if not isinstance(value, Mapping) or "type" not in value:
                return False
            if value["type"] == _NUM:
                return (set(value) == {"type", "numerator", "denominator"}
                        and isinstance(value["numerator"], int) and not isinstance(value["numerator"], bool)
                        and isinstance(value["denominator"], int) and not isinstance(value["denominator"], bool)
                        and value["denominator"] > 0)
            if value["type"] == _BOOL:
                return set(value) == {"type", "value"} and isinstance(value["value"], bool)
            if value["type"] == _TEXT:
                return set(value) == {"type", "value"} and isinstance(value["value"], str)
        return False

    return valid_term(predicate["left"]) and valid_term(predicate["right"])


def _verify_fact_matches_branch(fact, terminator, definitions, instruction_defs):
    if len(terminator.operands) != 3 or not isinstance(terminator.operands[0], Value):
        raise IRValidationError("A proof fact requires a typed branch condition.")
    condition = instruction_defs.get(terminator.operands[0].id)
    predicate = fact["predicate"]
    if condition is None or condition.opcode != predicate["cmp"] or len(condition.operands) != 2:
        raise IRValidationError("A proof fact does not match its branch comparison opcode.")
    for term, operand in zip((predicate["left"], predicate["right"]), condition.operands):
        if not isinstance(operand, Value):
            raise IRValidationError("A proof fact comparison uses a non-SSA operand.")
        if "var" in term:
            variable = term["var"]
            if (variable["type"] != operand.type or fact["value_ids"].get(variable["slot"]) != operand.id
                    or definitions[operand.id][0].type != variable["type"]):
                raise IRValidationError("A proof fact variable does not match the branch's SSA operand.")
        else:
            constant = term["const"]
            producer = instruction_defs.get(operand.id)
            if producer is None or producer.opcode != "const" or len(producer.operands) != 1:
                raise IRValidationError("A proof fact constant does not match a compiled branch constant.")
            literal = producer.operands[0]
            if not isinstance(literal, Literal) or literal.type != constant["type"]:
                raise IRValidationError("A proof fact constant has the wrong branch operand type.")
            if constant["type"] == _NUM:
                value = Fraction(literal.value)
                matches = value.numerator == constant["numerator"] and value.denominator == constant["denominator"]
            else:
                matches = literal.value == constant["value"]
            if not matches:
                raise IRValidationError("A proof fact constant does not match the branch's compiled value.")


def _verify_instruction(ins, function_name):
    result = ins.result
    args = ins.operands
    if ins.opcode == "parallel_sum":
        if (result is None or result.type != _NUM or len(args) != 4
                or any(not isinstance(arg, Literal) or arg.type != "i64" or isinstance(arg.value, bool)
                       or not isinstance(arg.value, int) for arg in args)
                or ins.effects):
            raise IRValidationError("parallel_sum needs four exact whole-number constants and a number result.")
        initial, count, delta, workers = (arg.value for arg in args)
        reduction = count * delta
        final = initial + reduction
        if (count < 0 or count >= 1 << 63 or workers < 2 or workers > 64
                or not (-(1 << 63) <= initial <= (1 << 63) - 1)
                or not (-(1 << 63) <= delta <= (1 << 63) - 1)
                or not (-(1 << 63) <= reduction <= (1 << 63) - 1)
                or not (-(1 << 63) <= final <= (1 << 63) - 1)):
            raise IRValidationError("parallel_sum constants do not satisfy the bounded exact-integer proof.")
        return
    if ins.opcode == "const":
        if result is None or len(args) != 1 or not isinstance(args[0], Literal) or args[0].type != result.type:
            raise IRValidationError("A const instruction needs one same-typed literal result.")
        if result.type not in _SUPPORTED:
            raise IRValidationError(f"Unsupported IR type {result.type!r}.")
        value = args[0].value
        valid = ((result.type in {_NUM, _MONEY, _PERCENT} and isinstance(value, (int, Fraction)) and not isinstance(value, bool))
                 or (result.type == _BOOL and isinstance(value, bool))
                 or (result.type == _TEXT and isinstance(value, str)))
        if not valid:
            raise IRValidationError(f"Literal payload does not match type {result.type!r}.")
        if ins.effects:
            raise IRValidationError("const cannot have effects.")
        return
    if ins.opcode == "copy":
        if result is None or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != result.type:
            raise IRValidationError("A copy instruction needs one same-typed SSA operand.")
        if ins.effects:
            raise IRValidationError("copy cannot have effects.")
        return
    if ins.opcode in _BINARY_NUM:
        if result is None or len(args) != 2 or any(not isinstance(arg, Value) for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two SSA operands and a result.")
        if result.type == _MONEY:
            valid_money = (
                (ins.opcode in {"add", "sub"} and args[0].type == args[1].type == _MONEY)
                or (ins.opcode == "mul" and (
                    (args[0].type == _MONEY and args[1].type in {_NUM, _PERCENT})
                    or (args[1].type == _MONEY and args[0].type in {_NUM, _PERCENT})
                ))
                or (ins.opcode == "div" and args[0].type == _MONEY and args[1].type in {_NUM, _PERCENT})
            )
            if not valid_money:
                raise IRValidationError(f"Money {ins.opcode} has an unsupported operand shape.")
        elif result.type != _NUM or any(arg.type != _NUM for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two number operands and a number result.")
        expected = ("may_fail",) if ins.opcode in {"div", "mod"} else ()
        if ins.effects != expected:
            raise IRValidationError(f"{ins.opcode} has incorrect effects.")
        return
    if ins.opcode in {"neg", "abs"}:
        type_ = _MONEY if ins.opcode == "neg" and result is not None and result.type == _MONEY else _NUM
        if result is None or result.type != type_ or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != type_:
            raise IRValidationError(f"{ins.opcode} requires one number operand and result, or one USD money operand for negation.")
        if ins.effects:
            raise IRValidationError(f"{ins.opcode} cannot have effects.")
        return
    if ins.opcode in _COMPARE:
        if result is None or result.type != _BOOL or len(args) != 2 or any(not isinstance(arg, Value) for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two values and a yes-or-no result.")
        if args[0].type != args[1].type:
            raise IRValidationError(f"{ins.opcode} requires operands of the same type.")
        if args[0].type == _BOOL:
            if ins.opcode not in {"eq", "ne"}:
                raise IRValidationError(f"{ins.opcode} cannot order yes-or-no values.")
        elif args[0].type not in {_NUM, _MONEY, _PERCENT}:
            raise IRValidationError(f"{ins.opcode} currently compares two numbers, percents, or USD money values.")
        if ins.effects:
            raise IRValidationError(f"{ins.opcode} cannot have effects.")
        return
    if ins.opcode == "not":
        if result is None or result.type != _BOOL or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != _BOOL:
            raise IRValidationError("not requires one yes-or-no operand and result.")
        if ins.effects:
            raise IRValidationError("not cannot have effects.")
        return
    if ins.opcode == "phi":
        if result is None or args:
            raise IRValidationError("A phi instruction needs a result and uses incoming values only.")
        if ins.effects:
            raise IRValidationError("phi cannot have effects.")
        return
    if ins.opcode == "output":
        if result is not None or len(args) != 1 or not isinstance(args[0], Value) or args[0].type not in {_NUM, _MONEY, _BOOL, _TEXT} or ins.effects != ("io",):
            raise IRValidationError("output requires one scalar value and the io effect.")
        return
    raise IRValidationError(f"Unknown instruction {ins.opcode!r} in function {function_name!r}.")


def _dominators(blocks, predecessors, entry):
    all_ids = set(blocks)
    reachable = set()
    stack = [entry]
    while stack:
        current = stack.pop()
        if current in reachable:
            continue
        reachable.add(current)
        term = blocks[current].terminator
        if term.opcode == "jump":
            stack.append(_block_operand(term.operands, 0, current))
        elif term.opcode == "branch":
            stack.extend((_block_operand(term.operands, 1, current), _block_operand(term.operands, 2, current)))
    dom = {node: ({node} if node == entry else set(reachable)) for node in reachable}
    changed = True
    while changed:
        changed = False
        for node in reachable - {entry}:
            preds = predecessors[node] & reachable
            new = {node} | (set.intersection(*(dom[pred] for pred in preds)) if preds else set())
            if new != dom[node]:
                dom[node] = new
                changed = True
    return dom


def _bounded_integer_result(left, right, opcode, values, constant_values):
    from ..prover import SConst, SVar

    def constant(sym):
        if isinstance(sym, SConst) and sym.type_ == _NUM:
            return sym.value
        if isinstance(sym, SVar) and sym.slot in values:
            return constant_values.get(values[sym.slot].id)
        return None

    left_value, right_value = constant(left), constant(right)
    if left_value is None or right_value is None:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, Fraction)) or Fraction(value).denominator != 1
           for value in (left_value, right_value)):
        return None
    low, high = -(1 << 63), (1 << 63) - 1
    left_value, right_value = int(left_value), int(right_value)
    if not low <= left_value <= high or not low <= right_value <= high:
        return None
    result = left_value + right_value if opcode == "add" else left_value - right_value
    return result if low <= result <= high else None


def _assigned_slots(steps):
    from ..prover import SAssign, SIf, SLoop, SSeq

    slots = set()
    for step in steps:
        if isinstance(step, SAssign) and step.target_kind == "var":
            slots.add(step.target)
        elif isinstance(step, SSeq):
            slots.update(_assigned_slots(step.steps))
        elif isinstance(step, SIf):
            for _, body in step.branches:
                slots.update(_assigned_slots(body))
            slots.update(_assigned_slots(step.else_steps))
        elif isinstance(step, SLoop):
            slots.update(_assigned_slots(step.body))
    return slots


def _verify_dominating_use(value, use_block, definitions, dominators, use_index):
    _, def_block, def_index = definitions[value.id]
    if def_block is None:
        return
    if def_block == use_block:
        if def_index >= use_index:
            raise IRValidationError(f"SSA value {value.id!r} does not dominate its use.")
    elif use_block in dominators and def_block not in dominators[use_block]:
        raise IRValidationError(f"SSA value {value.id!r} does not dominate its use.")
