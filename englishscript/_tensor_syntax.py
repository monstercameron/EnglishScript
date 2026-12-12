from __future__ import annotations

from dataclasses import dataclass
import math
import re

from .libraries import tensors


_DECLARATION = re.compile(
    r"(?i)^let\s+(?P<name>[A-Za-z][A-Za-z0-9_]*)\s+be\s+(?:a\s+)?(?P<kind>matrix|vector)\s+of\s+size\s+(?P<first>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*)(?:\s*(?:\bby\b|×)\s*(?P<second>[A-Za-z_][A-Za-z0-9_]*|\d[\d,]*))?(?:\s+filled\s+with\s+(?P<fill>-?\d+(?:\.\d+)?))?\.$"
)
_EXPRESSION = re.compile(r"(?i)^let\s+(?P<name>[A-Za-z][A-Za-z0-9_]*)\s+be\s+(?P<expr>.+)\.$")
_SHAPE_ASSERTION = re.compile(
    r"(?i)^(?P<example>for example,\s*)?(?P<universal>in every case,\s*)?shape\s*\(\s*(?P<name>[A-Za-z][A-Za-z0-9_]*)\s*\)\s*(?:=|\bis\b)\s*(?P<dims>.+)\.?$"
)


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

    def evaluate(self, env, slots):
        if self.operation == "name":
            return env.get(slots[self.name])
        if self.operation == "constant":
            return self.value
        values = tuple(item.evaluate(env, slots) for item in self.inputs)
        if self.operation == "matmul":
            return tensors.matmul(*values)
        if self.operation == "add":
            return tensors.add(*values)
        if self.operation == "subtract":
            return tensors.subtract(*values)
        if self.operation == "transpose":
            return tensors.transpose(*values)
        if self.operation == "relu":
            return tensors.relu(*values)
        if self.operation == "softmax":
            return tensors.softmax(*values)
        if self.operation == "sqrt":
            return math.sqrt(values[0])
        if self.operation in {"scale", "divide"}:
            tensor = values[0] if isinstance(values[0], tensors.Tensor) else values[1]
            scalar = values[1] if isinstance(values[0], tensors.Tensor) else values[0]
            if self.operation == "divide":
                scalar = 1.0 / scalar
            data = tensor.to_list()
            if tensor.type.rank == 1:
                data = [value * scalar for value in data]
            else:
                data = [[value * scalar for value in row] for row in data]
            return tensors.Tensor(data, self.type)
        raise ValueError(f"unsupported tensor operation {self.operation}")


class TensorSyntax:
    def __init__(self):
        self.values = {}
        self.slots = {}

    def declare(self, name, kind, dimensions):
        dims = [_dimension(item) for item in dimensions]
        expected = 2 if kind.casefold() == "matrix" else 1
        if len(dims) != expected:
            raise ValueError(f"A {kind.lower()} needs {expected} dimension{'' if expected == 1 else 's'}.")
        self.values[name.casefold()] = tensors.TensorType(tensors.SymbolicShape(tuple(dims)))

    def bind(self, name, expression):
        parser = _ExpressionParser(expression, self.values)
        node = parser.parse()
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
        context = tensors.ShapeContext()
        try:
            for actual, wanted in zip(shape, expected):
                context.unify(actual, wanted)
        except tensors.ShapeError:
            return False
        return True


def _dimension(value):
    value = value.replace(",", "")
    return tensors.Dimension.of(int(value) if value.isdecimal() else value)


class _ExpressionParser:
    _TOKEN = re.compile(r"\s*(?:(\d[\d,]*(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(@|\+|-|\*|/|\(|\)|\^|ᵀ|√|×))")

    def __init__(self, source, values):
        self.source = re.sub(r"\bmultiplied by\b", "@", source.strip().rstrip("."), flags=re.IGNORECASE)
        self.values = values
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
            operation = "add" if op == "+" else "subtract"
            value_type = tensors.infer(operation, left.type, right.type)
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
                value_type = tensors.infer("matmul", left.type, right.type)
                left = TensorNode("matmul", value_type, (left, right))
            elif op == "*":
                if isinstance(left.type, tensors.TensorType) == isinstance(right.type, tensors.TensorType):
                    raise ValueError("Multiply one tensor by one real number.")
                value_type = left.type if isinstance(left.type, tensors.TensorType) else right.type
                left = TensorNode("scale", value_type, (left, right))
            else:
                if not isinstance(left.type, tensors.TensorType) or isinstance(right.type, tensors.TensorType):
                    raise ValueError("Divide a tensor by one real number.")
                left = TensorNode("divide", left.type, (left, right))
        return left

    def _primary(self):
        token = self._take()
        lowered = token.casefold()
        if lowered in {"relu", "softmax"}:
            if self._peek() == "(":
                self._take()
                value = self._sum()
                self._expect(")")
            elif self._peek() == "of":
                self._take()
                value = self._primary()
            else:
                raise ValueError(f'Write "{token}(tensor)" or "{token} of tensor".')
            return TensorNode(lowered, tensors.infer(lowered, value.type), (value,))
        if token == "√":
            value = self._primary()
            if isinstance(value.type, tensors.TensorType):
                raise ValueError("The square root in a tensor expression must be a real number.")
            return TensorNode("sqrt", None, (value,))
        if token == "(":
            value = self._sum()
            self._expect(")")
            return value
        if re.fullmatch(r"\d[\d,]*(?:\.\d+)?", token):
            return TensorNode("constant", None, value=float(token.replace(",", "")))
        tensor_type = self.values.get(lowered)
        if tensor_type is None:
            raise ValueError(f'Tensor "{token}" has not been declared.')
        value = TensorNode("name", tensor_type, name=lowered)
        if self._peek() in ("ᵀ", "^"):
            transpose = self._take()
            if transpose == "^":
                self._expect("T")
            value = TensorNode("transpose", tensors.transpose_type(value.type), (value,))
        return value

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


def statement_ahead(compiler, sentence):
    if ("tensors" not in compiler.libraries
            or ("library", "tensors") not in getattr(compiler.unit, "used", {})):
        return False
    text = sentence.line.text.strip()
    if _DECLARATION.fullmatch(text):
        return True
    assertion = _SHAPE_ASSERTION.fullmatch(text)
    if assertion:
        binding = compiler.scope.find(assertion.group("name").casefold())
        return binding is not None and binding.type == "tensor"
    expression = _EXPRESSION.fullmatch(text)
    if expression is None:
        return False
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


def _runtime_shape(tensor_type):
    dimensions = tensor_type.shape.dimensions
    if any(dimension.symbolic for dimension in dimensions):
        symbolic = next(dimension.value for dimension in dimensions if dimension.symbolic)
        raise ValueError(f'The symbolic dimension "{symbolic}" has no runtime value; give it a concrete size.')
    return tuple(dimension.value for dimension in dimensions)


def _read_name_token(sentence, name):
    for token in sentence.toks[1:]:
        if token.kind == "WORD" and token.low == name.casefold():
            return token
    return sentence.peek()


def _register_binding(compiler, sentence, name, tensor_type, node=None, fill=0.0, sources=()):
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
    shape = _runtime_shape(tensor_type)

    def step(env):
        if node is None:
            if len(shape) == 1:
                data = [fill] * shape[0]
            else:
                data = [[fill] * shape[1] for _ in range(shape[0])]
            value = tensors.Tensor(data, tensor_type)
        else:
            value = node.evaluate(env, state.slots)
        env.vars[slot] = value

    step.sym = SNoop()
    return step


def compile_statement(compiler, sentence):
    if not statement_ahead(compiler, sentence):
        return None
    sentence.i = len(sentence.toks) - 1
    compiler.end(sentence)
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
                break
            parent = parent.parent
        states[scope_key] = state
    text = sentence.line.text.strip()
    try:
        declaration = _DECLARATION.fullmatch(text)
        if declaration:
            name, kind, first, second, fill = declaration.groups()
            dimensions = (first, second) if kind.casefold() == "matrix" else (first,)
            if kind.casefold() == "matrix" and second is None:
                raise ValueError("A matrix needs two dimensions, written 'rows by columns'.")
            if kind.casefold() == "vector" and second is not None:
                raise ValueError("A vector has one dimension.")
            state.declare(name, kind, dimensions)
            tensor_type = state.values[name.casefold()]
            _runtime_shape(tensor_type)
            node = None
            return _register_binding(compiler, sentence, name, tensor_type, node, float(fill) if fill else 0.0)
        assertion = _SHAPE_ASSERTION.fullmatch(text)
        if assertion:
            dims = re.split(r"\s*(?:×|\bby\b)\s*", assertion.group("dims").rstrip("."), flags=re.IGNORECASE)
            verdict = state.assert_shape(assertion.group("name"), dims)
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
        started = False
        for token in sentence.toks[1:-1]:
            if not started:
                if token.is_word("be"):
                    started = True
                continue
            if token.kind != "WORD" or token.low in {"relu", "softmax", "of"}:
                continue
            binding = compiler.scope.find(token.low)
            if binding is not None and binding.type != "tensor":
                raise ValueError(f'"{token.text}" is {compiler.describe(binding.type)}, not a tensor.')
        node = state.bind(name, expression.group("expr"))
        _runtime_shape(node.type)
        sources = []
        for dependency in node.dependencies():
            source = compiler.scope.find(dependency)
            if source is None:
                raise ValueError(f'Tensor "{dependency}" has not been declared.')
            compiler.read_binding(source)
            compiler.affects(None, ("var", source), source)
            sources.append(source)
        return _register_binding(compiler, sentence, name, node.type, node, sources=sources)
    except (ValueError, TypeError) as error:
        sentence.fail(str(error), teach="sentence_form")


def check_statement(state, text):
    text = text.strip()
    declaration = _DECLARATION.fullmatch(text)
    if declaration:
        name, kind, first, second, _fill = declaration.groups()
        dimensions = (first, second) if kind.casefold() == "matrix" else (first,)
        if kind.casefold() == "matrix" and second is None:
            raise ValueError("A matrix needs two dimensions, written 'rows by columns'.")
        if kind.casefold() == "vector" and second is not None:
            raise ValueError("A vector has one dimension.")
        state.declare(name, kind, dimensions)
        return True
    assertion = _SHAPE_ASSERTION.fullmatch(text)
    if assertion:
        dims = re.split(r"\s*(?:×|\bby\b)\s*", assertion.group("dims").rstrip("."), flags=re.IGNORECASE)
        return state.assert_shape(assertion.group("name"), dims)
    expression = _EXPRESSION.fullmatch(text)
    if expression:
        state.bind(expression.group("name"), expression.group("expr"))
        return True
    return False
