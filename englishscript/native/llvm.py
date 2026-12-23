from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from fractions import Fraction

from .ir import Function, Instruction, Literal, Module, Value, _I64_MAX, _I64_MIN, analyze_i64_values, is_thing_type, thing_kind_name, verify_module


class LLVMEmissionError(ValueError):
    pass


_IDENTIFIER = re.compile(r"[^A-Za-z0-9_.$]")


def _identifier(value: str) -> str:
    value = _IDENTIFIER.sub("_", value)
    if not value or value[0].isdigit():
        value = "_" + value
    return value


def _kind_llvm_type(kind_name: str) -> str:
    return f"%es.kind.{_identifier(kind_name)}"


def _llvm_type(type_name: str, is_i64: bool = False) -> str:
    if is_i64:
        return "i64"
    if is_thing_type(type_name):
        return "ptr"
    if type_name in {"number", "percent", "money"}:
        return "ptr"
    if type_name == "yes or no":
        return "i1"
    if type_name == "text":
        return "ptr"
    if type_name == "nothing":
        return "void"
    raise LLVMEmissionError(f"LLVM backend does not support the {type_name!r} type")


def _string_literal(value: str | bytes) -> str:
    encoded = value.encode("utf-8") if isinstance(value, str) else value
    return 'c"' + "".join(chr(byte) if 32 <= byte < 127 and byte not in (34, 92) else f"\\{byte:02X}" for byte in encoded) + '"'


class _MetadataContext:
    def __init__(self):
        self.nodes: list[str] = []
        self.by_payload: dict[str, int] = {}
        self.node_kinds: list[str] = []
        self.has_assume = False

    def proof(self, fact: dict, *, uses_assume: bool = True) -> str:
        if uses_assume:
            self.has_assume = True
        payload = json.dumps(fact, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        node = '!{!"' + _string_literal(payload)[2:-1] + '"}'
        return f"!es.proof !{self._intern('proof:' + payload, node, 'proof')}"

    def range(self, key: str, body: str) -> str:
        return f"!range !{self._intern('range:' + key, '!{' + body + '}', 'range')}"

    def invariant_load(self) -> str:
        return f"!invariant.load !{self._intern('invariant.load', '!{}', 'invariant')}"

    def _intern(self, key: str, node: str, kind: str) -> int:
        if key not in self.by_payload:
            self.by_payload[key] = len(self.nodes)
            self.nodes.append(node)
            self.node_kinds.append(kind)
        return self.by_payload[key]

    def ordered_nodes(self) -> tuple[list[str], dict[int, int]]:
        order = sorted(range(len(self.nodes)), key=lambda index: (self.node_kinds[index] != "proof", index))
        indices = {old: new for new, old in enumerate(order)}
        return [self.nodes[index] for index in order], indices


def _function_ret_is_i64(function: Function, i64_values: set[str]) -> bool:
    if function.return_type != "number":
        return False
    returns = [
        block.terminator.operands[0]
        for block in function.blocks
        if block.terminator.opcode == "return" and block.terminator.operands
    ]
    return bool(returns) and all(isinstance(op, Value) and op.id in i64_values for op in returns)


def _compute_module_signatures(module: Module, *, trap_on_error: bool = True) -> dict[str, dict]:
    kind_layouts = {k.name: k for k in getattr(module, "kinds", ())}
    callee_i64_returns: set[str] = set()
    callee_i64_params: dict[str, set[int]] = {}
    blocked_params: dict[str, set[str]] = {}
    analyses: dict[str, tuple[set[str], dict, dict]] = {}
    changed = True
    while changed:
        changed = False
        for function in module.functions:
            analysis = analyze_i64_values(
                function,
                callee_i64_returns=callee_i64_returns,
                kind_layouts=kind_layouts,
                callee_i64_params=callee_i64_params,
                blocked_i64_params=blocked_params.get(function.id, ()),
            )
            analyses[function.id] = analysis
            p_idxs = {idx for idx, p in enumerate(function.params) if p.id in analysis[0]}
            if callee_i64_params.get(function.id) != p_idxs:
                callee_i64_params[function.id] = p_idxs
                changed = True
            if _function_ret_is_i64(function, analysis[0]) and function.id not in callee_i64_returns:
                callee_i64_returns.add(function.id)
                changed = True
        for function in module.functions:
            caller_i64 = analyses[function.id][0]
            for blk in function.blocks:
                for ins in blk.instructions:
                    if ins.opcode == "call" and ins.operands and isinstance(ins.operands[0], Literal):
                        cid = ins.operands[0].value
                        callee_fn = next((f for f in module.functions if f.id == cid), None)
                        if callee_fn is None:
                            continue
                        for idx, (arg_op, param) in enumerate(zip(ins.operands[1:], callee_fn.params)):
                            if idx in callee_i64_params.get(cid, ()) and isinstance(arg_op, Value) and arg_op.id not in caller_i64:
                                bucket = blocked_params.setdefault(cid, set())
                                if param.id not in bucket:
                                    bucket.add(param.id)
                                    changed = True

    can_fail_map: dict[str, bool] = {}
    for function in module.functions:
        i64_values, _verified, _nz = analyses[function.id]
        has_boxed = any(
            (v.type in {"number", "percent", "money"} and v.id not in i64_values)
            for v in (
                *function.params,
                *(ins.result for blk in function.blocks for ins in blk.instructions if ins.result is not None),
            )
        )
        has_fail_ins = any(
            ins.opcode in {"output", "div", "mod"} or "may_fail" in ins.effects
            for blk in function.blocks
            for ins in blk.instructions
        )
        has_boxed_ret = function.return_type == "number" and not _function_ret_is_i64(function, i64_values)
        can_fail_map[function.id] = has_boxed or has_fail_ins or has_boxed_ret
    changed = True
    while changed:
        changed = False
        for function in module.functions:
            if can_fail_map[function.id]:
                continue
            for blk in function.blocks:
                for ins in blk.instructions:
                    if ins.opcode == "call" and ins.operands and isinstance(ins.operands[0], Literal):
                        cid = ins.operands[0].value
                        if can_fail_map.get(cid, False):
                            can_fail_map[function.id] = True
                            changed = True

    can_problem_map: dict[str, bool] = {}
    for function in module.functions:
        can_problem_map[function.id] = any(
            ins.opcode == "fail" or (ins.opcode in {"div", "mod"} and "may_fail" in ins.effects)
            for blk in function.blocks
            for ins in blk.instructions
        )
    changed = True
    while changed:
        changed = False
        for function in module.functions:
            if can_problem_map[function.id]:
                continue
            for blk in function.blocks:
                for ins in blk.instructions:
                    if ins.opcode == "call" and ins.operands and isinstance(ins.operands[0], Literal):
                        cid = ins.operands[0].value
                        if can_problem_map.get(cid, False):
                            can_problem_map[function.id] = True
                            changed = True

    signatures: dict[str, dict] = {}
    for function in module.functions:
        i64_values, verified, nonzero_divs = analyses[function.id]
        ret_is_i64 = _function_ret_is_i64(function, i64_values)
        ret_llvm = _llvm_type(function.return_type, is_i64=ret_is_i64)
        param_specs = []
        for param in function.params:
            p_i64 = param.id in i64_values
            kind = "i64" if p_i64 else ("bool" if param.type == "yes or no" else ("rat_ptr" if param.type in {"number", "percent"} else param.type))
            param_specs.append((param.id, param.type, p_i64, _llvm_type(param.type, is_i64=p_i64), kind))
        ret_kind = "i64" if ret_is_i64 else ("bool" if function.return_type == "yes or no" else ("rat_ptr" if function.return_type in {"number", "percent"} else ("void" if function.return_type == "nothing" else function.return_type)))
        has_err_out = (not trap_on_error) and can_fail_map[function.id] and ret_llvm != "ptr"
        signatures[function.id] = {
            "symbol": f"es_{_identifier(function.id)}",
            "i64_values": i64_values,
            "verified": verified,
            "nonzero_divs": nonzero_divs,
            "ret_is_i64": ret_is_i64,
            "ret_llvm": ret_llvm,
            "ret_kind": ret_kind,
            "params": tuple(param_specs),
            "can_fail": can_fail_map[function.id],
            "can_problem": can_problem_map[function.id],
            "has_err_out": has_err_out,
        }
    return signatures


def describe_llvm_signatures(module: Module, *, trap_on_error: bool = True) -> dict[str, dict]:
    return _compute_module_signatures(module, trap_on_error=trap_on_error)


class _FunctionEmitter:
    def __init__(self, function: Function, metadata: _MetadataContext, signatures: dict[str, dict], *, trap_on_error: bool = True, emitted_attrs: dict[str, tuple[str, ...]] | None = None, kind_layouts: dict | None = None, problem_lines: tuple = (), problem_teachings: dict[str, str] | None = None):
        self.function = function
        self.metadata = metadata
        self.signatures = signatures
        self.sig = signatures[function.id]
        self.trap_on_error = trap_on_error
        self.emitted_attrs = emitted_attrs if emitted_attrs is not None else {}
        self.kind_layouts = dict(kind_layouts or {})
        self.problem_lines = problem_lines
        self.problem_teachings = dict(problem_teachings or {})
        self.lines: list[str] = []
        self.i64_values = self.sig["i64_values"]
        self.verified_intervals = self.sig["verified"]
        self.nonzero_divs = self.sig["nonzero_divs"]
        self.ret_is_i64 = self.sig["ret_is_i64"]
        self.has_err_out = self.sig["has_err_out"]
        self.has_fail_block = False
        self.called_functions: set[str] = set()
        self.allocated_things: list[tuple[str, str]] = []
        self.needs_fail_msg = False
        self.needs_fail_val_i64 = False
        self.needs_fail_val_rat = False
        self.needs_problem_fail = False
        self.needs_problem_val_i64 = False
        self.needs_problem_val_rat = False
        self.needs_problem_field = False
        self.needs_trace = False
        self.needs_is_whole = False
        definitions = [*function.params, *(instruction.result for block in function.blocks for instruction in block.instructions if instruction.result is not None)]
        self.ssa_names = {value.id: f"%es.v.{index}" for index, value in enumerate(definitions)}
        self.values = dict(self.ssa_names)
        self.value_types = {value.id: value.type for value in definitions}
        self.block_ids = {block.id: f"es.bb.{index}" for index, block in enumerate(function.blocks)}
        self.block_end_ids: dict[str, str] = {}
        self.phi_patches: dict[str, str] = {}
        self.current_label = ""
        self.needs_rat = False
        self.needs_money = False
        self.needs_output = False
        self.needs_trap = False
        self.function_has_output = any(instruction.opcode == "output" for block in function.blocks for instruction in block.instructions)
        self.strings: dict[str, bytes] = {}
        self.allocas: list[str] = []
        self.owner_slots: dict[str, str] = {}
        self.retain_slots: dict[str, str] = {}
        self.owner_apis: dict[str, tuple[str, str]] = {}
        self.temporary_value_slots: list[str] = []
        self.temporary_value_slots_by_pointer: dict[str, tuple[str, str]] = {}
        self.temporary_value_destroy: dict[str, str] = {}
        self.initialized_pointer_slots: set[str] = set()
        self.pending_phi_results: list[tuple[Instruction, str]] = []
        self.phi_box_requests: dict[str, list[Value]] = {}
        self.phi_boxed_values: dict[tuple[str, str], str] = {}
        self.phi_boxed_patches: dict[str, tuple[str, str]] = {}
        self.temp = 0
        self.labels: set[str] = set(self.block_ids.values())
        self.producers = {
            instruction.result.id: instruction
            for block in function.blocks
            for instruction in block.instructions
            if instruction.result is not None
        }
        self.const_ints: dict[str, int] = {}
        for ins in self.producers.values():
            if ins.opcode == "const" and ins.result.type == "number" and len(ins.operands) == 1 and isinstance(ins.operands[0], Literal):
                raw = ins.operands[0].value
                if not isinstance(raw, bool) and isinstance(raw, (int, Fraction)):
                    frac = Fraction(raw)
                    if frac.denominator == 1 and _I64_MIN <= frac.numerator <= _I64_MAX:
                        self.const_ints[ins.result.id] = frac.numerator
        for block in function.blocks:
            for ins in block.instructions:
                if ins.opcode == "phi" and ins.result is not None and ins.result.id not in self.i64_values and ins.result.type in {"number", "percent"}:
                    for pred, inc in ins.incoming:
                        if inc.id in self.i64_values:
                            bucket = self.phi_box_requests.setdefault(pred, [])
                            if all(existing.id != inc.id for existing in bucket):
                                bucket.append(inc)
        for value in definitions:
            if value.type in {"number", "percent"} and value.id not in self.i64_values:
                self.owner_slots[value.id] = self._alloca("ptr", "rat.owner")
                self.retain_slots[value.id] = self._alloca("ptr", "rat.retain")
                self.owner_apis[value.id] = ("es_rat_retain", "es_rat_destroy")
            elif value.type == "money":
                self.owner_slots[value.id] = self._alloca("ptr", "money.owner")
                self.retain_slots[value.id] = self._alloca("ptr", "money.retain")
                self.owner_apis[value.id] = ("es_money_retain", "es_money_destroy")
                self.needs_money = True
        self.needs_rat = any(value.type in {"number", "percent"} and value.id not in self.i64_values for value in definitions) or bool(self.phi_box_requests)

    def _temporary(self, prefix: str = "tmp") -> str:
        self.temp += 1
        return f"%es.gen.{prefix}.{self.temp}"

    def _label(self, prefix: str) -> str:
        self.temp += 1
        label = f"es.gen.{_identifier(prefix)}.{self.temp}"
        while label in self.labels:
            self.temp += 1
            label = f"{_identifier(prefix)}.{self.temp}"
        self.labels.add(label)
        return label

    def _emit(self, line: str) -> None:
        self.lines.append(f"  {line}")

    def _alloca(self, type_name: str, prefix: str) -> str:
        name = self._temporary(prefix)
        self.allocas.append(f"  {name} = alloca {type_name}")
        return name

    def _interval_bounds(self, value_id: str) -> tuple[int, int] | None:
        if value_id in self.verified_intervals:
            _, iv = self.verified_intervals[value_id]
            if iv.whole and iv.lo is not None and iv.hi is not None and iv.lo_inclusive and iv.hi_inclusive:
                return iv.lo.numerator, iv.hi.numerator
        if value_id in self.const_ints:
            v = self.const_ints[value_id]
            return v, v
        return None

    def _i64_arith_flags(self, opcode: str, left_id: str, right_id: str, res_id: str) -> str:
        l_bounds = self._interval_bounds(left_id)
        r_bounds = self._interval_bounds(right_id)
        res_bounds = self._interval_bounds(res_id)
        if l_bounds is None or r_bounds is None or res_bounds is None:
            return "nsw"
        l_lo, _l_hi = l_bounds
        r_lo, r_hi = r_bounds
        res_lo, _res_hi = res_bounds
        if opcode in {"add", "mul"} and l_lo >= 0 and r_lo >= 0 and res_lo >= 0:
            return "nsw nuw"
        if opcode == "sub" and l_lo >= 0 and r_lo >= 0 and l_lo >= r_hi and res_lo >= 0:
            return "nsw nuw"
        return "nsw"

    def _emit_i64_range_assume(self, llvm_val: str, fact: dict, bounds: tuple[int, int]) -> None:
        lo, hi = bounds
        checks = []
        if lo > _I64_MIN:
            ge = self._temporary("range.ge")
            self._emit(f"{ge} = icmp sge i64 {llvm_val}, {lo}")
            checks.append(ge)
        if hi < _I64_MAX:
            le = self._temporary("range.le")
            self._emit(f"{le} = icmp sle i64 {llvm_val}, {hi}")
            checks.append(le)
        if not checks:
            return
        if len(checks) == 2:
            cond = self._temporary("range.in")
            self._emit(f"{cond} = and i1 {checks[0]}, {checks[1]}")
        else:
            cond = checks[0]
        md = self.metadata.proof(fact, uses_assume=True)
        self._emit(f"call void @llvm.assume(i1 noundef {cond}), {md}")

    def _branch_on_ok(self, status: str, ok_prefix: str, fail_prefix: str) -> None:
        ok_label = self._label(ok_prefix)
        if self.trap_on_error:
            fail_label = self._label(fail_prefix)
            self._emit(f"br i1 {status}, label %{ok_label}, label %{fail_label}")
            self.lines.append(f"{fail_label}:")
            self.needs_trap = True
            self._emit("call void @llvm.trap()")
            self._emit("unreachable")
        else:
            self.has_fail_block = True
            self._emit(f"br i1 {status}, label %{ok_label}, label %es.fail")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label

    def _box_i64_to_rat(self, i64_val: str, denominator: str = "1") -> str:
        self.needs_rat = True
        slot = self._alloca("ptr", "rat.box.slot")
        self.temporary_value_slots.append(slot)
        self.temporary_value_destroy[slot] = "es_rat_destroy"
        old_ptr = self._temporary("rat.box.old")
        success = self._temporary("rat.box.ok")
        self._emit(f"{old_ptr} = load ptr, ptr {slot}")
        self._emit(f"call void @es_rat_destroy(ptr {old_ptr})")
        self._emit(f"store ptr null, ptr {slot}")
        self._emit(f"{success} = call i1 @es_rat_create(i64 {i64_val}, i64 {denominator}, ptr {slot})")
        self._branch_on_ok(success, "rat.box.ok", "rat.box.fail")
        result = self._temporary("rat.boxed")
        self._emit(f"{result} = load ptr, ptr {slot}")
        self.temporary_value_slots_by_pointer[result] = (slot, "es_rat_destroy")
        return result

    def _as_rat_ptr(self, operand: Value | Literal) -> tuple[str, str, bool]:
        val, val_type = self._value(operand)
        if isinstance(operand, Value) and operand.id in self.i64_values:
            boxed = self._box_i64_to_rat(val)
            return boxed, val_type, True
        return val, val_type, False

    def _value(self, value: Value | Literal) -> tuple[str, str]:
        if isinstance(value, Value):
            try:
                return self.values[value.id], value.type
            except KeyError as error:
                raise LLVMEmissionError(f"value {value.id!r} is used before it is defined") from error
        if value.type == "yes or no":
            if not isinstance(value.value, bool):
                raise LLVMEmissionError("yes-or-no literal must contain a bool")
            return ("true" if bool(value.value) else "false"), value.type
        if value.type == "text":
            if not isinstance(value.value, str):
                raise LLVMEmissionError("text literal must contain a string")
            data = value.value.encode("utf-8") + b"\0"
            name = "@.es.str." + hashlib.sha256(data).hexdigest()[:16]
            self.strings[name] = data
            return f"getelementptr inbounds ([{len(data)} x i8], ptr {name}, i64 0, i64 0)", value.type
        if value.type in {"number", "percent", "money"}:
            if isinstance(value.value, bool) or not isinstance(value.value, (int, Fraction)):
                raise LLVMEmissionError(f"{value.type} literal must contain an integer or Fraction")
            number = value.value if isinstance(value.value, Fraction) else Fraction(value.value)
            if not -(1 << 63) <= number.numerator < (1 << 63) or not 0 < number.denominator < (1 << 63):
                raise LLVMEmissionError(f"{value.type} literal cannot be represented by the native runtime constructor")
            if value.type == "money":
                self.needs_money = True
                constructor = "es_money_create_ratio"
                destroy_symbol = "es_money_destroy"
            else:
                self.needs_rat = True
                constructor = "es_rat_create"
                destroy_symbol = "es_rat_destroy"
            slot = self._alloca("ptr", "rat.slot")
            self.temporary_value_slots.append(slot)
            self.temporary_value_destroy[slot] = destroy_symbol
            success = self._temporary("rat.ok")
            self._emit(f"{success} = call i1 @{constructor}(i64 {number.numerator}, i64 {number.denominator}, ptr {slot})")
            self._branch_on_ok(success, "rat.literal.ok", "rat.literal.fail")
            result = self._temporary("rat")
            self._emit(f"{result} = load ptr, ptr {slot}")
            self.temporary_value_slots_by_pointer[result] = (slot, destroy_symbol)
            return result, value.type
        raise LLVMEmissionError(f"LLVM backend does not support literal type {value.type!r}")

    def _define(self, instruction: Instruction, llvm_value: str) -> None:
        if instruction.result is None:
            raise LLVMEmissionError(f"{instruction.opcode!r} instruction has no result")
        name = self.ssa_names[instruction.result.id]
        is_i64 = instruction.result.id in self.i64_values
        if not is_i64 and instruction.result.type in {"number", "percent", "money"}:
            owner_slot = self.owner_slots[instruction.result.id]
            retain_slot = self.retain_slots[instruction.result.id]
            retain_symbol, destroy_symbol = self.owner_apis[instruction.result.id]
            old = self._temporary("rat.old")
            status = self._temporary("rat.retain.ok")
            retained = self._temporary("rat.retained")
            self._emit(f"{old} = load ptr, ptr {owner_slot}")
            self._emit(f"{status} = call i1 @{retain_symbol}(ptr {llvm_value}, ptr {retain_slot})")
            self._check_rat(status, "rat.retain")
            self._emit(f"{retained} = load ptr, ptr {retain_slot}")
            self._emit(f"call void @{destroy_symbol}(ptr {old})")
            self._emit(f"store ptr {retained}, ptr {owner_slot}")
            self._emit(f"store ptr null, ptr {retain_slot}")
            temporary_owner = self.temporary_value_slots_by_pointer.pop(llvm_value, None)
            if temporary_owner is not None:
                temporary_slot, temporary_destroy = temporary_owner
                self._emit(f"call void @{temporary_destroy}(ptr {llvm_value})")
                self._emit(f"store ptr null, ptr {temporary_slot}")
        if llvm_value != name:
            type_name = _llvm_type(instruction.result.type, is_i64=is_i64)
            self._emit(f"{name} = select i1 true, {type_name} {llvm_value}, {type_name} {llvm_value}")
        self.values[instruction.result.id] = name

    def _initialize_rationals(self) -> None:
        for slot in (*self.owner_slots.values(), *self.retain_slots.values(), *self.temporary_value_slots):
            self._emit(f"store ptr null, ptr {slot}")
            self.initialized_pointer_slots.add(slot)
        for value in self.function.params:
            if value.type in {"number", "percent", "money"} and value.id not in self.i64_values:
                status = self._temporary("param.retain.ok")
                retain_symbol, _ = self.owner_apis[value.id]
                self._emit(f"{status} = call i1 @{retain_symbol}(ptr {self.values[value.id]}, ptr {self.owner_slots[value.id]})")
                self._check_rat(status, "param.retain")

    def _release_rationals(self, returned_id: str | None = None) -> None:
        for slot in self.temporary_value_slots:
            value = self._temporary("rat.cleanup")
            self._emit(f"{value} = load ptr, ptr {slot}")
            self._emit(f"call void @{self.temporary_value_destroy[slot]}(ptr {value})")
            self._emit(f"store ptr null, ptr {slot}")
        for value_id, slot in self.owner_slots.items():
            if value_id != returned_id:
                value = self._temporary("rat.cleanup")
                self._emit(f"{value} = load ptr, ptr {slot}")
                _, destroy_symbol = self.owner_apis[value_id]
                self._emit(f"call void @{destroy_symbol}(ptr {value})")
                self._emit(f"store ptr null, ptr {slot}")
        for thing_ptr, kname in self.allocated_things:
            layout = self.kind_layouts.get(kname)
            if layout is None:
                continue
            kty = _kind_llvm_type(kname)
            for fidx, (_fname, ftype, _is_perm, f_is_i64) in enumerate(layout.fields):
                if not f_is_i64 and ftype in {"number", "percent", "money"}:
                    gep = self._temporary("thing.clean.gep")
                    val = self._temporary("thing.clean.val")
                    destroy_sym = "es_money_destroy" if ftype == "money" else "es_rat_destroy"
                    self._emit(f"{gep} = getelementptr inbounds {kty}, ptr {thing_ptr}, i32 0, i32 {fidx}")
                    self._emit(f"{val} = load ptr, ptr {gep}")
                    self._emit(f"call void @{destroy_sym}(ptr {val})")
                    self._emit(f"store ptr null, ptr {gep}")

    def _finish_phis(self) -> None:
        for instruction, value in self.pending_phi_results:
            self._define(instruction, value)
            if instruction.result is not None and instruction.result.id in self.i64_values and instruction.result.id in self.verified_intervals:
                fact, _iv = self.verified_intervals[instruction.result.id]
                bounds = self._interval_bounds(instruction.result.id)
                if bounds is not None:
                    self._emit_i64_range_assume(value, fact, bounds)
        self.pending_phi_results.clear()

    def _string_pointer(self, value: str) -> str:
        pointer, _ = self._value(Literal("text", value))
        return pointer

    def _check_output(self, status: str, prefix: str) -> None:
        failed = self._temporary("output.failed")
        ok_label = self._label(f"{prefix}.ok")
        fail_label = self._label(f"{prefix}.failed")
        self._emit(f"{failed} = icmp slt i32 {status}, 0")
        self._emit(f"br i1 {failed}, label %{fail_label}, label %{ok_label}")
        self.lines.append(f"{fail_label}:")
        self._emit("call void @exit(i32 1)")
        self._emit("unreachable")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label

    def _check_rat(self, status: str, prefix: str) -> None:
        self._branch_on_ok(status, f"{prefix}.ok", f"{prefix}.failed")

    def _release_temporary_rational(self, value: str) -> None:
        owner = self.temporary_value_slots_by_pointer.pop(value, None)
        if owner is not None:
            slot, destroy_symbol = owner
            self._emit(f"call void @{destroy_symbol}(ptr {value})")
            self._emit(f"store ptr null, ptr {slot}")

    def _verified_fact(self, fact: object, span) -> dict | None:
        if not isinstance(fact, dict):
            return None
        required = {"source", "scope", "step_index", "line", "status", "assumptions", "subjects", "value_ids", "value_fingerprints", "predicate"}
        if set(fact) != required:
            return None
        if fact.get("status") != "holds" or fact.get("scope") != "main" or fact.get("assumptions"):
            return None
        if (fact.get("source") != span.source or not isinstance(fact.get("step_index"), int)
                or fact["step_index"] < 0 or not isinstance(fact.get("line"), int)
                or fact["line"] < 1 or fact["line"] >= span.line):
            return None
        predicate = fact.get("predicate")
        if not isinstance(predicate, dict) or set(predicate) != {"cmp", "left", "right"}:
            return None
        if predicate.get("cmp") not in {"eq", "ne", "lt", "le", "gt", "ge"}:
            return None

        def valid_term(term):
            if not isinstance(term, dict) or len(term) != 1:
                return False
            if "var" in term:
                variable = term["var"]
                return isinstance(variable, dict) and isinstance(variable.get("slot"), str) and variable.get("type") in {"number", "yes or no", "text"}
            if "const" in term:
                constant = term["const"]
                if not isinstance(constant, dict) or constant.get("type") != "number":
                    return False
                numerator = constant.get("numerator")
                denominator = constant.get("denominator")
                return isinstance(numerator, int) and not isinstance(numerator, bool) and isinstance(denominator, int) and denominator > 0
            return False

        if not valid_term(predicate.get("left")) or not valid_term(predicate.get("right")):
            return None
        subjects = fact.get("subjects")
        value_ids = fact.get("value_ids")
        value_fingerprints = fact.get("value_fingerprints")
        if (not isinstance(subjects, (tuple, list)) or any(not isinstance(subject, str) for subject in subjects)
                or not isinstance(value_ids, dict) or not isinstance(value_fingerprints, dict)):
            return None
        slots = set()
        for term in (predicate["left"], predicate["right"]):
            variable = term.get("var")
            if variable is not None:
                slots.add(variable["slot"])
        if (slots != set(subjects) or set(value_ids) != slots
                or any(not isinstance(value_id, str) for value_id in value_ids.values())
                or set(value_fingerprints) != slots
                or any(not isinstance(fingerprint, str) or re.fullmatch(r"[0-9a-f]{64}", fingerprint) is None for fingerprint in value_fingerprints.values())):
            return None
        return {
            "source": fact["source"],
            "line": fact["line"],
            "step_index": fact.get("step_index"),
            "subjects": list(subjects),
            "value_ids": dict(value_ids),
            "value_fingerprints": dict(value_fingerprints),
            "predicate": predicate,
        }

    def _value_fingerprint(self, value: Value) -> str | None:
        active = set()

        def encode(current: Value):
            if current.id in active:
                return None
            producer = self.producers.get(current.id)
            if producer is None or producer.result is None or producer.result.type != current.type:
                return None
            active.add(current.id)
            operands = []
            for operand in producer.operands:
                if isinstance(operand, Value):
                    encoded = encode(operand)
                    if encoded is None:
                        active.remove(current.id)
                        return None
                    operands.append({"value": encoded})
                else:
                    operands.append(operand.to_dict())
            active.remove(current.id)
            return {"type": current.type, "opcode": producer.opcode, "effects": list(producer.effects), "operands": operands}

        tree = encode(value)
        if tree is None:
            return None
        payload = json.dumps(tree, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def _fact_term_matches(self, term: dict, operand: Value, fact: dict) -> bool:
        if "var" in term:
            variable = term["var"]
            return (
                variable["type"] == operand.type
                and fact["value_ids"].get(variable["slot"]) == operand.id
                and fact["value_fingerprints"].get(variable["slot"]) == self._value_fingerprint(operand)
            )
        constant = term.get("const")
        if not isinstance(constant, dict):
            return False
        producer = self.producers.get(operand.id)
        if producer is None or producer.opcode != "const" or len(producer.operands) != 1:
            return False
        literal = producer.operands[0]
        if not isinstance(literal, Literal) or literal.type != constant.get("type"):
            return False
        if literal.type == "number":
            number = literal.value if isinstance(literal.value, Fraction) else Fraction(literal.value)
            return number.numerator == constant.get("numerator") and number.denominator == constant.get("denominator")
        return False

    def _branch_facts(self, instruction: Instruction, condition: Value) -> list[dict]:
        producer = self.producers.get(condition.id)
        if producer is None or producer.opcode not in {"eq", "ne", "lt", "le", "gt", "ge"}:
            return []
        facts = getattr(instruction, "proof_facts", ())
        result = []
        for fact in facts:
            verified = self._verified_fact(fact, instruction.span)
            if (verified is not None and verified["predicate"]["cmp"] == producer.opcode
                    and len(producer.operands) == 2
                    and all(isinstance(operand, Value) for operand in producer.operands)
                    and self._fact_term_matches(verified["predicate"]["left"], producer.operands[0], verified)
                    and self._fact_term_matches(verified["predicate"]["right"], producer.operands[1], verified)):
                result.append(verified)
        return result

    def _inline_places_str(self, problem: dict | None) -> str:
        if not problem:
            return ""
        lid = problem.get("line", -1)
        places = []
        for tid in problem.get("inline_trace", ()):
            if 0 <= tid < len(self.problem_lines) and tid != lid and self.problem_lines[tid].place:
                places.append(self.problem_lines[tid].place)
        return "\n".join(places)

    def _emit_problem_fail_call(self, problem: dict | None, fallback_msg: str) -> None:
        if problem:
            self.needs_problem_fail = True
            lid = problem.get("line", -1)
            msg_ptr = self._string_pointer(problem.get("message") or fallback_msg)
            hint_ptr = self._string_pointer(problem.get("hint", ""))
            rule_ptr = self._string_pointer(self.problem_teachings.get(problem.get("teach", ""), ""))
            inline_ptr = self._string_pointer(self._inline_places_str(problem))
            self._emit(f"call void @es_problem_fail(i32 {lid}, ptr {msg_ptr}, ptr {hint_ptr}, ptr {rule_ptr}, ptr {inline_ptr})")
        else:
            self.needs_fail_msg = True
            msg_ptr = self._string_pointer(fallback_msg)
            self._emit(f"call void @es_fail_message(ptr {msg_ptr})")

    def _value_call(self, symbol: str, operands: tuple[str, ...], type_name: str, proof_meta: str | None = None, problem: dict | None = None) -> str:
        if type_name == "money":
            self.needs_money = True
            destroy_symbol = "es_money_destroy"
        else:
            self.needs_rat = True
            destroy_symbol = "es_rat_destroy"
        slot = self._alloca("ptr", "value.slot")
        self.temporary_value_slots.append(slot)
        self.temporary_value_destroy[slot] = destroy_symbol
        success = self._temporary("rat.ok")
        suffix = f", {proof_meta}" if proof_meta else ""
        self._emit(f"{success} = call i1 @{symbol}(ptr {operands[0]}, ptr {operands[1]}, ptr {slot}){suffix}")
        if symbol in {"es_rat_divide", "es_money_divide_rational"} and self.trap_on_error:
            ok_label = self._label("div.ok")
            fail_label = self._label("div.fail")
            self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
            self.lines.append(f"{fail_label}:")
            self._emit_problem_fail_call(problem, "I can't divide by zero.")
            self._emit("unreachable")
            self.lines.append(f"{ok_label}:")
            self.current_label = ok_label
        else:
            self._branch_on_ok(success, "rat.call.ok", "rat.call.fail")
        result = self._temporary("rat")
        self._emit(f"{result} = load ptr, ptr {slot}")
        self.temporary_value_slots_by_pointer[result] = (slot, destroy_symbol)
        return result

    def _compare(self, opcode: str, left: str, right: str, type_name: str) -> str:
        if type_name == "money":
            self.needs_money = True
            compare_symbol = "es_money_compare"
        else:
            self.needs_rat = True
            compare_symbol = "es_rat_compare"
        slot = self._alloca("i64", "ordering.slot")
        success = self._temporary("compare.ok")
        ordering = self._temporary("ordering")
        self._emit(f"{success} = call i1 @{compare_symbol}(ptr {left}, ptr {right}, ptr {slot})")
        self._branch_on_ok(success, "compare.ok", "compare.fail")
        self._emit(f"{ordering} = load i64, ptr {slot}, {self.metadata.range('comparison-ordering', 'i64 -1, i64 2')}")
        predicate = {"eq": "eq", "ne": "ne", "lt": "slt", "le": "sle", "gt": "sgt", "ge": "sge"}[opcode]
        result = self._temporary("cmp")
        self._emit(f"{result} = icmp {predicate} i64 {ordering}, 0")
        return result

    def _format_output(self, value: str, formatter: str, prefix: str) -> None:
        if formatter == "es_money_format":
            self.needs_money = True
        else:
            self.needs_rat = True
        required_slot = self._alloca("i64", f"{prefix}.size.slot")
        required = self._temporary(f"{prefix}.size")
        success = self._temporary(f"{prefix}.ok")
        self._emit(f"store i64 0, ptr {required_slot}")
        self._emit(f"call i1 @{formatter}(ptr {value}, ptr null, i64 0, ptr {required_slot})")
        self._emit(f"{required} = load i64, ptr {required_slot}")
        has_size = self._temporary(f"{prefix}.has.size")
        self._emit(f"{has_size} = icmp sgt i64 {required}, 0")
        size_label = self._label(f"{prefix}.has.size")
        size_fail_label = self._label(f"{prefix}.size.fail")
        self._emit(f"br i1 {has_size}, label %{size_label}, label %{size_fail_label}")
        self.lines.append(f"{size_fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{size_label}:")
        self.current_label = size_label
        buffer = self._temporary(f"{prefix}.buffer")
        allocated = self._temporary(f"{prefix}.allocated")
        self._emit(f"{buffer} = call ptr @malloc(i64 {required})")
        self._emit(f"{allocated} = icmp ne ptr {buffer}, null")
        allocated_label = self._label(f"{prefix}.allocated")
        allocated_fail_label = self._label(f"{prefix}.allocation.fail")
        self._emit(f"br i1 {allocated}, label %{allocated_label}, label %{allocated_fail_label}")
        self.lines.append(f"{allocated_fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{allocated_label}:")
        self.current_label = allocated_label
        self._emit(f"{success} = call i1 @{formatter}(ptr {value}, ptr {buffer}, i64 {required}, ptr {required_slot})")
        ok_label = self._label(f"{prefix}.ok")
        fail_label = self._label(f"{prefix}.fail")
        self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
        self.lines.append(f"{fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label
        status = self._temporary("puts.status")
        self._emit(f"{status} = call i32 @puts(ptr {buffer})")
        self._check_output(status, f"{prefix}.write")
        self._emit(f"call void @free(ptr {buffer})")

    def _instruction(self, instruction: Instruction) -> None:
        if instruction.opcode != "phi" and self.pending_phi_results:
            self._finish_phis()
        opcode = instruction.opcode
        result = instruction.result
        if opcode == "is_whole":
            if result is None or len(instruction.operands) != 1:
                raise LLVMEmissionError("malformed 'is_whole' instruction")
            val_op = instruction.operands[0]
            if isinstance(val_op, Value) and val_op.id in self.i64_values:
                name = self.ssa_names[result.id]
                self._emit(f"{name} = xor i1 false, true")
                self._define(instruction, name)
                return
            self.needs_rat = True
            self.needs_is_whole = True
            val_ptr, _ = self._value(val_op)
            num_slot = self._alloca("i64", "whole.num")
            den_slot = self._alloca("i64", "whole.den")
            fl_slot = self._alloca("ptr", "whole.fl")
            ord_slot = self._alloca("i64", "whole.ord")
            is_small = self._temporary("whole.small")
            self._emit(f"{is_small} = call i1 @es_rat_small(ptr {val_ptr}, ptr {num_slot}, ptr {den_slot})")
            small_bb = self._label("whole.small")
            big_bb = self._label("whole.big")
            merge_bb = self._label("whole.done")
            self._emit(f"br i1 {is_small}, label %{small_bb}, label %{big_bb}")
            self.lines.append(f"{small_bb}:")
            self.current_label = small_bb
            den_v = self._temporary("whole.denv")
            small_res = self._temporary("whole.sres")
            self._emit(f"{den_v} = load i64, ptr {den_slot}")
            self._emit(f"{small_res} = icmp eq i64 {den_v}, 1")
            self._emit(f"br label %{merge_bb}")
            self.lines.append(f"{big_bb}:")
            self.current_label = big_bb
            self._emit(f"store ptr null, ptr {fl_slot}")
            fl_ok = self._temporary("whole.flok")
            self._emit(f"{fl_ok} = call i1 @es_rat_floor(ptr {val_ptr}, ptr {fl_slot})")
            self._branch_on_ok(fl_ok, "whole.fl.ok", "whole.fl.fail")
            fl_ptr = self._temporary("whole.flptr")
            self._emit(f"{fl_ptr} = load ptr, ptr {fl_slot}")
            cmp_ok = self._temporary("whole.cmpok")
            self._emit(f"{cmp_ok} = call i1 @es_rat_compare(ptr {val_ptr}, ptr {fl_ptr}, ptr {ord_slot})")
            self._emit(f"call void @es_rat_destroy(ptr {fl_ptr})")
            self._branch_on_ok(cmp_ok, "whole.cmp.ok", "whole.cmp.fail")
            ord_v = self._temporary("whole.ordv")
            big_res = self._temporary("whole.bres")
            self._emit(f"{ord_v} = load i64, ptr {ord_slot}")
            self._emit(f"{big_res} = icmp eq i64 {ord_v}, 0")
            big_end = self.current_label
            self._emit(f"br label %{merge_bb}")
            self.lines.append(f"{merge_bb}:")
            self.current_label = merge_bb
            name = self.ssa_names[result.id]
            self._emit(f"{name} = phi i1 [ {small_res}, %{small_bb} ], [ {big_res}, %{big_end} ]")
            self._define(instruction, name)
            return
        if opcode == "fail":
            if self.trap_on_error:
                prob = instruction.problem
                if len(instruction.operands) == 1:
                    self._emit_problem_fail_call(prob, instruction.operands[0].value)
                elif len(instruction.operands) == 2:
                    val_op, suffix_lit = instruction.operands
                    suffix_ptr = self._string_pointer(suffix_lit.value)
                    if prob:
                        lid = prob.get("line", -1)
                        prefix_ptr = self._string_pointer(prob.get("prefix", ""))
                        hint_ptr = self._string_pointer(prob.get("hint", ""))
                        rule_ptr = self._string_pointer(self.problem_teachings.get(prob.get("teach", ""), ""))
                        inline_ptr = self._string_pointer(self._inline_places_str(prob))
                        if isinstance(val_op, Value) and val_op.id in self.i64_values:
                            self.needs_problem_val_i64 = True
                            v_str, _ = self._value(val_op)
                            self._emit(
                                f"call void @es_problem_fail_val_i64(i32 {lid}, ptr {prefix_ptr}, i64 {v_str}, "
                                f"ptr {suffix_ptr}, ptr {hint_ptr}, ptr {rule_ptr}, ptr {inline_ptr})"
                            )
                        else:
                            self.needs_problem_val_rat = True
                            self.needs_rat = True
                            v_str, _ = self._value(val_op)
                            self._emit(
                                f"call void @es_problem_fail_val_rat(i32 {lid}, ptr {prefix_ptr}, ptr {v_str}, "
                                f"ptr {suffix_ptr}, ptr {hint_ptr}, ptr {rule_ptr}, ptr {inline_ptr})"
                            )
                    elif isinstance(val_op, Value) and val_op.id in self.i64_values:
                        self.needs_fail_val_i64 = True
                        v_str, _ = self._value(val_op)
                        self._emit(f"call void @es_fail_value_i64(i64 {v_str}, ptr {suffix_ptr})")
                    else:
                        self.needs_fail_val_rat = True
                        self.needs_rat = True
                        v_str, _ = self._value(val_op)
                        self._emit(f"call void @es_fail_value_rat(ptr {v_str}, ptr {suffix_ptr})")
                elif len(instruction.operands) == 4:
                    thing_op, msg_lit, old_op, new_op = instruction.operands
                    self.needs_problem_field = True
                    prob = prob or {}
                    lid = prob.get("line", -1)
                    kname = thing_kind_name(thing_op.type)
                    layout = self.kind_layouts[kname]
                    kty = _kind_llvm_type(kname)
                    thing_ptr, _ = self._value(thing_op)
                    name_gep = self._temporary("thing.name.gep")
                    name_ptr = self._temporary("thing.name")
                    self._emit(f"{name_gep} = getelementptr inbounds {kty}, ptr {thing_ptr}, i32 0, i32 {len(layout.fields)}")
                    self._emit(f"{name_ptr} = load ptr, ptr {name_gep}")
                    msg_ptr = self._string_pointer(msg_lit.value)
                    prop_ptr = self._string_pointer(prob.get("prop", ""))
                    rule_ptr = self._string_pointer(self.problem_teachings.get(prob.get("teach", ""), ""))
                    inline_ptr = self._string_pointer(self._inline_places_str(prob))
                    if old_op.id in self.i64_values and new_op.id in self.i64_values:
                        ov, _ = self._value(old_op)
                        nv, _ = self._value(new_op)
                        self._emit(
                            f"call void @es_problem_fail_field(i32 {lid}, ptr {msg_ptr}, ptr {name_ptr}, ptr {prop_ptr}, "
                            f"i32 0, i64 {ov}, ptr null, i64 {nv}, ptr null, ptr {rule_ptr}, ptr {inline_ptr})"
                        )
                    elif old_op.type in {"number", "percent"}:
                        self.needs_rat = True
                        optr, _, _ = self._as_rat_ptr(old_op)
                        nptr, _, _ = self._as_rat_ptr(new_op)
                        self._emit(
                            f"call void @es_problem_fail_field(i32 {lid}, ptr {msg_ptr}, ptr {name_ptr}, ptr {prop_ptr}, "
                            f"i32 1, i64 0, ptr {optr}, i64 0, ptr {nptr}, ptr {rule_ptr}, ptr {inline_ptr})"
                        )
                    elif old_op.type == "money":
                        self.needs_money = True
                        optr, _ = self._value(old_op)
                        nptr, _ = self._value(new_op)
                        self._emit(
                            f"call void @es_problem_fail_field(i32 {lid}, ptr {msg_ptr}, ptr {name_ptr}, ptr {prop_ptr}, "
                            f"i32 2, i64 0, ptr {optr}, i64 0, ptr {nptr}, ptr {rule_ptr}, ptr {inline_ptr})"
                        )
                    elif old_op.type == "yes or no":
                        ov, _ = self._value(old_op)
                        nv, _ = self._value(new_op)
                        oz = self._temporary("fail.obool")
                        nz = self._temporary("fail.nbool")
                        self._emit(f"{oz} = zext i1 {ov} to i64")
                        self._emit(f"{nz} = zext i1 {nv} to i64")
                        self._emit(
                            f"call void @es_problem_fail_field(i32 {lid}, ptr {msg_ptr}, ptr {name_ptr}, ptr {prop_ptr}, "
                            f"i32 3, i64 {oz}, ptr null, i64 {nz}, ptr null, ptr {rule_ptr}, ptr {inline_ptr})"
                        )
                    else:
                        optr, _ = self._value(old_op)
                        nptr, _ = self._value(new_op)
                        self._emit(
                            f"call void @es_problem_fail_field(i32 {lid}, ptr {msg_ptr}, ptr {name_ptr}, ptr {prop_ptr}, "
                            f"i32 4, i64 0, ptr {optr}, i64 0, ptr {nptr}, ptr {rule_ptr}, ptr {inline_ptr})"
                        )
                else:
                    raise LLVMEmissionError("malformed 'fail' instruction")
            else:
                self.has_fail_block = True
                dead_label = self._label("fail.dead")
                self._emit(f"br i1 false, label %{dead_label}, label %es.fail")
                self.lines.append(f"{dead_label}:")
                self.current_label = dead_label
            return
        if opcode == "alloc_thing":
            kname = instruction.operands[0].value
            display_name = instruction.operands[1].value if len(instruction.operands) > 1 else ""
            layout = self.kind_layouts[kname]
            kty = _kind_llvm_type(kname)
            slot = self._alloca(kty, f"thing.{_identifier(kname)}")
            for fidx, (_fname, ftype, _is_perm, f_is_i64) in enumerate(layout.fields):
                gep = self._temporary("thing.init.gep")
                self._emit(f"{gep} = getelementptr inbounds {kty}, ptr {slot}, i32 0, i32 {fidx}")
                if f_is_i64:
                    self._emit(f"store i64 0, ptr {gep}")
                elif ftype == "yes or no":
                    self._emit(f"store i1 false, ptr {gep}")
                else:
                    self._emit(f"store ptr null, ptr {gep}")
            name_gep = self._temporary("thing.name.init")
            name_ptr = self._string_pointer(display_name)
            self._emit(f"{name_gep} = getelementptr inbounds {kty}, ptr {slot}, i32 0, i32 {len(layout.fields)}")
            self._emit(f"store ptr {name_ptr}, ptr {name_gep}")
            self.allocated_things.append((slot, kname))
            self._define(instruction, slot)
            return
        if opcode == "get_field":
            thing_op, field_lit, perm_lit = instruction.operands
            kname = thing_kind_name(thing_op.type)
            layout = self.kind_layouts[kname]
            fidx, ftype, _is_perm, f_is_i64 = layout.field_map()[field_lit.value]
            kty = _kind_llvm_type(kname)
            thing_ptr, _ = self._value(thing_op)
            gep = self._temporary("field.gep")
            self._emit(f"{gep} = getelementptr inbounds {kty}, ptr {thing_ptr}, i32 0, i32 {fidx}")
            metas = []
            if perm_lit.value:
                metas.append(self.metadata.invariant_load())
            if f_is_i64 and result.id in self.verified_intervals:
                fact, _iv = self.verified_intervals[result.id]
                bounds = self._interval_bounds(result.id)
                if bounds is not None and bounds[0] < bounds[1] + 1 and bounds[1] < _I64_MAX:
                    metas.append(self.metadata.range(f"field:{kname}:{field_lit.value}:{bounds[0]}:{bounds[1]}", f"i64 {bounds[0]}, i64 {bounds[1] + 1}"))
                metas.append(self.metadata.proof(fact, uses_assume=False))
            elif result.id in self.verified_intervals:
                fact, _iv = self.verified_intervals[result.id]
                metas.append(self.metadata.proof(fact, uses_assume=False))
            meta_suffix = (", " + ", ".join(metas)) if metas else ""
            if f_is_i64:
                loaded = self._temporary("field.val")
                self._emit(f"{loaded} = load i64, ptr {gep}{meta_suffix}")
                if result.id in self.i64_values:
                    self._define(instruction, loaded)
                else:
                    boxed = self._box_i64_to_rat(loaded)
                    self._define(instruction, boxed)
            elif ftype == "yes or no":
                loaded = self._temporary("field.val")
                self._emit(f"{loaded} = load i1, ptr {gep}{meta_suffix}")
                self._define(instruction, loaded)
            else:
                loaded = self._temporary("field.val")
                self._emit(f"{loaded} = load ptr, ptr {gep}{meta_suffix}")
                self._define(instruction, loaded)
            return
        if opcode == "set_field":
            thing_op, field_lit, val_op = instruction.operands
            kname = thing_kind_name(thing_op.type)
            layout = self.kind_layouts[kname]
            fidx, ftype, _is_perm, f_is_i64 = layout.field_map()[field_lit.value]
            kty = _kind_llvm_type(kname)
            thing_ptr, _ = self._value(thing_op)
            gep = self._temporary("field.gep")
            self._emit(f"{gep} = getelementptr inbounds {kty}, ptr {thing_ptr}, i32 0, i32 {fidx}")
            if f_is_i64:
                v_str, _ = self._value(val_op)
                self._emit(f"store i64 {v_str}, ptr {gep}")
            elif ftype == "yes or no":
                v_str, _ = self._value(val_op)
                self._emit(f"store i1 {v_str}, ptr {gep}")
            else:
                self.needs_rat = True
                val_ptr, _vt, val_tmp = self._as_rat_ptr(val_op)
                old_ptr = self._temporary("field.old")
                retain_slot = self._alloca("ptr", "field.retain")
                self._emit(f"store ptr null, ptr {retain_slot}")
                self._emit(f"{old_ptr} = load ptr, ptr {gep}")
                retain_sym = "es_money_retain" if ftype == "money" else "es_rat_retain"
                destroy_sym = "es_money_destroy" if ftype == "money" else "es_rat_destroy"
                ok = self._temporary("field.ret.ok")
                self._emit(f"{ok} = call i1 @{retain_sym}(ptr {val_ptr}, ptr {retain_slot})")
                self._check_rat(ok, "field.retain")
                new_ptr = self._temporary("field.new")
                self._emit(f"{new_ptr} = load ptr, ptr {retain_slot}")
                self._emit(f"call void @{destroy_sym}(ptr {old_ptr})")
                self._emit(f"store ptr {new_ptr}, ptr {gep}")
                if val_tmp:
                    self._release_temporary_rational(val_ptr)
            return
        if opcode == "call":
            if not instruction.operands or not isinstance(instruction.operands[0], Literal) or instruction.operands[0].type != "function":
                raise LLVMEmissionError("malformed 'call' instruction")
            callee_id = instruction.operands[0].value
            if callee_id not in self.signatures:
                raise LLVMEmissionError(f"call targets unknown function {callee_id!r}")
            callee_sig = self.signatures[callee_id]
            self.called_functions.add(callee_id)
            raw_args = instruction.operands[1:]
            if len(raw_args) != len(callee_sig["params"]):
                raise LLVMEmissionError(f"call argument count mismatch for {callee_id!r}")
            llvm_args = []
            temp_ptrs = []
            for arg, (_, _ptype, p_is_i64, p_llvm, _pkind) in zip(raw_args, callee_sig["params"]):
                arg_is_i64 = isinstance(arg, Value) and arg.id in self.i64_values
                if p_is_i64:
                    if not arg_is_i64:
                        raise LLVMEmissionError(f"cannot pass boxed value to unboxed i64 parameter of {callee_id!r}")
                    val_str, _ = self._value(arg)
                    llvm_args.append(f"i64 {val_str}")
                elif arg_is_i64 and p_llvm == "ptr":
                    boxed, _, _ = self._as_rat_ptr(arg)
                    temp_ptrs.append(boxed)
                    llvm_args.append(f"ptr {boxed}")
                else:
                    val_str, _ = self._value(arg)
                    llvm_args.append(f"{p_llvm} {val_str}")
            err_slot = None
            if callee_sig["has_err_out"]:
                err_slot = self._alloca("i8", "call.err")
                self._emit(f"store i8 0, ptr {err_slot}")
                llvm_args.append(f"ptr {err_slot}")
            arg_list = ", ".join(llvm_args)
            callee_ret_llvm = callee_sig["ret_llvm"]
            call_line = (instruction.problem or {}).get("call_line", -1) if (self.trap_on_error and callee_sig["can_problem"]) else -1
            if call_line >= 0:
                self.needs_trace = True
                self._emit(f"call void @es_trace_push(i32 {call_line})")
            if callee_ret_llvm == "void":
                self._emit(f"call void @{callee_sig['symbol']}({arg_list})")
                call_val = None
            else:
                call_val = self._temporary("call.res")
                self._emit(f"{call_val} = call {callee_ret_llvm} @{callee_sig['symbol']}({arg_list})")
            if call_line >= 0:
                self._emit("call void @es_trace_pop()")
            for boxed in temp_ptrs:
                self._release_temporary_rational(boxed)
            if err_slot is not None:
                err_flag = self._temporary("call.err.val")
                err_ok = self._temporary("call.err.ok")
                self._emit(f"{err_flag} = load i8, ptr {err_slot}")
                self._emit(f"{err_ok} = icmp eq i8 {err_flag}, 0")
                self._branch_on_ok(err_ok, "call.ok", "call.fail")
            elif not self.trap_on_error and callee_ret_llvm == "ptr" and callee_sig["can_fail"]:
                non_null = self._temporary("call.nonnull")
                self._emit(f"{non_null} = icmp ne ptr {call_val}, null")
                self._branch_on_ok(non_null, "call.ok", "call.fail")
            if result is not None:
                res_is_i64 = result.id in self.i64_values
                if callee_sig["ret_is_i64"] and not res_is_i64:
                    boxed_res = self._box_i64_to_rat(call_val)
                    self._define(instruction, boxed_res)
                elif res_is_i64 and not callee_sig["ret_is_i64"]:
                    raise LLVMEmissionError(f"call to {callee_id!r} returns boxed rational for i64 result")
                else:
                    if not res_is_i64 and result.type in {"number", "percent", "money"}:
                        call_slot = self._alloca("ptr", "call.ret.slot")
                        self.temporary_value_slots.append(call_slot)
                        destroy_sym = "es_money_destroy" if result.type == "money" else "es_rat_destroy"
                        self.temporary_value_destroy[call_slot] = destroy_sym
                        self._emit(f"store ptr {call_val}, ptr {call_slot}")
                        self.temporary_value_slots_by_pointer[call_val] = (call_slot, destroy_sym)
                    self._define(instruction, call_val)
            return
        if opcode == "output":
            if result is not None or len(instruction.operands) != 1:
                raise LLVMEmissionError("malformed 'output' instruction")
            operand = instruction.operands[0]
            if isinstance(operand, Value) and operand.id in self.i64_values:
                boxed, _val_type, _is_tmp = self._as_rat_ptr(operand)
                self._format_output(boxed, "es_rat_format", "number.format")
                self._release_temporary_rational(boxed)
                self.needs_output = True
                return
            value, value_type = self._value(operand)
            if value_type == "number":
                self._format_output(value, "es_rat_format", "number.format")
            elif value_type == "money":
                self._format_output(value, "es_money_format", "money.format")
            elif value_type == "yes or no":
                yes = self._string_pointer("yes")
                no = self._string_pointer("no")
                selected = self._temporary("output.text")
                self._emit(f"{selected} = select i1 {value}, ptr {yes}, ptr {no}")
                status = self._temporary("puts.status")
                self._emit(f"{status} = call i32 @puts(ptr {selected})")
                self._check_output(status, "output.write")
            elif value_type == "text":
                status = self._temporary("puts.status")
                self._emit(f"{status} = call i32 @puts(ptr {value})")
                self._check_output(status, "output.write")
            else:
                raise LLVMEmissionError(f"LLVM backend does not support output of {value_type!r}")
            self.needs_output = True
            return
        if opcode in ("const", "copy"):
            if len(instruction.operands) != 1 or result is None:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            target_is_i64 = result.id in self.i64_values
            if opcode == "const" and target_is_i64:
                literal = instruction.operands[0]
                raw = literal.value if isinstance(literal.value, Fraction) else Fraction(literal.value)
                name = self.ssa_names[result.id]
                self._emit(f"{name} = add i64 0, {raw.numerator}")
                self.values[result.id] = name
                return
            if opcode == "copy" and target_is_i64:
                value, _ = self._value(instruction.operands[0])
                self._define(instruction, value)
                return
            if opcode == "copy" and isinstance(instruction.operands[0], Value) and instruction.operands[0].id in self.i64_values:
                boxed, _val_type, _ = self._as_rat_ptr(instruction.operands[0])
                self._define(instruction, boxed)
                return
            value, _ = self._value(instruction.operands[0])
            self._define(instruction, value)
            return
        if opcode == "phi":
            if result is None:
                raise LLVMEmissionError("malformed 'phi' instruction")
            target_is_i64 = result.id in self.i64_values
            incoming: list[str] = []
            for predecessor, value in instruction.incoming:
                if not target_is_i64 and value.id in self.i64_values:
                    boxed_name = self.phi_boxed_values.get((predecessor, value.id))
                    if boxed_name is None:
                        boxed_name = f"%es.gen.phi.box.{len(self.phi_boxed_patches)}"
                        self.phi_boxed_patches[boxed_name] = (predecessor, value.id)
                    llvm_value = boxed_name
                else:
                    llvm_value, _ = self._value(value)
                predecessor_label = self.block_end_ids.get(predecessor)
                if predecessor_label is None:
                    predecessor_label = f"es.gen.phi.pred.{len(self.phi_patches)}"
                    self.phi_patches[predecessor_label] = predecessor
                incoming.append(f"[ {llvm_value}, %{predecessor_label} ]")
            name = self.ssa_names[result.id]
            self._emit(f"{name} = phi {_llvm_type(result.type, is_i64=target_is_i64)} " + ", ".join(incoming))
            self.values[result.id] = name
            self.pending_phi_results.append((instruction, name))
            return
        if opcode in ("and", "or", "not"):
            if result is None:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            operands = [self._value(value)[0] for value in instruction.operands]
            name = self.ssa_names[result.id]
            if opcode == "not" and len(operands) == 1:
                self._emit(f"{name} = xor i1 {operands[0]}, true")
            elif opcode == "and" and len(operands) == 2:
                self._emit(f"{name} = and i1 {operands[0]}, {operands[1]}")
            elif opcode == "or" and len(operands) == 2:
                self._emit(f"{name} = or i1 {operands[0]}, {operands[1]}")
            else:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            self._define(instruction, name)
            return
        if opcode in ("eq", "ne", "lt", "le", "gt", "ge"):
            if result is None or len(instruction.operands) != 2:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            left_op, right_op = instruction.operands
            if (isinstance(left_op, Value) and isinstance(right_op, Value)
                    and left_op.id in self.i64_values and right_op.id in self.i64_values):
                left_val, _ = self._value(left_op)
                right_val, _ = self._value(right_op)
                predicate = {"eq": "eq", "ne": "ne", "lt": "slt", "le": "sle", "gt": "sgt", "ge": "sge"}[opcode]
                name = self.ssa_names[result.id]
                self._emit(f"{name} = icmp {predicate} i64 {left_val}, {right_val}")
                self._define(instruction, name)
                return
            left, left_type, left_tmp = self._as_rat_ptr(left_op)
            right, right_type, right_tmp = self._as_rat_ptr(right_op)
            if left_type != right_type:
                raise LLVMEmissionError("comparison operands have different types")
            if left_type in {"number", "percent", "money"}:
                value = self._compare(opcode, left, right, left_type)
            elif left_type == "yes or no" and opcode in ("eq", "ne"):
                name = self.ssa_names[result.id]
                self._emit(f"{name} = icmp {opcode} i1 {left}, {right}")
                value = name
            else:
                raise LLVMEmissionError(f"LLVM backend does not support {opcode!r} for {left_type!r}")
            if left_tmp:
                self._release_temporary_rational(left)
            if right_tmp:
                self._release_temporary_rational(right)
            self._define(instruction, value)
            return
        if opcode in ("add", "sub", "mul", "div"):
            if result is None or len(instruction.operands) != 2:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            left_op, right_op = instruction.operands
            if opcode in ("add", "sub", "mul") and result.id in self.i64_values:
                left_val, _ = self._value(left_op)
                right_val, _ = self._value(right_op)
                flags = self._i64_arith_flags(opcode, left_op.id, right_op.id, result.id)
                name = self.ssa_names[result.id]
                suffix = ""
                if result.id in self.verified_intervals:
                    fact, _iv = self.verified_intervals[result.id]
                    suffix = f", {self.metadata.proof(fact, uses_assume=False)}"
                self._emit(f"{name} = {opcode} {flags} i64 {left_val}, {right_val}{suffix}")
                self.values[result.id] = name
                return
            if (opcode == "div" and result.type == "number" and result.id in self.nonzero_divs
                    and isinstance(left_op, Value) and isinstance(right_op, Value)
                    and left_op.id in self.i64_values and right_op.id in self.i64_values):
                left_val, _ = self._value(left_op)
                right_val, _ = self._value(right_op)
                nz = self._temporary("div.nonzero")
                md = self.metadata.proof(self.nonzero_divs[result.id], uses_assume=True)
                self._emit(f"{nz} = icmp ne i64 {right_val}, 0")
                self._emit(f"call void @llvm.assume(i1 noundef {nz}), {md}")
                boxed = self._box_i64_to_rat(left_val, right_val)
                self._define(instruction, boxed)
                return
            left, left_type, left_tmp = self._as_rat_ptr(left_op)
            right, right_type, right_tmp = self._as_rat_ptr(right_op)
            if result.type == "money":
                if opcode in {"add", "sub"} and left_type == right_type == "money":
                    symbol = "es_money_add" if opcode == "add" else "es_money_subtract"
                    value = self._value_call(symbol, (left, right), "money")
                elif opcode == "mul" and left_type == "money" and right_type in {"number", "percent"}:
                    value = self._value_call("es_money_scale_rational", (left, right), "money")
                elif opcode == "div" and left_type == "money" and right_type in {"number", "percent"}:
                    value = self._value_call("es_money_divide_rational", (left, right), "money", problem=instruction.problem)
                else:
                    raise LLVMEmissionError(f"LLVM backend does not support money {opcode!r} for {left_type!r} and {right_type!r}")
            elif result.type in {"number", "percent"} and left_type == right_type == result.type:
                symbol = {"add": "es_rat_add", "sub": "es_rat_subtract", "mul": "es_rat_multiply", "div": "es_rat_divide"}[opcode]
                proof_meta = None
                if opcode == "div" and result.id in self.nonzero_divs:
                    if isinstance(right_op, Value) and right_op.id in self.i64_values:
                        raw_r, _ = self._value(right_op)
                        nz = self._temporary("div.nonzero")
                        md = self.metadata.proof(self.nonzero_divs[result.id], uses_assume=True)
                        self._emit(f"{nz} = icmp ne i64 {raw_r}, 0")
                        self._emit(f"call void @llvm.assume(i1 noundef {nz}), {md}")
                    proof_meta = self.metadata.proof(self.nonzero_divs[result.id], uses_assume=False)
                value = self._value_call(
                    symbol, (left, right), result.type, proof_meta=proof_meta,
                    problem=(instruction.problem if opcode == "div" else None),
                )
            else:
                raise LLVMEmissionError(f"LLVM backend does not support {opcode!r} for {left_type!r} and {right_type!r}")
            if left_tmp:
                self._release_temporary_rational(left)
            if right_tmp:
                self._release_temporary_rational(right)
            self._define(instruction, value)
            return
        if opcode in ("neg", "abs"):
            if result is None or len(instruction.operands) != 1:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            operand_obj = instruction.operands[0]
            if result.id in self.i64_values:
                operand_val, _ = self._value(operand_obj)
                name = self.ssa_names[result.id]
                suffix = ""
                if result.id in self.verified_intervals:
                    fact, _iv = self.verified_intervals[result.id]
                    suffix = f", {self.metadata.proof(fact, uses_assume=False)}"
                if opcode == "neg":
                    self._emit(f"{name} = sub nsw i64 0, {operand_val}{suffix}")
                else:
                    negated = self._temporary("abs.neg")
                    is_neg = self._temporary("abs.isneg")
                    self._emit(f"{negated} = sub nsw i64 0, {operand_val}{suffix}")
                    self._emit(f"{is_neg} = icmp slt i64 {operand_val}, 0")
                    self._emit(f"{name} = select i1 {is_neg}, i64 {negated}, i64 {operand_val}")
                self.values[result.id] = name
                return
            operand, operand_type, operand_tmp = self._as_rat_ptr(operand_obj)
            if operand_type == "money" and opcode == "neg":
                slot = self._alloca("ptr", "money.neg.slot")
                self.temporary_value_slots.append(slot)
                self.temporary_value_destroy[slot] = "es_money_destroy"
                success = self._temporary("money.neg.ok")
                ok_label = self._label("money.neg.ok")
                fail_label = self._label("money.neg.failed")
                self._emit(f"{success} = call i1 @es_money_scale(ptr {operand}, i64 -1, i64 1, ptr {slot})")
                self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
                self.lines.append(f"{fail_label}:")
                self._emit("call void @llvm.trap()")
                self._emit("unreachable")
                self.lines.append(f"{ok_label}:")
                self.current_label = ok_label
                value = self._temporary("money.neg")
                self._emit(f"{value} = load ptr, ptr {slot}")
                self.temporary_value_slots_by_pointer[value] = (slot, "es_money_destroy")
                self._define(instruction, value)
                return
            if operand_type not in {"number", "percent"}:
                raise LLVMEmissionError(f"LLVM backend does not support {opcode!r} for non-number values")
            zero = self._value(Literal(operand_type, Fraction(0)))[0]
            negated = self._value_call("es_rat_subtract", (zero, operand), operand_type)
            if opcode == "neg":
                self._define(instruction, negated)
                self._release_temporary_rational(zero)
            else:
                is_negative = self._compare("lt", operand, zero, operand_type)
                name = self.ssa_names[result.id]
                self._emit(f"{name} = select i1 {is_negative}, ptr {negated}, ptr {operand}")
                self._define(instruction, name)
                self._release_temporary_rational(negated)
                self._release_temporary_rational(zero)
            if operand_tmp:
                self._release_temporary_rational(operand)
            return
        raise LLVMEmissionError(f"LLVM backend does not support opcode {opcode!r}")

    def _terminator(self, instruction: Instruction) -> None:
        opcode = instruction.opcode
        if opcode == "jump" and len(instruction.operands) == 1:
            target = instruction.operands[0]
            if not isinstance(target, Literal) or target.type != "block":
                raise LLVMEmissionError("jump target must be a block literal")
            self._emit(f"br label %{self.block_ids[target.value]}")
            return
        if opcode == "branch" and len(instruction.operands) == 3:
            condition_operand = instruction.operands[0]
            condition, condition_type = self._value(condition_operand)
            true_target, false_target = instruction.operands[1:]
            if condition_type != "yes or no" or not all(isinstance(target, Literal) and target.type == "block" for target in (true_target, false_target)):
                raise LLVMEmissionError("branch requires a yes-or-no condition and two block targets")
            if isinstance(condition_operand, Value):
                for fact in self._branch_facts(instruction, condition_operand):
                    metadata = self.metadata.proof(fact)
                    self._emit(f"call void @llvm.assume(i1 noundef {condition}), {metadata}")
            self._emit(f"br i1 {condition}, label %{self.block_ids[true_target.value]}, label %{self.block_ids[false_target.value]}")
            return
        if opcode == "return":
            if not instruction.operands:
                if self.function.return_type != "nothing":
                    raise LLVMEmissionError("value-returning function has an empty return")
                self._release_rationals()
                if self.function_has_output:
                    status = self._temporary("flush.status")
                    self._emit(f"{status} = call i32 @fflush(ptr null)")
                    self._check_output(status, "output.flush")
                self._emit("ret void")
                return
            if len(instruction.operands) != 1 or self.function.return_type == "nothing":
                raise LLVMEmissionError("malformed return instruction")
            operand = instruction.operands[0]
            op_is_i64 = isinstance(operand, Value) and operand.id in self.i64_values
            if self.ret_is_i64:
                value, value_type = self._value(operand)
                if value_type != self.function.return_type:
                    raise LLVMEmissionError("return value has the wrong type")
                self._release_rationals()
                if self.function_has_output:
                    status = self._temporary("flush.status")
                    self._emit(f"{status} = call i32 @fflush(ptr null)")
                    self._check_output(status, "output.flush")
                self._emit(f"ret i64 {value}")
                return
            if op_is_i64 and self.function.return_type in {"number", "percent"}:
                value, value_type, _ = self._as_rat_ptr(operand)
                if value_type != self.function.return_type:
                    raise LLVMEmissionError("return value has the wrong type")
                temp_owner = self.temporary_value_slots_by_pointer.pop(value, None)
                if temp_owner is not None:
                    self._emit(f"store ptr null, ptr {temp_owner[0]}")
                self._release_rationals()
                if self.function_has_output:
                    status = self._temporary("flush.status")
                    self._emit(f"{status} = call i32 @fflush(ptr null)")
                    self._check_output(status, "output.flush")
                self._emit(f"ret ptr {value}")
                return
            value, value_type = self._value(operand)
            if value_type != self.function.return_type:
                raise LLVMEmissionError("return value has the wrong type")
            returned_id = operand.id if isinstance(operand, Value) else None
            self._release_rationals(returned_id=returned_id)
            if self.function_has_output:
                status = self._temporary("flush.status")
                self._emit(f"{status} = call i32 @fflush(ptr null)")
                self._check_output(status, "output.flush")
            self._emit(f"ret {_llvm_type(value_type)} {value}")
            return
        raise LLVMEmissionError(f"LLVM backend does not support terminator {opcode!r}")

    def _verified_llvm_attributes(self) -> tuple[str, ...]:
        requested = tuple(getattr(self.function, "attributes", ()))
        if not requested:
            return ()
        body_lines = self.lines[1:]
        has_trap_or_exit = any(
            sym in ln for ln in body_lines
            for sym in (
                "@llvm.trap(", "@exit(", "@es_fail_message(", "@es_fail_value_i64(", "@es_fail_value_rat(",
                "@es_problem_fail(", "@es_problem_fail_val_i64(", "@es_problem_fail_val_rat(", "@es_problem_fail_field(",
            )
        )
        runtime_mem_calls = (
            "@es_rat_create(", "@es_rat_retain(", "@es_rat_add(", "@es_rat_subtract(",
            "@es_rat_multiply(", "@es_rat_divide(", "@es_rat_destroy(", "@es_rat_format(",
            "@es_rat_compare(", "@es_rat_small(", "@es_rat_floor(", "@es_money_", "@malloc(", "@free(", "@puts(", "@fflush(", "@exit(",
            "@es_fail_message(", "@es_fail_value_i64(", "@es_fail_value_rat(",
            "@es_problem_fail(", "@es_problem_fail_val_i64(", "@es_problem_fail_val_rat(", "@es_problem_fail_field(",
            "@es_trace_push(", "@es_trace_pop(",
        )
        has_runtime_mem = any(sym in ln for ln in body_lines for sym in runtime_mem_calls)
        has_field_store = any(
            ins.opcode == "set_field"
            for blk in self.function.blocks
            for ins in blk.instructions
        )
        has_field_load = any(
            ins.opcode == "get_field"
            for blk in self.function.blocks
            for ins in blk.instructions
        )
        callee_attrs = [self.emitted_attrs.get(cid, ()) for cid in self.called_functions]
        attrs: list[str] = []
        if "nounwind" in requested and all("nounwind" in ca for ca in callee_attrs):
            attrs.append("nounwind")
        if ("willreturn" in requested and not has_trap_or_exit and not self.has_fail_block
                and all("willreturn" in ca for ca in callee_attrs)):
            attrs.append("willreturn")
        if ("memory(none)" in requested and not has_runtime_mem and not has_field_load and not has_field_store and not self.has_err_out
                and all("memory(none)" in ca for ca in callee_attrs)):
            attrs.append("memory(none)")
        elif ("memory(read)" in requested and not has_runtime_mem and not has_field_store and not self.has_err_out
                and all("memory(none)" in ca or "memory(read)" in ca for ca in callee_attrs)):
            attrs.append("memory(read)")
        return tuple(attrs)

    def emit(self) -> tuple[str, bool, bool, bool, bool, dict[str, bytes], tuple[str, ...], tuple[bool, bool, bool]]:
        function = self.function
        pattr_map = {pid: attrs for pid, attrs in getattr(function, "param_attrs", ())}
        param_parts = []
        for value in function.params:
            ty = _llvm_type(value.type, is_i64=value.id in self.i64_values)
            pattrs = pattr_map.get(value.id, ())
            attr_seg = (" " + " ".join(pattrs)) if pattrs else ""
            param_parts.append(f"{ty}{attr_seg} {self.values[value.id]}")
        if self.has_err_out:
            param_parts.append("ptr %es.err")
        parameters = ", ".join(param_parts)
        symbol = _identifier(function.id)
        ret_llvm = self.sig["ret_llvm"]
        self.lines.append(f"define {ret_llvm} @es_{symbol}({parameters}) {{")
        for block in function.blocks:
            self.current_label = self.block_ids[block.id]
            self.lines.append(f"{self.current_label}:")
            if block is function.blocks[0]:
                self._initialize_rationals()
                for param in function.params:
                    if param.id in self.i64_values and param.id in self.verified_intervals:
                        fact, _iv = self.verified_intervals[param.id]
                        bounds = self._interval_bounds(param.id)
                        if bounds is not None:
                            self._emit_i64_range_assume(self.values[param.id], fact, bounds)
            for instruction in block.instructions:
                self._instruction(instruction)
            if self.pending_phi_results:
                self._finish_phis()
            for to_box in self.phi_box_requests.get(block.id, ()):
                val_name, _ = self._value(to_box)
                boxed = self._box_i64_to_rat(val_name)
                self.phi_boxed_values[(block.id, to_box.id)] = boxed
            self.block_end_ids[block.id] = self.current_label
            self._terminator(block.terminator)
        if self.has_fail_block:
            self.lines.append("es.fail:")
            self._release_rationals()
            if self.has_err_out:
                self._emit("store i8 1, ptr %es.err")
            if ret_llvm == "void":
                self._emit("ret void")
            elif ret_llvm == "ptr":
                self._emit("ret ptr null")
            elif ret_llvm == "i1":
                self._emit("ret i1 false")
            else:
                self._emit(f"ret {ret_llvm} 0")
        for index, line in enumerate(self.lines):
            for placeholder in sorted(self.phi_patches, key=len, reverse=True):
                predecessor = self.phi_patches[placeholder]
                line = line.replace(f"%{placeholder}", f"%{self.block_end_ids[predecessor]}")
            for placeholder in sorted(self.phi_boxed_patches, key=len, reverse=True):
                key = self.phi_boxed_patches[placeholder]
                line = line.replace(placeholder, self.phi_boxed_values[key])
            self.lines[index] = line
        self.lines[2:2] = self.allocas
        entry = next((index for index, line in enumerate(self.lines) if line.startswith("es.bb.") and line.endswith(":")), None)
        if entry is not None:
            allocation_end = entry + 1
            while allocation_end < len(self.lines) and " = alloca " in self.lines[allocation_end]:
                allocation_end += 1
            uninitialized = [slot for slot in self.temporary_value_slots if slot not in self.initialized_pointer_slots]
            self.lines[allocation_end:allocation_end] = [f"  store ptr null, ptr {slot}" for slot in uninitialized]
        verified_attrs = self._verified_llvm_attributes()
        if verified_attrs:
            attr_text = " ".join(verified_attrs)
            self.lines[0] = f"define {ret_llvm} @es_{symbol}({parameters}) {attr_text} {{"
        self.lines.append("}")
        return (
            "\n".join(self.lines),
            self.needs_rat,
            self.needs_money,
            self.needs_output,
            self.needs_trap,
            self.strings,
            verified_attrs,
            (
                self.needs_fail_msg,
                self.needs_fail_val_i64,
                self.needs_fail_val_rat,
                self.needs_problem_fail,
                self.needs_problem_val_i64,
                self.needs_problem_val_rat,
                self.needs_problem_field,
                self.needs_trace,
                self.needs_is_whole,
            ),
        )


def emit_llvm(module: Module, *, trap_on_error: bool = True) -> str:
    verification_module = replace(
        module,
        functions=tuple(
            replace(
                function,
                blocks=tuple(
                    replace(
                        block,
                        instructions=tuple(replace(instruction, proof_facts=()) for instruction in block.instructions),
                        terminator=replace(block.terminator, proof_facts=()),
                    )
                    for block in function.blocks
                ),
            )
            for function in module.functions
        ),
    )
    verify_module(verification_module)
    signatures = _compute_module_signatures(module, trap_on_error=trap_on_error)
    kind_layouts = {k.name: k for k in getattr(module, "kinds", ())}
    problem_lines = tuple(getattr(module, "problem_lines", ()))
    problem_teachings = dict(getattr(module, "problem_teachings", ()))
    metadata = _MetadataContext()
    declarations: set[str] = set()
    strings: dict[str, bytes] = {}
    functions: list[str] = []
    emitted_attrs: dict[str, tuple[str, ...]] = {}
    needs_output = False
    needs_money = False
    needs_trap = False
    needs_fail_msg = False
    needs_fail_val_i64 = False
    needs_fail_val_rat = False
    needs_problem_fail = False
    needs_problem_val_i64 = False
    needs_problem_val_rat = False
    needs_problem_field = False
    needs_trace = False
    needs_is_whole = False
    for function in module.functions:
        emitted, needs_rat, function_needs_money, function_needs_output, fn_needs_trap, function_strings, fn_attrs, fail_flags = _FunctionEmitter(
            function, metadata, signatures, trap_on_error=trap_on_error, emitted_attrs=emitted_attrs,
            kind_layouts=kind_layouts, problem_lines=problem_lines, problem_teachings=problem_teachings,
        ).emit()
        emitted_attrs[function.id] = fn_attrs
        functions.append(emitted)
        strings.update(function_strings)
        needs_money = needs_money or function_needs_money
        needs_output = needs_output or function_needs_output
        needs_trap = needs_trap or fn_needs_trap
        needs_fail_msg = needs_fail_msg or fail_flags[0]
        needs_fail_val_i64 = needs_fail_val_i64 or fail_flags[1]
        needs_fail_val_rat = needs_fail_val_rat or fail_flags[2]
        needs_problem_fail = needs_problem_fail or fail_flags[3]
        needs_problem_val_i64 = needs_problem_val_i64 or fail_flags[4]
        needs_problem_val_rat = needs_problem_val_rat or fail_flags[5]
        needs_problem_field = needs_problem_field or fail_flags[6]
        needs_trace = needs_trace or fail_flags[7]
        needs_is_whole = needs_is_whole or fail_flags[8]
        if needs_rat:
            declarations.update({
                "declare i1 @es_rat_create(i64, i64, ptr)",
                "declare i1 @es_rat_retain(ptr, ptr)",
                "declare i1 @es_rat_add(ptr, ptr, ptr)",
                "declare i1 @es_rat_subtract(ptr, ptr, ptr)",
                "declare i1 @es_rat_multiply(ptr, ptr, ptr)",
                "declare i1 @es_rat_divide(ptr, ptr, ptr)",
                "declare i1 @es_rat_compare(ptr, ptr, ptr)",
                "declare i1 @es_rat_format(ptr, ptr, i64, ptr)",
                "declare void @es_rat_destroy(ptr)",
            })
            if function_needs_output:
                declarations.update({
                    "declare ptr @malloc(i64)",
                    "declare void @free(ptr)",
                })
            if trap_on_error:
                declarations.update({
                    "declare ptr @malloc(i64)",
                    "declare void @free(ptr)",
                    "declare void @llvm.trap() cold noreturn nounwind",
                })
    if needs_is_whole:
        declarations.update({
            "declare i1 @es_rat_small(ptr, ptr, ptr)",
            "declare i1 @es_rat_floor(ptr, ptr)",
        })
    if needs_money:
        declarations.update({
            "declare i1 @es_money_create_ratio(i64, i64, ptr)",
            "declare i1 @es_money_retain(ptr, ptr)",
            "declare i1 @es_money_add(ptr, ptr, ptr)",
            "declare i1 @es_money_subtract(ptr, ptr, ptr)",
            "declare i1 @es_money_scale(ptr, i64, i64, ptr)",
            "declare i1 @es_money_scale_rational(ptr, ptr, ptr)",
            "declare i1 @es_money_divide_rational(ptr, ptr, ptr)",
            "declare i1 @es_money_compare(ptr, ptr, ptr)",
            "declare i1 @es_money_format(ptr, ptr, i64, ptr)",
            "declare void @es_money_destroy(ptr)",
            "declare ptr @malloc(i64)",
            "declare void @free(ptr)",
        })
        if trap_on_error:
            declarations.add("declare void @llvm.trap() cold noreturn nounwind")
    if needs_trap:
        declarations.add("declare void @llvm.trap() cold noreturn nounwind")
    if needs_fail_msg:
        declarations.add("declare void @es_fail_message(ptr) cold noreturn")
    if needs_fail_val_i64:
        declarations.add("declare void @es_fail_value_i64(i64, ptr) cold noreturn")
    if needs_fail_val_rat:
        declarations.add("declare void @es_fail_value_rat(ptr, ptr) cold noreturn")
    if needs_problem_fail:
        declarations.add("declare void @es_problem_fail(i32, ptr, ptr, ptr, ptr) cold noreturn")
    if needs_problem_val_i64:
        declarations.add("declare void @es_problem_fail_val_i64(i32, ptr, i64, ptr, ptr, ptr, ptr) cold noreturn")
    if needs_problem_val_rat:
        declarations.add("declare void @es_problem_fail_val_rat(i32, ptr, ptr, ptr, ptr, ptr, ptr) cold noreturn")
    if needs_problem_field:
        declarations.add("declare void @es_problem_fail_field(i32, ptr, ptr, ptr, i32, i64, ptr, i64, ptr, ptr, ptr) cold noreturn")
    if needs_trace:
        declarations.update({
            "declare void @es_trace_push(i32)",
            "declare void @es_trace_pop()",
        })
    if needs_output:
        declarations.update({
            "declare i32 @puts(ptr)",
            "declare i32 @fflush(ptr)",
            "declare void @exit(i32) noreturn",
        })
    if metadata.has_assume:
        declarations.add("declare void @llvm.assume(i1 noundef)")
    ordered_nodes, metadata_indices = metadata.ordered_nodes()
    if metadata_indices:
        remap = lambda match: "!" + str(metadata_indices[int(match.group(1))])
        functions = [re.sub(r"!(\d+)", remap, function) for function in functions]
    output = [f'source_filename = "{_string_literal(module.name)[2:-1]}"']
    for layout in getattr(module, "kinds", ()):
        ftypes = ", ".join([*(_llvm_type(ftype, is_i64=f_is_i64) for _fn, ftype, _fp, f_is_i64 in layout.fields), "ptr"])
        output.append(f"{_kind_llvm_type(layout.name)} = type {{ {ftypes} }}")
    for name, data in sorted(strings.items()):
        output.append(f"{name} = private unnamed_addr constant [{len(data)} x i8] {_string_literal(data)}, align 1")
    if declarations:
        output.extend(sorted(declarations))
    output.extend(functions)
    for index, payload in enumerate(ordered_nodes):
        output.append(f"!{index} = {payload}")
    return "\n\n".join(output) + "\n"
