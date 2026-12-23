from __future__ import annotations

import ctypes
import ctypes.util
from array import array
from functools import lru_cache

MAX_INTERPRETED_OPERATIONS = 65536
MATH_CALLS = {"exp": 1, "log": 1, "sin": 1, "cos": 1, "tanh": 1, "powf": 2}
LIBRARY_NAMES = {"powf": "pow"}


class KernelError(ValueError):
    pass


def compiler_available():
    try:
        import llvmlite.binding
        import xdsl.backend.llvm.convert
    except ImportError:
        return False
    return True


def parse_kernel(source):
    """Read MLIR text and check that every operation in it is well formed."""
    try:
        from xdsl.context import Context
        from xdsl.dialects import arith, builtin, cf, func, linalg, llvm, math, memref, scf
        from xdsl.parser import Parser
    except ImportError as error:
        raise KernelError("install the optional xdsl package to lower tensor kernels") from error
    context = Context()
    for dialect in (builtin.Builtin, arith.Arith, cf.Cf, func.Func, linalg.Linalg, llvm.LLVM, math.Math,
                    memref.MemRef, scf.Scf):
        context.load_dialect(dialect)
    module = Parser(context, source).parse_module()
    module.verify()
    return context, module


def lower_kernel(source):
    """Lower linear algebra to loops, loops to branches, and everything left to the llvm dialect."""
    from xdsl.transforms.convert_linalg_to_loops import ConvertLinalgToLoopsPass
    from xdsl.transforms.convert_math_to_llvm import ConvertMathToLLVMPass
    from xdsl.transforms.convert_scf_to_cf import ConvertScfToCf
    from xdsl.transforms.lower_affine import LowerAffinePass

    context, module = parse_kernel(source)
    ConvertLinalgToLoopsPass().apply(context, module)
    LowerAffinePass().apply(context, module)
    ConvertScfToCf().apply(context, module)
    _call_math_library(module)
    ConvertMathToLLVMPass().apply(context, module)
    _lower_to_llvm(module)
    module.verify()
    return module


def _call_math_library(module):
    """Call the C library Python itself uses, so both give the same last digit."""
    from xdsl.builder import Builder
    from xdsl.dialects import llvm
    from xdsl.dialects.builtin import f64
    from xdsl.rewriter import InsertPoint, Rewriter

    used = set()
    for operation in list(module.walk()):
        name = operation.name.removeprefix("math.")
        if operation.name.startswith("math.") and name in MATH_CALLS:
            used.add(name)
            Rewriter.replace_op(operation, llvm.CallOp(f"es_{name}", *operation.operands, return_type=f64))
    builder = Builder(InsertPoint.at_start(module.body.block))
    for name in sorted(used):
        signature = llvm.LLVMFunctionType([f64] * MATH_CALLS[name], f64)
        builder.insert(llvm.FuncOp(f"es_{name}", signature, llvm.LinkageAttr("external")))


def _lower_to_llvm(module):
    from xdsl.dialects import func
    from xdsl.rewriter import Rewriter

    for function in [item for item in module.ops if isinstance(item, func.FuncOp)]:
        shapes = _lower_arguments(function)
        for operation in [item for block in function.body.blocks for item in block.ops]:
            if operation.name == "arith.index_cast":
                Rewriter.replace_op(operation, [], [operation.input])
                continue
            lowered = _lower_operation(operation, shapes)
            if lowered is not None:
                Rewriter.replace_op(operation, lowered)
        Rewriter.replace_op(function, _lower_function(function))


def _lower_arguments(function):
    from xdsl.dialects import llvm
    from xdsl.dialects.builtin import IndexType, MemRefType, i64
    from xdsl.rewriter import Rewriter

    shapes = {}
    for block in function.body.blocks:
        for argument in tuple(block.args):
            if isinstance(argument.type, MemRefType):
                shape = argument.type.get_shape()
                shapes[Rewriter.replace_value_with_new_type(argument, llvm.LLVMPointerType())] = shape
            elif isinstance(argument.type, IndexType):
                Rewriter.replace_value_with_new_type(argument, i64)
    return shapes


def _lower_function(function):
    from xdsl.dialects import llvm
    from xdsl.dialects.builtin import ArrayAttr, DictionaryAttr, UnitAttr

    body = function.detach_region(function.body)
    inputs = [argument.type for argument in body.blocks[0].args]
    outputs = function.function_type.outputs.data
    signature = llvm.LLVMFunctionType(inputs, outputs[0] if outputs else None)
    separate = ArrayAttr([
        DictionaryAttr({"llvm.noalias": UnitAttr()} if isinstance(kind, llvm.LLVMPointerType) else {})
        for kind in inputs
    ])
    return llvm.FuncOp(function.sym_name, signature, llvm.LinkageAttr("external"), body=body,
                       other_props={"arg_attrs": separate})


def _lower_operation(operation, shapes):
    from xdsl.dialects import arith, cf, func, llvm, memref
    from xdsl.dialects.builtin import IndexType, IntegerAttr, i64

    binary = {
        arith.AddiOp: llvm.AddOp, arith.SubiOp: llvm.SubOp, arith.MuliOp: llvm.MulOp,
        arith.AndIOp: llvm.AndOp, arith.AddfOp: llvm.FAddOp, arith.SubfOp: llvm.FSubOp,
        arith.MulfOp: llvm.FMulOp, arith.DivfOp: llvm.FDivOp, arith.MaximumfOp: llvm.FMaximumOp,
    }
    kind = type(operation)
    if kind in binary:
        return binary[kind](*operation.operands)
    if kind is arith.SIToFPOp:
        return llvm.SIToFPOp(operation.input, operation.result.type)
    if kind is arith.NegfOp:
        return llvm.FNegOp(operation.operand)
    if kind is arith.ConstantOp:
        value, result = operation.value, operation.result.type
        if isinstance(result, IndexType):
            return llvm.ConstantOp(IntegerAttr(value.value.data, i64), i64)
        return llvm.ConstantOp(value, result)
    if kind is arith.CmpiOp:
        return llvm.ICmpOp(operation.lhs, operation.rhs, IntegerAttr(operation.predicate.value.data, i64))
    if kind is arith.CmpfOp:
        return llvm.FCmpOp(operation.lhs, operation.rhs, IntegerAttr(operation.predicate.value.data, i64))
    if kind is arith.SelectOp:
        return llvm.SelectOp(operation.cond, operation.lhs, operation.rhs)
    if kind is cf.BranchOp:
        return llvm.BrOp(operation.successor, *operation.arguments)
    if kind is cf.ConditionalBranchOp:
        return llvm.CondBrOp(operation.cond, operation.then_block, operation.then_arguments,
                             operation.else_block, operation.else_arguments)
    if kind is func.ReturnOp:
        return llvm.ReturnOp(*operation.arguments)
    if kind is memref.LoadOp:
        steps, address = _address(operation.memref, operation.indices, shapes)
        return [*steps, llvm.LoadOp(address, operation.res.type)]
    if kind is memref.StoreOp:
        steps, address = _address(operation.memref, operation.indices, shapes)
        return [*steps, llvm.StoreOp(operation.value, address)]
    if operation.name.startswith("llvm."):
        return None
    raise KernelError(f"no machine instruction is known for {operation.name}")


def _address(buffer, indices, shapes):
    from xdsl.dialects import llvm
    from xdsl.dialects.builtin import IntegerAttr, f64, i64

    steps, offset = [], None
    for size, index in zip(shapes[buffer], indices, strict=True):
        if offset is None:
            offset = index
            continue
        width = llvm.ConstantOp(IntegerAttr(size, i64), i64)
        row = llvm.MulOp(offset, width.result)
        place = llvm.AddOp(row.res, index)
        steps += [width, row, place]
        offset = place.res
    step = llvm.GEPOp(buffer, [llvm.GEP_USE_SSA_VAL], f64, ssa_indices=[offset], inbounds=True)
    return [*steps, step], step.result


class CompiledKernel:
    def __init__(self, source, name):
        import llvmlite.binding as llvm
        from xdsl.backend.llvm.convert import convert_module

        llvm.initialize_native_target()
        llvm.initialize_native_asmprinter()
        _publish_math_library(llvm)
        machine = llvm.Target.from_default_triple().create_target_machine(
            opt=3, cpu=llvm.get_host_cpu_name(), features=llvm.get_host_cpu_features().flatten())
        module = llvm.parse_assembly(str(convert_module(lower_kernel(source), fallback_target_triple=machine.triple)))
        module.triple, module.data_layout = machine.triple, str(machine.target_data)
        module.verify()
        builder = llvm.create_pass_builder(
            machine, llvm.create_pipeline_tuning_options(speed_level=3))
        builder.getModulePassManager().run(module, builder)
        self.ir = str(module)
        self._engine = llvm.create_mcjit_compiler(module, machine)
        self._engine.finalize_object()
        self._address = self._engine.get_function_address(name)

    def __call__(self, *arguments, returns=None):
        """Buffers are arrays of doubles, or a pair of an array and where in it to start."""
        kinds, values = [], []
        for argument in arguments:
            if isinstance(argument, int):
                kinds.append(ctypes.c_int64)
                values.append(argument)
            elif isinstance(argument, float):
                kinds.append(ctypes.c_double)
                values.append(argument)
            else:
                buffer, start = argument if isinstance(argument, tuple) else (argument, 0)
                kinds.append(ctypes.c_void_p)
                values.append(buffer.buffer_info()[0] + start * buffer.itemsize)
        return ctypes.CFUNCTYPE(returns, *kinds)(self._address)(*values)


@lru_cache(maxsize=None)
def _math_library():
    return ctypes.CDLL(ctypes.util.find_library("m") or ctypes.util.find_library("msvcrt"))


def _publish_math_library(llvm):
    for name in MATH_CALLS:
        function = getattr(_math_library(), LIBRARY_NAMES.get(name, name))
        llvm.add_symbol(f"es_{name}", ctypes.cast(function, ctypes.c_void_p).value)


@lru_cache(maxsize=64)
def compile_kernel(source, name):
    if not compiler_available():
        raise KernelError("install the optional xdsl and llvmlite packages to compile tensor kernels")
    return CompiledKernel(source, name)


def run_kernel(source, name, inputs, output_shape, operation_count):
    """Run a kernel whose last argument receives the result; small ones can run without a compiler."""
    output = array("d", bytes(8 * _size(output_shape)))
    if compiler_available():
        compile_kernel(source, name)(*(values for values, _ in inputs), output)
        return output.tolist()
    if operation_count > MAX_INTERPRETED_OPERATIONS:
        raise KernelError(f"without the optional llvmlite package a tensor operation is limited to "
                          f"{MAX_INTERPRETED_OPERATIONS} scalar operations")
    return _interpret(source, name, [*inputs, (output, output_shape)])


def _interpret(source, name, buffers):
    context, module = parse_kernel(source)
    from xdsl.dialects.builtin import f64
    from xdsl.interpreter import Interpreter
    from xdsl.interpreters import register_implementations
    from xdsl.interpreters.math import MathFunctions
    from xdsl.interpreters.shaped_array import ShapedArray
    from xdsl.interpreters.utils.ptr import TypedPtr

    interpreter = Interpreter(module)
    register_implementations(interpreter, context)
    interpreter.register_implementations(MathFunctions())
    arguments = [ShapedArray(TypedPtr.new(tuple(values), xtype=f64), list(shape)) for values, shape in buffers]
    interpreter.call_op(name, tuple(arguments))
    return list(arguments[-1].data)


def _size(shape):
    total = 1
    for size in shape:
        total *= size
    return total
