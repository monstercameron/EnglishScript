import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
CLANG = Path(shutil.which("clang") or r"C:\Program Files\LLVM\bin\clang.exe")


HARNESS = r'''#include "es_parallel.h"

#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <threads.h>

typedef struct {
    uint64_t *results;
    const unsigned char *failures;
    _Atomic int64_t calls;
    int64_t gate_index;
    int64_t gate_count;
} context_t;

static int task(int64_t index, uint64_t seed, void *opaque) {
    context_t *context = opaque;
    uint64_t value = seed ^ ((uint64_t)index * UINT64_C(0xd6e8feb86659fd93));
    int64_t i;
    atomic_fetch_add_explicit(&context->calls, 1, memory_order_relaxed);
    for (i = 0; i < 96; ++i) value = (value ^ (value >> 29)) * UINT64_C(0x9e3779b185ebca87);
    context->results[index] = value;
    if (index == context->gate_index) {
        while (atomic_load_explicit(&context->calls, memory_order_acquire) < context->gate_count) thrd_yield();
    }
    return context->failures && context->failures[index] != 0;
}

static int run_equivalence(void) {
    const int64_t count = 32768;
    uint64_t *serial = calloc((size_t)count, sizeof(uint64_t));
    uint64_t *parallel = calloc((size_t)count, sizeof(uint64_t));
    context_t serial_context = {serial, NULL, 0, -1, 0};
    context_t parallel_context = {parallel, NULL, 0, -1, 0};
    int64_t failed = -2;
    int64_t i;
    if (!serial || !parallel) return 1;
    if (!es_parallel_for(0, count, 1, 17, UINT64_C(0x123456789abcdef0), task, &serial_context, &failed) || failed != -1) return 2;
    if (!es_parallel_for(0, count, 16, 17, UINT64_C(0x123456789abcdef0), task, &parallel_context, &failed) || failed != -1) return 3;
    if (atomic_load_explicit(&serial_context.calls, memory_order_relaxed) != count) return 4;
    if (atomic_load_explicit(&parallel_context.calls, memory_order_relaxed) != count) return 5;
    for (i = 0; i < count; ++i) if (serial[i] != parallel[i]) return 6;
    free(serial);
    free(parallel);
    return 0;
}

static int run_failure(void) {
    const int64_t count = 100000;
    uint64_t *results = calloc((size_t)count, sizeof(uint64_t));
    uint64_t *serial = calloc((size_t)count, sizeof(uint64_t));
    unsigned char *failures = calloc((size_t)count, sizeof(unsigned char));
    context_t context = {results, failures, 0, 13, 64};
    context_t serial_context = {serial, NULL, 0, -1, 0};
    int64_t failed = -2;
    int64_t serial_failed = -2;
    int64_t i;
    if (!results || !serial || !failures) return 10;
    failures[13] = 1;
    failures[71] = 1;
    failures[193] = 1;
    if (!es_parallel_for(0, count, 1, 113, UINT64_C(0x0fedcba987654321), task, &serial_context, &serial_failed) || serial_failed != -1) return 11;
    for (i = 0; i < 4; ++i) {
        if (!es_parallel_for(0, count, 16, 113, UINT64_C(0x0fedcba987654321), task, &context, &failed)) return 12;
        if (failed != 13) return 13;
        if (atomic_load_explicit(&context.calls, memory_order_relaxed) >= count) return 14;
        for (int64_t j = 0; j <= failed; ++j) if (results[j] != serial[j]) return 15;
        atomic_store_explicit(&context.calls, 0, memory_order_relaxed);
        for (int64_t j = 0; j < count; ++j) results[j] = 0;
    }
    free(results);
    free(serial);
    free(failures);
    return 0;
}

int main(void) {
    int result = run_equivalence();
    if (result) return result;
    result = run_failure();
    if (result) return result;
    if (es_parallel_worker_alignment() < 128) return 20;
    if (es_parallel_worker_stride() % 128 != 0) return 21;
    {
        int64_t failed = 27;
        if (!es_parallel_for(9, 9, 1, 1, 4, task, NULL, &failed) || failed != -1) return 22;
        failed = 27;
        if (es_parallel_for(-1, 4, 1, 1, 4, task, NULL, &failed) || failed != 27) return 23;
    }
    puts("native parallel checks passed");
    return 0;
}
'''


class NativeParallelTests(unittest.TestCase):
    def test_native_parallel_scheduler(self):
        with tempfile.TemporaryDirectory() as temp_name:
            temp = Path(temp_name)
            harness = temp / "native_parallel_harness.c"
            executable = temp / "native_parallel_harness.exe"
            harness.write_text(HARNESS, encoding="utf-8")
            subprocess.run(
                [
                    str(CLANG),
                    "-std=c11",
                    "-O2",
                    "-Wall",
                    "-Wextra",
                    "-Werror",
                    "-pedantic",
                    "-Iruntime",
                    str(ROOT / "runtime" / "es_parallel.c"),
                    str(harness),
                    "-o",
                    str(executable),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            result = subprocess.run([str(executable)], check=True, capture_output=True, text=True, timeout=30)
            self.assertEqual(result.stdout.strip(), "native parallel checks passed")


if __name__ == "__main__":
    unittest.main()
