from __future__ import annotations

from array import array
from dataclasses import dataclass
import math

from ..libraries import tensors
from .mlir_kernels import MAX_INTERPRETED_OPERATIONS, KernelError, parse_kernel, run_kernel

LOWEST = "-1.7976931348623157e+308"


class TensorMLIRError(KernelError):
    pass


@dataclass(frozen=True)
class LoweredTensorKernel:
    ir: str
    size: int
    type: tensors.TensorType


def buffer_type(shape):
    return "memref<" + "x".join(str(size) for size in shape) + "xf64>"


def kernel_source(name, shapes, lines, extra=()):
    """One function whose buffers are called %b0, %b1 and so on, in the order of their shapes."""
    arguments = [f"%b{position}: {buffer_type(shape)}" for position, shape in enumerate(shapes)]
    body = "\n".join(f"    {line}" for line in lines)
    return (f"builtin.module {{\n  func.func @{name}({', '.join([*arguments, *extra])}) {{\n"
            f"{body}\n    func.return\n  }}\n}}")


def every_element(shapes, sources, target, body, dims="i, j"):
    """Work out each element of a buffer; a dimension the target does not name is added up over."""
    maps = ", ".join(f"affine_map<({dims}) -> ({places})>" for _, places in [*sources, target])
    kept = target[1].split(", ")
    kinds = ", ".join('"parallel"' if dim in kept else '"reduction"' for dim in dims.split(", "))
    names = ", ".join(f"%b{buffer}" for buffer, _ in sources)
    kinds_in = ", ".join(buffer_type(shapes[buffer]) for buffer, _ in sources)
    arguments = ", ".join([*(f"%x{position}: f64" for position in range(len(sources))), "%old: f64"])
    return [
        f"linalg.generic {{indexing_maps = [{maps}], iterator_types = [{kinds}]}} "
        f"{f'ins({names} : {kinds_in}) ' if sources else ''}outs(%b{target[0]} : {buffer_type(shapes[target[0]])}) {{",
        f"^bb0({arguments}):",
        *(f"  {line}" for line in body),
        "}",
    ]


def matrix_product(shapes, left, right, target, left_places="i, k", right_places="k, j"):
    return every_element(shapes, [(left, left_places), (right, right_places)], (target, "i, j"), [
        "%product = arith.mulf %x0, %x1 : f64",
        "%sum = arith.addf %old, %product : f64",
        "linalg.yield %sum : f64",
    ], dims="i, k, j")


def places_within(shape, output_shape):
    return ", ".join("0" if size == 1 and whole != 1 else dim
                     for dim, size, whole in zip("ij", shape, output_shape, strict=True))


def row_softmax(shapes, source, target, logarithm=False):
    rows, columns = shapes[source]
    kind = buffer_type(shapes[source])
    kept = "%shifted" if logarithm else "%weight"
    finish = "arith.subf %part, %size : f64" if logarithm else "arith.divf %part, %total : f64"
    return [
        "%first = arith.constant 0 : index",
        "%next = arith.constant 1 : index",
        f"%rows = arith.constant {rows} : index",
        f"%columns = arith.constant {columns} : index",
        "%nothing = arith.constant 0.0 : f64",
        f"%lowest = arith.constant {LOWEST} : f64",
        "scf.for %row = %first to %rows step %next {",
        "  %peak = scf.for %at = %first to %columns step %next iter_args(%highest = %lowest) -> (f64) {",
        f"    %value = memref.load %b{source}[%row, %at] : {kind}",
        "    %higher = arith.maximumf %highest, %value : f64",
        "    scf.yield %higher : f64",
        "  }",
        "  %total = scf.for %at = %first to %columns step %next iter_args(%sum = %nothing) -> (f64) {",
        f"    %value = memref.load %b{source}[%row, %at] : {kind}",
        "    %shifted = arith.subf %value, %peak : f64",
        "    %weight = math.exp %shifted : f64",
        f"    memref.store {kept}, %b{target}[%row, %at] : {kind}",
        "    %larger = arith.addf %sum, %weight : f64",
        "    scf.yield %larger : f64",
        "  }",
        *(["  %size = math.log %total : f64"] if logarithm else []),
        "  scf.for %at = %first to %columns step %next {",
        f"    %part = memref.load %b{target}[%row, %at] : {kind}",
        f"    %share = {finish}",
        f"    memref.store %share, %b{target}[%row, %at] : {kind}",
        "  }",
        "}",
    ]


def _matrix(value):
    """A tensor, its elements in one row after another, and its shape with a list seen as one row."""
    tensor = value if isinstance(value, tensors.Tensor) else tensors.Tensor(value)
    if tensor.type.rank == 1:
        return tensor, array("d", tensor.data), (1, len(tensor.data))
    return tensor, array("d", [item for row in tensor.data for item in row]), (len(tensor.data), len(tensor.data[0]))


def _nest(values, rank, shape):
    if rank == 1:
        return values
    return [values[start:start + shape[1]] for start in range(0, len(values), shape[1])]


def _run(name, inputs, shape, lines, result_type, operation_count):
    source = kernel_source(name, [*(kind for _, kind in inputs), shape], lines)
    try:
        values = run_kernel(source, name, inputs, shape, operation_count)
    except TensorMLIRError:
        raise
    except KernelError as error:
        raise TensorMLIRError(str(error)) from error
    return tensors.Tensor(_nest(values, result_type.rank, shape), result_type)


def _lower(name, value, lines_for):
    tensor, values, shape = _matrix(value)
    shapes = [shape, shape]
    try:
        _, module = parse_kernel(kernel_source(name, shapes, lines_for(shapes)))
    except KernelError as error:
        raise TensorMLIRError(str(error)) from error
    return LoweredTensorKernel(str(module), len(values), tensor.type)


def _relu_lines(shapes):
    return ["%zero = arith.constant 0.0 : f64", *every_element(shapes, [(0, "i, j")], (1, "i, j"), [
        "%positive = arith.maximumf %x0, %zero : f64",
        "linalg.yield %positive : f64",
    ])]


def _softmax_lines(shapes):
    return row_softmax(shapes, 0, 1)


def lower_relu(value):
    return _lower("relu", value, _relu_lines)


def lower_softmax(value):
    return _lower("softmax", value, _softmax_lines)


def execute_relu(value):
    tensor, values, shape = _matrix(value)
    return _run("relu", [(values, shape)], shape, _relu_lines([shape, shape]), tensor.type, len(values))


def execute_softmax(value):
    tensor, values, shape = _matrix(value)
    return _run("softmax", [(values, shape)], shape, _softmax_lines([shape, shape]), tensor.type, 5 * len(values))


def execute_relu_gradient(value, upstream):
    tensor, values, shape = _matrix(value)
    gradient, slopes, gradient_shape = _matrix(upstream)
    if gradient_shape != shape or gradient.type.rank != tensor.type.rank:
        raise TensorMLIRError("ReLU gradient and input shapes must match")
    lines = ["%zero = arith.constant 0.0 : f64",
             *every_element([shape] * 3, [(0, "i, j"), (1, "i, j")], (2, "i, j"), [
                 "%positive = arith.cmpf ogt, %x0, %zero : f64",
                 "%slope = arith.select %positive, %x1, %zero : f64",
                 "linalg.yield %slope : f64",
             ])]
    return _run("relu_gradient", [(values, shape), (slopes, shape)], shape, lines, tensor.type, len(values))


def _execute_elementwise(left, right, name, arithmetic):
    a, left_values, left_shape = _matrix(left)
    b, right_values, right_shape = _matrix(right)
    result_type = tensors.broadcast_type(a.type, b.type)
    shape = tuple(max(pair) for pair in zip(left_shape, right_shape))
    lines = every_element(
        [left_shape, right_shape, shape],
        [(0, places_within(left_shape, shape)), (1, places_within(right_shape, shape))], (2, "i, j"),
        [f"%result = arith.{arithmetic} %x0, %x1 : f64", "linalg.yield %result : f64"])
    return _run(name, [(left_values, left_shape), (right_values, right_shape)], shape, lines, result_type,
                math.prod(shape))


def execute_add(left, right):
    return _execute_elementwise(left, right, "add", "addf")


def execute_multiply(left, right):
    return _execute_elementwise(left, right, "multiply", "mulf")


def execute_transpose(value):
    tensor, values, shape = _matrix(value)
    if tensor.type.rank == 1:
        return tensor
    turned = shape[::-1]
    lines = every_element([shape, turned], [(0, "j, i")], (1, "i, j"), ["linalg.yield %x0 : f64"])
    return _run("transpose", [(values, shape)], turned, lines, tensors.transpose_type(tensor.type), len(values))


def execute_matmul(left, right):
    a, left_values, left_shape = _matrix(left)
    b, right_values, right_shape = _matrix(right)
    result_type = tensors.matmul_type(a.type, b.type)
    if b.type.rank == 1:
        right_shape = right_shape[::-1]
    shape = (left_shape[0], right_shape[1])
    lines = matrix_product([left_shape, right_shape, shape], 0, 1, 2)
    return _run("matmul", [(left_values, left_shape), (right_values, right_shape)], shape, lines, result_type,
                math.prod(shape) * right_shape[0])


__all__ = [
    "MAX_INTERPRETED_OPERATIONS", "TensorMLIRError", "LoweredTensorKernel", "lower_relu", "lower_softmax",
    "execute_relu", "execute_relu_gradient", "execute_add", "execute_multiply", "execute_transpose",
    "execute_matmul", "execute_softmax",
]
