#include "es_pool.h"

#include <limits.h>
#include <math.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <pthread.h>
#include <sched.h>
#include <unistd.h>
#endif

#define ES_SPLITMIX_INCREMENT UINT64_C(0x9E3779B97F4A7C15)
#define ES_DEQUE_MIN_CAP 256
#define ES_MAX_TASK_LEAVES 4096
#define ES_STACK_TASKS 256
#define ES_FAIL_MSG_CAP 256

#if defined(_WIN32)
typedef HANDLE es_thread_t;
typedef CRITICAL_SECTION es_mutex_t;
typedef CONDITION_VARIABLE es_cond_t;

static void es_mutex_init(es_mutex_t *m) { InitializeCriticalSection(m); }
static void es_mutex_destroy(es_mutex_t *m) { DeleteCriticalSection(m); }
static void es_mutex_lock(es_mutex_t *m) { EnterCriticalSection(m); }
static void es_mutex_unlock(es_mutex_t *m) { LeaveCriticalSection(m); }
static void es_cond_init(es_cond_t *c) { InitializeConditionVariable(c); }
static void es_cond_destroy(es_cond_t *c) { (void)c; }
static void es_cond_wait(es_cond_t *c, es_mutex_t *m) { SleepConditionVariableCS(c, m, INFINITE); }
static void es_cond_broadcast(es_cond_t *c) { WakeAllConditionVariable(c); }
static void es_thread_yield(void) { SwitchToThread(); }

typedef struct {
    void (*fn)(void *);
    void *arg;
} es_win_trampoline_t;

static DWORD WINAPI es_win_thread_entry(LPVOID param) {
    es_win_trampoline_t t = *(es_win_trampoline_t *)param;
    free(param);
    t.fn(t.arg);
    return 0;
}

static bool es_thread_create(es_thread_t *t, void (*fn)(void *), void *arg) {
    es_win_trampoline_t *tr = (es_win_trampoline_t *)malloc(sizeof(es_win_trampoline_t));
    if (!tr) return false;
    tr->fn = fn;
    tr->arg = arg;
    *t = CreateThread(NULL, 0, es_win_thread_entry, tr, 0, NULL);
    if (!*t) {
        free(tr);
        return false;
    }
    return true;
}

static void es_thread_join(es_thread_t t) {
    WaitForSingleObject(t, INFINITE);
    CloseHandle(t);
}

static size_t es_cpu_count(void) {
    SYSTEM_INFO info;
    GetSystemInfo(&info);
    return info.dwNumberOfProcessors > 0 ? (size_t)info.dwNumberOfProcessors : 1;
}

static INIT_ONCE g_default_once = INIT_ONCE_STATIC_INIT;
static es_mutex_t g_default_mu;

static BOOL CALLBACK es_init_default_mu_cb(PINIT_ONCE once, PVOID param, PVOID *ctx) {
    (void)once;
    (void)param;
    (void)ctx;
    es_mutex_init(&g_default_mu);
    return TRUE;
}

static void es_default_lock(void) {
    InitOnceExecuteOnce(&g_default_once, es_init_default_mu_cb, NULL, NULL);
    es_mutex_lock(&g_default_mu);
}

static void es_default_unlock(void) {
    es_mutex_unlock(&g_default_mu);
}
#else
typedef pthread_t es_thread_t;
typedef pthread_mutex_t es_mutex_t;
typedef pthread_cond_t es_cond_t;

static void es_mutex_init(es_mutex_t *m) { pthread_mutex_init(m, NULL); }
static void es_mutex_destroy(es_mutex_t *m) { pthread_mutex_destroy(m); }
static void es_mutex_lock(es_mutex_t *m) { pthread_mutex_lock(m); }
static void es_mutex_unlock(es_mutex_t *m) { pthread_mutex_unlock(m); }
static void es_cond_init(es_cond_t *c) { pthread_cond_init(c, NULL); }
static void es_cond_destroy(es_cond_t *c) { pthread_cond_destroy(c); }
static void es_cond_wait(es_cond_t *c, es_mutex_t *m) { pthread_cond_wait(c, m); }
static void es_cond_broadcast(es_cond_t *c) { pthread_cond_broadcast(c); }
static void es_thread_yield(void) { sched_yield(); }

typedef struct {
    void (*fn)(void *);
    void *arg;
} es_posix_trampoline_t;

static void *es_posix_thread_entry(void *param) {
    es_posix_trampoline_t t = *(es_posix_trampoline_t *)param;
    free(param);
    t.fn(t.arg);
    return NULL;
}

static bool es_thread_create(es_thread_t *t, void (*fn)(void *), void *arg) {
    es_posix_trampoline_t *tr = (es_posix_trampoline_t *)malloc(sizeof(es_posix_trampoline_t));
    if (!tr) return false;
    tr->fn = fn;
    tr->arg = arg;
    if (pthread_create(t, NULL, es_posix_thread_entry, tr) != 0) {
        free(tr);
        return false;
    }
    return true;
}

static void es_thread_join(es_thread_t t) {
    pthread_join(t, NULL);
}

static size_t es_cpu_count(void) {
    long n = sysconf(_SC_NPROCESSORS_ONLN);
    return n > 0 ? (size_t)n : 1;
}

static es_mutex_t g_default_mu = PTHREAD_MUTEX_INITIALIZER;

static void es_default_lock(void) { es_mutex_lock(&g_default_mu); }
static void es_default_unlock(void) { es_mutex_unlock(&g_default_mu); }
#endif

static void *es_aligned_alloc(size_t align, size_t size) {
    size_t extra;
    void *raw;
    uintptr_t addr;
    void **slot;
    if (align < sizeof(void *)) align = sizeof(void *);
    extra = align - 1 + sizeof(void *);
    if (size > SIZE_MAX - extra) return NULL;
    raw = malloc(size + extra);
    if (!raw) return NULL;
    addr = ((uintptr_t)raw + sizeof(void *) + align - 1) & ~(uintptr_t)(align - 1);
    slot = (void **)(addr - sizeof(void *));
    *slot = raw;
    return (void *)addr;
}

static void es_aligned_free(void *ptr) {
    if (!ptr) return;
    void **slot = (void **)((uintptr_t)ptr - sizeof(void *));
    free(*slot);
}

typedef struct es_deque_array {
    size_t cap;
    size_t mask;
    struct es_deque_array *prev;
    _Atomic uintptr_t buf[];
} es_deque_array_t;

struct es_deque {
    _Alignas(ES_CACHELINE_ALIGN) _Atomic int64_t top;
    _Alignas(ES_CACHELINE_ALIGN) _Atomic int64_t bottom;
    _Alignas(ES_CACHELINE_ALIGN) _Atomic(es_deque_array_t *) array;
    es_deque_array_t *retired;
};

_Static_assert(_Alignof(es_deque_t) >= ES_CACHELINE_ALIGN, "deque alignment");
_Static_assert(sizeof(es_deque_t) % ES_CACHELINE_ALIGN == 0, "deque stride");

static es_deque_array_t *es_deque_array_alloc(size_t cap) {
    es_deque_array_t *a;
    size_t i;
    if (cap < ES_DEQUE_MIN_CAP) cap = ES_DEQUE_MIN_CAP;
    if ((cap & (cap - 1)) != 0) {
        size_t p = 1;
        while (p < cap && p <= (SIZE_MAX >> 1)) p <<= 1;
        cap = p;
    }
    if (cap > (SIZE_MAX - sizeof(es_deque_array_t)) / sizeof(_Atomic uintptr_t)) return NULL;
    a = (es_deque_array_t *)malloc(sizeof(es_deque_array_t) + cap * sizeof(_Atomic uintptr_t));
    if (!a) return NULL;
    a->cap = cap;
    a->mask = cap - 1;
    a->prev = NULL;
    for (i = 0; i < cap; ++i) atomic_init(&a->buf[i], 0);
    return a;
}

static bool es_deque_init(es_deque_t *dq, size_t initial_cap) {
    es_deque_array_t *a = es_deque_array_alloc(initial_cap);
    if (!a) return false;
    atomic_init(&dq->top, 0);
    atomic_init(&dq->bottom, 0);
    atomic_init(&dq->array, a);
    dq->retired = NULL;
    return true;
}

static void es_deque_deinit(es_deque_t *dq) {
    es_deque_array_t *cur = atomic_load_explicit(&dq->array, memory_order_relaxed);
    es_deque_array_t *ret = dq->retired;
    free(cur);
    while (ret) {
        es_deque_array_t *next = ret->prev;
        free(ret);
        ret = next;
    }
    atomic_store_explicit(&dq->array, NULL, memory_order_relaxed);
    dq->retired = NULL;
}

es_deque_t *es_deque_create(size_t initial_cap) {
    es_deque_t *dq = (es_deque_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, sizeof(es_deque_t));
    if (!dq) return NULL;
    if (!es_deque_init(dq, initial_cap)) {
        es_aligned_free(dq);
        return NULL;
    }
    return dq;
}

void es_deque_destroy(es_deque_t *dq) {
    if (!dq) return;
    es_deque_deinit(dq);
    es_aligned_free(dq);
}

static es_deque_array_t *es_deque_grow(es_deque_t *dq, es_deque_array_t *old_a, int64_t b, int64_t t) {
    size_t new_cap = old_a->cap << 1;
    es_deque_array_t *new_a;
    int64_t i;
    if (new_cap <= old_a->cap) return NULL;
    new_a = es_deque_array_alloc(new_cap);
    if (!new_a) return NULL;
    for (i = t; i < b; ++i) {
        uintptr_t v = atomic_load_explicit(&old_a->buf[(size_t)i & old_a->mask], memory_order_relaxed);
        atomic_store_explicit(&new_a->buf[(size_t)i & new_a->mask], v, memory_order_relaxed);
    }
    old_a->prev = dq->retired;
    dq->retired = old_a;
    atomic_store_explicit(&dq->array, new_a, memory_order_release);
    return new_a;
}

bool es_deque_push(es_deque_t *dq, uintptr_t item) {
    int64_t b = atomic_load_explicit(&dq->bottom, memory_order_relaxed);
    int64_t t = atomic_load_explicit(&dq->top, memory_order_acquire);
    es_deque_array_t *a = atomic_load_explicit(&dq->array, memory_order_relaxed);
    if (b - t > (int64_t)a->cap - 1) {
        a = es_deque_grow(dq, a, b, t);
        if (!a) return false;
    }
    atomic_store_explicit(&a->buf[(size_t)b & a->mask], item, memory_order_relaxed);
    atomic_thread_fence(memory_order_release);
    atomic_store_explicit(&dq->bottom, b + 1, memory_order_release);
    return true;
}

bool es_deque_take(es_deque_t *dq, uintptr_t *out_item) {
    int64_t b = atomic_load_explicit(&dq->bottom, memory_order_relaxed) - 1;
    es_deque_array_t *a = atomic_load_explicit(&dq->array, memory_order_relaxed);
    int64_t t;
    atomic_store_explicit(&dq->bottom, b, memory_order_relaxed);
    atomic_thread_fence(memory_order_seq_cst);
    t = atomic_load_explicit(&dq->top, memory_order_relaxed);
    if (t <= b) {
        uintptr_t x = atomic_load_explicit(&a->buf[(size_t)b & a->mask], memory_order_relaxed);
        if (t == b) {
            if (!atomic_compare_exchange_strong_explicit(&dq->top, &t, t + 1, memory_order_seq_cst, memory_order_relaxed)) {
                atomic_store_explicit(&dq->bottom, b + 1, memory_order_relaxed);
                return false;
            }
            atomic_store_explicit(&dq->bottom, b + 1, memory_order_relaxed);
        }
        *out_item = x;
        return true;
    }
    atomic_store_explicit(&dq->bottom, b + 1, memory_order_relaxed);
    return false;
}

int es_deque_steal(es_deque_t *dq, uintptr_t *out_item) {
    int64_t t = atomic_load_explicit(&dq->top, memory_order_acquire);
    int64_t b;
    atomic_thread_fence(memory_order_seq_cst);
    b = atomic_load_explicit(&dq->bottom, memory_order_acquire);
    if (t < b) {
        es_deque_array_t *a = atomic_load_explicit(&dq->array, memory_order_acquire);
        uintptr_t x = atomic_load_explicit(&a->buf[(size_t)t & a->mask], memory_order_relaxed);
        if (!atomic_compare_exchange_strong_explicit(&dq->top, &t, t + 1, memory_order_seq_cst, memory_order_relaxed)) {
            return ES_STEAL_ABORT;
        }
        *out_item = x;
        return ES_STEAL_OK;
    }
    return ES_STEAL_EMPTY;
}

typedef struct es_job es_job_t;

typedef struct {
    es_job_t *job;
    size_t leaf_begin;
    size_t leaf_end;
} es_task_t;

struct es_job {
    _Alignas(ES_CACHELINE_ALIGN) _Atomic size_t remaining;
    _Alignas(ES_CACHELINE_ALIGN) _Atomic size_t next_slot;
    size_t count;
    size_t chunk;
    size_t num_chunks;
    size_t num_leaves;
    size_t task_cap;
    es_task_t *tasks;
    es_pool_body_fn body;
    void *context;
};

typedef struct es_pool_worker {
    _Alignas(ES_CACHELINE_ALIGN) es_deque_t deque;
    es_pool_t *pool;
    size_t index;
    uint64_t rng;
    es_thread_t thread;
    bool has_thread;
} es_pool_worker_t;

_Static_assert(_Alignof(es_pool_worker_t) >= ES_CACHELINE_ALIGN, "worker alignment");
_Static_assert(sizeof(es_pool_worker_t) % ES_CACHELINE_ALIGN == 0, "worker stride");

struct es_pool {
    _Alignas(ES_CACHELINE_ALIGN) _Atomic size_t active_jobs;
    _Alignas(ES_CACHELINE_ALIGN) _Atomic int shutdown;
    _Alignas(ES_CACHELINE_ALIGN) _Atomic int slot0_busy;
    _Alignas(ES_CACHELINE_ALIGN) es_mutex_t wake_mu;
    es_cond_t wake_cv;
    size_t worker_count;
    es_pool_worker_t *workers;
};

static _Thread_local es_pool_t *g_tls_pool = NULL;
static _Thread_local size_t g_tls_worker_index = 0;

static _Atomic size_t g_serial_threshold = ES_POOL_DEFAULT_SERIAL_THRESHOLD;
static es_pool_t *g_default_pool = NULL;
typedef struct es_scratch_node {
    struct es_scratch_node *prev;
    struct es_scratch_node *next;
    _Alignas(16) unsigned char data[];
} es_scratch_node_t;

static size_t g_default_in_use = 0;
static bool g_atexit_registered = false;
static es_scratch_node_t *g_scratch_head = NULL;

static uint64_t es_fast_rand(uint64_t *state) {
    uint64_t x = *state;
    x ^= x >> 12;
    x ^= x << 25;
    x ^= x >> 27;
    *state = x;
    return x * UINT64_C(0x2545F4914F6CDD1D);
}

static void es_execute_leaf_range(es_job_t *job, size_t leaf_begin, size_t leaf_end, size_t worker_index) {
    size_t q = job->num_chunks / job->num_leaves;
    size_t r = job->num_chunks % job->num_leaves;
    size_t chunk_start = leaf_begin * q + (leaf_begin < r ? leaf_begin : r);
    size_t chunk_end = leaf_end * q + (leaf_end < r ? leaf_end : r);
    size_t c;
    for (c = chunk_start; c < chunk_end; ++c) {
        size_t s = c * job->chunk;
        size_t e = s + job->chunk;
        if (e > job->count) e = job->count;
        job->body(s, e, worker_index, job->context);
    }
}

static void es_execute_task(es_pool_worker_t *worker, es_task_t *task) {
    es_job_t *job = task->job;
    size_t lo = task->leaf_begin;
    size_t hi = task->leaf_end;
    while (hi - lo > 1) {
        size_t mid = lo + (hi - lo) / 2;
        size_t slot = atomic_fetch_add_explicit(&job->next_slot, 1, memory_order_relaxed);
        if (slot < job->task_cap) {
            es_task_t *right = &job->tasks[slot];
            right->job = job;
            right->leaf_begin = mid;
            right->leaf_end = hi;
            atomic_fetch_add_explicit(&job->remaining, 1, memory_order_relaxed);
            if (!es_deque_push(&worker->deque, (uintptr_t)right)) {
                es_execute_leaf_range(job, mid, hi, worker->index);
                atomic_fetch_sub_explicit(&job->remaining, 1, memory_order_acq_rel);
            }
            hi = mid;
        } else {
            break;
        }
    }
    es_execute_leaf_range(job, lo, hi, worker->index);
    atomic_fetch_sub_explicit(&job->remaining, 1, memory_order_acq_rel);
}

static bool es_try_steal(es_pool_worker_t *self, uintptr_t *out_item) {
    es_pool_t *pool = self->pool;
    size_t n = pool->worker_count;
    size_t start;
    size_t i;
    if (n <= 1) return false;
    start = (size_t)(es_fast_rand(&self->rng) % n);
    for (i = 0; i < n; ++i) {
        size_t victim = (start + i) % n;
        int rc;
        if (victim == self->index) continue;
        rc = es_deque_steal(&pool->workers[victim].deque, out_item);
        if (rc == ES_STEAL_OK) return true;
        if (rc == ES_STEAL_ABORT) {
            rc = es_deque_steal(&pool->workers[victim].deque, out_item);
            if (rc == ES_STEAL_OK) return true;
        }
    }
    return false;
}

static bool es_worker_step(es_pool_worker_t *self) {
    uintptr_t raw = 0;
    if (es_deque_take(&self->deque, &raw)) {
        es_execute_task(self, (es_task_t *)raw);
        return true;
    }
    if (es_try_steal(self, &raw)) {
        es_execute_task(self, (es_task_t *)raw);
        return true;
    }
    return false;
}

static void es_worker_main(void *arg) {
    es_pool_worker_t *self = (es_pool_worker_t *)arg;
    es_pool_t *pool = self->pool;
    g_tls_pool = pool;
    g_tls_worker_index = self->index;
    while (!atomic_load_explicit(&pool->shutdown, memory_order_acquire)) {
        if (es_worker_step(self)) continue;
        if (atomic_load_explicit(&pool->active_jobs, memory_order_acquire) > 0) {
            int spin;
            bool worked = false;
            for (spin = 0; spin < 32; ++spin) {
                if (es_worker_step(self)) {
                    worked = true;
                    break;
                }
                if (atomic_load_explicit(&pool->active_jobs, memory_order_acquire) == 0) break;
                es_thread_yield();
            }
            if (worked) continue;
        }
        es_mutex_lock(&pool->wake_mu);
        while (!atomic_load_explicit(&pool->shutdown, memory_order_acquire) &&
               atomic_load_explicit(&pool->active_jobs, memory_order_acquire) == 0) {
            es_cond_wait(&pool->wake_cv, &pool->wake_mu);
        }
        es_mutex_unlock(&pool->wake_mu);
    }
    g_tls_pool = NULL;
    g_tls_worker_index = 0;
}

size_t es_pool_default_workers(void) {
    size_t n = es_cpu_count();
    if (n < 1) n = 1;
    if (n > ES_POOL_MAX_WORKERS) n = ES_POOL_MAX_WORKERS;
    return n;
}

es_pool_t *es_pool_create(size_t workers) {
    es_pool_t *pool;
    size_t i;
    if (workers == 0) workers = es_pool_default_workers();
    if (workers > ES_POOL_MAX_WORKERS) workers = ES_POOL_MAX_WORKERS;
    pool = (es_pool_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, sizeof(es_pool_t));
    if (!pool) return NULL;
    memset(pool, 0, sizeof(es_pool_t));
    atomic_init(&pool->active_jobs, 0);
    atomic_init(&pool->shutdown, 0);
    atomic_init(&pool->slot0_busy, 0);
    es_mutex_init(&pool->wake_mu);
    es_cond_init(&pool->wake_cv);
    pool->worker_count = workers;
    pool->workers = (es_pool_worker_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, workers * sizeof(es_pool_worker_t));
    if (!pool->workers) {
        es_cond_destroy(&pool->wake_cv);
        es_mutex_destroy(&pool->wake_mu);
        es_aligned_free(pool);
        return NULL;
    }
    memset(pool->workers, 0, workers * sizeof(es_pool_worker_t));
    for (i = 0; i < workers; ++i) {
        pool->workers[i].pool = pool;
        pool->workers[i].index = i;
        pool->workers[i].rng = UINT64_C(0x9E3779B97F4A7C15) ^ ((uint64_t)(i + 1) * UINT64_C(0xBF58476D1CE4E5B9));
        if (pool->workers[i].rng == 0) pool->workers[i].rng = 1;
        pool->workers[i].has_thread = false;
        if (!es_deque_init(&pool->workers[i].deque, ES_DEQUE_MIN_CAP)) {
            size_t j;
            for (j = 0; j < i; ++j) es_deque_deinit(&pool->workers[j].deque);
            es_aligned_free(pool->workers);
            es_cond_destroy(&pool->wake_cv);
            es_mutex_destroy(&pool->wake_mu);
            es_aligned_free(pool);
            return NULL;
        }
    }
    for (i = 1; i < workers; ++i) {
        if (es_thread_create(&pool->workers[i].thread, es_worker_main, &pool->workers[i])) {
            pool->workers[i].has_thread = true;
        }
    }
    return pool;
}

void es_pool_destroy(es_pool_t *pool) {
    size_t i;
    if (!pool) return;
    es_mutex_lock(&pool->wake_mu);
    atomic_store_explicit(&pool->shutdown, 1, memory_order_release);
    es_cond_broadcast(&pool->wake_cv);
    es_mutex_unlock(&pool->wake_mu);
    for (i = 1; i < pool->worker_count; ++i) {
        if (pool->workers[i].has_thread) es_thread_join(pool->workers[i].thread);
    }
    for (i = 0; i < pool->worker_count; ++i) es_deque_deinit(&pool->workers[i].deque);
    es_aligned_free(pool->workers);
    es_cond_destroy(&pool->wake_cv);
    es_mutex_destroy(&pool->wake_mu);
    es_aligned_free(pool);
}

size_t es_pool_worker_count(const es_pool_t *pool) {
    return pool ? pool->worker_count : 0;
}

static void es_run_serial(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t worker_index) {
    if (chunk == 0 || chunk >= count) {
        body(0, count, worker_index, context);
        return;
    }
    for (size_t s = 0; s < count; s += chunk) {
        size_t e = s + chunk;
        if (e > count) e = count;
        body(s, e, worker_index, context);
    }
}

static void es_pool_run_internal(es_pool_t *pool, size_t count, size_t chunk, es_pool_body_fn body, void *context, bool check_threshold) {
    size_t threshold;
    size_t eff_chunk;
    size_t num_chunks;
    size_t num_leaves;
    bool nested;
    bool acquired_slot0 = false;
    es_pool_t *prev_pool = NULL;
    size_t prev_worker = 0;
    size_t my_index = 0;
    es_pool_worker_t *my_worker;
    es_task_t stack_tasks[ES_STACK_TASKS];
    es_task_t *heap_tasks = NULL;
    es_job_t job;
    es_task_t root;

    if (!body || count == 0) return;
    threshold = check_threshold ? atomic_load_explicit(&g_serial_threshold, memory_order_relaxed) : 0;
    if (!pool || pool->worker_count <= 1 || count < threshold) {
        size_t w = (g_tls_pool == pool && pool != NULL) ? g_tls_worker_index : 0;
        es_run_serial(count, chunk, body, context, w);
        return;
    }
    if (chunk == 0) {
        size_t target_chunks = pool->worker_count * 8;
        eff_chunk = (count + target_chunks - 1) / target_chunks;
        eff_chunk = es_pool_align_chunk(eff_chunk, sizeof(int64_t));
        if (eff_chunk == 0) eff_chunk = 16;
    } else {
        eff_chunk = chunk;
    }
    if (eff_chunk >= count) {
        size_t w = (g_tls_pool == pool) ? g_tls_worker_index : 0;
        body(0, count, w, context);
        return;
    }

    nested = (g_tls_pool == pool);
    if (nested) {
        my_index = g_tls_worker_index;
    } else {
        if (atomic_exchange_explicit(&pool->slot0_busy, 1, memory_order_acquire) != 0) {
            es_run_serial(count, eff_chunk, body, context, 0);
            return;
        }
        acquired_slot0 = true;
        prev_pool = g_tls_pool;
        prev_worker = g_tls_worker_index;
        g_tls_pool = pool;
        g_tls_worker_index = 0;
        my_index = 0;
    }

    num_chunks = (count + eff_chunk - 1) / eff_chunk;
    num_leaves = num_chunks;
    if (num_leaves > ES_MAX_TASK_LEAVES) num_leaves = ES_MAX_TASK_LEAVES;

    if (num_leaves > ES_STACK_TASKS) {
        heap_tasks = (es_task_t *)malloc(num_leaves * sizeof(es_task_t));
        if (!heap_tasks) {
            if (acquired_slot0) {
                g_tls_pool = prev_pool;
                g_tls_worker_index = prev_worker;
                atomic_store_explicit(&pool->slot0_busy, 0, memory_order_release);
            }
            es_run_serial(count, eff_chunk, body, context, my_index);
            return;
        }
    }

    atomic_init(&job.remaining, 1);
    atomic_init(&job.next_slot, 0);
    job.count = count;
    job.chunk = eff_chunk;
    job.num_chunks = num_chunks;
    job.num_leaves = num_leaves;
    job.task_cap = num_leaves;
    job.tasks = heap_tasks ? heap_tasks : stack_tasks;
    job.body = body;
    job.context = context;

    my_worker = &pool->workers[my_index];
    atomic_fetch_add_explicit(&pool->active_jobs, 1, memory_order_seq_cst);
    es_mutex_lock(&pool->wake_mu);
    es_cond_broadcast(&pool->wake_cv);
    es_mutex_unlock(&pool->wake_mu);

    root.job = &job;
    root.leaf_begin = 0;
    root.leaf_end = num_leaves;
    es_execute_task(my_worker, &root);

    while (atomic_load_explicit(&job.remaining, memory_order_acquire) > 0) {
        if (!es_worker_step(my_worker)) es_thread_yield();
    }

    atomic_fetch_sub_explicit(&pool->active_jobs, 1, memory_order_acq_rel);
    free(heap_tasks);

    if (acquired_slot0) {
        g_tls_pool = prev_pool;
        g_tls_worker_index = prev_worker;
        atomic_store_explicit(&pool->slot0_busy, 0, memory_order_release);
    }
}

void es_pool_run_on(es_pool_t *pool, size_t count, size_t chunk, es_pool_body_fn body, void *context) {
    es_pool_run_internal(pool, count, chunk, body, context, true);
}

static void es_pool_run_default_internal(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t workers, bool check_threshold) {
    size_t threshold;
    es_pool_t *pool;
    if (!body || count == 0) return;
    if (workers == 0) workers = es_pool_default_workers();
    if (workers > ES_POOL_MAX_WORKERS) workers = ES_POOL_MAX_WORKERS;
    threshold = check_threshold ? atomic_load_explicit(&g_serial_threshold, memory_order_relaxed) : 0;
    if (workers <= 1 || count < threshold) {
        size_t w = g_tls_pool ? g_tls_worker_index : 0;
        es_run_serial(count, chunk, body, context, w);
        return;
    }
    if (g_tls_pool != NULL) {
        es_pool_run_internal(g_tls_pool, count, chunk, body, context, check_threshold);
        return;
    }
    es_default_lock();
    if (g_default_pool != NULL && g_default_pool->worker_count != workers && g_default_in_use == 0) {
        es_pool_destroy(g_default_pool);
        g_default_pool = NULL;
    }
    if (g_default_pool == NULL) {
        g_default_pool = es_pool_create(workers);
        if (g_default_pool && !g_atexit_registered) {
            atexit(es_pool_shutdown_default);
            g_atexit_registered = true;
        }
    }
    pool = g_default_pool;
    if (pool) g_default_in_use++;
    es_default_unlock();
    if (!pool) {
        es_run_serial(count, chunk, body, context, 0);
        return;
    }
    es_pool_run_internal(pool, count, chunk, body, context, check_threshold);
    es_default_lock();
    g_default_in_use--;
    es_default_unlock();
}

void es_pool_run(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t workers) {
    es_pool_run_default_internal(count, chunk, body, context, workers, true);
}

void es_pool_run_force(size_t count, size_t chunk, es_pool_body_fn body, void *context, size_t workers) {
    es_pool_run_default_internal(count, chunk, body, context, workers, false);
}

void es_pool_shutdown_default(void) {
    es_pool_t *old = NULL;
    es_scratch_node_t *scratch = NULL;
    es_default_lock();
    if (g_default_in_use == 0) {
        old = g_default_pool;
        g_default_pool = NULL;
        scratch = g_scratch_head;
        g_scratch_head = NULL;
    }
    es_default_unlock();
    if (old) es_pool_destroy(old);
    while (scratch) {
        es_scratch_node_t *next = scratch->next;
        free(scratch);
        scratch = next;
    }
}

size_t es_pool_cacheline_size(void) {
    return ES_CACHELINE_ALIGN;
}

size_t es_pool_worker_stride(void) {
    return sizeof(es_pool_worker_t);
}

size_t es_pool_deque_stride(void) {
    return sizeof(es_deque_t);
}

size_t es_pool_align_chunk(size_t chunk, size_t elem_size) {
    size_t step;
    if (chunk == 0) return 0;
    if (elem_size == 0 || elem_size >= ES_CACHELINE_ALIGN) return chunk;
    step = ES_CACHELINE_ALIGN / elem_size;
    if (step <= 1) return chunk;
    return ((chunk + step - 1) / step) * step;
}

size_t es_pool_serial_threshold(void) {
    return atomic_load_explicit(&g_serial_threshold, memory_order_relaxed);
}

void es_pool_set_serial_threshold(size_t threshold) {
    atomic_store_explicit(&g_serial_threshold, threshold, memory_order_relaxed);
}

typedef struct {
    _Alignas(ES_CACHELINE_ALIGN) char *data;
    size_t len;
    size_t cap;
    bool oom;
} es_chunk_buf_t;

_Static_assert(_Alignof(es_chunk_buf_t) >= ES_CACHELINE_ALIGN, "chunk buf alignment");
_Static_assert(sizeof(es_chunk_buf_t) % ES_CACHELINE_ALIGN == 0, "chunk buf stride");

struct es_chunk_out {
    size_t num_chunks;
    es_chunk_buf_t *chunks;
};

es_chunk_out_t *es_chunk_out_create(size_t num_chunks) {
    es_chunk_out_t *out = (es_chunk_out_t *)malloc(sizeof(es_chunk_out_t));
    if (!out) return NULL;
    out->num_chunks = num_chunks;
    if (num_chunks == 0) {
        out->chunks = NULL;
        return out;
    }
    out->chunks = (es_chunk_buf_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, num_chunks * sizeof(es_chunk_buf_t));
    if (!out->chunks) {
        free(out);
        return NULL;
    }
    memset(out->chunks, 0, num_chunks * sizeof(es_chunk_buf_t));
    return out;
}

void es_chunk_out_destroy(es_chunk_out_t *out) {
    size_t i;
    if (!out) return;
    for (i = 0; i < out->num_chunks; ++i) free(out->chunks[i].data);
    es_aligned_free(out->chunks);
    free(out);
}

static bool es_chunk_buf_reserve(es_chunk_buf_t *buf, size_t need) {
    size_t next_cap;
    char *next_data;
    if (buf->oom) return false;
    if (need <= buf->cap) return true;
    next_cap = buf->cap ? buf->cap : 128;
    while (next_cap < need) {
        if (next_cap > (SIZE_MAX >> 1)) {
            next_cap = need;
            break;
        }
        next_cap <<= 1;
    }
    next_data = (char *)realloc(buf->data, next_cap);
    if (!next_data) {
        buf->oom = true;
        return false;
    }
    buf->data = next_data;
    buf->cap = next_cap;
    return true;
}

bool es_chunk_out_write(es_chunk_out_t *out, size_t chunk_index, const char *bytes, size_t len) {
    es_chunk_buf_t *buf;
    if (!out || chunk_index >= out->num_chunks) return false;
    if (len == 0) return true;
    if (!bytes) return false;
    buf = &out->chunks[chunk_index];
    if (buf->len > SIZE_MAX - len) {
        buf->oom = true;
        return false;
    }
    if (!es_chunk_buf_reserve(buf, buf->len + len)) return false;
    memcpy(buf->data + buf->len, bytes, len);
    buf->len += len;
    return true;
}

bool es_chunk_out_printf(es_chunk_out_t *out, size_t chunk_index, const char *fmt, ...) {
    va_list ap1;
    va_list ap2;
    int needed;
    es_chunk_buf_t *buf;
    if (!out || !fmt || chunk_index >= out->num_chunks) return false;
    buf = &out->chunks[chunk_index];
    va_start(ap1, fmt);
    va_copy(ap2, ap1);
    needed = vsnprintf(NULL, 0, fmt, ap1);
    va_end(ap1);
    if (needed < 0) {
        va_end(ap2);
        return false;
    }
    if (buf->len > SIZE_MAX - (size_t)needed - 1) {
        va_end(ap2);
        buf->oom = true;
        return false;
    }
    if (!es_chunk_buf_reserve(buf, buf->len + (size_t)needed + 1)) {
        va_end(ap2);
        return false;
    }
    vsnprintf(buf->data + buf->len, (size_t)needed + 1, fmt, ap2);
    va_end(ap2);
    buf->len += (size_t)needed;
    return true;
}

bool es_chunk_out_flush_file(const es_chunk_out_t *out, size_t max_chunks, FILE *stream) {
    size_t limit;
    size_t i;
    if (!out || !stream) return false;
    limit = max_chunks < out->num_chunks ? max_chunks : out->num_chunks;
    for (i = 0; i < limit; ++i) {
        if (out->chunks[i].oom) return false;
        if (out->chunks[i].len > 0) {
            if (fwrite(out->chunks[i].data, 1, out->chunks[i].len, stream) != out->chunks[i].len) return false;
        }
    }
    return true;
}

bool es_chunk_out_flatten(const es_chunk_out_t *out, size_t max_chunks, char **out_bytes, size_t *out_len) {
    size_t limit;
    size_t total = 0;
    size_t i;
    size_t pos = 0;
    char *flat;
    if (!out || !out_bytes || !out_len) return false;
    limit = max_chunks < out->num_chunks ? max_chunks : out->num_chunks;
    for (i = 0; i < limit; ++i) {
        if (out->chunks[i].oom) return false;
        if (total > SIZE_MAX - out->chunks[i].len) return false;
        total += out->chunks[i].len;
    }
    flat = (char *)malloc(total + 1);
    if (!flat) return false;
    for (i = 0; i < limit; ++i) {
        if (out->chunks[i].len > 0) {
            memcpy(flat + pos, out->chunks[i].data, out->chunks[i].len);
            pos += out->chunks[i].len;
        }
    }
    flat[total] = '\0';
    *out_bytes = flat;
    *out_len = total;
    return true;
}

struct es_fail_tracker {
    _Alignas(ES_CACHELINE_ALIGN) _Atomic uint64_t first_index;
    _Alignas(ES_CACHELINE_ALIGN) es_mutex_t mu;
    uint64_t best_index;
    int code;
    char message[ES_FAIL_MSG_CAP];
};

_Static_assert(_Alignof(es_fail_tracker_t) >= ES_CACHELINE_ALIGN, "fail tracker alignment");

es_fail_tracker_t *es_fail_create(void) {
    es_fail_tracker_t *ft = (es_fail_tracker_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, sizeof(es_fail_tracker_t));
    if (!ft) return NULL;
    atomic_init(&ft->first_index, UINT64_MAX);
    es_mutex_init(&ft->mu);
    ft->best_index = UINT64_MAX;
    ft->code = 0;
    ft->message[0] = '\0';
    return ft;
}

void es_fail_destroy(es_fail_tracker_t *ft) {
    if (!ft) return;
    es_mutex_destroy(&ft->mu);
    es_aligned_free(ft);
}

bool es_fail_should_skip(const es_fail_tracker_t *ft, size_t index) {
    uint64_t first;
    if (!ft) return false;
    first = atomic_load_explicit(&ft->first_index, memory_order_acquire);
    return (uint64_t)index > first;
}

bool es_fail_record(es_fail_tracker_t *ft, size_t index, int code, const char *message) {
    bool updated = false;
    uint64_t idx = (uint64_t)index;
    if (!ft || idx == UINT64_MAX) return false;
    if (idx >= atomic_load_explicit(&ft->first_index, memory_order_acquire)) return false;
    es_mutex_lock(&ft->mu);
    if (idx < ft->best_index) {
        ft->best_index = idx;
        ft->code = code;
        if (message) {
            size_t len = strlen(message);
            if (len >= ES_FAIL_MSG_CAP) len = ES_FAIL_MSG_CAP - 1;
            memcpy(ft->message, message, len);
            ft->message[len] = '\0';
        } else {
            ft->message[0] = '\0';
        }
        atomic_store_explicit(&ft->first_index, idx, memory_order_release);
        updated = true;
    }
    es_mutex_unlock(&ft->mu);
    return updated;
}

bool es_fail_get(const es_fail_tracker_t *ft, size_t *out_index, int *out_code, const char **out_message) {
    uint64_t first;
    if (!ft) return false;
    first = atomic_load_explicit(&ft->first_index, memory_order_acquire);
    if (first == UINT64_MAX) return false;
    if (out_index) *out_index = (size_t)first;
    if (out_code) *out_code = ft->code;
    if (out_message) *out_message = ft->message;
    return true;
}

static uint64_t es_splitmix64_mix(uint64_t z) {
    z = (z ^ (z >> 30)) * UINT64_C(0xBF58476D1CE4E5B9);
    z = (z ^ (z >> 27)) * UINT64_C(0x94D049BB133111EB);
    return z ^ (z >> 31);
}

uint64_t es_splitmix64_step(uint64_t *state) {
    uint64_t s = *state + ES_SPLITMIX_INCREMENT;
    *state = s;
    return es_splitmix64_mix(s);
}

uint64_t es_rng_child_seed(uint64_t base_seed, uint64_t logical_index) {
    uint64_t s = base_seed + ES_SPLITMIX_INCREMENT * (logical_index + 1);
    return es_splitmix64_mix(s);
}

es_rng_t es_rng_for_index(uint64_t base_seed, uint64_t logical_index) {
    es_rng_t rng;
    rng.state = es_rng_child_seed(base_seed, logical_index);
    return rng;
}

uint64_t es_rng_next_u64(es_rng_t *rng) {
    return es_splitmix64_step(&rng->state);
}

uint64_t es_rng_next_below(es_rng_t *rng, uint64_t span) {
    uint64_t rem;
    uint64_t limit;
    if (span <= 1) return 0;
    rem = (UINT64_C(0) - span) % span;
    limit = UINT64_C(0) - rem;
    for (;;) {
        uint64_t z = es_rng_next_u64(rng);
        if (rem == 0 || z < limit) return z % span;
    }
}

static double es_f64_identity(es_reduce_op_t op) {
    switch (op) {
        case ES_REDUCE_ADD: return 0.0;
        case ES_REDUCE_MUL: return 1.0;
        case ES_REDUCE_MIN: return (double)INFINITY;
        case ES_REDUCE_MAX: return -(double)INFINITY;
    }
    return 0.0;
}

static double es_f64_combine(double a, double b, es_reduce_op_t op) {
    switch (op) {
        case ES_REDUCE_ADD: return a + b;
        case ES_REDUCE_MUL: return a * b;
        case ES_REDUCE_MIN:
            if (isnan(a)) return a;
            if (isnan(b)) return b;
            return a < b ? a : b;
        case ES_REDUCE_MAX:
            if (isnan(a)) return a;
            if (isnan(b)) return b;
            return a > b ? a : b;
    }
    return a + b;
}

static double es_f64_pairwise_inplace(double *buf, size_t n, es_reduce_op_t op) {
    if (n == 0) return es_f64_identity(op);
    while (n > 1) {
        size_t out_n = 0;
        size_t i;
        for (i = 0; i + 1 < n; i += 2) {
            buf[out_n++] = es_f64_combine(buf[i], buf[i + 1], op);
        }
        if (n & 1) buf[out_n++] = buf[n - 1];
        n = out_n;
    }
    return buf[0];
}

double es_f64_reduce_slice(const double *values, size_t count, es_reduce_op_t op) {
    size_t num_tiles;
    double *tiles;
    double stack_tiles[64];
    double res;
    size_t t;
    if (count == 0 || !values) return es_f64_identity(op);
    num_tiles = (count + ES_F64_TILE_SIZE - 1) / ES_F64_TILE_SIZE;
    tiles = num_tiles <= 64 ? stack_tiles : (double *)malloc(num_tiles * sizeof(double));
    if (!tiles) return es_f64_identity(op);
    for (t = 0; t < num_tiles; ++t) {
        double tile_buf[ES_F64_TILE_SIZE];
        size_t base = t * ES_F64_TILE_SIZE;
        size_t n = count - base;
        if (n > ES_F64_TILE_SIZE) n = ES_F64_TILE_SIZE;
        memcpy(tile_buf, values + base, n * sizeof(double));
        tiles[t] = es_f64_pairwise_inplace(tile_buf, n, op);
    }
    res = es_f64_pairwise_inplace(tiles, num_tiles, op);
    if (tiles != stack_tiles) free(tiles);
    return res;
}

typedef struct {
    _Alignas(ES_CACHELINE_ALIGN) double value;
} es_f64_tile_slot_t;

_Static_assert(_Alignof(es_f64_tile_slot_t) >= ES_CACHELINE_ALIGN, "f64 tile slot alignment");
_Static_assert(sizeof(es_f64_tile_slot_t) % ES_CACHELINE_ALIGN == 0, "f64 tile slot stride");

typedef struct {
    size_t count;
    es_f64_eval_fn eval_fn;
    void *context;
    es_reduce_op_t op;
    es_f64_tile_slot_t *slots;
    double *dense_tiles;
} es_f64_reduce_ctx_t;

static void es_f64_tile_body(size_t tile_start, size_t tile_end, size_t worker_index, void *raw_ctx) {
    es_f64_reduce_ctx_t *ctx = (es_f64_reduce_ctx_t *)raw_ctx;
    size_t t;
    (void)worker_index;
    for (t = tile_start; t < tile_end; ++t) {
        double tile_buf[ES_F64_TILE_SIZE];
        size_t base = t * ES_F64_TILE_SIZE;
        size_t n = ctx->count - base;
        size_t i;
        double v;
        if (n > ES_F64_TILE_SIZE) n = ES_F64_TILE_SIZE;
        for (i = 0; i < n; ++i) tile_buf[i] = ctx->eval_fn(base + i, ctx->context);
        v = es_f64_pairwise_inplace(tile_buf, n, ctx->op);
        if (ctx->slots) ctx->slots[t].value = v;
        else ctx->dense_tiles[t] = v;
    }
}

bool es_pool_reduce_f64(es_pool_t *pool, size_t count, es_f64_eval_fn eval_fn, void *context, es_reduce_op_t op, size_t workers, double *out_result) {
    size_t num_tiles;
    size_t threshold;
    size_t eff_workers;
    double stack_tiles[64];
    double *tiles;
    es_f64_tile_slot_t *slots = NULL;
    es_f64_reduce_ctx_t ctx;
    size_t tile_chunk;
    size_t t;
    if (!out_result) return false;
    if (count == 0) {
        *out_result = es_f64_identity(op);
        return true;
    }
    if (!eval_fn) return false;
    num_tiles = (count + ES_F64_TILE_SIZE - 1) / ES_F64_TILE_SIZE;
    tiles = num_tiles <= 64 ? stack_tiles : (double *)es_aligned_alloc(ES_CACHELINE_ALIGN, num_tiles * sizeof(double));
    if (!tiles) return false;
    threshold = atomic_load_explicit(&g_serial_threshold, memory_order_relaxed);
    eff_workers = pool ? pool->worker_count : (workers == 0 ? es_pool_default_workers() : workers);
    if (num_tiles <= 1 || eff_workers <= 1 || count < threshold) {
        ctx.count = count;
        ctx.eval_fn = eval_fn;
        ctx.context = context;
        ctx.op = op;
        ctx.slots = NULL;
        ctx.dense_tiles = tiles;
        es_f64_tile_body(0, num_tiles, 0, &ctx);
    } else {
        tile_chunk = es_pool_align_chunk(1, sizeof(double));
        if (num_tiles < tile_chunk * eff_workers) {
            slots = (es_f64_tile_slot_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, num_tiles * sizeof(es_f64_tile_slot_t));
            if (!slots) {
                if (tiles != stack_tiles) es_aligned_free(tiles);
                return false;
            }
            tile_chunk = 1;
        }
        ctx.count = count;
        ctx.eval_fn = eval_fn;
        ctx.context = context;
        ctx.op = op;
        ctx.slots = slots;
        ctx.dense_tiles = tiles;
        if (pool) {
            es_pool_run_internal(pool, num_tiles, tile_chunk, es_f64_tile_body, &ctx, false);
        } else {
            es_pool_run_default_internal(num_tiles, tile_chunk, es_f64_tile_body, &ctx, workers, false);
        }
        if (slots) {
            for (t = 0; t < num_tiles; ++t) tiles[t] = slots[t].value;
            es_aligned_free(slots);
        }
    }
    *out_result = es_f64_pairwise_inplace(tiles, num_tiles, op);
    if (tiles != stack_tiles) es_aligned_free(tiles);
    return true;
}

typedef struct {
    uint64_t lo;
    int64_t hi;
} es_i128_t;

static es_i128_t es_i128_from_i64(int64_t v) {
    es_i128_t out;
    out.lo = (uint64_t)v;
    out.hi = v < 0 ? -1 : 0;
    return out;
}

static es_i128_t es_i128_add(es_i128_t a, es_i128_t b) {
    es_i128_t out;
    uint64_t lo = a.lo + b.lo;
    uint64_t carry = lo < a.lo ? 1 : 0;
    uint64_t hi_u = (uint64_t)a.hi + (uint64_t)b.hi + carry;
    out.lo = lo;
    out.hi = (int64_t)hi_u;
    return out;
}

static bool es_i128_to_i64(es_i128_t v, int64_t *out) {
    bool sign = (v.lo & (UINT64_C(1) << 63)) != 0;
    if (!sign && v.hi != 0) return false;
    if (sign && v.hi != -1) return false;
    *out = (int64_t)v.lo;
    return true;
}

static bool es_i64_mul_checked(int64_t a, int64_t b, int64_t *out) {
    uint64_t ua;
    uint64_t ub;
    bool neg;
    uint64_t limit;
    uint64_t prod;
    if (a == 0 || b == 0) {
        *out = 0;
        return true;
    }
    if ((a == INT64_MIN && b == -1) || (b == INT64_MIN && a == -1)) return false;
    ua = a < 0 ? (uint64_t)(-(a + 1)) + 1 : (uint64_t)a;
    ub = b < 0 ? (uint64_t)(-(b + 1)) + 1 : (uint64_t)b;
    neg = (a < 0) != (b < 0);
    limit = neg ? (UINT64_C(1) << 63) : (UINT64_C(1) << 63) - 1;
    if (ua > limit / ub) return false;
    prod = ua * ub;
    if (neg) {
        *out = prod == (UINT64_C(1) << 63) ? INT64_MIN : -(int64_t)prod;
    } else {
        *out = (int64_t)prod;
    }
    return true;
}

typedef struct {
    _Alignas(ES_CACHELINE_ALIGN) es_i128_t sum;
    int64_t val;
    bool has_value;
    bool has_zero;
    bool mul_overflow;
} es_i64_acc_t;

_Static_assert(_Alignof(es_i64_acc_t) >= ES_CACHELINE_ALIGN, "i64 acc alignment");
_Static_assert(sizeof(es_i64_acc_t) % ES_CACHELINE_ALIGN == 0, "i64 acc stride");

static void es_i64_acc_init(es_i64_acc_t *acc, es_reduce_op_t op) {
    acc->sum.lo = 0;
    acc->sum.hi = 0;
    acc->val = (op == ES_REDUCE_MUL) ? 1 : 0;
    acc->has_value = false;
    acc->has_zero = false;
    acc->mul_overflow = false;
}

static void es_i64_acc_feed(es_i64_acc_t *acc, int64_t v, es_reduce_op_t op) {
    switch (op) {
        case ES_REDUCE_ADD:
            acc->sum = es_i128_add(acc->sum, es_i128_from_i64(v));
            acc->has_value = true;
            break;
        case ES_REDUCE_MUL:
            acc->has_value = true;
            if (v == 0) {
                acc->has_zero = true;
                acc->val = 0;
                acc->mul_overflow = false;
            } else if (!acc->has_zero && !acc->mul_overflow) {
                int64_t next;
                if (!es_i64_mul_checked(acc->val, v, &next)) {
                    acc->mul_overflow = true;
                } else {
                    acc->val = next;
                }
            }
            break;
        case ES_REDUCE_MIN:
            if (!acc->has_value || v < acc->val) {
                acc->val = v;
                acc->has_value = true;
            }
            break;
        case ES_REDUCE_MAX:
            if (!acc->has_value || v > acc->val) {
                acc->val = v;
                acc->has_value = true;
            }
            break;
    }
}

static bool es_i64_acc_finalize(const es_i64_acc_t *accs, size_t n_accs, es_reduce_op_t op, int64_t *out_result, bool *out_overflow) {
    size_t i;
    *out_overflow = false;
    switch (op) {
        case ES_REDUCE_ADD: {
            es_i128_t total = {0, 0};
            for (i = 0; i < n_accs; ++i) total = es_i128_add(total, accs[i].sum);
            if (!es_i128_to_i64(total, out_result)) {
                *out_overflow = true;
                return false;
            }
            return true;
        }
        case ES_REDUCE_MUL: {
            int64_t prod = 1;
            bool any_overflow = false;
            for (i = 0; i < n_accs; ++i) {
                if (accs[i].has_zero) {
                    *out_result = 0;
                    return true;
                }
                if (accs[i].mul_overflow) any_overflow = true;
            }
            if (any_overflow) {
                *out_overflow = true;
                return false;
            }
            for (i = 0; i < n_accs; ++i) {
                if (!accs[i].has_value) continue;
                int64_t next;
                if (!es_i64_mul_checked(prod, accs[i].val, &next)) {
                    *out_overflow = true;
                    return false;
                }
                prod = next;
            }
            *out_result = prod;
            return true;
        }
        case ES_REDUCE_MIN: {
            bool have = false;
            int64_t best = INT64_MAX;
            for (i = 0; i < n_accs; ++i) {
                if (!accs[i].has_value) continue;
                if (!have || accs[i].val < best) {
                    best = accs[i].val;
                    have = true;
                }
            }
            *out_result = best;
            return true;
        }
        case ES_REDUCE_MAX: {
            bool have = false;
            int64_t best = INT64_MIN;
            for (i = 0; i < n_accs; ++i) {
                if (!accs[i].has_value) continue;
                if (!have || accs[i].val > best) {
                    best = accs[i].val;
                    have = true;
                }
            }
            *out_result = best;
            return true;
        }
    }
    return false;
}

bool es_i64_reduce_slice(const int64_t *values, size_t count, es_reduce_op_t op, int64_t *out_result, bool *out_overflow) {
    es_i64_acc_t acc;
    size_t i;
    if (!out_result || !out_overflow) return false;
    *out_overflow = false;
    if (count == 0) {
        if (op == ES_REDUCE_ADD) *out_result = 0;
        else if (op == ES_REDUCE_MUL) *out_result = 1;
        else if (op == ES_REDUCE_MIN) *out_result = INT64_MAX;
        else *out_result = INT64_MIN;
        return true;
    }
    if (!values) return false;
    es_i64_acc_init(&acc, op);
    for (i = 0; i < count; ++i) es_i64_acc_feed(&acc, values[i], op);
    return es_i64_acc_finalize(&acc, 1, op, out_result, out_overflow);
}

typedef struct {
    es_i64_eval_fn eval_fn;
    void *context;
    es_reduce_op_t op;
    es_i64_acc_t *accs;
    size_t n_accs;
} es_i64_reduce_ctx_t;

static void es_i64_reduce_body(size_t start, size_t end, size_t worker_index, void *raw_ctx) {
    es_i64_reduce_ctx_t *ctx = (es_i64_reduce_ctx_t *)raw_ctx;
    es_i64_acc_t *acc = &ctx->accs[worker_index < ctx->n_accs ? worker_index : 0];
    size_t i;
    for (i = start; i < end; ++i) {
        es_i64_acc_feed(acc, ctx->eval_fn(i, ctx->context), ctx->op);
    }
}

bool es_pool_reduce_i64(es_pool_t *pool, size_t count, es_i64_eval_fn eval_fn, void *context, es_reduce_op_t op, size_t workers, int64_t *out_result, bool *out_overflow) {
    size_t n_accs;
    es_i64_acc_t *accs;
    es_i64_reduce_ctx_t ctx;
    size_t i;
    bool ok;
    if (!out_result || !out_overflow) return false;
    *out_overflow = false;
    if (count == 0) {
        if (op == ES_REDUCE_ADD) *out_result = 0;
        else if (op == ES_REDUCE_MUL) *out_result = 1;
        else if (op == ES_REDUCE_MIN) *out_result = INT64_MAX;
        else *out_result = INT64_MIN;
        return true;
    }
    if (!eval_fn) return false;
    if (pool) {
        n_accs = pool->worker_count;
    } else {
        n_accs = ES_POOL_MAX_WORKERS;
    }
    if (n_accs < 1) n_accs = 1;
    accs = (es_i64_acc_t *)es_aligned_alloc(ES_CACHELINE_ALIGN, n_accs * sizeof(es_i64_acc_t));
    if (!accs) return false;
    for (i = 0; i < n_accs; ++i) es_i64_acc_init(&accs[i], op);
    ctx.eval_fn = eval_fn;
    ctx.context = context;
    ctx.op = op;
    ctx.accs = accs;
    ctx.n_accs = n_accs;
    if (pool) {
        es_pool_run_on(pool, count, 0, es_i64_reduce_body, &ctx);
    } else {
        es_pool_run(count, 0, es_i64_reduce_body, &ctx, workers);
    }
    ok = es_i64_acc_finalize(accs, n_accs, op, out_result, out_overflow);
    es_aligned_free(accs);
    return ok;
}

size_t es_pool_choose_workers(size_t count, size_t body_cost) {
    const char *env = getenv("ES_WORKERS");
    size_t max_w;
    size_t desired;
    if (env && env[0] != '\0') {
        char *end = NULL;
        long parsed = strtol(env, &end, 10);
        if (end && *end == '\0' && parsed >= 1) {
            size_t w = (size_t)parsed;
            if (w > ES_POOL_MAX_WORKERS) w = ES_POOL_MAX_WORKERS;
            if (w <= 1 || count < 2) return 1;
            return w;
        }
    }
    max_w = es_pool_default_workers();
    if (count < 2 || max_w <= 1) return 1;
    if (body_cost == 0) body_cost = 1;
    if (count > SIZE_MAX / body_cost) {
        desired = max_w;
    } else {
        size_t work = count * body_cost;
        if (work < ES_POOL_WORK_THRESHOLD) return 1;
        desired = work / ES_POOL_WORK_PER_WORKER;
    }
    if (desired < 2) return 1;
    if (desired > count) desired = count;
    if (desired > max_w) desired = max_w;
    return desired;
}

bool es_ptrs_unique(const void *const *ptrs, size_t count) {
    uintptr_t stack_tab[256];
    uintptr_t *tab = stack_tab;
    size_t cap = 256;
    size_t mask;
    size_t i;
    bool unique = true;
    if (count <= 1) return true;
    if (!ptrs) return false;
    while (cap < count * 2) {
        if (cap > (SIZE_MAX >> 1)) return false;
        cap <<= 1;
    }
    if (cap > 256) {
        tab = (uintptr_t *)calloc(cap, sizeof(uintptr_t));
        if (!tab) return false;
    } else {
        memset(stack_tab, 0, sizeof(stack_tab));
    }
    mask = cap - 1;
    for (i = 0; i < count; ++i) {
        uintptr_t key = (uintptr_t)ptrs[i];
        uintptr_t tag = key ? key : (uintptr_t)1;
        size_t h = (size_t)(((uint64_t)tag * UINT64_C(0x9E3779B97F4A7C15)) >> 16) & mask;
        for (;;) {
            uintptr_t cur = tab[h];
            if (cur == 0) {
                tab[h] = tag;
                break;
            }
            if (cur == tag) {
                unique = false;
                break;
            }
            h = (h + 1) & mask;
        }
        if (!unique) break;
    }
    if (tab != stack_tab) free(tab);
    return unique;
}

void *es_pool_scratch_acquire(size_t bytes) {
    es_scratch_node_t *node;
    if (bytes == 0) bytes = 1;
    if (bytes > SIZE_MAX - sizeof(es_scratch_node_t)) return NULL;
    node = (es_scratch_node_t *)malloc(sizeof(es_scratch_node_t) + bytes);
    if (!node) return NULL;
    es_default_lock();
    if (!g_atexit_registered) {
        atexit(es_pool_shutdown_default);
        g_atexit_registered = true;
    }
    node->prev = NULL;
    node->next = g_scratch_head;
    if (g_scratch_head) g_scratch_head->prev = node;
    g_scratch_head = node;
    es_default_unlock();
    return node->data;
}

void es_pool_scratch_release(void *ptr) {
    es_scratch_node_t *node;
    if (!ptr) return;
    node = (es_scratch_node_t *)((unsigned char *)ptr - offsetof(es_scratch_node_t, data));
    es_default_lock();
    if (node->prev) node->prev->next = node->next;
    else if (g_scratch_head == node) g_scratch_head = node->next;
    if (node->next) node->next->prev = node->prev;
    es_default_unlock();
    free(node);
}

__extension__ typedef __int128 es_w128_t;
__extension__ typedef unsigned __int128 es_uw128_t;

static es_uw128_t es_uw128_gcd(es_uw128_t a, es_uw128_t b) {
    while (b != 0) {
        if (!(a >> 64) && !(b >> 64)) {
            uint64_t x = (uint64_t)a;
            uint64_t y = (uint64_t)b;
            while (y != 0) {
                uint64_t r = x % y;
                x = y;
                y = r;
            }
            return (es_uw128_t)x;
        }
        es_uw128_t r = a % b;
        a = b;
        b = r;
    }
    return a;
}

static bool es_frac_from_wide(es_w128_t num, es_uw128_t den, es_frac_t *out) {
    es_uw128_t size;
    es_uw128_t g;
    if (den == 0) return false;
    if (num == 0) {
        out->num = 0;
        out->den = 1;
        return true;
    }
    size = num < 0 ? (es_uw128_t)(-num) : (es_uw128_t)num;
    g = es_uw128_gcd(size, den);
    size /= g;
    den /= g;
    if (den > (es_uw128_t)UINT32_MAX || size > (es_uw128_t)INT64_MAX) return false;
    out->num = num < 0 ? -(int64_t)size : (int64_t)size;
    out->den = (uint32_t)den;
    return true;
}

bool es_frac_add(es_frac_t a, es_frac_t b, es_frac_t *out) {
    if (a.den == 1 && b.den == 1) {
        int64_t s;
        if (!__builtin_add_overflow(a.num, b.num, &s) && s != INT64_MIN) {
            out->num = s;
            out->den = 1;
            return true;
        }
    }
    return es_frac_from_wide((es_w128_t)a.num * (es_w128_t)b.den + (es_w128_t)b.num * (es_w128_t)a.den,
                             (es_uw128_t)a.den * (es_uw128_t)b.den, out);
}

bool es_frac_sub(es_frac_t a, es_frac_t b, es_frac_t *out) {
    if (a.den == 1 && b.den == 1) {
        int64_t s;
        if (!__builtin_sub_overflow(a.num, b.num, &s) && s != INT64_MIN) {
            out->num = s;
            out->den = 1;
            return true;
        }
    }
    return es_frac_from_wide((es_w128_t)a.num * (es_w128_t)b.den - (es_w128_t)b.num * (es_w128_t)a.den,
                             (es_uw128_t)a.den * (es_uw128_t)b.den, out);
}

bool es_frac_mul(es_frac_t a, es_frac_t b, es_frac_t *out) {
    if (a.den == 1 && b.den == 1) {
        int64_t p;
        if (!__builtin_mul_overflow(a.num, b.num, &p) && p != INT64_MIN) {
            out->num = p;
            out->den = 1;
            return true;
        }
    }
    return es_frac_from_wide((es_w128_t)a.num * (es_w128_t)b.num,
                             (es_uw128_t)a.den * (es_uw128_t)b.den, out);
}

bool es_frac_div(es_frac_t a, es_frac_t b, es_frac_t *out) {
    es_w128_t num;
    es_w128_t den;
    if (b.num == 0) return false;
    num = (es_w128_t)a.num * (es_w128_t)b.den;
    den = (es_w128_t)b.num * (es_w128_t)a.den;
    if (den < 0) {
        num = -num;
        den = -den;
    }
    return es_frac_from_wide(num, (es_uw128_t)den, out);
}

bool es_frac_neg(es_frac_t a, es_frac_t *out) {
    if (a.num == INT64_MIN) return false;
    out->num = -a.num;
    out->den = a.den;
    return true;
}

bool es_frac_abs(es_frac_t a, es_frac_t *out) {
    if (a.num == INT64_MIN) return false;
    out->num = a.num < 0 ? -a.num : a.num;
    out->den = a.den;
    return true;
}

int es_frac_cmp(es_frac_t a, es_frac_t b) {
    es_w128_t left;
    es_w128_t right;
    if (a.den == 1 && b.den == 1) return a.num < b.num ? -1 : (a.num > b.num ? 1 : 0);
    left = (es_w128_t)a.num * (es_w128_t)b.den;
    right = (es_w128_t)b.num * (es_w128_t)a.den;
    return left < right ? -1 : (left > right ? 1 : 0);
}

bool es_frac_round(es_frac_t a, char how, es_frac_t *out) {
    if (a.den == 1) {
        *out = a;
        return true;
    }
    if (how == 'd') {
        int64_t q = a.num / (int64_t)a.den;
        int64_t r = a.num % (int64_t)a.den;
        if (r < 0) {
            if (q == INT64_MIN) return false;
            q -= 1;
        }
        out->num = q;
        out->den = 1;
        return true;
    }
    if (how == 'u') {
        int64_t q = a.num / (int64_t)a.den;
        int64_t r = a.num % (int64_t)a.den;
        if (r > 0) {
            if (q == INT64_MAX) return false;
            q += 1;
        }
        out->num = q;
        out->den = 1;
        return true;
    }
    if (how == 'n') {
        es_uw128_t mag = a.num < 0 ? (es_uw128_t)(-(es_w128_t)a.num) : (es_uw128_t)a.num;
        es_uw128_t q = (mag * 2 + (es_uw128_t)a.den) / ((es_uw128_t)a.den * 2);
        if (q > (es_uw128_t)INT64_MAX) return false;
        out->num = a.num < 0 ? -(int64_t)q : (int64_t)q;
        out->den = 1;
        return true;
    }
    return false;
}

bool es_frac_rem(es_frac_t a, es_frac_t b, es_frac_t *out) {
    es_frac_t q;
    es_frac_t fl;
    es_frac_t prod;
    if (b.num == 0) return false;
    if (!es_frac_div(a, b, &q)) return false;
    if (!es_frac_round(q, 'd', &fl)) return false;
    if (!es_frac_mul(b, fl, &prod)) return false;
    return es_frac_sub(a, prod, out);
}

bool es_frac_is_whole(es_frac_t a) {
    return a.den == 1;
}

bool es_frac_repeat_count(es_frac_t a, int64_t *out_count) {
    if (a.den != 1 || a.num < 0) return false;
    *out_count = a.num;
    return true;
}
