#ifndef ES_VALUES_H
#define ES_VALUES_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct { unsigned char opaque[24]; } es_text_t;
typedef struct { unsigned char opaque[24]; } es_value_t;
typedef struct { void *opaque[2]; } es_scratch_t;
typedef struct es_collection_builder es_list_builder_t;
typedef struct es_collection_builder es_set_builder_t;
typedef struct es_collection_builder es_map_builder_t;

typedef enum {
    ES_VALUE_EMPTY = 0,
    ES_VALUE_BOOL = 1,
    ES_VALUE_I64 = 2,
    ES_VALUE_F64 = 3,
    ES_VALUE_TEXT = 4,
    ES_VALUE_LIST = 5,
    ES_VALUE_MAP = 6,
    ES_VALUE_SET = 7
} es_value_kind_t;

int es_text_init_utf8(es_text_t *out, const char *bytes, size_t length);
int es_text_init_interned_utf8(es_text_t *out, const char *bytes, size_t length);
int es_text_copy(es_text_t *out, const es_text_t *source);
void es_text_release(es_text_t *text);
const char *es_text_bytes(const es_text_t *text);
size_t es_text_length(const es_text_t *text);
int es_text_equal(const es_text_t *left, const es_text_t *right);

void es_value_init_empty(es_value_t *out);
void es_value_init_bool(es_value_t *out, int value);
void es_value_init_i64(es_value_t *out, int64_t value);
void es_value_init_f64(es_value_t *out, double value);
int es_value_init_text(es_value_t *out, const es_text_t *value);
int es_value_kind(const es_value_t *value, es_value_kind_t *out);
int es_value_as_bool(const es_value_t *value, int *out);
int es_value_as_i64(const es_value_t *value, int64_t *out);
int es_value_as_f64(const es_value_t *value, double *out);
int es_value_as_text(const es_value_t *value, es_text_t *out);
int es_value_copy(es_value_t *out, const es_value_t *source);
void es_value_release(es_value_t *value);
int es_value_equal(const es_value_t *left, const es_value_t *right);

es_list_builder_t *es_list_builder_create(void);
int es_list_builder_append(es_list_builder_t *builder, const es_value_t *value);
int es_list_builder_finish(es_list_builder_t *builder, es_value_t *out);
void es_list_builder_destroy(es_list_builder_t *builder);
size_t es_list_length(const es_value_t *list);
int es_list_get(const es_value_t *list, size_t index, es_value_t *out);

es_set_builder_t *es_set_builder_create(void);
int es_set_builder_add(es_set_builder_t *builder, const es_value_t *value);
int es_set_builder_finish(es_set_builder_t *builder, es_value_t *out);
void es_set_builder_destroy(es_set_builder_t *builder);
size_t es_set_length(const es_value_t *set);
int es_set_contains(const es_value_t *set, const es_value_t *value);
int es_set_get(const es_value_t *set, size_t index, es_value_t *out);

es_map_builder_t *es_map_builder_create(void);
int es_map_builder_put(es_map_builder_t *builder, const es_value_t *key, const es_value_t *value);
int es_map_builder_finish(es_map_builder_t *builder, es_value_t *out);
void es_map_builder_destroy(es_map_builder_t *builder);
size_t es_map_length(const es_value_t *map);
int es_map_get(const es_value_t *map, const es_value_t *key, es_value_t *out);

int es_scratch_init(es_scratch_t *scratch, size_t initial_capacity);
void *es_scratch_alloc(es_scratch_t *scratch, size_t size, size_t alignment);
uint64_t es_scratch_mark(es_scratch_t *scratch);
int es_scratch_rewind(es_scratch_t *scratch, uint64_t mark);
void es_scratch_destroy(es_scratch_t *scratch);

#ifdef __cplusplus
}
#endif

#endif
