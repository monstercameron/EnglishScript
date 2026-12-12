#ifndef ES_PARALLEL_H
#define ES_PARALLEL_H

#include <stdbool.h>
#include <stdint.h>

#if defined(_WIN32)
#define ES_PARALLEL_API __declspec(dllexport)
#else
#define ES_PARALLEL_API
#endif

typedef int (*es_parallel_task_fn)(int64_t logical_index, uint64_t child_seed, void *context);

ES_PARALLEL_API bool es_parallel_for(int64_t begin, int64_t end, int64_t worker_count, int64_t grain, uint64_t seed, es_parallel_task_fn task, void *context, int64_t *out_failed_index);
ES_PARALLEL_API uint64_t es_parallel_child_seed(uint64_t seed, int64_t logical_index);
ES_PARALLEL_API int64_t es_parallel_worker_alignment(void);
ES_PARALLEL_API int64_t es_parallel_worker_stride(void);

#endif
