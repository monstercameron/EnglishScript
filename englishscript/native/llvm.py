from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from fractions import Fraction

from .ir import Function, Instruction, Literal, Module, Value, verify_module


class LLVMEmissionError(ValueError):
    pass


_IDENTIFIER = re.compile(r"[^A-Za-z0-9_.$]")


def _identifier(value: str) -> str:
    value = _IDENTIFIER.sub("_", value)
    if not value or value[0].isdigit():
        value = "_" + value
    return value


def _llvm_type(type_name: str) -> str:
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

    def proof(self, fact: dict) -> str:
        self.has_assume = True
        payload = json.dumps(fact, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
        node = '!{!"' + _string_literal(payload)[2:-1] + '"}'
        return f"!es.proof !{self._intern('proof:' + payload, node, 'proof')}"

    def range(self, key: str, body: str) -> str:
        return f"!range !{self._intern('range:' + key, '!{' + body + '}', 'range')}"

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


class _FunctionEmitter:
    def __init__(self, function: Function, metadata: _MetadataContext):
        self.function = function
        self.metadata = metadata
        self.lines: list[str] = []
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
        self.temp = 0
        self.labels: set[str] = set(self.block_ids.values())
        self.producers = {
            instruction.result.id: instruction
            for block in function.blocks
            for instruction in block.instructions
            if instruction.result is not None
        }
        for value in definitions:
            if value.type in {"number", "percent"}:
                self.owner_slots[value.id] = self._alloca("ptr", "rat.owner")
                self.retain_slots[value.id] = self._alloca("ptr", "rat.retain")
                self.owner_apis[value.id] = ("es_rat_retain", "es_rat_destroy")
            elif value.type == "money":
                self.owner_slots[value.id] = self._alloca("ptr", "money.owner")
                self.retain_slots[value.id] = self._alloca("ptr", "money.retain")
                self.owner_apis[value.id] = ("es_money_retain", "es_money_destroy")
                self.needs_money = True
        self.needs_rat = any(value.type in {"number", "percent"} for value in definitions)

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
            ok_label = self._label("rat.literal.ok")
            fail_label = self._label("rat.literal.fail")
            self._emit(f"{success} = call i1 @{constructor}(i64 {number.numerator}, i64 {number.denominator}, ptr {slot})")
            self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
            self.lines.append(f"{fail_label}:")
            self._emit("call void @llvm.trap()")
            self._emit("unreachable")
            self.lines.append(f"{ok_label}:")
            self.current_label = ok_label
            result = self._temporary("rat")
            self._emit(f"{result} = load ptr, ptr {slot}")
            self.temporary_value_slots_by_pointer[result] = (slot, destroy_symbol)
            return result, value.type
        raise LLVMEmissionError(f"LLVM backend does not support literal type {value.type!r}")

    def _define(self, instruction: Instruction, llvm_value: str) -> None:
        if instruction.result is None:
            raise LLVMEmissionError(f"{instruction.opcode!r} instruction has no result")
        name = self.ssa_names[instruction.result.id]
        if instruction.result.type in {"number", "percent", "money"}:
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
            type_name = _llvm_type(instruction.result.type)
            self._emit(f"{name} = select i1 true, {type_name} {llvm_value}, {type_name} {llvm_value}")
        self.values[instruction.result.id] = name

    def _initialize_rationals(self) -> None:
        for slot in (*self.owner_slots.values(), *self.retain_slots.values(), *self.temporary_value_slots):
            self._emit(f"store ptr null, ptr {slot}")
            self.initialized_pointer_slots.add(slot)
        for value in self.function.params:
            if value.type in {"number", "percent", "money"}:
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

    def _finish_phis(self) -> None:
        for instruction, value in self.pending_phi_results:
            self._define(instruction, value)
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
        ok_label = self._label(f"{prefix}.ok")
        fail_label = self._label(f"{prefix}.failed")
        self._emit(f"br i1 {status}, label %{ok_label}, label %{fail_label}")
        self.lines.append(f"{fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label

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

    def _value_call(self, symbol: str, operands: tuple[str, ...], type_name: str) -> str:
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
        ok_label = self._label("rat.call.ok")
        fail_label = self._label("rat.call.fail")
        self._emit(f"{success} = call i1 @{symbol}(ptr {operands[0]}, ptr {operands[1]}, ptr {slot})")
        self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
        self.lines.append(f"{fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label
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
        ok_label = self._label("compare.ok")
        fail_label = self._label("compare.fail")
        self._emit(f"br i1 {success}, label %{ok_label}, label %{fail_label}")
        self.lines.append(f"{fail_label}:")
        self._emit("call void @llvm.trap()")
        self._emit("unreachable")
        self.lines.append(f"{ok_label}:")
        self.current_label = ok_label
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
        buffer = self._temporary(f"{prefix}.buffer")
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
        if opcode == "output":
            if result is not None or len(instruction.operands) != 1:
                raise LLVMEmissionError("malformed 'output' instruction")
            value, value_type = self._value(instruction.operands[0])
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
            value, _ = self._value(instruction.operands[0])
            self._define(instruction, value)
            return
        if opcode == "phi":
            if result is None:
                raise LLVMEmissionError("malformed 'phi' instruction")
            incoming: list[str] = []
            for predecessor, value in instruction.incoming:
                llvm_value, _ = self._value(value)
                predecessor_label = self.block_end_ids.get(predecessor)
                if predecessor_label is None:
                    predecessor_label = f"es.gen.phi.pred.{len(self.phi_patches)}"
                    self.phi_patches[predecessor_label] = predecessor
                incoming.append(f"[ {llvm_value}, %{predecessor_label} ]")
            name = self.ssa_names[result.id]
            self._emit(f"{name} = phi {_llvm_type(result.type)} " + ", ".join(incoming))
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
            left, left_type = self._value(instruction.operands[0])
            right, right_type = self._value(instruction.operands[1])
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
            self._define(instruction, value)
            return
        if opcode in ("add", "sub", "mul", "div"):
            if result is None or len(instruction.operands) != 2:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            left, left_type = self._value(instruction.operands[0])
            right, right_type = self._value(instruction.operands[1])
            if result.type == "money":
                if opcode in {"add", "sub"} and left_type == right_type == "money":
                    symbol = "es_money_add" if opcode == "add" else "es_money_subtract"
                    value = self._value_call(symbol, (left, right), "money")
                elif opcode == "mul" and left_type == "money" and right_type in {"number", "percent"}:
                    value = self._value_call("es_money_scale_rational", (left, right), "money")
                elif opcode == "div" and left_type == "money" and right_type in {"number", "percent"}:
                    value = self._value_call("es_money_divide_rational", (left, right), "money")
                else:
                    raise LLVMEmissionError(f"LLVM backend does not support money {opcode!r} for {left_type!r} and {right_type!r}")
            elif result.type in {"number", "percent"} and left_type == right_type == result.type:
                symbol = {"add": "es_rat_add", "sub": "es_rat_subtract", "mul": "es_rat_multiply", "div": "es_rat_divide"}[opcode]
                value = self._value_call(symbol, (left, right), result.type)
            else:
                raise LLVMEmissionError(f"LLVM backend does not support {opcode!r} for {left_type!r} and {right_type!r}")
            self._define(instruction, value)
            return
        if opcode in ("neg", "abs"):
            if result is None or len(instruction.operands) != 1:
                raise LLVMEmissionError(f"malformed {opcode!r} instruction")
            operand, operand_type = self._value(instruction.operands[0])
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
            value, value_type = self._value(instruction.operands[0])
            if value_type != self.function.return_type:
                raise LLVMEmissionError("return value has the wrong type")
            returned_id = instruction.operands[0].id if isinstance(instruction.operands[0], Value) else None
            self._release_rationals(returned_id=returned_id)
            if self.function_has_output:
                status = self._temporary("flush.status")
                self._emit(f"{status} = call i32 @fflush(ptr null)")
                self._check_output(status, "output.flush")
            self._emit(f"ret {_llvm_type(value_type)} {value}")
            return
        raise LLVMEmissionError(f"LLVM backend does not support terminator {opcode!r}")

    def emit(self) -> tuple[str, bool, bool, bool, dict[str, bytes]]:
        function = self.function
        parameters = ", ".join(f"{_llvm_type(value.type)} {self.values[value.id]}" for value in function.params)
        symbol = _identifier(function.id)
        self.lines.append(f"define {_llvm_type(function.return_type)} @es_{symbol}({parameters}) {{")
        for block in function.blocks:
            self.current_label = self.block_ids[block.id]
            self.lines.append(f"{self.current_label}:")
            if block is function.blocks[0]:
                self._initialize_rationals()
            for instruction in block.instructions:
                self._instruction(instruction)
            if self.pending_phi_results:
                self._finish_phis()
            self.block_end_ids[block.id] = self.current_label
            self._terminator(block.terminator)
        for index, line in enumerate(self.lines):
            for placeholder, predecessor in self.phi_patches.items():
                line = line.replace(f"%{placeholder}", f"%{self.block_end_ids[predecessor]}")
            self.lines[index] = line
        self.lines[2:2] = self.allocas
        entry = next((index for index, line in enumerate(self.lines) if line.startswith("es.bb.") and line.endswith(":")), None)
        if entry is not None:
            allocation_end = entry + 1
            while allocation_end < len(self.lines) and " = alloca " in self.lines[allocation_end]:
                allocation_end += 1
            uninitialized = [slot for slot in self.temporary_value_slots if slot not in self.initialized_pointer_slots]
            self.lines[allocation_end:allocation_end] = [f"  store ptr null, ptr {slot}" for slot in uninitialized]
        self.lines.append("}")
        return "\n".join(self.lines), self.needs_rat, self.needs_money, self.needs_output, self.strings


def emit_llvm(module: Module) -> str:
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
    metadata = _MetadataContext()
    declarations: set[str] = set()
    strings: dict[str, bytes] = {}
    functions: list[str] = []
    needs_output = False
    needs_money = False
    for function in module.functions:
        emitted, needs_rat, function_needs_money, function_needs_output, function_strings = _FunctionEmitter(function, metadata).emit()
        functions.append(emitted)
        strings.update(function_strings)
        needs_money = needs_money or function_needs_money
        needs_output = needs_output or function_needs_output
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
                "declare ptr @malloc(i64)",
                "declare void @free(ptr)",
                "declare void @llvm.trap() cold noreturn nounwind",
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
            "declare void @llvm.trap() cold noreturn nounwind",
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
    for name, data in sorted(strings.items()):
        output.append(f"{name} = private unnamed_addr constant [{len(data)} x i8] {_string_literal(data)}, align 1")
    if declarations:
        output.extend(sorted(declarations))
    output.extend(functions)
    for index, payload in enumerate(ordered_nodes):
        output.append(f"!{index} = {payload}")
    return "\n\n".join(output) + "\n"
