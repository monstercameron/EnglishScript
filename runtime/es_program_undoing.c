#include "es_program_undoing.h"

#include <stdio.h>
#include <stdlib.h>

static _Noreturn void undoing_out_of_memory(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static bool has_object(es_object **items, size_t count, es_object *target) {
    for (size_t at = 0; at < count; at++)
        if (items[at] == target) return true;
    return false;
}

static void push_object(es_object ***items, size_t *count, size_t *capacity, es_object *value) {
    if (*count == *capacity) {
        *capacity = *capacity ? *capacity * 2 : 16;
        es_object **next = realloc(*items, *capacity * sizeof **items);
        if (!next) undoing_out_of_memory();
        *items = next;
    }
    (*items)[(*count)++] = value;
}

static void push_value(esv **items, size_t *count, size_t *capacity, esv value) {
    if (*count == *capacity) {
        *capacity = *capacity ? *capacity * 2 : 16;
        esv *next = realloc(*items, *capacity * sizeof **items);
        if (!next) undoing_out_of_memory();
        *items = next;
    }
    (*items)[(*count)++] = value;
}

static bool is_ancestor(int child_kind, int target_kind) {
    for (const short *up = es_kind_ancestors[child_kind]; *up >= 0; up++)
        if (*up == target_kind) return true;
    return false;
}

static bool is_child_of(esv other, esv target) {
    if (other.u.object == target.u.object || es_thing_of(other)->removed) return false;
    int other_kind = (int)other.u.object->kind;
    int target_kind = (int)target.u.object->kind;
    int matches = 0;
    int match_place = -1;
    for (int field = 0; field < es_field_count; field++) {
        int fk = es_field_kinds[other_kind * es_field_count + field];
        if (fk >= 0 && is_ancestor(target_kind, fk)) {
            matches++;
            match_place = es_kind_fields[other_kind][field];
        }
    }
    if (matches != 1 || match_place < 0) return false;
    esv value = es_thing_of(other)->fields[match_place];
    return value.tag == ES_THING && value.u.object == target.u.object;
}

typedef struct {
    esv *all;
    size_t all_count;
    esv *order;
    size_t order_count, order_cap;
    es_object **visiting;
    size_t visit_count, visit_cap;
} es_collect;

static void collect_inside(es_collect *state, esv target) {
    if (has_object(state->visiting, state->visit_count, target.u.object)) return;
    push_object(&state->visiting, &state->visit_count, &state->visit_cap, target.u.object);
    for (size_t at = 0; at < state->all_count; at++) {
        if (is_child_of(state->all[at], target)) collect_inside(state, state->all[at]);
    }
    push_value(&state->order, &state->order_count, &state->order_cap, target);
}

int64_t es_retry_count(esv count) {
    if (!es_is_whole(count) || es_compare(count, es_int(1)) < 0) {
        esv parts[] = {es_words("\"Try up to\" needs a whole number of at least 1, not "),
                       es_show(count, 'n'), es_words(".")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_COUNT, true);
    }
    return count.tag == ES_BIG ? INT64_MAX : count.u.num;
}

void es_remove_thing_and_inside(esv root) {
    es_alive(root);
    es_collect state = {0};
    es_object **seen = NULL;
    size_t all_cap = 0, seen_count = 0, seen_cap = 0;
    for (int kind = 0; kind < es_kind_count; kind++) {
        for (size_t at = 0; at < es_groups[kind].count; at++) {
            esv item = es_groups[kind].items[at];
            if (!has_object(seen, seen_count, item.u.object)) {
                push_object(&seen, &seen_count, &seen_cap, item.u.object);
                push_value(&state.all, &state.all_count, &all_cap, item);
            }
        }
    }
    free(seen);
    collect_inside(&state, root);
    free(state.all);
    free(state.visiting);
    es_object **skip = malloc(state.order_count * sizeof *skip);
    if (!skip) undoing_out_of_memory();
    for (size_t at = 0; at < state.order_count; at++) skip[at] = state.order[at].u.object;

    es_attempt attempt;
    es_try(&attempt, false);
    if (!setjmp(attempt.place)) {
        for (size_t at = 0; at < state.order_count; at++) {
            if (!es_thing_of(state.order[at])->removed)
                es_remove_thing_skip(state.order[at], skip, state.order_count);
        }
        es_tried(&attempt);
        free(skip);
        free(state.order);
    } else {
        es_failed(&attempt);
        free(skip);
        free(state.order);
        es_raise_now();
    }
}
