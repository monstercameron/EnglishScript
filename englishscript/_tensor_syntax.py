from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from . import _tensor_generic as tensor_generic
from .libraries import tensors


_DECLARATION = re.compile(
    r"(?i)^let\s+(?P<name>[A-Za-z][A-Za-z0-9_]*)\s+be\s+(?:a\s+)?(?P<kind>matrix|vector)\s+of\s+size\s+"
    r"(?P<first>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*)"
    r"(?:\s*(?:\bby\b|×)\s*(?P<second>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*))?"
    r"(?:\s+filled\s+with\s+(?P<fill>-?\d+(?:\.\d+)?)|\s+with\s+values\s+(?P<values>-?\d+(?:\.\d+)?(?:\s*,\s*-?\d+(?:\.\d+)?)*))?\.$"
)
_NAMED_FILL = re.compile(
    r"(?i)^let\s+\w+\s+be\s+(?:a\s+)?(?:matrix|vector)\s+of\s+size\s+.+?\s+filled\s+with\s+(?!-?\d+(?:\.\d+)?\.$)(.+?)\.$"
)
_EXPRESSION = re.compile(r"(?i)^let\s+(?P<name>[A-Za-z][A-Za-z0-9_]*)\s+be\s+(?P<expr>.+)\.$")
_SHAPE_ASSERTION = re.compile(
    r"(?i)^(?P<example>for example,\s*)?(?P<universal>in every case,\s*)?"
    r"(?:the\s+shape\s+of\s+(?P<plain_name>[A-Za-z][A-Za-z0-9_]*)|shape\s*\(\s*(?P<name>[A-Za-z][A-Za-z0-9_]*)\s*\))"
    r"\s*(?:=|\bis\b)\s*(?P<dims>.+)\.?$"
)
_UNARY_OPS = {
    "relu": "relu",
    "softmax": "softmax",
    "sigmoid": "sigmoid",
    "tanh": "tanh",
    "gelu": "gelu",
    "silu": "silu",
    "leaky_relu": "leaky_relu",
    "layer_norm": "layer_norm",
    "layernorm": "layer_norm",
    "row_sum": "row_sum",
    "row_mean": "row_mean",
    "row_max": "row_max",
    "transpose": "transpose",
}
_BINARY_FUNCS = {"hadamard", "multiply"}
_TENSOR_OPS = {"matmul", "add", "subtract", "multiply", "transpose", *_UNARY_OPS.values()}
_OPERATOR_WORDS = frozenset(_UNARY_OPS) | _BINARY_FUNCS | {
    "of", "and", "by", "multiplied", "elementwise", "product", "layer", "norm", "leaky", "row",
    "square", "root", "sqrt",
}


class _RigidShapeContext(tensors.ShapeContext):
    def unify(self, left, right):
        a, b = self.resolve(left), self.resolve(right)
        if a == b:
            return a
        raise tensors.ShapeError(f"dimensions do not match: {a} and {b}")


@dataclass(frozen=True)
class TensorNode:
    operation: str
    type: object
    inputs: tuple = ()
    name: str | None = None
    value: object = None

    def dependencies(self):
        if self.operation == "name":
            return {self.name}
        return set().union(*(item.dependencies() for item in self.inputs)) if self.inputs else set()

    def evaluate(self, env, slots, dim_values=None):
        if self.operation == "name":
            return env.get(slots[self.name])
        if self.operation == "constant":
            return self.value
        if self.operation == "dim_symbol":
            if dim_values is None or self.name not in dim_values:
                raise ValueError(f'The symbolic dimension "{self.name}" has no runtime value.')
            return float(dim_values[self.name])
        values = tuple(item.evaluate(env, slots, dim_values=dim_values) for item in self.inputs)
        if self.operation == "call":
            return tensor_generic.evaluate_workout(self.value, values)
        if self.operation in _TENSOR_OPS:
            return getattr(tensors, self.operation)(*values)
        if self.operation == "scalar_add":
            return values[0] + values[1]
        if self.operation == "scalar_sub":
            return values[0] - values[1]
        if self.operation == "scalar_mul":
            return values[0] * values[1]
        if self.operation == "scalar_div":
            if values[1] == 0.0:
                raise ValueError("Cannot divide by zero in a tensor expression.")
            return values[0] / values[1]
        if self.operation == "sqrt":
            if values[0] <= 0.0:
                raise ValueError("The square root in a tensor expression must be positive.")
            return math.sqrt(values[0])
        if self.operation in {"scale", "divide"}:
            tensor = values[0] if isinstance(values[0], tensors.Tensor) else values[1]
            scalar = values[1] if isinstance(values[0], tensors.Tensor) else values[0]
            if self.operation == "divide":
                if scalar == 0.0:
                    raise ValueError("Cannot divide a tensor by zero.")
                scalar = 1.0 / scalar
            return tensors.scale(tensor, scalar)
        raise ValueError(f"unsupported tensor operation {self.operation}")


class TensorSyntax:
    def __init__(self):
        self.values = {}
        self.slots = {}
        self.dim_bindings = {}

    def declare(self, name, kind, dimensions):
        dims = [_dimension(item) for item in dimensions]
        expected = 2 if kind.casefold() == "matrix" else 1
        if len(dims) != expected:
            raise ValueError(f"A {kind.lower()} needs {expected} dimension{'' if expected == 1 else 's'}.")
        self.values[name.casefold()] = tensors.TensorType(tensors.SymbolicShape(tuple(dims)))

    def bind(self, name, expression, workouts=None):
        parser = _ExpressionParser(
            expression,
            self.values,
            extra_symbols=set(self.dim_bindings),
            workouts=workouts,
        )
        node = parser.parse()
        if not isinstance(node.type, tensors.TensorType):
            raise ValueError("A tensor binding must evaluate to a tensor.")
        self.values[name.casefold()] = node.type
        return node

    def shape(self, name):
        value = self.values.get(name.casefold())
        if value is None:
            raise ValueError(f'No tensor named "{name}" has been declared.')
        return value.shape

    def assert_shape(self, name, dimensions):
        shape = self.shape(name)
        expected = tuple(_dimension(part.rstrip(".").replace(",", "")) for part in dimensions)
        if len(shape) != len(expected):
            return False
        return all(actual == wanted for actual, wanted in zip(shape, expected))


def _dimension(value):
    value = value.replace(",", "")
    return tensors.Dimension.of(int(value) if value.isdecimal() else value)


def _known_symbolic_dimensions(values):
    symbols = set()
    for tensor_type in values.values():
        for dim in tensor_type.shape:
            if dim.symbolic:
                symbols.add(dim.value)
    return symbols


class _ExpressionParser:
    _TOKEN = re.compile(r"\s*(?:(\d[\d,]*(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(@|\+|-|\*|/|\(|\)|,|\^|ᵀ|√|×))")

    def __init__(self, source, values, extra_symbols=None, workouts=None):
        cleaned = source.strip().rstrip(".")
        cleaned = re.sub(r"\bmultiplied\s+by\b", "@", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bleaky\s+relu\b", "leaky_relu", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\blayer\s+norm\b", "layer_norm", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\brow\s+sum\b", "row_sum", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\brow\s+mean\b", "row_mean", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\brow\s+max\b", "row_max", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\bsquare\s+root\s+of\b", "√", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\belementwise\s+product\s+of\b", "elementwise_product_of", cleaned, flags=re.IGNORECASE)
        self.source = cleaned
        self.values = values
        self.symbols = _known_symbolic_dimensions(values) | set(extra_symbols or ())
        self.symbol_map = {sym.casefold(): sym for sym in self.symbols}
        self.workouts = workouts or {}
        self.context = _RigidShapeContext()
        self.tokens = self._tokenize(self.source)
        self.index = 0

    @classmethod
    def _tokenize(cls, source):
        tokens, position = [], 0
        while position < len(source):
            match = cls._TOKEN.match(source, position)
            if not match:
                raise ValueError(f'Cannot read tensor expression near "{source[position:]}".')
            number, word, operator = match.groups()
            tokens.append(number or word or operator)
            position = match.end()
        return tokens

    def parse(self):
        result = self._sum()
        if self.index != len(self.tokens):
            raise ValueError(f'Unexpected "{self.tokens[self.index]}" in tensor expression.')
        return result

    def _sum(self):
        left = self._product()
        while self._peek() in ("+", "-"):
            op = self._take()
            right = self._product()
            if left.type is None and right.type is None:
                left = TensorNode("scalar_add" if op == "+" else "scalar_sub", None, (left, right))
                continue
            operation = "add" if op == "+" else "subtract"
            value_type = tensors.infer(operation, left.type, right.type, context=self.context)
            left = TensorNode(operation, value_type, (left, right))
        return left

    def _product(self):
        left = self._primary()
        while self._peek() in ("@", "*", "/"):
            op = self._take()
            right = self._primary()
            if op == "@":
                if not isinstance(left.type, tensors.TensorType) or not isinstance(right.type, tensors.TensorType):
                    raise ValueError("Matrix multiplication needs two tensors.")
                value_type = tensors.infer("matmul", left.type, right.type, context=self.context)
                left = TensorNode("matmul", value_type, (left, right))
            elif op == "*":
                if left.type is None and right.type is None:
                    left = TensorNode("scalar_mul", None, (left, right))
                    continue
                if isinstance(left.type, tensors.TensorType) == isinstance(right.type, tensors.TensorType):
                    raise ValueError("Multiply one tensor by one real number.")
                value_type = left.type if isinstance(left.type, tensors.TensorType) else right.type
                left = TensorNode("scale", value_type, (left, right))
            else:
                if left.type is None and right.type is None:
                    if right.operation == "constant" and right.value == 0.0:
                        raise ValueError("Cannot divide by zero in a tensor expression.")
                    left = TensorNode("scalar_div", None, (left, right))
                    continue
                if not isinstance(left.type, tensors.TensorType) or isinstance(right.type, tensors.TensorType):
                    raise ValueError("Divide a tensor by one real number.")
                if right.operation == "constant" and right.value == 0.0:
                    raise ValueError("Cannot divide a tensor by zero.")
                left = TensorNode("divide", left.type, (left, right))
        return left

    def _maybe_transpose(self, value):
        while self._peek() in ("ᵀ", "^"):
            transpose = self._take()
            if transpose == "^":
                self._expect("T")
            value = TensorNode("transpose", tensors.transpose_type(value.type), (value,))
        return value

    def _primary(self):
        call_match = tensor_generic._match_workout_prefix(self.tokens, self.index, self.workouts)
        if call_match is not None:
            workout, next_index = call_match
            self.index = next_index
            arg_nodes = []
            arg_types = []
            arg_labels = []
            for pos in range(len(workout.params)):
                start_idx = self.index
                arg_node = self._sum()
                arg_label = " ".join(self.tokens[start_idx:self.index])
                arg_nodes.append(arg_node)
                arg_types.append(arg_node.type)
                arg_labels.append(arg_label)
                if pos < len(workout.params) - 1:
                    if self._peek() == ",":
                        self._take()
                        if self._peek() is not None and self._peek().casefold() == "and":
                            self._take()
                    elif self._peek() is not None and self._peek().casefold() == "and":
                        self._take()
                    else:
                        raise ValueError(
                            f'"{workout.name}" expects {len(workout.params)} tensors separated by "," or "and".'
                        )
            result_type = tensor_generic.match_call(workout, arg_types, arg_labels)
            return self._maybe_transpose(TensorNode("call", result_type, tuple(arg_nodes), name=workout.name, value=workout))
        token = self._take()
        lowered = token.casefold()
        if token == "-":
            inner = self._primary()
            if inner.operation != "constant":
                raise ValueError("Use subtraction between tensors or negate a numeric constant.")
            return TensorNode("constant", None, value=-inner.value)
        if lowered == "elementwise_product_of":
            left = self._primary()
            self._expect("and")
            right = self._primary()
            value_type = tensors.infer("multiply", left.type, right.type, context=self.context)
            return self._maybe_transpose(TensorNode("multiply", value_type, (left, right)))
        if lowered in _BINARY_FUNCS:
            self._expect("(")
            left = self._sum()
            self._expect(",")
            right = self._sum()
            self._expect(")")
            value_type = tensors.infer("multiply", left.type, right.type, context=self.context)
            return self._maybe_transpose(TensorNode("multiply", value_type, (left, right)))
        if lowered in _UNARY_OPS:
            canonical = _UNARY_OPS[lowered]
            if self._peek() == "(":
                self._take()
                value = self._sum()
                self._expect(")")
            elif self._peek() is not None and self._peek().casefold() == "of":
                self._take()
                value = self._primary()
            else:
                raise ValueError(f'Write "{token}(tensor)" or "{token} of tensor".')
            return self._maybe_transpose(TensorNode(canonical, tensors.infer(canonical, value.type, context=self.context), (value,)))
        if token == "√" or lowered == "sqrt":
            if lowered == "sqrt" and self._peek() == "(":
                self._take()
                value = self._sum()
                self._expect(")")
            elif lowered == "sqrt" and self._peek() is not None and self._peek().casefold() == "of":
                self._take()
                value = self._primary()
            else:
                value = self._primary()
            if isinstance(value.type, tensors.TensorType):
                raise ValueError("The square root in a tensor expression must be a real number.")
            if value.operation == "constant" and value.value <= 0.0:
                raise ValueError("The square root in a tensor expression must be positive.")
            return TensorNode("sqrt", None, (value,))
        if token == "(":
            value = self._sum()
            self._expect(")")
            return self._maybe_transpose(value)
        if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", token):
            return TensorNode("constant", None, value=float(token.replace(",", "")))
        tensor_type = self.values.get(lowered)
        if tensor_type is None:
            canonical_sym = token if token in self.symbols else self.symbol_map.get(lowered)
            if canonical_sym is not None:
                return TensorNode("dim_symbol", None, name=canonical_sym)
            raise ValueError(f'Tensor "{token}" has not been declared.')
        value = TensorNode("name", tensor_type, name=lowered)
        return self._maybe_transpose(value)

    def _peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def _take(self):
        token = self._peek()
        if token is None:
            raise ValueError("The tensor expression ends too soon.")
        self.index += 1
        return token

    def _expect(self, expected):
        actual = self._take()
        if actual.casefold() != expected.casefold():
            raise ValueError(f'Expected "{expected}" in tensor expression, but found "{actual}".')


def state_for_scope(compiler):
    states = getattr(compiler, "tensor_syntax_states", None)
    if states is None:
        states = compiler.tensor_syntax_states = {}
    scope_key = compiler.scope
    state = states.get(scope_key)
    if state is None:
        state = TensorSyntax()
        parent = compiler.scope.parent
        while parent is not None:
            inherited = states.get(parent)
            if inherited is not None:
                state.values.update(inherited.values)
                state.slots.update(inherited.slots)
                state.dim_bindings.update(inherited.dim_bindings)
                break
            parent = parent.parent
        states[scope_key] = state
    return state


def statement_ahead(compiler, sentence):
    if ("tensors" not in compiler.libraries
            or ("library", "tensors") not in getattr(compiler.unit, "used", {})):
        return False
    if tensor_generic.workout_ahead(compiler, sentence):
        return True
    text = sentence.line.text.strip()
    if _DECLARATION.fullmatch(text):
        return True
    named_fill = _NAMED_FILL.match(text)
    if named_fill:
        sentence.fail(f'"filled with" takes a number written out, such as "filled with 0", not '
                      f'"{named_fill[1]}".', teach="sentence_form")
    assertion = _SHAPE_ASSERTION.fullmatch(text)
    if assertion:
        target = assertion.group("name") or assertion.group("plain_name")
        binding = compiler.scope.find(target.casefold())
        return binding is not None and binding.type == "tensor"
    expression = _EXPRESSION.fullmatch(text)
    if expression is None:
        return False
    workouts = getattr(compiler, "tensor_workouts", None)
    if workouts:
        boundary = len(sentence.toks) - 1
        rhs_words = []
        started = False
        for token in sentence.toks[1:boundary]:
            if not started:
                if token.is_word("be"):
                    started = True
                continue
            if token.kind == "WORD":
                rhs_words.append(token.low)
        for idx in range(len(rhs_words)):
            if tensor_generic._match_workout_prefix(rhs_words, idx, workouts) is not None:
                return True
    boundary = len(sentence.toks) - 1
    started = False
    for token in sentence.toks[1:boundary]:
        if not started:
            if token.is_word("be"):
                started = True
            continue
        if token.kind != "WORD":
            continue
        binding = compiler.scope.find(token.low)
        if binding is not None and binding.type == "tensor":
            return True
    return False


def _runtime_shape(tensor_type, dim_bindings=None):
    dimensions = tensor_type.shape.dimensions
    known = dim_bindings or {}
    for dimension in dimensions:
        if dimension.symbolic and dimension.value not in known:
            raise ValueError(f'The symbolic dimension "{dimension.value}" has no runtime value; give it a concrete size.')
    return tuple(dimension.value for dimension in dimensions)


def _resolve_positive_int(raw, label):
    from .lexer import EnglishError

    if isinstance(raw, bool):
        raise EnglishError(f'Tensor dimension "{label}" must be a positive whole number.', stage="run", recoverable=True)
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, Fraction):
        if raw.denominator != 1:
            raise EnglishError(f'Tensor dimension "{label}" must be a positive whole number, not {raw}.', stage="run", recoverable=True)
        value = raw.numerator
    else:
        raise EnglishError(f'Tensor dimension "{label}" must be a positive whole number.', stage="run", recoverable=True)
    if value < 1:
        raise EnglishError(f'Tensor dimension "{label}" must be at least 1, not {value}.', stage="run", recoverable=True)
    return value


def _resolve_dim_values(env, dim_bindings):
    resolved = {}
    for sym, (slot, label) in dim_bindings.items():
        resolved[sym] = _resolve_positive_int(env.get(slot), label)
    return resolved


def _literal_data(shape, values_text):
    flat = [float(part.strip()) for part in values_text.split(",")]
    expected = shape[0] if len(shape) == 1 else shape[0] * shape[1]
    if len(flat) != expected:
        raise ValueError(f"Expected {expected} values for shape {' × '.join(map(str, shape))}, but got {len(flat)}.")
    if len(shape) == 1:
        return flat
    cols = shape[1]
    return [flat[row * cols:(row + 1) * cols] for row in range(shape[0])]


def _read_name_token(sentence, name):
    for token in sentence.toks[1:]:
        if token.kind == "WORD" and token.low == name.casefold():
            return token
    return sentence.peek()


def _register_binding(compiler, sentence, name, tensor_type, node=None, fill=0.0, initial_data=None, sources=(), dim_bindings=None):
    from .compiler import Binding
    from .prover import SNoop

    key = name.casefold()
    name = key
    token = _read_name_token(sentence, name)
    compiler.check_new_name(sentence, [token], "a name")
    compiler.name_is_new(sentence, name, token, local=compiler.scope is not compiler.globals)
    compiler.not_an_adjective(sentence, [token], "the name of a tensor")
    slot = name if compiler.scope is not compiler.globals else compiler.slot(name, compiler.unit)
    binding = Binding(name, "tensor", fixed=True, slot=slot)
    binding.source_deps = frozenset().union(*(source.source_deps | {source.name} for source in sources))
    binding.global_deps = frozenset().union(*(source.global_deps | ({source.slot} if source.slot in compiler.globals.names else set()) for source in sources))
    if compiler.scope is compiler.globals:
        binding.unit = compiler.unit
    compiler.scope.names[slot] = binding
    state = compiler.tensor_syntax_states[compiler.scope]
    state.slots[key] = slot
    span = (token.col, token.end - token.col)
    compiler.kind_named(sentence, name, "tensor", span, "tensor")
    compiler.declare("variable", name, sentence.line, span, lambda: binding.reads > 0, type_="tensor")
    compiler.made(name, "a tensor", sentence.line)
    compiler.note(f'"{name}" is a tensor with shape {tensor_type.shape}')
    captured_dims = dict(dim_bindings or {})
    shape_spec = _runtime_shape(tensor_type, captured_dims)

    def step(env):
        dim_values = _resolve_dim_values(env, captured_dims) if captured_dims else None
        if node is None:
            resolved_shape = tuple(
                dim_values[dim] if isinstance(dim, str) else dim
                for dim in shape_spec
            )
            concrete_type = tensors.TensorType(tensors.SymbolicShape(resolved_shape))
            if initial_data is not None:
                data = initial_data
            elif len(resolved_shape) == 1:
                data = [fill] * resolved_shape[0]
            else:
                data = [[fill] * resolved_shape[1] for _ in range(resolved_shape[0])]
            value = tensors.Tensor(data, concrete_type)
        else:
            value = node.evaluate(env, state.slots, dim_values=dim_values)
        env.vars[slot] = value

    step.sym = SNoop()
    return step


def _resolve_declared_dim(compiler, state, raw):
    cleaned = raw.replace(",", "")
    if cleaned.isdecimal():
        return cleaned
    binding = compiler.scope.find(cleaned.casefold())
    if binding is None:
        return raw
    if compiler.base_prim(binding.type) != "number":
        raise ValueError(f'"{raw}" is {compiler.describe(binding.type)}, not a whole number; a tensor dimension must be a whole number.')
    gen = getattr(compiler, "tensor_dim_generations", {}).get(binding.slot, 0)
    sym = cleaned if gen == 0 else f"{cleaned}_v{gen}"
    compiler.read_binding(binding)
    state.dim_bindings[sym] = (binding.slot, raw)
    return sym


def _resolve_asserted_dim(compiler, raw):
    cleaned = raw.rstrip(".").replace(",", "")
    if cleaned.isdecimal():
        return cleaned
    binding = compiler.scope.find(cleaned.casefold())
    if binding is not None and compiler.base_prim(binding.type) == "number":
        gen = getattr(compiler, "tensor_dim_generations", {}).get(binding.slot, 0)
        return cleaned if gen == 0 else f"{cleaned}_v{gen}"
    return cleaned


def compile_statement(compiler, sentence):
    if not statement_ahead(compiler, sentence):
        return None
    if tensor_generic.workout_ahead(compiler, sentence):
        return tensor_generic.define_workout(compiler, sentence)
    sentence.i = len(sentence.toks) - 1
    compiler.end(sentence)
    state = state_for_scope(compiler)
    text = sentence.line.text.strip()
    try:
        declaration = _DECLARATION.fullmatch(text)
        if declaration:
            name, kind, first, second, fill, values_text = declaration.groups()
            if kind.casefold() == "matrix" and second is None:
                raise ValueError("A matrix needs two dimensions, written 'rows by columns'.")
            if kind.casefold() == "vector" and second is not None:
                raise ValueError("A vector has one dimension.")
            raw_dims = (first, second) if kind.casefold() == "matrix" else (first,)
            resolved_dims = tuple(_resolve_declared_dim(compiler, state, item) for item in raw_dims)
            state.declare(name, kind, resolved_dims)
            tensor_type = state.values[name.casefold()]
            shape = _runtime_shape(tensor_type, state.dim_bindings)
            if values_text and any(isinstance(dim, str) for dim in shape):
                raise ValueError('"with values" requires concrete matrix or vector dimensions.')
            initial_data = _literal_data(shape, values_text) if values_text else None
            node = None
            return _register_binding(
                compiler, sentence, name, tensor_type, node,
                float(fill) if fill else 0.0, initial_data=initial_data,
                dim_bindings=state.dim_bindings,
            )
        assertion = _SHAPE_ASSERTION.fullmatch(text)
        if assertion:
            target = assertion.group("name") or assertion.group("plain_name")
            raw_dims = re.split(r"\s*(?:×|\bby\b)\s*", assertion.group("dims").rstrip("."), flags=re.IGNORECASE)
            dims = [_resolve_asserted_dim(compiler, item) for item in raw_dims]
            verdict = state.assert_shape(target, dims)
            from .prover import SConst, SNoop, SPromise
            step = lambda env: None
            if assertion.group("example"):
                def step(env):
                    if not verdict:
                        from .lexer import EnglishError
                        raise EnglishError("This example doesn't hold.", sentence.line, stage="run", teach="example")
                    env.world.examples += 1
            if assertion.group("universal"):
                def step(env):
                    checker = getattr(env.world, "proving_check", None)
                    if checker is not None:
                        checker(sentence.line, verdict)
                step.sym = SPromise(SConst(verdict, "truth"), sentence.line, text,
                                    assumptions=compiler.active_assumptions)
            else:
                step.sym = SNoop(exprs=(SConst(verdict, "truth"),))
            return step
        expression = _EXPRESSION.fullmatch(text)
        name = expression.group("name")
        workouts = getattr(compiler, "tensor_workouts", {})
        workout_words = {word for workout in workouts.values() for word in workout.words}
        dim_names = {label.casefold() for _, label in state.dim_bindings.values()} | {sym.casefold() for sym in state.dim_bindings}
        started = False
        prev_word = None
        for token in sentence.toks[1:-1]:
            if not started:
                if token.is_word("be"):
                    started = True
                continue
            if token.kind != "WORD":
                prev_word = None
                continue
            if (token.low in _OPERATOR_WORDS
                    or token.low in workout_words
                    or token.low in {"from", "the"}
                    or token.low in dim_names
                    or (prev_word == "row" and token.low in {"sum", "mean", "max"})):
                prev_word = token.low
                continue
            prev_word = token.low
            binding = compiler.scope.find(token.low)
            if binding is not None and binding.type != "tensor":
                raise ValueError(f'"{token.text}" is {compiler.describe(binding.type)}, not a tensor.')
        node = state.bind(name, expression.group("expr"), workouts=workouts)
        _runtime_shape(node.type, state.dim_bindings)
        sources = []
        for dependency in node.dependencies():
            source = compiler.scope.find(dependency)
            if source is None:
                raise ValueError(f'Tensor "{dependency}" has not been declared.')
            compiler.read_binding(source)
            compiler.affects(None, ("var", source), source)
            sources.append(source)
        return _register_binding(
            compiler, sentence, name, node.type, node,
            sources=sources, dim_bindings=state.dim_bindings,
        )
    except (ValueError, TypeError) as error:
        sentence.fail(str(error), teach="sentence_form")


def check_statement(state, text):
    text = text.strip()
    declaration = _DECLARATION.fullmatch(text)
    if declaration:
        name, kind, first, second, _fill, values_text = declaration.groups()
        dimensions = (first, second) if kind.casefold() == "matrix" else (first,)
        if kind.casefold() == "matrix" and second is None:
            raise ValueError("A matrix needs two dimensions, written 'rows by columns'.")
        if kind.casefold() == "vector" and second is not None:
            raise ValueError("A vector has one dimension.")
        state.declare(name, kind, dimensions)
        if values_text:
            tensor_type = state.values[name.casefold()]
            shape = _runtime_shape(tensor_type)
            _literal_data(shape, values_text)
        return True
    assertion = _SHAPE_ASSERTION.fullmatch(text)
    if assertion:
        target = assertion.group("name") or assertion.group("plain_name")
        dims = re.split(r"\s*(?:×|\bby\b)\s*", assertion.group("dims").rstrip("."), flags=re.IGNORECASE)
        return state.assert_shape(target, dims)
    expression = _EXPRESSION.fullmatch(text)
    if expression:
        state.bind(expression.group("name"), expression.group("expr"))
        return True
    return False
