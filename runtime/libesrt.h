#ifndef LIBESRT_H
#define LIBESRT_H

#include <stdbool.h>
#include <stdint.h>

#if defined(_WIN32)
#define ESRT_API __declspec(dllexport)
#else
#define ESRT_API
#endif

typedef struct es_world es_world_t;

ESRT_API es_world_t *es_world_create(void);
ESRT_API void es_world_destroy(es_world_t *world);
ESRT_API bool es_world_define_table(es_world_t *world, int64_t table_id, int64_t column_count);
ESRT_API bool es_world_create_thing(es_world_t *world, int64_t table_id, int64_t *out_handle);
ESRT_API bool es_world_remove_thing(es_world_t *world, int64_t handle);
ESRT_API bool es_world_has_thing(es_world_t *world, int64_t handle, bool *out_exists);
ESRT_API bool es_world_get_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t *out_value);
ESRT_API bool es_world_set_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t value);
ESRT_API bool es_world_define_adjective(es_world_t *world, int64_t table_id, int64_t adjective_id);
ESRT_API bool es_world_has_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool *out_value);
ESRT_API bool es_world_set_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool value);
ESRT_API bool es_world_begin(es_world_t *world, int64_t *out_transaction);
ESRT_API bool es_world_commit(es_world_t *world, int64_t transaction);
ESRT_API bool es_world_rollback(es_world_t *world, int64_t transaction);
ESRT_API bool es_world_fork(const es_world_t *source, es_world_t **out_world);
ESRT_API bool es_world_restore(es_world_t *world, const es_world_t *snapshot);

#endif
