from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable

NAME = "tensors"
SOURCE = ""
MAX_TENSOR_ELEMENTS = 4_000_000


class ShapeError(ValueError):
    pass


def _dimension(value):
    return value if isinstance(value, Dimension) else Dimension(value)


@dataclass(frozen=True)
class Dimension:
    value: int | str

    def __post_init__(self):
        value = self.value
        if isinstance(value, bool):
            raise ShapeError("a dimension must be a positive whole number or a symbol")
        if isinstance(value, int):
            if value < 1:
                raise ShapeError("tensor dimensions must be positive")
        elif isinstance(value, str):
            if not value or not value.isidentifier():
                raise ShapeError(f"invalid dimension symbol: {value!r}")
        else:
            raise ShapeError("a dimension must be a positive whole number or a symbol")

    @classmethod
    def of(cls, value):
        return _dimension(value)

    @property
    def symbolic(self):
        return isinstance(self.value, str)

    def __str__(self):
        return str(self.value)


@dataclass(frozen=True)
class SymbolicShape:
    dimensions: tuple[Dimension, ...]

    def __init__(self, dimensions: Iterable[int | str | Dimension]):
        dims = tuple(_dimension(value) for value in dimensions)
        if not 1 <= len(dims) <= 2:
            raise ShapeError("only rank-one and rank-two tensors are supported")
        object.__setattr__(self, "dimensions", dims)

    @property
    def rank(self):
        return len(self.dimensions)

    @property
    def dims(self):
        return self.dimensions

    @property
    def element_count(self):
        if any(d.symbolic for d in self.dimensions):
            return None
        return math.prod(d.value for d in self.dimensions)

    def __iter__(self):
        return iter(self.dimensions)

    def __len__(self):
        return len(self.dimensions)

    def __getitem__(self, index):
        return self.dimensions[index]

    def __str__(self):
        return " × ".join(map(str, self.dimensions))


@dataclass(frozen=True)
class TensorType:
    shape: SymbolicShape
    dtype: str = "real"

    def __init__(self, shape, dtype="real"):
        normalized = shape if isinstance(shape, SymbolicShape) else SymbolicShape(shape)
        if dtype not in {"real", "float", "float32", "float64"}:
            raise ShapeError("tensor elements must have a real floating-point type")
        _check_elements(normalized)
        object.__setattr__(self, "shape", normalized)
        object.__setattr__(self, "dtype", "real")

    @property
    def rank(self):
        return self.shape.rank

    def __str__(self):
        return f"Tensor[{self.shape}; real]"


class ShapeContext:
    def __init__(self):
        self._parent: dict[str, str] = {}
        self._value: dict[str, int] = {}

    def _root(self, symbol):
        parent = self._parent.setdefault(symbol, symbol)
        if parent != symbol:
            self._parent[symbol] = self._root(parent)
        return self._parent[symbol]

    def resolve(self, dimension):
        dim = _dimension(dimension)
        if not dim.symbolic:
            return dim
        root = self._root(dim.value)
        return Dimension(self._value[root]) if root in self._value else Dimension(root)

    def unify(self, left, right):
        a, b = self.resolve(left), self.resolve(right)
        if a == b:
            return a
        if not a.symbolic and not b.symbolic:
            raise ShapeError(f"dimensions do not match: {a} and {b}")
        if a.symbolic and not b.symbolic:
            self._value[self._root(a.value)] = b.value
            return b
        if b.symbolic and not a.symbolic:
            self._value[self._root(b.value)] = a.value
            return a
        ar, br = self._root(a.value), self._root(b.value)
        if ar != br:
            if ar in self._value and br in self._value and self._value[ar] != self._value[br]:
                raise ShapeError(f"dimensions do not match: {self._value[ar]} and {self._value[br]}")
            self._parent[br] = ar
            if br in self._value:
                self._value[ar] = self._value.pop(br)
        return Dimension(ar)


def _as_type(value):
    if isinstance(value, TensorType):
        return value
    raise ShapeError("shape inference expects TensorType inputs")


def _check_elements(shape):
    count = shape.element_count
    if count is not None and count > MAX_TENSOR_ELEMENTS:
        raise ShapeError(f"tensor would contain {count} elements; limit is {MAX_TENSOR_ELEMENTS}")


def matmul_type(left, right, context=None):
    a, b = _as_type(left), _as_type(right)
    if a.rank == b.rank == 1:
        raise ShapeError("vector dot products need rank-zero results, which tensors do not support")
    context = context or ShapeContext()
    if a.rank == 1:
        context.unify(a.shape[0], b.shape[0])
        result = TensorType((b.shape[1],))
    elif b.rank == 1:
        context.unify(a.shape[1], b.shape[0])
        result = TensorType((a.shape[0],))
    else:
        context.unify(a.shape[1], b.shape[0])
        result = TensorType((context.resolve(a.shape[0]), context.resolve(b.shape[1])))
    _check_elements(result.shape)
    return result


def _broadcast_dim(left, right, context):
    a, b = context.resolve(left), context.resolve(right)
    if a == b:
        return a
    if a == Dimension(1):
        return b
    if b == Dimension(1):
        return a
    return context.unify(a, b)


def broadcast_type(left, right, context=None):
    a, b = _as_type(left), _as_type(right)
    context = context or ShapeContext()
    rank = max(a.rank, b.rank)
    ashape = (Dimension(1),) * (rank - a.rank) + a.shape.dimensions
    bshape = (Dimension(1),) * (rank - b.rank) + b.shape.dimensions
    result = TensorType(tuple(_broadcast_dim(x, y, context) for x, y in zip(ashape, bshape)))
    _check_elements(result.shape)
    return result


def multiply_type(left, right, context=None):
    return broadcast_type(left, right, context)


def transpose_type(value):
    tensor_type = _as_type(value)
    if tensor_type.rank == 1:
        return tensor_type
    return TensorType(tuple(reversed(tensor_type.shape.dimensions)))


def relu_type(value):
    return _as_type(value)


def softmax_type(value):
    return _as_type(value)


def infer(operation, *inputs, context=None):
    name = operation.lower()
    if name in {"matmul", "@", "multiplied by"}:
        if len(inputs) != 2:
            raise ShapeError("matrix multiplication takes two tensors")
        return matmul_type(inputs[0], inputs[1], context)
    if name in {"add", "+"}:
        if len(inputs) != 2:
            raise ShapeError("addition takes two tensors")
        return broadcast_type(inputs[0], inputs[1], context)
    if name in {"subtract", "-"}:
        if len(inputs) != 2:
            raise ShapeError("subtraction takes two tensors")
        return broadcast_type(inputs[0], inputs[1], context)
    if name in {"multiply", "*"}:
        if len(inputs) != 2:
            raise ShapeError("elementwise multiplication takes two tensors")
        return multiply_type(inputs[0], inputs[1], context)
    if name in {"transpose", "ᵀ", "^t"}:
        if len(inputs) != 1:
            raise ShapeError("transpose takes one tensor")
        return transpose_type(inputs[0])
    if name == "relu":
        if len(inputs) != 1:
            raise ShapeError("ReLU takes one tensor")
        return relu_type(inputs[0])
    if name == "softmax":
        if len(inputs) != 1:
            raise ShapeError("softmax takes one tensor")
        return softmax_type(inputs[0])
    raise ShapeError(f"unknown tensor operation: {operation}")


def _to_float(value):
    if isinstance(value, bool):
        raise ShapeError("tensor values must be finite real numbers")
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError) as error:
        raise ShapeError("tensor values must be finite real numbers") from error
    if not math.isfinite(result):
        raise ShapeError("tensor values must be finite real numbers")
    return result


def _freeze_data(data):
    if not isinstance(data, (list, tuple)) or not data:
        raise ShapeError("tensor data must be a nonempty vector or matrix")
    nested = isinstance(data[0], (list, tuple))
    if any(isinstance(row, (list, tuple)) != nested for row in data):
        raise ShapeError("tensor data must have one rectangular rank")
    if nested:
        width = len(data[0])
        if width < 1 or any(len(row) != width for row in data):
            raise ShapeError("matrix rows must be nonempty and have equal length")
        shape = SymbolicShape((len(data), width))
        _check_elements(shape)
        frozen = tuple(tuple(_to_float(value) for value in row) for row in data)
    else:
        shape = SymbolicShape((len(data),))
        _check_elements(shape)
        frozen = tuple(_to_float(value) for value in data)
    return frozen, shape


@dataclass(frozen=True)
class Tensor:
    data: tuple
    type: TensorType

    def __init__(self, data, expected_type=None):
        frozen, shape = _freeze_data(data)
        inferred = TensorType(shape)
        if expected_type is not None:
            expected = _as_type(expected_type)
            if expected.rank != inferred.rank:
                raise ShapeError(f"expected rank {expected.rank}, got rank {inferred.rank}")
            context = ShapeContext()
            for wanted, got in zip(expected.shape, inferred.shape):
                context.unify(wanted, got)
            inferred = expected
        object.__setattr__(self, "data", frozen)
        object.__setattr__(self, "type", inferred)

    @property
    def shape(self):
        return SymbolicShape(_runtime_shape(self.data))

    def to_list(self):
        if self.type.rank == 1:
            return list(self.data)
        return [list(row) for row in self.data]


def _runtime_shape(data):
    if data and isinstance(data[0], tuple):
        return len(data), len(data[0])
    return (len(data),)


def _coerce_tensor(value):
    return value if isinstance(value, Tensor) else Tensor(value)


def _use_numpy(backend):
    if backend not in {"auto", "python", "numpy"}:
        raise ValueError("backend must be 'auto', 'python', or 'numpy'")
    if backend == "python":
        return None
    try:
        import numpy
        return numpy
    except ImportError:
        if backend == "numpy":
            raise ShapeError("the NumPy backend was requested but NumPy is unavailable")
        return None


def _wrap_result(data, expected_type):
    result = Tensor(data)
    if result.shape != SymbolicShape(tuple(expected_type.shape)):
        raise ShapeError("numerical backend returned a value with an unexpected shape")
    return result


def _compute_values(tensor):
    from .._real import RealValue

    values = tensor.to_list()
    if tensor.type.rank == 1:
        return tuple(RealValue(value) for value in values)
    return tuple(tuple(RealValue(value) for value in row) for row in values)


def _compute_tensor(values, expected_type):
    if expected_type.rank == 1:
        data = [value.value for value in values]
    else:
        data = [[value.value for value in row] for row in values]
    return _wrap_result(data, expected_type)


def _compute_backend(backend, capabilities=None, compute_backend=None):
    from ..native import compute

    if backend not in {"compute", "webgpu", "wgpu"}:
        return None
    selected = compute_backend
    if backend in {"webgpu", "wgpu"}:
        if capabilities is None:
            raise ShapeError("the WebGPU backend requires explicit measured device capabilities")
        if selected is None:
            selected = compute.WgpuBackend()
    return capabilities, selected


def _python_matmul(a, b):
    if a.type.rank == 1:
        return [sum(x * b.data[k][j] for k, x in enumerate(a.data)) for j in range(len(b.data[0]))]
    if b.type.rank == 1:
        return [sum(x * b.data[k] for k, x in enumerate(row)) for row in a.data]
    return [[sum(a.data[i][k] * b.data[k][j] for k in range(len(b.data))) for j in range(len(b.data[0]))] for i in range(len(a.data))]


def matmul(left, right, backend="auto", capabilities=None, compute_backend=None):
    a, b = _coerce_tensor(left), _coerce_tensor(right)
    expected = matmul_type(a.type, b.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_matmul
        return execute_matmul(a, b)
    compute_options = _compute_backend(backend, capabilities, compute_backend)
    if compute_options is not None:
        from ..native import compute as native_compute
        if a.type.rank != 2 or b.type.rank != 2:
            raise ShapeError("the compute backend supports matrix-by-matrix multiplication only")
        try:
            result = native_compute.matmul(_compute_values(a), _compute_values(b), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        return _compute_tensor(result.values, expected)
    numpy = _use_numpy(backend)
    if numpy is None:
        data = _python_matmul(a, b)
    else:
        data = (numpy.asarray(a.data, dtype=numpy.float64) @ numpy.asarray(b.data, dtype=numpy.float64)).tolist()
        if expected.rank == 1 and isinstance(data, (int, float)):
            data = [data]
    return _wrap_result(data, expected)


def _broadcast_python_data(data, source_type, output_shape):
    if source_type.rank == 1:
        vector = data
        if len(output_shape) == 1:
            return vector
        rows, cols = output_shape
        if len(vector) == 1:
            vector = vector * cols
        return [list(vector) for _ in range(rows)]
    rows, cols = output_shape
    if source_type.shape[0] == Dimension(1):
        return [list(data[0]) for _ in range(rows)]
    if source_type.shape[1] == Dimension(1):
        return [[row[0]] * cols for row in data]
    return [list(row) for row in data]


def _python_add(a, b, expected):
    output_shape = tuple(d.value for d in expected.shape)
    ad = _broadcast_python_data(a.data, a.type, output_shape)
    bd = _broadcast_python_data(b.data, b.type, output_shape)
    if len(output_shape) == 1:
        return [x + y for x, y in zip(ad, bd)]
    return [[x + y for x, y in zip(ar, br)] for ar, br in zip(ad, bd)]


def _python_subtract(a, b, expected):
    output_shape = tuple(d.value for d in expected.shape)
    ad = _broadcast_python_data(a.data, a.type, output_shape)
    bd = _broadcast_python_data(b.data, b.type, output_shape)
    if len(output_shape) == 1:
        return [x - y for x, y in zip(ad, bd)]
    return [[x - y for x, y in zip(ar, br)] for ar, br in zip(ad, bd)]


def add(left, right, backend="auto", capabilities=None, compute_backend=None):
    a, b = _coerce_tensor(left), _coerce_tensor(right)
    expected = broadcast_type(a.type, b.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_add
        return execute_add(a, b)
    compute_options = _compute_backend(backend, capabilities, compute_backend)
    if compute_options is not None:
        from ..native import compute as native_compute
        try:
            result = native_compute.add(_compute_values(a), _compute_values(b), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        return _compute_tensor(result.values, expected)
    if expected.shape.element_count is None:
        raise ShapeError("runtime tensor operations require resolved dimensions")
    numpy = _use_numpy(backend)
    if numpy is None:
        data = _python_add(a, b, expected)
    else:
        data = (numpy.asarray(a.data, dtype=numpy.float64) + numpy.asarray(b.data, dtype=numpy.float64)).tolist()
    return _wrap_result(data, expected)


def subtract(left, right, backend="auto", capabilities=None, compute_backend=None):
    a, b = _coerce_tensor(left), _coerce_tensor(right)
    expected = broadcast_type(a.type, b.type)
    if backend in {"xdsl", "compute", "webgpu", "wgpu"}:
        raise ShapeError(f"subtraction is not supported by the {backend} backend")
    if expected.shape.element_count is None:
        raise ShapeError("runtime tensor operations require resolved dimensions")
    numpy = _use_numpy(backend)
    if numpy is None:
        data = _python_subtract(a, b, expected)
    else:
        data = (numpy.asarray(a.data, dtype=numpy.float64) - numpy.asarray(b.data, dtype=numpy.float64)).tolist()
    return _wrap_result(data, expected)


def multiply(left, right, backend="auto", capabilities=None, compute_backend=None):
    a, b = _coerce_tensor(left), _coerce_tensor(right)
    expected = multiply_type(a.type, b.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_multiply
        return execute_multiply(a, b)
    compute_options = _compute_backend(backend, capabilities, compute_backend)
    if compute_options is not None:
        from ..native import compute as native_compute
        try:
            result = native_compute.multiply(_compute_values(a), _compute_values(b), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        return _compute_tensor(result.values, expected)
    numpy = _use_numpy(backend)
    if numpy is None:
        output_shape = tuple(d.value for d in expected.shape)
        ad = _broadcast_python_data(a.data, a.type, output_shape)
        bd = _broadcast_python_data(b.data, b.type, output_shape)
        if len(output_shape) == 1:
            data = [x * y for x, y in zip(ad, bd)]
        else:
            data = [[x * y for x, y in zip(ar, br)] for ar, br in zip(ad, bd)]
    else:
        data = (numpy.asarray(a.data, dtype=numpy.float64) * numpy.asarray(b.data, dtype=numpy.float64)).tolist()
    return _wrap_result(data, expected)


def transpose(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = transpose_type(tensor.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_transpose
        return execute_transpose(tensor)
    if tensor.type.rank == 1:
        return tensor
    compute_options = _compute_backend(backend, capabilities, compute_backend)
    if compute_options is not None:
        from ..native import compute as native_compute
        try:
            result = native_compute.transpose(_compute_values(tensor), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        return _compute_tensor(result.values, expected)
    numpy = _use_numpy(backend)
    if numpy is None:
        data = [list(row) for row in zip(*tensor.data)]
    else:
        data = numpy.asarray(tensor.data, dtype=numpy.float64).T.tolist()
    return _wrap_result(data, expected)


def relu(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = relu_type(tensor.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_relu
        return execute_relu(tensor)
    compute_options = _compute_backend(backend, capabilities, compute_backend)
    if compute_options is not None:
        from ..native import compute as native_compute
        try:
            result = native_compute.relu(_compute_values(tensor), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        return _compute_tensor(result.values, expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        data = numpy.maximum(numpy.asarray(tensor.data, dtype=numpy.float64), 0.0).tolist()
    elif tensor.type.rank == 1:
        data = [max(0.0, item) for item in tensor.data]
    else:
        data = [[max(0.0, item) for item in row] for row in tensor.data]
    return _wrap_result(data, expected)


def relu_gradient(value, upstream, backend="auto"):
    tensor, gradient = _coerce_tensor(value), _coerce_tensor(upstream)
    if tensor.shape != gradient.shape:
        raise ShapeError("ReLU gradient and input shapes must match")
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_relu_gradient
        return execute_relu_gradient(tensor, gradient)
    numpy = _use_numpy(backend)
    if numpy is None:
        if tensor.type.rank == 1:
            data = [gradient.data[index] if item > 0 else 0.0 for index, item in enumerate(tensor.data)]
        else:
            data = [[gradient.data[row][column] if tensor.data[row][column] > 0 else 0.0
                     for column in range(len(tensor.data[0]))] for row in range(len(tensor.data))]
    else:
        source = numpy.asarray(tensor.data, dtype=numpy.float64)
        cotangent = numpy.asarray(gradient.data, dtype=numpy.float64)
        data = numpy.where(source > 0.0, cotangent, 0.0).tolist()
    return _wrap_result(data, tensor.type)


def softmax(value, backend="auto"):
    tensor = _coerce_tensor(value)
    expected = softmax_type(tensor.type)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_softmax
        return execute_softmax(tensor)
    numpy = _use_numpy(backend)

    def normalize(values):
        peak = max(values)
        weights = [math.exp(item - peak) for item in values]
        total = sum(weights)
        return [weight / total for weight in weights]

    if numpy is not None:
        values = numpy.asarray(tensor.data, dtype=numpy.float64)
        shifted = values - numpy.max(values, axis=-1, keepdims=True)
        weights = numpy.exp(shifted)
        data = (weights / numpy.sum(weights, axis=-1, keepdims=True)).tolist()
    elif tensor.type.rank == 1:
        data = normalize(tensor.data)
    else:
        data = [normalize(row) for row in tensor.data]
    return Tensor(data, expected)


__all__ = [
    "MAX_TENSOR_ELEMENTS", "Dimension", "SymbolicShape", "TensorType", "ShapeError",
    "ShapeContext", "Tensor", "matmul_type", "broadcast_type", "transpose_type",
    "multiply_type", "relu_type", "softmax_type", "infer", "matmul", "add", "subtract", "multiply", "transpose", "relu", "relu_gradient", "softmax",
]
