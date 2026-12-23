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


def sigmoid_type(value):
    return _as_type(value)


def tanh_type(value):
    return _as_type(value)


def gelu_type(value):
    return _as_type(value)


def silu_type(value):
    return _as_type(value)


def leaky_relu_type(value):
    return _as_type(value)


def layer_norm_type(value):
    return _as_type(value)


def scale_type(value):
    return _as_type(value)


def _reduce_last_type(value):
    tensor_type = _as_type(value)
    if tensor_type.rank == 1:
        raise ShapeError("reduction over a vector needs a rank-zero result, which tensors do not support")
    return TensorType((tensor_type.shape[0],))


def row_sum_type(value):
    return _reduce_last_type(value)


def row_mean_type(value):
    return _reduce_last_type(value)


def row_max_type(value):
    return _reduce_last_type(value)


_EVERY_BACKEND = ("auto", "python", "numpy", "compute", "webgpu", "wgpu", "xdsl")
BACKEND_SUPPORT = {
    **dict.fromkeys(("matmul", "add", "subtract", "multiply", "scale", "transpose", "relu", "leaky_relu",
                     "row_sum", "row_mean"), _EVERY_BACKEND),
    **dict.fromkeys(("softmax", "relu_gradient"), _EVERY_BACKEND),
    **dict.fromkeys(("sigmoid", "tanh", "sigmoid_gradient", "tanh_gradient"),
                    ("auto", "python", "numpy", "compute", "webgpu", "wgpu")),
    **dict.fromkeys(("gelu", "silu", "layer_norm", "row_max"), ("auto", "python", "numpy", "compute")),
}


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
    if name in {"multiply", "*", "hadamard"}:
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
    if name == "sigmoid":
        if len(inputs) != 1:
            raise ShapeError("sigmoid takes one tensor")
        return sigmoid_type(inputs[0])
    if name == "tanh":
        if len(inputs) != 1:
            raise ShapeError("tanh takes one tensor")
        return tanh_type(inputs[0])
    if name == "gelu":
        if len(inputs) != 1:
            raise ShapeError("GELU takes one tensor")
        return gelu_type(inputs[0])
    if name == "silu":
        if len(inputs) != 1:
            raise ShapeError("SiLU takes one tensor")
        return silu_type(inputs[0])
    if name in {"leaky_relu", "leaky relu"}:
        if len(inputs) != 1:
            raise ShapeError("leaky ReLU takes one tensor")
        return leaky_relu_type(inputs[0])
    if name in {"layer_norm", "layernorm", "layer norm"}:
        if len(inputs) != 1:
            raise ShapeError("layer normalization takes one tensor")
        return layer_norm_type(inputs[0])
    if name == "scale":
        if len(inputs) != 1:
            raise ShapeError("scaling takes one tensor")
        return scale_type(inputs[0])
    if name in {"row_sum", "row sum"}:
        if len(inputs) != 1:
            raise ShapeError("row sum takes one matrix")
        return row_sum_type(inputs[0])
    if name in {"row_mean", "row mean"}:
        if len(inputs) != 1:
            raise ShapeError("row mean takes one matrix")
        return row_mean_type(inputs[0])
    if name in {"row_max", "row max"}:
        if len(inputs) != 1:
            raise ShapeError("row max takes one matrix")
        return row_max_type(inputs[0])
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
        from ..native import gpu_kernels
        try:
            if capabilities is None:
                capabilities = gpu_kernels.measure_device()
            if selected is None:
                selected = gpu_kernels.graphics_card()
        except compute.BackendUnavailable as error:
            raise ShapeError(str(error)) from error
    return capabilities, selected


def _scalar_tensor(value, rank):
    scalar = _to_float(value)
    return Tensor([scalar]) if rank == 1 else Tensor([[scalar]])


def _compute_real_eval(tensor, fn, expected_type):
    from .._real import RealValue

    real_inputs = _compute_values(tensor)
    if tensor.type.rank == 1:
        raw = [item.value for item in real_inputs]
    else:
        raw = [[item.value for item in row] for row in real_inputs]
    output = fn(raw)
    if expected_type.rank == 1:
        wrapped = tuple(RealValue(item) for item in output)
    else:
        wrapped = tuple(tuple(RealValue(item) for item in row) for row in output)
    return _compute_tensor(wrapped, expected_type)


def _check_supported_backend(operation, backend):
    if backend not in _EVERY_BACKEND:
        raise ValueError("backend must be 'auto', 'python', 'numpy', 'compute', 'webgpu', 'wgpu', or 'xdsl'")
    if backend not in BACKEND_SUPPORT[operation]:
        raise ShapeError(f"{operation} is not supported by the {backend} backend")


def _graphics_card(operation, tensor, upstream=None):
    from ..native import compute, gpu_kernels

    try:
        return _wrap_result(gpu_kernels.execute(operation, tensor, upstream), tensor.type)
    except (compute.ComputeError, gpu_kernels.KernelError) as error:
        raise ShapeError(str(error)) from error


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
        left_matrix = Tensor([list(a.data)]) if a.type.rank == 1 else a
        right_matrix = Tensor([[value] for value in b.data]) if b.type.rank == 1 else b
        try:
            result = native_compute.matmul(_compute_values(left_matrix), _compute_values(right_matrix), *compute_options)
        except native_compute.ComputeError as error:
            raise ShapeError(str(error)) from error
        if a.type.rank == 1:
            return _compute_tensor(result.values[0], expected)
        if b.type.rank == 1:
            return _compute_tensor(tuple(row[0] for row in result.values), expected)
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
        vector = list(data)
        if len(output_shape) == 1:
            return vector * output_shape[0] if len(vector) == 1 else vector
        rows, cols = output_shape
        if len(vector) == 1:
            vector = vector * cols
        return [list(vector) for _ in range(rows)]
    rows, cols = output_shape
    result = [list(data[0]) for _ in range(rows)] if source_type.shape[0] == Dimension(1) else [list(row) for row in data]
    if source_type.shape[1] == Dimension(1):
        result = [[row[0]] * cols for row in result]
    return result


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
        negated = multiply(b, _scalar_tensor(-1.0, b.type.rank), backend, capabilities, compute_backend)
        return add(a, negated, backend, capabilities, compute_backend)
    if expected.shape.element_count is None:
        raise ShapeError("runtime tensor operations require resolved dimensions")
    numpy = _use_numpy(backend)
    if numpy is None:
        data = _python_subtract(a, b, expected)
    else:
        data = (numpy.asarray(a.data, dtype=numpy.float64) - numpy.asarray(b.data, dtype=numpy.float64)).tolist()
    return _wrap_result(data, expected)


def scale(value, factor, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    scalar = _to_float(factor)
    return multiply(tensor, _scalar_tensor(scalar, tensor.type.rank), backend, capabilities, compute_backend)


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


def relu_gradient(value, upstream, backend="auto", capabilities=None, compute_backend=None):
    tensor, gradient = _coerce_tensor(value), _coerce_tensor(upstream)
    if tensor.shape != gradient.shape:
        raise ShapeError("ReLU gradient and input shapes must match")
    _check_supported_backend("relu_gradient", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("relu", tensor, gradient)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_relu_gradient
        return execute_relu_gradient(tensor, gradient)
    if backend == "compute":
        from .._real import RealValue
        t_vals = _compute_values(tensor)
        g_vals = _compute_values(gradient)
        if tensor.type.rank == 1:
            out = tuple(g if x.value > 0.0 else RealValue(0.0) for x, g in zip(t_vals, g_vals))
        else:
            out = tuple(
                tuple(g if x.value > 0.0 else RealValue(0.0) for x, g in zip(tr, gr))
                for tr, gr in zip(t_vals, g_vals)
            )
        return _compute_tensor(out, tensor.type)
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


def _scalar_sigmoid(item):
    if item >= 0.0:
        return 1.0 / (1.0 + math.exp(-item))
    factor = math.exp(item)
    return factor / (1.0 + factor)


def _scalar_gelu(item):
    return 0.5 * item * (1.0 + math.erf(item / math.sqrt(2.0)))


def _scalar_silu(item):
    return item * _scalar_sigmoid(item)


def _map_scalar(tensor, fn):
    if tensor.type.rank == 1:
        return [fn(item) for item in tensor.data]
    return [[fn(item) for item in row] for row in tensor.data]


def sigmoid(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = sigmoid_type(tensor.type)
    _check_supported_backend("sigmoid", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("sigmoid", tensor)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: ([_scalar_sigmoid(x) for x in raw] if tensor.type.rank == 1 else [[_scalar_sigmoid(x) for x in row] for row in raw]), expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        values = numpy.asarray(tensor.data, dtype=numpy.float64)
        positive = values >= 0.0
        result = numpy.empty_like(values)
        result[positive] = 1.0 / (1.0 + numpy.exp(-values[positive]))
        exp_neg = numpy.exp(values[~positive])
        result[~positive] = exp_neg / (1.0 + exp_neg)
        data = result.tolist()
    else:
        data = _map_scalar(tensor, _scalar_sigmoid)
    return _wrap_result(data, expected)


def sigmoid_gradient(value, upstream, backend="auto", capabilities=None, compute_backend=None):
    tensor, gradient = _coerce_tensor(value), _coerce_tensor(upstream)
    if tensor.shape != gradient.shape:
        raise ShapeError("sigmoid gradient and input shapes must match")
    _check_supported_backend("sigmoid_gradient", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("sigmoid", tensor, gradient)
    activated = sigmoid(tensor, backend, capabilities, compute_backend)
    one_minus = subtract(_scalar_tensor(1.0, activated.type.rank), activated, backend, capabilities, compute_backend)
    local = multiply(activated, one_minus, backend, capabilities, compute_backend)
    return multiply(local, gradient, backend, capabilities, compute_backend)


def tanh(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = tanh_type(tensor.type)
    _check_supported_backend("tanh", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("tanh", tensor)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: ([math.tanh(x) for x in raw] if tensor.type.rank == 1 else [[math.tanh(x) for x in row] for row in raw]), expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        data = numpy.tanh(numpy.asarray(tensor.data, dtype=numpy.float64)).tolist()
    else:
        data = _map_scalar(tensor, math.tanh)
    return _wrap_result(data, expected)


def tanh_gradient(value, upstream, backend="auto", capabilities=None, compute_backend=None):
    tensor, gradient = _coerce_tensor(value), _coerce_tensor(upstream)
    if tensor.shape != gradient.shape:
        raise ShapeError("tanh gradient and input shapes must match")
    _check_supported_backend("tanh_gradient", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("tanh", tensor, gradient)
    activated = tanh(tensor, backend, capabilities, compute_backend)
    squared = multiply(activated, activated, backend, capabilities, compute_backend)
    local = subtract(_scalar_tensor(1.0, activated.type.rank), squared, backend, capabilities, compute_backend)
    return multiply(local, gradient, backend, capabilities, compute_backend)


def gelu(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = gelu_type(tensor.type)
    _check_supported_backend("gelu", backend)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: ([_scalar_gelu(x) for x in raw] if tensor.type.rank == 1 else [[_scalar_gelu(x) for x in row] for row in raw]), expected)
    _use_numpy(backend)
    data = _map_scalar(tensor, _scalar_gelu)
    return _wrap_result(data, expected)


def silu(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = silu_type(tensor.type)
    _check_supported_backend("silu", backend)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: ([_scalar_silu(x) for x in raw] if tensor.type.rank == 1 else [[_scalar_silu(x) for x in row] for row in raw]), expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        values = numpy.asarray(tensor.data, dtype=numpy.float64)
        sig = numpy.asarray(sigmoid(tensor, "numpy").data, dtype=numpy.float64)
        data = (values * sig).tolist()
    else:
        data = _map_scalar(tensor, _scalar_silu)
    return _wrap_result(data, expected)


def leaky_relu(value, alpha=0.01, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    slope = _to_float(alpha)
    if slope < 0.0:
        raise ShapeError("leaky ReLU slope must be non-negative")
    expected = leaky_relu_type(tensor.type)
    _check_supported_backend("leaky_relu", backend)
    if backend in {"xdsl", "compute", "webgpu", "wgpu"}:
        positive = relu(tensor, backend, capabilities, compute_backend)
        negated = multiply(tensor, _scalar_tensor(-1.0, tensor.type.rank), backend, capabilities, compute_backend)
        negative_part = relu(negated, backend, capabilities, compute_backend)
        scaled_negative = multiply(negative_part, _scalar_tensor(-slope, tensor.type.rank), backend, capabilities, compute_backend)
        return add(positive, scaled_negative, backend, capabilities, compute_backend)
    numpy = _use_numpy(backend)
    if numpy is not None:
        values = numpy.asarray(tensor.data, dtype=numpy.float64)
        data = numpy.where(values >= 0.0, values, slope * values).tolist()
    else:
        data = _map_scalar(tensor, lambda x: x if x >= 0.0 else slope * x)
    return _wrap_result(data, expected)


def _normalize_row(values, eps):
    mean = sum(values) / len(values)
    variance = sum((item - mean) ** 2 for item in values) / len(values)
    scale_inv = 1.0 / math.sqrt(variance + eps)
    return [(item - mean) * scale_inv for item in values]


def layer_norm(value, eps=1e-5, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    epsilon = _to_float(eps)
    if epsilon <= 0.0:
        raise ShapeError("layer normalization epsilon must be positive")
    expected = layer_norm_type(tensor.type)
    _check_supported_backend("layer_norm", backend)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: (_normalize_row(raw, epsilon) if tensor.type.rank == 1 else [_normalize_row(row, epsilon) for row in raw]), expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        values = numpy.asarray(tensor.data, dtype=numpy.float64)
        mean = numpy.mean(values, axis=-1, keepdims=True)
        variance = numpy.mean((values - mean) ** 2, axis=-1, keepdims=True)
        data = ((values - mean) / numpy.sqrt(variance + epsilon)).tolist()
    elif tensor.type.rank == 1:
        data = _normalize_row(tensor.data, epsilon)
    else:
        data = [_normalize_row(row, epsilon) for row in tensor.data]
    return _wrap_result(data, expected)


def row_sum(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = row_sum_type(tensor.type)
    _check_supported_backend("row_sum", backend)
    if backend in {"xdsl", "compute", "webgpu", "wgpu"}:
        ones = Tensor([1.0] * len(tensor.data[0]))
        return matmul(tensor, ones, backend, capabilities, compute_backend)
    numpy = _use_numpy(backend)
    if numpy is not None:
        data = numpy.sum(numpy.asarray(tensor.data, dtype=numpy.float64), axis=1).tolist()
    else:
        data = [sum(row) for row in tensor.data]
    return _wrap_result(data, expected)


def row_mean(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = row_mean_type(tensor.type)
    _check_supported_backend("row_mean", backend)
    cols = len(tensor.data[0])
    if backend in {"xdsl", "compute", "webgpu", "wgpu"}:
        weights = Tensor([1.0 / cols] * cols)
        return matmul(tensor, weights, backend, capabilities, compute_backend)
    numpy = _use_numpy(backend)
    if numpy is not None:
        data = numpy.mean(numpy.asarray(tensor.data, dtype=numpy.float64), axis=1).tolist()
    else:
        data = [sum(row) / cols for row in tensor.data]
    return _wrap_result(data, expected)


def row_max(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = row_max_type(tensor.type)
    _check_supported_backend("row_max", backend)
    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: [max(row) for row in raw], expected)
    numpy = _use_numpy(backend)
    if numpy is not None:
        data = numpy.max(numpy.asarray(tensor.data, dtype=numpy.float64), axis=1).tolist()
    else:
        data = [max(row) for row in tensor.data]
    return _wrap_result(data, expected)


def softmax(value, backend="auto", capabilities=None, compute_backend=None):
    tensor = _coerce_tensor(value)
    expected = softmax_type(tensor.type)
    _check_supported_backend("softmax", backend)
    if backend in {"webgpu", "wgpu"}:
        return _graphics_card("softmax", tensor)
    if backend == "xdsl":
        from ..native.tensor_mlir import execute_softmax
        return execute_softmax(tensor)

    def normalize(values):
        peak = max(values)
        weights = [math.exp(item - peak) for item in values]
        total = sum(weights)
        return [weight / total for weight in weights]

    if backend == "compute":
        return _compute_real_eval(tensor, lambda raw: (normalize(raw) if tensor.type.rank == 1 else [normalize(row) for row in raw]), expected)
    numpy = _use_numpy(backend)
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
    "MAX_TENSOR_ELEMENTS", "BACKEND_SUPPORT", "Dimension", "SymbolicShape", "TensorType", "ShapeError",
    "ShapeContext", "Tensor", "matmul_type", "broadcast_type", "transpose_type",
    "multiply_type", "relu_type", "softmax_type", "sigmoid_type", "tanh_type", "gelu_type", "silu_type",
    "leaky_relu_type", "layer_norm_type", "scale_type", "row_sum_type", "row_mean_type", "row_max_type",
    "infer", "matmul", "add", "subtract", "multiply", "scale", "transpose",
    "relu", "relu_gradient", "leaky_relu", "softmax", "sigmoid", "sigmoid_gradient", "tanh", "tanh_gradient",
    "gelu", "silu", "layer_norm", "row_sum", "row_mean", "row_max",
]
