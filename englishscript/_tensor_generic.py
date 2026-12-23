from __future__ import annotations

from dataclasses import dataclass
import re

from .libraries import tensors


_HEADER = re.compile(
    r"(?i)^to\s+work\s+out\s+(?:the\s+)?(?P<name>[A-Za-z][A-Za-z0-9_ ]*?)\s+from\s+(?P<params>.+?)"
    r"(?:,\s*|\s+)giving\s+(?:\(\s*(?P<ret_p>[^()]+?)\s*\)|(?P<ret>[^():]+?))\s*:$"
)
_PARAM = re.compile(
    r"(?i)^(?P<name>[A-Za-z][A-Za-z0-9_]*)\s*\(\s*(?P<shape>[^()]+?)\s*\)$"
)
_SHAPE_SPEC = re.compile(
    r"(?i)^(?:a\s+)?(?P<kind>matrix|vector)\s+of\s+(?:size\s+)?"
    r"(?P<first>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*)"
    r"(?:\s*(?:\bby\b|×)\s*(?P<second>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*))?$"
)
_ANSWER = re.compile(r"(?i)^the\s+answer\s+is\s+(?P<expr>.+)\.$")
_RESERVED_SIZE_NAMES = frozenset({
    "by", "of", "and", "or", "from", "to", "giving", "matrix", "vector", "size",
    "the", "an", "is", "be", "let", "answer", "with", "filled", "values", "in",
    "not", "if", "every", "case", "for", "example", "second", "seconds",
    "minute", "minutes", "hour", "hours", "day", "days",
})


@dataclass(frozen=True)
class TensorParam:
    name: str
    key: str
    type: tensors.TensorType


@dataclass(frozen=True)
class TensorWorkout:
    name: str
    key: str
    words: tuple
    params: tuple
    return_type: tensors.TensorType
    size_names: frozenset
    steps: tuple
    answer_node: object
    line: object


def _key(text):
    return " ".join(text.casefold().split())


def _split_params(text):
    parts, start, depth, index = [], 0, 0, 0
    while index < len(text):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and char == ",":
            parts.append(text[start:index].strip())
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            if text[index:index + 4].casefold() == "and ":
                index += 4
            start = index
            continue
        elif depth == 0 and text[index:index + 5].casefold() == " and ":
            parts.append(text[start:index].strip())
            index += 5
            start = index
            continue
        index += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _parse_dimension(raw):
    cleaned = raw.replace(",", "")
    if cleaned.isdecimal():
        return tensors.Dimension.of(int(cleaned))
    lowered = cleaned.casefold()
    if lowered in _RESERVED_SIZE_NAMES:
        raise ValueError(f'"{raw}" cannot be used as a tensor size name.')
    return tensors.Dimension.of(cleaned)


def _parse_shape_spec(text):
    match = _SHAPE_SPEC.fullmatch(text.strip())
    if not match:
        raise ValueError(f'Expected a shape like "matrix of n × d_k" or "a matrix of n by d_k", not "{text.strip()}".')
    kind, first, second = match.groups()
    if kind.casefold() == "matrix":
        if second is None:
            raise ValueError("A matrix shape needs two sizes, written 'rows × columns' or 'rows by columns'.")
        dims = (_parse_dimension(first), _parse_dimension(second))
    else:
        if second is not None:
            raise ValueError("A vector shape has one size.")
        dims = (_parse_dimension(first),)
    return tensors.TensorType(tensors.SymbolicShape(dims))


def workout_ahead(compiler, sentence):
    if ("tensors" not in compiler.libraries
            or ("library", "tensors") not in getattr(compiler.unit, "used", {})):
        return False
    return _HEADER.fullmatch(sentence.line.text.strip()) is not None


def _shape_kind(tensor_type):
    return "matrix" if tensor_type.rank == 2 else "vector"


def match_call(workout, arg_types, arg_labels):
    if len(arg_types) != len(workout.params):
        raise tensors.ShapeError(
            f'"{workout.name}" expects {len(workout.params)} tensor'
            f'{"s" if len(workout.params) != 1 else ""}, but got {len(arg_types)}.'
        )
    bindings = {}
    for param, arg_type, arg_label in zip(workout.params, arg_types, arg_labels):
        if not isinstance(arg_type, tensors.TensorType):
            raise tensors.ShapeError(
                f'Argument "{arg_label}" for {param.name} in "{workout.name}" must be a tensor.'
            )
        if arg_type.rank != param.type.rank:
            raise tensors.ShapeError(
                f'{param.name} in "{workout.name}" expects a {_shape_kind(param.type)} '
                f'({param.type.shape}), but "{arg_label}" is a {_shape_kind(arg_type)} ({arg_type.shape}).'
            )
        for axis, (want, got) in enumerate(zip(param.type.shape, arg_type.shape)):
            axis_label = "length" if param.type.rank == 1 else ("rows" if axis == 0 else "columns")
            if arg_label and arg_label.casefold() != param.name.casefold():
                origin = f"{param.name}'s {axis_label} ({arg_label})"
            else:
                origin = f"{param.name}'s {axis_label}"
            if not want.symbolic:
                if got != want:
                    raise tensors.ShapeError(
                        f'Expected size {want} for {origin} in "{workout.name}", but got {got}.'
                    )
            else:
                sym = want.value
                if sym not in bindings:
                    bindings[sym] = (got, origin)
                else:
                    prev_dim, prev_origin = bindings[sym]
                    if got != prev_dim:
                        raise tensors.ShapeError(
                            f'Size "{sym}" got two different sizes in "{workout.name}": '
                            f'{prev_dim} (from {prev_origin}) and {got} (from {origin}).'
                        )
    result_dims = tuple(
        bindings[dim.value][0] if dim.symbolic else dim
        for dim in workout.return_type.shape
    )
    return tensors.TensorType(tensors.SymbolicShape(result_dims))


def evaluate_workout(workout, arg_values):
    if len(arg_values) != len(workout.params):
        raise tensors.ShapeError(
            f'"{workout.name}" expects {len(workout.params)} tensors, but got {len(arg_values)}.'
        )
    dim_values = {}
    arg_types = []
    for param, value in zip(workout.params, arg_values):
        if not isinstance(value, tensors.Tensor):
            raise tensors.ShapeError(f'{param.name} in "{workout.name}" must be a tensor.')
        arg_types.append(tensors.TensorType(value.shape))
        if value.shape.rank != param.type.rank:
            raise tensors.ShapeError(
                f'{param.name} in "{workout.name}" expects a {_shape_kind(param.type)}, '
                f'but got a {_shape_kind(tensors.TensorType(value.shape))}.'
            )
        for axis, (want, got) in enumerate(zip(param.type.shape, value.shape)):
            axis_label = "length" if param.type.rank == 1 else ("rows" if axis == 0 else "columns")
            if not want.symbolic:
                if got != want:
                    raise tensors.ShapeError(
                        f'Expected size {want} for {param.name}\'s {axis_label} in "{workout.name}", but got {got}.'
                    )
            else:
                sym = want.value
                if sym in dim_values and dim_values[sym] != got.value:
                    raise tensors.ShapeError(
                        f'Size "{sym}" got two different sizes at runtime in "{workout.name}": '
                        f'{dim_values[sym]} and {got.value}.'
                    )
                dim_values[sym] = got.value
    expected_return = match_call(workout, arg_types, [param.name for param in workout.params])

    class _LocalEnv:
        def __init__(self, values):
            self.vars = values

        def get(self, slot):
            return self.vars[slot]

    local_vars = {param.key: value for param, value in zip(workout.params, arg_values)}
    local_slots = {param.key: param.key for param in workout.params}
    local_env = _LocalEnv(local_vars)
    for var_key, node in workout.steps:
        local_vars[var_key] = node.evaluate(local_env, local_slots, dim_values=dim_values)
        local_slots[var_key] = var_key
    result = workout.answer_node.evaluate(local_env, local_slots, dim_values=dim_values)
    if not isinstance(result, tensors.Tensor):
        raise tensors.ShapeError(f'"{workout.name}" must produce a tensor.')
    if result.shape != expected_return.shape:
        raise tensors.ShapeError(
            f'"{workout.name}" promised shape {expected_return.shape}, but produced {result.shape}.'
        )
    return result


def define_workout(compiler, sentence):
    from . import _tensor_syntax as ts
    from .prover import SConst, SNoop, SPromise

    if compiler.scope is not compiler.globals:
        sentence.fail("A tensor workout must be defined at the top level.", teach="top_level")
    sentence.i = len(sentence.toks) - 1
    compiler.end(sentence)
    header = _HEADER.fullmatch(sentence.line.text.strip())
    if header is None:
        sentence.fail("Cannot read tensor workout heading.", teach="sentence_form")
    name = " ".join(header.group("name").split())
    workout_key = _key(name)
    workouts = getattr(compiler, "tensor_workouts", None)
    if workouts is None:
        workouts = compiler.tensor_workouts = {}
    if workout_key in workouts:
        sentence.fail(f'A tensor workout named "{name}" is already defined.', teach="taken")

    try:
        raw_params = _split_params(header.group("params"))
        if not raw_params:
            raise ValueError("A tensor workout needs at least one parameter.")
        params = []
        seen_params = set()
        size_names = set()
        for item in raw_params:
            pmatch = _PARAM.fullmatch(item)
            if not pmatch:
                raise ValueError(f'Write each parameter as "Name (matrix of rows × columns)", not "{item}".')
            pname = pmatch.group("name")
            pkey = pname.casefold()
            if pkey in seen_params:
                raise ValueError(f'Duplicate parameter "{pname}" in "{name}".')
            seen_params.add(pkey)
            ptype = _parse_shape_spec(pmatch.group("shape"))
            for dim in ptype.shape:
                if dim.symbolic:
                    size_names.add(dim.value)
            params.append(TensorParam(pname, pkey, ptype))
        size_keys = {sym.casefold() for sym in size_names}
        for param in params:
            if param.key in size_keys:
                raise ValueError(f'"{param.name}" cannot be both a parameter name and a size name in "{name}".')
        raw_ret = header.group("ret_p") or header.group("ret")
        return_type = _parse_shape_spec(raw_ret)
        for dim in return_type.shape:
            if dim.symbolic and dim.value not in size_names:
                raise ValueError(f'Return size "{dim.value}" in "{name}" is not bound by any input parameter.')
    except (ValueError, TypeError) as error:
        sentence.fail(str(error), teach="sentence_form")

    children = sentence.line.children
    if not children:
        sentence.fail(f'"{name}" needs a body ending with "The answer is ...".', teach="sentence_form")

    local_state = ts.TensorSyntax()
    for param in params:
        local_state.values[param.key] = param.type
    steps = []
    answer_node = None
    promises = []
    for idx, child in enumerate(children):
        text = child.text.strip()
        try:
            ans = _ANSWER.fullmatch(text)
            if ans:
                if answer_node is not None:
                    raise ValueError(f'"{name}" already gave an answer.')
                if idx != len(children) - 1:
                    raise ValueError('"The answer is ..." must be the last line of the tensor workout.')
                parser = ts._ExpressionParser(
                    ans.group("expr"),
                    local_state.values,
                    extra_symbols=size_names,
                    workouts=workouts,
                )
                answer_node = parser.parse()
                if not isinstance(answer_node.type, tensors.TensorType):
                    raise ValueError(f'The answer of "{name}" must be a tensor.')
                if answer_node.type.shape != return_type.shape:
                    raise ValueError(
                        f'Declared answer shape for "{name}" is {return_type.shape}, '
                        f'but the body gives {answer_node.type.shape}.'
                    )
                continue
            assertion = ts._SHAPE_ASSERTION.fullmatch(text)
            if assertion:
                target = assertion.group("name") or assertion.group("plain_name")
                dims = re.split(r"\s*(?:×|\bby\b)\s*", assertion.group("dims").rstrip("."), flags=re.IGNORECASE)
                verdict = local_state.assert_shape(target, dims)
                if assertion.group("universal"):
                    promises.append((child, text, verdict))
                elif not verdict:
                    raise ValueError(f'Shape assertion "{text}" does not hold for "{name}".')
                continue
            expr_match = ts._EXPRESSION.fullmatch(text)
            if expr_match:
                var_name = expr_match.group("name")
                var_key = var_name.casefold()
                if var_key in local_state.values:
                    raise ValueError(f'"{var_name}" is already defined in "{name}".')
                if var_key in size_keys:
                    raise ValueError(f'"{var_name}" is a size name in "{name}" and cannot be reassigned as a tensor.')
                parser = ts._ExpressionParser(
                    expr_match.group("expr"),
                    local_state.values,
                    extra_symbols=size_names,
                    workouts=workouts,
                )
                node = parser.parse()
                if not isinstance(node.type, tensors.TensorType):
                    raise ValueError(f'"{var_name}" in "{name}" must evaluate to a tensor.')
                local_state.values[var_key] = node.type
                steps.append((var_key, node))
                continue
            raise ValueError(f'Unsupported statement inside tensor workout "{name}": "{text}".')
        except (ValueError, TypeError) as error:
            from .compiler import Sentence
            Sentence(child).fail(str(error), teach="sentence_form")

    if answer_node is None:
        sentence.fail(f'"{name}" must end with "The answer is ...".', teach="sentence_form")

    workout = TensorWorkout(
        name=name,
        key=workout_key,
        words=tuple(workout_key.split()),
        params=tuple(params),
        return_type=return_type,
        size_names=frozenset(size_names),
        steps=tuple(steps),
        answer_node=answer_node,
        line=sentence.line,
    )
    workouts[workout_key] = workout
    compiler.note(f'"{name}" works out a tensor of shape {return_type.shape}')
    if promises:
        def step(env):
            checker = getattr(env.world, "proving_check", None)
            if checker is not None:
                for pline, _ptext, verdict in promises:
                    checker(pline, verdict)
        from .prover import SSeq
        step.sym = SSeq(tuple(
            SPromise(SConst(verdict, "truth"), pline, ptext, assumptions=compiler.active_assumptions)
            for pline, ptext, verdict in promises
        ))
        return step
    step = lambda env: None
    step.sym = SNoop()
    return step


def _match_workout_prefix(tokens, start, workouts):
    if not workouts:
        return None
    idx = start
    if idx < len(tokens) and tokens[idx].casefold() == "the":
        idx += 1
    best = None
    for workout in sorted(workouts.values(), key=lambda w: -len(w.words)):
        end = idx + len(workout.words)
        if end < len(tokens) and tuple(t.casefold() for t in tokens[idx:end]) == workout.words:
            if tokens[end].casefold() == "from":
                best = (workout, end + 1)
                break
    return best


def call_expr_ahead(compiler, sentence):
    workouts = getattr(compiler, "tensor_workouts", None)
    if not workouts:
        return False
    idx = sentence.i
    toks = sentence.toks
    if idx < len(toks) and toks[idx].is_word("the"):
        idx += 1
    for workout in sorted(workouts.values(), key=lambda w: -len(w.words)):
        end = idx + len(workout.words)
        if end < len(toks) and all(toks[idx + offset].kind == "WORD" and toks[idx + offset].low == word
                                   for offset, word in enumerate(workout.words)):
            if toks[end].is_word("from"):
                return True
    return False


def compile_call_expr(compiler, sentence):
    from . import _tensor_syntax as ts
    from .compiler import Expr

    workouts = getattr(compiler, "tensor_workouts", {})
    start_tok = sentence.peek()
    if sentence.eat_word("the"):
        pass
    matched = None
    for workout in sorted(workouts.values(), key=lambda w: -len(w.words)):
        if all(sentence.peek(offset).kind == "WORD" and sentence.peek(offset).low == word
               for offset, word in enumerate(workout.words)):
            if sentence.peek(len(workout.words)).is_word("from"):
                matched = workout
                break
    if matched is None:
        sentence.fail("Cannot read tensor workout call.", teach="sentence_form")
    for _ in range(len(matched.words) + 1):
        sentence.next()
    state = ts.state_for_scope(compiler)
    arg_exprs = []
    arg_types = []
    arg_labels = []
    for index in range(len(matched.params)):
        tok = sentence.peek()
        if tok.kind != "WORD":
            sentence.fail_span(f'Expected a tensor argument for {matched.params[index].name}.', (tok.col, tok.end), teach="sentence_form")
        arg_name = tok.text
        arg_key = tok.low
        sentence.next()
        binding = compiler.scope.find(arg_key)
        if binding is None:
            sentence.fail_span(f'Tensor "{arg_name}" has not been declared.', (tok.col, tok.end), teach="unknown")
        if binding.type != "tensor" or arg_key not in state.values:
            sentence.fail_span(f'"{arg_name}" is {compiler.describe(binding.type)}, not a tensor.', (tok.col, tok.end), teach="fit")
        compiler.read_binding(binding)
        arg_exprs.append(binding.slot)
        arg_types.append(state.values[arg_key])
        arg_labels.append(arg_name)
        if index < len(matched.params) - 1:
            if sentence.eat_punct(","):
                sentence.eat_word("and")
            elif not sentence.eat_word("and"):
                sentence.fail_span('Separate tensor arguments with "," or "and".', (sentence.peek().col, sentence.peek().end), teach="sentence_form")
    end_col = sentence.prev_end(start_tok.end)
    try:
        result_type = match_call(matched, arg_types, arg_labels)
    except (ValueError, TypeError) as error:
        sentence.fail_span(str(error), (start_tok.col, end_col), teach="fit")
    slots = tuple(arg_exprs)

    def evaluate(env, workout=matched, slots=slots):
        return evaluate_workout(workout, tuple(env.get(slot) for slot in slots))

    expr = Expr("tensor", evaluate)
    expr.span = (start_tok.col, end_col)
    return expr
