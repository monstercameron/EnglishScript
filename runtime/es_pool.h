#ifndef ES_POOL_H
#define ES_POOL_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>

#if defined(_WIN32)
#define ES_POOL_API __declspec(dllexport)
#else
#define ES_POOL_API
#endif

#define ES_CACHELINE_ALIGN 128
#define ES_POOL_MAX_WORKERS 64
#define ES_F64_TILE_SIZE 256
#define ES_POOL_DEFAULT_SERIAL_THRESHOLD 4096
#define ES_POOL_WORK_THRESHOLD 24576
#define ES_POOL_WORK_PER_WORKER 20000000u

#define ES_STEAL_EMPTY 0
#define ES_STEAL_OK 1
#define ES_STEAL_ABORT (-1)

typedef struct es_pool es_pool_t;
typedef struct es_deque es_deque_t;
typedef struct es_chunk_out es_chunk_out_t;
typedef struct es_fail_tracker es_fail_tracker_t;

typedef void (*es_pool_body_fn)(size_t start, size_t end, size_t worker_index, void *context);

typedef struct {
    uint64_t state;
} es_rng_t;

typedef enum {
    ES_REDUCE_ADD = 0,
    ES_REDUCE_MUL = 1,
    ES_REDUCE_MIN = 2,
    ES_REDUCE_MAX = 3
} es_reduce_op_t;

typedef double (*es_f64_eval_fn)(size_t index, void *context);
typedef int64_t (*es_i64_eval_fn)(size_t index, void *context);

ES_POOL_API es_deque_t *es_deque_create(size_t initial_cap);
ES_POOL_API void es_deque_destroy(es_deque_t *dq);
ES_POOL_API bool es_deque_push(es_deque_t *dq, uintptr_t item);
ES_POOL_API bool es_deque_take(es_deque_t *dq, uintptr_t *out_item);
ES_POOL_API int es_deque_steal(es_deque_t *dq, uintptr_t *out_item);

ES_POOL_API es_pool_t *es_pool_create(size_t workers);
ES_POOL_API void es_pool_destroy(es_pool_t *pool);
ES_POOL_API size_t es_pool_worker_count(const es_pool_t *pool);
ES_POOL_API size_t es_pool_default_workers(void);
ES_POOL_API void es_pool_run_on(es_pool_t *pool, size_t count, size_t chunk, es_pool_body_fn body, void *context);
ES_POOL_API void es_pool_run(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t workers);
ES_POOL_API void es_pool_shutdown_default(void);

ES_POOL_API size_t es_pool_cacheline_size(void);
ES_POOL_API size_t es_pool_worker_stride(void);
ES_POOL_API size_t es_pool_deque_stride(void);
ES_POOL_API size_t es_pool_align_chunk(size_t chunk, size_t elem_size);
ES_POOL_API size_t es_pool_serial_threshold(void);
ES_POOL_API void es_pool_set_serial_threshold(size_t threshold);

ES_POOL_API es_chunk_out_t *es_chunk_out_create(size_t num_chunks);
ES_POOL_API void es_chunk_out_destroy(es_chunk_out_t *out);
ES_POOL_API bool es_chunk_out_write(es_chunk_out_t *out, size_t chunk_index, const char *bytes, size_t len);
ES_POOL_API bool es_chunk_out_printf(es_chunk_out_t *out, size_t chunk_index, const char *fmt, ...);
ES_POOL_API bool es_chunk_out_flush_file(const es_chunk_out_t *out, size_t max_chunks, FILE *stream);
ES_POOL_API bool es_chunk_out_flatten(const es_chunk_out_t *out, size_t max_chunks, char **out_bytes, size_t *out_len);

ES_POOL_API es_fail_tracker_t *es_fail_create(void);
ES_POOL_API void es_fail_destroy(es_fail_tracker_t *ft);
ES_POOL_API bool es_fail_should_skip(const es_fail_tracker_t *ft, size_t index);
ES_POOL_API bool es_fail_record(es_fail_tracker_t *ft, size_t index, int code, const char *message);
ES_POOL_API bool es_fail_get(const es_fail_tracker_t *ft, size_t *out_index, int *out_code, const char **out_message);

ES_POOL_API uint64_t es_splitmix64_step(uint64_t *state);
ES_POOL_API uint64_t es_rng_child_seed(uint64_t base_seed, uint64_t logical_index);
ES_POOL_API es_rng_t es_rng_for_index(uint64_t base_seed, uint64_t logical_index);
ES_POOL_API uint64_t es_rng_next_u64(es_rng_t *rng);
ES_POOL_API uint64_t es_rng_next_below(es_rng_t *rng, uint64_t span);

ES_POOL_API double es_f64_reduce_slice(const double *values, size_t count, es_reduce_op_t op);
ES_POOL_API bool es_pool_reduce_f64(es_pool_t *pool, size_t count, es_f64_eval_fn eval_fn, void *context, es_reduce_op_t op, size_t workers, double *out_result);
ES_POOL_API bool es_i64_reduce_slice(const int64_t *values, size_t count, es_reduce_op_t op, int64_t *out_result, bool *out_overflow);
ES_POOL_API bool es_pool_reduce_i64(es_pool_t *pool, size_t count, es_i64_eval_fn eval_fn, void *context, es_reduce_op_t op, size_t workers, int64_t *out_result, bool *out_overflow);

ES_POOL_API size_t es_pool_choose_workers(size_t count, size_t body_cost);
ES_POOL_API void es_pool_run_force(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t workers);
ES_POOL_API bool es_ptrs_unique(const void *const *ptrs, size_t count);
ES_POOL_API void *es_pool_scratch_acquire(size_t bytes);
ES_POOL_API void es_pool_scratch_release(void *ptr);

typedef struct {
    int64_t num;
    uint32_t den;
} es_frac_t;

ES_POOL_API bool es_frac_add(es_frac_t a, es_frac_t b, es_frac_t *out);
ES_POOL_API bool es_frac_sub(es_frac_t a, es_frac_t b, es_frac_t *out);
ES_POOL_API bool es_frac_mul(es_frac_t a, es_frac_t b, es_frac_t *out);
ES_POOL_API bool es_frac_div(es_frac_t a, es_frac_t b, es_frac_t *out);
ES_POOL_API bool es_frac_rem(es_frac_t a, es_frac_t b, es_frac_t *out);
ES_POOL_API bool es_frac_neg(es_frac_t a, es_frac_t *out);
ES_POOL_API bool es_frac_abs(es_frac_t a, es_frac_t *out);
ES_POOL_API int es_frac_cmp(es_frac_t a, es_frac_t b);
ES_POOL_API bool es_frac_round(es_frac_t a, char how, es_frac_t *out);
ES_POOL_API bool es_frac_is_whole(es_frac_t a);
ES_POOL_API bool es_frac_repeat_count(es_frac_t a, int64_t *out_count);

#endif
