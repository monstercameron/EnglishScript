import ctypes
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript.runtime import World, _splitmix64_step


ROOT = Path(__file__).resolve().parents[1]
RUNTIME_DIR = ROOT / "runtime"
ES_POOL_C = RUNTIME_DIR / "es_pool.c"
ES_POOL_H = RUNTIME_DIR / "es_pool.h"


STRESS_C = r'''
#include "es_pool.h"

#include <assert.h>
#include <limits.h>
#include <math.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    es_deque_t *dq;
    _Atomic uint8_t *seen;
    _Atomic int done;
    _Atomic size_t stolen;
    size_t n_items;
} deque_stress_t;

static void *thief_main(void *arg) {
    deque_stress_t *st = (deque_stress_t *)arg;
    while (!atomic_load_explicit(&st->done, memory_order_acquire)) {
        uintptr_t item = 0;
        int rc = es_deque_steal(st->dq, &item);
        if (rc == ES_STEAL_OK) {
            uint8_t prev = atomic_fetch_add_explicit(&st->seen[item - 1], 1, memory_order_relaxed);
            assert(prev == 0);
            atomic_fetch_add_explicit(&st->stolen, 1, memory_order_relaxed);
        } else {
            sched_yield();
        }
    }
    for (;;) {
        uintptr_t item = 0;
        int rc = es_deque_steal(st->dq, &item);
        if (rc == ES_STEAL_OK) {
            uint8_t prev = atomic_fetch_add_explicit(&st->seen[item - 1], 1, memory_order_relaxed);
            assert(prev == 0);
            atomic_fetch_add_explicit(&st->stolen, 1, memory_order_relaxed);
        } else if (rc == ES_STEAL_EMPTY) {
            break;
        }
    }
    return NULL;
}

static void run_deque_stress(size_t n_items) {
    es_deque_t *dq = es_deque_create(16);
    _Atomic uint8_t *seen = (_Atomic uint8_t *)calloc(n_items, sizeof(_Atomic uint8_t));
    deque_stress_t st;
    pthread_t thieves[7];
    size_t i;
    size_t taken = 0;
    assert(dq && seen);
    st.dq = dq;
    st.seen = seen;
    atomic_init(&st.done, 0);
    atomic_init(&st.stolen, 0);
    st.n_items = n_items;
    for (i = 0; i < 7; ++i) assert(pthread_create(&thieves[i], NULL, thief_main, &st) == 0);
    for (i = 0; i < n_items; ++i) {
        assert(es_deque_push(dq, (uintptr_t)(i + 1)));
        if ((i & 3) == 3) {
            uintptr_t item = 0;
            if (es_deque_take(dq, &item)) {
                uint8_t prev = atomic_fetch_add_explicit(&seen[item - 1], 1, memory_order_relaxed);
                assert(prev == 0);
                taken++;
            }
        }
    }
    for (;;) {
        uintptr_t item = 0;
        if (es_deque_take(dq, &item)) {
            uint8_t prev = atomic_fetch_add_explicit(&seen[item - 1], 1, memory_order_relaxed);
            assert(prev == 0);
            taken++;
        } else {
            break;
        }
    }
    atomic_store_explicit(&st.done, 1, memory_order_release);
    for (i = 0; i < 7; ++i) pthread_join(thieves[i], NULL);
    for (i = 0; i < n_items; ++i) assert(atomic_load_explicit(&seen[i], memory_order_relaxed) == 1);
    assert(taken + atomic_load_explicit(&st.stolen, memory_order_relaxed) == n_items);
    free(seen);
    es_deque_destroy(dq);
    printf("DEQUE_OK items=%zu taken=%zu stolen=%zu\n", n_items, taken, atomic_load_explicit(&st.stolen, memory_order_relaxed));
}

typedef struct {
    pthread_t caller;
    _Atomic size_t ran_count;
    _Atomic int saw_other_thread;
} serial_ctx_t;

static void serial_check_body(size_t start, size_t end, size_t worker_index, void *raw) {
    serial_ctx_t *ctx = (serial_ctx_t *)raw;
    (void)worker_index;
    if (!pthread_equal(pthread_self(), ctx->caller)) {
        atomic_store_explicit(&ctx->saw_other_thread, 1, memory_order_relaxed);
    }
    atomic_fetch_add_explicit(&ctx->ran_count, end - start, memory_order_relaxed);
}

static void run_padding_and_serial_checks(void) {
    serial_ctx_t ctx;
    assert(es_pool_cacheline_size() == 128);
    assert(es_pool_worker_stride() % 128 == 0);
    assert(es_pool_deque_stride() % 128 == 0);
    assert(es_pool_align_chunk(1, 8) == 16);
    assert(es_pool_align_chunk(17, 8) == 32);
    assert(es_pool_align_chunk(1, 4) == 32);
    assert(es_pool_serial_threshold() == ES_POOL_DEFAULT_SERIAL_THRESHOLD);
    ctx.caller = pthread_self();
    atomic_init(&ctx.ran_count, 0);
    atomic_init(&ctx.saw_other_thread, 0);
    es_pool_run(1024, 64, serial_check_body, &ctx, 16);
    assert(atomic_load_explicit(&ctx.ran_count, memory_order_relaxed) == 1024);
    assert(atomic_load_explicit(&ctx.saw_other_thread, memory_order_relaxed) == 0);
    if (!getenv("ES_WORKERS")) {
        size_t cores = es_pool_default_workers();
        size_t exp8 = cores < 8 ? cores : 8;
        assert(es_pool_choose_workers(2000, 6) == 1);
        assert(es_pool_choose_workers(1, 100000000) == 1);
        assert(es_pool_choose_workers(20000, 8269) == (exp8 < 2 ? 1 : exp8));
        assert(es_pool_choose_workers(1000000, 8269) == cores);
    }
    printf("SERIAL_AND_PADDING_OK\n");
}

typedef struct {
    es_pool_t *pool;
    _Atomic int64_t total;
} nested_ctx_t;

static void nested_inner(size_t start, size_t end, size_t worker_index, void *raw) {
    nested_ctx_t *ctx = (nested_ctx_t *)raw;
    int64_t local = 0;
    size_t i;
    (void)worker_index;
    for (i = start; i < end; ++i) local += (int64_t)(i + 1);
    atomic_fetch_add_explicit(&ctx->total, local, memory_order_relaxed);
}

static void nested_mid(size_t start, size_t end, size_t worker_index, void *raw) {
    nested_ctx_t *ctx = (nested_ctx_t *)raw;
    size_t i;
    (void)worker_index;
    for (i = start; i < end; ++i) {
        if (ctx->pool) es_pool_run_on(ctx->pool, 32, 4, nested_inner, ctx);
        else es_pool_run(32, 4, nested_inner, ctx, 8);
    }
}

static void nested_outer(size_t start, size_t end, size_t worker_index, void *raw) {
    nested_ctx_t *ctx = (nested_ctx_t *)raw;
    size_t i;
    (void)worker_index;
    for (i = start; i < end; ++i) {
        if (ctx->pool) es_pool_run_on(ctx->pool, 16, 2, nested_mid, ctx);
        else es_pool_run(16, 2, nested_mid, ctx, 8);
    }
}

static void *external_caller_main(void *arg) {
    nested_ctx_t *ctx = (nested_ctx_t *)arg;
    es_pool_run(8, 1, nested_outer, ctx, 8);
    return NULL;
}

static void run_nested_checks(void) {
    size_t saved = es_pool_serial_threshold();
    size_t ws[] = {1, 2, 4, 8, 16};
    size_t k;
    int64_t expected = (int64_t)8 * 16 * (32 * 33 / 2);
    es_pool_set_serial_threshold(0);
    for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
        es_pool_t *pool = es_pool_create(ws[k]);
        nested_ctx_t ctx;
        assert(pool);
        ctx.pool = pool;
        atomic_init(&ctx.total, 0);
        es_pool_run_on(pool, 8, 1, nested_outer, &ctx);
        assert(atomic_load_explicit(&ctx.total, memory_order_relaxed) == expected);
        es_pool_destroy(pool);
    }
    {
        nested_ctx_t c1 = {NULL, 0};
        nested_ctx_t c2 = {NULL, 0};
        pthread_t t1;
        pthread_t t2;
        assert(pthread_create(&t1, NULL, external_caller_main, &c1) == 0);
        assert(pthread_create(&t2, NULL, external_caller_main, &c2) == 0);
        pthread_join(t1, NULL);
        pthread_join(t2, NULL);
        assert(atomic_load_explicit(&c1.total, memory_order_relaxed) == expected);
        assert(atomic_load_explicit(&c2.total, memory_order_relaxed) == expected);
    }
    es_pool_shutdown_default();
    es_pool_set_serial_threshold(saved);
    printf("NESTED_OK\n");
}

typedef struct {
    es_chunk_out_t *out;
    es_fail_tracker_t *fail;
    size_t chunk;
    uint64_t seed;
    size_t fail_start;
} det_ctx_t;

static void det_body(size_t start, size_t end, size_t worker_index, void *raw) {
    det_ctx_t *ctx = (det_ctx_t *)raw;
    size_t cidx = start / ctx->chunk;
    size_t i;
    (void)worker_index;
    for (i = start; i < end; ++i) {
        if (es_fail_should_skip(ctx->fail, i)) continue;
        es_rng_t rng = es_rng_for_index(ctx->seed, (uint64_t)i);
        uint64_t a = es_rng_next_u64(&rng);
        uint64_t b = es_rng_next_below(&rng, 997);
        if (ctx->fail_start != SIZE_MAX && i >= ctx->fail_start && (i % 5 == 0)) {
            char msg[64];
            snprintf(msg, sizeof(msg), "err-at-%zu", i);
            es_fail_record(ctx->fail, i, (int)(i % 89) + 1, msg);
        }
        assert(es_chunk_out_printf(ctx->out, cidx, "%zu|%llu|%llu\n", i, (unsigned long long)a, (unsigned long long)b));
    }
}

static double f64_nonassoc(size_t i, void *raw) {
    (void)raw;
    if ((i & 3) == 0) return 1e16 + (double)i * 0.125;
    if ((i & 3) == 1) return -1e16 + (double)(i % 19) * 0.0625;
    if ((i & 3) == 2) return 1.0 / (double)(i + 1);
    return -0.3333333333333333 * (double)(i % 23);
}

static double f64_mul_eval(size_t i, void *raw) {
    (void)raw;
    return 1.0 + ((double)((i % 7) - 3)) * 1e-4;
}

static int64_t i64_arr_eval(size_t i, void *raw) {
    return ((const int64_t *)raw)[i];
}

static uint64_t dbl_bits(double v) {
    uint64_t b = 0;
    memcpy(&b, &v, sizeof(b));
    return b;
}

static void run_determinism_checks(void) {
    size_t saved = es_pool_serial_threshold();
    size_t count = 2048;
    size_t chunk = 32;
    size_t num_chunks = (count + chunk - 1) / chunk;
    size_t ws[] = {1, 2, 4, 8, 16};
    char *ref_bytes = NULL;
    size_t ref_len = 0;
    size_t f64_sizes[] = {0, 1, 255, 256, 257, 1024, 5000};
    size_t k;
    size_t s;
    es_pool_set_serial_threshold(0);

    for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
        es_chunk_out_t *out = es_chunk_out_create(num_chunks);
        es_fail_tracker_t *ft = es_fail_create();
        det_ctx_t ctx = {out, ft, chunk, UINT64_C(0xCAFEBABE12345678), SIZE_MAX};
        char *flat = NULL;
        size_t flen = 0;
        es_pool_run(count, chunk, det_body, &ctx, ws[k]);
        assert(es_chunk_out_flatten(out, num_chunks, &flat, &flen));
        if (k == 0) {
            ref_bytes = flat;
            ref_len = flen;
        } else {
            assert(flen == ref_len);
            assert(memcmp(flat, ref_bytes, ref_len) == 0);
            free(flat);
        }
        {
            FILE *tmp = tmpfile();
            assert(tmp != NULL);
            assert(es_chunk_out_flush_file(out, num_chunks, tmp));
            assert(fseek(tmp, 0, SEEK_END) == 0);
            assert((size_t)ftell(tmp) == ref_len);
            fclose(tmp);
        }
        es_chunk_out_destroy(out);
        es_fail_destroy(ft);

        out = es_chunk_out_create(num_chunks);
        ft = es_fail_create();
        ctx.out = out;
        ctx.fail = ft;
        ctx.fail_start = 73;
        es_pool_run(count, chunk, det_body, &ctx, ws[k]);
        {
            size_t fidx = 0;
            int fcode = 0;
            const char *fmsg = NULL;
            assert(es_fail_get(ft, &fidx, &fcode, &fmsg));
            assert(fidx == 75);
            assert(fcode == (int)(75 % 89) + 1);
            assert(strcmp(fmsg, "err-at-75") == 0);
        }
        es_chunk_out_destroy(out);
        es_fail_destroy(ft);
    }
    free(ref_bytes);

    for (s = 0; s < sizeof(f64_sizes) / sizeof(f64_sizes[0]); ++s) {
        size_t n = f64_sizes[s];
        double *vals = n ? (double *)malloc(n * sizeof(double)) : NULL;
        size_t i;
        uint64_t ref_add_bits;
        uint64_t ref_min_bits;
        uint64_t ref_max_bits;
        for (i = 0; i < n; ++i) vals[i] = f64_nonassoc(i, NULL);
        ref_add_bits = dbl_bits(es_f64_reduce_slice(vals, n, ES_REDUCE_ADD));
        ref_min_bits = dbl_bits(es_f64_reduce_slice(vals, n, ES_REDUCE_MIN));
        ref_max_bits = dbl_bits(es_f64_reduce_slice(vals, n, ES_REDUCE_MAX));
        free(vals);
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            double r_add = 0.0;
            double r_min = 0.0;
            double r_max = 0.0;
            double r_mul = 0.0;
            assert(es_pool_reduce_f64(NULL, n, f64_nonassoc, NULL, ES_REDUCE_ADD, ws[k], &r_add));
            assert(es_pool_reduce_f64(NULL, n, f64_nonassoc, NULL, ES_REDUCE_MIN, ws[k], &r_min));
            assert(es_pool_reduce_f64(NULL, n, f64_nonassoc, NULL, ES_REDUCE_MAX, ws[k], &r_max));
            assert(es_pool_reduce_f64(NULL, n, f64_mul_eval, NULL, ES_REDUCE_MUL, ws[k], &r_mul));
            assert(dbl_bits(r_add) == ref_add_bits);
            assert(dbl_bits(r_min) == ref_min_bits);
            assert(dbl_bits(r_max) == ref_max_bits);
            if (n > 0) assert(!isnan(r_mul));
        }
    }

    {
        int64_t arr[1024];
        size_t i;
        for (i = 0; i < 1024; ++i) arr[i] = 0;
        arr[0] = INT64_MAX;
        arr[1] = 5000;
        arr[1023] = -5000;
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t out = 0;
            bool ov = false;
            assert(es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_ADD, ws[k], &out, &ov));
            assert(!ov && out == INT64_MAX);
        }
        arr[1023] = 0;
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t out = 0;
            bool ov = false;
            assert(!es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_ADD, ws[k], &out, &ov));
            assert(ov);
        }
        for (i = 0; i < 1024; ++i) arr[i] = 0;
        arr[0] = INT64_MIN;
        arr[512] = -1;
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t out = 0;
            bool ov = false;
            assert(!es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_ADD, ws[k], &out, &ov));
            assert(ov);
        }
        for (i = 0; i < 1024; ++i) arr[i] = 1;
        arr[3] = INT64_C(1000000000);
        arr[400] = INT64_C(1000000000);
        arr[900] = INT64_C(1000000000);
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t out = 0;
            bool ov = false;
            assert(!es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_MUL, ws[k], &out, &ov));
            assert(ov);
        }
        arr[1000] = 0;
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t out = 0;
            bool ov = false;
            assert(es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_MUL, ws[k], &out, &ov));
            assert(!ov && out == 0);
        }
        for (i = 0; i < 1024; ++i) arr[i] = (int64_t)i - 500;
        for (k = 0; k < sizeof(ws) / sizeof(ws[0]); ++k) {
            int64_t mn = 0;
            int64_t mx = 0;
            bool ov = false;
            assert(es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_MIN, ws[k], &mn, &ov));
            assert(!ov && mn == -500);
            assert(es_pool_reduce_i64(NULL, 1024, i64_arr_eval, arr, ES_REDUCE_MAX, ws[k], &mx, &ov));
            assert(!ov && mx == 523);
        }
    }

    es_pool_shutdown_default();
    es_pool_set_serial_threshold(saved);
    printf("DETERMINISM_OK\n");
}

int main(void) {
    run_padding_and_serial_checks();
    run_deque_stress(60000);
    run_nested_checks();
    run_determinism_checks();
    return 0;
}
'''


class _EsRng(ctypes.Structure):
    _fields_ = [("state", ctypes.c_uint64)]


class NativePoolTests(unittest.TestCase):
    """Tests for the C11 Chase-Lev fork-join pool and determinism contract."""

    def test_c11_compiles_for_linux_and_all_four_zig_targets(self):
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        with tempfile.TemporaryDirectory() as folder:
            out_obj = Path(folder) / "es_pool.o"
            completed = subprocess.run(
                [clang, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-pthread", "-c", str(ES_POOL_C), "-o", str(out_obj)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

            zig_probe = subprocess.run(
                [sys.executable, "-m", "ziglang", "cc", "--version"],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            if zig_probe.returncode != 0:
                self.skipTest("ziglang is not installed")

            targets = (
                "aarch64-linux-musl",
                "x86_64-linux-musl",
                "aarch64-windows-gnu",
                "x86_64-windows-gnu",
            )
            for target in targets:
                with self.subTest(target=target):
                    target_obj = Path(folder) / f"es_pool_{target}.o"
                    res = subprocess.run(
                        [
                            sys.executable, "-m", "ziglang", "cc",
                            "-target", target,
                            "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror",
                            "-c", str(ES_POOL_C), "-o", str(target_obj),
                        ],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(res.returncode, 0, f"{target} failed:\n{res.stdout}\n{res.stderr}")

    def test_splitmix64_matches_python_runtime_exactly(self):
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        with tempfile.TemporaryDirectory() as folder:
            so_path = Path(folder) / "libes_pool.so"
            completed = subprocess.run(
                [clang, "-std=c11", "-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-pthread", str(ES_POOL_C), "-lm", "-o", str(so_path)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            lib = ctypes.CDLL(str(so_path))
            lib.es_splitmix64_step.argtypes = [ctypes.POINTER(ctypes.c_uint64)]
            lib.es_splitmix64_step.restype = ctypes.c_uint64
            lib.es_rng_child_seed.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
            lib.es_rng_child_seed.restype = ctypes.c_uint64
            lib.es_rng_for_index.argtypes = [ctypes.c_uint64, ctypes.c_uint64]
            lib.es_rng_for_index.restype = _EsRng
            lib.es_rng_next_u64.argtypes = [ctypes.POINTER(_EsRng)]
            lib.es_rng_next_u64.restype = ctypes.c_uint64
            lib.es_rng_next_below.argtypes = [ctypes.POINTER(_EsRng), ctypes.c_uint64]
            lib.es_rng_next_below.restype = ctypes.c_uint64

            seeds = [0, 1, 42, 0x123456789ABCDEF0, 0xFFFFFFFFFFFFFFFF, 0x9E3779B97F4A7C15]
            for seed in seeds:
                py_state = seed
                c_state = ctypes.c_uint64(seed)
                for idx in range(32):
                    py_state, py_z = _splitmix64_step(py_state)
                    c_z = lib.es_splitmix64_step(ctypes.byref(c_state))
                    self.assertEqual(c_z, py_z)
                    self.assertEqual(c_state.value, py_state)
                    self.assertEqual(lib.es_rng_child_seed(seed, idx), py_z)

            spans = [1, 2, 3, 7, 100, 997, 65537, (1 << 63) + 7]
            for seed in (0, 202604124, 0xDEADBEEFCAFEBABE):
                for idx in (0, 1, 17, 1024):
                    c_rng = lib.es_rng_for_index(seed, idx)
                    world = World()
                    world.rng_state = c_rng.state
                    for span in spans:
                        self.assertEqual(
                            lib.es_rng_next_below(ctypes.byref(c_rng), span),
                            world.next_below(span),
                        )

    def test_tsan_and_asan_ubsan_clean(self):
        clang = shutil.which("clang")
        if clang is None:
            self.skipTest("clang is not installed")
        with tempfile.TemporaryDirectory() as folder:
            src_path = Path(folder) / "stress.c"
            src_path.write_text(STRESS_C, encoding="utf-8")

            for name, flags in (
                ("tsan", ["-fsanitize=thread"]),
                ("asan_ubsan", ["-fsanitize=address,undefined"]),
            ):
                with self.subTest(sanitizer=name):
                    bin_path = Path(folder) / f"pool_{name}"
                    build = subprocess.run(
                        [
                            clang, "-std=c11", "-O1", "-g", "-Wall", "-Wextra", "-Werror",
                            *flags, "-pthread", "-I", str(RUNTIME_DIR),
                            str(ES_POOL_C), str(src_path), "-lm", "-o", str(bin_path),
                        ],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(build.returncode, 0, f"{name} build failed:\n{build.stdout}\n{build.stderr}")
                    run = subprocess.run(
                        [str(bin_path)],
                        cwd=ROOT,
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    self.assertEqual(run.returncode, 0, f"{name} run failed:\n{run.stdout}\n{run.stderr}")
                    self.assertIn("SERIAL_AND_PADDING_OK", run.stdout)
                    self.assertIn("DEQUE_OK", run.stdout)
                    self.assertIn("NESTED_OK", run.stdout)
                    self.assertIn("DETERMINISM_OK", run.stdout)
                    self.assertNotIn("WARNING: ThreadSanitizer", run.stderr)
                    self.assertNotIn("ERROR: AddressSanitizer", run.stderr)
                    self.assertNotIn("ERROR: LeakSanitizer", run.stderr)
                    self.assertNotIn("runtime error:", run.stderr)


if __name__ == "__main__":
    unittest.main()
