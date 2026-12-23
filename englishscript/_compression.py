from __future__ import annotations

from collections import deque
from dataclasses import dataclass, fields as dc_fields, is_dataclass
from fractions import Fraction
import re

from . import EnglishError, compile_source
from ._closed_policy import DEFAULT, REFUSAL
from .prover import (
    SAbs,
    SAdj,
    SAssign,
    SAsk,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCall,
    SCmp,
    SConst,
    SCreate,
    SDrawChance,
    SDrawInt,
    SFail,
    SField,
    SIf,
    SIn,
    SIsKind,
    SIsNone,
    SJudge,
    SLoop,
    SMinMax,
    SMutate,
    SNeg,
    SNot,
    SOrElse,
    SPick,
    SPromise,
    SRemove,
    SReturn,
    SSeedRandom,
    SSetAdj,
    SShuffle,
    SUnknown,
    SVar,
    SWhether,
    SWorkout,
    Verifier,
    _CantTell,
)


_RULES = (
    "x + 0 = x", "0 + x = x", "x - 0 = x", "x * 1 = x", "1 * x = x",
)

_SKIP_WALK_TYPES = frozenset({
    "Proc", "Workout", "Line", "Kind", "ChoiceSet", "Unit", "Param", "Refinement", "ClosedPolicy",
})

_IMPURE_NODES = (
    SUnknown, SCall, SJudge, SAsk, SLoop, SFail, SCreate, SRemove,
    SMutate, SSetAdj, SSeedRandom, SDrawInt, SDrawChance, SPick, SShuffle, SWorkout,
)


@dataclass(frozen=True)
class _ReturnNode:
    step: SReturn
    line: object


@dataclass(frozen=True)
class _IfNode:
    branches: tuple
    else_node: object
    first_line: int
    last_line: int
    indent: str
    single_flat: bool = False


def _iter_nodes(root):
    stack = [root]
    visited = set()
    while stack:
        node = stack.pop()
        if node is None:
            continue
        nid = id(node)
        if nid in visited:
            continue
        if isinstance(node, (tuple, list, set, frozenset)):
            visited.add(nid)
            stack.extend(node)
            continue
        if isinstance(node, dict):
            visited.add(nid)
            stack.extend(node.values())
            continue
        if is_dataclass(node):
            if type(node).__name__ in _SKIP_WALK_TYPES:
                continue
            visited.add(nid)
            yield node
            for field in dc_fields(node):
                stack.append(getattr(node, field.name))


def _term_key(node):
    if isinstance(node, SVar):
        return ("var", node.slot, node.name, node.type_)
    if isinstance(node, SConst):
        return ("const", node.value, node.type_)
    if isinstance(node, SBin):
        return (node.op, _term_key(node.left), _term_key(node.right), node.type_)
    raise TypeError("outside the exact arithmetic fragment")


def _expr_key(node):
    if isinstance(node, SVar):
        return ("var", node.slot, node.name, node.type_)
    if isinstance(node, SConst):
        return ("const", type(node.value).__name__, node.value, node.type_)
    if isinstance(node, SField):
        return ("field", _expr_key(node.target), node.prop, node.type_)
    if isinstance(node, SAdj):
        return ("adj", _expr_key(node.target), node.adj, node.kind)
    if isinstance(node, SBin):
        return ("bin", node.op, _expr_key(node.left), _expr_key(node.right), node.type_)
    if isinstance(node, SNeg):
        return ("neg", _expr_key(node.inner), node.type_)
    if isinstance(node, SAbs):
        return ("abs", _expr_key(node.inner), node.type_)
    if isinstance(node, SMinMax):
        return ("minmax", node.op, _expr_key(node.left), _expr_key(node.right), node.type_)
    if isinstance(node, SCmp):
        return ("cmp", node.op, _expr_key(node.left), _expr_key(node.right))
    if isinstance(node, SBetween):
        return ("between", _expr_key(node.val), _expr_key(node.lo), _expr_key(node.hi))
    if isinstance(node, SIn):
        return ("in", _expr_key(node.val), tuple(_expr_key(opt) for opt in node.options))
    if isinstance(node, SBool):
        return ("bool", node.op, tuple(_expr_key(part) for part in node.parts))
    if isinstance(node, SNot):
        return ("not", _expr_key(node.inner))
    if isinstance(node, SIsNone):
        return ("isnone", _expr_key(node.target))
    if isinstance(node, SIsKind):
        return ("iskind", _expr_key(node.target), node.kind)
    if isinstance(node, SWhether):
        return ("whether", _expr_key(node.cond))
    if isinstance(node, SOrElse):
        return ("orelse", _expr_key(node.left), _expr_key(node.right), node.type_)
    raise TypeError("outside the pure comparable expression fragment")


def _nodes_equal(left, right):
    if left is None or right is None:
        return left is right
    if isinstance(left, _ReturnNode) and isinstance(right, _ReturnNode):
        try:
            return _expr_key(left.step.expr) == _expr_key(right.step.expr)
        except TypeError:
            return False
    if isinstance(left, _IfNode) and isinstance(right, _IfNode):
        if len(left.branches) != len(right.branches):
            return False
        for (lcond, _, lbody), (rcond, _, rbody) in zip(left.branches, right.branches):
            try:
                if _expr_key(lcond) != _expr_key(rcond):
                    return False
            except TypeError:
                return False
            if not _nodes_equal(lbody, rbody):
                return False
        return _nodes_equal(left.else_node, right.else_node)
    return False


def _term_size(node):
    if isinstance(node, SBin):
        return 1 + _term_size(node.left) + _term_size(node.right)
    return 1


def _is_number_leaf(node):
    return ((isinstance(node, SVar) and node.type_ == "number") or
            (isinstance(node, SConst) and node.type_ == "number" and
             isinstance(node.value, (int, Fraction)) and
             Fraction(node.value).denominator == 1))


def _supported_tree(node, parameter_slots):
    if isinstance(node, SVar):
        return node.type_ == "number" and node.slot in parameter_slots
    if isinstance(node, SConst):
        return _is_number_leaf(node)
    if isinstance(node, SBin):
        return (node.type_ == "number" and node.op in {"+", "-", "*"} and
                _supported_tree(node.left, parameter_slots) and
                _supported_tree(node.right, parameter_slots))
    return False


def _rewrite_once(node):
    if not isinstance(node, SBin) or node.type_ != "number":
        return
    for side in ("left", "right"):
        child = getattr(node, side)
        for replacement in _rewrite_once(child) or ():
            yield SBin(node.op,
                       replacement if side == "left" else node.left,
                       replacement if side == "right" else node.right,
                       node.type_)
    left, right = node.left, node.right
    left_zero = isinstance(left, SConst) and left.value == 0 and left.type_ == "number"
    right_zero = isinstance(right, SConst) and right.value == 0 and right.type_ == "number"
    left_one = isinstance(left, SConst) and left.value == 1 and left.type_ == "number"
    right_one = isinstance(right, SConst) and right.value == 1 and right.type_ == "number"
    if node.op == "+":
        if right_zero and _is_number_leaf(left):
            yield left
        if left_zero and _is_number_leaf(right):
            yield right
    elif node.op == "-" and right_zero and _is_number_leaf(left):
        yield left
    elif node.op == "*":
        if right_one and _is_number_leaf(left):
            yield left
        if left_one and _is_number_leaf(right):
            yield right


def _bounded_equivalents(root, budget):
    seen = {_term_key(root): root}
    todo = deque([root])
    truncated = False
    while todo:
        current = todo.popleft()
        for nxt in _rewrite_once(current) or ():
            key = _term_key(nxt)
            if key in seen:
                continue
            if len(seen) >= budget:
                truncated = True
                todo.clear()
                break
            seen[key] = nxt
            todo.append(nxt)
    ordered = sorted(seen.values(), key=lambda item: (_term_size(item), repr(_term_key(item))))
    return ordered, truncated


def _render(node):
    if isinstance(node, SVar):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", node.name):
            return "the " + node.name
        return node.name
    if isinstance(node, SConst):
        value = Fraction(node.value)
        if value.denominator != 1:
            raise ValueError("fractional literals are outside the renderable subset")
        return str(value.numerator)
    if isinstance(node, SBin) and node.op in {"+", "-", "*"}:
        return f"({_render(node.left)} {node.op} {_render(node.right)})"
    raise ValueError("outside the renderable exact arithmetic subset")


def _line_ending(line_text):
    if line_text.endswith("\r\n"):
        return "\r\n"
    if line_text.endswith(("\n", "\r")):
        return line_text[-1]
    return ""


def _replace_answer_line(source, line_number, rendered):
    lines = source.splitlines(keepends=True)
    index = line_number - 1
    if index < 0 or index >= len(lines):
        raise ValueError("return line is outside source")
    original = lines[index]
    ending = _line_ending(original)
    body = original[:-len(ending)] if ending else original
    match = re.match(r"^(\s*The answer is\s+)(.*)$", body, re.IGNORECASE)
    if not match:
        raise ValueError("return line is not a plain 'The answer is' statement")
    prefix, remainder = match.groups()
    tail = re.match(r"^(.*?)(\.\s*(?:#.*)?)$", remainder)
    if not tail:
        raise ValueError("return line has no final sentence period")
    suffix = tail.group(2)
    lines[index] = prefix + rendered + suffix + ending
    return "".join(lines)


def _eligible(workout, main_unit):
    if workout.unit is not main_unit:
        return "definition is not in the main source file"
    if workout.type != "number":
        return "result is not a number"
    if workout.asks:
        return "definition asks a model"
    if any(getattr(param, "type", None) != "number" for param in workout.params):
        return "every role must have type number"
    if len(workout.sym_body) != 1 or not isinstance(workout.sym_body[0], SReturn):
        return "body is not exactly one returning statement"
    answer = workout.sym_body[0]
    parameter_slots = {param.name for param in workout.params}
    if not _supported_tree(answer.expr, parameter_slots):
        return "return expression is outside the bounded arithmetic subset"
    try:
        _term_key(answer.expr)
        _render(answer.expr)
    except (TypeError, ValueError, ZeroDivisionError):
        return "return expression is outside the bounded arithmetic subset"
    if answer.is_stop:
        return "return is a stop rather than a value"
    return None


def _is_pure_workout(workout, main_unit):
    if workout.unit is not main_unit:
        return False, "definition is not in the main source file"
    if workout.asks:
        return False, "definition asks a model"
    if (getattr(workout, "direct_effects", None) or getattr(workout, "actual_effects", None) or
            getattr(workout, "direct_asks_user", None) is not None or
            getattr(workout, "direct_reads_external", None) is not None or
            getattr(workout, "actual_reads_external", None) is not None or
            getattr(workout, "written_globals_set", None)):
        return False, "definition has external effects or writes outside state"
    effects = getattr(workout, "effects", None)
    if effects is not None and getattr(effects, "changes", None):
        return False, "definition changes outside state"
    return True, None


def _expr_is_pure(node):
    if node is None:
        return False
    for item in _iter_nodes(node):
        if isinstance(item, _IMPURE_NODES):
            return False
    return True


def _collect_read_slots(node):
    return {item.slot for item in _iter_nodes(node) if isinstance(item, SVar)}


def _is_let_step(step):
    if not isinstance(step, SAssign) or step.target_kind != "var":
        return False
    line = getattr(step, "line", None)
    if line is None or line.children or line.number != line.end_number or not line.tokens:
        return False
    return line.tokens[0].is_word("let")


def _extract_if_condition(line):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    if not toks:
        return None
    if toks[0].is_word("if"):
        cond_tokens = toks[1:]
    elif len(toks) >= 2 and toks[0].is_word("otherwise") and toks[1].is_word("if"):
        cond_tokens = toks[2:]
    else:
        return None
    if not cond_tokens:
        return None
    raw = line.text
    start_col = cond_tokens[0].col
    colon_idx = raw.rfind(":")
    if colon_idx <= start_col:
        return None
    cond_text = raw[start_col:colon_idx].strip()
    return cond_text, cond_tokens, raw, start_col, colon_idx


def _extract_policy_condition(line):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    if len(toks) < 6:
        return None
    if toks[0].is_word("unless"):
        return None
    if toks[0].is_word("if"):
        cond_start = 1
    elif (len(toks) >= 4 and toks[0].is_word("however") and
          toks[1].is_punct(",") and toks[2].is_word("if")):
        cond_start = 3
    else:
        return None
    answer_idx = None
    for idx in range(len(toks) - 2):
        if toks[idx].is_word("the") and toks[idx + 1].is_word("answer") and toks[idx + 2].is_word("is"):
            answer_idx = idx
            break
    if answer_idx is None:
        return None
    sep_idx = None
    for idx in range(answer_idx - 1, cond_start - 1, -1):
        if toks[idx].is_punct(","):
            sep_idx = idx
            break
    if sep_idx is None or sep_idx <= cond_start:
        return None
    cond_tokens = toks[cond_start:sep_idx]
    raw = line.text
    start_col = cond_tokens[0].col
    end_col = toks[sep_idx].col
    if end_col <= start_col:
        return None
    cond_text = raw[start_col:end_col].strip()
    return cond_text, cond_tokens, raw, start_col, end_col


def _split_boolean_clauses(cond_tokens, op_word, raw_text, end_col):
    depth = 0
    between_depths = []
    split_positions = []
    for index, tok in enumerate(cond_tokens):
        if tok.is_punct("("):
            depth += 1
        elif tok.is_punct(")"):
            depth = max(0, depth - 1)
        elif tok.is_word("between"):
            between_depths.append(depth)
        elif tok.is_word("and") and between_depths and between_depths[-1] == depth:
            between_depths.pop()
        elif depth == 0 and tok.is_word(op_word):
            if op_word == "and" and index > 0 and cond_tokens[index - 1].is_word("both"):
                return None
            split_positions.append(index)
    if not split_positions:
        return None
    parts = []
    start_idx = 0
    for pos in split_positions:
        if pos <= start_idx:
            return None
        left_col = cond_tokens[start_idx].col
        right_col = cond_tokens[pos].col
        parts.append(raw_text[left_col:right_col].strip())
        start_idx = pos + 1
    if start_idx >= len(cond_tokens):
        return None
    parts.append(raw_text[cond_tokens[start_idx].col:end_col].strip())
    if any(not part for part in parts):
        return None
    return parts


def _filter_states(verifier, states, cond, truth):
    out = []
    for state in states:
        for nxt in verifier._split_cond(cond, truth, state.copy()):
            if nxt.check_sat()[0]:
                out.append(nxt)
    return out


def _simplify_condition(cond_sym, cond_text, cond_tokens, raw_text, end_col, active_states, verifier):
    if not isinstance(cond_sym, SBool) or cond_sym.op not in ("and", "or") or len(cond_sym.parts) < 2:
        return cond_sym, cond_text, False
    clause_texts = _split_boolean_clauses(cond_tokens, cond_sym.op, raw_text, end_col)
    if clause_texts is None or len(clause_texts) != len(cond_sym.parts):
        return cond_sym, cond_text, False
    kept = list(range(len(cond_sym.parts)))
    changed = False
    for index in range(len(cond_sym.parts) - 1, -1, -1):
        if len(kept) <= 1:
            break
        others = [i for i in kept if i != index]
        probe = [st.copy() for st in active_states]
        if cond_sym.op == "and":
            for other in others:
                probe = _filter_states(verifier, probe, cond_sym.parts[other], True)
                if not probe:
                    break
            redundant = not _filter_states(verifier, probe, cond_sym.parts[index], False)
        else:
            for other in others:
                probe = _filter_states(verifier, probe, cond_sym.parts[other], False)
                if not probe:
                    break
            redundant = not _filter_states(verifier, probe, cond_sym.parts[index], True)
        if redundant:
            kept.remove(index)
            changed = True
    if not changed:
        return cond_sym, cond_text, False
    new_parts = tuple(cond_sym.parts[i] for i in kept)
    new_sym = new_parts[0] if len(new_parts) == 1 else SBool(cond_sym.op, new_parts)
    new_text = f" {cond_sym.op} ".join(clause_texts[i] for i in kept)
    return new_sym, new_text, True


def _line_span(line):
    first = line.number
    last = line.end_number
    for child in line.children:
        _, child_last = _line_span(child)
        if child_last > last:
            last = child_last
    return first, last


def _collect_ast_line_numbers(line, bucket):
    bucket.add(line.number)
    for child in line.children:
        _collect_ast_line_numbers(child, bucket)


def _has_unaccounted_lines(source_lines, first_line, last_line, known_numbers):
    for number in range(first_line, last_line + 1):
        if number in known_numbers:
            continue
        if source_lines[number - 1].strip():
            return True
    return False


def _build_branch_body(steps, child_lines, source_lines, is_single_flat):
    if len(steps) != 1:
        reason = ("condition and both branches must be pure, supported numeric returns"
                  if is_single_flat else
                  "conditional branches must contain only a pure return or nested conditional")
        return None, reason
    only = steps[0]
    if isinstance(only, SReturn):
        if only.is_stop:
            return None, "stop branches are outside the bounded branch-pruning subset"
        if not _expr_is_pure(only.expr):
            return None, "branch return is outside the pure simplification subset"
        if only.line is None or only.line.children or only.line.number != only.line.end_number:
            return None, "branch return line is outside the supported single-line shape"
        return _ReturnNode(only, only.line), None
    if isinstance(only, SIf):
        node, next_idx, reason = _build_if_tree(only, child_lines, 0, source_lines, False)
        if reason is not None:
            return None, reason
        if next_idx != len(child_lines):
            return None, "conditional branch contains additional statements"
        return node, None
    reason = ("condition and both branches must be pure, supported numeric returns"
              if is_single_flat else
              "conditional branches must contain only a pure return or nested conditional")
    return None, reason


def _build_if_tree(s_if, sibling_lines, start_idx, source_lines, top_single_flat):
    if start_idx >= len(sibling_lines) or sibling_lines[start_idx].number != s_if.line.number:
        return None, start_idx, "conditional source layout is outside the supported shape"
    expected_headers = len(s_if.branches) + (1 if s_if.else_steps else 0)
    if start_idx + expected_headers > len(sibling_lines):
        return None, start_idx, "conditional source layout is outside the supported shape"
    header_lines = sibling_lines[start_idx:start_idx + expected_headers]
    if not header_lines[0].tokens or not header_lines[0].tokens[0].is_word("if"):
        return None, start_idx, "conditional source does not have a supported If header"
    for extra in header_lines[1:len(s_if.branches)]:
        if len(extra.tokens) < 2 or not (extra.tokens[0].is_word("otherwise") and extra.tokens[1].is_word("if")):
            return None, start_idx, "conditional source does not have supported Otherwise if headers"
    if s_if.else_steps:
        else_header = header_lines[-1]
        if not re.match(r"^\s*Otherwise\s*:\s*(?:#.*)?$", else_header.text, re.IGNORECASE):
            return None, start_idx, "conditional source does not have one plain Otherwise header"
    first_line = header_lines[0].number
    last_line = _line_span(header_lines[-1])[1]
    if first_line < 1 or last_line > len(source_lines):
        return None, start_idx, "conditional source span is outside the source file"
    known_numbers = set()
    for header in header_lines:
        _collect_ast_line_numbers(header, known_numbers)
    if _has_unaccounted_lines(source_lines, first_line, last_line, known_numbers):
        return None, start_idx, "comments or additional sentences in conditional branches are preserved"

    single_flat = top_single_flat and len(s_if.branches) == 1 and bool(s_if.else_steps)
    built_branches = []
    for (cond_sym, branch_steps), header in zip(s_if.branches, header_lines[:len(s_if.branches)]):
        if not _expr_is_pure(cond_sym):
            return None, start_idx, "condition is outside the pure simplification subset"
        extracted = _extract_if_condition(header)
        if extracted is None:
            return None, start_idx, "conditional source does not have a supported If header"
        body_node, reason = _build_branch_body(branch_steps, header.children, source_lines, single_flat)
        if reason is not None:
            return None, start_idx, reason
        built_branches.append((cond_sym, extracted, body_node))
    else_node = None
    if s_if.else_steps:
        else_header = header_lines[-1]
        else_node, reason = _build_branch_body(s_if.else_steps, else_header.children, source_lines, single_flat)
        if reason is not None:
            return None, start_idx, reason
    indent_match = re.match(r"^(\s*)", source_lines[first_line - 1])
    indent = indent_match.group(1) if indent_match else ""
    return _IfNode(tuple(built_branches), else_node, first_line, last_line, indent, single_flat), start_idx + expected_headers, None


def _simplify_if_tree(node, active_states, verifier):
    if isinstance(node, _ReturnNode):
        return node, [], set()
    remaining = [st.copy() for st in active_states]
    kept = []
    new_else = None
    tags = set()
    for branch_index, (cond_sym, extracted, body_node) in enumerate(node.branches):
        cond_text, cond_tokens, raw_text, _, end_col = extracted
        yes_states = _filter_states(verifier, remaining, cond_sym, True)
        no_states = _filter_states(verifier, remaining, cond_sym, False)
        if not yes_states:
            tags.add("unreachable_branch")
            continue
        if not no_states:
            simplified_body, _, body_tags = _simplify_if_tree(body_node, yes_states, verifier)
            tags.update(body_tags)
            tags.add("unreachable_branch" if node.single_flat and branch_index == 0 else "redundant_check")
            new_else = simplified_body
            remaining = []
            break
        new_sym, new_text, cond_changed = _simplify_condition(
            cond_sym, cond_text, cond_tokens, raw_text, end_col, remaining, verifier
        )
        if cond_changed:
            tags.add("redundant_clause")
        simplified_body, _, body_tags = _simplify_if_tree(body_node, yes_states, verifier)
        tags.update(body_tags)
        if body_tags:
            tags.add("nested_simplified")
        kept.append((new_sym, new_text, simplified_body, yes_states))
        remaining = no_states

    if new_else is None and node.else_node is not None:
        if remaining:
            new_else, _, else_tags = _simplify_if_tree(node.else_node, remaining, verifier)
            tags.update(else_tags)
            if else_tags:
                tags.add("nested_simplified")
            remaining = []
        else:
            tags.add("unreachable_branch")

    if not kept and new_else is not None:
        return new_else, [], tags

    if new_else is not None and kept:
        while kept and _nodes_equal(kept[-1][2], new_else):
            kept.pop()
            tags.add("repeated_branch")
        if not kept:
            return new_else, [], tags
        index = len(kept) - 2
        while index >= 0:
            _, _, body_i, yes_i = kept[index]
            if _nodes_equal(body_i, new_else):
                overlaps_later = False
                for later_sym, _, _, _ in kept[index + 1:]:
                    if _filter_states(verifier, yes_i, later_sym, True):
                        overlaps_later = True
                        break
                if not overlaps_later:
                    kept.pop(index)
                    tags.add("repeated_branch")
            index -= 1
        if not kept:
            return new_else, [], tags

    if not kept and new_else is None:
        return None, remaining, tags

    simplified_branches = tuple((sym, text, body) for sym, text, body, _ in kept)
    result = _IfNode(simplified_branches, new_else, node.first_line, node.last_line, node.indent, node.single_flat)
    return result, remaining, tags


def _render_return_line(ret_node, indent, source_lines, parameter_slots, ending, prefer_rendered_arith):
    if prefer_rendered_arith and _supported_tree(ret_node.step.expr, parameter_slots):
        try:
            rendered = _render(ret_node.step.expr)
            replaced = _replace_answer_line("".join(source_lines), ret_node.line.number, rendered)
            chosen_line = replaced.splitlines(keepends=True)[ret_node.line.number - 1]
            return indent + chosen_line.lstrip(" \t").rstrip("\r\n") + ending
        except ValueError:
            pass
    original_line = source_lines[ret_node.line.number - 1]
    return indent + original_line.lstrip(" \t").rstrip("\r\n") + ending


def _render_tree(node, indent, source_lines, parameter_slots, ending, prefer_rendered_arith):
    if isinstance(node, _ReturnNode):
        return [_render_return_line(node, indent, source_lines, parameter_slots, ending, prefer_rendered_arith)]
    lines = []
    for index, (_, cond_text, body) in enumerate(node.branches):
        keyword = "If" if index == 0 else "Otherwise if"
        lines.append(f"{indent}{keyword} {cond_text}:{ending}")
        lines.extend(_render_tree(body, indent + "  ", source_lines, parameter_slots, ending, False))
    if node.else_node is not None:
        lines.append(f"{indent}Otherwise:{ending}")
        lines.extend(_render_tree(node.else_node, indent + "  ", source_lines, parameter_slots, ending, False))
    return lines


def _policy_sym_body(rules):
    defaults = [rule for rule in rules if rule.tier == DEFAULT]
    if len(defaults) != 1:
        return ()
    steps = (SReturn(defaults[0].answer_sym, defaults[0].line),)
    ordered = sorted((rule for rule in rules if rule.tier != DEFAULT),
                     key=lambda rule: (rule.tier, getattr(rule.line, "number", 0) or 0))
    for rule in reversed(ordered):
        body = ((SFail("forbidden policy action", rule.line),) if rule.tier == REFUSAL
                else (SReturn(rule.answer_sym, rule.line),))
        steps = (SIf(((rule.cond_sym, body),), steps, rule.line),)
    return steps


def _policy_rule_redundant(verifier, initial_states, active_rules, candidate_rule):
    higher = [rule for rule in active_rules if rule.tier < candidate_rule.tier]
    fire_states = [st.copy() for st in initial_states]
    for hrule in higher:
        fire_states = _filter_states(verifier, fire_states, hrule.cond_sym, False)
        if not fire_states:
            return True
    fire_states = _filter_states(verifier, fire_states, candidate_rule.cond_sym, True)
    if not fire_states:
        return True
    remaining_rules = [rule for rule in active_rules if rule is not candidate_rule]
    remaining_body = _policy_sym_body(remaining_rules)
    if not remaining_body:
        return False
    for state in fire_states:
        old_vals = verifier._eval_expr_branches(candidate_rule.answer_sym, state.copy())
        if not old_vals:
            return False
        for old_state, old_val in old_vals:
            if old_state.approx_used:
                return False
            new_returns = []
            new_fails = []
            verifier._exec_steps(remaining_body, [old_state.copy()],
                                 return_bucket=new_returns, fail_bucket=new_fails)
            if new_fails or not new_returns:
                return False
            for new_state, new_val in new_returns:
                if new_state.approx_used:
                    return False
                if verifier._split_val_cmp(new_state.copy(), "!=", old_val, new_val, None):
                    return False
    return True


def _simplify_policy(source, workout, compiler):
    policy = getattr(workout, "closed_policy", None)
    if policy is None:
        return None, None, None
    if any(rule.tier == REFUSAL for rule in policy.rules):
        return None, None, "policies with refusal rules are outside the symbolic equivalence fragment"
    if any(rule.line is None or rule.line.children or rule.line.number != rule.line.end_number
           for rule in policy.rules):
        return None, None, "policy rule layout is outside the supported single-line shape"
    verifier = Verifier(compiler, check_rules=False)
    try:
        initial_states = [st for st in verifier._init_role_states(policy.params, None, None) if st.check_sat()[0]]
    except _CantTell:
        return None, None, "the existing path prover cannot initialize policy states"
    if not initial_states:
        return None, None, "policy has no symbolically reachable input"

    source_lines = source.splitlines(keepends=True)
    active_rules = list(policy.rules)
    removed_lines = set()
    edited_lines = {}
    tags = set()

    removable_order = sorted(
        (rule for rule in policy.rules if rule.tier != DEFAULT),
        key=lambda rule: (-rule.tier, -(getattr(rule.line, "number", 0) or 0)),
    )
    try:
        for rule in removable_order:
            if rule not in active_rules:
                continue
            if _policy_rule_redundant(verifier, initial_states, active_rules, rule):
                active_rules.remove(rule)
                removed_lines.add(rule.line.number)
                tags.add("policy_rule")
        for rule in active_rules:
            if rule.tier == DEFAULT:
                continue
            extracted = _extract_policy_condition(rule.line)
            if extracted is None:
                continue
            cond_text, cond_tokens, raw_text, start_col, end_col = extracted
            higher = [other for other in active_rules if other.tier < rule.tier]
            reach = [st.copy() for st in initial_states]
            for hrule in higher:
                reach = _filter_states(verifier, reach, hrule.cond_sym, False)
                if not reach:
                    break
            if not reach:
                continue
            new_sym, new_text, changed = _simplify_condition(
                rule.cond_sym, cond_text, cond_tokens, raw_text, end_col, reach, verifier
            )
            if changed:
                orig = source_lines[rule.line.number - 1]
                ending = _line_ending(orig)
                body = orig[:-len(ending)] if ending else orig
                edited_lines[rule.line.number] = body[:start_col] + new_text + body[end_col:] + ending
                tags.add("redundant_clause")
    except _CantTell:
        return None, None, "the existing path prover cannot decide a policy condition"

    if not removed_lines and not edited_lines:
        return None, None, "no redundant policy rule or condition clause was established"
    out_lines = []
    for number, line in enumerate(source_lines, 1):
        if number in removed_lines:
            continue
        out_lines.append(edited_lines.get(number, line))
    transformation = ("proved_policy_simplified" if "policy_rule" in tags
                      else "proved_redundant_check_removed")
    return "".join(out_lines), transformation, None


def _unused_let_indices(workout):
    steps = list(workout.sym_body)
    live = set()
    if getattr(workout, "post_sym", None) is not None:
        live.update(_collect_read_slots(workout.post_sym))
    for clause, _ in getattr(workout, "post_clauses", ()):
        live.update(_collect_read_slots(clause))
    unused = set()
    for index in range(len(steps) - 1, -1, -1):
        step = steps[index]
        if _is_let_step(step):
            if step.target not in live and _expr_is_pure(step.expr):
                unused.add(index)
                continue
            live.update(_collect_read_slots(step.expr))
        elif isinstance(step, (SAssign, SAugAssign)):
            if step.target_kind == "var":
                live.add(step.target)
            live.update(_collect_read_slots(step))
        else:
            live.update(_collect_read_slots(step))
    return unused


def _workout_candidate(source, workout, compiler):
    if getattr(workout, "closed_policy", None) is not None:
        return _simplify_policy(source, workout, compiler)
    pure, reason = _is_pure_workout(workout, compiler.main)
    if not pure:
        return None, None, reason
    steps = list(workout.sym_body)
    if not steps:
        return None, None, "body has no executable steps"

    single_flat_if = (
        len(steps) == 1 and isinstance(steps[0], SIf) and
        len(steps[0].branches) == 1 and len(steps[0].else_steps) == 1 and
        workout.type == "number" and
        all(getattr(param, "type", None) == "number" for param in workout.params)
    )

    if any(not isinstance(step, (SAssign, SIf, SReturn, SPromise)) for step in steps):
        return None, None, "body contains statements outside the pure simplification subset"
    for step in steps:
        if isinstance(step, SAssign) and not _is_let_step(step):
            return None, None, "reassignments are outside the pure simplification subset"
        if isinstance(step, SReturn) and step.is_stop:
            return None, None, "stop returns are outside the pure simplification subset"

    source_lines = source.splitlines(keepends=True)
    sibling_lines = list(workout.line.children)
    unused_indices = _unused_let_indices(workout)

    verifier = Verifier(compiler, check_rules=False)
    try:
        states = [
            st for st in verifier._init_role_states(
                workout.params, workout.pre_sym, workout.pre_line,
                pre_clauses=getattr(workout, "pre_clauses", ()),
            )
            if st.check_sat()[0]
        ]
    except _CantTell:
        return None, None, "the existing path prover cannot decide the precondition"
    if not states:
        return None, None, "the definition has no symbolically reachable input"

    parameter_slots = {param.name for param in workout.params}
    edits = []
    tags = set()
    sibling_pos = 0
    dead_after = False

    for index, step in enumerate(steps):
        if isinstance(step, SPromise):
            continue
        if dead_after:
            if isinstance(step, SReturn) and step.line is not None and not step.line.children:
                edits.append((step.line.number, step.line.number, []))
                tags.add("unreachable_branch")
                continue
            if _is_let_step(step) and _expr_is_pure(step.expr):
                edits.append((step.line.number, step.line.number, []))
                tags.add("unreachable_branch")
                continue
            return None, None, "unreachable trailing statements are outside the supported layout"
        if _is_let_step(step):
            try:
                fails = []
                next_states = verifier._exec_steps([step], [st.copy() for st in states], fail_bucket=fails)
                can_drop = (
                    index in unused_indices and
                    not fails and
                    all(not st.approx_used for st in next_states)
                )
            except _CantTell:
                can_drop = False
                next_states = []
                fails = ["cant_tell"]
            if can_drop:
                edits.append((step.line.number, step.line.number, []))
                tags.add("unused_let")
            else:
                if fails or not next_states or any(st.approx_used for st in next_states):
                    return None, None, "local binding cannot be proved side-effect free"
                states = next_states
            continue
        if isinstance(step, SIf):
            while sibling_pos < len(sibling_lines) and sibling_lines[sibling_pos].number < step.line.number:
                sibling_pos += 1
            tree, next_pos, build_error = _build_if_tree(
                step, sibling_lines, sibling_pos, source_lines, single_flat_if
            )
            if build_error is not None:
                return None, None, build_error
            sibling_pos = next_pos
            try:
                simplified, fallthrough, if_tags = _simplify_if_tree(tree, states, verifier)
            except _CantTell:
                return None, None, "the existing path prover cannot decide this condition"
            if if_tags:
                tags.update(if_tags)
                ending = _line_ending(source_lines[tree.last_line - 1]) or "\n"
                if simplified is None:
                    edits.append((tree.first_line, tree.last_line, []))
                else:
                    prefer_arith = (
                        single_flat_if and isinstance(simplified, _ReturnNode)
                    )
                    rendered_lines = _render_tree(
                        simplified, tree.indent, source_lines, parameter_slots, ending, prefer_arith
                    )
                    edits.append((tree.first_line, tree.last_line, rendered_lines))
            if not fallthrough:
                dead_after = True
                states = []
            else:
                states = fallthrough
            continue
        if isinstance(step, SReturn):
            dead_after = True
            states = []

    if not edits:
        if single_flat_if:
            return None, None, "the path prover did not establish exactly one unreachable branch"
        if any(_is_let_step(step) for step in steps):
            return None, None, "all local bindings are used and no redundant check was established"
        return None, None, "no redundant check or unused value was established"

    edits.sort(key=lambda item: item[0])
    for prev, curr in zip(edits, edits[1:]):
        if prev[1] >= curr[0]:
            return None, None, "overlapping source edits are outside the supported layout"
    out = []
    cursor = 1
    for first, last, replacement in edits:
        out.extend(source_lines[cursor - 1:first - 1])
        out.extend(replacement)
        cursor = last + 1
    out.extend(source_lines[cursor - 1:])
    candidate_source = "".join(out)

    if tags == {"unused_let"}:
        transformation = "proved_unused_let_removed"
    elif tags == {"repeated_branch"}:
        transformation = "proved_repeated_branch_removed"
    elif tags == {"unreachable_branch"}:
        transformation = "proved_unreachable_branch_removed"
    elif tags <= {"redundant_check", "redundant_clause"}:
        transformation = "proved_redundant_check_removed"
    elif "unused_let" in tags:
        transformation = "proved_body_simplified"
    else:
        transformation = "proved_nested_conditions_simplified"
    return candidate_source, transformation, None


def _diff_snippets(source, candidate_source):
    original_lines = source.splitlines()
    candidate_lines = candidate_source.splitlines()
    limit = min(len(original_lines), len(candidate_lines))
    differing = next((i for i in range(limit) if original_lines[i] != candidate_lines[i]), None)
    if differing is None:
        if len(original_lines) > len(candidate_lines):
            return original_lines[limit].strip(), ""
        if len(candidate_lines) > len(original_lines):
            return "", candidate_lines[limit].strip()
        return "", ""
    return original_lines[differing].strip(), candidate_lines[differing].strip()


def _obligation_note(transformation):
    notes = {
        "proved_repeated_branch_removed": "Both branches return the same pure expression; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_unreachable_branch_removed": "Unreachable branch proven by the existing path solver; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_unused_let_removed": "Unused pure local value removed; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_redundant_check_removed": "Redundant check proven by the existing path solver; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_policy_simplified": "Redundant policy rule proven equivalent to the remaining policy; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_nested_conditions_simplified": "Nested policy conditions simplified by the existing path solver; symbolic behavior diff checked the proposed source and reported no broken promise.",
        "proved_body_simplified": "Unused local bindings and redundant checks simplified; symbolic behavior diff checked the proposed source and reported no broken promise.",
    }
    return notes.get(
        transformation,
        "Symbolic behavior diff checked the proposed source and reported no broken promise.",
    )


def simplify_report(source, *, folder=None, name=None, budget=256):
    if not isinstance(source, str):
        raise ValueError("simplification input must be source text")
    if len(source.encode("utf-8")) > 1_000_000:
        raise ValueError("simplification input exceeds the 1,000,000-byte limit")
    if not isinstance(budget, int) or isinstance(budget, bool) or not 1 <= budget <= 4096:
        raise ValueError("simplification search budget must be from 1 through 4096")
    from ._book_imports import import_groups, lower_import
    if any(import_groups(lower_import(line)) for line in source.splitlines()):
        raise ValueError("simplification report refuses chapter imports; use a self-contained source file")
    program = compile_source(source, folder=folder, name=name)
    from .describe import semantic_diff

    report = {
        "status": "read_only_report",
        "method": "bounded_exact_identity_search_plus_symbolic_behavior_diff",
        "search_budget": budget,
        "rules": list(_RULES),
        "rewrites_source": False,
        "finite_samples_used": False,
        "finite_sample_cases_run": 0,
        "scope": "Pure To work out and refusal-free Policy definitions: one-return numeric bodies use a bounded arithmetic identity search; pure bodies may remove unused Let values, redundant checks, duplicate or unreachable branches, nested policy conditions, and redundant policy rules when a symbolic behavior diff proves equivalence.",
        "limitations": [
            "This searches a finite rule closure; it does not find a globally smallest program.",
            "Unsupported definitions are skipped. Stateful verbs, effects, calls, loops, refusal policies, unsupported conditions, division that may fail, and proof-changing edits are outside this fragment.",
            "A candidate is shown only when the existing symbolic diff proves the matching function equivalent and reports no broken promise.",
            "This does not upgrade unknown or failed obligations into proofs.",
            "The result is a review suggestion, never an automatic rewrite or proof of arbitrary application equivalence.",
        ],
        "functions": [],
    }
    workouts = [w for _, w in program.compiler.workouts.every()
                if w.unit is program.compiler.main and not getattr(w.line, "library", None)]
    for workout in sorted(workouts, key=lambda item: item.name):
        reason = _eligible(workout, program.compiler.main)
        if reason:
            candidate_source, transformation, candidate_reason = _workout_candidate(source, workout, program.compiler)
            if candidate_source is not None:
                try:
                    diff = semantic_diff(source, candidate_source, old_folder=folder,
                                         new_folder=folder, samples=1, seed=0)
                except EnglishError as error:
                    candidate_reason = f"candidate could not be compiled ({error.message})"
                else:
                    empirical_checks = [item for item in diff.get("compared", ())
                                        if item.get("method") == "empirical"]
                    report["finite_sample_cases_run"] += sum(
                        item.get("samples_run", 0) for item in empirical_checks)
                    report["finite_samples_used"] = report["finite_sample_cases_run"] > 0
                    comparison = next((item for item in diff.get("compared", ())
                                       if item.get("kind") == "workout" and
                                       item.get("name") == workout.name), None)
                    if (comparison and comparison.get("status") == "equivalent" and
                            comparison.get("method") == "symbolic" and
                            not diff.get("broken_promises") and not diff.get("unstated_promises") and
                            not diff.get("signature_changes")):
                        before_text, proposed_text = _diff_snippets(source, candidate_source)
                        report["functions"].append({
                            "name": workout.name,
                            "status": "candidate",
                            "before": before_text,
                            "proposed": proposed_text,
                            "verification": "symbolically_proved_by_existing_behavior_diff",
                            "proof_note": comparison.get("note"),
                            "broken_promises": [],
                            "obligation_note": _obligation_note(transformation),
                            "candidate_checks": 1,
                            "transformation": transformation,
                            "source_preview": candidate_source,
                        })
                        continue
                    candidate_reason = (comparison.get("note") if comparison else
                                        "the behavior comparison could not prove this function equivalent")
                    if diff.get("broken_promises"):
                        candidate_reason = "candidate broke a previously proved promise"
                    elif diff.get("signature_changes"):
                        candidate_reason = "candidate changed a function signature"
            if candidate_source is None and candidate_reason:
                report["functions"].append({"name": workout.name, "status": "skipped",
                                            "reason": candidate_reason})
            else:
                report["functions"].append({"name": workout.name,
                                            "status": "no_proved_candidate",
                                            "candidate_checks": 1,
                                            "reason": candidate_reason or
                                            "the simplification candidate did not pass symbolic equivalence checks"})
            continue
        answer = workout.sym_body[0]
        original_expr = _render(answer.expr)
        try:
            _replace_answer_line(source, answer.line.number, original_expr)
        except ValueError as error:
            report["functions"].append({"name": workout.name, "status": "skipped",
                                       "reason": str(error)})
            continue
        equivalents, truncated = _bounded_equivalents(answer.expr, budget)
        smaller = [expr for expr in equivalents if _term_size(expr) < _term_size(answer.expr)]
        accepted = None
        attempted = 0
        refusal = None
        for expr in smaller:
            candidate_expr = _render(expr)
            try:
                candidate_source = _replace_answer_line(source, answer.line.number, candidate_expr)
            except ValueError as error:
                refusal = str(error)
                continue
            attempted += 1
            try:
                diff = semantic_diff(source, candidate_source, old_folder=folder, new_folder=folder,
                                     samples=1, seed=0)
            except EnglishError as error:
                refusal = f"candidate could not be compiled ({error.message})"
                continue
            empirical_checks = [item for item in diff.get("compared", ())
                                if item.get("method") == "empirical"]
            report["finite_sample_cases_run"] += sum(item.get("samples_run", 0) for item in empirical_checks)
            report["finite_samples_used"] = report["finite_sample_cases_run"] > 0
            comparison = next((item for item in diff.get("compared", ())
                               if item.get("kind") == "workout" and item.get("name") == workout.name), None)
            if (comparison and comparison.get("status") == "equivalent" and
                    comparison.get("method") == "symbolic" and
                    not diff.get("broken_promises") and not diff.get("unstated_promises") and not diff.get("signature_changes")):
                accepted = {
                    "before": answer.line.text.strip(),
                    "proposed": candidate_source.splitlines()[answer.line.number - 1].strip(),
                    "expression_before": original_expr,
                    "expression_proposed": candidate_expr,
                    "verification": "symbolically_proved_by_existing_behavior_diff",
                    "proof_note": comparison.get("note"),
                    "broken_promises": [],
                    "obligation_note": "No previously proved promise was reported broken; unknown or failed obligations remain unknown or failed.",
                    "candidate_checks": attempted,
                }
                break
            refusal = (comparison.get("note") if comparison else
                       "the behavior comparison could not prove this function equivalent")
        if accepted:
            report["functions"].append({"name": workout.name, "status": "candidate", **accepted,
                                       "search_truncated": truncated})
        elif smaller:
            report["functions"].append({"name": workout.name, "status": "no_proved_candidate",
                                       "expression": original_expr,
                                       "candidate_checks": attempted,
                                       "search_truncated": truncated,
                                       "reason": refusal or "no candidate passed the symbolic behavior and promise checks"})
        else:
            status = "search_truncated" if truncated else "already_minimal_under_rules"
            report["functions"].append({"name": workout.name, "status": status,
                                       "expression": original_expr,
                                       "search_truncated": truncated})
    return report


def format_report(report):
    sample_note = (f"{report.get('finite_sample_cases_run', 0)} finite comparison sample(s) were run outside candidate proofs; samples never establish equivalence."
                   if report.get("finite_samples_used") else "No finite samples were used.")
    lines = ["Read-only simplification report", "No source was changed.", sample_note, ""]
    labels = {
        "proved_unreachable_branch_removed": "proved unreachable branch removed",
        "proved_repeated_branch_removed": "duplicate pure branch removed",
        "proved_unused_let_removed": "unused local value removed",
        "proved_redundant_check_removed": "redundant check removed",
        "proved_policy_simplified": "redundant policy rule removed",
        "proved_nested_conditions_simplified": "nested policy conditions simplified",
        "proved_body_simplified": "unused bindings and redundant checks removed",
    }
    for item in report["functions"]:
        name = item["name"]
        status = item["status"]
        if status == "candidate":
            detail = labels.get(item.get("transformation"), "symbolic behavior diff proved equivalence")
            lines.extend([f"{name}: candidate; {detail}.",
                          f"  Before: {item['before']}", f"  Review: {item['proposed']}",
                          f"  Obligations: {item['obligation_note']}", ""])
        elif status == "skipped":
            lines.append(f"{name}: skipped ({item['reason']}).")
        elif status == "no_proved_candidate":
            lines.append(f"{name}: no candidate proved ({item['reason']}).")
        elif status == "search_truncated":
            lines.append(f"{name}: search budget reached before minimality under the bounded identities could be determined.")
        else:
            lines.append(f"{name}: no shorter result under the bounded identities.")
    lines.extend(["", "This bounded search does not establish global minimality or equivalence outside the checked returning expression and promises."])
    return "\n".join(lines)
