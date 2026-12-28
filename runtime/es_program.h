#ifndef ES_PROGRAM_H
#define ES_PROGRAM_H

#include <setjmp.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define ES_STRAND_SUPPORT 1

enum { ES_NOTHING, ES_BOOL, ES_NUMBER, ES_BIG, ES_TEXT, ES_LIST, ES_SET, ES_MAP, ES_RECORD, ES_CHOICE, ES_THING };

enum { ES_T_RULE, ES_T_ZERO, ES_T_COUNT, ES_T_MISSING_ITEM, ES_T_REMOVED, ES_T_DEPTH, ES_T_LOOP, ES_T_ANSWER,
       ES_T_FAIL, ES_T_ROUNDING, ES_T_EXAMPLE, ES_T_KEEP_ROUNDS, ES_T_TIME, ES_T_TIMEOUT, ES_T_INTERRUPTION,
       ES_T_STUCK, ES_T_STRANDS, ES_T_COUNTED };

typedef struct es_object es_object;

typedef struct {
    uint8_t tag;
    uint32_t den;
    union { int64_t num; es_object *object; } u;
} esv;

struct es_object {
    uint32_t held;
    uint8_t tag;
    uint8_t pooled;
    uint32_t kind;
    size_t count;
};

typedef struct { es_object head; char bytes[]; } es_text_object;
typedef struct { es_object head; esv items[]; } es_items;
typedef struct {
    es_object head;
    esv name;
    uint64_t marks;
    uint32_t serial;
    bool removed;
    const short *field_order;
    esv fields[];
} es_thing;

typedef struct { esv *items; size_t count, capacity; } es_group;

typedef struct { const char *head, *place, *after; int number; } es_line_text;
typedef struct { const char *kind, *rule; } es_teaching;

typedef struct {
    esv message, hint;
    int line, teach, own, trace[5], traces;
    const char *problem;
    bool recoverable;
    void *limit_owner;
    bool written;
} es_problem;

typedef struct es_frame {
    struct es_frame *before;
    esv *locals;
    int count, call_line, line, depth;
    size_t pool;
} es_frame;

typedef struct es_attempt {
    jmp_buf place;
    struct es_attempt *before;
    es_frame *frame;
    size_t pool, undo, rx_mark, hold_adds, hold_floor;
    void *hold;
    int line, depth;
    bool keeps;
} es_attempt;

extern const es_line_text es_lines[];
extern const es_teaching es_teachings[];
extern const int es_kind_count;
extern const short *const es_kind_ancestors[];
extern const char *const es_kind_words[];
extern const char *const es_field_names[];
extern const signed char *const es_kind_fields[];
extern const unsigned char es_field_flags[];
extern const int es_field_count;
extern int (*const es_kind_rules[])(esv thing);
extern const char *const es_rule_texts[];

typedef struct {
    const char *owner;
    const char *field;
    unsigned char set;
    const char *shape;
} es_held_field;
extern const es_held_field es_held_fields[];
extern const char *const es_shapes[];

extern es_group es_groups[];
extern int64_t es_made[];
extern int es_line;
extern size_t es_pool_count;
extern es_frame *es_top_frame;
extern es_attempt *es_top_attempt;
extern es_problem es_now;
extern void (*es_hook_create)(esv thing);
extern void (*es_hook_change)(esv thing, int field, esv value);
extern void (*es_hook_try)(es_attempt *attempt);
extern void (*es_hook_tried)(es_attempt *attempt);
extern void (*es_hook_failed)(es_attempt *attempt);
enum { ES_TRY_BEGUN, ES_TRY_DONE, ES_TRY_FAILED };
extern void (*es_hook_hold)(es_attempt *attempt, int step);
extern bool (*es_hook_say)(esv text, bool to_error);
extern void (*es_hook_settle)(void);
extern void (*es_hook_keep)(void);
extern void (*es_hook_end)(int status);

typedef struct {
    es_frame *top_frame;
    es_attempt *top_attempt;
    es_object **pool;
    size_t pool_count, pool_capacity;
    void *undo;
    size_t undo_count, undo_capacity;
    int undoing, depth, line;
    es_problem now;
} es_strand_ctx;

void es_strand_save(es_strand_ctx *ctx);
void es_strand_load(const es_strand_ctx *ctx);
void es_strand_ctx_free(es_strand_ctx *ctx);

void es_drain(size_t mark);
void es_release_object(es_object *object);
esv es_arithmetic(esv left, esv right, char operation);
int es_compare_slow(esv left, esv right);
bool es_equal(esv left, esv right);

static inline esv es_int(int64_t value) { esv out = {ES_NUMBER, 1, {value}}; return out; }
static inline esv es_ratio(int64_t value, uint32_t den) { esv out = {ES_NUMBER, den, {value}}; return out; }
static inline esv es_bool(bool value) { esv out = {ES_BOOL, 0, {value}}; return out; }
static inline esv es_nothing(void) { esv out = {ES_NOTHING, 0, {0}}; return out; }
static inline bool es_true(esv value) { return value.u.num != 0; }
static inline bool es_boxed(esv value) { return value.tag > ES_NUMBER; }
static inline esv es_hold(esv value) { if (es_boxed(value)) value.u.object->held++; return value; }

static inline void es_let_go(esv value) {
    if (es_boxed(value) && --value.u.object->held == 0 && !value.u.object->pooled) es_release_object(value.u.object);
}

static inline void es_set(esv *place, esv value) { esv old = *place; *place = es_hold(value); es_let_go(old); }
static inline void es_tidy(size_t mark) { if (es_pool_count > mark) es_drain(mark); }

static inline bool es_whole_pair(esv a, esv b) {
    return a.tag == ES_NUMBER && b.tag == ES_NUMBER && a.den == 1 && b.den == 1;
}

static inline esv es_add(esv a, esv b) {
    int64_t out;
    if (es_whole_pair(a, b) && !__builtin_add_overflow(a.u.num, b.u.num, &out)) return es_int(out);
    return es_arithmetic(a, b, '+');
}

static inline esv es_subtract(esv a, esv b) {
    int64_t out;
    if (es_whole_pair(a, b) && !__builtin_sub_overflow(a.u.num, b.u.num, &out)) return es_int(out);
    return es_arithmetic(a, b, '-');
}

static inline esv es_multiply(esv a, esv b) {
    int64_t out;
    if (es_whole_pair(a, b) && !__builtin_mul_overflow(a.u.num, b.u.num, &out)) return es_int(out);
    return es_arithmetic(a, b, '*');
}

static inline int es_compare(esv a, esv b) {
    if (es_whole_pair(a, b)) return a.u.num < b.u.num ? -1 : a.u.num > b.u.num;
    return es_compare_slow(a, b);
}

static inline es_thing *es_thing_of(esv value) { return (es_thing *)value.u.object; }

esv es_written(const char *above, const char *below);
esv es_divide(esv left, esv right, const char *hint);
esv es_remainder(esv value, esv divisor);
esv es_negative(esv value);
esv es_absolute(esv value);
esv es_clamped(esv value, esv low, esv high, char type);
esv es_floor(esv value);
esv es_rounded(esv value, esv step, char how);
bool es_is_whole(esv value);

esv es_text(const char *bytes, size_t length);
esv es_words(const char *text);
esv es_join(const esv *parts, int count);
esv es_joined(esv list, esv between, char type);
esv es_show(esv value, char type);
const char *es_held_shape(esv owner, esv field, unsigned char set);
esv es_show_held(esv value, const char *shape);
esv es_text_length(esv text);
esv es_word_count(esv text);
esv es_text_trim(esv text);
esv es_text_slice(esv text, esv low, esv high);
esv es_text_end(esv text, esv count, bool first, const char *shown);
bool es_text_test(esv text, esv part, char how);
void es_say(esv text, bool to_error);

esv es_list(const esv *items, size_t count);
esv es_set_of(const esv *items, size_t count);
esv es_as_set(esv list);
esv es_map(void);
esv es_record(int kind, const esv *fields, size_t count);
esv es_record_field(esv record, int at);
esv es_record_copy(esv record, const int *places, const esv *values, int count);
size_t es_size(esv collection);
esv es_item(esv collection, size_t at);
bool es_in(esv needle, esv collection);
esv es_map_get(esv map, esv key);
esv es_item_at(esv list, esv place);
esv es_list_add(esv list, esv value);
bool es_list_grow(esv *place, esv value);
esv es_list_set(esv list, esv place, esv value, const char *shown);
esv es_list_without(esv list, esv value);
esv es_list_without_place(esv list, esv place, const char *shown);
esv es_list_without_end(esv list, bool last, const char *shown);
esv es_set_add(esv set, esv value);
esv es_set_without(esv set, esv value);
esv es_map_set(esv map, esv key, esv value);
esv es_map_without(esv map, esv key);
esv es_group_list(int kind);
esv es_list_room(size_t room);
void es_list_push(esv list, esv value);

esv es_new_name(int kind, const char *word);
esv es_create(int kind, esv name, const esv *fields, int count, uint64_t marks);
esv es_set_field_order(esv thing, const short *order);
void es_change(esv thing, int field, esv value, char type, bool secret);
void es_state_rule(int kind, int rule, bool *stated, bool (*holds)(esv thing), int field, char type, bool secret);
void es_remove_thing(esv thing);
void es_remove_thing_skip(esv thing, es_object *const *skip, size_t skip_count);
esv es_alive(esv thing);
esv *es_field(esv thing, int field);
bool es_is_kind(esv thing, int kind);
bool es_marked(esv thing, int mark);
void es_mark(esv thing, int mark, bool on);
void es_write(esv *place, esv value);
void es_write_local(esv *place, esv value);

void es_enter(es_frame *frame, esv *locals, int count, int call_line, bool deeper);
void es_leave(es_frame *frame);
esv es_leave_with(es_frame *frame, esv answer);
esv es_keep(size_t mark, esv value);
void es_deeper(int limit, const char *said, const char *hint);

void es_try(es_attempt *attempt, bool keeps);
void es_tried(es_attempt *attempt);
void es_failed(es_attempt *attempt);
_Noreturn void es_fail(esv message, esv hint, int teach, bool recoverable);
_Noreturn void es_fail_as(esv message, const char *problem, int own);
_Noreturn void es_fail_written(esv message, const char *kind, int own);
_Noreturn void es_fail_again(esv message, esv hint, const es_problem *before);
_Noreturn void es_raise(const es_problem *problem, esv message, esv hint);
_Noreturn void es_raise_now(void);
_Noreturn void es_end(int status);
_Noreturn void es_end_with(esv status);
int64_t es_times(esv count);
void es_examples(void);

void es_keep_private(const char *sentences, const char *names);
void es_said_lines(const char *numbers);
int es_start(void (*program)(void));

#endif
