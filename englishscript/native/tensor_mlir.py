from __future__ import annotations

from dataclasses import dataclass
from itertools import product
import math
from typing import Any

from ..libraries import tensors

MAX_UNROLLED_RELU_ELEMENTS = 4096
MAX_UNROLLED_OPERATIONS = 65536


class TensorMLIRError(ValueError):
    pass


@dataclass(frozen=True)
class LoweredTensorKernel:
    ir: str
    size: int
    type: tensors.TensorType


@dataclass(frozen=True)
class _Xdsl:
    Context: Any
    arith: Any
    builtin: Any
    func: Any
    math: Any
    tensor: Any
    MathFunctions: Any
    Interpreter: Any
    register_implementations: Any
    ShapedArray: Any
    TypedPtr: Any
    Parser: Any


def _xdsl():
    try:
        from xdsl.context import Context
        from xdsl.dialects import arith, builtin, func, math, tensor as tensor_dialect
        from xdsl.interpreter import Interpreter
        from xdsl.interpreters.math import MathFunctions
        from xdsl.interpreters import register_implementations
        from xdsl.interpreters.shaped_array import ShapedArray
        from xdsl.interpreters.utils.ptr import TypedPtr
        from xdsl.parser import Parser
    except ImportError as error:
        raise TensorMLIRError("install the optional xdsl package to lower tensor kernels") from error
    return _Xdsl(Context, arith, builtin, func, math, tensor_dialect, MathFunctions, Interpreter, register_implementations, ShapedArray, TypedPtr, Parser)


def _coordinates(shape):
    return tuple(product(*(range(size) for size in shape)))


def _tensor_type(shape):
    return "tensor<" + "x".join(str(size) for size in shape) + "xf64>"


def _indices(lines, name, coordinates):
    values = []
    for axis, coordinate in enumerate(coordinates):
        value = f"%{name}_{axis}"
        lines.append(f"    {value} = arith.constant {coordinate} : index")
        values.append(value)
    return ", ".join(values)


def _extract(lines, source, tensor_type, name, coordinates):
    indices = _indices(lines, name, coordinates)
    result = f"%{name}"
    lines.append(f"    {result} = tensor.extract {source}[{indices}] : {tensor_type}")
    return result


def _insert(lines, result, current, tensor_type, name, coordinates):
    indices = _indices(lines, f"{name}_out", coordinates)
    updated = f"%{name}_out"
    lines.append(f"    {updated} = tensor.insert {result} into {current}[{indices}] : {tensor_type}")
    return updated


def _module_source(name, input_types, output_type, emit):
    arguments = ", ".join(f"%arg{i}: {value}" for i, value in enumerate(input_types))
    result_annotation = f" -> {output_type}" if output_type else ""
    lines = ["builtin.module {", f"  func.func @{name}({arguments}){result_annotation} {{"]
    result = emit(lines)
    if output_type:
        lines.append(f"    func.return {result} : {output_type}")
    else:
        lines.append("    func.return")
    lines.extend(("  }", "}"))
    return "\n".join(lines)


def _lowered_module(source):
    xdsl = _xdsl()
    context = xdsl.Context()
    for dialect in (xdsl.builtin.Builtin, xdsl.arith.Arith, xdsl.func.Func, xdsl.math.Math, xdsl.tensor.Tensor):
        context.load_dialect(dialect)
    module = xdsl.Parser(context, source).parse_module()
    module.verify()
    return xdsl, context, module


def _value(value):
    tensor = value if isinstance(value, tensors.Tensor) else tensors.Tensor(value)
    shape = tuple(dimension.value for dimension in tensor.shape)
    if any(not isinstance(dimension, int) for dimension in shape):
        raise TensorMLIRError("xDSL lowering requires resolved tensor dimensions")
    size = math.prod(shape)
    if size > MAX_UNROLLED_RELU_ELEMENTS:
        raise TensorMLIRError(f"unrolled tensor lowering is limited to {MAX_UNROLLED_RELU_ELEMENTS} elements")
    return tensor, shape, size


def _resolve_type(expected, actual):
    return tensors.TensorType(tuple(actual), expected.dtype)


def _finish(value, result_type, result):
    return tensors.Tensor(result, _resolve_type(result_type, value.type.shape.dimensions if isinstance(value, tensors.Tensor) else result_type.shape.dimensions))


def _run(name, args, shapes, output_shape, emit, operation_count):
    if operation_count > MAX_UNROLLED_OPERATIONS:
        raise TensorMLIRError(f"unrolled tensor operation is limited to {MAX_UNROLLED_OPERATIONS} scalar operations")
    input_types = tuple(_tensor_type(shape) for shape in shapes)
    output_type = _tensor_type(output_shape)
    source = _module_source(name, input_types, output_type, emit)
    xdsl, context, module = _lowered_module(source)
    interpreter = xdsl.Interpreter(module)
    xdsl.register_implementations(interpreter, context)
    interpreter.register_implementations(xdsl.MathFunctions())
    runtime_args = tuple(xdsl.ShapedArray(xdsl.TypedPtr.new(_flatten(arg.data), xtype=xdsl.builtin.f64), list(shape)) for arg, shape in zip(args, shapes, strict=True))
    (result,) = interpreter.call_op(name, runtime_args)
    return result.data


def _flatten(data):
    if data and isinstance(data[0], tuple):
        return tuple(value for row in data for value in row)
    return tuple(data)


def _nest(values, shape):
    if len(shape) == 1:
        return values
    return [values[start:start + shape[1]] for start in range(0, len(values), shape[1])]


def _relu_scalar(lines, item, name):
    result = f"%{name}_positive"
    lines.append(f"    {result} = arith.maximumf {item}, %zero : f64")
    return result


def _build_unary(name, tensor, shape, scalar_emit):
    tensor_type = _tensor_type(shape)
    coords = _coordinates(shape)

    def emit(lines):
        lines.append("    %zero = arith.constant 0.0 : f64")
        lines.append(f"    %empty = tensor.empty() : {tensor_type}")
        current = "%empty"
        for n, coord in enumerate(coords):
            item = _extract(lines, "%arg0", tensor_type, f"value{n}", coord)
            result = scalar_emit(lines, item, f"item{n}")
            current = _insert(lines, result, current, tensor_type, f"insert{n}", coord)
        return current

    data = _run(name, (tensor,), (shape,), shape, emit, len(coords))
    return tensors.Tensor(_nest(data, shape), tensor.type)


def lower_relu(value):
    tensor, shape, size = _value(value)
    result_type = _tensor_type(shape)

    def emit(lines):
        lines.append("    %zero = arith.constant 0.0 : f64")
        lines.append(f"    %empty = tensor.empty() : {result_type}")
        current = "%empty"
        for index, coord in enumerate(_coordinates(shape)):
            item = _extract(lines, "%arg0", result_type, f"value{index}", coord)
            result = _relu_scalar(lines, item, f"positive{index}")
            current = _insert(lines, result, current, result_type, f"insert{index}", coord)
        return current

    _, _, module = _lowered_module(_module_source("relu", (result_type,), result_type, emit))
    return LoweredTensorKernel(str(module), size, tensor.type)


def execute_relu(value):
    tensor, shape, _ = _value(value)
    return _build_unary("relu", tensor, shape, _relu_scalar)


def execute_relu_gradient(value, upstream):
    tensor, shape, _ = _value(value)
    gradient, gradient_shape, _ = _value(upstream)
    if gradient_shape != shape:
        raise TensorMLIRError("ReLU gradient and input shapes must match")

    tensor_type = _tensor_type(shape)
    output_type = tensor_type
    coords = _coordinates(shape)

    def emit(lines):
        lines.append("    %zero = arith.constant 0.0 : f64")
        lines.append(f"    %empty = tensor.empty() : {output_type}")
        current = "%empty"
        for n, coord in enumerate(coords):
            item = _extract(lines, "%arg0", tensor_type, f"value{n}", coord)
            grad = _extract(lines, "%arg1", tensor_type, f"upstream{n}", coord)
            condition = f"%positive{n}"
            lines.append(f"    {condition} = arith.cmpf ogt, {item}, %zero : f64")
            result = f"%gradient{n}"
            lines.append(f"    {result} = arith.select {condition}, {grad}, %zero : f64")
            current = _insert(lines, result, current, output_type, f"insert{n}", coord)
        return current

    data = _run("relu_gradient", (tensor, gradient), (shape, shape), shape, emit, len(coords))
    return tensors.Tensor(_nest(data, shape), tensor.type)


def _execute_elementwise(left, right, name, arithmetic):
    a, ashape, _ = _value(left)
    b, bshape, _ = _value(right)
    result_type = tensors.broadcast_type(a.type, b.type)
    output_shape = tuple(d.value for d in result_type.shape)
    rank = len(output_shape)

    def source_coord(coord, shape):
        aligned = (1,) * (rank - len(shape)) + shape
        return tuple(0 if dim == 1 else position for dim, position in zip(aligned, coord, strict=True))[rank - len(shape):]

    atype, btype, outtype = _tensor_type(ashape), _tensor_type(bshape), _tensor_type(output_shape)
    coords = _coordinates(output_shape)

    def emit(lines):
        lines.append(f"    %empty = tensor.empty() : {outtype}")
        current = "%empty"
        for n, coord in enumerate(coords):
            av = _extract(lines, "%arg0", atype, f"left{n}", source_coord(coord, ashape))
            bv = _extract(lines, "%arg1", btype, f"right{n}", source_coord(coord, bshape))
            result = f"%sum{n}"
            lines.append(f"    {result} = arith.{arithmetic} {av}, {bv} : f64")
            current = _insert(lines, result, current, outtype, f"insert{n}", coord)
        return current

    data = _run(name, (a, b), (ashape, bshape), output_shape, emit, len(coords))
    return tensors.Tensor(_nest(data, output_shape), result_type)


def execute_add(left, right):
    return _execute_elementwise(left, right, "add", "addf")


def execute_multiply(left, right):
    return _execute_elementwise(left, right, "multiply", "mulf")


def execute_transpose(value):
    tensor, shape, _ = _value(value)
    if len(shape) == 1:
        return tensor
    output_shape = tuple(reversed(shape))
    input_type, output_type = _tensor_type(shape), _tensor_type(output_shape)
    coords = _coordinates(output_shape)

    def emit(lines):
        lines.append(f"    %empty = tensor.empty() : {output_type}")
        current = "%empty"
        for n, coord in enumerate(coords):
            source = tuple(reversed(coord))
            item = _extract(lines, "%arg0", input_type, f"value{n}", source)
            current = _insert(lines, item, current, output_type, f"insert{n}", coord)
        return current

    data = _run("transpose", (tensor,), (shape,), output_shape, emit, len(coords))
    return tensors.Tensor(_nest(data, output_shape), tensors.transpose_type(tensor.type))


def execute_matmul(left, right):
    a, ashape, _ = _value(left)
    b, bshape, _ = _value(right)
    result_type = tensors.matmul_type(a.type, b.type)
    output_shape = tuple(d.value for d in result_type.shape)
    if len(ashape) == 1:
        contracted = ashape[0]
    else:
        contracted = ashape[1]
    atype, btype, outtype = _tensor_type(ashape), _tensor_type(bshape), _tensor_type(output_shape)

    def emit(lines):
        lines.append("    %zero = arith.constant 0.0 : f64")
        lines.append(f"    %empty = tensor.empty() : {outtype}")
        current = "%empty"
        for n, out_coord in enumerate(_coordinates(output_shape)):
            total = "%zero"
            for k in range(contracted):
                ac = (k,) if len(ashape) == 1 else (out_coord[0], k)
                bc = (k,) if len(bshape) == 1 else (k, out_coord[0] if len(bshape) == 1 else out_coord[-1])
                av = _extract(lines, "%arg0", atype, f"left{n}_{k}", ac)
                bv = _extract(lines, "%arg1", btype, f"right{n}_{k}", bc)
                product_value = f"%product{n}_{k}"
                lines.append(f"    {product_value} = arith.mulf {av}, {bv} : f64")
                sum_value = f"%sum{n}_{k}"
                lines.append(f"    {sum_value} = arith.addf {total}, {product_value} : f64")
                total = sum_value
            current = _insert(lines, total, current, outtype, f"insert{n}", out_coord)
        return current

    operation_count = len(_coordinates(output_shape)) * contracted
    data = _run("matmul", (a, b), (ashape, bshape), output_shape, emit, operation_count)
    return tensors.Tensor(_nest(data, output_shape), result_type)


def _softmax_emit(shape):
    tensor_type = _tensor_type(shape)
    rows = ((tuple((index,) for index in range(shape[0])),) if len(shape) == 1 else
            tuple(tuple((row, column) for column in range(shape[1])) for row in range(shape[0])))

    def emit(lines):
        lines.append("    %zero = arith.constant 0.0 : f64")
        lines.append(f"    %empty = tensor.empty() : {tensor_type}")
        current = "%empty"
        next_index = 0
        for row in rows:
            values = []
            for coord in row:
                values.append(_extract(lines, "%arg0", tensor_type, f"value{next_index}", coord))
                next_index += 1
            peak = values[0]
            for index, value in enumerate(values[1:]):
                maximum = f"%peak{next_index}_{index}"
                lines.append(f"    {maximum} = arith.maximumf {peak}, {value} : f64")
                peak = maximum
            weights = []
            total = "%zero"
            for index, value in enumerate(values):
                shifted = f"%shifted{next_index}_{index}"
                weight = f"%weight{next_index}_{index}"
                subtotal = f"%total{next_index}_{index}"
                lines.append(f"    {shifted} = arith.subf {value}, {peak} : f64")
                lines.append(f"    {weight} = math.exp {shifted} : f64")
                lines.append(f"    {subtotal} = arith.addf {total}, {weight} : f64")
                weights.append(weight)
                total = subtotal
            for index, (coord, weight) in enumerate(zip(row, weights, strict=True)):
                result = f"%probability{next_index}_{index}"
                lines.append(f"    {result} = arith.divf {weight}, {total} : f64")
                current = _insert(lines, result, current, tensor_type, f"insert{next_index}", coord)
                next_index += 1
        return current

    return emit


def _softmax_operation_count(shape):
    row_count = 1 if len(shape) == 1 else shape[0]
    row_width = shape[0] if len(shape) == 1 else shape[1]
    return row_count * (row_width * 4 + max(0, row_width - 1))


def lower_softmax(value):
    tensor, shape, size = _value(value)
    count = _softmax_operation_count(shape)
    if count > MAX_UNROLLED_OPERATIONS:
        raise TensorMLIRError(f"unrolled tensor operation is limited to {MAX_UNROLLED_OPERATIONS} scalar operations")
    tensor_type = _tensor_type(shape)
    _, _, module = _lowered_module(_module_source("softmax", (tensor_type,), tensor_type, _softmax_emit(shape)))
    return LoweredTensorKernel(str(module), size, tensor.type)


def execute_softmax(value):
    tensor, shape, _ = _value(value)
    count = _softmax_operation_count(shape)
    data = _run("softmax", (tensor,), (shape,), shape, _softmax_emit(shape), count)
    return tensors.Tensor(_nest(data, shape), tensor.type)


__all__ = ["MAX_UNROLLED_RELU_ELEMENTS", "MAX_UNROLLED_OPERATIONS", "TensorMLIRError", "LoweredTensorKernel", "lower_relu", "lower_softmax", "execute_relu", "execute_relu_gradient", "execute_add", "execute_multiply", "execute_transpose", "execute_matmul", "execute_softmax"]
