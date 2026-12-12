#include "libesrt.h"

#include <stdatomic.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

enum {
    ES_UNDO_VALUE = 1,
    ES_UNDO_CREATE = 2,
    ES_UNDO_REMOVE = 3,
    ES_UNDO_ADJECTIVE = 4
};

#define ES_ROWS_PER_CHUNK 1024
#define ES_MARK_WORDS (ES_ROWS_PER_CHUNK / 64)

typedef struct {
    atomic_size_t references;
    uint32_t generation[ES_ROWS_PER_CHUNK];
    uint8_t alive[ES_ROWS_PER_CHUNK];
    uint64_t *values;
    uint64_t *adjectives;
    size_t adjective_capacity;
} es_chunk_t;

typedef struct {
    int64_t id;
    int64_t columns;
    size_t capacity;
    size_t live_count;
    es_chunk_t **chunks;
    size_t chunk_count;
    size_t chunk_capacity;
    int64_t *adjective_ids;
    size_t adjective_count;
    size_t adjective_capacity;
} es_table_t;

typedef struct {
    atomic_size_t references;
    es_table_t *tables;
    size_t table_count;
    size_t table_capacity;
} es_world_state_t;

typedef struct {
    int64_t token;
    size_t undo_start;
} es_transaction_t;

typedef struct {
    int kind;
    int64_t table_id;
    uint32_t row;
    uint32_t generation;
    int64_t column;
    uint64_t old_value;
} es_undo_t;

struct es_world {
    es_world_state_t *state;
    es_transaction_t *transactions;
    size_t transaction_count;
    size_t transaction_capacity;
    es_undo_t *undo;
    size_t undo_count;
    size_t undo_capacity;
    int64_t next_transaction;
};

static void es_chunk_release(es_chunk_t *chunk) {
    if (!chunk) return;
    if (atomic_fetch_sub_explicit(&chunk->references, 1, memory_order_acq_rel) == 1) {
        free(chunk->values);
        free(chunk->adjectives);
        free(chunk);
    }
}

static es_chunk_t *es_chunk_create(int64_t columns) {
    es_chunk_t *chunk;
    size_t cells;
    size_t i;
    if ((uint64_t)columns > SIZE_MAX / ES_ROWS_PER_CHUNK) return NULL;
    cells = ES_ROWS_PER_CHUNK * (size_t)columns;
    if (cells > SIZE_MAX / sizeof(uint64_t)) return NULL;
    chunk = calloc(1, sizeof(*chunk));
    if (!chunk) return NULL;
    chunk->values = calloc(cells, sizeof(uint64_t));
    if (!chunk->values) {
        free(chunk);
        return NULL;
    }
    atomic_init(&chunk->references, 1);
    for (i = 0; i < ES_ROWS_PER_CHUNK; ++i) chunk->generation[i] = 1;
    return chunk;
}

static bool es_chunk_reserve_adjectives(es_chunk_t *chunk, size_t needed) {
    uint64_t *bits;
    size_t capacity;
    size_t words;
    if (needed <= chunk->adjective_capacity) return true;
    capacity = chunk->adjective_capacity ? chunk->adjective_capacity : 4;
    while (capacity < needed) {
        if (capacity > SIZE_MAX / 2) {
            capacity = needed;
            break;
        }
        capacity *= 2;
    }
    if (capacity > SIZE_MAX / ES_MARK_WORDS) return false;
    words = capacity * ES_MARK_WORDS;
    if (words > SIZE_MAX / sizeof(uint64_t)) return false;
    bits = calloc(words, sizeof(uint64_t));
    if (!bits) return false;
    if (chunk->adjectives) memcpy(bits, chunk->adjectives, chunk->adjective_capacity * ES_MARK_WORDS * sizeof(uint64_t));
    free(chunk->adjectives);
    chunk->adjectives = bits;
    chunk->adjective_capacity = capacity;
    return true;
}

static es_chunk_t *es_chunk_clone(const es_chunk_t *source, int64_t columns) {
    es_chunk_t *chunk = es_chunk_create(columns);
    size_t cells;
    if (!chunk) return NULL;
    memcpy(chunk->generation, source->generation, sizeof(source->generation));
    memcpy(chunk->alive, source->alive, sizeof(source->alive));
    cells = ES_ROWS_PER_CHUNK * (size_t)columns;
    memcpy(chunk->values, source->values, cells * sizeof(uint64_t));
    if (source->adjective_capacity && !es_chunk_reserve_adjectives(chunk, source->adjective_capacity)) {
        free(chunk->values);
        free(chunk);
        return NULL;
    }
    if (source->adjective_capacity) memcpy(chunk->adjectives, source->adjectives, source->adjective_capacity * ES_MARK_WORDS * sizeof(uint64_t));
    return chunk;
}

static void es_table_clear(es_table_t *table) {
    size_t i;
    for (i = 0; i < table->chunk_count; ++i) es_chunk_release(table->chunks[i]);
    free(table->chunks);
    free(table->adjective_ids);
    memset(table, 0, sizeof(*table));
}

static void es_state_release(es_world_state_t *state) {
    size_t i;
    if (!state) return;
    if (atomic_fetch_sub_explicit(&state->references, 1, memory_order_acq_rel) != 1) return;
    for (i = 0; i < state->table_count; ++i) es_table_clear(&state->tables[i]);
    free(state->tables);
    free(state);
}

static es_world_state_t *es_state_create(void) {
    es_world_state_t *state = calloc(1, sizeof(*state));
    if (!state) return NULL;
    atomic_init(&state->references, 1);
    return state;
}

static bool es_table_clone(es_table_t *target, const es_table_t *source) {
    size_t i;
    memset(target, 0, sizeof(*target));
    target->id = source->id;
    target->columns = source->columns;
    target->capacity = source->capacity;
    target->live_count = source->live_count;
    target->adjective_count = source->adjective_count;
    target->adjective_capacity = source->adjective_count;
    if (source->adjective_count) {
        target->adjective_ids = malloc(source->adjective_count * sizeof(int64_t));
        if (!target->adjective_ids) return false;
        memcpy(target->adjective_ids, source->adjective_ids, source->adjective_count * sizeof(int64_t));
    }
    if (!source->chunk_count) return true;
    target->chunks = calloc(source->chunk_count, sizeof(es_chunk_t *));
    if (!target->chunks) return false;
    target->chunk_capacity = source->chunk_count;
    for (i = 0; i < source->chunk_count; ++i) {
        target->chunks[i] = source->chunks[i];
        atomic_fetch_add_explicit(&target->chunks[i]->references, 1, memory_order_relaxed);
        target->chunk_count++;
    }
    return true;
}

static es_world_state_t *es_state_clone(const es_world_state_t *source) {
    es_world_state_t *state = es_state_create();
    size_t i;
    if (!state) return NULL;
    if (source->table_count == 0) return state;
    state->tables = calloc(source->table_count, sizeof(es_table_t));
    if (!state->tables) {
        es_state_release(state);
        return NULL;
    }
    state->table_capacity = source->table_count;
    for (i = 0; i < source->table_count; ++i) {
        if (!es_table_clone(&state->tables[i], &source->tables[i])) {
            state->table_count = i + 1;
            es_state_release(state);
            return NULL;
        }
        state->table_count = i + 1;
    }
    return state;
}

static bool es_world_unique(es_world_t *world) {
    es_world_state_t *copy;
    if (atomic_load_explicit(&world->state->references, memory_order_acquire) == 1) return true;
    copy = es_state_clone(world->state);
    if (!copy) return false;
    es_state_release(world->state);
    world->state = copy;
    return true;
}

static es_table_t *es_find_table(es_world_state_t *state, int64_t id) {
    size_t i;
    for (i = 0; i < state->table_count; ++i) {
        if (state->tables[i].id == id) return &state->tables[i];
    }
    return NULL;
}

static bool es_reserve(void **memory, size_t *capacity, size_t needed, size_t element_size) {
    size_t next;
    void *grown;
    if (needed <= *capacity) return true;
    next = *capacity ? *capacity : 8;
    while (next < needed) {
        if (next > SIZE_MAX / 2) {
            next = needed;
            break;
        }
        next *= 2;
    }
    if (next > SIZE_MAX / element_size) return false;
    grown = realloc(*memory, next * element_size);
    if (!grown) return false;
    *memory = grown;
    *capacity = next;
    return true;
}

static bool es_log_reserve(es_world_t *world) {
    return es_reserve((void **)&world->undo, &world->undo_capacity, world->undo_count + 1, sizeof(es_undo_t));
}

static bool es_log_reserve_more(es_world_t *world, size_t additional) {
    if (!world->transaction_count) return true;
    if (additional > SIZE_MAX - world->undo_count) return false;
    return es_reserve((void **)&world->undo, &world->undo_capacity, world->undo_count + additional, sizeof(es_undo_t));
}

static void es_log(es_world_t *world, es_undo_t undo) {
    if (world->transaction_count) world->undo[world->undo_count++] = undo;
}

static bool es_table_grow(es_table_t *table) {
    es_chunk_t *chunk;
    size_t next;
    if (table->capacity > UINT32_C(0x00ffffff) - (ES_ROWS_PER_CHUNK - 1)) return false;
    if (!es_reserve((void **)&table->chunks, &table->chunk_capacity, table->chunk_count + 1, sizeof(es_chunk_t *))) return false;
    chunk = es_chunk_create(table->columns);
    if (!chunk) return false;
    if (!es_chunk_reserve_adjectives(chunk, table->adjective_count)) {
        es_chunk_release(chunk);
        return false;
    }
    table->chunks[table->chunk_count++] = chunk;
    next = table->chunk_count * ES_ROWS_PER_CHUNK;
    table->capacity = next;
    return true;
}

static bool es_table_unique_chunk(es_table_t *table, size_t chunk_index) {
    es_chunk_t *chunk;
    es_chunk_t *copy;
    if (chunk_index >= table->chunk_count) return false;
    chunk = table->chunks[chunk_index];
    if (atomic_load_explicit(&chunk->references, memory_order_acquire) == 1) return true;
    copy = es_chunk_clone(chunk, table->columns);
    if (!copy) return false;
    table->chunks[chunk_index] = copy;
    es_chunk_release(chunk);
    return true;
}

static uint32_t es_next_generation(uint32_t generation) {
    generation = (generation + 1) & UINT32_C(0x00ffffff);
    return generation ? generation : 1;
}

static int64_t es_make_handle(int64_t table_id, uint32_t row, uint32_t generation) {
    uint64_t handle = ((uint64_t)table_id << 48) | ((uint64_t)generation << 24) | row;
    return (int64_t)handle;
}

static bool es_resolve(es_world_state_t *state, int64_t handle, es_table_t **out_table, uint32_t *out_row) {
    uint64_t bits = (uint64_t)handle;
    int64_t table_id = (int64_t)(bits >> 48);
    uint32_t generation = (uint32_t)((bits >> 24) & UINT32_C(0x00ffffff));
    uint32_t row = (uint32_t)(bits & UINT32_C(0x00ffffff));
    es_table_t *table;
    if (!table_id || !generation) return false;
    table = es_find_table(state, table_id);
    if (!table || row >= table->capacity) return false;
    {
        es_chunk_t *chunk = table->chunks[row / ES_ROWS_PER_CHUNK];
        uint32_t local = row % ES_ROWS_PER_CHUNK;
        if (!chunk->alive[local] || chunk->generation[local] != generation) return false;
    }
    *out_table = table;
    *out_row = row;
    return true;
}

static bool es_row_alive(const es_table_t *table, size_t row) {
    const es_chunk_t *chunk = table->chunks[row / ES_ROWS_PER_CHUNK];
    return chunk->alive[row % ES_ROWS_PER_CHUNK] != 0;
}

static es_chunk_t *es_row_chunk(es_table_t *table, size_t row) {
    return table->chunks[row / ES_ROWS_PER_CHUNK];
}

static size_t es_value_offset(const es_table_t *table, size_t row, size_t column) {
    return (row % ES_ROWS_PER_CHUNK) * (size_t)table->columns + column;
}

static size_t es_adjective_index(const es_table_t *table, int64_t adjective_id) {
    size_t i;
    for (i = 0; i < table->adjective_count; ++i) {
        if (table->adjective_ids[i] == adjective_id) return i;
    }
    return SIZE_MAX;
}

static bool es_adjective_bit(const es_chunk_t *chunk, size_t row, size_t adjective_index) {
    size_t local = row % ES_ROWS_PER_CHUNK;
    size_t word = adjective_index * ES_MARK_WORDS + local / 64;
    return (chunk->adjectives[word] & (UINT64_C(1) << (local % 64))) != 0;
}

static void es_set_adjective_bit(es_chunk_t *chunk, size_t row, size_t adjective_index, bool value) {
    size_t local = row % ES_ROWS_PER_CHUNK;
    size_t word = adjective_index * ES_MARK_WORDS + local / 64;
    uint64_t bit = UINT64_C(1) << (local % 64);
    if (value) chunk->adjectives[word] |= bit;
    else chunk->adjectives[word] &= ~bit;
}

es_world_t *es_world_create(void) {
    es_world_t *world = calloc(1, sizeof(*world));
    if (!world) return NULL;
    world->state = es_state_create();
    world->next_transaction = 1;
    if (!world->state) {
        free(world);
        return NULL;
    }
    return world;
}

void es_world_destroy(es_world_t *world) {
    if (!world) return;
    es_state_release(world->state);
    free(world->transactions);
    free(world->undo);
    free(world);
}

bool es_world_define_table(es_world_t *world, int64_t table_id, int64_t column_count) {
    es_table_t table;
    if (!world || table_id < 1 || table_id > 65535 || column_count < 1 || column_count > INT32_MAX || world->transaction_count) return false;
    if (es_find_table(world->state, table_id) || !es_world_unique(world)) return false;
    if (!es_reserve((void **)&world->state->tables, &world->state->table_capacity, world->state->table_count + 1, sizeof(es_table_t))) return false;
    memset(&table, 0, sizeof(table));
    table.id = table_id;
    table.columns = column_count;
    world->state->tables[world->state->table_count++] = table;
    return true;
}

bool es_world_create_thing(es_world_t *world, int64_t table_id, int64_t *out_handle) {
    es_table_t *table;
    es_chunk_t *chunk;
    size_t row;
    es_undo_t undo;
    if (!world || !out_handle) return false;
    table = es_find_table(world->state, table_id);
    if (!table) return false;
    for (row = 0; row < table->capacity && es_row_alive(table, row); ++row) {}
    if (row > UINT32_C(0x00ffffff)) return false;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world)) return false;
    table = es_find_table(world->state, table_id);
    for (row = 0; row < table->capacity && es_row_alive(table, row); ++row) {}
    if (row == table->capacity && !es_table_grow(table)) return false;
    if (row > UINT32_C(0x00ffffff)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    undo.kind = ES_UNDO_CREATE;
    undo.table_id = table_id;
    undo.row = (uint32_t)row;
    undo.generation = chunk->generation[row % ES_ROWS_PER_CHUNK];
    undo.column = 0;
    undo.old_value = 0;
    es_log(world, undo);
    chunk->alive[row % ES_ROWS_PER_CHUNK] = 1;
    table->live_count++;
    *out_handle = es_make_handle(table_id, (uint32_t)row, chunk->generation[row % ES_ROWS_PER_CHUNK]);
    return true;
}

bool es_world_remove_thing(es_world_t *world, int64_t handle) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    es_undo_t undo;
    int64_t table_id = (int64_t)(((uint64_t)handle) >> 48);
    size_t adjective_index;
    size_t set_count = 0;
    if (!world || !es_resolve(world->state, handle, &table, &row)) return false;
    chunk = es_row_chunk(table, row);
    for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
        if (es_adjective_bit(chunk, row, adjective_index)) set_count++;
    }
    if (!es_log_reserve_more(world, set_count + (world->transaction_count ? 1 : 0))) return false;
    if (!es_world_unique(world)) return false;
    if (!es_resolve(world->state, handle, &table, &row)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    if (world->transaction_count) {
        for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
            if (es_adjective_bit(chunk, row, adjective_index)) {
                undo.kind = ES_UNDO_ADJECTIVE;
                undo.table_id = table_id;
                undo.row = row;
                undo.generation = chunk->generation[row % ES_ROWS_PER_CHUNK];
                undo.column = (int64_t)adjective_index;
                undo.old_value = 1;
                es_log(world, undo);
            }
        }
    }
    undo.kind = ES_UNDO_REMOVE;
    undo.table_id = table_id;
    undo.row = row;
    undo.generation = chunk->generation[row % ES_ROWS_PER_CHUNK];
    undo.column = 0;
    undo.old_value = 0;
    es_log(world, undo);
    for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
        es_set_adjective_bit(chunk, row, adjective_index, false);
    }
    chunk->alive[row % ES_ROWS_PER_CHUNK] = 0;
    chunk->generation[row % ES_ROWS_PER_CHUNK] = es_next_generation(chunk->generation[row % ES_ROWS_PER_CHUNK]);
    table->live_count--;
    return true;
}

bool es_world_has_thing(es_world_t *world, int64_t handle, bool *out_exists) {
    es_table_t *table;
    uint32_t row;
    bool exists;
    if (!world || !out_exists) return false;
    exists = es_resolve(world->state, handle, &table, &row);
    (void)table;
    (void)row;
    *out_exists = exists;
    return true;
}

bool es_world_get_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t *out_value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    if (!world || !out_value || !es_resolve(world->state, handle, &table, &row) || column_id < 0 || column_id >= table->columns) return false;
    chunk = es_row_chunk(table, row);
    *out_value = chunk->values[es_value_offset(table, row, (size_t)column_id)];
    return true;
}

bool es_world_set_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t offset;
    es_undo_t undo;
    if (!world || !es_resolve(world->state, handle, &table, &row) || column_id < 0 || column_id >= table->columns) return false;
    chunk = es_row_chunk(table, row);
    offset = es_value_offset(table, row, (size_t)column_id);
    if (chunk->values[offset] == value) return true;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world)) return false;
    if (!es_resolve(world->state, handle, &table, &row)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    offset = es_value_offset(table, row, (size_t)column_id);
    undo.kind = ES_UNDO_VALUE;
    undo.table_id = (int64_t)(((uint64_t)handle) >> 48);
    undo.row = row;
    undo.generation = chunk->generation[row % ES_ROWS_PER_CHUNK];
    undo.column = column_id;
    undo.old_value = chunk->values[offset];
    es_log(world, undo);
    chunk->values[offset] = value;
    return true;
}

bool es_world_define_adjective(es_world_t *world, int64_t table_id, int64_t adjective_id) {
    es_table_t *table;
    size_t i;
    if (!world || world->transaction_count) return false;
    table = es_find_table(world->state, table_id);
    if (!table || es_adjective_index(table, adjective_id) != SIZE_MAX || !es_world_unique(world)) return false;
    table = es_find_table(world->state, table_id);
    if (!es_reserve((void **)&table->adjective_ids, &table->adjective_capacity, table->adjective_count + 1, sizeof(int64_t))) return false;
    for (i = 0; i < table->chunk_count; ++i) {
        if (!es_table_unique_chunk(table, i) || !es_chunk_reserve_adjectives(table->chunks[i], table->adjective_count + 1)) return false;
    }
    table->adjective_ids[table->adjective_count++] = adjective_id;
    return true;
}

bool es_world_has_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool *out_value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t index;
    if (!world || !out_value || !es_resolve(world->state, handle, &table, &row)) return false;
    index = es_adjective_index(table, adjective_id);
    if (index == SIZE_MAX) return false;
    chunk = es_row_chunk(table, row);
    *out_value = es_adjective_bit(chunk, row, index);
    return true;
}

bool es_world_set_adjective(es_world_t *world, int64_t handle, int64_t adjective_id, bool value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t index;
    es_undo_t undo;
    if (!world || !es_resolve(world->state, handle, &table, &row)) return false;
    index = es_adjective_index(table, adjective_id);
    if (index == SIZE_MAX) return false;
    chunk = es_row_chunk(table, row);
    if (es_adjective_bit(chunk, row, index) == value) return true;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world) || !es_resolve(world->state, handle, &table, &row)) return false;
    index = es_adjective_index(table, adjective_id);
    if (index == SIZE_MAX || !es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    undo.kind = ES_UNDO_ADJECTIVE;
    undo.table_id = (int64_t)(((uint64_t)handle) >> 48);
    undo.row = row;
    undo.generation = chunk->generation[row % ES_ROWS_PER_CHUNK];
    undo.column = (int64_t)index;
    undo.old_value = es_adjective_bit(chunk, row, index);
    es_log(world, undo);
    es_set_adjective_bit(chunk, row, index, value);
    return true;
}

bool es_world_begin(es_world_t *world, int64_t *out_transaction) {
    es_transaction_t frame;
    if (!world || !out_transaction || world->next_transaction <= 0 || world->next_transaction == INT64_MAX) return false;
    if (!es_reserve((void **)&world->transactions, &world->transaction_capacity, world->transaction_count + 1, sizeof(es_transaction_t))) return false;
    frame.token = world->next_transaction++;
    frame.undo_start = world->undo_count;
    world->transactions[world->transaction_count++] = frame;
    *out_transaction = frame.token;
    return true;
}

static bool es_is_top_transaction(const es_world_t *world, int64_t transaction) {
    return world && world->transaction_count && world->transactions[world->transaction_count - 1].token == transaction;
}

bool es_world_commit(es_world_t *world, int64_t transaction) {
    if (!es_is_top_transaction(world, transaction)) return false;
    world->transaction_count--;
    if (!world->transaction_count) world->undo_count = 0;
    return true;
}

bool es_world_rollback(es_world_t *world, int64_t transaction) {
    es_transaction_t frame;
    size_t i;
    if (!es_is_top_transaction(world, transaction) || !es_world_unique(world)) return false;
    frame = world->transactions[world->transaction_count - 1];
    for (i = frame.undo_start; i < world->undo_count; ++i) {
        es_undo_t *undo = &world->undo[i];
        es_table_t *table = es_find_table(world->state, undo->table_id);
        if (!table || undo->row >= table->capacity || !es_table_unique_chunk(table, undo->row / ES_ROWS_PER_CHUNK)) return false;
    }
    while (world->undo_count > frame.undo_start) {
        es_undo_t *undo = &world->undo[--world->undo_count];
        es_table_t *table = es_find_table(world->state, undo->table_id);
        es_chunk_t *chunk;
        uint32_t local;
        if (!table || undo->row >= table->capacity) return false;
        chunk = es_row_chunk(table, undo->row);
        local = undo->row % ES_ROWS_PER_CHUNK;
        if (undo->kind == ES_UNDO_VALUE) {
            chunk->values[es_value_offset(table, undo->row, (size_t)undo->column)] = undo->old_value;
        } else if (undo->kind == ES_UNDO_ADJECTIVE) {
            es_set_adjective_bit(chunk, undo->row, (size_t)undo->column, undo->old_value != 0);
        } else if (undo->kind == ES_UNDO_CREATE) {
            if (chunk->alive[local]) table->live_count--;
            chunk->alive[local] = 0;
            chunk->generation[local] = es_next_generation(chunk->generation[local]);
        } else if (undo->kind == ES_UNDO_REMOVE) {
            chunk->alive[local] = 1;
            chunk->generation[local] = undo->generation;
            table->live_count++;
        }
    }
    world->transaction_count--;
    if (!world->transaction_count) world->undo_count = 0;
    return true;
}

bool es_world_fork(const es_world_t *source, es_world_t **out_world) {
    es_world_t *world;
    if (!source || !out_world) return false;
    world = calloc(1, sizeof(*world));
    if (!world) return false;
    world->state = source->state;
    atomic_fetch_add_explicit(&world->state->references, 1, memory_order_relaxed);
    world->next_transaction = 1;
    *out_world = world;
    return true;
}

bool es_world_restore(es_world_t *world, const es_world_t *snapshot) {
    es_world_state_t *state;
    if (!world || !snapshot || world == snapshot || world->transaction_count) return false;
    state = snapshot->state;
    atomic_fetch_add_explicit(&state->references, 1, memory_order_relaxed);
    es_state_release(world->state);
    world->state = state;
    world->undo_count = 0;
    return true;
}
