#include "es_program_reactions.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { ES_REACTION_LIMIT = 200, ES_KEEP_ROUNDS = 10 };

typedef struct {
    int kind;
    int watch_id;
    esv *target_slot;
    es_watch_fn test;
    es_react_fn run;
    const char *text;
    int8_t becomes;
    bool local;
} es_reaction;

typedef struct {
    esv thing;
    esv was;
} es_noted_item;

typedef struct {
    int kind;
    int watch_id;
    esv *target_slot;
    es_watch_fn test;
    es_noted_item *items;
    size_t count;
} es_noted_group;

typedef struct {
    es_noted_group *groups;
    size_t count;
} es_noted;

typedef struct {
    es_keeper_fn run;
    int keep_line;
} es_keeper;

typedef struct {
    es_settler_fn run;
    int heading_line;
} es_settler;

typedef struct {
    int kind;
    int field;
    const char *text;
    char type;
} es_unique_rule;

typedef struct {
    const char *text;
    esv name;
} es_chain_entry;

typedef struct {
    uint32_t serial;
    size_t order;
    esv thing;
} es_due_item;

typedef struct {
    es_due_item *items;
    size_t count, capacity;
} es_due_list;

typedef struct {
    size_t rx_count, keeper_count, settler_count, unique_count, chain_count;
    size_t noted_count, due_count;
    int reacting;
    bool settling, changed;
} es_rx_snapshot;

bool es_changed;
size_t es_rx_count;

static es_reaction *reactions;
static size_t rx_capacity;

static es_keeper *keepers;
static size_t keeper_count, keeper_capacity;

static es_settler *settlers;
static size_t settler_count, settler_capacity;

static es_unique_rule *unique_rules;
static size_t unique_count, unique_capacity;

static es_chain_entry *chain;
static size_t chain_count, chain_capacity;

static esv *keep_changes;
static size_t keep_change_count, keep_change_capacity;
static bool keep_moved;

static es_noted *noted_stack;
static size_t noted_count, noted_capacity;

static es_due_list *due_stack;
static size_t due_count, due_capacity;

static es_rx_snapshot *snapshots;
static size_t snapshot_count, snapshot_capacity;

static int reacting;
static bool settling;

static _Noreturn void oom(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static void *alloc_mem(size_t size) {
    void *out = calloc(1, size ? size : 1);
    if (!out) oom();
    return out;
}

static void *grow_mem(void *old, size_t size) {
    void *out = realloc(old, size);
    if (!out) oom();
    return out;
}

static void free_noted(es_noted *noted) {
    for (size_t g = 0; g < noted->count; g++) {
        for (size_t i = 0; i < noted->groups[g].count; i++) {
            es_let_go(noted->groups[g].items[i].thing);
            es_let_go(noted->groups[g].items[i].was);
        }
        free(noted->groups[g].items);
    }
    free(noted->groups);
    noted->groups = NULL;
    noted->count = 0;
}

static void free_due(es_due_list *due) {
    for (size_t i = 0; i < due->count; i++) es_let_go(due->items[i].thing);
    free(due->items);
    due->items = NULL;
    due->count = 0;
    due->capacity = 0;
}

static void clear_keep_changes(void) {
    for (size_t i = 0; i < keep_change_count; i++) es_let_go(keep_changes[i]);
    keep_change_count = 0;
}

static void save_rx(es_attempt *attempt) {
    if (snapshot_count == snapshot_capacity) {
        snapshot_capacity = snapshot_capacity ? snapshot_capacity * 2 : 16;
        snapshots = grow_mem(snapshots, snapshot_capacity * sizeof *snapshots);
    }
    attempt->rx_mark = snapshot_count;
    snapshots[snapshot_count++] = (es_rx_snapshot){
        .rx_count = es_rx_count,
        .keeper_count = keeper_count,
        .settler_count = settler_count,
        .unique_count = unique_count,
        .chain_count = chain_count,
        .noted_count = noted_count,
        .due_count = due_count,
        .reacting = reacting,
        .settling = settling,
        .changed = es_changed,
    };
}

static void tried_rx(es_attempt *attempt) {
    if (attempt->rx_mark < snapshot_count) snapshot_count = attempt->rx_mark;
}

static void restore_rx(es_attempt *attempt) {
    es_rx_snapshot snap = snapshots[attempt->rx_mark];
    snapshot_count = attempt->rx_mark;
    while (noted_count > snap.noted_count) free_noted(&noted_stack[--noted_count]);
    while (due_count > snap.due_count) free_due(&due_stack[--due_count]);
    while (chain_count > snap.chain_count) es_let_go(chain[--chain_count].name);
    reacting = snap.reacting;
    settling = snap.settling;
    if (!settling) clear_keep_changes();
    if (!attempt->keeps) {
        es_rx_count = snap.rx_count;
        keeper_count = snap.keeper_count;
        settler_count = snap.settler_count;
        unique_count = snap.unique_count;
        es_changed = snap.changed;
    }
}

static bool has_ancestor(uint32_t kind, int target) {
    for (const short *up = es_kind_ancestors[kind]; *up >= 0; up++)
        if (*up == target) return true;
    return false;
}

static _Noreturn void fail_unique_existing(const es_unique_rule *rule, esv other, esv val) {
    esv parts[] = {
        es_words("This breaks \""), es_words(rule->text), es_words("\": "),
        es_thing_of(other)->name, es_words(" already has "), es_words(es_field_names[rule->field]),
        es_words(" "), es_show(val, rule->type), es_words("."),
    };
    es_fail(es_join(parts, 9), es_nothing(), ES_T_RULE, true);
}

bool es_unique_clash(esv *message) {
    for (size_t u = 0; u < unique_count; u++) {
        const es_unique_rule *rule = &unique_rules[u];
        const es_group *group = &es_groups[rule->kind];
        for (size_t i = 0; i < group->count; i++) {
            esv one = group->items[i];
            if (es_thing_of(one)->removed) continue;
            esv val = *es_field(one, rule->field);
            if (val.tag == ES_NOTHING) continue;
            for (size_t j = 0; j < i; j++) {
                esv other = group->items[j];
                if (es_thing_of(other)->removed || !es_equal(*es_field(other, rule->field), val)) continue;
                esv parts[] = {
                    es_words("This breaks \""), es_words(rule->text), es_words("\": "),
                    es_thing_of(other)->name, es_words(" and "), es_thing_of(one)->name, es_words(" both have "),
                    es_words(es_field_names[rule->field]), es_words(" "), es_show(val, rule->type), es_words("."),
                };
                *message = es_join(parts, 11);
                return true;
            }
        }
    }
    return false;
}

static void check_unique_create(esv thing) {
    uint32_t kind = thing.u.object->kind;
    for (size_t u = 0; u < unique_count; u++) {
        const es_unique_rule *rule = &unique_rules[u];
        if (!has_ancestor(kind, rule->kind)) continue;
        esv val = *es_field(thing, rule->field);
        if (val.tag == ES_NOTHING) continue;
        const es_group *group = &es_groups[rule->kind];
        for (size_t i = 0; i < group->count; i++) {
            esv other = group->items[i];
            if (other.u.object == thing.u.object || es_thing_of(other)->removed) continue;
            esv oval = *es_field(other, rule->field);
            if (oval.tag != ES_NOTHING && es_equal(oval, val)) fail_unique_existing(rule, other, val);
        }
    }
}

static void check_unique_change(esv thing, int field, esv value) {
    if (value.tag == ES_NOTHING) return;
    uint32_t kind = thing.u.object->kind;
    for (size_t u = 0; u < unique_count; u++) {
        const es_unique_rule *rule = &unique_rules[u];
        if (rule->field != field || !has_ancestor(kind, rule->kind)) continue;
        const es_group *group = &es_groups[rule->kind];
        for (size_t i = 0; i < group->count; i++) {
            esv other = group->items[i];
            if (other.u.object == thing.u.object || es_thing_of(other)->removed) continue;
            esv oval = *es_field(other, field);
            if (oval.tag != ES_NOTHING && es_equal(oval, value)) fail_unique_existing(rule, other, value);
        }
    }
}

static void settle_step(void);
static void keep_up(void);

void es_reactions_init(void) {
    es_hook_try = save_rx;
    es_hook_tried = tried_rx;
    es_hook_failed = restore_rx;
    es_hook_settle = settle_step;
    es_hook_keep = keep_up;
}

void es_add_unique_rule(int kind, int field, const char *text, char type) {
    es_hook_create = check_unique_create;
    es_hook_change = check_unique_change;
    const es_group *group = &es_groups[kind];
    for (size_t i = 0; i < group->count; i++) {
        esv thing = group->items[i];
        if (es_thing_of(thing)->removed) continue;
        esv val = *es_field(thing, field);
        if (val.tag == ES_NOTHING) continue;
        for (size_t j = 0; j < i; j++) {
            esv other = group->items[j];
            if (es_thing_of(other)->removed) continue;
            esv oval = *es_field(other, field);
            if (oval.tag != ES_NOTHING && es_equal(oval, val)) {
                esv parts[] = {
                    es_words("This breaks \""), es_words(text), es_words("\": "),
                    es_thing_of(other)->name, es_words(" and "), es_thing_of(thing)->name,
                    es_words(" both have "), es_words(es_field_names[field]), es_words(" "),
                    es_show(val, type), es_words("."),
                };
                es_fail(es_join(parts, 11), es_nothing(), ES_T_RULE, true);
            }
        }
    }
    if (unique_count == unique_capacity) {
        unique_capacity = unique_capacity ? unique_capacity * 2 : 8;
        unique_rules = grow_mem(unique_rules, unique_capacity * sizeof *unique_rules);
    }
    unique_rules[unique_count++] = (es_unique_rule){kind, field, text, type};
}

void es_add_reaction(int kind, int watch_id, esv *target_slot, es_watch_fn test, es_react_fn run,
                     const char *text, int8_t becomes, bool local) {
    if (es_rx_count == rx_capacity) {
        rx_capacity = rx_capacity ? rx_capacity * 2 : 16;
        reactions = grow_mem(reactions, rx_capacity * sizeof *reactions);
    }
    reactions[es_rx_count++] = (es_reaction){kind, watch_id, target_slot, test, run, text, becomes, local};
    es_changed = true;
}

void es_add_keeper(es_keeper_fn run, int keep_line) {
    if (keeper_count == keeper_capacity) {
        keeper_capacity = keeper_capacity ? keeper_capacity * 2 : 8;
        keepers = grow_mem(keepers, keeper_capacity * sizeof *keepers);
    }
    keepers[keeper_count++] = (es_keeper){run, keep_line};
    es_changed = true;
}

void es_add_settler(es_settler_fn run, int heading_line) {
    if (settler_count == settler_capacity) {
        settler_capacity = settler_capacity ? settler_capacity * 2 : 8;
        settlers = grow_mem(settlers, settler_capacity * sizeof *settlers);
    }
    settlers[settler_count++] = (es_settler){run, heading_line};
}

static bool has_group(const es_noted *noted, int kind, int watch_id, esv *target_slot) {
    for (size_t i = 0; i < noted->count; i++) {
        const es_noted_group *g = &noted->groups[i];
        if (g->kind == kind && g->watch_id == watch_id && g->target_slot == target_slot) return true;
    }
    return false;
}

size_t es_noting(esv focus) {
    if (!es_rx_count) return 0;
    if (noted_count == noted_capacity) {
        noted_capacity = noted_capacity ? noted_capacity * 2 : 16;
        noted_stack = grow_mem(noted_stack, noted_capacity * sizeof *noted_stack);
    }
    size_t idx = noted_count++;
    noted_stack[idx] = (es_noted){alloc_mem(es_rx_count * sizeof(es_noted_group)), 0};
    size_t total = 0;
    for (size_t i = 0; i < es_rx_count; i++) {
        const es_reaction *r = &reactions[i];
        es_noted *out = &noted_stack[idx];
        if (has_group(out, r->kind, r->watch_id, r->target_slot)) continue;
        esv single = es_nothing();
        const esv *src = NULL;
        size_t count = 0;
        if (focus.tag == ES_THING && r->local) {
            es_thing *ft = es_thing_of(focus);
            if (ft->removed || ft->head.kind != (uint32_t)r->kind) continue;
            if (r->target_slot != NULL) {
                esv target = *r->target_slot;
                if (target.tag != ES_THING || target.u.object != focus.u.object) continue;
            }
            single = focus;
            src = &single;
            count = 1;
        } else if (r->target_slot == NULL) {
            src = es_groups[r->kind].items;
            count = es_groups[r->kind].count;
        } else {
            esv one = *r->target_slot;
            if (one.tag == ES_THING && !es_thing_of(one)->removed) {
                single = one;
                src = &single;
                count = 1;
            }
        }
        size_t gidx = out->count++;
        es_noted_group *g = &out->groups[gidx];
        g->kind = r->kind;
        g->watch_id = r->watch_id;
        g->target_slot = r->target_slot;
        g->test = r->test;
        g->items = count ? alloc_mem(count * sizeof(es_noted_item)) : NULL;
        g->count = 0;
        for (size_t k = 0; k < count; k++) {
            esv thing = src[k];
            if (es_thing_of(thing)->removed) continue;
            size_t mark = es_pool_count;
            esv was = r->test(thing);
            out = &noted_stack[idx];
            g = &out->groups[gidx];
            g->items[g->count].thing = es_hold(thing);
            g->items[g->count].was = es_hold(was);
            g->count++;
            es_tidy(mark);
        }
        total += noted_stack[idx].groups[gidx].count;
    }
    if (!total) {
        free_noted(&noted_stack[--noted_count]);
        return 0;
    }
    return idx + 1;
}

static void push_due(es_due_list *due, uint32_t serial, size_t order, esv thing) {
    if (due->count == due->capacity) {
        due->capacity = due->capacity ? due->capacity * 2 : 16;
        due->items = grow_mem(due->items, due->capacity * sizeof *due->items);
    }
    due->items[due->count++] = (es_due_item){serial, order, es_hold(thing)};
}

static int compare_due(const void *left, const void *right) {
    const es_due_item *a = left, *b = right;
    if (a->serial != b->serial) return a->serial < b->serial ? -1 : 1;
    return a->order < b->order ? -1 : a->order > b->order;
}

static void push_chain(const char *text, esv name) {
    if (chain_count == chain_capacity) {
        chain_capacity = chain_capacity ? chain_capacity * 2 : 32;
        chain = grow_mem(chain, chain_capacity * sizeof *chain);
    }
    chain[chain_count++] = (es_chain_entry){text, es_hold(name)};
}

static void pop_chain(void) {
    es_let_go(chain[--chain_count].name);
}

static bool same_chain_step(size_t a, size_t b) {
    return !strcmp(chain[a].text, chain[b].text) && es_equal(chain[a].name, chain[b].name);
}

static bool same_chain_span(size_t a, size_t b, size_t len) {
    for (size_t i = 0; i < len; i++)
        if (!same_chain_step(a + i, b + i)) return false;
    return true;
}

static esv reaction_limit_message(void) {
    esv prefix = es_words("Reactions keep setting off reactions; I stopped after 200 levels, ");
    for (size_t size = 1; size <= chain_count / 2; size++) {
        if (!same_chain_span(chain_count - size, chain_count - 2 * size, size)) continue;
        size_t start = same_chain_span(0, size, size) ? 0 : chain_count - size;
        esv out = es_words("in this circle: ");
        for (size_t i = 0; i < size; i++) {
            esv step[] = {out, es_words(i ? ", then \"" : "\""), es_words(chain[start + i].text),
                          es_words("\" ("), chain[start + i].name, es_words(")")};
            out = es_join(step, 6);
        }
        esv all[] = {prefix, out, es_words(", and round again.")};
        return es_join(all, 3);
    }
    esv tail[] = {prefix, es_words("at \""), es_words(chain[chain_count - 1].text), es_words("\".")};
    return es_join(tail, 4);
}

void es_react(size_t mark, int trigger_line) {
    size_t nidx = mark - 1;
    if (due_count == due_capacity) {
        due_capacity = due_capacity ? due_capacity * 2 : 16;
        due_stack = grow_mem(due_stack, due_capacity * sizeof *due_stack);
    }
    size_t didx = due_count++;
    due_stack[didx] = (es_due_list){0};
    size_t gcount = noted_stack[nidx].count;
    for (size_t gi = 0; gi < gcount; gi++) {
        size_t icount = noted_stack[nidx].groups[gi].count;
        for (size_t ii = 0; ii < icount; ii++) {
            es_noted_group *g = &noted_stack[nidx].groups[gi];
            esv thing = g->items[ii].thing;
            if (es_thing_of(thing)->removed) continue;
            size_t pool_mark = es_pool_count;
            esv now = g->test(thing);
            g = &noted_stack[nidx].groups[gi];
            bool same = es_equal(now, g->items[ii].was);
            bool truth = now.tag == ES_BOOL && es_true(now);
            es_tidy(pool_mark);
            if (same) continue;
            for (size_t order = 0; order < es_rx_count; order++) {
                es_reaction *r = &reactions[order];
                if (r->kind == g->kind && r->watch_id == g->watch_id && r->target_slot == g->target_slot) {
                    if (r->becomes < 0 || (r->becomes != 0) == truth) {
                        push_due(&due_stack[didx], es_thing_of(thing)->serial, order, thing);
                    }
                }
            }
        }
    }
    free_noted(&noted_stack[nidx]);
    noted_count = nidx;
    if (due_stack[didx].count > 1) {
        qsort(due_stack[didx].items, due_stack[didx].count, sizeof *due_stack[didx].items, compare_due);
    }
    size_t total = due_stack[didx].count;
    for (size_t i = 0; i < total; i++) {
        esv thing = due_stack[didx].items[i].thing;
        es_reaction *r = &reactions[due_stack[didx].items[i].order];
        if (es_thing_of(thing)->removed) continue;
        reacting++;
        push_chain(r->text, es_thing_of(thing)->name);
        if (reacting > ES_REACTION_LIMIT) {
            es_fail(reaction_limit_message(),
                    es_words("Look for a reaction that undoes what set it off, or that sets itself off again."),
                    ES_T_DEPTH, false);
        }
        r->run(thing, trigger_line);
        pop_chain();
        reacting--;
    }
    free_due(&due_stack[didx]);
    due_count = didx;
}

void es_keep_note(esv label) {
    if (keep_change_count == keep_change_capacity) {
        keep_change_capacity = keep_change_capacity ? keep_change_capacity * 2 : 16;
        keep_changes = grow_mem(keep_changes, keep_change_capacity * sizeof *keep_changes);
    }
    keep_changes[keep_change_count++] = es_hold(label);
}

void es_keep_change(esv thing, int field, esv value, char type) {
    esv *place = es_field(thing, field);
    esv old = es_keep(es_pool_count, *place);
    if (es_equal(old, value)) return;
    es_alive(value);
    es_write(place, value);
    int broken = es_kind_rules[thing.u.object->kind](thing);
    if (broken >= 0) {
        esv hint_parts[] = {es_words("("), es_thing_of(thing)->name, es_words("'s "),
                            es_words(es_field_names[field]), es_words(" is kept as "),
                            es_show(value, type), es_words(".)")};
        esv hint = es_join(hint_parts, 7);
        es_write(place, old);
        esv msg_parts[] = {es_words("That would break a rule: \""), es_words(es_rule_texts[broken]), es_words("\"")};
        es_fail(es_join(msg_parts, 3), hint, ES_T_RULE, true);
    }
    esv label_parts[] = {es_thing_of(thing)->name, es_words("'s "), es_words(es_field_names[field])};
    es_keep_note(es_join(label_parts, 3));
}

void es_keep_mark(esv thing, int mark, bool on, const char *adj_name) {
    if (es_marked(thing, mark) == on) return;
    es_mark(thing, mark, on);
    esv label_parts[] = {es_thing_of(thing)->name, es_words(" being "), es_words(adj_name)};
    es_keep_note(es_join(label_parts, 3));
}

static esv join_unique_names(void) {
    esv *unique = alloc_mem(keep_change_count * sizeof(esv));
    size_t count = 0;
    for (size_t i = 0; i < keep_change_count; i++) {
        bool seen = false;
        for (size_t j = 0; j < count; j++)
            if (es_equal(unique[j], keep_changes[i])) {
                seen = true;
                break;
            }
        if (!seen) unique[count++] = keep_changes[i];
    }
    esv out = count ? unique[0] : es_words("");
    for (size_t i = 1; i < count; i++) {
        esv parts[] = {out, es_words(i + 1 == count ? " and " : ", "), unique[i]};
        out = es_join(parts, 3);
    }
    free(unique);
    return out;
}

static void run_keepers(void) {
    for (int round = 0; round < ES_KEEP_ROUNDS; round++) {
        clear_keep_changes();
        for (size_t i = 0; i < keeper_count; i++) {
            es_keeper k = keepers[i];
            es_changed = true;
            size_t note = es_rx_count ? es_noting(es_nothing()) : 0;
            k.run();
            if (note) es_react(note, k.keep_line);
        }
        if (!keep_change_count) return;
        keep_moved = true;
    }
    esv names = join_unique_names();
    esv msg_parts[] = {
        es_words("These kept values would not settle: after 10 rounds, "),
        names,
        es_words(" still changed."),
    };
    esv msg = es_join(msg_parts, 3);
    clear_keep_changes();
    es_fail(msg,
            es_words("Look for kept values that are worked out from each other in a circle."),
            ES_T_KEEP_ROUNDS, false);
}

void es_settle(int turn_line) {
    if (settling || !es_changed || (!keeper_count && !settler_count)) return;
    es_changed = false;
    settling = true;
    es_frame frame;
    if (turn_line >= 0) {
        es_enter(&frame, NULL, 0, turn_line, false);
        es_line = turn_line;
    }
    if (keeper_count) run_keepers();
    es_changed = false;
    for (size_t i = 0; i < settler_count; i++) {
        settlers[i].run(settlers[i].heading_line);
    }
    if (es_changed && keeper_count) run_keepers();
    if (turn_line >= 0) es_leave(&frame);
    settling = false;
    es_changed = false;
}

static void settle_step(void) {
    size_t base = es_pool_count;
    es_settle(-1);
    es_tidy(base);
}

static void keep_up(void) {
    if (!keeper_count || settling) return;
    size_t base = es_pool_count;
    bool changed = es_changed;
    keep_moved = false;
    run_keepers();
    es_changed = changed || keep_moved;
    es_tidy(base);
}
