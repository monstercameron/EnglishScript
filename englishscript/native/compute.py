from __future__ import annotations

from dataclasses import dataclass
import importlib
import math
import struct

from .._real import RealValue
from ..libraries.tensors import MAX_TENSOR_ELEMENTS


WGSL_MATMUL = """
struct Parameters {
    rows: u32,
    inner: u32,
    columns: u32,
    padding: u32,
}

@group(0) @binding(0) var<storage, read> left: array<f32>;
@group(0) @binding(1) var<storage, read> right: array<f32>;
@group(0) @binding(2) var<storage, read_write> output: array<f32>;
@group(0) @binding(3) var<uniform> parameters: Parameters;

@compute @workgroup_size(8, 8, 1)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
    let row = id.y;
    let column = id.x;
    if (row >= parameters.rows || column >= parameters.columns) {
        return;
    }
    var total = 0.0;
    for (var index = 0u; index < parameters.inner; index = index + 1u) {
        total = total + left[row * parameters.inner + index] * right[index * parameters.columns + column];
    }
    output[row * parameters.columns + column] = total;
}
"""

WGSL_TRANSPOSE = """
struct Parameters {
    rows: u32,
    columns: u32,
    padding0: u32,
    padding1: u32,
}

@group(0) @binding(0) var<storage, read> input: array<f32>;
@group(0) @binding(1) var<storage, read_write> output: array<f32>;
@group(0) @binding(2) var<uniform> parameters: Parameters;

@compute @workgroup_size(8, 8, 1)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
    let row = id.y;
    let column = id.x;
    if (row >= parameters.rows || column >= parameters.columns) {
        return;
    }
    output[column * parameters.rows + row] = input[row * parameters.columns + column];
}
"""

WGSL_ELEMENTWISE = """
struct Parameters {
    elements: u32,
    operation: u32,
    padding0: u32,
    padding1: u32,
}

@group(0) @binding(0) var<storage, read> left: array<f32>;
@group(0) @binding(1) var<storage, read> right: array<f32>;
@group(0) @binding(2) var<storage, read_write> output: array<f32>;
@group(0) @binding(3) var<uniform> parameters: Parameters;

@compute @workgroup_size(64, 1, 1)
fn main(@builtin(global_invocation_id) id: vec3<u32>) {
    let index = id.x;
    if (index >= parameters.elements) {
        return;
    }
    if (parameters.operation == 0u) {
        output[index] = left[index] + right[index];
    } else if (parameters.operation == 1u) {
        output[index] = left[index] * right[index];
    } else {
        output[index] = max(left[index], 0.0);
    }
}
"""


class ComputeError(ValueError):
    pass


class BackendUnavailable(ComputeError):
    pass


@dataclass(frozen=True)
class DeviceCapabilities:
    available: bool
    unified_memory: bool
    cpu_f32_flops_per_second: float
    gpu_f32_flops_per_second: float
    dispatch_overhead_seconds: float
    transfer_bytes_per_second: float
    max_storage_buffer_bytes: int
    max_workgroups_per_dimension: int

    def __post_init__(self):
        if not isinstance(self.available, bool) or not isinstance(self.unified_memory, bool):
            raise ValueError("Device availability and memory mode must be explicit yes-or-no values.")
        for name in ("cpu_f32_flops_per_second", "gpu_f32_flops_per_second", "transfer_bytes_per_second"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be a finite positive measured rate.")
        overhead = self.dispatch_overhead_seconds
        if isinstance(overhead, bool) or not isinstance(overhead, (int, float)) or not math.isfinite(overhead) or overhead < 0:
            raise ValueError("Dispatch overhead must be a finite non-negative measurement.")
        for name in ("max_storage_buffer_bytes", "max_workgroups_per_dimension"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError(f"{name} must be a positive whole number.")


@dataclass(frozen=True)
class CostEstimate:
    cpu_seconds: float
    gpu_seconds: float
    operations: int
    transfer_bytes: int


@dataclass(frozen=True)
class MatmulResult:
    values: tuple[tuple[RealValue, ...], ...]
    rows: int
    inner: int
    columns: int
    backend: str
    estimate: CostEstimate | None


@dataclass(frozen=True)
class TensorResult:
    values: tuple
    shape: tuple[int, ...]
    backend: str
    estimate: CostEstimate | None


def _matrix(values, name):
    if not isinstance(values, (list, tuple)) or not values:
        raise ComputeError(f"{name} must be a nonempty matrix of approximate real numbers.")
    if any(not isinstance(row, (list, tuple)) or not row for row in values):
        raise ComputeError(f"{name} must be a nonempty rectangular matrix.")
    width = len(values[0])
    if any(len(row) != width for row in values):
        raise ComputeError(f"{name} must be rectangular.")
    if len(values) * width > MAX_TENSOR_ELEMENTS:
        raise ComputeError(f"{name} exceeds the tensor element limit of {MAX_TENSOR_ELEMENTS:,}.")
    if any(type(value) is not RealValue for row in values for value in row):
        raise ComputeError(f"{name} accepts approximate real values only; convert exact values explicitly first.")
    return tuple(tuple(value.value for value in row) for row in values)


def _tensor(values, name):
    if not isinstance(values, (list, tuple)) or not values:
        raise ComputeError(f"{name} must be a nonempty vector or matrix of approximate real numbers.")
    nested = isinstance(values[0], (list, tuple))
    if any(isinstance(item, (list, tuple)) != nested for item in values):
        raise ComputeError(f"{name} must have one rectangular tensor rank.")
    if nested:
        width = len(values[0])
        if width < 1 or any(len(row) != width for row in values):
            raise ComputeError(f"{name} must be a nonempty rectangular matrix.")
        shape = (len(values), width)
        flat = tuple(value.value for row in values for value in row if type(value) is RealValue)
        count = len(values) * width
        if len(flat) != count:
            raise ComputeError(f"{name} accepts approximate real values only; convert exact values explicitly first.")
        frozen = tuple(tuple(value.value for value in row) for row in values)
    else:
        shape = (len(values),)
        flat = tuple(value.value for value in values if type(value) is RealValue)
        if len(flat) != len(values):
            raise ComputeError(f"{name} accepts approximate real values only; convert exact values explicitly first.")
        frozen = tuple(value.value for value in values)
    if math.prod(shape) > MAX_TENSOR_ELEMENTS:
        raise ComputeError(f"{name} exceeds the tensor element limit of {MAX_TENSOR_ELEMENTS:,}.")
    return frozen, shape


def _broadcast_shape(left, right):
    rank = max(len(left), len(right))
    a = (1,) * (rank - len(left)) + left
    b = (1,) * (rank - len(right)) + right
    result = []
    for x, y in zip(a, b):
        if x != y and x != 1 and y != 1:
            raise ComputeError(f"Tensor dimensions do not broadcast: {left} and {right}.")
        result.append(max(x, y))
    shape = tuple(result)
    if math.prod(shape) > MAX_TENSOR_ELEMENTS:
        raise ComputeError(f"The result exceeds the tensor element limit of {MAX_TENSOR_ELEMENTS:,}.")
    return shape


def _flatten_broadcast(data, source_shape, output_shape):
    padded = (1,) * (len(output_shape) - len(source_shape)) + source_shape
    flat = tuple(item for row in data for item in row) if len(source_shape) == 2 else data
    strides = []
    stride = 1
    for size in reversed(padded):
        strides.append(stride)
        stride *= size
    strides.reverse()
    output_indices = ((index,) for index in range(output_shape[0])) if len(output_shape) == 1 else (
        (row, column) for row in range(output_shape[0]) for column in range(output_shape[1]))
    result = []
    for indices in output_indices:
        offset = sum((0 if size == 1 else index) * step
                     for size, index, step in zip(padded, indices, strides))
        result.append(flat[offset])
    return tuple(result)


def _nest(flat, shape):
    if len(shape) == 1:
        return tuple(RealValue(value) for value in flat)
    return tuple(tuple(RealValue(flat[row * shape[1] + column]) for column in range(shape[1]))
                 for row in range(shape[0]))


def _check_dimensions(rows, inner, columns):
    for name, value in (("rows", rows), ("inner", inner), ("columns", columns)):
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            raise ComputeError(f"{name} must be a positive whole number.")
    if any(size > MAX_TENSOR_ELEMENTS for size in (rows * inner, inner * columns, rows * columns)):
        raise ComputeError(f"A matrix exceeds the tensor element limit of {MAX_TENSOR_ELEMENTS:,}.")


def estimate_cost(rows, inner, columns, capabilities):
    _check_dimensions(rows, inner, columns)
    if not isinstance(capabilities, DeviceCapabilities):
        raise ComputeError("A device cost estimate needs explicit device capabilities.")
    operations = 2 * rows * inner * columns
    transfer_bytes = 4 * (rows * inner + inner * columns + rows * columns)
    cpu_seconds = operations / capabilities.cpu_f32_flops_per_second
    transfer_seconds = 0.0 if capabilities.unified_memory else transfer_bytes / capabilities.transfer_bytes_per_second
    gpu_seconds = capabilities.dispatch_overhead_seconds + transfer_seconds + operations / capabilities.gpu_f32_flops_per_second
    return CostEstimate(cpu_seconds, gpu_seconds, operations, transfer_bytes)


def should_offload(rows, inner, columns, capabilities, backend_available=True):
    _check_dimensions(rows, inner, columns)
    if not isinstance(capabilities, DeviceCapabilities):
        raise ComputeError("An offload decision needs explicit device capabilities.")
    if not backend_available or not capabilities.available:
        return False
    workgroups_x = (columns + 7) // 8
    workgroups_y = (rows + 7) // 8
    buffer_sizes = (4 * rows * inner, 4 * inner * columns, 4 * rows * columns)
    if max(workgroups_x, workgroups_y) > capabilities.max_workgroups_per_dimension:
        return False
    if max(buffer_sizes) > capabilities.max_storage_buffer_bytes:
        return False
    estimate = estimate_cost(rows, inner, columns, capabilities)
    return estimate.gpu_seconds < estimate.cpu_seconds


def cpu_matmul(left, right):
    a = _matrix(left, "The left input")
    b = _matrix(right, "The right input")
    rows, inner = len(a), len(a[0])
    if len(b) != inner:
        raise ComputeError("The left matrix column count must equal the right matrix row count.")
    columns = len(b[0])
    _check_dimensions(rows, inner, columns)
    output = []
    for row in range(rows):
        result_row = []
        for column in range(columns):
            value = math.fsum(a[row][index] * b[index][column] for index in range(inner))
            if not math.isfinite(value):
                raise ComputeError("Matrix multiplication produced a non-finite real value.")
            result_row.append(RealValue(value))
        output.append(tuple(result_row))
    return tuple(output)


def cpu_transpose(value):
    matrix = _matrix(value, "The input")
    return tuple(tuple(RealValue(matrix[row][column]) for row in range(len(matrix)))
                 for column in range(len(matrix[0])))


def _f32(value):
    try:
        result = struct.unpack("<f", struct.pack("<f", value))[0]
    except (OverflowError, struct.error):
        raise ComputeError("An input cannot be represented as a finite f32 value.") from None
    if not math.isfinite(result):
        raise ComputeError("An input cannot be represented as a finite f32 value.")
    return result


def _wgpu_backend():
    try:
        return WgpuBackend()
    except (ImportError, BackendUnavailable):
        return None


def matmul(left, right, capabilities=None, backend=None):
    a = _matrix(left, "The left input")
    b = _matrix(right, "The right input")
    rows, inner = len(a), len(a[0])
    if len(b) != inner:
        raise ComputeError("The left matrix column count must equal the right matrix row count.")
    columns = len(b[0])
    estimate = estimate_cost(rows, inner, columns, capabilities) if capabilities is not None else None
    selected_backend = backend
    cost_favors_gpu = capabilities is not None and should_offload(
        rows, inner, columns, capabilities, backend_available=True
    )
    if selected_backend is None and cost_favors_gpu:
        selected_backend = _wgpu_backend()
    can_dispatch = (cost_favors_gpu and selected_backend is not None
                    and getattr(selected_backend, "available", False))
    if not can_dispatch:
        return MatmulResult(cpu_matmul(left, right), rows, inner, columns, "cpu", estimate)
    flat_a = tuple(_f32(value) for row in a for value in row)
    flat_b = tuple(_f32(value) for row in b for value in row)
    try:
        flat_result = selected_backend.dispatch_matmul(WGSL_MATMUL, flat_a, flat_b, rows, inner, columns)
        if len(flat_result) != rows * columns:
            raise ComputeError("The compute backend returned the wrong output size.")
        output_rows = []
        for row in range(rows):
            values = []
            for column in range(columns):
                value = float(flat_result[row * columns + column])
                if not math.isfinite(value):
                    raise ComputeError("The compute backend returned a non-finite value.")
                values.append(RealValue(value))
            output_rows.append(tuple(values))
        output = tuple(output_rows)
    except ComputeError:
        raise
    except (ArithmeticError, TypeError, ValueError) as error:
        raise ComputeError(f"The compute backend failed: {error}") from None
    return MatmulResult(output, rows, inner, columns, "wgpu", estimate)


def transpose(value, capabilities=None, backend=None):
    matrix = _matrix(value, "The input")
    rows, columns = len(matrix), len(matrix[0])
    elements = rows * columns
    estimate = estimate_elementwise_cost(elements, elements, capabilities) if capabilities is not None else None
    selected_backend = backend
    cost_favors_gpu = capabilities is not None and capabilities.available
    if cost_favors_gpu:
        workgroups_x = (columns + 7) // 8
        workgroups_y = (rows + 7) // 8
        buffer_size = elements * 4
        cost_favors_gpu = (max(workgroups_x, workgroups_y) <= capabilities.max_workgroups_per_dimension
                           and buffer_size <= capabilities.max_storage_buffer_bytes
                           and estimate.gpu_seconds < estimate.cpu_seconds)
    if selected_backend is None and cost_favors_gpu:
        selected_backend = _wgpu_backend()
    can_dispatch = (cost_favors_gpu and selected_backend is not None
                    and getattr(selected_backend, "available", False))
    if not can_dispatch:
        return TensorResult(cpu_transpose(value), (columns, rows), "cpu", estimate)
    flat = tuple(_f32(value) for row in matrix for value in row)
    try:
        result = selected_backend.dispatch_transpose(WGSL_TRANSPOSE, flat, rows, columns)
        if len(result) != elements:
            raise ComputeError("The compute backend returned the wrong output size.")
        output = tuple(float(item) for item in result)
        if any(not math.isfinite(item) for item in output):
            raise ComputeError("The compute backend returned a non-finite value.")
    except ComputeError:
        raise
    except (ArithmeticError, TypeError, ValueError) as error:
        raise ComputeError(f"The compute backend failed: {error}") from None
    return TensorResult(_nest(output, (columns, rows)), (columns, rows), "wgpu", estimate)


def estimate_elementwise_cost(elements, input_elements, capabilities):
    if isinstance(elements, bool) or not isinstance(elements, int) or elements < 1:
        raise ComputeError("elements must be a positive whole number.")
    if isinstance(input_elements, bool) or not isinstance(input_elements, int) or input_elements < 1:
        raise ComputeError("input_elements must be a positive whole number.")
    if elements > MAX_TENSOR_ELEMENTS or input_elements > 2 * MAX_TENSOR_ELEMENTS:
        raise ComputeError(f"A tensor exceeds the tensor element limit of {MAX_TENSOR_ELEMENTS:,}.")
    if not isinstance(capabilities, DeviceCapabilities):
        raise ComputeError("A device cost estimate needs explicit device capabilities.")
    operations = elements
    transfer_bytes = 4 * (input_elements + elements)
    cpu_seconds = operations / capabilities.cpu_f32_flops_per_second
    transfer_seconds = 0.0 if capabilities.unified_memory else transfer_bytes / capabilities.transfer_bytes_per_second
    gpu_seconds = capabilities.dispatch_overhead_seconds + transfer_seconds + operations / capabilities.gpu_f32_flops_per_second
    return CostEstimate(cpu_seconds, gpu_seconds, operations, transfer_bytes)


def _should_offload_elementwise(elements, input_elements, capabilities, backend_available=True):
    if not backend_available or not capabilities.available:
        return False
    if (elements * 4 > capabilities.max_storage_buffer_bytes
            or (elements + 63) // 64 > capabilities.max_workgroups_per_dimension):
        return False
    estimate = estimate_elementwise_cost(elements, input_elements, capabilities)
    return estimate.gpu_seconds < estimate.cpu_seconds


def _run_elementwise(left, right, operation, capabilities=None, backend=None):
    a, ashape = _tensor(left, "The left input")
    if operation == "relu":
        shape = ashape
        flat_a = _flatten_broadcast(a, ashape, shape)
        flat_b = (0.0,) * len(flat_a)
        input_count = 2 * len(flat_a)
    else:
        b, bshape = _tensor(right, "The right input")
        shape = _broadcast_shape(ashape, bshape)
        flat_a = _flatten_broadcast(a, ashape, shape)
        flat_b = _flatten_broadcast(b, bshape, shape)
        input_count = len(flat_a) + len(flat_b)
    elements = math.prod(shape)
    estimate = estimate_elementwise_cost(elements, input_count, capabilities) if capabilities is not None else None
    selected_backend = backend
    cost_favors_gpu = capabilities is not None and _should_offload_elementwise(
        elements, input_count, capabilities, backend_available=True
    )
    if selected_backend is None and cost_favors_gpu:
        selected_backend = _wgpu_backend()
    can_dispatch = cost_favors_gpu and selected_backend is not None and getattr(selected_backend, "available", False)
    if not can_dispatch:
        result = tuple(max(value, 0.0) for value in flat_a) if operation == "relu" else tuple(
            x + y if operation == "add" else x * y for x, y in zip(flat_a, flat_b))
        if any(not math.isfinite(value) for value in result):
            raise ComputeError("Elementwise arithmetic produced a non-finite real value.")
        return TensorResult(_nest(result, shape), shape, "cpu", estimate)
    flat_a = tuple(_f32(value) for value in flat_a)
    flat_b = tuple(_f32(value) for value in flat_b)
    try:
        flat_result = selected_backend.dispatch_elementwise(
            WGSL_ELEMENTWISE, flat_a, flat_b, elements, {"add": 0, "multiply": 1, "relu": 2}[operation]
        )
        if len(flat_result) != elements:
            raise ComputeError("The compute backend returned the wrong output size.")
        output = tuple(float(value) for value in flat_result)
        if any(not math.isfinite(value) for value in output):
            raise ComputeError("The compute backend returned a non-finite value.")
    except ComputeError:
        raise
    except (ArithmeticError, TypeError, ValueError) as error:
        raise ComputeError(f"The compute backend failed: {error}") from None
    return TensorResult(_nest(output, shape), shape, "wgpu", estimate)


def add(left, right, capabilities=None, backend=None):
    return _run_elementwise(left, right, "add", capabilities, backend)


def multiply(left, right, capabilities=None, backend=None):
    return _run_elementwise(left, right, "multiply", capabilities, backend)


def relu(value, capabilities=None, backend=None):
    return _run_elementwise(value, None, "relu", capabilities, backend)


class WgpuBackend:
    def __init__(self, device=None):
        try:
            self.wgpu = importlib.import_module("wgpu")
        except ImportError:
            raise BackendUnavailable("The optional wgpu package is not installed.") from None
        if device is None:
            try:
                adapter = self.wgpu.gpu.request_adapter_sync(power_preference="high-performance")
                if adapter is None:
                    raise BackendUnavailable("No WebGPU adapter is available.")
                device = adapter.request_device_sync()
            except BackendUnavailable:
                raise
            except Exception as error:
                raise BackendUnavailable(f"WebGPU could not create a device: {error}") from None
        self.device = device
        self.available = True

    def dispatch_matmul(self, wgsl, left, right, rows, inner, columns):
        wgpu = self.wgpu
        device = self.device
        usage = wgpu.BufferUsage
        shader = device.create_shader_module(code=wgsl)
        pipeline = device.create_compute_pipeline(
            layout="auto", compute={"module": shader, "entry_point": "main"}
        )
        left_bytes = struct.pack(f"<{len(left)}f", *left)
        right_bytes = struct.pack(f"<{len(right)}f", *right)
        params = struct.pack("<4I", rows, inner, columns, 0)
        byte_count = rows * columns * 4
        left_buffer = device.create_buffer_with_data(data=left_bytes, usage=usage.STORAGE)
        right_buffer = device.create_buffer_with_data(data=right_bytes, usage=usage.STORAGE)
        output_buffer = device.create_buffer(size=byte_count, usage=usage.STORAGE | usage.COPY_SRC)
        params_buffer = device.create_buffer_with_data(data=params, usage=usage.UNIFORM)
        bind_group = device.create_bind_group(
            layout=pipeline.get_bind_group_layout(0),
            entries=[
                {"binding": 0, "resource": {"buffer": left_buffer}},
                {"binding": 1, "resource": {"buffer": right_buffer}},
                {"binding": 2, "resource": {"buffer": output_buffer}},
                {"binding": 3, "resource": {"buffer": params_buffer}},
            ],
        )
        encoder = device.create_command_encoder()
        compute_pass = encoder.begin_compute_pass()
        compute_pass.set_pipeline(pipeline)
        compute_pass.set_bind_group(0, bind_group)
        compute_pass.dispatch_workgroups((columns + 7) // 8, (rows + 7) // 8, 1)
        compute_pass.end()
        device.queue.submit([encoder.finish()])
        result = device.queue.read_buffer(output_buffer, 0, byte_count)
        return struct.unpack(f"<{rows * columns}f", result)

    def dispatch_transpose(self, wgsl, values, rows, columns):
        if rows < 1 or columns < 1 or len(values) != rows * columns:
            raise ComputeError("Transpose dispatch dimensions must match the input element count.")
        wgpu = self.wgpu
        device = self.device
        usage = wgpu.BufferUsage
        shader = device.create_shader_module(code=wgsl)
        pipeline = device.create_compute_pipeline(
            layout="auto", compute={"module": shader, "entry_point": "main"}
        )
        input_bytes = struct.pack(f"<{len(values)}f", *values)
        params = struct.pack("<4I", rows, columns, 0, 0)
        byte_count = rows * columns * 4
        input_buffer = device.create_buffer_with_data(data=input_bytes, usage=usage.STORAGE)
        output_buffer = device.create_buffer(size=byte_count, usage=usage.STORAGE | usage.COPY_SRC)
        params_buffer = device.create_buffer_with_data(data=params, usage=usage.UNIFORM)
        bind_group = device.create_bind_group(
            layout=pipeline.get_bind_group_layout(0),
            entries=[
                {"binding": 0, "resource": {"buffer": input_buffer}},
                {"binding": 1, "resource": {"buffer": output_buffer}},
                {"binding": 2, "resource": {"buffer": params_buffer}},
            ],
        )
        encoder = device.create_command_encoder()
        compute_pass = encoder.begin_compute_pass()
        compute_pass.set_pipeline(pipeline)
        compute_pass.set_bind_group(0, bind_group)
        compute_pass.dispatch_workgroups((columns + 7) // 8, (rows + 7) // 8, 1)
        compute_pass.end()
        device.queue.submit([encoder.finish()])
        result = device.queue.read_buffer(output_buffer, 0, byte_count)
        return struct.unpack(f"<{rows * columns}f", result)

    def dispatch_elementwise(self, wgsl, left, right, elements, operation):
        if len(left) != elements or len(right) != elements:
            raise ComputeError("Elementwise dispatch inputs must match the output element count.")
        if operation not in (0, 1, 2):
            raise ComputeError("The WebGPU elementwise operation is unsupported.")
        wgpu = self.wgpu
        device = self.device
        usage = wgpu.BufferUsage
        shader = device.create_shader_module(code=wgsl)
        pipeline = device.create_compute_pipeline(
            layout="auto", compute={"module": shader, "entry_point": "main"}
        )
        left_bytes = struct.pack(f"<{elements}f", *left)
        right_bytes = struct.pack(f"<{elements}f", *right)
        params = struct.pack("<4I", elements, operation, 0, 0)
        left_buffer = device.create_buffer_with_data(data=left_bytes, usage=usage.STORAGE)
        right_buffer = device.create_buffer_with_data(data=right_bytes, usage=usage.STORAGE)
        output_buffer = device.create_buffer(size=elements * 4, usage=usage.STORAGE | usage.COPY_SRC)
        params_buffer = device.create_buffer_with_data(data=params, usage=usage.UNIFORM)
        bind_group = device.create_bind_group(
            layout=pipeline.get_bind_group_layout(0),
            entries=[
                {"binding": 0, "resource": {"buffer": left_buffer}},
                {"binding": 1, "resource": {"buffer": right_buffer}},
                {"binding": 2, "resource": {"buffer": output_buffer}},
                {"binding": 3, "resource": {"buffer": params_buffer}},
            ],
        )
        encoder = device.create_command_encoder()
        compute_pass = encoder.begin_compute_pass()
        compute_pass.set_pipeline(pipeline)
        compute_pass.set_bind_group(0, bind_group)
        compute_pass.dispatch_workgroups((elements + 63) // 64, 1, 1)
        compute_pass.end()
        device.queue.submit([encoder.finish()])
        result = device.queue.read_buffer(output_buffer, 0, elements * 4)
        return struct.unpack(f"<{elements}f", result)


__all__ = [
    "WGSL_MATMUL", "WGSL_TRANSPOSE", "WGSL_ELEMENTWISE", "ComputeError", "BackendUnavailable", "DeviceCapabilities", "CostEstimate",
    "MatmulResult", "TensorResult", "WgpuBackend", "estimate_cost", "estimate_elementwise_cost",
    "should_offload", "cpu_matmul", "cpu_transpose", "matmul", "transpose", "add", "multiply", "relu",
]
