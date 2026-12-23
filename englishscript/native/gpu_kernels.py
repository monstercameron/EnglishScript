from __future__ import annotations

from array import array
from dataclasses import dataclass
from functools import lru_cache
import math
import struct
import time

from .._real import RealValue
from .compute import (
    WGSL_MATMUL, WGSL_TRANSPOSE, BackendUnavailable, ComputeError, DeviceCapabilities, WgpuBackend, cpu_matmul,
)
from .mlir_kernels import KernelError, parse_kernel
from .tensor_mlir import kernel_source, matrix_of, nested

GROUP = 64
LARGEST = 3.4028234663852886e38
ROUNDS_TOGETHER = 64
STEPS_TOGETHER = 1000
MEASURED_SIZE = 128
PLAIN_SIZE = 16
INFIX = {"arith.addf": "+", "arith.subf": "-", "arith.mulf": "*", "arith.divf": "/", "arith.andi": "&"}
CALLS = {"arith.maximumf": "max", "math.absf": "abs", "math.exp": "exp", "math.log": "log", "math.sqrt": "sqrt",
         "math.sin": "sin", "math.cos": "cos"}
COMPARISONS = {"oeq": "==", "ogt": ">", "oge": ">=", "olt": "<", "ole": "<=", "one": "!="}
POWER = """
fn power(base: f32, exponent: f32) -> f32 {
    if (exponent == 0.0) { return 1.0; }
    if (base < 0.0 && exponent != floor(exponent)) { return (1.0 - base) * 3.4e38 * 3.4e38; }
    let size = pow(abs(base), exponent);
    let odd = abs(exponent % 2.0) == 1.0;
    return select(size, -size, base < 0.0 && odd);
}
"""


def number(value):
    """A 32-bit literal; anything larger becomes the largest one, as shaders have no infinity to write."""
    return f"{max(-LARGEST, min(LARGEST, float(value))):.9e}f"


def scalar_lines(operations, names):
    """The same arithmetic in the shading language; names maps each value to what it is called there."""
    lines = []
    for operation in operations:
        kind = operation.name
        if not operation.results:
            continue
        given = [names.get(value) for value in operation.operands]
        if kind == "arith.constant":
            names[operation.results[0]] = _constant(operation)
            continue
        if kind in INFIX:
            result = f"{given[0]} {INFIX[kind]} {given[1]}"
        elif kind in CALLS:
            result = f"{CALLS[kind]}({', '.join(given)})"
        elif kind == "math.tanh":
            result = f"tanh(clamp({given[0]}, -15.0, 15.0))"
        elif kind == "math.powf":
            result = f"power({given[0]}, {given[1]})"
        elif kind == "arith.negf":
            result = f"-({given[0]})"
        elif kind == "arith.select":
            result = f"select({given[2]}, {given[1]}, {given[0]})"
        elif kind == "arith.cmpf":
            result = f"{given[0]} {_comparison(operation)} {given[1]}"
        else:
            raise KernelError(f"no shader instruction is known for {kind}")
        name = f"v{len(names)}"
        names[operation.results[0]] = name
        lines.append(f"let {name} = {result};")
    return lines


def _constant(operation):
    kind, value = str(operation.results[0].type), operation.value.value.data
    if kind == "f64":
        return number(value)
    return ("true" if value else "false") if kind == "i1" else f"{value}{'u' if kind == 'index' else 'i'}"


def _comparison(operation):
    from xdsl.dialects.arith import CMPF_COMPARISON_OPERATIONS

    name = CMPF_COMPARISON_OPERATIONS[operation.predicate.value.data]
    if name not in COMPARISONS:
        raise KernelError(f"no shader comparison is known for {name}")
    return COMPARISONS[name]


@dataclass(frozen=True)
class Step:
    """One shader, the matrix behind each of its bindings, and how many elements it works out."""
    shader: str
    matrices: dict[int, int]
    elements: int


def shader_steps(graph):
    source = kernel_source("steps", graph.shapes, graph.lines, ["%rate: f64"])
    _, module = parse_kernel(source)
    function = next(iter(module.ops))
    arguments = {argument: position for position, argument in enumerate(function.body.block.args)}
    outside = {function.body.block.args[-1]: "settings.rate"}
    return [_generic_step(operation, arguments, outside, graph.shapes) for operation in function.body.block.ops
            if operation.name == "linalg.generic"]


def _generic_step(operation, arguments, outside, shapes):
    buffers = [arguments[value] for value in operation.operands]
    maps = [[_place(result) for result in item.data.results] for item in operation.indexing_maps.data]
    sizes = {}
    for buffer, places in zip(buffers, maps):
        for place, size in zip(places, shapes[buffer]):
            if place is not None:
                sizes[place] = size
    kept = [place for place in maps[-1] if place is not None]
    added_up = [dim for dim in sorted(sizes) if dim not in kept]
    names = dict(outside)
    places = [_offset(where, shapes[buffer]) for buffer, where in zip(buffers, maps)]
    inside = operation.body.block
    for position, argument in enumerate(inside.args[:-1]):
        names[argument] = f"b{position}[{places[position]}]"
    names[inside.args[-1]] = "result"
    body = scalar_lines(inside.ops, names)
    body.append(f"result = {names[inside.last_op.operands[0]]};")
    for dim in reversed(added_up):
        body = [f"for (var d{dim} = 0u; d{dim} < {sizes[dim]}u; d{dim}++) {{", *(f"    {line}" for line in body), "}"]
    elements = math.prod(sizes[dim] for dim in kept) if kept else 1
    positions, rest = [], "id.x"
    for dim in reversed(kept):
        positions.append(f"let d{dim} = ({rest}) % {sizes[dim]}u;")
        rest = f"{rest} / {sizes[dim]}u"
    last = len(buffers) - 1
    read = [position for position in range(last) if any(f"b{position}[" in line for line in body)]
    return Step("\n".join([
        *(f"@group(0) @binding({position}) var<storage, read> b{position}: array<f32>;" for position in read),
        f"@group(0) @binding({last}) var<storage, read_write> b{last}: array<f32>;",
        *(["struct Settings { rate: f32 }", f"@group(0) @binding({last + 1}) var<uniform> settings: Settings;"]
          if any("settings.rate" in line for line in body) else []),
        f"@compute @workgroup_size({GROUP})",
        "fn main(@builtin(global_invocation_id) id: vec3<u32>) {",
        f"    if (id.x >= {elements}u) {{ return; }}",
        *(f"    {line}" for line in positions),
        f"    var result = b{last}[{places[-1]}];",
        *(f"    {line}" for line in body),
        f"    b{last}[{places[-1]}] = result;",
        "}",
    ]), {**{position: buffers[position] for position in read}, last: buffers[-1]}, elements)


def _place(expression):
    position = getattr(expression, "position", None)
    if position is None and getattr(expression, "value", None) != 0:
        raise KernelError(f"no shader index is known for {expression}")
    return position


def _offset(places, shape):
    row, column = ("0u" if place is None else f"d{place}" for place in places)
    return f"{row} * {shape[1]}u + {column}"


class GpuProgram:
    """A graph of matrices kept on the graphics card between rounds, so only the ends are copied."""

    def __init__(self, graph, backend=None):
        backend = backend or graphics_card()
        self.wgpu, self.device = backend.wgpu, backend.device
        usage = self.wgpu.BufferUsage
        self._check(graph.shapes)
        self._buffers = [self.device.create_buffer(
            size=4 * math.prod(shape), usage=usage.STORAGE | usage.COPY_SRC | usage.COPY_DST) for shape in graph.shapes]
        self._sizes = [math.prod(shape) for shape in graph.shapes]
        self._rate = self.device.create_buffer(size=16, usage=usage.UNIFORM | usage.COPY_DST)
        self._steps = [self._prepare(step) for step in shader_steps(graph)]

    def _check(self, shapes):
        limits = self.device.limits
        largest = max(math.prod(shape) for shape in shapes)
        if 4 * largest > limits["max-storage-buffer-binding-size"] \
                or -(-largest // GROUP) > limits["max-compute-workgroups-per-dimension"]:
            raise ComputeError("A matrix is too large for the graphics card.")

    def _prepare(self, step):
        module = self.device.create_shader_module(code=step.shader)
        pipeline = self.device.create_compute_pipeline(layout="auto", compute={"module": module, "entry_point": "main"})
        bound = {position: self._buffers[index] for position, index in step.matrices.items()}
        if "settings.rate" in step.shader:
            bound[max(bound) + 1] = self._rate
        group = self.device.create_bind_group(
            layout=pipeline.get_bind_group_layout(0),
            entries=[{"binding": position, "resource": {"buffer": buffer}} for position, buffer in bound.items()])
        return pipeline, group, -(-step.elements // GROUP)

    def write(self, node, values):
        packed = array("f", values)
        if len(packed) != self._sizes[node.index]:
            raise ComputeError("The values do not fill the matrix.")
        if not all(map(math.isfinite, packed)):
            raise ComputeError("An input cannot be represented as a finite f32 value.")
        self.device.queue.write_buffer(self._buffers[node.index], 0, packed.tobytes())

    def read(self, node):
        values = array("f")
        values.frombytes(self.device.queue.read_buffer(self._buffers[node.index]))
        if not all(map(math.isfinite, values)):
            raise ComputeError("The calculation left the finite f32 numbers.")
        return values.tolist()

    def run(self, rounds=1, rate=0.0, watch=None):
        """Run every step of the graph in order, and return the watched single number of each round."""
        usage = self.wgpu.BufferUsage
        self.device.queue.write_buffer(self._rate, 0, array("f", [rate, 0, 0, 0]).tobytes())
        history = self.device.create_buffer(size=4 * rounds, usage=usage.COPY_SRC | usage.COPY_DST)
        for start in range(0, rounds, ROUNDS_TOGETHER):
            encoder = self.device.create_command_encoder()
            for turn in range(start, min(rounds, start + ROUNDS_TOGETHER)):
                work = encoder.begin_compute_pass()
                for pipeline, group, groups in self._steps:
                    work.set_pipeline(pipeline)
                    work.set_bind_group(0, group)
                    work.dispatch_workgroups(groups)
                work.end()
                if watch is not None:
                    encoder.copy_buffer_to_buffer(self._buffers[watch.index], 0, history, 4 * turn, 4)
            self.device.queue.submit([encoder.finish()])
        if watch is None:
            return []
        values = array("f")
        values.frombytes(self.device.queue.read_buffer(history))
        return values.tolist()


class GpuSolver:
    """Runs the same step function for many starts at once, one start to each worker."""

    def __init__(self, source, width, parameters, count):
        backend = graphics_card()
        self.wgpu, self.device = backend.wgpu, backend.device
        self._width, self._count = width, count
        self._module = self.device.create_shader_module(code=_solver_shader(source, width, parameters, count))
        self._pipeline = self.device.create_compute_pipeline(
            layout="auto", compute={"module": self._module, "entry_point": "main"})
        if -(-count // GROUP) > self.device.limits["max-compute-workgroups-per-dimension"]:
            raise ComputeError("There are too many starts for the graphics card.")

    def run(self, starts, steps, size):
        usage = self.wgpu.BufferUsage
        states = self.device.create_buffer_with_data(
            data=array("f", starts).tobytes(), usage=usage.STORAGE | usage.COPY_SRC)
        passed = self.device.create_buffer_with_data(
            data=array("f", [1.0]) * self._count, usage=usage.STORAGE | usage.COPY_SRC)
        for first in range(0, steps, STEPS_TOGETHER):
            settings = self.device.create_buffer_with_data(
                data=struct.pack("<2If4x", first, min(steps, first + STEPS_TOGETHER), size), usage=usage.UNIFORM)
            group = self.device.create_bind_group(layout=self._pipeline.get_bind_group_layout(0), entries=[
                {"binding": position, "resource": {"buffer": buffer}}
                for position, buffer in enumerate((states, passed, settings))])
            encoder = self.device.create_command_encoder()
            work = encoder.begin_compute_pass()
            work.set_pipeline(self._pipeline)
            work.set_bind_group(0, group)
            work.dispatch_workgroups(-(-self._count // GROUP))
            work.end()
            self.device.queue.submit([encoder.finish()])
        ends, marks = array("f"), array("f")
        ends.frombytes(self.device.queue.read_buffer(states))
        marks.frombytes(self.device.queue.read_buffer(passed))
        width = self._width
        return ends.tolist(), [mark == 1.0 and all(map(math.isfinite, ends[place * width:(place + 1) * width]))
                               for place, mark in enumerate(marks)]


def _solver_shader(source, width, parameters, count):
    _, module = parse_kernel(source)
    inside = next(iter(module.ops)).body.block
    called = ["now", "settings.size", *(f"s{position}" for position in range(width)),
              *map(number, parameters), "good"]
    names = dict(zip(inside.args, called, strict=True))
    lines = scalar_lines(inside.ops, names)
    *moved, good = [names[value] for value in inside.last_op.operands]
    return "\n".join([
        POWER,
        "struct Settings { first: u32, last: u32, size: f32 }",
        "@group(0) @binding(0) var<storage, read_write> states: array<f32>;",
        "@group(0) @binding(1) var<storage, read_write> passed: array<f32>;",
        "@group(0) @binding(2) var<uniform> settings: Settings;",
        f"@compute @workgroup_size({GROUP})",
        "fn main(@builtin(global_invocation_id) id: vec3<u32>) {",
        f"    if (id.x >= {count}u) {{ return; }}",
        *(f"    var s{position} = states[id.x * {width}u + {position}u];" for position in range(width)),
        "    var good = passed[id.x] == 1.0;",
        "    for (var step = settings.first; step < settings.last; step++) {",
        "        let now = f32(step) * settings.size;",
        *(f"        {line}" for line in lines),
        *(f"        s{position} = {value};" for position, value in enumerate(moved)),
        f"        good = {good};",
        "    }",
        *(f"    states[id.x * {width}u + {position}u] = s{position};" for position in range(width)),
        "    passed[id.x] = select(0.0, 1.0, good);",
        "}",
    ])


@lru_cache(maxsize=1)
def graphics_card():
    return WgpuBackend()


@lru_cache(maxsize=1)
def measure_device():
    """Time this machine's processor and graphics card, to decide which work is worth sending over."""
    backend = graphics_card()
    limits = backend.device.limits
    small, wide = (1.0,), (1.0,) * (MEASURED_SIZE * MEASURED_SIZE)
    plain = tuple((RealValue(1.0),) * PLAIN_SIZE for _ in range(PLAIN_SIZE))
    overhead = _seconds(lambda: backend.dispatch_matmul(WGSL_MATMUL, small, small, 1, 1, 1))
    busy = _seconds(lambda: backend.dispatch_matmul(WGSL_MATMUL, wide, wide, *[MEASURED_SIZE] * 3))
    copying = _seconds(lambda: backend.dispatch_transpose(WGSL_TRANSPOSE, wide, MEASURED_SIZE, MEASURED_SIZE))
    return DeviceCapabilities(
        available=True,
        unified_memory=backend.device.adapter.info["adapter_type"] == "IntegratedGPU",
        cpu_f32_flops_per_second=2 * PLAIN_SIZE ** 3 / _seconds(lambda: cpu_matmul(plain, plain)),
        gpu_f32_flops_per_second=2 * MEASURED_SIZE ** 3 / max(busy - copying, busy / 10),
        dispatch_overhead_seconds=overhead,
        transfer_bytes_per_second=8 * len(wide) / copying,
        max_storage_buffer_bytes=limits["max-storage-buffer-binding-size"],
        max_workgroups_per_dimension=limits["max-compute-workgroups-per-dimension"],
    )


def _seconds(work):
    times = []
    for _ in range(3):
        start = time.perf_counter()
        work()
        times.append(time.perf_counter() - start)
    return min(times)


def execute(operation, value, upstream=None):
    """One tensor operation, or its gradient when an upstream slope is given."""
    from .tensor_training import SLOPES, Graph

    tensor, values, shape = matrix_of(value)
    graph = Graph()
    source = graph.matrix(*shape)
    given = {source: values}
    if operation == "softmax":
        result = graph.activate("exp", graph.log_softmax(source))
    else:
        result = graph.activate(operation, source)
    if upstream is not None:
        slope = graph.matrix(*shape)
        given[slope] = matrix_of(upstream)[1]
        result = graph.map([source, result, slope], SLOPES[operation])
    program = GpuProgram(graph)
    for node, numbers in given.items():
        program.write(node, numbers)
    program.run()
    return nested(program.read(result), tensor.type.rank, shape)


def graphics_card_available():
    try:
        graphics_card()
    except BackendUnavailable:
        return False
    return True


__all__ = ["GpuProgram", "GpuSolver", "Step", "execute", "graphics_card", "graphics_card_available",
           "measure_device", "scalar_lines", "shader_steps"]
