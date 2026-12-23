from __future__ import annotations

import re
from fractions import Fraction

from .ir import analyze_i64_values, is_thing_type, thing_kind_name, verify_module


class C11EmissionError(ValueError):
    pass


def _identifier(value: str) -> str:
    text = re.sub(r"[^A-Za-z0-9_]", "_", str(value))
    if not text or text[0].isdigit():
        text = "v_" + text
    return text


def _c_string(value: str) -> str:
    encoded = value.encode("utf-8")
    return '"' + "".join(f"\\x{byte:02x}" for byte in encoded) + '"'


def _is_number(type_name: str) -> bool:
    return type_name in {"number", "percent"}


def _is_money(type_name: str) -> bool:
    return type_name == "money"


def _is_boolean(type_name: str) -> bool:
    return type_name in {"yes/no", "yes or no", "truth"}


def _kind_struct_name(kind_name: str) -> str:
    return f"es_kind_{_identifier(kind_name)}_t"


def _c_type(type_name: str, is_i64: bool = False, readonly: bool = False) -> str:
    if is_i64:
        return "int64_t"
    if is_thing_type(type_name):
        sname = _kind_struct_name(thing_kind_name(type_name))
        return f"const {sname} *" if readonly else f"{sname} *"
    if _is_money(type_name):
        return "es_money_t *"
    if _is_number(type_name):
        return "es_rat_t *"
    if _is_boolean(type_name):
        return "bool"
    if type_name == "text":
        return "const char *"
    raise C11EmissionError(f"C11 backend does not support the {type_name!r} type")


def _literal(value) -> str:
    if _is_money(value.type):
        raise C11EmissionError("Money literals require the fixed-point currency emitter")
    if _is_number(value.type):
        raw = value.value
        rational = raw if isinstance(raw, Fraction) else Fraction(raw)
        if not (-(1 << 63) <= rational.numerator < (1 << 63)):
            raise C11EmissionError("C11 backend cannot represent this numerator in its exact-rational ABI")
        if not (0 < rational.denominator < (1 << 63)):
            raise C11EmissionError("C11 backend cannot represent this denominator in its exact-rational ABI")
        return f"{rational.numerator}, {rational.denominator}"
    if _is_boolean(value.type):
        if not isinstance(value.value, bool):
            raise C11EmissionError("A yes-or-no literal must contain a boolean")
        return "true" if value.value else "false"
    if value.type == "text" and isinstance(value.value, str):
        return _c_string(value.value)
    raise C11EmissionError(f"C11 backend does not support a literal of type {value.type!r}")


def _op_result(instruction, names: dict[str, str]) -> str:
    if instruction.result is None:
        raise C11EmissionError(f"Instruction {instruction.opcode!r} has no result")
    return names[instruction.result.id]


def _operand(operand, names: dict[str, str]) -> str:
    if hasattr(operand, "id"):
        return names[operand.id]
    raise C11EmissionError("Expected a value operand")


def _money_literal(value):
    amount = value.value if isinstance(value.value, Fraction) else Fraction(value.value)
    cents = amount * 100
    if cents.denominator == 1 and -(1 << 63) <= cents.numerator < (1 << 63):
        return "cents", cents.numerator
    if not (-(1 << 63) <= amount.numerator < (1 << 63)) or not (0 < amount.denominator < (1 << 63)):
        raise C11EmissionError("C11 backend cannot represent this money literal in its exact-currency ABI")
    return "ratio", amount.numerator, amount.denominator


def _i64_constant(value: int) -> str:
    if value == -(1 << 63):
        return "INT64_MIN"
    if value == (1 << 63) - 1:
        return "INT64_MAX"
    return f"INT64_C({value})"


def _retain_function(type_name: str) -> str:
    return "es_money_retain" if _is_money(type_name) else "es_rat_retain"


def _destroy_function(type_name: str) -> str:
    return "es_money_destroy" if _is_money(type_name) else "es_rat_destroy"


def _release_lines(name: str, indent: str = "  ", type_name: str = "number") -> list[str]:
    destroy = _destroy_function(type_name)
    return [f"{indent}if ({name} != NULL) {{", f"{indent}  {destroy}({name});", f"{indent}  {name} = NULL;", f"{indent}}}"]


def _constant_rationals(function) -> dict[str, Fraction]:
    values = {}
    changed = True
    while changed:
        changed = False
        for block in function.blocks:
            for instruction in block.instructions:
                result = instruction.result
                if result is None or result.type not in {"number", "percent"} or result.id in values:
                    continue
                candidate = None
                if instruction.opcode == "const" and len(instruction.operands) == 1:
                    literal = instruction.operands[0]
                    if literal.type in {"number", "percent"}:
                        candidate = literal.value if isinstance(literal.value, Fraction) else Fraction(literal.value)
                elif instruction.opcode == "copy" and len(instruction.operands) == 1:
                    operand = instruction.operands[0]
                    candidate = values.get(operand.id)
                elif instruction.opcode == "phi" and instruction.incoming:
                    incoming = [values.get(operand.id) for _, operand in instruction.incoming]
                    if all(value is not None and value == incoming[0] for value in incoming):
                        candidate = incoming[0]
                elif instruction.opcode == "neg" and len(instruction.operands) == 1:
                    operand = instruction.operands[0]
                    if operand.id in values:
                        candidate = -values[operand.id]
                elif instruction.opcode in {"add", "sub", "mul", "div"} and len(instruction.operands) == 2:
                    left, right = instruction.operands
                    if left.id in values and right.id in values:
                        a, b = values[left.id], values[right.id]
                        if instruction.opcode == "add":
                            candidate = a + b
                        elif instruction.opcode == "sub":
                            candidate = a - b
                        elif instruction.opcode == "mul":
                            candidate = a * b
                        elif b:
                            candidate = a / b
                if candidate is not None:
                    values[result.id] = candidate
                    changed = True
    return values


def _i64_ratio(value: Fraction, invert: bool = False):
    if invert:
        if not value:
            return None
        value = 1 / value
    if not (-(1 << 63) <= value.numerator < (1 << 63)):
        return None
    if not (0 < value.denominator < (1 << 63)):
        return None
    return value.numerator, value.denominator


def _materialize_i64_operand(operand, names: dict[str, str], i64_values: set[str], tmp_name: str, lines: list[str], temps: list[str]) -> str:
    name = _operand(operand, names)
    if operand.id not in i64_values:
        return name
    lines.append(f"  es_rat_t *{tmp_name} = NULL;")
    temps.append(tmp_name)
    cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
    lines.append(f"  if (!es_rat_create({name}, INT64_C(1), &{tmp_name})) {{ {cleanup} goto es_fail; }}")
    return tmp_name


def _function_ret_is_i64(function, i64_values: set[str]) -> bool:
    if function.return_type != "number":
        return False
    returns = [
        block.terminator.operands[0]
        for block in function.blocks
        if block.terminator.opcode == "return" and block.terminator.operands
    ]
    return bool(returns) and all(hasattr(op, "id") and op.id in i64_values for op in returns)


def _c11_module_signatures(module) -> dict[str, dict]:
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
                    if ins.opcode == "call" and ins.operands and getattr(ins.operands[0], "type", None) == "function":
                        cid = ins.operands[0].value
                        callee_fn = next((f for f in module.functions if f.id == cid), None)
                        if callee_fn is None:
                            continue
                        for idx, (arg_op, param) in enumerate(zip(ins.operands[1:], callee_fn.params)):
                            if idx in callee_i64_params.get(cid, ()) and arg_op.id not in caller_i64:
                                bucket = blocked_params.setdefault(cid, set())
                                if param.id not in bucket:
                                    bucket.add(param.id)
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
                    if ins.opcode == "call" and ins.operands and getattr(ins.operands[0], "type", None) == "function":
                        cid = ins.operands[0].value
                        if can_problem_map.get(cid, False):
                            can_problem_map[function.id] = True
                            changed = True
    sigs: dict[str, dict] = {}
    for function in module.functions:
        i64_values, verified, nonzero_divs = analyses[function.id]
        ret_is_i64 = _function_ret_is_i64(function, i64_values)
        is_entry = function.id == "main" and not function.params and function.return_type == "nothing"
        symbol = "es_main" if is_entry else f"es_fn_{_identifier(function.id)}"
        pattr_map = {pid: set(attrs) for pid, attrs in getattr(function, "param_attrs", ())}
        params = tuple((p.id, p.type, p.id in i64_values, "readonly" in pattr_map.get(p.id, ())) for p in function.params)
        sigs[function.id] = {
            "symbol": symbol,
            "is_entry": is_entry,
            "i64_values": i64_values,
            "verified": verified,
            "nonzero_divs": nonzero_divs,
            "ret_is_i64": ret_is_i64,
            "ret_type": function.return_type,
            "params": params,
            "can_problem": can_problem_map[function.id],
        }
    return sigs


def _c11_prototype(function, sig: dict) -> str:
    if sig["is_entry"]:
        return "static int es_main(void)"
    parts = [f"{_c_type(ptype, p_i64, p_ro)} es_arg_{idx}" for idx, (_pid, ptype, p_i64, p_ro) in enumerate(sig["params"])]
    if function.return_type != "nothing":
        parts.append(f"{_c_type(function.return_type, sig['ret_is_i64'])} *es_out")
    param_str = ", ".join(parts) if parts else "void"
    return f"static bool {sig['symbol']}({param_str})"


def _inline_places_text(problem: dict | None, problem_lines: tuple) -> str:
    if not problem:
        return ""
    line_id = problem.get("line", -1)
    places = []
    for lid in problem.get("inline_trace", ()):
        if 0 <= lid < len(problem_lines) and lid != line_id and problem_lines[lid].place:
            places.append(problem_lines[lid].place)
    return "\n".join(places)


def _c11_problem_call(problem: dict | None, fallback_msg: str, teachings: dict[str, str], problem_lines: tuple) -> str:
    if not problem:
        return f"fputs({_c_string(fallback_msg + chr(10))}, stderr); fflush(stderr);"
    lid = problem.get("line", -1)
    msg = problem.get("message") or fallback_msg
    hint = problem.get("hint", "")
    rule = teachings.get(problem.get("teach", ""), "")
    inline_places = _inline_places_text(problem, problem_lines)
    return f"es_report_problem({lid}, {_c_string(msg)}, {_c_string(hint)}, {_c_string(rule)}, {_c_string(inline_places)});"


def _emit_function(function, signatures: dict[str, dict], kind_layouts: dict, teachings: dict[str, str], problem_lines: tuple) -> list[str]:
    sig = signatures[function.id]
    is_entry = sig["is_entry"]
    constant_rationals = _constant_rationals(function)
    i64_values = sig["i64_values"]
    nonzero_divs = sig["nonzero_divs"]
    ret_is_i64 = sig["ret_is_i64"]
    param_ro = {pid: p_ro for pid, _ptype, _p_i64, p_ro in sig["params"]}
    values = {param.id: param for param in function.params}
    for block in function.blocks:
        for instruction in block.instructions + (block.terminator,):
            if instruction.result is not None:
                values[instruction.result.id] = instruction.result
            for operand in instruction.operands:
                if hasattr(operand, "id"):
                    values.setdefault(operand.id, operand)
            for _, operand in instruction.incoming:
                values.setdefault(operand.id, operand)
    names = {key: f"es_v_{index}_{_identifier(value.id)}" for index, (key, value) in enumerate(values.items())}
    phi_names = {}
    for block_index, block in enumerate(function.blocks):
        for phi_index, instruction in enumerate(ins for ins in block.instructions if ins.opcode == "phi"):
            if instruction.result is None:
                raise C11EmissionError("A phi instruction has no result")
            phi_names[instruction.result.id] = f"es_phi_{block_index}_{phi_index}"
    allocated_things: list[tuple[str, str]] = []
    lines = [f"{_c11_prototype(function, sig)} {{"]
    for value in values.values():
        is_i64 = value.id in i64_values
        is_ro = param_ro.get(value.id, False)
        lines.append(f"  {_c_type(value.type, is_i64, is_ro)} {names[value.id]} = {_initial(value.type, is_i64)};")
    for block in function.blocks:
        for instruction in block.instructions:
            if instruction.opcode == "phi":
                is_i64 = instruction.result.id in i64_values
                lines.append(f"  {_c_type(instruction.result.type, is_i64)} {phi_names[instruction.result.id]} = {_initial(instruction.result.type, is_i64)};")
    lines.extend(["  int es_status = 0;", "  int es_predecessor = -1;"])
    for idx, (pid, ptype, p_i64, _p_ro) in enumerate(sig["params"]):
        if not p_i64 and (_is_number(ptype) or _is_money(ptype)):
            lines.append(f"  if (!{_retain_function(ptype)}(es_arg_{idx}, &{names[pid]})) goto es_fail;")
        else:
            lines.append(f"  {names[pid]} = es_arg_{idx};")
    lines.append(f"  goto es_block_{0};")
    block_indices = {block.id: index for index, block in enumerate(function.blocks)}
    for index, block in enumerate(function.blocks):
        lines.append(f"es_block_{index}:")
        phis = [instruction for instruction in block.instructions if instruction.opcode == "phi"]
        if phis:
            if block.instructions[:len(phis)] != tuple(phis):
                raise C11EmissionError("Phi instructions must be at the start of a block")
            for instruction in phis:
                if not instruction.incoming:
                    raise C11EmissionError("C11 backend cannot emit a phi without incoming values")
                target_is_i64 = instruction.result.id in i64_values
                temporary = phi_names[instruction.result.id]
                lines.append("  {")
                for incoming_index, (predecessor, value) in enumerate(instruction.incoming):
                    if predecessor not in block_indices:
                        raise C11EmissionError(f"Unknown phi predecessor {predecessor!r}")
                    prefix = "if" if incoming_index == 0 else "else if"
                    incoming_name = _operand(value, names)
                    if target_is_i64:
                        statement = f"{temporary} = {incoming_name};"
                    elif _is_number(instruction.result.type) and value.id in i64_values:
                        statement = f"if (!es_rat_create({incoming_name}, INT64_C(1), &{temporary})) goto es_fail;"
                    elif _is_number(instruction.result.type) or _is_money(instruction.result.type):
                        statement = f"if (!{_retain_function(instruction.result.type)}({incoming_name}, &{temporary})) goto es_fail;"
                    else:
                        statement = f"{temporary} = {incoming_name};"
                    lines.append(f"  {prefix} (es_predecessor == {block_indices[predecessor]}) {{ {statement} }}")
                lines.append("  else goto es_fail;")
                lines.append("  }")
            for instruction in phis:
                target = _op_result(instruction, names)
                temporary = phi_names[instruction.result.id]
                target_is_i64 = instruction.result.id in i64_values
                if not target_is_i64 and (_is_number(instruction.result.type) or _is_money(instruction.result.type)):
                    lines.extend(_release_lines(target, type_name=instruction.result.type))
                lines.append(f"  {target} = {temporary};")
                if not target_is_i64 and (_is_number(instruction.result.type) or _is_money(instruction.result.type)):
                    lines.append(f"  {temporary} = NULL;")
        for instruction in block.instructions:
            if instruction.opcode == "phi":
                continue
            if instruction.opcode == "parallel_sum":
                if instruction.result is None or len(instruction.operands) != 4:
                    raise C11EmissionError("Malformed parallel_sum instruction")
                initial, count, delta, workers = instruction.operands
                if any(getattr(item, "type", None) != "i64" for item in (initial, count, delta, workers)):
                    raise C11EmissionError("parallel_sum requires verified i64 literals")
                target = _op_result(instruction, names)
                lines.append("  {")
                lines.append(f"  es_parallel_sum_context_t es_parallel_context_{instruction.result.id};")
                lines.append(f"  int64_t es_parallel_failed_{instruction.result.id} = -2;")
                lines.append(f"  int64_t es_parallel_delta_{instruction.result.id};")
                lines.append(f"  atomic_init(&es_parallel_context_{instruction.result.id}.sum, INT64_C(0));")
                lines.append(f"  es_parallel_context_{instruction.result.id}.term = {_i64_constant(delta.value)};")
                lines.append(f"  if (!es_parallel_for(INT64_C(0), {_i64_constant(count.value)}, {_i64_constant(workers.value)}, INT64_C(64), UINT64_C(0), es_native_parallel_sum_task, &es_parallel_context_{instruction.result.id}, &es_parallel_failed_{instruction.result.id}) || es_parallel_failed_{instruction.result.id} != -1) goto es_fail;")
                lines.append(f"  es_parallel_delta_{instruction.result.id} = atomic_load_explicit(&es_parallel_context_{instruction.result.id}.sum, memory_order_relaxed);")
                lines.extend(_release_lines(target, "    ", instruction.result.type))
                lines.append(f"  if (!es_rat_create({_i64_constant(initial.value)} + es_parallel_delta_{instruction.result.id}, INT64_C(1), &{target})) goto es_fail;")
                lines.append("  }")
                continue
            lines.append("  {")
            opcode = instruction.opcode
            if not set(instruction.effects).issubset({"io", "may_fail"}):
                raise C11EmissionError(f"C11 backend does not support effects {instruction.effects!r}")
            if opcode in {"const", "copy"}:
                if instruction.result is None or len(instruction.operands) != 1:
                    raise C11EmissionError(f"Malformed {opcode} instruction")
                target = _op_result(instruction, names)
                target_is_i64 = instruction.result.id in i64_values
                operand = instruction.operands[0]
                if opcode == "const":
                    if target_is_i64:
                        raw = operand.value if isinstance(operand.value, Fraction) else Fraction(operand.value)
                        lines.append(f"  {target} = {_i64_constant(raw.numerator)};")
                    elif _is_money(instruction.result.type):
                        literal_kind, *literal_parts = _money_literal(operand)
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        if literal_kind == "cents":
                            lines.append(f"  if (!es_money_create_cents(INT64_C({literal_parts[0]}), &{target})) goto es_fail;")
                        else:
                            numerator, denominator = literal_parts
                            lines.append(f"  if (!es_money_create_ratio(INT64_C({numerator}), INT64_C({denominator}), &{target})) goto es_fail;")
                    elif _is_number(instruction.result.type):
                        numerator, denominator = _literal(operand).split(", ")
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        lines.append(f"  if (!es_rat_create({_i64_constant(int(numerator))}, {_i64_constant(int(denominator))}, &{target})) goto es_fail;")
                    elif _is_boolean(instruction.result.type):
                        lines.append(f"  {target} = {_literal(operand)};")
                    elif instruction.result.type == "text":
                        lines.append(f"  {target} = {_literal(operand)};")
                    else:
                        raise C11EmissionError(f"Unsupported constant type {instruction.result.type!r}")
                else:
                    if target_is_i64:
                        lines.append(f"  {target} = {_operand(operand, names)};")
                    elif _is_number(instruction.result.type) and operand.id in i64_values:
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        lines.append(f"  if (!es_rat_create({_operand(operand, names)}, INT64_C(1), &{target})) goto es_fail;")
                    elif _is_number(instruction.result.type) or _is_money(instruction.result.type):
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        lines.append(f"  if (!{_retain_function(instruction.result.type)}({_operand(operand, names)}, &{target})) goto es_fail;")
                    else:
                        lines.append(f"  {target} = {_operand(operand, names)};")
            elif opcode in {"add", "sub", "mul", "div"}:
                if instruction.result is None or len(instruction.operands) != 2:
                    raise C11EmissionError(f"Malformed {opcode} instruction")
                left_op, right_op = instruction.operands
                target = _op_result(instruction, names)
                target_is_i64 = instruction.result.id in i64_values
                operand_types = tuple(operand.type for operand in instruction.operands)
                if _is_money(instruction.result.type):
                    temps = []
                    left = _operand(left_op, names)
                    right = _operand(right_op, names)
                    if opcode in {"add", "sub"} and operand_types == ("money", "money"):
                        function_name = "add" if opcode == "add" else "subtract"
                        call = f"es_money_{function_name}({left}, {right}, &{target})"
                    elif opcode == "mul" and operand_types in {
                        ("money", "number"), ("money", "percent"),
                        ("number", "money"), ("percent", "money"),
                    }:
                        money_value = left if operand_types[0] == "money" else right
                        factor_op = right_op if operand_types[0] == "money" else left_op
                        ratio = _i64_ratio(constant_rationals[factor_op.id]) if factor_op.id in constant_rationals else None
                        if ratio is not None:
                            numerator, denominator = ratio
                            call = f"es_money_scale({money_value}, INT64_C({numerator}), INT64_C({denominator}), &{target})"
                        else:
                            factor = _materialize_i64_operand(factor_op, names, i64_values, "es_tmp_factor", lines, temps)
                            call = f"es_money_scale_rational({money_value}, {factor}, &{target})"
                    elif opcode == "div" and operand_types[0] == "money" and operand_types[1] in {"number", "percent"}:
                        factor_op = right_op
                        ratio = _i64_ratio(constant_rationals[factor_op.id], invert=True) if factor_op.id in constant_rationals else None
                        if ratio is not None:
                            numerator, denominator = ratio
                            call = f"es_money_scale({left}, INT64_C({numerator}), INT64_C({denominator}), &{target})"
                        else:
                            factor = _materialize_i64_operand(factor_op, names, i64_values, "es_tmp_factor", lines, temps)
                            call = f"es_money_divide_rational({left}, {factor}, &{target})"
                    else:
                        raise C11EmissionError(f"C11 backend does not support money {opcode} with types {operand_types!r}")
                    lines.extend(_release_lines(target, "    ", instruction.result.type))
                    cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                    div_report = (
                        _c11_problem_call(instruction.problem, "I can't divide by zero.", teachings, problem_lines) + " "
                        if opcode == "div" and "may_fail" in instruction.effects else ""
                    )
                    if temps:
                        lines.append(f"  if (!{call}) {{ {cleanup} {div_report}goto es_fail; }}")
                        for t in temps:
                            lines.append(f"  es_rat_destroy({t});")
                    else:
                        if div_report:
                            lines.append(f"  if (!{call}) {{ {div_report}goto es_fail; }}")
                        else:
                            lines.append(f"  if (!{call}) goto es_fail;")
                elif _is_number(instruction.result.type):
                    if any(_is_money(type_name) for type_name in operand_types):
                        raise C11EmissionError(f"C11 backend does not support {opcode} between money and {instruction.result.type!r}")
                    if opcode in {"add", "sub", "mul"} and target_is_i64:
                        c_op = {"add": "+", "sub": "-", "mul": "*"}[opcode]
                        lines.append(f"  {target} = {_operand(left_op, names)} {c_op} {_operand(right_op, names)};")
                    elif opcode == "div" and instruction.result.id in nonzero_divs and left_op.id in i64_values and right_op.id in i64_values:
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        lines.append(f"  if (!es_rat_create({_operand(left_op, names)}, {_operand(right_op, names)}, &{target})) goto es_fail;")
                    else:
                        temps = []
                        left = _materialize_i64_operand(left_op, names, i64_values, "es_tmp_l", lines, temps)
                        right = _materialize_i64_operand(right_op, names, i64_values, "es_tmp_r", lines, temps)
                        function_name = {"add": "add", "sub": "subtract", "mul": "multiply", "div": "divide"}[opcode]
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        div_report = (
                            _c11_problem_call(instruction.problem, "I can't divide by zero.", teachings, problem_lines)
                            if opcode == "div" else ""
                        )
                        if temps:
                            cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                            if opcode == "div":
                                lines.append(f"  if (!es_rat_divide({left}, {right}, &{target})) {{ {cleanup} {div_report} goto es_fail; }}")
                            else:
                                lines.append(f"  if (!es_rat_{function_name}({left}, {right}, &{target})) {{ {cleanup} goto es_fail; }}")
                            for t in temps:
                                lines.append(f"  es_rat_destroy({t});")
                        else:
                            if opcode == "div":
                                lines.append(f"  if (!es_rat_divide({left}, {right}, &{target})) {{ {div_report} goto es_fail; }}")
                            else:
                                lines.append(f"  if (!es_rat_{function_name}({left}, {right}, &{target})) goto es_fail;")
                else:
                    raise C11EmissionError(f"C11 backend does not support arithmetic result type {instruction.result.type!r}")
            elif opcode in {"eq", "ne", "lt", "le", "gt", "ge"}:
                if instruction.result is None or len(instruction.operands) != 2:
                    raise C11EmissionError(f"Malformed {opcode} instruction")
                left_op, right_op = instruction.operands
                if _is_money(left_op.type):
                    if not _is_money(right_op.type):
                        raise C11EmissionError("C11 backend only compares money values with money values")
                    lines.append("  int64_t es_ordering;")
                    lines.append(f"  if (!es_money_compare({_operand(left_op, names)}, {_operand(right_op, names)}, &es_ordering)) goto es_fail;")
                    expression = {"eq": "es_ordering == 0", "ne": "es_ordering != 0", "lt": "es_ordering < 0", "le": "es_ordering <= 0", "gt": "es_ordering > 0", "ge": "es_ordering >= 0"}[opcode]
                    lines.append(f"  {_op_result(instruction, names)} = ({expression});")
                elif _is_number(left_op.type):
                    if left_op.id in i64_values and right_op.id in i64_values:
                        c_cmp = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}[opcode]
                        lines.append(f"  {_op_result(instruction, names)} = ({_operand(left_op, names)} {c_cmp} {_operand(right_op, names)});")
                    else:
                        temps = []
                        left = _materialize_i64_operand(left_op, names, i64_values, "es_tmp_l", lines, temps)
                        right = _materialize_i64_operand(right_op, names, i64_values, "es_tmp_r", lines, temps)
                        lines.append("  int64_t es_ordering;")
                        if temps:
                            cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                            lines.append(f"  if (!es_rat_compare({left}, {right}, &es_ordering)) {{ {cleanup} goto es_fail; }}")
                            for t in temps:
                                lines.append(f"  es_rat_destroy({t});")
                        else:
                            lines.append(f"  if (!es_rat_compare({left}, {right}, &es_ordering)) goto es_fail;")
                        expression = {"eq": "es_ordering == 0", "ne": "es_ordering != 0", "lt": "es_ordering < 0", "le": "es_ordering <= 0", "gt": "es_ordering > 0", "ge": "es_ordering >= 0"}[opcode]
                        lines.append(f"  {_op_result(instruction, names)} = ({expression});")
                elif _is_boolean(left_op.type):
                    if opcode not in {"eq", "ne"}:
                        raise C11EmissionError(f"C11 backend cannot order values of type {left_op.type!r}")
                    expression = f"{_operand(left_op, names)} {'==' if opcode == 'eq' else '!='} {_operand(right_op, names)}"
                    lines.append(f"  {_op_result(instruction, names)} = ({expression});")
                else:
                    raise C11EmissionError(f"C11 backend cannot compare {left_op.type!r}")
            elif opcode in {"and", "or", "not", "neg", "abs"}:
                if instruction.result is None:
                    raise C11EmissionError(f"Malformed {opcode} instruction")
                target = _op_result(instruction, names)
                target_is_i64 = instruction.result.id in i64_values
                if opcode in {"and", "or", "not"} and _is_boolean(instruction.result.type):
                    args = [_operand(item, names) for item in instruction.operands]
                    expression = "!" + args[0] if opcode == "not" else f"{args[0]} {'&&' if opcode == 'and' else '||'} {args[1]}"
                    lines.append(f"  {target} = ({expression});")
                elif opcode == "neg" and target_is_i64:
                    lines.append(f"  {target} = -{_operand(instruction.operands[0], names)};")
                elif opcode == "abs" and target_is_i64:
                    arg = _operand(instruction.operands[0], names)
                    lines.append(f"  {target} = ({arg} < INT64_C(0) ? -{arg} : {arg});")
                elif opcode == "neg" and _is_number(instruction.result.type):
                    temps = []
                    arg = _materialize_i64_operand(instruction.operands[0], names, i64_values, "es_tmp_arg", lines, temps)
                    lines.append("  es_rat_t *es_zero = NULL;")
                    lines.extend(_release_lines(target, "    "))
                    cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                    lines.append(f"  if (!es_rat_create(INT64_C(0), INT64_C(1), &es_zero) || !es_rat_subtract(es_zero, {arg}, &{target})) {{ es_rat_destroy(es_zero); {cleanup} goto es_fail; }}")
                    lines.append("  es_rat_destroy(es_zero);")
                    for t in temps:
                        lines.append(f"  es_rat_destroy({t});")
                elif opcode == "abs" and _is_number(instruction.result.type):
                    temps = []
                    arg = _materialize_i64_operand(instruction.operands[0], names, i64_values, "es_tmp_arg", lines, temps)
                    lines.append("  es_rat_t *es_zero = NULL;")
                    lines.append("  int64_t es_ordering = 0;")
                    lines.extend(_release_lines(target, "    "))
                    cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                    lines.append(f"  if (!es_rat_create(INT64_C(0), INT64_C(1), &es_zero) || !es_rat_compare({arg}, es_zero, &es_ordering)) {{ es_rat_destroy(es_zero); {cleanup} goto es_fail; }}")
                    lines.append(f"  if (es_ordering < 0) {{ if (!es_rat_subtract(es_zero, {arg}, &{target})) {{ es_rat_destroy(es_zero); {cleanup} goto es_fail; }} }}")
                    lines.append(f"  else {{ if (!es_rat_retain({arg}, &{target})) {{ es_rat_destroy(es_zero); {cleanup} goto es_fail; }} }}")
                    lines.append("  es_rat_destroy(es_zero);")
                    for t in temps:
                        lines.append(f"  es_rat_destroy({t});")
                elif opcode == "neg" and _is_money(instruction.result.type):
                    lines.extend(_release_lines(target, "    ", instruction.result.type))
                    lines.append(f"  if (!es_money_scale({_operand(instruction.operands[0], names)}, INT64_C(-1), INT64_C(1), &{target})) goto es_fail;")
                else:
                    raise C11EmissionError(f"C11 backend does not support {opcode!r} for {instruction.result.type!r}")
            elif opcode == "is_whole":
                if instruction.result is None or len(instruction.operands) != 1:
                    raise C11EmissionError("Malformed is_whole instruction")
                val_op = instruction.operands[0]
                target = _op_result(instruction, names)
                if val_op.id in i64_values:
                    lines.append(f"  {target} = true;")
                else:
                    lines.append(f"  {target} = es_rat_is_whole({_operand(val_op, names)});")
            elif opcode == "fail":
                prob = instruction.problem or {}
                lid = prob.get("line", -1)
                hint = prob.get("hint", "")
                rule = teachings.get(prob.get("teach", ""), "")
                inline_places = _inline_places_text(prob, problem_lines)
                if len(instruction.operands) == 1:
                    msg = instruction.operands[0].value
                    lines.append(
                        f"  es_report_problem({lid}, {_c_string(msg)}, {_c_string(hint)}, {_c_string(rule)}, {_c_string(inline_places)});"
                    )
                    lines.append("  goto es_fail;")
                elif len(instruction.operands) == 2:
                    val_op, suffix_lit = instruction.operands
                    prefix = prob.get("prefix", "")
                    if val_op.id in i64_values:
                        lines.append(
                            f"  es_report_problem_val_i64({lid}, {_c_string(prefix)}, {_operand(val_op, names)}, "
                            f"{_c_string(suffix_lit.value)}, {_c_string(hint)}, {_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    else:
                        lines.append(
                            f"  es_report_problem_val_rat({lid}, {_c_string(prefix)}, {_operand(val_op, names)}, "
                            f"{_c_string(suffix_lit.value)}, {_c_string(hint)}, {_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    lines.append("  goto es_fail;")
                elif len(instruction.operands) == 4:
                    thing_op, msg_lit, old_op, new_op = instruction.operands
                    prop_name = prob.get("prop", "")
                    thing_name_expr = f"{_operand(thing_op, names)}->es_name"
                    val_type = old_op.type
                    if old_op.id in i64_values and new_op.id in i64_values:
                        lines.append(
                            f"  es_report_problem_field({lid}, {_c_string(msg_lit.value)}, {thing_name_expr}, "
                            f"{_c_string(prop_name)}, 0, {_operand(old_op, names)}, NULL, {_operand(new_op, names)}, NULL, "
                            f"{_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    elif _is_number(val_type):
                        temps = []
                        old_r = _materialize_i64_operand(old_op, names, i64_values, "es_tmp_fo", lines, temps)
                        new_r = _materialize_i64_operand(new_op, names, i64_values, "es_tmp_fn", lines, temps)
                        lines.append(
                            f"  es_report_problem_field({lid}, {_c_string(msg_lit.value)}, {thing_name_expr}, "
                            f"{_c_string(prop_name)}, 1, 0, {old_r}, 0, {new_r}, "
                            f"{_c_string(rule)}, {_c_string(inline_places)});"
                        )
                        for t in temps:
                            lines.append(f"  es_rat_destroy({t});")
                    elif _is_money(val_type):
                        lines.append(
                            f"  es_report_problem_field({lid}, {_c_string(msg_lit.value)}, {thing_name_expr}, "
                            f"{_c_string(prop_name)}, 2, 0, {_operand(old_op, names)}, 0, {_operand(new_op, names)}, "
                            f"{_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    elif _is_boolean(val_type):
                        lines.append(
                            f"  es_report_problem_field({lid}, {_c_string(msg_lit.value)}, {thing_name_expr}, "
                            f"{_c_string(prop_name)}, 3, (int64_t)({_operand(old_op, names)} ? 1 : 0), NULL, "
                            f"(int64_t)({_operand(new_op, names)} ? 1 : 0), NULL, "
                            f"{_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    else:
                        lines.append(
                            f"  es_report_problem_field({lid}, {_c_string(msg_lit.value)}, {thing_name_expr}, "
                            f"{_c_string(prop_name)}, 4, 0, {_operand(old_op, names)}, 0, {_operand(new_op, names)}, "
                            f"{_c_string(rule)}, {_c_string(inline_places)});"
                        )
                    lines.append("  goto es_fail;")
                else:
                    raise C11EmissionError("Malformed fail instruction")
            elif opcode == "alloc_thing":
                kname = instruction.operands[0].value
                display_name = instruction.operands[1].value if len(instruction.operands) > 1 else ""
                sname = _kind_struct_name(kname)
                target = _op_result(instruction, names)
                lines.append(f"  {target} = ({sname} *)calloc(1, sizeof({sname}));")
                lines.append(f"  if ({target} == NULL) goto es_fail;")
                lines.append(f"  {target}->es_name = {_c_string(display_name)};")
                allocated_things.append((target, kname))
            elif opcode == "get_field":
                thing_op, field_lit, _perm_lit = instruction.operands
                kname = thing_kind_name(thing_op.type)
                layout = kind_layouts[kname]
                _idx, ftype, _is_perm, f_is_i64 = layout.field_map()[field_lit.value]
                target = _op_result(instruction, names)
                target_is_i64 = instruction.result.id in i64_values
                field_expr = f"{_operand(thing_op, names)}->f_{_identifier(field_lit.value)}"
                if f_is_i64 and target_is_i64:
                    lines.append(f"  {target} = {field_expr};")
                elif f_is_i64 and _is_number(ftype):
                    lines.extend(_release_lines(target, "    ", ftype))
                    lines.append(f"  if (!es_rat_create({field_expr}, INT64_C(1), &{target})) goto es_fail;")
                elif _is_number(ftype) or _is_money(ftype):
                    lines.extend(_release_lines(target, "    ", ftype))
                    lines.append(f"  if (!{_retain_function(ftype)}({field_expr}, &{target})) goto es_fail;")
                else:
                    lines.append(f"  {target} = {field_expr};")
            elif opcode == "set_field":
                thing_op, field_lit, val_op = instruction.operands
                kname = thing_kind_name(thing_op.type)
                layout = kind_layouts[kname]
                _idx, ftype, _is_perm, f_is_i64 = layout.field_map()[field_lit.value]
                field_expr = f"{_operand(thing_op, names)}->f_{_identifier(field_lit.value)}"
                if f_is_i64:
                    if val_op.id not in i64_values:
                        raise C11EmissionError(f"C11 set_field {kname}.{field_lit.value} requires i64 value")
                    lines.append(f"  {field_expr} = {_operand(val_op, names)};")
                elif _is_number(ftype) and val_op.id in i64_values:
                    lines.append(f"  es_rat_t *es_nf = NULL;")
                    lines.append(f"  if (!es_rat_create({_operand(val_op, names)}, INT64_C(1), &es_nf)) goto es_fail;")
                    lines.append(f"  if ({field_expr} != NULL) es_rat_destroy({field_expr});")
                    lines.append(f"  {field_expr} = es_nf;")
                elif _is_number(ftype) or _is_money(ftype):
                    lines.append(f"  {_c_type(ftype)} es_nf = NULL;")
                    lines.append(f"  if (!{_retain_function(ftype)}({_operand(val_op, names)}, &es_nf)) goto es_fail;")
                    lines.append(f"  if ({field_expr} != NULL) {_destroy_function(ftype)}({field_expr});")
                    lines.append(f"  {field_expr} = es_nf;")
                else:
                    lines.append(f"  {field_expr} = {_operand(val_op, names)};")
            elif opcode == "call":
                if not instruction.operands or getattr(instruction.operands[0], "type", None) != "function":
                    raise C11EmissionError("Malformed call instruction")
                callee_id = instruction.operands[0].value
                if callee_id not in signatures:
                    raise C11EmissionError(f"Unknown call target {callee_id!r}")
                callee_sig = signatures[callee_id]
                raw_args = instruction.operands[1:]
                temps = []
                c_args = []
                for arg_idx, (arg_op, (_pid, ptype, p_i64, _p_ro)) in enumerate(zip(raw_args, callee_sig["params"])):
                    if p_i64:
                        if arg_op.id not in i64_values:
                            raise C11EmissionError(f"C11 call to {callee_id!r} requires unboxed i64 argument")
                        c_args.append(_operand(arg_op, names))
                    elif _is_number(ptype) and arg_op.id in i64_values:
                        c_args.append(_materialize_i64_operand(arg_op, names, i64_values, f"es_tmp_arg_{arg_idx}", lines, temps))
                    else:
                        c_args.append(_operand(arg_op, names))
                cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                call_line = (instruction.problem or {}).get("call_line", -1) if callee_sig["can_problem"] else -1
                if call_line >= 0:
                    lines.append(f"  es_trace_push({call_line});")
                pop_stmt = "es_trace_pop(); " if call_line >= 0 else ""
                if instruction.result is not None:
                    target = _op_result(instruction, names)
                    target_is_i64 = instruction.result.id in i64_values
                    if callee_sig["ret_is_i64"] and not target_is_i64:
                        lines.append("  int64_t es_call_i64 = INT64_C(0);")
                        c_args.append("&es_call_i64")
                        call_expr = f"{callee_sig['symbol']}({', '.join(c_args)})"
                        lines.extend(_release_lines(target, "    ", instruction.result.type))
                        lines.append(f"  bool es_call_ok = {call_expr};")
                        if call_line >= 0:
                            lines.append("  es_trace_pop();")
                        if temps:
                            lines.append(f"  if (!es_call_ok || !es_rat_create(es_call_i64, INT64_C(1), &{target})) {{ {cleanup} goto es_fail; }}")
                        else:
                            lines.append(f"  if (!es_call_ok || !es_rat_create(es_call_i64, INT64_C(1), &{target})) goto es_fail;")
                    else:
                        if not target_is_i64 and (_is_number(instruction.result.type) or _is_money(instruction.result.type)):
                            lines.extend(_release_lines(target, "    ", instruction.result.type))
                        c_args.append(f"&{target}")
                        call_expr = f"{callee_sig['symbol']}({', '.join(c_args)})"
                        if temps:
                            lines.append(f"  if (!{call_expr}) {{ {pop_stmt}{cleanup} goto es_fail; }}")
                        else:
                            if pop_stmt:
                                lines.append(f"  if (!{call_expr}) {{ {pop_stmt}goto es_fail; }}")
                            else:
                                lines.append(f"  if (!{call_expr}) goto es_fail;")
                        if call_line >= 0:
                            lines.append("  es_trace_pop();")
                else:
                    call_expr = f"{callee_sig['symbol']}({', '.join(c_args)})"
                    if temps:
                        lines.append(f"  if (!{call_expr}) {{ {pop_stmt}{cleanup} goto es_fail; }}")
                    else:
                        if pop_stmt:
                            lines.append(f"  if (!{call_expr}) {{ {pop_stmt}goto es_fail; }}")
                        else:
                            lines.append(f"  if (!{call_expr}) goto es_fail;")
                    if call_line >= 0:
                        lines.append("  es_trace_pop();")
                for t in temps:
                    lines.append(f"  es_rat_destroy({t});")
            elif opcode == "output":
                if len(instruction.operands) != 1:
                    raise C11EmissionError("Malformed output instruction")
                operand = instruction.operands[0]
                value = _operand(operand, names)
                if _is_money(operand.type):
                    lines.extend([
                        "  int64_t es_required = 0;",
                        f"  es_money_format({value}, NULL, 0, &es_required);",
                        "  if (es_required <= 0) goto es_fail;",
                        "  char *es_buffer = (char *)malloc((size_t)es_required);",
                        "  if (es_buffer == NULL) goto es_fail;",
                        f"  if (!es_money_format({value}, es_buffer, es_required, &es_required)) {{ free(es_buffer); goto es_fail; }}",
                        "  if (puts(es_buffer) == EOF) { free(es_buffer); goto es_fail; }",
                        "  free(es_buffer);",
                    ])
                elif _is_number(operand.type):
                    temps = []
                    rat_val = _materialize_i64_operand(operand, names, i64_values, "es_tmp_out", lines, temps)
                    cleanup = " ".join(f"es_rat_destroy({t});" for t in temps)
                    fail_stmt = f"{{ {cleanup} goto es_fail; }}" if temps else "goto es_fail;"
                    lines.extend([
                        "  int64_t es_required = 0;",
                        f"  es_rat_format({rat_val}, NULL, 0, &es_required);",
                        f"  if (es_required <= 0) {fail_stmt}",
                        "  char *es_buffer = (char *)malloc((size_t)es_required);",
                        f"  if (es_buffer == NULL) {fail_stmt}",
                        f"  if (!es_rat_format({rat_val}, es_buffer, es_required, &es_required)) {{ free(es_buffer); {cleanup} goto es_fail; }}",
                        f"  if (puts(es_buffer) == EOF) {{ free(es_buffer); {cleanup} goto es_fail; }}",
                        "  free(es_buffer);",
                    ])
                    for t in temps:
                        lines.append(f"  es_rat_destroy({t});")
                elif _is_boolean(operand.type):
                    lines.append(f"  if (puts({value} ? \"yes\" : \"no\") == EOF) goto es_fail;")
                elif operand.type == "text":
                    lines.append(f"  if (puts({value}) == EOF) goto es_fail;")
                else:
                    raise C11EmissionError(f"C11 backend cannot output {operand.type!r}")
            else:
                raise C11EmissionError(f"C11 backend does not support instruction {opcode!r}")
            lines.append("  }")
        term = block.terminator
        if term.opcode == "jump":
            if len(term.operands) != 1:
                raise C11EmissionError("Malformed jump terminator")
            destination = term.operands[0].value
            lines.append(f"  es_predecessor = {index};")
            lines.append(f"  goto es_block_{_block_index(block_indices, destination)};")
        elif term.opcode == "branch":
            if len(term.operands) != 3:
                raise C11EmissionError("Malformed branch terminator")
            condition, yes, no = term.operands
            lines.append(f"  es_predecessor = {index};")
            lines.append(f"  if ({_operand(condition, names)}) goto es_block_{_block_index(block_indices, yes.value)};")
            lines.append(f"  goto es_block_{_block_index(block_indices, no.value)};")
        elif term.opcode == "return":
            if function.return_type == "nothing":
                if term.operands:
                    raise C11EmissionError("Void function cannot return a value")
                lines.append("  goto es_done;")
            else:
                if len(term.operands) != 1:
                    raise C11EmissionError("Malformed return terminator")
                ret_op = term.operands[0]
                if ret_is_i64:
                    lines.append(f"  *es_out = {_operand(ret_op, names)};")
                elif _is_number(function.return_type) and ret_op.id in i64_values:
                    lines.append(f"  if (!es_rat_create({_operand(ret_op, names)}, INT64_C(1), es_out)) goto es_fail;")
                elif _is_number(function.return_type) or _is_money(function.return_type):
                    lines.append(f"  if (!{_retain_function(function.return_type)}({_operand(ret_op, names)}, es_out)) goto es_fail;")
                else:
                    lines.append(f"  *es_out = {_operand(ret_op, names)};")
                lines.append("  goto es_done;")
        else:
            raise C11EmissionError(f"Unsupported terminator {term.opcode!r}")
    lines.extend(["es_fail:", "  es_status = 1;", "es_done:"])
    owned_slots = [
        (names[value.id], value.type)
        for value in values.values()
        if value.id not in i64_values and (_is_number(value.type) or _is_money(value.type))
    ]
    owned_slots.extend(
        (phi_names[instruction.result.id], instruction.result.type)
        for block in function.blocks
        for instruction in block.instructions
        if instruction.opcode == "phi"
        and instruction.result.id not in i64_values
        and (_is_number(instruction.result.type) or _is_money(instruction.result.type))
    )
    for name, type_name in owned_slots:
        lines.extend(_release_lines(name, type_name=type_name))
    for thing_var, kname in allocated_things:
        layout = kind_layouts[kname]
        lines.append(f"  if ({thing_var} != NULL) {{")
        for fname, ftype, _is_perm, f_is_i64 in layout.fields:
            if not f_is_i64 and (_is_number(ftype) or _is_money(ftype)):
                lines.append(f"    if ({thing_var}->f_{_identifier(fname)} != NULL) {_destroy_function(ftype)}({thing_var}->f_{_identifier(fname)});")
        lines.append(f"    free({thing_var});")
        lines.append("  }")
    if is_entry:
        lines.extend(["  if (fflush(stdout) == EOF) es_status = 1;", "  return es_status;", "}"])
    else:
        lines.extend(["  return es_status == 0;", "}"])
    return lines


def _initial(type_name: str, is_i64: bool = False) -> str:
    if is_i64:
        return "INT64_C(0)"
    if is_thing_type(type_name):
        return "NULL"
    if _is_number(type_name) or _is_money(type_name):
        return "NULL"
    if _is_boolean(type_name):
        return "false"
    if type_name == "text":
        return "NULL"
    raise C11EmissionError(f"C11 backend does not support the {type_name!r} type")


def _block_index(indices: dict[str, int], block_id: str) -> int:
    try:
        return indices[block_id]
    except KeyError as error:
        raise C11EmissionError(f"Unknown block {block_id!r}") from error


def emit_c11(module) -> str:
    verify_module(module)
    signatures = _c11_module_signatures(module)
    lines = [
        "#include <stdbool.h>",
        "#include <stdint.h>",
        "#include <stdio.h>",
        "#include <stdlib.h>",
        "#include <string.h>",
        "typedef struct es_rat es_rat_t;",
        "typedef struct es_money es_money_t;",
        "bool es_rat_create(int64_t numerator, int64_t denominator, es_rat_t **out);",
        "bool es_rat_retain(const es_rat_t *value, es_rat_t **out);",
        "bool es_rat_add(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);",
        "bool es_rat_subtract(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);",
        "bool es_rat_multiply(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);",
        "bool es_rat_divide(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);",
        "bool es_rat_compare(const es_rat_t *a, const es_rat_t *b, int64_t *ordering);",
        "bool es_rat_format(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required);",
        "bool es_rat_small(const es_rat_t *value, int64_t *numerator, int64_t *denominator);",
        "bool es_rat_floor(const es_rat_t *value, es_rat_t **out);",
        "void es_rat_destroy(es_rat_t *value);",
        "bool es_money_create_cents(int64_t cents, es_money_t **out);",
        "bool es_money_create_ratio(int64_t numerator, int64_t denominator, es_money_t **out);",
        "bool es_money_retain(const es_money_t *value, es_money_t **out);",
        "bool es_money_add(const es_money_t *a, const es_money_t *b, es_money_t **out);",
        "bool es_money_subtract(const es_money_t *a, const es_money_t *b, es_money_t **out);",
        "bool es_money_scale(const es_money_t *value, int64_t numerator, int64_t denominator, es_money_t **out);",
        "bool es_money_scale_rational(const es_money_t *value, const es_rat_t *factor, es_money_t **out);",
        "bool es_money_divide_rational(const es_money_t *value, const es_rat_t *divisor, es_money_t **out);",
        "bool es_money_compare(const es_money_t *a, const es_money_t *b, int64_t *ordering);",
        "bool es_money_format(const es_money_t *value, char *buffer, int64_t capacity, int64_t *required);",
        "void es_money_destroy(es_money_t *value);",
    ]
    needs_is_whole = any(
        ins.opcode == "is_whole"
        for fn in module.functions
        for block in fn.blocks
        for ins in block.instructions
    )
    if needs_is_whole:
        lines.extend([
            "static bool es_rat_is_whole(const es_rat_t *value) {",
            "  int64_t num = 0, den = 0;",
            "  if (es_rat_small(value, &num, &den)) return den == 1;",
            "  es_rat_t *fl = NULL;",
            "  int64_t ord = 1;",
            "  if (!es_rat_floor(value, &fl)) return false;",
            "  bool ok = es_rat_compare(value, fl, &ord);",
            "  es_rat_destroy(fl);",
            "  return ok && ord == 0;",
            "}",
        ])
    has_problem_code = any(sig["can_problem"] for sig in signatures.values())
    problem_lines = tuple(getattr(module, "problem_lines", ()))
    teachings = dict(getattr(module, "problem_teachings", ()))
    if has_problem_code:
        has_rat_runtime = any(
            v.type in {"number", "percent", "money"}
            for fn in module.functions
            for v in (
                *fn.params,
                *(ins.result for blk in fn.blocks for ins in blk.instructions if ins.result is not None),
            )
        )
        has_money_runtime = any(
            v.type == "money"
            for fn in module.functions
            for v in (
                *fn.params,
                *(ins.result for blk in fn.blocks for ins in blk.instructions if ins.result is not None),
            )
        )
        lines.append("typedef struct { const char *head; const char *place; const char *after; } es_problem_line_t;")
        if problem_lines:
            lines.append("static const es_problem_line_t es_problem_lines[] = {")
            for pl in problem_lines:
                lines.append(f"  {{{_c_string(pl.head)}, {_c_string(pl.place)}, {_c_string(pl.after)}}},")
            lines.append("};")
        else:
            lines.append('static const es_problem_line_t es_problem_lines[] = {{"", "", ""}};')
        lines.extend([
            f"static const int32_t es_problem_line_count = {len(problem_lines)};",
            "static int32_t es_trace_stack[64];",
            "static int32_t es_trace_depth = 0;",
            "static void es_trace_push(int32_t lid) { if (es_trace_depth < 64) es_trace_stack[es_trace_depth] = lid; es_trace_depth++; }",
            "static void es_trace_pop(void) { if (es_trace_depth > 0) es_trace_depth--; }",
            "static void es_fmt_i64_commas(int64_t val, char *out, size_t cap) {",
            "  char raw[32];",
            "  uint64_t mag = val < 0 ? (uint64_t)(-(val + 1)) + 1u : (uint64_t)val;",
            "  int n = 0;",
            "  do { raw[n++] = (char)('0' + (mag % 10u)); mag /= 10u; } while (mag > 0);",
            "  size_t pos = 0;",
            "  if (val < 0 && pos + 1 < cap) out[pos++] = '-';",
            "  for (int i = n - 1; i >= 0 && pos + 1 < cap; i--) {",
            "    out[pos++] = raw[i];",
            "    if (i > 0 && (i % 3) == 0 && pos + 1 < cap) out[pos++] = ',';",
            "  }",
            "  out[pos] = '\\0';",
            "}",
            "static void es_report_problem(int32_t lid, const char *msg, const char *hint, const char *rule, const char *inline_places) {",
            "  fflush(stdout);",
            "  if (lid >= 0 && lid < es_problem_line_count && es_problem_lines[lid].head[0]) {",
            "    fprintf(stderr, \"\\n%s\\n\\n  %s\\n\", es_problem_lines[lid].head, msg ? msg : \"\");",
            "  } else {",
            "    fprintf(stderr, \"%s\\n\", msg ? msg : \"\");",
            "    fflush(stderr);",
            "    return;",
            "  }",
            "  if (hint && hint[0]) {",
            "    const char *from = hint;",
            "    while (from) {",
            "      const char *end = strchr(from, '\\n');",
            "      fprintf(stderr, \"  %.*s\\n\", (int)(end ? (size_t)(end - from) : strlen(from)), from);",
            "      from = end ? end + 1 : NULL;",
            "    }",
            "  }",
            "  int32_t printed = 0;",
            "  if (inline_places && inline_places[0]) {",
            "    const char *from = inline_places;",
            "    while (from && printed < 5) {",
            "      const char *end = strchr(from, '\\n');",
            "      size_t len = end ? (size_t)(end - from) : strlen(from);",
            "      if (len > 0) { fprintf(stderr, \"  (while doing %.*s)\\n\", (int)len, from); printed++; }",
            "      from = end ? end + 1 : NULL;",
            "    }",
            "  }",
            "  int32_t top = es_trace_depth < 64 ? es_trace_depth : 64;",
            "  for (int32_t i = top - 1; i >= 0 && printed < 5; i--) {",
            "    int32_t tlid = es_trace_stack[i];",
            "    if (tlid >= 0 && tlid < es_problem_line_count && tlid != lid && es_problem_lines[tlid].place[0]) {",
            "      fprintf(stderr, \"  (while doing %s)\\n\", es_problem_lines[tlid].place);",
            "      printed++;",
            "    }",
            "  }",
            "  fputs(es_problem_lines[lid].after, stderr);",
            "  if (rule && rule[0]) fprintf(stderr, \"%s\\n\", rule);",
            "  fflush(stderr);",
            "}",
            "static void es_report_problem_val_i64(int32_t lid, const char *prefix, int64_t val, const char *suffix, const char *hint, const char *rule, const char *inline_places) {",
            "  char numbuf[48];",
            "  es_fmt_i64_commas(val, numbuf, sizeof(numbuf));",
            "  size_t need = strlen(prefix ? prefix : \"\") + strlen(numbuf) + strlen(suffix ? suffix : \"\") + 1;",
            "  char *buf = (char *)malloc(need);",
            "  if (buf != NULL) {",
            "    snprintf(buf, need, \"%s%s%s\", prefix ? prefix : \"\", numbuf, suffix ? suffix : \"\");",
            "    es_report_problem(lid, buf, hint, rule, inline_places);",
            "    free(buf);",
            "  }",
            "}",
            "static char *es_dup_fmt_value(int32_t kind, int64_t iv, const void *pv) {",
            "  if (kind == 0) { char *b = (char *)malloc(48); if (b) es_fmt_i64_commas(iv, b, 48); return b; }",
            "  if (kind == 3) { const char *s = iv ? \"yes\" : \"no\"; char *b = (char *)malloc(4); if (b) strcpy(b, s); return b; }",
            "  if (kind == 4) { const char *s = pv ? (const char *)pv : \"\"; char *b = (char *)malloc(strlen(s) + 1); if (b) strcpy(b, s); return b; }",
        ])
        if has_rat_runtime:
            lines.extend([
                "  if (kind == 1 && pv != NULL) {",
                "    int64_t req = 0; es_rat_format((const es_rat_t *)pv, NULL, 0, &req);",
                "    if (req > 0) { char *b = (char *)malloc((size_t)req); if (b && es_rat_format((const es_rat_t *)pv, b, req, &req)) return b; free(b); }",
                "  }",
            ])
        if has_money_runtime:
            lines.extend([
                "  if (kind == 2 && pv != NULL) {",
                "    int64_t req = 0; es_money_format((const es_money_t *)pv, NULL, 0, &req);",
                "    if (req > 0) { char *b = (char *)malloc((size_t)req); if (b && es_money_format((const es_money_t *)pv, b, req, &req)) return b; free(b); }",
                "  }",
            ])
        lines.extend([
            "  char *b = (char *)malloc(1); if (b) b[0] = '\\0'; return b;",
            "}",
            "static void es_report_problem_val_rat(int32_t lid, const char *prefix, const es_rat_t *val, const char *suffix, const char *hint, const char *rule, const char *inline_places) {",
            "  char *vstr = es_dup_fmt_value(1, 0, val);",
            "  size_t need = strlen(prefix ? prefix : \"\") + strlen(vstr ? vstr : \"\") + strlen(suffix ? suffix : \"\") + 1;",
            "  char *buf = (char *)malloc(need);",
            "  if (buf != NULL) {",
            "    snprintf(buf, need, \"%s%s%s\", prefix ? prefix : \"\", vstr ? vstr : \"\", suffix ? suffix : \"\");",
            "    es_report_problem(lid, buf, hint, rule, inline_places);",
            "    free(buf);",
            "  }",
            "  free(vstr);",
            "}",
            "static void es_report_problem_field(int32_t lid, const char *msg, const char *tname, const char *prop, int32_t kind, int64_t o_i64, const void *o_ptr, int64_t n_i64, const void *n_ptr, const char *rule, const char *inline_places) {",
            "  char *os = es_dup_fmt_value(kind, o_i64, o_ptr);",
            "  char *ns = es_dup_fmt_value(kind, n_i64, n_ptr);",
            "  const char *tn = tname ? tname : \"\";",
            "  const char *pn = prop ? prop : \"\";",
            "  size_t need = strlen(tn) + strlen(pn) + strlen(os ? os : \"\") + strlen(ns ? ns : \"\") + 40;",
            "  char *hbuf = (char *)malloc(need);",
            "  if (hbuf != NULL) {",
            "    snprintf(hbuf, need, \"(%s's %s is %s and would become %s.)\", tn, pn, os ? os : \"\", ns ? ns : \"\");",
            "    es_report_problem(lid, msg, hbuf, rule, inline_places);",
            "    free(hbuf);",
            "  }",
            "  free(os);",
            "  free(ns);",
            "}",
            "(void)es_trace_push; (void)es_trace_pop; (void)es_report_problem_val_i64; (void)es_report_problem_val_rat; (void)es_report_problem_field;",
        ])
        lines.pop()
    if any(ins.opcode == "parallel_sum" for fn in module.functions for block in fn.blocks for ins in block.instructions):
        lines.extend([
            "#include <stdatomic.h>",
            "typedef struct { _Atomic int64_t sum; int64_t term; } es_parallel_sum_context_t;",
            "typedef int (*es_parallel_task_fn)(int64_t, uint64_t, void *);",
            "bool es_parallel_for(int64_t, int64_t, int64_t, int64_t, uint64_t, es_parallel_task_fn, void *, int64_t *);",
            "static int es_native_parallel_sum_task(int64_t index, uint64_t seed, void *opaque) {",
            "  es_parallel_sum_context_t *context = (es_parallel_sum_context_t *)opaque;",
            "  (void)index;",
            "  (void)seed;",
            "  atomic_fetch_add_explicit(&context->sum, context->term, memory_order_relaxed);",
            "  return 0;",
            "}",
        ])
    kind_layouts = {k.name: k for k in getattr(module, "kinds", ())}
    for layout in getattr(module, "kinds", ()):
        field_decls = " ".join(
            f"{_c_type(ftype, f_is_i64)} f_{_identifier(fname)};"
            for fname, ftype, _is_perm, f_is_i64 in layout.fields
        )
        lines.append(f"typedef struct {{ {field_decls} const char *es_name; }} {_kind_struct_name(layout.name)};")
    for function in module.functions:
        lines.append(_c11_prototype(function, signatures[function.id]) + ";")
    for function in module.functions:
        lines.extend(_emit_function(function, signatures, kind_layouts, teachings, problem_lines))
    if any(signatures[fn.id]["is_entry"] for fn in module.functions):
        lines.extend(["int main(void) {", "  return es_main();", "}"])
    return "\n".join(lines) + "\n"
