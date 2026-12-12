#include "es_parallel.h"

#include <stdatomic.h>
#include <stddef.h>
#include <stdlib.h>
#include <threads.h>

#define ES_PARALLEL_ALIGNMENT 128
#define ES_PARALLEL_MAX_WORKERS 64
#define ES_SPLITMIX_INCREMENT UINT64_C(0x9e3779b97f4a7c15)

typedef struct {
    _Alignas(ES_PARALLEL_ALIGNMENT) _Atomic int64_t failed_index;
    es_parallel_task_fn task;
    void *context;
    uint64_t seed;
    int64_t grain;
} es_parallel_dispatch_t;

typedef struct es_parallel_worker {
    _Alignas(ES_PARALLEL_ALIGNMENT) _Atomic int64_t next;
    int64_t end;
    size_t worker_index;
    size_t worker_count;
    es_parallel_dispatch_t *dispatch;
    struct es_parallel_worker *workers;
} es_parallel_worker_t;

_Static_assert(_Alignof(es_parallel_dispatch_t) >= ES_PARALLEL_ALIGNMENT, "dispatch alignment");
_Static_assert(sizeof(es_parallel_dispatch_t) % ES_PARALLEL_ALIGNMENT == 0, "dispatch stride");
_Static_assert(_Alignof(es_parallel_worker_t) >= ES_PARALLEL_ALIGNMENT, "worker alignment");
_Static_assert(sizeof(es_parallel_worker_t) % ES_PARALLEL_ALIGNMENT == 0, "worker stride");

static uint64_t es_splitmix64(uint64_t value) {
    value = (value ^ (value >> 30)) * UINT64_C(0xbf58476d1ce4e5b9);
    value = (value ^ (value >> 27)) * UINT64_C(0x94d049bb133111eb);
    return value ^ (value >> 31);
}

uint64_t es_parallel_child_seed(uint64_t seed, int64_t logical_index) {
    return es_splitmix64(seed + ES_SPLITMIX_INCREMENT * ((uint64_t)logical_index + 1));
}

static void es_record_failure(es_parallel_dispatch_t *dispatch, int64_t index) {
    int64_t previous = atomic_load_explicit(&dispatch->failed_index, memory_order_relaxed);
    while (index < previous && !atomic_compare_exchange_weak_explicit(&dispatch->failed_index, &previous, index, memory_order_release, memory_order_relaxed)) {}
}

static bool es_take_range(es_parallel_worker_t *worker, size_t victim, int64_t *out_start, int64_t *out_end) {
    es_parallel_worker_t *source = &worker->workers[victim];
    int64_t start = atomic_load_explicit(&source->next, memory_order_relaxed);
    int64_t remaining;
    int64_t next;
    do {
        if (start >= source->end) return false;
        remaining = source->end - start;
        next = start + (remaining < worker->dispatch->grain ? remaining : worker->dispatch->grain);
    } while (!atomic_compare_exchange_weak_explicit(&source->next, &start, next, memory_order_relaxed, memory_order_relaxed));
    remaining = source->end - start;
    *out_start = start;
    *out_end = start + (remaining < worker->dispatch->grain ? remaining : worker->dispatch->grain);
    return true;
}

static bool es_take_work(es_parallel_worker_t *worker, int64_t *out_start, int64_t *out_end) {
    size_t offset;
    if (es_take_range(worker, worker->worker_index, out_start, out_end)) return true;
    for (offset = 1; offset < worker->worker_count; ++offset) {
        size_t victim = (worker->worker_index + offset) % worker->worker_count;
        if (es_take_range(worker, victim, out_start, out_end)) return true;
    }
    return false;
}

static int es_run_worker(void *argument) {
    es_parallel_worker_t *worker = argument;
    int64_t start;
    int64_t end;
    while (es_take_work(worker, &start, &end)) {
        int64_t index;
        for (index = start; index < end; ++index) {
            int64_t failed = atomic_load_explicit(&worker->dispatch->failed_index, memory_order_acquire);
            if (index > failed) continue;
            if (worker->dispatch->task(index, es_parallel_child_seed(worker->dispatch->seed, index), worker->dispatch->context) != 0) es_record_failure(worker->dispatch, index);
        }
    }
    return 0;
}

static void *es_align_pointer(void *pointer) {
    uintptr_t value = (uintptr_t)pointer;
    value = (value + ES_PARALLEL_ALIGNMENT - 1) & ~(uintptr_t)(ES_PARALLEL_ALIGNMENT - 1);
    return (void *)value;
}

bool es_parallel_for(int64_t begin, int64_t end, int64_t worker_count, int64_t grain, uint64_t seed, es_parallel_task_fn task, void *context, int64_t *out_failed_index) {
    int64_t count;
    size_t workers_count;
    size_t workers_created = 0;
    size_t i;
    size_t raw_size;
    void *allocation;
    es_parallel_dispatch_t *dispatch;
    es_parallel_worker_t *workers;
    thrd_t threads[ES_PARALLEL_MAX_WORKERS];
    if (!out_failed_index || !task || begin < 0 || end < begin || worker_count < 1 || worker_count > ES_PARALLEL_MAX_WORKERS || grain < 1) return false;
    count = end - begin;
    if (count == 0) {
        *out_failed_index = -1;
        return true;
    }
    workers_count = (size_t)(worker_count < count ? worker_count : count);
    raw_size = sizeof(es_parallel_dispatch_t) + (ES_PARALLEL_ALIGNMENT - 1) + workers_count * sizeof(es_parallel_worker_t) + (ES_PARALLEL_ALIGNMENT - 1);
    allocation = malloc(raw_size);
    if (!allocation) return false;
    dispatch = es_align_pointer(allocation);
    workers = es_align_pointer((unsigned char *)dispatch + sizeof(es_parallel_dispatch_t));
    if ((uintptr_t)dispatch % ES_PARALLEL_ALIGNMENT || (uintptr_t)workers % ES_PARALLEL_ALIGNMENT) {
        free(allocation);
        return false;
    }
    atomic_init(&dispatch->failed_index, INT64_MAX);
    dispatch->task = task;
    dispatch->context = context;
    dispatch->seed = seed;
    dispatch->grain = grain;
    for (i = 0; i < workers_count; ++i) {
        int64_t quotient = count / (int64_t)workers_count;
        int64_t remainder = count % (int64_t)workers_count;
        int64_t prefix = quotient * (int64_t)i + ((int64_t)i < remainder ? (int64_t)i : remainder);
        int64_t length = quotient + ((int64_t)i < remainder ? 1 : 0);
        atomic_init(&workers[i].next, begin + prefix);
        workers[i].end = begin + prefix + length;
        workers[i].worker_index = i;
        workers[i].worker_count = workers_count;
        workers[i].dispatch = dispatch;
        workers[i].workers = workers;
    }
    for (i = 1; i < workers_count; ++i) {
        if (thrd_create(&threads[workers_created], es_run_worker, &workers[i]) != thrd_success) break;
        workers_created++;
    }
    es_run_worker(&workers[0]);
    for (i = workers_created + 1; i < workers_count; ++i) es_run_worker(&workers[i]);
    for (i = 0; i < workers_created; ++i) {
        int result;
        thrd_join(threads[i], &result);
        (void)result;
    }
    {
        int64_t failed = atomic_load_explicit(&dispatch->failed_index, memory_order_acquire);
        *out_failed_index = failed == INT64_MAX ? -1 : failed;
    }
    free(allocation);
    return true;
}

int64_t es_parallel_worker_alignment(void) {
    return (int64_t)_Alignof(es_parallel_worker_t);
}

int64_t es_parallel_worker_stride(void) {
    return (int64_t)sizeof(es_parallel_worker_t);
}
