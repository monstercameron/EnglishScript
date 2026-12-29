#include "es_program.h"
#include "es_program_choices.h"
#include "es_program_units.h"
#include "es_rat.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if defined(_WIN32)
#include <fcntl.h>
#include <io.h>
#endif

typedef __int128 wide;
typedef unsigned __int128 uwide;

typedef struct { es_object head; es_rat_t *value; } es_big_object;

enum { UNDO_VALUE, UNDO_MARKS, UNDO_JOIN, UNDO_REMOVE, UNDO_NUMBER, UNDO_FLAG };

typedef struct {
    int what;
    void *place;
    es_frame *frame;
    esv old;
    int64_t number;
} es_undo;

size_t es_pool_count;
es_frame *es_top_frame;
es_attempt *es_top_attempt;
es_problem es_now;
int es_line;
void (*es_hook_create)(esv thing);
void (*es_hook_change)(esv thing, int field, esv value);
void (*es_hook_try)(es_attempt *attempt);
void (*es_hook_tried)(es_attempt *attempt);
void (*es_hook_failed)(es_attempt *attempt);
void (*es_hook_hold)(es_attempt *attempt, int step);
bool (*es_hook_say)(esv text, bool to_error);
void (*es_hook_settle)(void);
void (*es_hook_keep)(void);
void (*es_hook_end)(int status);

static es_object **pool;
static size_t pool_capacity;
static es_undo *undo;
static size_t undo_count, undo_capacity;
static int *group_order;
static int64_t group_order_count;
static size_t group_order_capacity;
static int undoing, depth, examples;
static uint32_t serial;

static _Noreturn void out_of_memory(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static void *memory(size_t size) {
    void *out = calloc(1, size);
    if (!out) out_of_memory();
    return out;
}

static void *more_memory(void *old, size_t size) {
    void *out = realloc(old, size);
    if (!out) out_of_memory();
    return out;
}

static esv boxed(es_object *object) {
    esv out = {object->tag, 0, {0}};
    out.u.object = object;
    return out;
}

static es_object *new_object(uint8_t tag, size_t size, size_t count) {
    es_object *object = memory(size);
    object->tag = tag;
    object->count = count;
    object->pooled = 1;
    if (es_pool_count == pool_capacity) {
        pool_capacity = pool_capacity ? pool_capacity * 2 : 256;
        pool = more_memory(pool, pool_capacity * sizeof *pool);
    }
    pool[es_pool_count++] = object;
    return object;
}

static es_items *new_items(uint8_t tag, size_t count) {
    return (es_items *)new_object(tag, sizeof(es_items) + count * sizeof(esv), count);
}

static esv *items_of(esv value) { return ((es_items *)value.u.object)->items; }

void es_release_object(es_object *object) {
    if (object->tag == ES_THING) {
        es_thing *thing = (es_thing *)object;
        es_let_go(thing->name);
        for (size_t at = 0; at < object->count; at++) es_let_go(thing->fields[at]);
        free(thing);
        return;
    }
    if (object->tag == ES_BIG) es_rat_destroy(((es_big_object *)object)->value);
    if (object->tag >= ES_LIST) {
        esv *items = ((es_items *)object)->items;
        for (size_t at = 0; at < object->count; at++) es_let_go(items[at]);
    }
    free(object);
}

void es_drain(size_t mark) {
    while (es_pool_count > mark) {
        es_object *object = pool[--es_pool_count];
        object->pooled = 0;
        if (!object->held) es_release_object(object);
    }
}

esv es_keep(size_t mark, esv value) {
    es_hold(value);
    es_tidy(mark);
    if (es_boxed(value)) {
        es_object *object = value.u.object;
        object->held--;
        if (!object->pooled) {
            object->pooled = 1;
            if (es_pool_count == pool_capacity) {
                pool_capacity = pool_capacity ? pool_capacity * 2 : 256;
                pool = more_memory(pool, pool_capacity * sizeof *pool);
            }
            pool[es_pool_count++] = object;
        }
    }
    return value;
}

static uwide common(uwide a, uwide b) {
    while (b) {
        if (!(a >> 64) && !(b >> 64)) {
            uint64_t x = (uint64_t)a, y = (uint64_t)b;
            while (y) {
                uint64_t rest = x % y;
                x = y;
                y = rest;
            }
            return x;
        }
        uwide rest = a % b;
        a = b;
        b = rest;
    }
    return a;
}

static bool small_ratio(wide num, uwide den, esv *out) {
    uwide size = num < 0 ? -(uwide)num : (uwide)num;
    uwide shared = common(size, den);
    size /= shared;
    den /= shared;
    if (den > UINT32_MAX || size > (uwide)INT64_MAX) return false;
    *out = es_ratio(num < 0 ? -(int64_t)size : (int64_t)size, (uint32_t)den);
    return true;
}

static es_rat_t *as_big(esv value) {
    es_rat_t *out = NULL;
    bool ok = value.tag == ES_BIG ? es_rat_retain(((es_big_object *)value.u.object)->value, &out)
                                  : es_rat_create(value.u.num, value.den, &out);
    if (!ok) out_of_memory();
    return out;
}

static esv from_big(es_rat_t *value) {
    int64_t num, den;
    if (es_rat_small(value, &num, &den) && den <= UINT32_MAX) {
        es_rat_destroy(value);
        return es_ratio(num, (uint32_t)den);
    }
    es_big_object *object = (es_big_object *)new_object(ES_BIG, sizeof(es_big_object), 0);
    object->value = value;
    return boxed(&object->head);
}

esv es_arithmetic(esv a, esv b, char operation) {
    esv out;
    if (a.tag == ES_NUMBER && b.tag == ES_NUMBER) {
        wide left = (wide)a.u.num, right = (wide)b.u.num;
        bool done = false;
        if (operation == '*') done = small_ratio(left * right, (uwide)a.den * b.den, &out);
        else if (operation == '/') {
            wide den = right * a.den;
            done = small_ratio(right < 0 ? -(left * b.den) : left * b.den, den < 0 ? -(uwide)den : (uwide)den, &out);
        } else {
            left *= b.den;
            right *= a.den;
            done = small_ratio(operation == '+' ? left + right : left - right, (uwide)a.den * b.den, &out);
        }
        if (done) return out;
    }
    es_rat_t *left = as_big(a), *right = as_big(b), *result = NULL;
    bool ok = operation == '+' ? es_rat_add(left, right, &result) : operation == '-' ? es_rat_subtract(left, right, &result)
            : operation == '*' ? es_rat_multiply(left, right, &result) : es_rat_divide(left, right, &result);
    es_rat_destroy(left);
    es_rat_destroy(right);
    if (!ok) out_of_memory();
    return from_big(result);
}

int es_compare_slow(esv a, esv b) {
    if (a.tag == ES_NUMBER && b.tag == ES_NUMBER) {
        wide left = (wide)a.u.num * b.den, right = (wide)b.u.num * a.den;
        return left < right ? -1 : left > right;
    }
    es_rat_t *left = as_big(a), *right = as_big(b);
    int64_t order = 0;
    if (!es_rat_compare(left, right, &order)) out_of_memory();
    es_rat_destroy(left);
    es_rat_destroy(right);
    return (int)order;
}

static bool is_zero(esv value) { return value.tag == ES_NUMBER && value.u.num == 0; }

static esv read_digits(const char *digits) {
    bool minus = *digits == '-';
    esv value = es_int(0);
    for (digits += minus; *digits; digits++) value = es_add(es_multiply(value, es_int(10)), es_int(*digits - '0'));
    return minus ? es_negative(value) : value;
}

esv es_written(const char *above, const char *below) { return es_arithmetic(read_digits(above), read_digits(below), '/'); }

esv es_divide(esv left, esv right, const char *hint) {
    if (is_zero(right)) es_fail(es_words("I can't divide by zero."), hint ? es_words(hint) : es_nothing(), ES_T_ZERO, true);
    return es_arithmetic(left, right, '/');
}

esv es_floor(esv value) {
    if (value.tag == ES_NUMBER) {
        int64_t whole = value.u.num / (int64_t)value.den;
        return es_int(value.u.num % (int64_t)value.den < 0 ? whole - 1 : whole);
    }
    es_rat_t *big = as_big(value), *whole = NULL;
    if (!es_rat_floor(big, &whole)) out_of_memory();
    es_rat_destroy(big);
    return from_big(whole);
}

esv es_remainder(esv value, esv divisor) {
    if (is_zero(divisor))
        es_fail(es_words("I can't divide by zero, so there is no remainder."), es_nothing(), ES_T_ZERO, true);
    return es_subtract(value, es_multiply(divisor, es_floor(es_arithmetic(value, divisor, '/'))));
}

esv es_negative(esv value) { return es_subtract(es_int(0), value); }
esv es_absolute(esv value) { return es_compare(value, es_int(0)) < 0 ? es_negative(value) : value; }

bool es_is_whole(esv value) { return value.tag == ES_NUMBER ? value.den == 1 : es_equal(value, es_floor(value)); }

static esv nearest(esv value) {
    esv size = es_floor(es_add(es_absolute(value), es_ratio(1, 2)));
    return es_compare(value, es_int(0)) < 0 ? es_negative(size) : size;
}

esv es_rounded(esv value, esv step, char how) {
    if (es_compare(step, es_int(0)) <= 0) {
        esv parts[] = {es_words("A value is rounded to the nearest step of more than nothing, not "), es_show(step, 'n'), es_words(".")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_ROUNDING, true);
    }
    esv count = es_arithmetic(value, step, '/');
    esv whole = how == 'u' ? es_negative(es_floor(es_negative(count))) : how == 'd' ? es_floor(count) : nearest(count);
    return es_multiply(whole, step);
}

esv es_clamped(esv value, esv low, esv high, char type) {
    if (es_compare(low, high) > 0) {
        esv parts[] = {es_words("The lower bound ("), es_show(low, type), es_words(") is more than the upper bound ("), es_show(high, type), es_words(").")};
        es_fail(es_join(parts, 5), es_nothing(), ES_T_ROUNDING, true);
    }
    return es_compare(value, low) < 0 ? low : es_compare(value, high) > 0 ? high : value;
}

esv es_text(const char *bytes, size_t length) {
    es_text_object *object = (es_text_object *)new_object(ES_TEXT, sizeof(es_text_object) + length + 1, length);
    memcpy(object->bytes, bytes, length);
    return boxed(&object->head);
}

esv es_words(const char *text) { return es_text(text, strlen(text)); }

static const char *bytes_of(esv text) { return ((es_text_object *)text.u.object)->bytes; }

esv es_join(const esv *parts, int count) {
    size_t length = 0;
    for (int at = 0; at < count; at++) length += parts[at].u.object->count;
    es_text_object *object = (es_text_object *)new_object(ES_TEXT, sizeof(es_text_object) + length + 1, length);
    char *to = object->bytes;
    for (int at = 0; at < count; at++) {
        memcpy(to, bytes_of(parts[at]), parts[at].u.object->count);
        to += parts[at].u.object->count;
    }
    return boxed(&object->head);
}

esv es_joined(esv list, esv between, char type) {
    size_t count = es_size(list);
    if (!count) return es_text("", 0);
    esv *parts = malloc((2 * count - 1) * sizeof(esv));
    if (!parts) out_of_memory();
    for (size_t at = 0; at < count; at++) {
        if (at) parts[2 * at - 1] = between;
        parts[2 * at] = es_show(es_item(list, at), type);
    }
    esv text = es_join(parts, (int)(2 * count - 1));
    free(parts);
    return text;
}

static esv show_whole(esv value) {
    if (value.tag == ES_NUMBER) {
        char digits[32], text[48];
        uint64_t size = value.u.num < 0 ? -(uint64_t)value.u.num : (uint64_t)value.u.num;
        int count = snprintf(digits, sizeof digits, "%llu", (unsigned long long)size), at = 0;
        if (value.u.num < 0) text[at++] = '-';
        for (int i = 0; i < count; i++) {
            if (i && (count - i) % 3 == 0) text[at++] = ',';
            text[at++] = digits[i];
        }
        return es_text(text, (size_t)at);
    }
    int64_t needed = 0;
    es_rat_t *big = ((es_big_object *)value.u.object)->value;
    es_rat_format(big, NULL, 0, &needed);
    char *text = memory((size_t)needed);
    if (!es_rat_format(big, text, needed, &needed)) out_of_memory();
    esv out = es_words(text);
    free(text);
    return out;
}

static esv show_places(esv value, int places, bool trimmed, const char *symbol) {
    int64_t scale = places == 2 ? 100 : 10000;
    esv units = nearest(es_multiply(value, es_int(scale)));
    bool negative = es_compare(units, es_int(0)) < 0;
    units = es_absolute(units);
    esv whole = es_floor(es_arithmetic(units, es_int(scale), '/'));
    int64_t rest = es_subtract(units, es_multiply(whole, es_int(scale))).u.num;
    char tail[16] = "";
    if (rest) {
        int count = snprintf(tail, sizeof tail, ".%0*lld", places, (long long)rest);
        while (trimmed && tail[count - 1] == '0') tail[--count] = 0;
    }
    esv parts[] = {es_words(negative ? "-" : ""), es_words(symbol), show_whole(whole), es_words(tail)};
    return es_join(parts, 4);
}

static esv show_number(esv value) { return es_is_whole(value) ? show_whole(value) : show_places(value, 4, true, ""); }

const char *es_held_shape(esv owner, esv field, unsigned char set) {
    for (const es_held_field *at = es_held_fields; at->owner; at++)
        if ((!at->set || at->set == set) && es_equal(owner, es_words(at->owner)) && es_equal(field, es_words(at->field)))
            return at->shape;
    return "u";
}

static esv show_record(esv value) {
    int kind = (int)value.u.object->kind;
    size_t count = value.u.object->count;
    esv *parts = memory((count * 4 + 3) * sizeof(esv));
    int at = 0;
    parts[at++] = es_words(es_kind_words[kind]);
    parts[at++] = es_words(" (");
    for (size_t i = 0; i < count; i++) {
        if (i) parts[at++] = es_words(", ");
        const char *shape = "u";
        for (int field = 0; field < es_field_count; field++)
            if (es_kind_fields[kind][field] == (signed char)i) {
                parts[at++] = es_words(es_field_names[field]);
                shape = es_held_shape(parts[0], parts[at - 1], 255);
            }
        parts[at++] = es_words(" is ");
        parts[at++] = es_show_held(items_of(value)[i], shape);
    }
    parts[at++] = es_words(")");
    esv out = es_join(parts, at);
    free(parts);
    return out;
}

static esv show_exact_big(esv value) {
    int64_t needed = 0;
    es_rat_t *big = ((es_big_object *)value.u.object)->value;
    es_rat_format_exact(big, NULL, 0, &needed);
    char *text = memory((size_t)needed);
    if (!es_rat_format_exact(big, text, needed, &needed)) out_of_memory();
    esv out = es_words(text);
    free(text);
    return out;
}

static esv plain_ratio(esv value) {
    char text[64];
    if (value.tag != ES_NUMBER) return show_exact_big(value);
    if (value.den == 1) snprintf(text, sizeof text, "%lld", (long long)value.u.num);
    else snprintf(text, sizeof text, "%lld/%u", (long long)value.u.num, value.den);
    return es_words(text);
}

static esv show_measure(esv value) {
    return es_is_whole(es_multiply(value, es_int(10000))) ? show_number(value) : plain_ratio(value);
}

static esv show_items(esv value, const char *shape, const char *open, const char *close) {
    size_t count = value.u.object->count;
    esv *parts = memory((count * 2 + 2) * sizeof(esv));
    int at = 0;
    parts[at++] = es_words(open);
    for (size_t i = 0; i < count; i++) {
        if (i) parts[at++] = es_words(", ");
        parts[at++] = es_show_held(items_of(value)[i], shape);
    }
    parts[at++] = es_words(close);
    esv out = es_join(parts, at);
    free(parts);
    return out;
}

static esv show_map(esv value, const char *key, const char *held) {
    size_t count = value.u.object->count;
    esv *parts = memory((count * 2 + 2) * sizeof(esv));
    int at = 0;
    parts[at++] = es_words("{");
    for (size_t i = 0; i < count; i += 2) {
        if (i) parts[at++] = es_words(", ");
        parts[at++] = es_show_held(items_of(value)[i], key);
        parts[at++] = es_words(": ");
        parts[at++] = es_show_held(items_of(value)[i + 1], held);
    }
    parts[at++] = es_words("}");
    esv out = es_join(parts, at);
    free(parts);
    return out;
}

static const char *after_shape(const char *shape) {
    if (*shape == 'L' || *shape == 'S') return after_shape(shape + 1);
    if (*shape == 'P') return after_shape(after_shape(shape + 1));
    return shape + (*shape == 'C' ? 2 : 1);
}

esv es_show_held(esv value, const char *shape) {
    if (value.tag == ES_LIST) return show_items(value, *shape == 'L' ? shape + 1 : "u", "(", ")");
    if (value.tag == ES_SET) return show_items(value, *shape == 'S' ? shape + 1 : "u", "", "");
    if (value.tag == ES_MAP)
        return *shape == 'P' ? show_map(value, shape + 1, after_shape(shape + 1)) : show_map(value, "u", "u");
    if (value.tag == ES_CHOICE) return es_choice_show(value, *shape == 'C' ? (unsigned char)shape[1] : 0);
    return es_show(value, *shape);
}

esv es_show(esv value, char type) {
    if (type > 0 && type < 32) return es_show_held(value, es_shapes[type - 1]);
    switch (value.tag) {
    case ES_NOTHING: return es_words("nothing");
    case ES_BOOL: return es_words(es_true(value) ? "yes" : "no");
    case ES_TEXT: return value;
    case ES_THING: return es_thing_of(value)->name;
    case ES_SET:
    case ES_MAP:
    case ES_LIST: return es_show_held(value, "u");
    case ES_RECORD: return show_record(value);
    case ES_CHOICE: return es_choice_show(value, 0);
    case ES_NUMBER:
    case ES_BIG:
        if (type == 'm') return show_places(value, 2, false, "$");
        if (type == 'p') {
            esv parts[] = {show_number(es_multiply(value, es_int(100))), es_words("%")};
            return es_join(parts, 2);
        }
        if (type == 'M') return show_measure(value);
        if (type != 'n' && type != 'u') return es_units_show(value, type);
        return show_number(value);
    default: abort();
    }
}

static size_t letter_size(const char *at) {
    unsigned char first = (unsigned char)*at;
    return first < 0x80 ? 1 : first < 0xE0 ? 2 : first < 0xF0 ? 3 : 4;
}

static size_t letters(esv text) {
    size_t count = 0;
    const char *bytes = bytes_of(text);
    for (size_t at = 0; at < text.u.object->count; at++) count += ((unsigned char)bytes[at] & 0xC0) != 0x80;
    return count;
}

static size_t place_of(esv text, size_t letter) {
    const char *bytes = bytes_of(text);
    size_t at = 0;
    while (letter-- && at < text.u.object->count) at += letter_size(bytes + at);
    return at;
}

esv es_text_length(esv text) { return es_int((int64_t)letters(text)); }

static size_t space_at(const char *at, size_t left) {
    unsigned char first = (unsigned char)*at;
    if (first == ' ' || (first >= 9 && first <= 13) || (first >= 28 && first <= 31)) return 1;
    if (left >= 2 && first == 0xC2 && ((unsigned char)at[1] == 0x85 || (unsigned char)at[1] == 0xA0)) return 2;
    static const char *const wide_spaces[] = {
        "\xE1\x9A\x80", "\xE2\x80\x80", "\xE2\x80\x81", "\xE2\x80\x82", "\xE2\x80\x83", "\xE2\x80\x84", "\xE2\x80\x85",
        "\xE2\x80\x86", "\xE2\x80\x87", "\xE2\x80\x88", "\xE2\x80\x89", "\xE2\x80\x8A", "\xE2\x80\xA8", "\xE2\x80\xA9",
        "\xE2\x80\xAF", "\xE2\x81\x9F", "\xE3\x80\x80"};
    if (left >= 3)
        for (size_t i = 0; i < sizeof wide_spaces / sizeof *wide_spaces; i++)
            if (!memcmp(at, wide_spaces[i], 3)) return 3;
    return 0;
}

esv es_word_count(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, at = 0;
    int64_t count = 0;
    bool inside = false;
    while (at < length) {
        size_t space = space_at(bytes + at, length - at);
        if (!space && !inside) count++;
        inside = !space;
        at += space ? space : letter_size(bytes + at);
    }
    return es_int(count);
}

esv es_text_trim(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, start = 0, end = 0, at = 0, space;
    while (start < length && (space = space_at(bytes + start, length - start))) start += space;
    at = end = start;
    while (at < length) {
        space = space_at(bytes + at, length - at);
        at += space ? space : letter_size(bytes + at);
        if (!space) end = at;
    }
    return es_text(bytes + start, end - start);
}

static bool below(esv value, int64_t least) { return !es_is_whole(value) || es_compare(value, es_int(least)) < 0; }
static size_t capped(esv value) { return value.tag == ES_BIG ? SIZE_MAX / 2 : (size_t)value.u.num; }

esv es_text_slice(esv text, esv low, esv high) {
    if (below(low, 1) || below(high, 0)) {
        esv parts[] = {es_words("The start and end positions must be whole numbers (start at least 1, end at least 0), not "),
                       es_show(low, 'n'), es_words(" to "), es_show(high, 'n'), es_words(".")};
        es_fail(es_join(parts, 5), es_nothing(), ES_T_COUNT, true);
    }
    size_t first = capped(low), last = capped(high), length = letters(text);
    if (last > length) last = length;
    if (last < first) return es_text("", 0);
    size_t from = place_of(text, first - 1), to = place_of(text, last);
    return es_text(bytes_of(text) + from, to - from);
}

esv es_text_end(esv text, esv count, bool first, const char *shown) {
    if (below(count, 0)) {
        esv said = es_show(count, 'n');
        esv parts[] = {es_words("I can't take "), said, es_words(" letters of a text.")};
        esv hint[] = {es_words(shown), es_words(" was "), said,
                      es_words(", and only a whole number that is not negative can count letters.")};
        es_fail(es_join(parts, 3), es_join(hint, 4), ES_T_COUNT, true);
    }
    size_t wanted = capped(count), length = letters(text);
    if (wanted >= length) return text;
    size_t cut = place_of(text, first ? wanted : length - wanted);
    return first ? es_text(bytes_of(text), cut) : es_text(bytes_of(text) + cut, text.u.object->count - cut);
}

bool es_text_test(esv text, esv part, char how) {
    const char *whole = bytes_of(text), *piece = bytes_of(part);
    size_t length = text.u.object->count, size = part.u.object->count;
    if (size > length) return false;
    if (how == 's') return !memcmp(whole, piece, size);
    if (how == 'e') return !memcmp(whole + length - size, piece, size);
    for (size_t at = 0; at + size <= length; at++)
        if (!memcmp(whole + at, piece, size)) return true;
    return false;
}

void es_say(esv text, bool to_error) {
    if (es_hook_say && es_hook_say(text, to_error)) return;
    FILE *stream = to_error ? stderr : stdout;
    if (to_error) fflush(stdout);
    fwrite(bytes_of(text), 1, text.u.object->count, stream);
    fputc('\n', stream);
}

static bool same_items(esv a, esv b) {
    if (a.u.object->count != b.u.object->count || (a.tag == ES_RECORD && a.u.object->kind != b.u.object->kind)) return false;
    for (size_t at = 0; at < a.u.object->count; at++)
        if (!es_equal(items_of(a)[at], items_of(b)[at])) return false;
    return true;
}

static ptrdiff_t find(esv collection, esv needle, size_t step) {
    for (size_t at = 0; at < collection.u.object->count; at += step)
        if (es_equal(items_of(collection)[at], needle)) return (ptrdiff_t)at;
    return -1;
}

bool es_equal(esv a, esv b) {
    if (a.tag == ES_CHOICE && b.tag == ES_TEXT) return es_choice_equals_text(a, b);
    if (a.tag == ES_TEXT && b.tag == ES_CHOICE) return es_choice_equals_text(b, a);
    if (a.tag != b.tag) return false;
    switch (a.tag) {
    case ES_NOTHING: return true;
    case ES_BOOL: return a.u.num == b.u.num;
    case ES_NUMBER: return a.u.num == b.u.num && a.den == b.den;
    case ES_BIG: return es_compare_slow(a, b) == 0;
    case ES_THING: return a.u.object == b.u.object;
    case ES_TEXT:
        return a.u.object->count == b.u.object->count && !memcmp(bytes_of(a), bytes_of(b), a.u.object->count);
    case ES_SET:
        if (a.u.object->count != b.u.object->count) return false;
        for (size_t at = 0; at < a.u.object->count; at++)
            if (find(b, items_of(a)[at], 1) < 0) return false;
        return true;
    case ES_MAP:
        if (a.u.object->count != b.u.object->count) return false;
        for (size_t at = 0; at < a.u.object->count; at += 2) {
            ptrdiff_t place = find(b, items_of(a)[at], 2);
            if (place < 0 || !es_equal(items_of(a)[at + 1], items_of(b)[place + 1])) return false;
        }
        return true;
    case ES_CHOICE: return es_choice_equal(a, b);
    default: return same_items(a, b);
    }
}

static esv copied(uint8_t tag, uint32_t kind, const esv *items, size_t count, size_t extra) {
    es_items *object = new_items(tag, count + extra);
    object->head.kind = kind;
    for (size_t at = 0; at < count; at++) object->items[at] = es_hold(items[at]);
    return boxed(&object->head);
}

static esv without(esv collection, size_t place, size_t width) {
    size_t count = collection.u.object->count;
    es_items *object = new_items(collection.tag, count - width);
    esv *items = items_of(collection);
    for (size_t at = 0, to = 0; at < count; at++)
        if (at < place || at >= place + width) object->items[to++] = es_hold(items[at]);
    return boxed(&object->head);
}

esv es_list(const esv *items, size_t count) { return copied(ES_LIST, 0, items, count, 0); }
esv es_map(void) { return copied(ES_MAP, 0, NULL, 0, 0); }

esv es_record(int kind, const esv *fields, size_t count) { return copied(ES_RECORD, (uint32_t)kind, fields, count, 0); }
esv es_record_field(esv record, int at) { return items_of(record)[at]; }

esv es_record_copy(esv record, const int *places, const esv *values, int count) {
    esv out = copied(ES_RECORD, record.u.object->kind, items_of(record), record.u.object->count, 0);
    for (int at = 0; at < count; at++) es_set(&items_of(out)[places[at]], values[at]);
    return out;
}

esv es_set_of(const esv *items, size_t count) {
    esv out = es_list_room(count);
    out.u.object->tag = out.tag = ES_SET;
    for (size_t at = 0; at < count; at++)
        if (find(out, items[at], 1) < 0) es_list_push(out, items[at]);
    return out;
}

esv es_as_set(esv list) { return es_set_of(items_of(list), es_size(list)); }

size_t es_size(esv collection) { return collection.tag == ES_MAP ? collection.u.object->count / 2 : collection.u.object->count; }
esv es_item(esv collection, size_t at) { return items_of(collection)[at]; }
bool es_in(esv needle, esv collection) { return find(collection, needle, collection.tag == ES_MAP ? 2 : 1) >= 0; }

esv es_map_get(esv map, esv key) {
    ptrdiff_t place = find(map, key, 2);
    return place < 0 ? es_nothing() : items_of(map)[place + 1];
}

static bool place_in(esv list, esv place, size_t *at) {
    if (place.tag != ES_NUMBER || place.den != 1 || place.u.num < 1 || (uint64_t)place.u.num > list.u.object->count) return false;
    *at = (size_t)place.u.num - 1;
    return true;
}

static esv counted(size_t count) {
    char text[32];
    snprintf(text, sizeof text, "%zu", count);
    return es_words(text);
}

esv es_item_at(esv list, esv place) {
    size_t at;
    if (!place_in(list, place, &at)) {
        esv parts[] = {es_words("There is no item "), plain_ratio(place), es_words(" in a list of "),
                       counted(list.u.object->count), es_words(".")};
        es_fail(es_join(parts, 5), es_nothing(), ES_T_MISSING_ITEM, true);
    }
    return items_of(list)[at];
}

static size_t place_or_fail(esv list, esv place, const char *shown, const char *hint) {
    size_t at, count = list.u.object->count;
    if (place_in(list, place, &at)) return at;
    esv parts[] = {es_words("There is no item "), es_show(place, 'n'), es_words(" of "), es_words(shown),
                   es_words(": it has "), counted(count), es_words(count == 1 ? " item." : " items.")};
    es_fail(es_join(parts, 7), hint ? es_words(hint) : es_nothing(), ES_T_MISSING_ITEM, true);
}

esv es_list_add(esv list, esv value) {
    esv out = copied(ES_LIST, 0, items_of(list), list.u.object->count, 1);
    items_of(out)[list.u.object->count] = es_hold(value);
    return out;
}

bool es_list_grow(esv *place, esv value) {
    es_object *list = place->u.object;
    if (undoing || list->held != 1 || list->pooled) return false;
    if (list->count >= list->kind) {
        if (list->count >= UINT32_MAX / 2) return false;
        list->kind = (uint32_t)list->count * 2 + 4;
        list = more_memory(list, sizeof(es_items) + list->kind * sizeof(esv));
        place->u.object = list;
    }
    ((es_items *)list)->items[list->count++] = es_hold(value);
    return true;
}

esv es_list_set(esv list, esv place, esv value, const char *shown) {
    size_t at = place_or_fail(list, place, shown, "Add an item to the end with \"Add ... to ...\".");
    esv out = es_list(items_of(list), list.u.object->count);
    es_set(&items_of(out)[at], value);
    return out;
}

esv es_list_without(esv list, esv value) {
    ptrdiff_t place = find(list, value, 1);
    return place < 0 ? list : without(list, (size_t)place, 1);
}

esv es_list_without_place(esv list, esv place, const char *shown) {
    return without(list, place_or_fail(list, place, shown, NULL), 1);
}

esv es_list_without_end(esv list, bool last, const char *shown) {
    if (!list.u.object->count) {
        esv parts[] = {es_words(shown), es_words(" is empty, so there is no "), es_words(last ? "last" : "first"),
                       es_words(" item to remove.")};
        es_fail(es_join(parts, 4), es_nothing(), ES_T_MISSING_ITEM, true);
    }
    return without(list, last ? list.u.object->count - 1 : 0, 1);
}

esv es_set_add(esv set, esv value) {
    if (find(set, value, 1) >= 0) return set;
    esv out = copied(ES_SET, 0, items_of(set), set.u.object->count, 1);
    items_of(out)[set.u.object->count] = es_hold(value);
    return out;
}

esv es_set_without(esv set, esv value) {
    ptrdiff_t place = find(set, value, 1);
    return place < 0 ? set : without(set, (size_t)place, 1);
}

esv es_map_set(esv map, esv key, esv value) {
    ptrdiff_t place = find(map, key, 2);
    size_t count = map.u.object->count;
    esv out = copied(ES_MAP, 0, items_of(map), count, place < 0 ? 2 : 0);
    if (place < 0) place = (ptrdiff_t)count;
    es_set(&items_of(out)[place], key);
    es_set(&items_of(out)[place + 1], value);
    return out;
}

esv es_map_without(esv map, esv key) {
    ptrdiff_t place = find(map, key, 2);
    return place < 0 ? map : without(map, (size_t)place, 2);
}

esv es_list_room(size_t room) {
    es_items *object = new_items(ES_LIST, room);
    object->head.count = 0;
    return boxed(&object->head);
}

void es_list_push(esv list, esv value) { items_of(list)[list.u.object->count++] = es_hold(value); }

esv es_group_list(int kind) { return es_list(es_groups[kind].items, es_groups[kind].count); }

static void remember(es_undo entry) {
    if (!undoing) return;
    if (undo_count == undo_capacity) {
        undo_capacity = undo_capacity ? undo_capacity * 2 : 64;
        undo = more_memory(undo, undo_capacity * sizeof *undo);
    }
    es_hold(entry.old);
    undo[undo_count++] = entry;
}

void es_write(esv *place, esv value) {
    remember((es_undo){.what = UNDO_VALUE, .place = place, .old = *place});
    es_set(place, value);
}

void es_write_local(esv *place, esv value) {
    remember((es_undo){.what = UNDO_VALUE, .place = place, .frame = es_top_frame, .old = *place});
    es_set(place, value);
}

static void note_group(int kind) {
    for (int64_t at = 0; at < group_order_count; at++)
        if (group_order[at] == kind) return;
    remember((es_undo){.what = UNDO_NUMBER, .place = &group_order_count, .number = group_order_count});
    if ((size_t)group_order_count == group_order_capacity) {
        group_order_capacity = group_order_capacity ? group_order_capacity * 2 : 16;
        group_order = more_memory(group_order, group_order_capacity * sizeof *group_order);
    }
    group_order[group_order_count++] = kind;
}

static void join_group(es_group *group, size_t at, esv thing) {
    if (group->count == group->capacity) {
        group->capacity = group->capacity ? group->capacity * 2 : 8;
        group->items = more_memory(group->items, group->capacity * sizeof(esv));
    }
    memmove(group->items + at + 1, group->items + at, (group->count - at) * sizeof(esv));
    group->items[at] = es_hold(thing);
    group->count++;
}

static size_t leave_group(es_group *group, esv thing) {
    size_t at = group->count;
    while (at && group->items[at - 1].u.object != thing.u.object) at--;
    if (!at) return SIZE_MAX;
    at--;
    memmove(group->items + at, group->items + at + 1, (group->count - at - 1) * sizeof(esv));
    group->count--;
    es_let_go(thing);
    return at;
}

static void undo_one(es_undo entry, es_frame *frame) {
    esv thing;
    switch (entry.what) {
    case UNDO_VALUE:
        if (!entry.frame || entry.frame == frame) es_set(entry.place, entry.old);
        break;
    case UNDO_MARKS: ((es_thing *)entry.place)->marks = (uint64_t)entry.number; break;
    case UNDO_JOIN:
        thing = boxed(entry.place);
        for (const short *kind = es_kind_ancestors[thing.u.object->kind]; *kind >= 0; kind++) leave_group(&es_groups[*kind], thing);
        break;
    case UNDO_REMOVE:
        thing = entry.old;
        es_thing_of(thing)->removed = false;
        join_group(entry.place, (size_t)entry.number, thing);
        break;
    case UNDO_NUMBER: *(int64_t *)entry.place = entry.number; break;
    case UNDO_FLAG: *(bool *)entry.place = entry.number != 0; break;
    }
}

esv es_alive(esv thing) {
    if (thing.tag == ES_THING && es_thing_of(thing)->removed) {
        esv parts[] = {es_thing_of(thing)->name, es_words(" has been removed, so it can't be used any more.")};
        es_fail(es_join(parts, 2), es_words("Check that it is still there before using it, or stop using it once it is removed."),
                ES_T_REMOVED, true);
    }
    return thing;
}

esv *es_field(esv thing, int field) {
    es_alive(thing);
    return &es_thing_of(thing)->fields[es_kind_fields[thing.u.object->kind][field]];
}

bool es_is_kind(esv thing, int kind) {
    for (const short *up = es_kind_ancestors[es_alive(thing).u.object->kind]; *up >= 0; up++)
        if (*up == kind) return true;
    return false;
}

bool es_marked(esv thing, int mark) { return es_thing_of(es_alive(thing))->marks >> mark & 1; }

void es_mark(esv thing, int mark, bool on) {
    es_thing *found = es_thing_of(es_alive(thing));
    remember((es_undo){.what = UNDO_MARKS, .place = found, .number = (int64_t)found->marks});
    found->marks = on ? found->marks | (uint64_t)1 << mark : found->marks & ~((uint64_t)1 << mark);
}

esv es_new_name(int kind, const char *word) {
    remember((es_undo){.what = UNDO_NUMBER, .place = &es_made[kind], .number = es_made[kind]});
    es_made[kind]++;
    if (!word) return es_nothing();
    char count[32];
    snprintf(count, sizeof count, " %lld", (long long)es_made[kind]);
    esv parts[] = {es_words(word), es_words(count)};
    return es_join(parts, 2);
}

static void clear_thing_fields(es_thing *thing) {
    for (size_t at = 0; at < thing->head.count; at++) es_set(&thing->fields[at], es_nothing());
}

esv es_create(int kind, esv name, const esv *fields, int count, uint64_t marks) {
    for (int at = 0; at < count; at++) es_alive(fields[at]);
    es_thing *thing = (es_thing *)new_object(ES_THING, sizeof(es_thing) + (size_t)count * sizeof(esv), (size_t)count);
    thing->head.kind = (uint32_t)kind;
    thing->name = es_hold(name);
    thing->marks = marks;
    thing->serial = ++serial;
    for (int at = 0; at < count; at++) thing->fields[at] = es_hold(fields[at]);
    esv out = boxed(&thing->head);
    int broken = es_kind_rules[kind](out);
    if (broken >= 0) {
        esv parts[] = {name, es_words(" would break a rule: \""), es_words(es_rule_texts[broken]), es_words("\"")};
        es_fail(es_join(parts, 4), es_nothing(), ES_T_RULE, true);
    }
    if (es_hook_create) es_hook_create(out);
    for (const short *up = es_kind_ancestors[kind]; *up >= 0; up++) {
        note_group(*up);
        join_group(&es_groups[*up], es_groups[*up].count, out);
    }
    remember((es_undo){.what = UNDO_JOIN, .place = thing, .old = out});
    return out;
}

esv es_set_field_order(esv thing, const short *order) {
    es_thing_of(thing)->field_order = order;
    return thing;
}

static esv breaks_rule(int rule) {
    esv parts[] = {es_words("That would break a rule: \""), es_words(es_rule_texts[rule]), es_words("\"")};
    return es_join(parts, 3);
}

static const char *const SECRET = "A private property cannot be shown in this error message.";

void es_change(esv thing, int field, esv value, char type, bool secret) {
    esv *place = es_field(thing, field);
    es_alive(value);
    if (es_hook_change) es_hook_change(thing, field, value);
    esv old = es_keep(es_pool_count, *place);
    es_write(place, value);
    int broken = es_kind_rules[thing.u.object->kind](thing);
    if (broken < 0) return;
    esv hint = es_nothing();
    if (secret) hint = es_words(SECRET);
    else {
        esv parts[] = {es_words("("), es_thing_of(thing)->name, es_words("'s "), es_words(es_field_names[field]), es_words(" is "),
                       es_show(old, type), es_words(" and would become "), es_show(value, type), es_words(".)")};
        hint = es_join(parts, 9);
    }
    es_write(place, old);
    es_fail(breaks_rule(broken), hint, ES_T_RULE, true);
}

void es_state_rule(int kind, int rule, bool *stated, bool (*holds)(esv thing), int field, char type, bool secret) {
    (void)rule;
    for (size_t at = 0; at < es_groups[kind].count; at++) {
        esv thing = es_groups[kind].items[at];
        if (holds(thing)) continue;
        esv parts[] = {es_thing_of(thing)->name, es_words(" already breaks this rule, so it can't be stated here.")};
        esv hint = es_words(SECRET);
        if (!secret) {
            esv shown[] = {es_words("("), es_thing_of(thing)->name, es_words("'s "), es_words(es_field_names[field]), es_words(" is "),
                           es_show(*es_field(thing, field), type),
                           es_words(".)\nChange it before this sentence, or state the rule before the thing is made.")};
            hint = es_join(shown, 7);
        }
        es_fail(es_join(parts, 2), hint, ES_T_RULE, false);
    }
    remember((es_undo){.what = UNDO_FLAG, .place = stated, .number = *stated});
    *stated = true;
}

static esv without_thing(esv value, esv thing) {
    size_t step = value.tag == ES_MAP ? 2 : 1;
    for (size_t at = 0; at < value.u.object->count;) {
        bool points = es_equal(items_of(value)[at], thing) || (step == 2 && es_equal(items_of(value)[at + 1], thing));
        if (points) value = without(value, at, step);
        else at += step;
    }
    return value;
}

static bool points_at(esv value, esv thing) {
    if (value.tag == ES_THING) return value.u.object == thing.u.object;
    return (value.tag == ES_LIST || value.tag == ES_SET || value.tag == ES_MAP) && find(value, thing, 1) >= 0;
}

typedef struct { esv *place; esv owner; int field; bool cleared; } es_pointer;

static bool skipped_object(es_object *object, es_object *const *skip, size_t skip_count) {
    for (size_t at = 0; at < skip_count; at++)
        if (skip[at] == object) return true;
    return false;
}

static size_t pointers_to(esv thing, es_pointer **out, es_object *const *skip, size_t skip_count) {
    size_t count = 0, capacity = 0, seen_count = 0, seen_capacity = 0;
    es_object **seen = NULL;
    for (int64_t g = 0; g < group_order_count; g++) {
        int group_kind = group_order[g];
        for (size_t at = 0; at < es_groups[group_kind].count; at++) {
            esv owner = es_groups[group_kind].items[at];
            if (owner.u.object == thing.u.object || skipped_object(owner.u.object, skip, skip_count) ||
                skipped_object(owner.u.object, seen, seen_count)) continue;
            if (seen_count == seen_capacity)
                seen = more_memory(seen, (seen_capacity = seen_capacity ? seen_capacity * 2 : 16) * sizeof *seen);
            seen[seen_count++] = owner.u.object;
            int owner_kind = (int)owner.u.object->kind;
            const short *field_order = es_thing_of(owner)->field_order;
            if (field_order) {
                for (const short *fp = field_order; *fp >= 0; fp++) {
                    int field = *fp;
                    int place = es_kind_fields[owner_kind][field];
                    if (place < 0 || !points_at(es_thing_of(owner)->fields[place], thing)) continue;
                    if (count == capacity) *out = more_memory(*out, (capacity = capacity ? capacity * 2 : 8) * sizeof **out);
                    (*out)[count++] = (es_pointer){&es_thing_of(owner)->fields[place], owner, field, false};
                }
            } else {
                for (int place = 0; place < 128; place++) {
                    int field = -1;
                    for (int f = 0; f < es_field_count; f++)
                        if (es_kind_fields[owner_kind][f] == place) { field = f; break; }
                    if (field < 0) break;
                    if (!points_at(es_thing_of(owner)->fields[place], thing)) continue;
                    if (count == capacity) *out = more_memory(*out, (capacity = capacity ? capacity * 2 : 8) * sizeof **out);
                    (*out)[count++] = (es_pointer){&es_thing_of(owner)->fields[place], owner, field, false};
                }
            }
        }
    }
    free(seen);
    return count;
}

static bool may_clear(es_pointer pointer) {
    int flags = es_field_flags[pointer.owner.u.object->kind * (uint32_t)es_field_count + (uint32_t)pointer.field];
    return !(flags & 2) && (pointer.place->tag != ES_THING || (flags & 1));
}

static void refuse_removal(esv thing, es_pointer *pointers, size_t count) {
    size_t blocking = 0, seen = 0;
    for (size_t at = 0; at < count; at++) blocking += !may_clear(pointers[at]);
    if (!blocking) return;
    esv said = es_words("");
    for (size_t at = 0; at < count; at++) {
        if (may_clear(pointers[at])) continue;
        const char *before = !seen ? "" : seen + 1 == blocking ? " and " : ", ";
        seen++;
        esv parts[] = {said, es_words(before), es_thing_of(pointers[at].owner)->name, es_words("'s "),
                       es_words(es_field_names[pointers[at].field])};
        said = es_join(parts, 5);
    }
    esv parts[] = {es_words("I can't remove "), es_thing_of(thing)->name, es_words(" while "), said,
                   es_words(blocking == 1 ? " still points at it." : " still point at it.")};
    esv message = es_join(parts, 5);
    es_problem problem = {.line = es_line, .teach = ES_T_REMOVED, .own = -1, .problem = "refused removal", .recoverable = true};
    free(pointers);
    es_raise(&problem, message, es_words("Change or remove those first, or describe the property with \"if any\"."));
}

void es_remove_thing_skip(esv thing, es_object *const *skip, size_t skip_count) {
    es_alive(thing);
    es_pointer *pointers = NULL;
    size_t count = pointers_to(thing, &pointers, skip, skip_count);
    refuse_removal(thing, pointers, count);
    for (size_t at = 0; at < count; at++) {
        esv value = *pointers[at].place;
        pointers[at].cleared = value.tag == ES_THING;
        es_write(pointers[at].place, pointers[at].cleared ? es_nothing() : without_thing(value, thing));
    }
    for (size_t at = 0; at < count; at++) {
        if (!pointers[at].cleared) continue;
        int broken = es_kind_rules[pointers[at].owner.u.object->kind](pointers[at].owner);
        if (broken < 0) continue;
        esv parts[] = {es_words("Removing "), es_thing_of(thing)->name, es_words(" would break a rule: \""),
                       es_words(es_rule_texts[broken]), es_words("\"")};
        esv hint[] = {es_words("("), es_thing_of(pointers[at].owner)->name, es_words("'s "),
                      es_words(es_field_names[pointers[at].field]), es_words(" would become nothing.)")};
        free(pointers);
        es_fail(es_join(parts, 5), es_join(hint, 5), ES_T_RULE, true);
    }
    free(pointers);
    es_thing_of(thing)->removed = true;
    es_hold(thing);
    for (const short *up = es_kind_ancestors[thing.u.object->kind]; *up >= 0; up++) {
        size_t at = leave_group(&es_groups[*up], thing);
        remember((es_undo){.what = UNDO_REMOVE, .place = &es_groups[*up], .old = thing, .number = (int64_t)at});
    }
    if (!undoing) clear_thing_fields(es_thing_of(thing));
    es_let_go(thing);
}

void es_remove_thing(esv thing) { es_remove_thing_skip(thing, NULL, 0); }

void es_enter(es_frame *frame, esv *locals, int count, int call_line, bool deeper) {
    frame->before = es_top_frame;
    frame->locals = locals;
    frame->count = count;
    frame->call_line = call_line;
    frame->line = es_line;
    frame->depth = depth - deeper;
    frame->pool = es_pool_count;
    es_top_frame = frame;
}

static void release_locals(es_frame *frame) {
    for (int at = 0; at < frame->count; at++) es_let_go(frame->locals[at]);
}

void es_leave(es_frame *frame) {
    release_locals(frame);
    es_tidy(frame->pool);
    es_line = frame->line;
    depth = frame->depth;
    es_top_frame = frame->before;
}

esv es_leave_with(es_frame *frame, esv answer) {
    es_hold(answer);
    es_leave(frame);
    es_keep(es_pool_count, answer);
    if (es_boxed(answer)) answer.u.object->held--;
    return answer;
}

void es_deeper(int limit, const char *said, const char *hint) {
    if (++depth > limit) es_fail(es_words(said), hint ? es_words(hint) : es_nothing(), ES_T_DEPTH, false);
}

void es_try(es_attempt *attempt, bool keeps) {
    attempt->before = es_top_attempt;
    attempt->frame = es_top_frame;
    attempt->pool = es_pool_count;
    attempt->undo = undo_count;
    attempt->line = es_line;
    attempt->depth = depth;
    attempt->keeps = keeps;
    es_top_attempt = attempt;
    if (!keeps) undoing++;
    if (es_hook_try) es_hook_try(attempt);
    if (es_hook_hold) es_hook_hold(attempt, ES_TRY_BEGUN);
}

static void forget_undo(size_t mark) {
    while (undo_count > mark) {
        es_undo entry = undo[--undo_count];
        if (entry.what == UNDO_REMOVE && es_thing_of(entry.old)->removed) clear_thing_fields(es_thing_of(entry.old));
        es_let_go(entry.old);
    }
}

void es_tried(es_attempt *attempt) {
    es_top_attempt = attempt->before;
    if (!attempt->keeps && !--undoing) forget_undo(0);
    if (es_hook_tried) es_hook_tried(attempt);
    if (es_hook_hold) es_hook_hold(attempt, ES_TRY_DONE);
}

void es_failed(es_attempt *attempt) {
    es_top_attempt = attempt->before;
    es_line = attempt->line;
    depth = attempt->depth;
    if (!attempt->keeps) {
        int others = --undoing;
        undoing = 0;
        while (undo_count > attempt->undo) {
            es_undo entry = undo[--undo_count];
            undo_one(entry, attempt->frame);
            es_let_go(entry.old);
        }
        undoing = others;
    }
    if (es_hook_failed) es_hook_failed(attempt);
    if (es_hook_hold) es_hook_hold(attempt, ES_TRY_FAILED);
    es_tidy(attempt->pool);
}

static const char *own_sentences, *own_names, *said_lines;

void es_said_lines(const char *numbers) { said_lines = numbers; }

void es_keep_private(const char *sentences, const char *names) {
    own_sentences = sentences;
    own_names = names;
}

static bool word_byte(unsigned char byte) {
    return byte >= 0x80 || byte == '_' || (byte >= '0' && byte <= '9') || ((byte | 0x20) >= 'a' && (byte | 0x20) <= 'z');
}

static bool named_by_program(const char *quoted, size_t length) {
    if (!length) return true;
    for (const char *at = own_names; *at; at++) {
        size_t same = 0;
        while (same < length && at[same]) {
            char letter = quoted[same];
            if (letter >= 'A' && letter <= 'Z') letter += 'a' - 'A';
            if (at[same] != letter) break;
            same++;
        }
        if (same < length) continue;
        unsigned char before = at > own_names ? (unsigned char)at[-1] : 0, after = (unsigned char)at[length];
        if (!word_byte(before) && before != '-' && !word_byte(after) && after != '-') return true;
    }
    return false;
}

static bool sentence_of_program(const char *quoted, size_t length, const char *ending) {
    size_t end = strlen(ending);
    char *sought = malloc(length + end + 2);
    if (!sought) return false;
    sought[0] = '\n';
    memcpy(sought + 1, quoted, length);
    memcpy(sought + 1 + length, ending, end + 1);
    bool found = strstr(own_sentences, sought) != NULL;
    free(sought);
    return found;
}

static bool said_by_program(const char *quoted, size_t length) {
    if (sentence_of_program(quoted, length, "\n")) return true;
    size_t bare = length;
    while (bare && quoted[bare - 1] == '.') bare--;
    if (sentence_of_program(quoted, bare, ".\n")) return true;
    for (size_t at = 0; at < length; at++)
        if (quoted[at] >= '0' && quoted[at] <= '9') return false;
    return named_by_program(quoted, length);
}

static size_t quoted_length(const char *from) {
    if (*from != '"') return 0;
    for (size_t at = 1; from[at] && from[at] != '\n'; at++)
        if (from[at] == '"' && !word_byte((unsigned char)from[at + 1])) return at + 1;
    return 0;
}

static size_t number_length(const char *message, size_t start) {
    const char *from = message + start;
    unsigned char before = start ? (unsigned char)from[-1] : 0;
    if (word_byte(before) || before == '.' || before == ',') return 0;
    if ((start >= 5 && !strncmp(from - 5, "line ", 5)) || (start >= 8 && !strncmp(from - 8, "section ", 8))) return 0;
    size_t at = from[0] == '-';
    if (from[at] == '$') at++;
    else if (!strncmp(from + at, "\xc2\xa3", 2)) at += 2;
    else if (!strncmp(from + at, "\xe2\x82\xac", 3)) at += 3;
    if (from[at] < '0' || from[at] > '9') return 0;
    while ((from[at] >= '0' && from[at] <= '9') || from[at] == ',' || from[at] == '.') at++;
    while (from[at - 1] == ',' || from[at - 1] == '.') at--;
    return at;
}

static void hide_values(void) {
    if (!own_names || es_now.written || es_now.message.tag != ES_TEXT) return;
    if (es_now.teach == ES_T_MISSING_ITEM && es_now.line >= 0 && said_lines) {
        char number[24];
        snprintf(number, sizeof number, " %d ", es_lines[es_now.line].number);
        if (strstr(said_lines, number)) {
            es_now.written = true;
            return;
        }
    }
    const char *message = bytes_of(es_now.message);
    size_t length = strlen(message), used = 0;
    char *said = malloc(length * 11 + 1);
    if (!said) {
        fputs("\nThe program needs more memory than there is.\n", stderr);
        exit(1);
    }
    for (size_t at = 0; at < length;) {
        size_t quoted = quoted_length(message + at), number = quoted ? 0 : number_length(message, at);
        const char *with = NULL;
        size_t taken = quoted ? quoted : number ? number : 1;
        if (quoted && !said_by_program(message + at + 1, quoted - 2)) with = "\"(private)\"";
        if (number) with = "(private)";
        size_t added = with ? strlen(with) : taken;
        memcpy(said + used, with ? with : message + at, added);
        used += added;
        at += taken;
    }
    said[used] = 0;
    if (strcmp(said, message)) {
        esv old_message = es_now.message, old_hint = es_now.hint;
        es_now.message = es_hold(es_text(said, used));
        es_now.hint = es_hold(es_nothing());
        es_let_go(old_message);
        es_let_go(old_hint);
    }
    free(said);
}

static void print_problem(void) {
    hide_values();
    fflush(stdout);
    if (es_now.line >= 0) {
        fprintf(stderr, "\n%s\n\n  %s\n", es_lines[es_now.line].head, bytes_of(es_now.message));
    } else {
        fprintf(stderr, "\nWhile running:\n\n  %s\n", bytes_of(es_now.message));
    }
    if (es_now.hint.tag == ES_TEXT && es_now.hint.u.object->count) {
        const char *from = bytes_of(es_now.hint);
        while (from) {
            const char *end = strchr(from, '\n');
            fprintf(stderr, "  %.*s\n", (int)(end ? end - from : (ptrdiff_t)strlen(from)), from);
            from = end ? end + 1 : NULL;
        }
    }
    for (int at = 0; at < es_now.traces; at++) fprintf(stderr, "  (while doing %s)\n", es_lines[es_now.trace[at]].place);
    if (es_now.line >= 0) fputs(es_lines[es_now.line].after, stderr);
    if (es_teachings[es_now.teach].rule[0]) fprintf(stderr, "%s\n", es_teachings[es_now.teach].rule);
}

_Noreturn void es_raise_now(void) {
    es_frame *until = es_top_attempt ? es_top_attempt->frame : NULL;
    for (es_frame *frame = es_top_frame; frame != until; frame = frame->before)
        if (frame->call_line >= 0 && frame->call_line != es_now.line && es_now.traces < 5)
            es_now.trace[es_now.traces++] = frame->call_line;
    for (; es_top_frame != until; es_top_frame = es_top_frame->before) release_locals(es_top_frame);
    if (es_top_attempt) {
        if (es_now.teach != ES_T_FAIL) hide_values();
        longjmp(es_top_attempt->place, 1);
    }
    print_problem();
    exit(1);
}

_Noreturn void es_raise(const es_problem *problem, esv message, esv hint) {
    esv old_message = es_now.message, old_hint = es_now.hint;
    es_problem next = *problem;
    next.message = es_hold(message);
    next.hint = es_hold(hint);
    es_now = next;
    es_let_go(old_message);
    es_let_go(old_hint);
    es_raise_now();
}

_Noreturn void es_fail(esv message, esv hint, int teach, bool recoverable) {
    es_problem problem = {.line = es_line, .teach = teach, .own = -1, .problem = es_teachings[teach].kind, .recoverable = recoverable};
    es_raise(&problem, message, hint);
}

_Noreturn void es_fail_as(esv message, const char *kind, int own) {
    es_problem problem = {.line = es_line, .teach = ES_T_FAIL, .own = own, .problem = kind, .recoverable = true};
    es_raise(&problem, message, es_nothing());
}

_Noreturn void es_fail_written(esv message, const char *kind, int own) {
    es_problem problem = {.line = es_line, .teach = ES_T_FAIL, .own = own,
                          .problem = kind ? kind : es_teachings[ES_T_FAIL].kind, .recoverable = true, .written = true};
    es_raise(&problem, message, es_nothing());
}

_Noreturn void es_fail_again(esv message, esv hint, const es_problem *before) {
    es_problem problem = {.line = es_line, .teach = before->teach, .own = before->own, .problem = before->problem, .recoverable = true,
                          .written = before->written};
    es_raise(&problem, message, hint);
}

void es_examples(void) { examples++; }

_Noreturn void es_end(int status) {
    if (es_hook_end) es_hook_end(status);
    fflush(stdout);
    if (examples) fprintf(stderr, "\n(%d example%s checked.)\n", examples, examples == 1 ? "" : "s");
    exit(status);
}

void es_strand_save(es_strand_ctx *ctx) {
    ctx->top_frame = es_top_frame;
    ctx->top_attempt = es_top_attempt;
    ctx->pool = pool;
    ctx->pool_count = es_pool_count;
    ctx->pool_capacity = pool_capacity;
    ctx->undo = undo;
    ctx->undo_count = undo_count;
    ctx->undo_capacity = undo_capacity;
    ctx->undoing = undoing;
    ctx->depth = depth;
    ctx->line = es_line;
    ctx->now = es_now;
}

void es_strand_load(const es_strand_ctx *ctx) {
    es_top_frame = ctx->top_frame;
    es_top_attempt = ctx->top_attempt;
    pool = ctx->pool;
    es_pool_count = ctx->pool_count;
    pool_capacity = ctx->pool_capacity;
    undo = (es_undo *)ctx->undo;
    undo_count = ctx->undo_count;
    undo_capacity = ctx->undo_capacity;
    undoing = ctx->undoing;
    depth = ctx->depth;
    es_line = ctx->line;
    es_now = ctx->now;
}

void es_strand_ctx_free(es_strand_ctx *ctx) {
    free(ctx->pool);
    free(ctx->undo);
    es_let_go(ctx->now.message);
    es_let_go(ctx->now.hint);
    memset(ctx, 0, sizeof *ctx);
}

_Noreturn void es_end_with(esv status) {
    if (status.tag != ES_NUMBER || status.den != 1 || status.u.num < 0 || status.u.num > 255) {
        esv parts[] = {es_words("Exit status must be a whole number from 0 to 255, not "), es_show(status, 'n'), es_words(".")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_ROUNDING, true);
    }
    es_end((int)status.u.num);
}

int64_t es_times(esv count) {
    if (below(count, 0)) {
        esv parts[] = {es_words("I can't repeat something "), es_show(count, 'n'), es_words(" times.")};
        es_fail(es_join(parts, 3), es_words("Repeat takes a whole number that is not negative."), ES_T_COUNT, true);
    }
    return count.tag == ES_BIG ? INT64_MAX : count.u.num;
}

int es_start(void (*program)(void)) {
#if defined(_WIN32)
    _setmode(_fileno(stdout), _O_BINARY);
    _setmode(_fileno(stderr), _O_BINARY);
#endif
    program();
    es_end(0);
}
