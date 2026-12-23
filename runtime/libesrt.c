#include "libesrt.h"

#include <limits.h>
#include <stdatomic.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#if defined(__AVX2__)
#include <immintrin.h>
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
#include <arm_neon.h>
#endif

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
    uint64_t alive_bits[ES_MARK_WORDS];
    uint64_t *values;
    uint64_t *spilled_bits;
    es_rat_t **spilled_vals;
    uint32_t *col_spilled_count;
    uint64_t *adjectives;
    size_t adjective_capacity;
} es_chunk_t;

typedef struct {
    int64_t id;
    int64_t columns;
    size_t capacity;
    size_t live_count;
    size_t first_free_chunk;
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
    bool old_spilled;
    es_rat_t *old_rat;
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

static unsigned es_ctz64(uint64_t x) {
#if defined(__GNUC__) || defined(__clang__)
    return (unsigned)__builtin_ctzll(x);
#else
    unsigned n = 0;
    while ((x & UINT64_C(1)) == 0) {
        x >>= 1;
        n++;
    }
    return n;
#endif
}

static unsigned es_popcount64(uint64_t x) {
#if defined(__GNUC__) || defined(__clang__)
    return (unsigned)__builtin_popcountll(x);
#else
    unsigned n = 0;
    while (x) {
        x &= x - 1;
        n++;
    }
    return n;
#endif
}

static bool es_add_i64(int64_t a, int64_t b, int64_t *out) {
    uint64_t ua = (uint64_t)a;
    uint64_t ub = (uint64_t)b;
    uint64_t us = ua + ub;
    if (((ua ^ us) & (ub ^ us)) >> 63) return false;
    *out = (int64_t)us;
    return true;
}

static size_t es_value_offset(const es_table_t *table, size_t row, size_t column) {
    (void)table;
    return column * ES_ROWS_PER_CHUNK + (row % ES_ROWS_PER_CHUNK);
}

static bool es_cell_is_spilled(const es_chunk_t *chunk, size_t local, size_t column) {
    size_t word;
    if (!chunk->spilled_bits) return false;
    word = column * ES_MARK_WORDS + local / 64;
    return (chunk->spilled_bits[word] & (UINT64_C(1) << (local % 64))) != 0;
}

static bool es_chunk_col_has_spills(const es_chunk_t *chunk, size_t column) {
    return chunk->col_spilled_count != NULL && chunk->col_spilled_count[column] != 0;
}

static bool es_chunk_ensure_spilled(es_chunk_t *chunk, int64_t columns) {
    size_t cells;
    size_t words;
    if (chunk->spilled_bits) return true;
    cells = ES_ROWS_PER_CHUNK * (size_t)columns;
    words = ES_MARK_WORDS * (size_t)columns;
    if (cells > SIZE_MAX / sizeof(es_rat_t *) || words > SIZE_MAX / sizeof(uint64_t)) return false;
    chunk->spilled_bits = calloc(words, sizeof(uint64_t));
    chunk->spilled_vals = calloc(cells, sizeof(es_rat_t *));
    chunk->col_spilled_count = calloc((size_t)columns, sizeof(uint32_t));
    if (!chunk->spilled_bits || !chunk->spilled_vals || !chunk->col_spilled_count) {
        free(chunk->spilled_bits);
        free(chunk->spilled_vals);
        free(chunk->col_spilled_count);
        chunk->spilled_bits = NULL;
        chunk->spilled_vals = NULL;
        chunk->col_spilled_count = NULL;
        return false;
    }
    return true;
}

static void es_cell_clear_spill(es_chunk_t *chunk, size_t local, size_t column) {
    size_t word;
    uint64_t bit;
    size_t off;
    if (!chunk->spilled_bits) return;
    word = column * ES_MARK_WORDS + local / 64;
    bit = UINT64_C(1) << (local % 64);
    if (chunk->spilled_bits[word] & bit) {
        off = column * ES_ROWS_PER_CHUNK + local;
        chunk->spilled_bits[word] &= ~bit;
        if (chunk->col_spilled_count[column] > 0) chunk->col_spilled_count[column]--;
        es_rat_destroy(chunk->spilled_vals[off]);
        chunk->spilled_vals[off] = NULL;
    }
}

static bool es_cell_set_spill(es_chunk_t *chunk, int64_t columns, size_t local, size_t column, es_rat_t *rat_owned) {
    size_t word;
    uint64_t bit;
    size_t off;
    if (!es_chunk_ensure_spilled(chunk, columns)) return false;
    word = column * ES_MARK_WORDS + local / 64;
    bit = UINT64_C(1) << (local % 64);
    off = column * ES_ROWS_PER_CHUNK + local;
    if (chunk->spilled_bits[word] & bit) {
        es_rat_destroy(chunk->spilled_vals[off]);
    } else {
        chunk->spilled_bits[word] |= bit;
        chunk->col_spilled_count[column]++;
    }
    chunk->spilled_vals[off] = rat_owned;
    chunk->values[off] = 0;
    return true;
}

static void es_chunk_set_alive_bit(es_chunk_t *chunk, size_t local, bool alive) {
    size_t word = local / 64;
    uint64_t bit = UINT64_C(1) << (local % 64);
    chunk->alive[local] = alive ? 1 : 0;
    if (alive) chunk->alive_bits[word] |= bit;
    else chunk->alive_bits[word] &= ~bit;
}

static void es_chunk_release(es_chunk_t *chunk, int64_t columns) {
    size_t i;
    size_t cells;
    if (!chunk) return;
    if (atomic_fetch_sub_explicit(&chunk->references, 1, memory_order_acq_rel) == 1) {
        if (chunk->spilled_vals) {
            cells = ES_ROWS_PER_CHUNK * (size_t)columns;
            for (i = 0; i < cells; ++i) {
                if (chunk->spilled_vals[i]) es_rat_destroy(chunk->spilled_vals[i]);
            }
            free(chunk->spilled_vals);
        }
        free(chunk->spilled_bits);
        free(chunk->col_spilled_count);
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
    size_t i;
    if (!chunk) return NULL;
    memcpy(chunk->generation, source->generation, sizeof(source->generation));
    memcpy(chunk->alive, source->alive, sizeof(source->alive));
    memcpy(chunk->alive_bits, source->alive_bits, sizeof(source->alive_bits));
    cells = ES_ROWS_PER_CHUNK * (size_t)columns;
    memcpy(chunk->values, source->values, cells * sizeof(uint64_t));
    if (source->spilled_bits) {
        if (!es_chunk_ensure_spilled(chunk, columns)) {
            es_chunk_release(chunk, columns);
            return NULL;
        }
        memcpy(chunk->spilled_bits, source->spilled_bits, ES_MARK_WORDS * (size_t)columns * sizeof(uint64_t));
        memcpy(chunk->col_spilled_count, source->col_spilled_count, (size_t)columns * sizeof(uint32_t));
        for (i = 0; i < cells; ++i) {
            if (source->spilled_vals[i]) {
                if (!es_rat_retain(source->spilled_vals[i], &chunk->spilled_vals[i])) {
                    es_chunk_release(chunk, columns);
                    return NULL;
                }
            }
        }
    }
    if (source->adjective_capacity && !es_chunk_reserve_adjectives(chunk, source->adjective_capacity)) {
        es_chunk_release(chunk, columns);
        return NULL;
    }
    if (source->adjective_capacity) memcpy(chunk->adjectives, source->adjectives, source->adjective_capacity * ES_MARK_WORDS * sizeof(uint64_t));
    return chunk;
}

static void es_table_clear(es_table_t *table) {
    size_t i;
    for (i = 0; i < table->chunk_count; ++i) es_chunk_release(table->chunks[i], table->columns);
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
    target->first_free_chunk = source->first_free_chunk;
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

static void es_undo_clear(es_world_t *world, size_t target_count) {
    while (world->undo_count > target_count) {
        es_undo_t *u = &world->undo[--world->undo_count];
        if (u->old_rat) {
            es_rat_destroy(u->old_rat);
            u->old_rat = NULL;
        }
    }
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
    else if (undo.old_rat) es_rat_destroy(undo.old_rat);
}

static bool es_table_grow(es_table_t *table) {
    es_chunk_t *chunk;
    size_t next;
    if (table->capacity > UINT32_C(0x00ffffff) - (ES_ROWS_PER_CHUNK - 1)) return false;
    if (!es_reserve((void **)&table->chunks, &table->chunk_capacity, table->chunk_count + 1, sizeof(es_chunk_t *))) return false;
    chunk = es_chunk_create(table->columns);
    if (!chunk) return false;
    if (!es_chunk_reserve_adjectives(chunk, table->adjective_count)) {
        es_chunk_release(chunk, table->columns);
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
    es_chunk_release(chunk, table->columns);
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

static size_t es_find_free_row(es_table_t *table) {
    size_t c;
    size_t w;
    for (c = table->first_free_chunk; c < table->chunk_count; ++c) {
        const es_chunk_t *chunk = table->chunks[c];
        for (w = 0; w < ES_MARK_WORDS; ++w) {
            uint64_t inv = ~chunk->alive_bits[w];
            if (inv) {
                table->first_free_chunk = c;
                return c * ES_ROWS_PER_CHUNK + w * 64 + es_ctz64(inv);
            }
        }
    }
    table->first_free_chunk = table->chunk_count;
    return table->capacity;
}

static es_chunk_t *es_row_chunk(es_table_t *table, size_t row) {
    return table->chunks[row / ES_ROWS_PER_CHUNK];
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
    es_undo_clear(world, 0);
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
    size_t local;
    es_undo_t undo;
    if (!world || !out_handle) return false;
    table = es_find_table(world->state, table_id);
    if (!table) return false;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world)) return false;
    table = es_find_table(world->state, table_id);
    row = es_find_free_row(table);
    if (row > UINT32_C(0x00ffffff)) return false;
    if (row == table->capacity && !es_table_grow(table)) return false;
    if (row > UINT32_C(0x00ffffff)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    memset(&undo, 0, sizeof(undo));
    undo.kind = ES_UNDO_CREATE;
    undo.table_id = table_id;
    undo.row = (uint32_t)row;
    undo.generation = chunk->generation[local];
    es_log(world, undo);
    es_chunk_set_alive_bit(chunk, local, true);
    table->live_count++;
    *out_handle = es_make_handle(table_id, (uint32_t)row, chunk->generation[local]);
    return true;
}

bool es_world_remove_thing(es_world_t *world, int64_t handle) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t local;
    size_t chunk_idx;
    es_undo_t undo;
    int64_t table_id = (int64_t)(((uint64_t)handle) >> 48);
    size_t adjective_index;
    size_t col;
    size_t log_needed = 0;
    if (!world || !es_resolve(world->state, handle, &table, &row)) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    if (world->transaction_count) {
        for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
            if (es_adjective_bit(chunk, row, adjective_index)) log_needed++;
        }
        for (col = 0; col < (size_t)table->columns; ++col) {
            size_t off = es_value_offset(table, row, col);
            if (chunk->values[off] != 0 || es_cell_is_spilled(chunk, local, col)) log_needed++;
        }
        log_needed++;
    }
    if (!es_log_reserve_more(world, log_needed)) return false;
    if (!es_world_unique(world)) return false;
    if (!es_resolve(world->state, handle, &table, &row)) return false;
    chunk_idx = row / ES_ROWS_PER_CHUNK;
    if (!es_table_unique_chunk(table, chunk_idx)) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    if (world->transaction_count) {
        for (col = 0; col < (size_t)table->columns; ++col) {
            size_t off = es_value_offset(table, row, col);
            bool sp = es_cell_is_spilled(chunk, local, col);
            if (chunk->values[off] != 0 || sp) {
                memset(&undo, 0, sizeof(undo));
                undo.kind = ES_UNDO_VALUE;
                undo.table_id = table_id;
                undo.row = row;
                undo.generation = chunk->generation[local];
                undo.column = (int64_t)col;
                undo.old_value = chunk->values[off];
                undo.old_spilled = sp;
                if (sp && chunk->spilled_vals[off]) {
                    if (!es_rat_retain(chunk->spilled_vals[off], &undo.old_rat)) return false;
                }
                es_log(world, undo);
            }
        }
        for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
            if (es_adjective_bit(chunk, row, adjective_index)) {
                memset(&undo, 0, sizeof(undo));
                undo.kind = ES_UNDO_ADJECTIVE;
                undo.table_id = table_id;
                undo.row = row;
                undo.generation = chunk->generation[local];
                undo.column = (int64_t)adjective_index;
                undo.old_value = 1;
                es_log(world, undo);
            }
        }
        memset(&undo, 0, sizeof(undo));
        undo.kind = ES_UNDO_REMOVE;
        undo.table_id = table_id;
        undo.row = row;
        undo.generation = chunk->generation[local];
        es_log(world, undo);
    }
    for (col = 0; col < (size_t)table->columns; ++col) {
        size_t off = es_value_offset(table, row, col);
        es_cell_clear_spill(chunk, local, col);
        chunk->values[off] = 0;
    }
    for (adjective_index = 0; adjective_index < table->adjective_count; ++adjective_index) {
        es_set_adjective_bit(chunk, row, adjective_index, false);
    }
    es_chunk_set_alive_bit(chunk, local, false);
    chunk->generation[local] = es_next_generation(chunk->generation[local]);
    table->live_count--;
    if (chunk_idx < table->first_free_chunk) table->first_free_chunk = chunk_idx;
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
    if (es_cell_is_spilled(chunk, row % ES_ROWS_PER_CHUNK, (size_t)column_id)) return false;
    *out_value = chunk->values[es_value_offset(table, row, (size_t)column_id)];
    return true;
}

bool es_world_set_u64(es_world_t *world, int64_t handle, int64_t column_id, uint64_t value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t local;
    size_t offset;
    bool was_spilled;
    es_undo_t undo;
    if (!world || !es_resolve(world->state, handle, &table, &row) || column_id < 0 || column_id >= table->columns) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    offset = es_value_offset(table, row, (size_t)column_id);
    was_spilled = es_cell_is_spilled(chunk, local, (size_t)column_id);
    if (!was_spilled && chunk->values[offset] == value) return true;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world)) return false;
    if (!es_resolve(world->state, handle, &table, &row)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    offset = es_value_offset(table, row, (size_t)column_id);
    was_spilled = es_cell_is_spilled(chunk, local, (size_t)column_id);
    if (world->transaction_count) {
        memset(&undo, 0, sizeof(undo));
        undo.kind = ES_UNDO_VALUE;
        undo.table_id = (int64_t)(((uint64_t)handle) >> 48);
        undo.row = row;
        undo.generation = chunk->generation[local];
        undo.column = column_id;
        undo.old_value = chunk->values[offset];
        undo.old_spilled = was_spilled;
        if (was_spilled && chunk->spilled_vals[offset]) {
            if (!es_rat_retain(chunk->spilled_vals[offset], &undo.old_rat)) return false;
        }
        es_log(world, undo);
    }
    if (was_spilled) es_cell_clear_spill(chunk, local, (size_t)column_id);
    chunk->values[offset] = value;
    return true;
}

bool es_world_get_exact(es_world_t *world, int64_t handle, int64_t column_id, es_exact_t *out_value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t local;
    size_t offset;
    if (!world || !out_value || !es_resolve(world->state, handle, &table, &row) || column_id < 0 || column_id >= table->columns) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    offset = es_value_offset(table, row, (size_t)column_id);
    if (es_cell_is_spilled(chunk, local, (size_t)column_id)) {
        es_rat_t *retained = NULL;
        if (!es_rat_retain(chunk->spilled_vals[offset], &retained)) return false;
        out_value->is_rat = true;
        out_value->i64 = 0;
        out_value->rat = retained;
        return true;
    }
    out_value->is_rat = false;
    out_value->i64 = (int64_t)chunk->values[offset];
    out_value->rat = NULL;
    return true;
}

bool es_world_set_exact(es_world_t *world, int64_t handle, int64_t column_id, es_exact_t value) {
    es_table_t *table;
    es_chunk_t *chunk;
    uint32_t row;
    size_t local;
    size_t offset;
    bool was_spilled;
    es_undo_t undo;
    es_rat_t *retained = NULL;
    if (!value.is_rat) return es_world_set_u64(world, handle, column_id, (uint64_t)value.i64);
    if (!world || !value.rat || !es_resolve(world->state, handle, &table, &row) || column_id < 0 || column_id >= table->columns) return false;
    if (world->transaction_count && !es_log_reserve(world)) return false;
    if (!es_world_unique(world)) return false;
    if (!es_resolve(world->state, handle, &table, &row)) return false;
    if (!es_table_unique_chunk(table, row / ES_ROWS_PER_CHUNK)) return false;
    chunk = es_row_chunk(table, row);
    local = row % ES_ROWS_PER_CHUNK;
    offset = es_value_offset(table, row, (size_t)column_id);
    was_spilled = es_cell_is_spilled(chunk, local, (size_t)column_id);
    if (!es_rat_retain(value.rat, &retained)) return false;
    if (world->transaction_count) {
        memset(&undo, 0, sizeof(undo));
        undo.kind = ES_UNDO_VALUE;
        undo.table_id = (int64_t)(((uint64_t)handle) >> 48);
        undo.row = row;
        undo.generation = chunk->generation[local];
        undo.column = column_id;
        undo.old_value = chunk->values[offset];
        undo.old_spilled = was_spilled;
        if (was_spilled && chunk->spilled_vals[offset]) {
            if (!es_rat_retain(chunk->spilled_vals[offset], &undo.old_rat)) {
                es_rat_destroy(retained);
                return false;
            }
        }
        es_log(world, undo);
    }
    if (!es_cell_set_spill(chunk, table->columns, local, (size_t)column_id, retained)) {
        es_rat_destroy(retained);
        return false;
    }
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
    memset(&undo, 0, sizeof(undo));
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
    if (!world->transaction_count) es_undo_clear(world, 0);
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
        size_t chunk_idx;
        if (!table || undo->row >= table->capacity) return false;
        chunk_idx = undo->row / ES_ROWS_PER_CHUNK;
        chunk = table->chunks[chunk_idx];
        local = undo->row % ES_ROWS_PER_CHUNK;
        if (undo->kind == ES_UNDO_VALUE) {
            if (undo->old_spilled) {
                es_rat_t *rat = undo->old_rat;
                undo->old_rat = NULL;
                if (!es_cell_set_spill(chunk, table->columns, local, (size_t)undo->column, rat)) {
                    es_rat_destroy(rat);
                    return false;
                }
            } else {
                es_cell_clear_spill(chunk, local, (size_t)undo->column);
                chunk->values[es_value_offset(table, undo->row, (size_t)undo->column)] = undo->old_value;
            }
        } else if (undo->kind == ES_UNDO_ADJECTIVE) {
            es_set_adjective_bit(chunk, undo->row, (size_t)undo->column, undo->old_value != 0);
        } else if (undo->kind == ES_UNDO_CREATE) {
            size_t col;
            size_t adj;
            for (col = 0; col < (size_t)table->columns; ++col) {
                es_cell_clear_spill(chunk, local, col);
                chunk->values[es_value_offset(table, undo->row, col)] = 0;
            }
            for (adj = 0; adj < table->adjective_count; ++adj) {
                es_set_adjective_bit(chunk, undo->row, adj, false);
            }
            if (chunk->alive[local]) table->live_count--;
            es_chunk_set_alive_bit(chunk, local, false);
            chunk->generation[local] = es_next_generation(chunk->generation[local]);
            if (chunk_idx < table->first_free_chunk) table->first_free_chunk = chunk_idx;
        } else if (undo->kind == ES_UNDO_REMOVE) {
            es_chunk_set_alive_bit(chunk, local, true);
            chunk->generation[local] = undo->generation;
            table->live_count++;
        }
        if (undo->old_rat) {
            es_rat_destroy(undo->old_rat);
            undo->old_rat = NULL;
        }
    }
    world->transaction_count--;
    if (!world->transaction_count) es_undo_clear(world, 0);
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
    es_undo_clear(world, 0);
    return true;
}

static bool es_cmp_ord(int op, int64_t ord) {
    if (op == ES_CMP_EQ) return ord == 0;
    if (op == ES_CMP_NE) return ord != 0;
    if (op == ES_CMP_LT) return ord < 0;
    if (op == ES_CMP_LE) return ord <= 0;
    if (op == ES_CMP_GT) return ord > 0;
    if (op == ES_CMP_GE) return ord >= 0;
    return false;
}

#if !defined(__ARM_NEON) && !defined(__ARM_NEON__) && !defined(__AVX2__)
static bool es_cmp_i64(int op, int64_t lhs, int64_t rhs) {
    if (op == ES_CMP_EQ) return lhs == rhs;
    if (op == ES_CMP_NE) return lhs != rhs;
    if (op == ES_CMP_LT) return lhs < rhs;
    if (op == ES_CMP_LE) return lhs <= rhs;
    if (op == ES_CMP_GT) return lhs > rhs;
    if (op == ES_CMP_GE) return lhs >= rhs;
    return false;
}
#endif

static uint64_t es_simd_cmp_word_i64(const int64_t *col64, int op, int64_t rhs) {
    uint64_t out = 0;
    size_t i;
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
    int64x2_t vr = vdupq_n_s64(rhs);
    for (i = 0; i < 64; i += 2) {
        int64x2_t v = vld1q_s64(col64 + i);
        uint64x2_t cmp;
        uint64_t lanes[2];
        if (op == ES_CMP_EQ) cmp = vceqq_s64(v, vr);
        else if (op == ES_CMP_NE) cmp = vreinterpretq_u64_u8(vmvnq_u8(vreinterpretq_u8_u64(vceqq_s64(v, vr))));
        else if (op == ES_CMP_LT) cmp = vcltq_s64(v, vr);
        else if (op == ES_CMP_LE) cmp = vcleq_s64(v, vr);
        else if (op == ES_CMP_GT) cmp = vcgtq_s64(v, vr);
        else cmp = vcgeq_s64(v, vr);
        vst1q_u64(lanes, cmp);
        if (lanes[0]) out |= UINT64_C(1) << i;
        if (lanes[1]) out |= UINT64_C(1) << (i + 1);
    }
#elif defined(__AVX2__)
    __m256i vr = _mm256_set1_epi64x(rhs);
    for (i = 0; i < 64; i += 4) {
        __m256i v = _mm256_loadu_si256((const __m256i *)(col64 + i));
        __m256i cmp;
        uint32_t m;
        if (op == ES_CMP_EQ) cmp = _mm256_cmpeq_epi64(v, vr);
        else if (op == ES_CMP_NE) cmp = _mm256_andnot_si256(_mm256_cmpeq_epi64(v, vr), _mm256_set1_epi64x(-1));
        else if (op == ES_CMP_GT) cmp = _mm256_cmpgt_epi64(v, vr);
        else if (op == ES_CMP_LT) cmp = _mm256_cmpgt_epi64(vr, v);
        else if (op == ES_CMP_GE) cmp = _mm256_andnot_si256(_mm256_cmpgt_epi64(vr, v), _mm256_set1_epi64x(-1));
        else cmp = _mm256_andnot_si256(_mm256_cmpgt_epi64(v, vr), _mm256_set1_epi64x(-1));
        m = (uint32_t)_mm256_movemask_pd(_mm256_castsi256_pd(cmp));
        out |= ((uint64_t)m) << i;
    }
#else
    for (i = 0; i < 64; ++i) {
        if (es_cmp_i64(op, col64[i], rhs)) out |= UINT64_C(1) << i;
    }
#endif
    return out;
}

static bool es_eval_word_mask(
    const es_table_t *table,
    const es_chunk_t *chunk,
    size_t word_index,
    const size_t *pos_idx,
    size_t pos_count,
    const size_t *neg_idx,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    uint64_t *out_mask)
{
    uint64_t mask = chunk->alive_bits[word_index];
    size_t i;
    for (i = 0; i < pos_count && mask; ++i) {
        mask &= chunk->adjectives[pos_idx[i] * ES_MARK_WORDS + word_index];
    }
    for (i = 0; i < neg_count && mask; ++i) {
        mask &= ~chunk->adjectives[neg_idx[i] * ES_MARK_WORDS + word_index];
    }
    if (!mask) {
        *out_mask = 0;
        return true;
    }
    for (i = 0; i < pred_count && mask; ++i) {
        const es_col_pred_t *p = &preds[i];
        size_t col = (size_t)p->column;
        size_t base_local = word_index * 64;
        if (p->column < 0 || p->column >= table->columns) return false;
        if (p->rhs_rat == NULL && !es_chunk_col_has_spills(chunk, col)) {
            const int64_t *col64 = (const int64_t *)&chunk->values[col * ES_ROWS_PER_CHUNK + base_local];
            mask &= es_simd_cmp_word_i64(col64, p->op, p->rhs_i64);
        } else {
            uint64_t rem = mask;
            uint64_t keep = 0;
            es_rat_t *rhs_owned = NULL;
            const es_rat_t *rhs = p->rhs_rat;
            if (!rhs) {
                if (!es_rat_create(p->rhs_i64, p->scale ? p->scale : 1, &rhs_owned)) return false;
                rhs = rhs_owned;
            }
            while (rem) {
                unsigned bit = es_ctz64(rem);
                size_t local = base_local + bit;
                size_t off = col * ES_ROWS_PER_CHUNK + local;
                int64_t ord = 0;
                bool ok;
                rem &= rem - 1;
                if (es_cell_is_spilled(chunk, local, col)) {
                    ok = es_rat_compare(chunk->spilled_vals[off], rhs, &ord);
                } else {
                    es_rat_t *lhs = NULL;
                    if (!es_rat_create((int64_t)chunk->values[off], p->scale ? p->scale : 1, &lhs)) {
                        es_rat_destroy(rhs_owned);
                        return false;
                    }
                    ok = es_rat_compare(lhs, rhs, &ord);
                    es_rat_destroy(lhs);
                }
                if (!ok) {
                    es_rat_destroy(rhs_owned);
                    return false;
                }
                if (es_cmp_ord(p->op, ord)) keep |= UINT64_C(1) << bit;
            }
            es_rat_destroy(rhs_owned);
            mask = keep;
        }
    }
    *out_mask = mask;
    return true;
}

static bool es_resolve_adj_indices(
    const es_table_t *table,
    const int64_t *ids,
    size_t count,
    size_t **out_idx)
{
    size_t i;
    size_t *arr = NULL;
    if (!count) {
        *out_idx = NULL;
        return true;
    }
    arr = malloc(count * sizeof(size_t));
    if (!arr) return false;
    for (i = 0; i < count; ++i) {
        size_t idx = es_adjective_index(table, ids[i]);
        if (idx == SIZE_MAX) {
            free(arr);
            return false;
        }
        arr[i] = idx;
    }
    *out_idx = arr;
    return true;
}

bool es_world_filter_handles(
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
    size_t *out_count)
{
    int64_t *buf = NULL;
    size_t count = 0;
    size_t cap = 0;
    size_t t;
    if (!world || !out_handles || !out_count) return false;
    *out_handles = NULL;
    *out_count = 0;
    for (t = 0; t < table_count; ++t) {
        es_table_t *table = es_find_table(world->state, table_ids[t]);
        size_t *pos_idx = NULL;
        size_t *neg_idx = NULL;
        size_t c;
        if (!table) continue;
        if (!es_resolve_adj_indices(table, pos_adjs, pos_count, &pos_idx) ||
            !es_resolve_adj_indices(table, neg_adjs, neg_count, &neg_idx)) {
            free(pos_idx);
            free(neg_idx);
            free(buf);
            return false;
        }
        for (c = 0; c < table->chunk_count; ++c) {
            const es_chunk_t *chunk = table->chunks[c];
            size_t w;
            for (w = 0; w < ES_MARK_WORDS; ++w) {
                uint64_t mask = 0;
                if (!es_eval_word_mask(table, chunk, w, pos_idx, pos_count, neg_idx, neg_count, preds, pred_count, &mask)) {
                    free(pos_idx);
                    free(neg_idx);
                    free(buf);
                    return false;
                }
                if (!mask) continue;
                if (!es_reserve((void **)&buf, &cap, count + es_popcount64(mask), sizeof(int64_t))) {
                    free(pos_idx);
                    free(neg_idx);
                    free(buf);
                    return false;
                }
                while (mask) {
                    unsigned bit = es_ctz64(mask);
                    size_t local = w * 64 + bit;
                    uint32_t row = (uint32_t)(c * ES_ROWS_PER_CHUNK + local);
                    mask &= mask - 1;
                    buf[count++] = es_make_handle(table->id, row, chunk->generation[local]);
                }
            }
        }
        free(pos_idx);
        free(neg_idx);
    }
    *out_handles = buf;
    *out_count = count;
    return true;
}

bool es_world_count_matching(
    es_world_t *world,
    const int64_t *table_ids,
    size_t table_count,
    const int64_t *pos_adjs,
    size_t pos_count,
    const int64_t *neg_adjs,
    size_t neg_count,
    const es_col_pred_t *preds,
    size_t pred_count,
    int64_t *out_count)
{
    int64_t total = 0;
    size_t t;
    if (!world || !out_count) return false;
    for (t = 0; t < table_count; ++t) {
        es_table_t *table = es_find_table(world->state, table_ids[t]);
        size_t *pos_idx = NULL;
        size_t *neg_idx = NULL;
        size_t c;
        if (!table) continue;
        if (!es_resolve_adj_indices(table, pos_adjs, pos_count, &pos_idx) ||
            !es_resolve_adj_indices(table, neg_adjs, neg_count, &neg_idx)) {
            free(pos_idx);
            free(neg_idx);
            return false;
        }
        for (c = 0; c < table->chunk_count; ++c) {
            const es_chunk_t *chunk = table->chunks[c];
            size_t w;
            for (w = 0; w < ES_MARK_WORDS; ++w) {
                uint64_t mask = 0;
                if (!es_eval_word_mask(table, chunk, w, pos_idx, pos_count, neg_idx, neg_count, preds, pred_count, &mask)) {
                    free(pos_idx);
                    free(neg_idx);
                    return false;
                }
                total += (int64_t)es_popcount64(mask);
            }
        }
        free(pos_idx);
        free(neg_idx);
    }
    *out_count = total;
    return true;
}

static bool es_flush_i64_to_rat(int64_t *acc_i64, int64_t scale, es_rat_t **acc_rat) {
    es_rat_t *term = NULL;
    es_rat_t *next = NULL;
    if (*acc_i64 == 0 && *acc_rat != NULL) return true;
    if (!es_rat_create(*acc_i64, scale ? scale : 1, &term)) return false;
    *acc_i64 = 0;
    if (*acc_rat == NULL) {
        *acc_rat = term;
        return true;
    }
    if (!es_rat_add(*acc_rat, term, &next)) {
        es_rat_destroy(term);
        return false;
    }
    es_rat_destroy(term);
    es_rat_destroy(*acc_rat);
    *acc_rat = next;
    return true;
}

static bool es_add_rat_into(es_rat_t **acc_rat, const es_rat_t *rhs) {
    es_rat_t *next = NULL;
    if (*acc_rat == NULL) return es_rat_retain(rhs, acc_rat);
    if (!es_rat_add(*acc_rat, rhs, &next)) return false;
    es_rat_destroy(*acc_rat);
    *acc_rat = next;
    return true;
}

static bool es_simd_sum_word_i64(const int64_t *col64, int64_t *out_sum) {
    size_t i;
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
    int64x2_t acc = vdupq_n_s64(0);
    uint64x2_t ovf = vdupq_n_u64(0);
    int64_t lanes[2];
    uint64_t olanes[2];
    for (i = 0; i < 64; i += 2) {
        int64x2_t v = vld1q_s64(col64 + i);
        int64x2_t next = vreinterpretq_s64_u64(vaddq_u64(vreinterpretq_u64_s64(acc), vreinterpretq_u64_s64(v)));
        int64x2_t signs = vandq_s64(veorq_s64(acc, next), veorq_s64(v, next));
        ovf = vorrq_u64(ovf, vcltq_s64(signs, vdupq_n_s64(0)));
        acc = next;
    }
    vst1q_u64(olanes, ovf);
    if (olanes[0] | olanes[1]) return false;
    vst1q_s64(lanes, acc);
    return es_add_i64(lanes[0], lanes[1], out_sum);
#elif defined(__AVX2__)
    int64_t sum = 0;
    __m256i acc = _mm256_setzero_si256();
    __m256i ovf = _mm256_setzero_si256();
    int64_t lanes[4];
    for (i = 0; i < 64; i += 4) {
        __m256i v = _mm256_loadu_si256((const __m256i *)(col64 + i));
        __m256i next = _mm256_add_epi64(acc, v);
        __m256i signs = _mm256_and_si256(_mm256_xor_si256(acc, next), _mm256_xor_si256(v, next));
        ovf = _mm256_or_si256(ovf, _mm256_cmpgt_epi64(_mm256_setzero_si256(), signs));
        acc = next;
    }
    if (_mm256_movemask_pd(_mm256_castsi256_pd(ovf))) return false;
    _mm256_storeu_si256((__m256i *)lanes, acc);
    if (!es_add_i64(lanes[0], lanes[1], &sum)) return false;
    if (!es_add_i64(sum, lanes[2], &sum)) return false;
    return es_add_i64(sum, lanes[3], out_sum);
#else
    int64_t sum = 0;
    for (i = 0; i < 64; ++i) {
        if (!es_add_i64(sum, col64[i], &sum)) return false;
    }
    *out_sum = sum;
    return true;
#endif
}

bool es_world_sum_column(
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
    es_exact_t *out_sum)
{
    int64_t acc_i64 = 0;
    es_rat_t *acc_rat = NULL;
    size_t t;
    if (!world || !out_sum) return false;
    for (t = 0; t < table_count; ++t) {
        es_table_t *table = es_find_table(world->state, table_ids[t]);
        size_t *pos_idx = NULL;
        size_t *neg_idx = NULL;
        size_t c;
        if (!table) continue;
        if (column_id < 0 || column_id >= table->columns) {
            es_rat_destroy(acc_rat);
            return false;
        }
        if (!es_resolve_adj_indices(table, pos_adjs, pos_count, &pos_idx) ||
            !es_resolve_adj_indices(table, neg_adjs, neg_count, &neg_idx)) {
            free(pos_idx);
            free(neg_idx);
            es_rat_destroy(acc_rat);
            return false;
        }
        for (c = 0; c < table->chunk_count; ++c) {
            const es_chunk_t *chunk = table->chunks[c];
            bool col_spilled = es_chunk_col_has_spills(chunk, (size_t)column_id);
            size_t w;
            for (w = 0; w < ES_MARK_WORDS; ++w) {
                uint64_t mask = 0;
                size_t base_local = w * 64;
                if (!es_eval_word_mask(table, chunk, w, pos_idx, pos_count, neg_idx, neg_count, preds, pred_count, &mask)) {
                    free(pos_idx);
                    free(neg_idx);
                    es_rat_destroy(acc_rat);
                    return false;
                }
                if (!mask) continue;
                if (!col_spilled && mask == ~UINT64_C(0)) {
                    const int64_t *col64 = (const int64_t *)&chunk->values[(size_t)column_id * ES_ROWS_PER_CHUNK + base_local];
                    int64_t wsum = 0;
                    if (es_simd_sum_word_i64(col64, &wsum) && es_add_i64(acc_i64, wsum, &acc_i64)) {
                        continue;
                    }
                }
                while (mask) {
                    unsigned bit = es_ctz64(mask);
                    size_t local = base_local + bit;
                    size_t off = (size_t)column_id * ES_ROWS_PER_CHUNK + local;
                    mask &= mask - 1;
                    if (col_spilled && es_cell_is_spilled(chunk, local, (size_t)column_id)) {
                        if (!es_flush_i64_to_rat(&acc_i64, scale, &acc_rat) ||
                            !es_add_rat_into(&acc_rat, chunk->spilled_vals[off])) {
                            free(pos_idx);
                            free(neg_idx);
                            es_rat_destroy(acc_rat);
                            return false;
                        }
                    } else {
                        int64_t v = (int64_t)chunk->values[off];
                        if (!es_add_i64(acc_i64, v, &acc_i64)) {
                            es_rat_t *vrat = NULL;
                            if (!es_flush_i64_to_rat(&acc_i64, scale, &acc_rat) ||
                                !es_rat_create(v, scale ? scale : 1, &vrat) ||
                                !es_add_rat_into(&acc_rat, vrat)) {
                                es_rat_destroy(vrat);
                                free(pos_idx);
                                free(neg_idx);
                                es_rat_destroy(acc_rat);
                                return false;
                            }
                            es_rat_destroy(vrat);
                        }
                    }
                }
            }
        }
        free(pos_idx);
        free(neg_idx);
    }
    if (acc_rat != NULL) {
        if (acc_i64 != 0 && !es_flush_i64_to_rat(&acc_i64, scale, &acc_rat)) {
            es_rat_destroy(acc_rat);
            return false;
        }
        out_sum->is_rat = true;
        out_sum->i64 = 0;
        out_sum->rat = acc_rat;
    } else {
        out_sum->is_rat = false;
        out_sum->i64 = acc_i64;
        out_sum->rat = NULL;
    }
    return true;
}

static bool es_bound_holds_i64(int64_t val, bool has_min, int64_t min_val, bool min_strict, bool has_max, int64_t max_val, bool max_strict) {
    if (has_min && (min_strict ? val <= min_val : val < min_val)) return false;
    if (has_max && (max_strict ? val >= max_val : val > max_val)) return false;
    return true;
}

static bool es_bound_holds_rat(const es_rat_t *val, int64_t scale, bool has_min, int64_t min_val, bool min_strict, bool has_max, int64_t max_val, bool max_strict, bool *out_ok) {
    int64_t ord = 0;
    if (has_min) {
        es_rat_t *bound = NULL;
        if (!es_rat_create(min_val, scale ? scale : 1, &bound)) return false;
        if (!es_rat_compare(val, bound, &ord)) {
            es_rat_destroy(bound);
            return false;
        }
        es_rat_destroy(bound);
        if (min_strict ? ord <= 0 : ord < 0) {
            *out_ok = false;
            return true;
        }
    }
    if (has_max) {
        es_rat_t *bound = NULL;
        if (!es_rat_create(max_val, scale ? scale : 1, &bound)) return false;
        if (!es_rat_compare(val, bound, &ord)) {
            es_rat_destroy(bound);
            return false;
        }
        es_rat_destroy(bound);
        if (max_strict ? ord >= 0 : ord > 0) {
            *out_ok = false;
            return true;
        }
    }
    *out_ok = true;
    return true;
}

static bool es_simd_add_word_checked(
    int64_t *col64,
    int64_t delta,
    bool has_min,
    int64_t min_val,
    bool min_strict,
    bool has_max,
    int64_t max_val,
    bool max_strict)
{
    size_t i;
#if defined(__ARM_NEON) || defined(__ARM_NEON__)
    int64x2_t vd = vdupq_n_s64(delta);
    int64x2_t vmin = vdupq_n_s64(min_val);
    int64x2_t vmax = vdupq_n_s64(max_val);
    uint64x2_t bad = vdupq_n_u64(0);
    uint64_t blanes[2];
    for (i = 0; i < 64; i += 2) {
        int64x2_t a = vld1q_s64(col64 + i);
        int64x2_t sum = vreinterpretq_s64_u64(vaddq_u64(vreinterpretq_u64_s64(a), vreinterpretq_u64_s64(vd)));
        int64x2_t signs = vandq_s64(veorq_s64(a, sum), veorq_s64(vd, sum));
        bad = vorrq_u64(bad, vcltq_s64(signs, vdupq_n_s64(0)));
        if (has_min) bad = vorrq_u64(bad, min_strict ? vcleq_s64(sum, vmin) : vcltq_s64(sum, vmin));
        if (has_max) bad = vorrq_u64(bad, max_strict ? vcgeq_s64(sum, vmax) : vcgtq_s64(sum, vmax));
    }
    vst1q_u64(blanes, bad);
    if (blanes[0] | blanes[1]) return false;
    for (i = 0; i < 64; i += 2) {
        int64x2_t a = vld1q_s64(col64 + i);
        int64x2_t sum = vreinterpretq_s64_u64(vaddq_u64(vreinterpretq_u64_s64(a), vreinterpretq_u64_s64(vd)));
        vst1q_s64(col64 + i, sum);
    }
    return true;
#elif defined(__AVX2__)
    __m256i vd = _mm256_set1_epi64x(delta);
    __m256i vmin = _mm256_set1_epi64x(min_val);
    __m256i vmax = _mm256_set1_epi64x(max_val);
    __m256i bad = _mm256_setzero_si256();
    for (i = 0; i < 64; i += 4) {
        __m256i a = _mm256_loadu_si256((const __m256i *)(col64 + i));
        __m256i sum = _mm256_add_epi64(a, vd);
        __m256i signs = _mm256_and_si256(_mm256_xor_si256(a, sum), _mm256_xor_si256(vd, sum));
        bad = _mm256_or_si256(bad, _mm256_cmpgt_epi64(_mm256_setzero_si256(), signs));
        if (has_min) {
            __m256i low = min_strict ? _mm256_andnot_si256(_mm256_cmpgt_epi64(sum, vmin), _mm256_set1_epi64x(-1))
                                     : _mm256_cmpgt_epi64(vmin, sum);
            bad = _mm256_or_si256(bad, low);
        }
        if (has_max) {
            __m256i high = max_strict ? _mm256_andnot_si256(_mm256_cmpgt_epi64(vmax, sum), _mm256_set1_epi64x(-1))
                                      : _mm256_cmpgt_epi64(sum, vmax);
            bad = _mm256_or_si256(bad, high);
        }
    }
    if (_mm256_movemask_pd(_mm256_castsi256_pd(bad))) return false;
    for (i = 0; i < 64; i += 4) {
        __m256i a = _mm256_loadu_si256((const __m256i *)(col64 + i));
        _mm256_storeu_si256((__m256i *)(col64 + i), _mm256_add_epi64(a, vd));
    }
    return true;
#else
    for (i = 0; i < 64; ++i) {
        int64_t s = 0;
        if (!es_add_i64(col64[i], delta, &s)) return false;
        if (!es_bound_holds_i64(s, has_min, min_val, min_strict, has_max, max_val, max_strict)) return false;
    }
    for (i = 0; i < 64; ++i) col64[i] += delta;
    return true;
#endif
}

int es_world_add_column_checked(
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
    int64_t *out_failed_handle)
{
    size_t t;
    if (!world) return -1;
    if (out_failed_handle) *out_failed_handle = 0;
    if (!es_world_unique(world)) return -1;
    for (t = 0; t < table_count; ++t) {
        es_table_t *table = es_find_table(world->state, table_ids[t]);
        size_t *pos_idx = NULL;
        size_t *neg_idx = NULL;
        size_t c;
        if (!table) continue;
        if (column_id < 0 || column_id >= table->columns) return -1;
        if (!es_resolve_adj_indices(table, pos_adjs, pos_count, &pos_idx) ||
            !es_resolve_adj_indices(table, neg_adjs, neg_count, &neg_idx)) {
            free(pos_idx);
            free(neg_idx);
            return -1;
        }
        for (c = 0; c < table->chunk_count; ++c) {
            es_chunk_t *chunk = table->chunks[c];
            size_t w;
            bool detached = false;
            for (w = 0; w < ES_MARK_WORDS; ++w) {
                uint64_t mask = 0;
                size_t base_local = w * 64;
                if (!es_eval_word_mask(table, chunk, w, pos_idx, pos_count, neg_idx, neg_count, preds, pred_count, &mask)) {
                    free(pos_idx);
                    free(neg_idx);
                    return -1;
                }
                if (!mask) continue;
                if (!detached) {
                    if (!es_table_unique_chunk(table, c)) {
                        free(pos_idx);
                        free(neg_idx);
                        return -1;
                    }
                    chunk = table->chunks[c];
                    detached = true;
                }
                if (!world->transaction_count && !delta.is_rat && !es_chunk_col_has_spills(chunk, (size_t)column_id) && mask == ~UINT64_C(0)) {
                    int64_t *col64 = (int64_t *)&chunk->values[(size_t)column_id * ES_ROWS_PER_CHUNK + base_local];
                    if (es_simd_add_word_checked(col64, delta.i64, has_min, min_val, min_strict, has_max, max_val, max_strict)) {
                        continue;
                    }
                }
                while (mask) {
                    unsigned bit = es_ctz64(mask);
                    size_t local = base_local + bit;
                    uint32_t row = (uint32_t)(c * ES_ROWS_PER_CHUNK + local);
                    size_t off = (size_t)column_id * ES_ROWS_PER_CHUNK + local;
                    bool sp = es_cell_is_spilled(chunk, local, (size_t)column_id);
                    mask &= mask - 1;
                    if (!delta.is_rat && !sp) {
                        int64_t old_v = (int64_t)chunk->values[off];
                        int64_t new_v = 0;
                        if (es_add_i64(old_v, delta.i64, &new_v)) {
                            if (!es_bound_holds_i64(new_v, has_min, min_val, min_strict, has_max, max_val, max_strict)) {
                                if (out_failed_handle) *out_failed_handle = es_make_handle(table->id, row, chunk->generation[local]);
                                free(pos_idx);
                                free(neg_idx);
                                return 0;
                            }
                            if (world->transaction_count) {
                                es_undo_t undo;
                                if (!es_log_reserve(world)) {
                                    free(pos_idx);
                                    free(neg_idx);
                                    return -1;
                                }
                                memset(&undo, 0, sizeof(undo));
                                undo.kind = ES_UNDO_VALUE;
                                undo.table_id = table->id;
                                undo.row = row;
                                undo.generation = chunk->generation[local];
                                undo.column = column_id;
                                undo.old_value = (uint64_t)old_v;
                                es_log(world, undo);
                            }
                            chunk->values[off] = (uint64_t)new_v;
                            continue;
                        }
                    }
                    {
                        es_rat_t *lhs = NULL;
                        es_rat_t *rhs = NULL;
                        es_rat_t *sum = NULL;
                        bool holds = true;
                        bool ok = true;
                        if (sp) ok = es_rat_retain(chunk->spilled_vals[off], &lhs);
                        else ok = es_rat_create((int64_t)chunk->values[off], scale ? scale : 1, &lhs);
                        if (ok) {
                            if (delta.is_rat) ok = es_rat_retain(delta.rat, &rhs);
                            else ok = es_rat_create(delta.i64, scale ? scale : 1, &rhs);
                        }
                        if (ok) ok = es_rat_add(lhs, rhs, &sum);
                        es_rat_destroy(lhs);
                        es_rat_destroy(rhs);
                        if (!ok) {
                            es_rat_destroy(sum);
                            free(pos_idx);
                            free(neg_idx);
                            return -1;
                        }
                        if (!es_bound_holds_rat(sum, scale, has_min, min_val, min_strict, has_max, max_val, max_strict, &holds)) {
                            es_rat_destroy(sum);
                            free(pos_idx);
                            free(neg_idx);
                            return -1;
                        }
                        if (!holds) {
                            es_rat_destroy(sum);
                            if (out_failed_handle) *out_failed_handle = es_make_handle(table->id, row, chunk->generation[local]);
                            free(pos_idx);
                            free(neg_idx);
                            return 0;
                        }
                        if (world->transaction_count) {
                            es_undo_t undo;
                            if (!es_log_reserve(world)) {
                                es_rat_destroy(sum);
                                free(pos_idx);
                                free(neg_idx);
                                return -1;
                            }
                            memset(&undo, 0, sizeof(undo));
                            undo.kind = ES_UNDO_VALUE;
                            undo.table_id = table->id;
                            undo.row = row;
                            undo.generation = chunk->generation[local];
                            undo.column = column_id;
                            undo.old_value = chunk->values[off];
                            undo.old_spilled = sp;
                            if (sp && chunk->spilled_vals[off]) {
                                if (!es_rat_retain(chunk->spilled_vals[off], &undo.old_rat)) {
                                    es_rat_destroy(sum);
                                    free(pos_idx);
                                    free(neg_idx);
                                    return -1;
                                }
                            }
                            es_log(world, undo);
                        }
                        if (!es_cell_set_spill(chunk, table->columns, local, (size_t)column_id, sum)) {
                            es_rat_destroy(sum);
                            free(pos_idx);
                            free(neg_idx);
                            return -1;
                        }
                    }
                }
            }
        }
        free(pos_idx);
        free(neg_idx);
    }
    return 1;
}
