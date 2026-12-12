#include "es_values.h"

#include <stdatomic.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include <stdalign.h>

enum {
    ES_TEXT_INLINE = 0x80,
    ES_TEXT_INTERNED = 1,
    ES_TEXT_HEAP = 2,
    ES_KIND_BASE = 0x10,
    ES_COLLECTION_BASE = 0x20,
    ES_COLLECTION_LIST = 1,
    ES_COLLECTION_MAP = 2,
    ES_COLLECTION_SET = 3
};

typedef struct {
    atomic_size_t references;
    size_t length;
    char bytes[];
} es_text_storage_t;

typedef struct {
    es_text_storage_t **items;
    size_t count;
    size_t capacity;
    atomic_flag lock;
} es_intern_pool_t;

typedef struct {
    es_value_t key;
    es_value_t value;
} es_map_item_t;

typedef struct {
    atomic_size_t references;
    size_t count;
    unsigned char kind;
    unsigned char is_map;
    es_value_t items[];
} es_collection_t;

typedef struct es_collection_builder es_collection_builder_t;

struct es_collection_builder {
    es_value_t *items;
    size_t count;
    size_t capacity;
    unsigned char kind;
    unsigned char is_map;
    int finished;
};

typedef struct {
    unsigned char *memory;
    size_t capacity;
    size_t used;
} es_scratch_block_t;

typedef struct {
    es_scratch_block_t *blocks;
    size_t count;
    size_t capacity;
} es_scratch_state_t;

static es_intern_pool_t es_intern_pool = { NULL, 0, 0, ATOMIC_FLAG_INIT };

static unsigned char es_text_tag(const es_text_t *text) {
    return text->opaque[23];
}

static void es_store_pointer(unsigned char *destination, const void *pointer) {
    uintptr_t value = (uintptr_t)pointer;
    memcpy(destination, &value, sizeof(value));
}

static void *es_load_pointer(const unsigned char *source) {
    uintptr_t value = 0;
    memcpy(&value, source, sizeof(value));
    return (void *)value;
}

static es_text_storage_t *es_text_storage(const es_text_t *text) {
    return (es_text_storage_t *)es_load_pointer(text->opaque);
}

static int es_reference_retain(atomic_size_t *references) {
    size_t current = atomic_load_explicit(references, memory_order_relaxed);
    for (;;) {
        if (current == 0 || current == SIZE_MAX) return 0;
        if (atomic_compare_exchange_weak_explicit(references, &current, current + 1, memory_order_relaxed, memory_order_relaxed)) return 1;
    }
}

static int es_utf8_valid(const unsigned char *bytes, size_t length) {
    size_t i = 0;
    while (i < length) {
        unsigned char c = bytes[i++];
        if (c <= 0x7f) continue;
        if (c >= 0xc2 && c <= 0xdf) {
            if (i >= length || (bytes[i++] & 0xc0) != 0x80) return 0;
            continue;
        }
        if (c >= 0xe0 && c <= 0xef) {
            if (i + 1 >= length) return 0;
            unsigned char c1 = bytes[i++];
            unsigned char c2 = bytes[i++];
            if ((c1 & 0xc0) != 0x80 || (c2 & 0xc0) != 0x80) return 0;
            if (c == 0xe0 && c1 < 0xa0) return 0;
            if (c == 0xed && c1 >= 0xa0) return 0;
            continue;
        }
        if (c >= 0xf0 && c <= 0xf4) {
            if (i + 2 >= length) return 0;
            unsigned char c1 = bytes[i++];
            unsigned char c2 = bytes[i++];
            unsigned char c3 = bytes[i++];
            if ((c1 & 0xc0) != 0x80 || (c2 & 0xc0) != 0x80 || (c3 & 0xc0) != 0x80) return 0;
            if (c == 0xf0 && c1 < 0x90) return 0;
            if (c == 0xf4 && c1 > 0x8f) return 0;
            continue;
        }
        return 0;
    }
    return 1;
}

static es_text_storage_t *es_text_storage_create(const char *bytes, size_t length) {
    if (length > SIZE_MAX - sizeof(es_text_storage_t) - 1) return NULL;
    es_text_storage_t *storage = (es_text_storage_t *)malloc(sizeof(*storage) + length + 1);
    if (storage == NULL) return NULL;
    atomic_init(&storage->references, 1);
    storage->length = length;
    if (length != 0) memcpy(storage->bytes, bytes, length);
    storage->bytes[length] = '\0';
    return storage;
}

static int es_text_init(es_text_t *out, const char *bytes, size_t length, int interned) {
    if (out == NULL || (bytes == NULL && length != 0)) return 0;
    if (!es_utf8_valid((const unsigned char *)(bytes == NULL ? "" : bytes), length)) return 0;
    memset(out, 0, sizeof(*out));
    if (interned) {
        while (atomic_flag_test_and_set_explicit(&es_intern_pool.lock, memory_order_acquire)) {}
        for (size_t i = 0; i < es_intern_pool.count; ++i) {
            es_text_storage_t *candidate = es_intern_pool.items[i];
            if (candidate->length == length && (length == 0 || memcmp(candidate->bytes, bytes, length) == 0)) {
                es_store_pointer(out->opaque, candidate);
                out->opaque[8] = (unsigned char)(length & 0xff);
                out->opaque[9] = (unsigned char)((length >> 8) & 0xff);
                out->opaque[10] = (unsigned char)((length >> 16) & 0xff);
                out->opaque[11] = (unsigned char)((length >> 24) & 0xff);
                out->opaque[12] = (unsigned char)((length >> 32) & 0xff);
                out->opaque[13] = (unsigned char)((length >> 40) & 0xff);
                out->opaque[14] = (unsigned char)((length >> 48) & 0xff);
                out->opaque[15] = (unsigned char)((length >> 56) & 0xff);
                out->opaque[23] = ES_TEXT_INTERNED;
                atomic_flag_clear_explicit(&es_intern_pool.lock, memory_order_release);
                return 1;
            }
        }
        es_text_storage_t *storage = es_text_storage_create(bytes == NULL ? "" : bytes, length);
        if (storage == NULL) {
            atomic_flag_clear_explicit(&es_intern_pool.lock, memory_order_release);
            return 0;
        }
        if (es_intern_pool.count == es_intern_pool.capacity) {
            size_t capacity = es_intern_pool.capacity == 0 ? 16 : es_intern_pool.capacity * 2;
            if (capacity < es_intern_pool.capacity || capacity > SIZE_MAX / sizeof(*es_intern_pool.items)) {
                free(storage);
                atomic_flag_clear_explicit(&es_intern_pool.lock, memory_order_release);
                return 0;
            }
            es_text_storage_t **items = (es_text_storage_t **)realloc(es_intern_pool.items, capacity * sizeof(*items));
            if (items == NULL) {
                free(storage);
                atomic_flag_clear_explicit(&es_intern_pool.lock, memory_order_release);
                return 0;
            }
            es_intern_pool.items = items;
            es_intern_pool.capacity = capacity;
        }
        es_intern_pool.items[es_intern_pool.count++] = storage;
        es_store_pointer(out->opaque, storage);
        out->opaque[8] = (unsigned char)(length & 0xff);
        out->opaque[9] = (unsigned char)((length >> 8) & 0xff);
        out->opaque[10] = (unsigned char)((length >> 16) & 0xff);
        out->opaque[11] = (unsigned char)((length >> 24) & 0xff);
        out->opaque[12] = (unsigned char)((length >> 32) & 0xff);
        out->opaque[13] = (unsigned char)((length >> 40) & 0xff);
        out->opaque[14] = (unsigned char)((length >> 48) & 0xff);
        out->opaque[15] = (unsigned char)((length >> 56) & 0xff);
        out->opaque[23] = ES_TEXT_INTERNED;
        atomic_flag_clear_explicit(&es_intern_pool.lock, memory_order_release);
        return 1;
    }
    if (length <= 23) {
        if (length != 0) memcpy(out->opaque, bytes, length);
        out->opaque[23] = (unsigned char)(ES_TEXT_INLINE | length);
        return 1;
    }
    es_text_storage_t *storage = es_text_storage_create(bytes, length);
    if (storage == NULL) return 0;
    es_store_pointer(out->opaque, storage);
    memcpy(out->opaque + 8, &length, sizeof(length));
    out->opaque[23] = ES_TEXT_HEAP;
    return 1;
}

int es_text_init_utf8(es_text_t *out, const char *bytes, size_t length) {
    return es_text_init(out, bytes, length, 0);
}

int es_text_init_interned_utf8(es_text_t *out, const char *bytes, size_t length) {
    return es_text_init(out, bytes, length, 1);
}

int es_text_copy(es_text_t *out, const es_text_t *source) {
    if (out == NULL || source == NULL) return 0;
    if (out == source) return 1;
    if (es_text_tag(source) == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage(source);
        if (storage == NULL || !es_reference_retain(&storage->references)) return 0;
    }
    memcpy(out, source, sizeof(*out));
    return 1;
}

void es_text_release(es_text_t *text) {
    if (text == NULL) return;
    if (es_text_tag(text) == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage(text);
        if (storage != NULL && atomic_fetch_sub_explicit(&storage->references, 1, memory_order_acq_rel) == 1) free(storage);
    }
    memset(text, 0, sizeof(*text));
}

const char *es_text_bytes(const es_text_t *text) {
    if (text == NULL) return NULL;
    unsigned char tag = es_text_tag(text);
    if ((tag & ES_TEXT_INLINE) != 0) return tag <= (ES_TEXT_INLINE | 23) ? (const char *)text->opaque : NULL;
    es_text_storage_t *storage = es_text_storage(text);
    return storage == NULL ? NULL : storage->bytes;
}

size_t es_text_length(const es_text_t *text) {
    if (text == NULL) return 0;
    unsigned char tag = es_text_tag(text);
    if ((tag & ES_TEXT_INLINE) != 0) return tag <= (ES_TEXT_INLINE | 23) ? tag & 0x7f : 0;
    if (tag == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage(text);
        return storage == NULL ? 0 : storage->length;
    }
    size_t length = 0;
    for (size_t i = 0; i < sizeof(length); ++i) length |= ((size_t)text->opaque[8 + i]) << (8 * i);
    return length;
}

int es_text_equal(const es_text_t *left, const es_text_t *right) {
    if (left == NULL || right == NULL) return 0;
    size_t left_length = es_text_length(left);
    size_t right_length = es_text_length(right);
    if (left_length != right_length) return 0;
    const char *left_bytes = es_text_bytes(left);
    const char *right_bytes = es_text_bytes(right);
    return left_bytes != NULL && right_bytes != NULL && (left_length == 0 || memcmp(left_bytes, right_bytes, left_length) == 0);
}

static unsigned char es_value_tag(const es_value_t *value) {
    return value->opaque[23];
}

static void es_value_set_tag(es_value_t *value, unsigned char tag) {
    value->opaque[23] = tag;
}

void es_value_init_empty(es_value_t *out) {
    if (out != NULL) memset(out, 0, sizeof(*out));
}

void es_value_init_bool(es_value_t *out, int value) {
    if (out == NULL) return;
    memset(out, 0, sizeof(*out));
    out->opaque[0] = (unsigned char)(value != 0);
    es_value_set_tag(out, ES_KIND_BASE + ES_VALUE_BOOL);
}

void es_value_init_i64(es_value_t *out, int64_t value) {
    if (out == NULL) return;
    memset(out, 0, sizeof(*out));
    memcpy(out->opaque, &value, sizeof(value));
    es_value_set_tag(out, ES_KIND_BASE + ES_VALUE_I64);
}

void es_value_init_f64(es_value_t *out, double value) {
    if (out == NULL) return;
    memset(out, 0, sizeof(*out));
    memcpy(out->opaque, &value, sizeof(value));
    es_value_set_tag(out, ES_KIND_BASE + ES_VALUE_F64);
}

int es_value_init_text(es_value_t *out, const es_text_t *value) {
    if (out == NULL || value == NULL) return 0;
    if (es_text_tag(value) == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage(value);
        if (storage == NULL || !es_reference_retain(&storage->references)) return 0;
    }
    memcpy(out, value, sizeof(*out));
    return 1;
}

int es_value_kind(const es_value_t *value, es_value_kind_t *out) {
    if (value == NULL || out == NULL) return 0;
    unsigned char tag = es_value_tag(value);
    if ((tag & ES_TEXT_INLINE) != 0) {
        if (tag > (ES_TEXT_INLINE | 23)) return 0;
        *out = ES_VALUE_TEXT;
        return 1;
    }
    if (tag == ES_TEXT_INTERNED || tag == ES_TEXT_HEAP) {
        *out = ES_VALUE_TEXT;
        return 1;
    }
    if (tag == 0) {
        *out = ES_VALUE_EMPTY;
        return 1;
    }
    if (tag >= ES_KIND_BASE + ES_VALUE_BOOL && tag <= ES_KIND_BASE + ES_VALUE_F64) {
        *out = (es_value_kind_t)(tag - ES_KIND_BASE);
        return 1;
    }
    if (tag >= ES_COLLECTION_BASE + ES_COLLECTION_LIST && tag <= ES_COLLECTION_BASE + ES_COLLECTION_SET) {
        *out = tag == ES_COLLECTION_BASE + ES_COLLECTION_LIST ? ES_VALUE_LIST : tag == ES_COLLECTION_BASE + ES_COLLECTION_MAP ? ES_VALUE_MAP : ES_VALUE_SET;
        return 1;
    }
    return 0;
}

int es_value_as_bool(const es_value_t *value, int *out) {
    if (value == NULL || out == NULL || es_value_tag(value) != ES_KIND_BASE + ES_VALUE_BOOL || value->opaque[0] > 1) return 0;
    *out = value->opaque[0] != 0;
    return 1;
}

int es_value_as_i64(const es_value_t *value, int64_t *out) {
    if (value == NULL || out == NULL || es_value_tag(value) != ES_KIND_BASE + ES_VALUE_I64) return 0;
    memcpy(out, value->opaque, sizeof(*out));
    return 1;
}

int es_value_as_f64(const es_value_t *value, double *out) {
    if (value == NULL || out == NULL || es_value_tag(value) != ES_KIND_BASE + ES_VALUE_F64) return 0;
    memcpy(out, value->opaque, sizeof(*out));
    return 1;
}

int es_value_as_text(const es_value_t *value, es_text_t *out) {
    if (value == NULL || out == NULL) return 0;
    es_value_kind_t kind;
    if (!es_value_kind(value, &kind) || kind != ES_VALUE_TEXT) return 0;
    return es_text_copy(out, (const es_text_t *)value);
}

static es_collection_t *es_collection(const es_value_t *value) {
    return (es_collection_t *)es_load_pointer(value->opaque);
}

int es_value_copy(es_value_t *out, const es_value_t *source) {
    if (out == NULL || source == NULL) return 0;
    if (out == source) return 1;
    es_value_kind_t kind;
    if (!es_value_kind(source, &kind)) return 0;
    unsigned char tag = es_value_tag(source);
    if (tag == 0 || (tag & ES_TEXT_INLINE) != 0 || tag == ES_TEXT_INTERNED) {
        memcpy(out, source, sizeof(*out));
        return 1;
    }
    if (tag == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage((const es_text_t *)source);
        if (storage == NULL || !es_reference_retain(&storage->references)) return 0;
        memcpy(out, source, sizeof(*out));
        return 1;
    }
    if (tag >= ES_COLLECTION_BASE + ES_COLLECTION_LIST && tag <= ES_COLLECTION_BASE + ES_COLLECTION_SET) {
        es_collection_t *collection = es_collection(source);
        if (collection == NULL || !es_reference_retain(&collection->references)) return 0;
        memcpy(out, source, sizeof(*out));
        return 1;
    }
    if (tag == ES_KIND_BASE + ES_VALUE_BOOL || tag == ES_KIND_BASE + ES_VALUE_I64 || tag == ES_KIND_BASE + ES_VALUE_F64) {
        memcpy(out, source, sizeof(*out));
        return 1;
    }
    return 0;
}

void es_value_release(es_value_t *value) {
    if (value == NULL) return;
    unsigned char tag = es_value_tag(value);
    if (tag == 0 || (tag & ES_TEXT_INLINE) != 0) {
        memset(value, 0, sizeof(*value));
        return;
    }
    if (tag == ES_TEXT_INTERNED) {
        memset(value, 0, sizeof(*value));
        return;
    }
    if (tag == ES_TEXT_HEAP) {
        es_text_storage_t *storage = es_text_storage((const es_text_t *)value);
        if (storage != NULL && atomic_fetch_sub_explicit(&storage->references, 1, memory_order_acq_rel) == 1) free(storage);
        memset(value, 0, sizeof(*value));
        return;
    }
    if (tag >= ES_COLLECTION_BASE + ES_COLLECTION_LIST && tag <= ES_COLLECTION_BASE + ES_COLLECTION_SET) {
        es_collection_t *collection = es_collection(value);
        if (collection != NULL && atomic_fetch_sub_explicit(&collection->references, 1, memory_order_acq_rel) == 1) {
            size_t items = collection->is_map ? collection->count * 2 : collection->count;
            for (size_t i = 0; i < items; ++i) es_value_release(&collection->items[i]);
            free(collection);
        }
    } else if (tag == ES_KIND_BASE + ES_VALUE_BOOL || tag == ES_KIND_BASE + ES_VALUE_I64 || tag == ES_KIND_BASE + ES_VALUE_F64) {
    }
    memset(value, 0, sizeof(*value));
}

static const es_value_t *es_map_key(const es_collection_t *collection, size_t index) {
    return &collection->items[index * 2];
}

static const es_value_t *es_map_value(const es_collection_t *collection, size_t index) {
    return &collection->items[index * 2 + 1];
}

static int es_value_equal_inner(const es_value_t *left, const es_value_t *right) {
    if (left == NULL || right == NULL) return 0;
    es_value_kind_t left_kind;
    es_value_kind_t right_kind;
    if (!es_value_kind(left, &left_kind) || !es_value_kind(right, &right_kind) || left_kind != right_kind) return 0;
    if (left_kind == ES_VALUE_EMPTY) return 1;
    if (left_kind == ES_VALUE_BOOL) return left->opaque[0] == right->opaque[0];
    if (left_kind == ES_VALUE_I64) return memcmp(left->opaque, right->opaque, sizeof(int64_t)) == 0;
    if (left_kind == ES_VALUE_F64) {
        double a, b;
        memcpy(&a, left->opaque, sizeof(a));
        memcpy(&b, right->opaque, sizeof(b));
        return a == b || (isnan(a) && isnan(b));
    }
    if (left_kind == ES_VALUE_TEXT) return es_text_equal((const es_text_t *)left, (const es_text_t *)right);
    if (left_kind == ES_VALUE_LIST || left_kind == ES_VALUE_SET || left_kind == ES_VALUE_MAP) {
        es_collection_t *a = es_collection(left);
        es_collection_t *b = es_collection(right);
        if (a == b) return 1;
        if (a == NULL || b == NULL || a->kind != b->kind || a->count != b->count) return 0;
        if (left_kind == ES_VALUE_LIST) {
            for (size_t i = 0; i < a->count; ++i) if (!es_value_equal_inner(&a->items[i], &b->items[i])) return 0;
            return 1;
        }
        if (left_kind == ES_VALUE_SET) {
            for (size_t i = 0; i < a->count; ++i) {
                size_t j;
                for (j = 0; j < b->count; ++j) if (es_value_equal_inner(&a->items[i], &b->items[j])) break;
                if (j == b->count) return 0;
            }
            return 1;
        }
        for (size_t i = 0; i < a->count; ++i) {
            size_t j;
            for (j = 0; j < b->count; ++j) if (es_value_equal_inner(es_map_key(a, i), es_map_key(b, j))) break;
            if (j == b->count || !es_value_equal_inner(es_map_value(a, i), es_map_value(b, j))) return 0;
        }
        return 1;
    }
    return 0;
}

int es_value_equal(const es_value_t *left, const es_value_t *right) {
    return es_value_equal_inner(left, right);
}

static es_collection_builder_t *es_builder_create(unsigned char kind, int is_map) {
    es_collection_builder_t *builder = (es_collection_builder_t *)calloc(1, sizeof(*builder));
    if (builder != NULL) {
        builder->kind = kind;
        builder->is_map = (unsigned char)(is_map != 0);
    }
    return builder;
}

static int es_builder_reserve(es_collection_builder_t *builder, size_t needed) {
    if (needed <= builder->capacity) return 1;
    size_t capacity = builder->capacity == 0 ? 8 : builder->capacity;
    while (capacity < needed) {
        if (capacity > SIZE_MAX / 2) return 0;
        capacity *= 2;
    }
    if (capacity > SIZE_MAX / sizeof(*builder->items)) return 0;
    es_value_t *items = (es_value_t *)realloc(builder->items, capacity * sizeof(*items));
    if (items == NULL) return 0;
    builder->items = items;
    builder->capacity = capacity;
    return 1;
}

static int es_builder_append(es_collection_builder_t *builder, const es_value_t *value) {
    if (builder == NULL || value == NULL || builder->finished || !es_builder_reserve(builder, builder->count + 1)) return 0;
    if (!es_value_copy(&builder->items[builder->count], value)) return 0;
    ++builder->count;
    return 1;
}

static void es_builder_clear(es_collection_builder_t *builder) {
    if (builder == NULL) return;
    size_t count = builder->is_map ? builder->count * 2 : builder->count;
    for (size_t i = 0; i < count; ++i) es_value_release(&builder->items[i]);
    free(builder->items);
    builder->items = NULL;
    builder->count = 0;
    builder->capacity = 0;
}

static int es_builder_finish(es_collection_builder_t *builder, es_value_t *out) {
    if (builder == NULL || out == NULL || builder->finished) return 0;
    size_t item_count = builder->is_map ? builder->count * 2 : builder->count;
    if (builder->is_map && builder->count > SIZE_MAX / 2) return 0;
    if (item_count > (SIZE_MAX - sizeof(es_collection_t)) / sizeof(es_value_t)) return 0;
    es_collection_t *collection = (es_collection_t *)malloc(sizeof(*collection) + item_count * sizeof(es_value_t));
    if (collection == NULL) return 0;
    atomic_init(&collection->references, 1);
    collection->count = builder->count;
    collection->kind = builder->kind;
    collection->is_map = builder->is_map;
    for (size_t i = 0; i < item_count; ++i) {
        es_value_init_empty(&collection->items[i]);
        if (!es_value_copy(&collection->items[i], &builder->items[i])) {
            for (size_t j = 0; j < i; ++j) es_value_release(&collection->items[j]);
            free(collection);
            return 0;
        }
    }
    memset(out, 0, sizeof(*out));
    es_store_pointer(out->opaque, collection);
    es_value_set_tag(out, ES_COLLECTION_BASE + builder->kind);
    builder->finished = 1;
    es_builder_clear(builder);
    return 1;
}

es_list_builder_t *es_list_builder_create(void) { return (es_list_builder_t *)es_builder_create(ES_COLLECTION_LIST, 0); }
int es_list_builder_append(es_list_builder_t *builder, const es_value_t *value) { return es_builder_append(builder, value); }
int es_list_builder_finish(es_list_builder_t *builder, es_value_t *out) { return es_builder_finish(builder, out); }
void es_list_builder_destroy(es_list_builder_t *builder) { es_builder_clear(builder); free(builder); }

static es_collection_t *es_checked_collection(const es_value_t *value, unsigned char kind) {
    if (value == NULL || es_value_tag(value) != ES_COLLECTION_BASE + kind) return NULL;
    return es_collection(value);
}

size_t es_list_length(const es_value_t *list) {
    es_collection_t *collection = es_checked_collection(list, ES_COLLECTION_LIST);
    return collection == NULL ? 0 : collection->count;
}

int es_list_get(const es_value_t *list, size_t index, es_value_t *out) {
    es_collection_t *collection = es_checked_collection(list, ES_COLLECTION_LIST);
    return collection != NULL && index < collection->count && es_value_copy(out, &collection->items[index]);
}

es_set_builder_t *es_set_builder_create(void) { return (es_set_builder_t *)es_builder_create(ES_COLLECTION_SET, 0); }

int es_set_builder_add(es_set_builder_t *builder, const es_value_t *value) {
    if (builder == NULL || value == NULL || builder->finished) return 0;
    for (size_t i = 0; i < builder->count; ++i) if (es_value_equal(&builder->items[i], value)) return 1;
    return es_builder_append(builder, value);
}

int es_set_builder_finish(es_set_builder_t *builder, es_value_t *out) { return es_builder_finish(builder, out); }
void es_set_builder_destroy(es_set_builder_t *builder) { es_builder_clear(builder); free(builder); }

size_t es_set_length(const es_value_t *set) {
    es_collection_t *collection = es_checked_collection(set, ES_COLLECTION_SET);
    return collection == NULL ? 0 : collection->count;
}

int es_set_contains(const es_value_t *set, const es_value_t *value) {
    es_collection_t *collection = es_checked_collection(set, ES_COLLECTION_SET);
    if (collection == NULL || value == NULL) return 0;
    for (size_t i = 0; i < collection->count; ++i) if (es_value_equal(&collection->items[i], value)) return 1;
    return 0;
}

int es_set_get(const es_value_t *set, size_t index, es_value_t *out) {
    es_collection_t *collection = es_checked_collection(set, ES_COLLECTION_SET);
    return collection != NULL && index < collection->count && es_value_copy(out, &collection->items[index]);
}

es_map_builder_t *es_map_builder_create(void) { return (es_map_builder_t *)es_builder_create(ES_COLLECTION_MAP, 1); }

int es_map_builder_put(es_map_builder_t *builder, const es_value_t *key, const es_value_t *value) {
    if (builder == NULL || key == NULL || value == NULL || builder->finished) return 0;
    for (size_t i = 0; i < builder->count; ++i) {
        es_value_t *existing = &builder->items[i * 2];
        if (es_value_equal(existing, key)) {
            es_value_t replacement;
            if (!es_value_copy(&replacement, value)) return 0;
            es_value_release(&builder->items[i * 2 + 1]);
            builder->items[i * 2 + 1] = replacement;
            return 1;
        }
    }
    if (builder->count > (SIZE_MAX / sizeof(*builder->items) - 2) / 2) return 0;
    size_t required = (builder->count + 1) * 2;
    if (!es_builder_reserve(builder, required)) return 0;
    if (!es_value_copy(&builder->items[builder->count * 2], key)) return 0;
    if (!es_value_copy(&builder->items[builder->count * 2 + 1], value)) {
        es_value_release(&builder->items[builder->count * 2]);
        return 0;
    }
    ++builder->count;
    return 1;
}

int es_map_builder_finish(es_map_builder_t *builder, es_value_t *out) { return es_builder_finish(builder, out); }
void es_map_builder_destroy(es_map_builder_t *builder) { es_builder_clear(builder); free(builder); }

size_t es_map_length(const es_value_t *map) {
    es_collection_t *collection = es_checked_collection(map, ES_COLLECTION_MAP);
    return collection == NULL ? 0 : collection->count;
}

int es_map_get(const es_value_t *map, const es_value_t *key, es_value_t *out) {
    es_collection_t *collection = es_checked_collection(map, ES_COLLECTION_MAP);
    if (collection == NULL || key == NULL || out == NULL) return -1;
    for (size_t i = 0; i < collection->count; ++i) {
        if (es_value_equal(es_map_key(collection, i), key)) return es_value_copy(out, es_map_value(collection, i)) ? 1 : -1;
    }
    return 0;
}

int es_scratch_init(es_scratch_t *scratch, size_t initial_capacity) {
    if (scratch == NULL) return 0;
    memset(scratch, 0, sizeof(*scratch));
    es_scratch_state_t *state = (es_scratch_state_t *)calloc(1, sizeof(*state));
    if (state == NULL) return 0;
    size_t capacity = initial_capacity < 256 ? 256 : initial_capacity;
    state->blocks = (es_scratch_block_t *)calloc(1, sizeof(*state->blocks));
    if (state->blocks == NULL) { free(state); return 0; }
    if (capacity > SIZE_MAX - 4096) { free(state->blocks); free(state); return 0; }
    state->blocks[0].memory = (unsigned char *)malloc(capacity + 4096);
    if (state->blocks[0].memory == NULL) { free(state->blocks); free(state); return 0; }
    state->blocks[0].capacity = capacity + 4096;
    state->count = 1;
    state->capacity = 1;
    scratch->opaque[0] = state;
    return 1;
}

static es_scratch_state_t *es_scratch_state(es_scratch_t *scratch) {
    return scratch == NULL ? NULL : (es_scratch_state_t *)scratch->opaque[0];
}

void *es_scratch_alloc(es_scratch_t *scratch, size_t size, size_t alignment) {
    es_scratch_state_t *state = es_scratch_state(scratch);
    if (state == NULL || size == 0 || alignment == 0 || (alignment & (alignment - 1)) != 0 || alignment > 4096 || size > SIZE_MAX - alignment) return NULL;
    es_scratch_block_t *block = &state->blocks[state->count - 1];
    uintptr_t base = (uintptr_t)block->memory;
    size_t aligned = (size_t)((base + block->used + alignment - 1) & ~((uintptr_t)alignment - 1)) - (size_t)base;
    if (aligned > block->capacity || size > block->capacity - aligned) {
        size_t capacity = block->capacity;
        while (capacity < size + alignment) {
            if (capacity > SIZE_MAX / 2) return NULL;
            capacity *= 2;
        }
        if (state->count == state->capacity) {
            size_t block_capacity = state->capacity * 2;
            if (block_capacity < state->capacity || block_capacity > 65535 || block_capacity > SIZE_MAX / sizeof(*state->blocks)) return NULL;
            es_scratch_block_t *blocks = (es_scratch_block_t *)realloc(state->blocks, block_capacity * sizeof(*blocks));
            if (blocks == NULL) return NULL;
            state->blocks = blocks;
            state->capacity = block_capacity;
        }
        block = &state->blocks[state->count];
        if (capacity > SIZE_MAX - 4096) return NULL;
        block->memory = (unsigned char *)malloc(capacity + 4096);
        if (block->memory == NULL) return NULL;
        block->capacity = capacity + 4096;
        block->used = 0;
        ++state->count;
        aligned = 0;
    }
    void *result = block->memory + aligned;
    block->used = aligned + size;
    return result;
}

uint64_t es_scratch_mark(es_scratch_t *scratch) {
    es_scratch_state_t *state = es_scratch_state(scratch);
    if (state == NULL || state->count == 0 || state->count > 65535 || state->blocks[state->count - 1].used >= (UINT64_C(1) << 48)) return UINT64_MAX;
    return ((uint64_t)(state->count - 1) << 48) | (uint64_t)state->blocks[state->count - 1].used;
}

int es_scratch_rewind(es_scratch_t *scratch, uint64_t mark) {
    es_scratch_state_t *state = es_scratch_state(scratch);
    if (state == NULL || mark == UINT64_MAX) return 0;
    size_t index = (size_t)(mark >> 48);
    size_t used = (size_t)(mark & ((UINT64_C(1) << 48) - 1));
    if (index >= state->count || used > state->blocks[index].used) return 0;
    for (size_t i = index + 1; i < state->count; ++i) {
        free(state->blocks[i].memory);
        memset(&state->blocks[i], 0, sizeof(state->blocks[i]));
    }
    state->count = index + 1;
    state->blocks[index].used = used;
    return 1;
}

void es_scratch_destroy(es_scratch_t *scratch) {
    es_scratch_state_t *state = es_scratch_state(scratch);
    if (state != NULL) {
        for (size_t i = 0; i < state->count; ++i) free(state->blocks[i].memory);
        free(state->blocks);
        free(state);
    }
    if (scratch != NULL) memset(scratch, 0, sizeof(*scratch));
}
