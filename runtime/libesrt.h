#ifndef LIBESRT_H
#define LIBESRT_H

#include "es_rat.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#if defined(_WIN32)
#define ESRT_API __declspec(dllexport)
#else
#define ESRT_API
#endif

typedef struct es_world es_world_t;

typedef struct {
    bool is_rat;
    int64_t i64;
    es_rat_t *rat;
} es_exact_t;

enum {
    ES_CMP_EQ = 0,
    ES_CMP_NE = 1,
    ES_CMP_LT = 2,
    ES_CMP_LE = 3,
    ES_CMP_GT = 4,
    ES_CMP_GE = 5
};

typedef struct {
    int64_t column;
    int op;
    int64_t rhs_i64;
    const es_rat_t *rhs_rat;
    int64_t scale;
} es_col_pred_t;

ESRT_API es_world_t *es_world_create(void);
ESRT_API void es_world_destroy(es_world_t *world);
ESRT_API bool es_world_define_table(es_world_t *world, int64_t table_id, int64_t column_count);
ESRT_API bool es_world_create_thing(es_world_t *world, int64_t table_id, int64_t *out_handle);
ESRT_API bool es_world_remove_thing(es_world_t *world, int64_t handle);
ESRT_API bool es_world_has_thing(es_world_t *world, int64_t handle, bool *out_exists);
ESRT_API bool es_world_get_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t *out_value);
ESRT_API bool es_world_set_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t value);
ESRT_API bool es_world_get_exact(es_world_t *world, int64_t handle, int64_t column_id, es_exact_t *out_value);
ESRT_API bool es_world_set_exact(es_world_t *world, int64_t handle, int64_t column_id, es_exact_t value);
ESRT_API bool es_world_define_adjective(es_world_t *world, int64_t table_id, int64_t adjective_id);
ESRT_API bool es_world_has_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool *out_value);
ESRT_API bool es_world_set_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool value);
ESRT_API bool es_world_begin(es_world_t *world, int64_t *out_transaction);
ESRT_API bool es_world_commit(es_world_t *world, int64_t transaction);
ESRT_API bool es_world_rollback(es_world_t *world, int64_t transaction);
ESRT_API bool es_world_fork(const es_world_t *source, es_world_t **out_world);
ESRT_API bool es_world_restore(es_world_t *world, const es_world_t *snapshot);

ESRT_API bool es_world_filter_handles(
    es_world_t *world,
    const int64_t *table_ids,
    size_t table_count,
    const int64_t *pos_adjs,
    size_t pos_count,
    const int64_t *neg_adjs,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    int64_t **out_handles,
    size_t *out_count);

ESRT_API bool es_world_count_matching(
    es_world_t *world,
    const int64_t *table_ids,
    size_t table_count,
    const int64_t *pos_adjs,
    size_t pos_count,
    const int64_t *neg_adjs,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    int64_t *out_count);

ESRT_API bool es_world_sum_column(
    es_world_t *world,
    const int64_t *table_ids,
    size_t table_count,
    int64_t column_id,
    int64_t scale,
    const int64_t *pos_adjs,
    size_t pos_count,
    const int64_t *neg_adjs,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    es_exact_t *out_sum);

ESRT_API int es_world_add_column_checked(
    es_world_t *world,
    const int64_t *table_ids,
    size_t table_count,
    int64_t column_id,
    int64_t scale,
    es_exact_t delta,
    const int64_t *pos_adjs,
    size_t pos_count,
    const int64_t *neg_adjs,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    bool has_min,
    int64_t min_val,
    bool min_strict,
    bool has_max,
    int64_t max_val,
    bool max_strict,
    int64_t *out_failed_handle);

#endif
