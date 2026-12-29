#if !defined(_WIN32) && !defined(_POSIX_C_SOURCE)
#define _POSIX_C_SOURCE 200809L
#endif

#include "es_program_time.h"

#if !defined(ES_STRAND_SUPPORT)

void es_time_init(esv *globals, size_t global_count, bool shared) {
    (void)globals;
    (void)global_count;
    (void)shared;
}
void es_time_run(void (*program)(void)) { program(); }
void es_time_wait(esv seconds) { (void)seconds; }
void es_time_check_every(esv seconds) { (void)seconds; }
void es_time_wait_delay(esv seconds) { (void)seconds; }
void es_time_wait_until(bool (*cond)(void *env), void *env, int line, const char *line_text) {
    (void)cond;
    (void)env;
    (void)line;
    (void)line_text;
}
void es_time_spawn(void (*fn)(void *env), void (*free_env)(void *env), void *env) {
    (void)fn;
    if (free_env) free_env(env);
}
void es_time_join(const es_strand_work *works, size_t count) {
    (void)works;
    (void)count;
}
void es_time_join_bounded(const es_strand_work *works, size_t count, esv limit_val) {
    (void)works;
    (void)count;
    (void)limit_val;
}
void es_time_race(const es_strand_work *works, size_t count) {
    (void)works;
    (void)count;
}
es_limit_t *es_time_limit_push(bool has_seconds, esv seconds, bool (*cond)(void *env), void *cond_env,
                               const char *cond_text, int line) {
    (void)has_seconds;
    (void)seconds;
    (void)cond;
    (void)cond_env;
    (void)cond_text;
    (void)line;
    return NULL;
}
void es_time_limit_check(es_limit_t *limit) { (void)limit; }
void es_time_limit_pop(es_limit_t *limit) { (void)limit; }
bool es_time_matches_limit(const es_limit_t *limit) {
    (void)limit;
    return true;
}
es_hold_guard es_time_hold_begin(bool may_wait) {
    es_hold_guard g = {NULL, 0, false};
    (void)may_wait;
    return g;
}
void es_time_hold_end(es_hold_guard guard, bool kept) {
    (void)guard;
    (void)kept;
}
void es_time_note_add(esv *place, esv delta) {
    (void)place;
    (void)delta;
}
bool es_time_is_abandoned(void) { return false; }
bool es_time_shared(void) { return false; }

#else

#include "es_program_reactions.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
typedef CRITICAL_SECTION es_tmutex_t;
typedef CONDITION_VARIABLE es_tcond_t;
typedef HANDLE es_tthread_t;
static void tmutex_init(es_tmutex_t *m) { InitializeCriticalSection(m); }
static void tmutex_destroy(es_tmutex_t *m) { DeleteCriticalSection(m); }
static void tmutex_lock(es_tmutex_t *m) { EnterCriticalSection(m); }
static void tmutex_unlock(es_tmutex_t *m) { LeaveCriticalSection(m); }
static void tcond_init(es_tcond_t *c) { InitializeConditionVariable(c); }
static void tcond_destroy(es_tcond_t *c) { (void)c; }
static void tcond_wait(es_tcond_t *c, es_tmutex_t *m) { SleepConditionVariableCS(c, m, INFINITE); }
static void tcond_signal(es_tcond_t *c) { WakeConditionVariable(c); }
static void tcond_broadcast(es_tcond_t *c) { WakeAllConditionVariable(c); }
static double raw_monotonic(void) {
    static LARGE_INTEGER freq;
    LARGE_INTEGER now;
    if (!freq.QuadPart) QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    return (double)now.QuadPart / (double)freq.QuadPart;
}
static void sleep_seconds(double sec) {
    if (sec <= 0.0) return;
    DWORD ms = (DWORD)(sec * 1000.0 + 0.5);
    Sleep(ms > 0 ? ms : 1);
}
#else
#include <errno.h>
#include <pthread.h>
#include <time.h>
typedef pthread_mutex_t es_tmutex_t;
typedef pthread_cond_t es_tcond_t;
typedef pthread_t es_tthread_t;
static void tmutex_init(es_tmutex_t *m) { pthread_mutex_init(m, NULL); }
static void tmutex_destroy(es_tmutex_t *m) { pthread_mutex_destroy(m); }
static void tmutex_lock(es_tmutex_t *m) { pthread_mutex_lock(m); }
static void tmutex_unlock(es_tmutex_t *m) { pthread_mutex_unlock(m); }
static void tcond_init(es_tcond_t *c) { pthread_cond_init(c, NULL); }
static void tcond_destroy(es_tcond_t *c) { pthread_cond_destroy(c); }
static void tcond_wait(es_tcond_t *c, es_tmutex_t *m) { pthread_cond_wait(c, m); }
static void tcond_signal(es_tcond_t *c) { pthread_cond_signal(c); }
static void tcond_broadcast(es_tcond_t *c) { pthread_cond_broadcast(c); }
static double raw_monotonic(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (double)ts.tv_sec + (double)ts.tv_nsec * 1e-9;
}
static void sleep_seconds(double sec) {
    struct timespec req, rem;
    if (sec <= 0.0) return;
    req.tv_sec = (time_t)sec;
    req.tv_nsec = (long)((sec - (double)req.tv_sec) * 1e9);
    if (req.tv_nsec < 0) req.tv_nsec = 0;
    if (req.tv_nsec >= 1000000000L) {
        req.tv_sec += 1;
        req.tv_nsec -= 1000000000L;
    }
    while (nanosleep(&req, &rem) == -1 && errno == EINTR) req = rem;
}
#endif

static void *xcalloc(size_t n, size_t sz) {
    void *p = calloc(n ? n : 1, sz);
    if (!p) {
        fflush(stdout);
        fputs("\nThe program needs more memory than there is.\n", stderr);
        exit(1);
    }
    return p;
}

static void *xrealloc(void *p, size_t sz) {
    void *q = realloc(p, sz ? sz : 1);
    if (!q) {
        fflush(stdout);
        fputs("\nThe program needs more memory than there is.\n", stderr);
        exit(1);
    }
    return q;
}

static double esv_to_double(esv v) {
    if (v.tag == ES_NUMBER) return (double)v.u.num / (double)v.den;
    if (v.tag == ES_BIG) {
        esv txt = es_show(v, 'M');
        const char *s = ((es_text_object *)txt.u.object)->bytes;
        const char *slash = strchr(s, '/');
        if (!slash) return strtod(s, NULL);
        return strtod(s, NULL) / strtod(slash + 1, NULL);
    }
    return 0.0;
}

static bool same_esv(esv a, esv b) {
    if (a.tag != b.tag) {
        if ((a.tag == ES_NUMBER || a.tag == ES_BIG) && (b.tag == ES_NUMBER || b.tag == ES_BIG))
            return es_equal(a, b);
        return false;
    }
    if (a.tag == ES_NOTHING) return true;
    if (a.tag == ES_BOOL) return a.u.num == b.u.num;
    if (a.tag == ES_NUMBER) return a.u.num == b.u.num && a.den == b.den;
    if (a.tag == ES_THING) return a.u.object == b.u.object;
    return es_equal(a, b);
}

static bool is_numeric(esv v) {
    return v.tag == ES_NUMBER || v.tag == ES_BIG;
}

typedef struct {
    esv *place;
    esv delta;
} hold_add_t;

typedef struct {
    es_thing *thing;
    esv thing_val;
    int kind;
    int n_fields;
    esv *fields;
    uint64_t marks;
    bool removed;
} thing_snap_t;

typedef struct {
    esv *items;
    size_t count;
} group_snap_t;

typedef struct {
    esv *globals;
    size_t global_count;
    group_snap_t *groups;
    int kind_count;
    thing_snap_t *things;
    size_t thing_count;
} world_snap_t;

typedef enum {
    CHG_NEW = 0,
    CHG_FIELD_SET = 1,
    CHG_FIELD_ADD = 2,
    CHG_MARKS = 3,
    CHG_REMOVED = 4,
    CHG_GLOBAL_SET = 5,
    CHG_GLOBAL_ADD = 6
} change_kind_t;

typedef struct {
    change_kind_t kind;
    esv thing;
    int index;
    esv val;
    uint64_t add_marks;
    uint64_t rem_marks;
} change_t;

typedef struct {
    change_t *items;
    size_t count;
    size_t cap;
} change_list_t;

typedef struct {
    change_list_t changes;
    hold_add_t *adds;
    size_t add_count;
    esv **sets;
    size_t set_count;
} hold_mark_t;

typedef struct es_hold {
    world_snap_t snap;
    bool has_snap;
    bool changed_before;
    bool entered;
    change_list_t kept;
    hold_add_t *adds;
    size_t add_count;
    size_t add_cap;
    size_t add_floor;
    const char *lost;
    esv **sets;
    size_t set_count;
    size_t set_cap;
    hold_mark_t *marks;
    size_t mark_count;
    size_t mark_cap;
    struct es_hold *parent;
} es_hold_t;

typedef struct {
    esv *lines;
    bool *to_err;
    size_t count;
    size_t cap;
} out_buf_t;

struct es_limit {
    bool has_deadline;
    double deadline;
    esv seconds;
    bool (*test)(void *env);
    void *test_env;
    const char *cond_text;
    int line;
    int refcount;
};

typedef enum {
    ES_WAIT_NONE = 0,
    ES_WAIT_TIME = 1,
    ES_WAIT_UNTIL = 2,
    ES_WAIT_JOIN = 3,
    ES_WAIT_JOIN_ANY = 4,
    ES_WAIT_RACE = 5
} wait_kind_t;

typedef struct es_strand es_strand_t;

typedef struct {
    es_strand_t **strands;
    size_t count;
    es_strand_t *winner;
    es_strand_t *failed_last;
} es_race_t;

struct es_strand {
    uint64_t order;
    double since;
    wait_kind_t wait_kind;
    double wait_deadline;
    bool (*wait_cond)(void *env);
    void *wait_cond_env;
    int wait_line;
    const char *wait_line_text;
    es_strand_t **wait_children;
    size_t wait_child_count;
    es_race_t *wait_race;
    es_limit_t **limits;
    size_t limit_count;
    size_t limit_cap;
    es_hold_t *hold;
    out_buf_t *out_buf;
    bool alone;
    bool done;
    bool failed;
    bool abandoned;
    bool has_pending_error;
    es_problem pending_error;
    es_problem failure;
    es_strand_ctx ctx;
    void (*fn)(void *env);
    void (*free_env)(void *env);
    void *env;
    es_tthread_t thread;
    es_tcond_t wake;
    bool my_turn;
    bool thread_joined;
    int refs;
};

static esv *g_globals;
static size_t g_global_count;
static bool g_shared;
static bool g_simulated;
static double g_started;
static double g_sim_clock;
static bool g_running;
static bool g_ending;

static es_tmutex_t g_lock;
static es_tcond_t g_sched_wake;
static es_strand_t **g_strands;
static size_t g_strand_count;
static size_t g_strand_cap;
static uint64_t g_next_order;
static es_strand_t *g_current;
static es_strand_ctx g_sched_ctx;

static double clock_now(void) {
    if (g_simulated) return g_sim_clock;
    return raw_monotonic() - g_started;
}

static double g_handed_over;

static void hand_over(void) { g_handed_over = raw_monotonic(); }

static void take_over(void) { g_started += raw_monotonic() - g_handed_over; }

static int kind_field_count(int kind) {
    int n = 0;
    for (int f = 0; f < es_field_count; f++) {
        int place = es_kind_fields[kind][f];
        if (place >= n) n = place + 1;
    }
    return n;
}

static void change_list_clear(change_list_t *list) {
    for (size_t i = 0; i < list->count; i++) {
        es_let_go(list->items[i].thing);
        es_let_go(list->items[i].val);
    }
    free(list->items);
    list->items = NULL;
    list->count = 0;
    list->cap = 0;
}

static void change_list_push(change_list_t *list, change_t c) {
    if (list->count == list->cap) {
        list->cap = list->cap ? list->cap * 2 : 16;
        list->items = (change_t *)xrealloc(list->items, list->cap * sizeof *list->items);
    }
    c.thing = es_hold(c.thing);
    c.val = es_hold(c.val);
    list->items[list->count++] = c;
}

static void snap_free(world_snap_t *s) {
    for (size_t i = 0; i < s->global_count; i++) es_let_go(s->globals[i]);
    free(s->globals);
    for (int k = 0; k < s->kind_count; k++) {
        for (size_t i = 0; i < s->groups[k].count; i++) es_let_go(s->groups[k].items[i]);
        free(s->groups[k].items);
    }
    free(s->groups);
    for (size_t i = 0; i < s->thing_count; i++) {
        for (int f = 0; f < s->things[i].n_fields; f++) es_let_go(s->things[i].fields[f]);
        free(s->things[i].fields);
        es_let_go(s->things[i].thing_val);
    }
    free(s->things);
    memset(s, 0, sizeof *s);
}

static bool snap_has_thing(const world_snap_t *s, const es_thing *t) {
    for (size_t i = 0; i < s->thing_count; i++)
        if (s->things[i].thing == t) return true;
    return false;
}

static void snap_take(world_snap_t *s) {
    memset(s, 0, sizeof *s);
    s->global_count = g_global_count;
    if (g_global_count) {
        s->globals = (esv *)xcalloc(g_global_count, sizeof(esv));
        for (size_t i = 0; i < g_global_count; i++) s->globals[i] = es_hold(g_globals[i]);
    }
    s->kind_count = es_kind_count;
    if (es_kind_count > 0) {
        s->groups = (group_snap_t *)xcalloc((size_t)es_kind_count, sizeof(group_snap_t));
        size_t tcap = 0;
        for (int k = 0; k < es_kind_count; k++) {
            size_t cnt = es_groups[k].count;
            s->groups[k].count = cnt;
            if (cnt) {
                s->groups[k].items = (esv *)xcalloc(cnt, sizeof(esv));
                for (size_t i = 0; i < cnt; i++) {
                    esv tv = es_groups[k].items[i];
                    s->groups[k].items[i] = es_hold(tv);
                    es_thing *th = es_thing_of(tv);
                    if (!snap_has_thing(s, th)) {
                        if (s->thing_count == tcap) {
                            tcap = tcap ? tcap * 2 : 16;
                            s->things = (thing_snap_t *)xrealloc(s->things, tcap * sizeof *s->things);
                        }
                        int kind = (int)tv.u.object->kind;
                        int nf = kind_field_count(kind);
                        thing_snap_t ts;
                        ts.thing = th;
                        ts.thing_val = es_hold(tv);
                        ts.kind = kind;
                        ts.n_fields = nf;
                        ts.fields = nf ? (esv *)xcalloc((size_t)nf, sizeof(esv)) : NULL;
                        for (int f = 0; f < nf; f++) ts.fields[f] = es_hold(th->fields[f]);
                        ts.marks = th->marks;
                        ts.removed = th->removed;
                        s->things[s->thing_count++] = ts;
                    }
                }
            }
        }
    }
}

static void snap_restore(const world_snap_t *s) {
    for (size_t i = 0; i < s->global_count; i++) es_set(&g_globals[i], s->globals[i]);
    for (int k = 0; k < s->kind_count; k++) {
        for (size_t i = 0; i < es_groups[k].count; i++) es_let_go(es_groups[k].items[i]);
        size_t cnt = s->groups[k].count;
        if (cnt > es_groups[k].capacity) {
            es_groups[k].capacity = cnt;
            es_groups[k].items = (esv *)xrealloc(es_groups[k].items, cnt * sizeof(esv));
        }
        es_groups[k].count = cnt;
        for (size_t i = 0; i < cnt; i++) es_groups[k].items[i] = es_hold(s->groups[k].items[i]);
    }
    for (size_t i = 0; i < s->thing_count; i++) {
        const thing_snap_t *ts = &s->things[i];
        for (int f = 0; f < ts->n_fields; f++) es_set(&ts->thing->fields[f], ts->fields[f]);
        ts->thing->marks = ts->marks;
        ts->thing->removed = ts->removed;
    }
}

static bool hold_is_set(const es_hold_t *h, esv *place) {
    for (size_t i = 0; i < h->set_count; i++)
        if (h->sets[i] == place) return true;
    return false;
}

static void hold_mark_set(es_hold_t *h, esv *place) {
    if (hold_is_set(h, place)) return;
    if (h->set_count == h->set_cap) {
        h->set_cap = h->set_cap ? h->set_cap * 2 : 16;
        h->sets = (esv **)xrealloc(h->sets, h->set_cap * sizeof *h->sets);
    }
    h->sets[h->set_count++] = place;
}

static hold_add_t *hold_find_add(es_hold_t *h, esv *place, size_t from) {
    for (size_t i = from; i < h->add_count; i++)
        if (h->adds[i].place == place) return &h->adds[i];
    return NULL;
}

static void hold_journal(es_hold_t *h, esv *place, esv delta) {
    hold_add_t *a = hold_find_add(h, place, h->add_floor);
    if (a) {
        es_set(&a->delta, es_add(a->delta, delta));
        return;
    }
    if (h->add_count == h->add_cap) {
        h->add_cap = h->add_cap ? h->add_cap * 2 : 16;
        h->adds = (hold_add_t *)xrealloc(h->adds, h->add_cap * sizeof *h->adds);
    }
    h->adds[h->add_count].place = place;
    h->adds[h->add_count].delta = es_hold(delta);
    h->add_count++;
}

static bool hold_is_pure_add(es_hold_t *h, esv *place, esv old_val, esv new_val, esv *out_delta) {
    if (hold_is_set(h, place)) return false;
    hold_add_t *a = hold_find_add(h, place, 0);
    if (!a) {
        hold_mark_set(h, place);
        return false;
    }
    if (is_numeric(old_val) && is_numeric(new_val) && is_numeric(a->delta)) {
        esv sum = a->delta;
        for (hold_add_t *more = a + 1; more < h->adds + h->add_count; more++)
            if (more->place == place) sum = es_add(sum, more->delta);
        esv diff = es_subtract(new_val, old_val);
        if (es_equal(diff, sum)) {
            *out_delta = sum;
            return true;
        }
    }
    hold_mark_set(h, place);
    return false;
}

static change_list_t hold_diff(es_hold_t *h) {
    change_list_t out = {NULL, 0, 0};
    for (size_t i = 0; i < h->snap.thing_count; i++) {
        const thing_snap_t *ts = &h->snap.things[i];
        es_thing *th = ts->thing;
        for (int f = 0; f < ts->n_fields; f++) {
            esv cur = th->fields[f];
            esv old = ts->fields[f];
            if (!same_esv(cur, old)) {
                esv delta = es_nothing();
                if (hold_is_pure_add(h, &th->fields[f], old, cur, &delta)) {
                    change_t c = {CHG_FIELD_ADD, ts->thing_val, f, delta, 0, 0};
                    change_list_push(&out, c);
                } else {
                    change_t c = {CHG_FIELD_SET, ts->thing_val, f, cur, 0, 0};
                    change_list_push(&out, c);
                }
            }
        }
        if (th->marks != ts->marks) {
            change_t c = {CHG_MARKS, ts->thing_val, 0, es_nothing(), th->marks & ~ts->marks, ts->marks & ~th->marks};
            change_list_push(&out, c);
        }
        if (th->removed && !ts->removed) {
            change_t c = {CHG_REMOVED, ts->thing_val, 0, es_nothing(), 0, 0};
            change_list_push(&out, c);
        }
    }
    for (int k = 0; k < es_kind_count; k++) {
        for (size_t i = 0; i < es_groups[k].count; i++) {
            esv tv = es_groups[k].items[i];
            if ((int)tv.u.object->kind != k) continue;
            if (!snap_has_thing(&h->snap, es_thing_of(tv))) {
                change_t c = {CHG_NEW, tv, k, es_nothing(), 0, 0};
                change_list_push(&out, c);
            }
        }
    }
    for (size_t i = 0; i < h->snap.global_count; i++) {
        esv cur = g_globals[i];
        esv old = h->snap.globals[i];
        if (!same_esv(cur, old)) {
            esv delta = es_nothing();
            if (hold_is_pure_add(h, &g_globals[i], old, cur, &delta)) {
                change_t c = {CHG_GLOBAL_ADD, es_nothing(), (int)i, delta, 0, 0};
                change_list_push(&out, c);
            } else {
                change_t c = {CHG_GLOBAL_SET, es_nothing(), (int)i, cur, 0, 0};
                change_list_push(&out, c);
            }
        }
    }
    return out;
}

static void group_add_unique(es_group *g, esv tv) {
    for (size_t i = 0; i < g->count; i++)
        if (g->items[i].u.object == tv.u.object) return;
    if (g->count == g->capacity) {
        g->capacity = g->capacity ? g->capacity * 2 : 8;
        g->items = (esv *)xrealloc(g->items, g->capacity * sizeof(esv));
    }
    g->items[g->count++] = es_hold(tv);
}

static void group_remove(es_group *g, esv tv) {
    for (size_t i = 0; i < g->count; i++) {
        if (g->items[i].u.object == tv.u.object) {
            es_let_go(g->items[i]);
            memmove(&g->items[i], &g->items[i + 1], (g->count - i - 1) * sizeof(esv));
            g->count--;
            return;
        }
    }
}

static void hold_apply(const change_list_t *list) {
    for (size_t i = 0; i < list->count; i++) {
        const change_t *c = &list->items[i];
        if (c->kind == CHG_NEW) {
            es_thing_of(c->thing)->removed = false;
            for (const short *up = es_kind_ancestors[c->thing.u.object->kind]; *up >= 0; up++)
                group_add_unique(&es_groups[*up], c->thing);
        } else if (c->kind == CHG_FIELD_ADD) {
            es_thing *th = es_thing_of(c->thing);
            es_set(&th->fields[c->index], es_add(th->fields[c->index], c->val));
        } else if (c->kind == CHG_FIELD_SET) {
            es_thing *th = es_thing_of(c->thing);
            es_set(&th->fields[c->index], c->val);
        } else if (c->kind == CHG_MARKS) {
            es_thing *th = es_thing_of(c->thing);
            th->marks = (th->marks | c->add_marks) & ~c->rem_marks;
        } else if (c->kind == CHG_REMOVED) {
            es_thing *th = es_thing_of(c->thing);
            th->removed = true;
            for (const short *up = es_kind_ancestors[c->thing.u.object->kind]; *up >= 0; up++)
                group_remove(&es_groups[*up], c->thing);
        } else if (c->kind == CHG_GLOBAL_ADD) {
            es_set(&g_globals[c->index], es_add(g_globals[c->index], c->val));
        } else if (c->kind == CHG_GLOBAL_SET) {
            es_set(&g_globals[c->index], c->val);
        }
    }
}

static es_hold_t *hold_create(void) {
    es_hold_t *h = (es_hold_t *)xcalloc(1, sizeof(es_hold_t));
    snap_take(&h->snap);
    h->has_snap = true;
    h->entered = true;
    h->changed_before = es_changed;
    return h;
}

static void hold_destroy(es_hold_t *h) {
    if (!h) return;
    if (h->has_snap) snap_free(&h->snap);
    change_list_clear(&h->kept);
    for (size_t i = 0; i < h->add_count; i++) es_let_go(h->adds[i].delta);
    free(h->adds);
    free(h->sets);
    for (size_t i = 0; i < h->mark_count; i++) {
        change_list_clear(&h->marks[i].changes);
        for (size_t j = 0; j < h->marks[i].add_count; j++) es_let_go(h->marks[i].adds[j].delta);
        free(h->marks[i].adds);
        free(h->marks[i].sets);
    }
    free(h->marks);
    free(h);
}

static void hold_leave(es_hold_t *h) {
    if (!h || !h->entered) return;
    h->entered = false;
    change_list_clear(&h->kept);
    h->kept = hold_diff(h);
    snap_restore(&h->snap);
    es_changed = h->changed_before;
    hold_leave(h->parent);
}

static bool is_collection(esv value) {
    return value.tag == ES_LIST || value.tag == ES_SET || value.tag == ES_MAP;
}

static const char *field_word(uint32_t kind, int place) {
    for (int field = 0; field < es_field_count; field++)
        if (es_kind_fields[kind][field] == place) return es_field_names[field];
    return "";
}

static const char *hold_lost(const es_hold_t *h) {
    for (size_t c = 0; c < h->kept.count; c++) {
        const change_t *change = &h->kept.items[c];
        if (!is_collection(change->val)) continue;
        if (change->kind == CHG_GLOBAL_SET && !same_esv(g_globals[change->index], h->snap.globals[change->index]))
            return "";
        if (change->kind != CHG_FIELD_SET) continue;
        for (size_t i = 0; i < h->snap.thing_count; i++) {
            const thing_snap_t *ts = &h->snap.things[i];
            if (ts->thing == es_thing_of(change->thing)
                && !same_esv(ts->thing->fields[change->index], ts->fields[change->index]))
                return field_word(change->thing.u.object->kind, change->index);
        }
    }
    return NULL;
}

static void hold_enter(es_hold_t *h) {
    if (!h || h->entered) return;
    hold_enter(h->parent);
    if (!h->lost) h->lost = hold_lost(h);
    h->entered = true;
    h->changed_before = es_changed;
    if (h->has_snap) snap_free(&h->snap);
    snap_take(&h->snap);
    h->has_snap = true;
    hold_apply(&h->kept);
    change_list_clear(&h->kept);
}

static size_t hold_push_mark(es_hold_t *h) {
    if (h->mark_count == h->mark_cap) {
        h->mark_cap = h->mark_cap ? h->mark_cap * 2 : 4;
        h->marks = (hold_mark_t *)xrealloc(h->marks, h->mark_cap * sizeof *h->marks);
    }
    hold_mark_t *m = &h->marks[h->mark_count];
    m->changes = hold_diff(h);
    m->add_count = h->add_count;
    m->adds = h->add_count ? (hold_add_t *)xcalloc(h->add_count, sizeof(hold_add_t)) : NULL;
    for (size_t i = 0; i < h->add_count; i++) {
        m->adds[i].place = h->adds[i].place;
        m->adds[i].delta = es_hold(h->adds[i].delta);
    }
    m->set_count = h->set_count;
    m->sets = h->set_count ? (esv **)xcalloc(h->set_count, sizeof(esv *)) : NULL;
    if (h->set_count) memcpy(m->sets, h->sets, h->set_count * sizeof(esv *));
    return h->mark_count++;
}

static void hold_pop_mark(es_hold_t *h, size_t idx, bool kept) {
    if (idx >= h->mark_count) return;
    hold_mark_t m = h->marks[idx];
    h->mark_count = idx;
    if (!kept) {
        for (size_t i = 0; i < h->add_count; i++) es_let_go(h->adds[i].delta);
        free(h->adds);
        h->adds = m.adds;
        h->add_count = m.add_count;
        h->add_cap = m.add_count;
        free(h->sets);
        h->sets = m.sets;
        h->set_count = m.set_count;
        h->set_cap = m.set_count;
        snap_restore(&h->snap);
        if (h->has_snap) snap_free(&h->snap);
        snap_take(&h->snap);
        h->has_snap = true;
        hold_apply(&m.changes);
        change_list_clear(&m.changes);
    } else {
        change_list_clear(&m.changes);
        for (size_t i = 0; i < m.add_count; i++) es_let_go(m.adds[i].delta);
        free(m.adds);
        free(m.sets);
    }
}

static void hold_commit(es_hold_t *h) {
    change_list_t changes = hold_diff(h);
    snap_restore(&h->snap);
    world_snap_t rb;
    snap_take(&rb);
    hold_apply(&changes);
    for (int k = 0; k < es_kind_count; k++) {
        for (size_t i = 0; i < es_groups[k].count; i++) {
            esv tv = es_groups[k].items[i];
            if ((int)tv.u.object->kind != k) continue;
            int broken = es_kind_rules[k](tv);
            if (broken >= 0) {
                snap_restore(&rb);
                es_changed = h->changed_before;
                snap_free(&rb);
                change_list_clear(&changes);
                hold_destroy(h);
                esv parts[] = {es_words("That would break a rule: \""), es_words(es_rule_texts[broken]), es_words("\"")};
                es_fail(es_join(parts, 3), es_nothing(), ES_T_RULE, true);
            }
        }
    }
    esv clash;
    if (es_unique_clash(&clash)) {
        snap_restore(&rb);
        es_changed = h->changed_before;
        snap_free(&rb);
        change_list_clear(&changes);
        hold_destroy(h);
        es_fail(clash, es_nothing(), ES_T_RULE, true);
    }
    es_changed = h->changed_before || changes.count > 0;
    snap_free(&rb);
    change_list_clear(&changes);
    hold_destroy(h);
}

static void hold_discard(es_hold_t *h) {
    if (!h) return;
    if (h->entered) {
        snap_restore(&h->snap);
        es_changed = h->changed_before;
    }
    hold_destroy(h);
}

static void hold_drop(es_hold_t *h) {
    if (!h) return;
    es_hold_t *parent = h->entered ? h->parent : NULL;
    hold_discard(h);
    hold_leave(parent);
}

static void hold_merge(es_hold_t *h) {
    es_hold_t *parent = h->parent;
    change_list_t changes = hold_diff(h);
    change_list_clear(&changes);
    for (size_t i = 0; i < h->add_count; i++)
        if (!hold_is_set(h, h->adds[i].place)) hold_journal(parent, h->adds[i].place, h->adds[i].delta);
    for (size_t i = 0; i < h->set_count; i++) hold_mark_set(parent, h->sets[i]);
    hold_destroy(h);
    hold_leave(parent);
}

static void limit_retain(es_limit_t *l) {
    if (l) l->refcount++;
}

static void limit_release(es_limit_t *l) {
    if (!l) return;
    if (--l->refcount == 0) {
        es_let_go(l->seconds);
        free(l);
    }
}

static out_buf_t *out_buf_create(void) {
    return (out_buf_t *)xcalloc(1, sizeof(out_buf_t));
}

static void out_buf_flush(out_buf_t *b) {
    if (!b) return;
    bool (*saved)(esv, bool) = es_hook_say;
    es_hook_say = NULL;
    for (size_t i = 0; i < b->count; i++) {
        es_say(b->lines[i], b->to_err[i]);
        es_let_go(b->lines[i]);
    }
    es_hook_say = saved;
    free(b->lines);
    free(b->to_err);
    b->lines = NULL;
    b->to_err = NULL;
    b->count = 0;
    b->cap = 0;
}

static void out_buf_destroy(out_buf_t *b) {
    if (!b) return;
    for (size_t i = 0; i < b->count; i++) es_let_go(b->lines[i]);
    free(b->lines);
    free(b->to_err);
    free(b);
}

static bool time_say_hook(esv text, bool to_error) {
    if (!g_current || !g_current->out_buf) return false;
    out_buf_t *b = g_current->out_buf;
    if (b->count == b->cap) {
        b->cap = b->cap ? b->cap * 2 : 8;
        b->lines = (esv *)xrealloc(b->lines, b->cap * sizeof(esv));
        b->to_err = (bool *)xrealloc(b->to_err, b->cap * sizeof(bool));
    }
    b->lines[b->count] = es_hold(text);
    b->to_err[b->count] = to_error;
    b->count++;
    return true;
}

static void strand_release(es_strand_t *s) {
    if (!s) return;
    if (--s->refs > 0) return;
    for (size_t i = 0; i < s->limit_count; i++) limit_release(s->limits[i]);
    free(s->limits);
    es_let_go(s->failure.message);
    es_let_go(s->failure.hint);
    es_let_go(s->pending_error.message);
    es_let_go(s->pending_error.hint);
    es_strand_ctx_free(&s->ctx);
    tcond_destroy(&s->wake);
    free(s);
}

static void strand_join_thread(es_strand_t *s) {
    if (s->thread_joined) return;
    s->thread_joined = true;
#if defined(_WIN32)
    WaitForSingleObject(s->thread, INFINITE);
    CloseHandle(s->thread);
#else
    pthread_join(s->thread, NULL);
#endif
}

static void strand_remove_from_live(es_strand_t *s) {
    for (size_t i = 0; i < g_strand_count; i++) {
        if (g_strands[i] == s) {
            memmove(&g_strands[i], &g_strands[i + 1], (g_strand_count - i - 1) * sizeof *g_strands);
            g_strand_count--;
            strand_release(s);
            return;
        }
    }
}

static void strand_abandon_locked(es_strand_t *s);

static void give_up_wait_locked(es_strand_t *s) {
    if (s->wait_kind == ES_WAIT_JOIN || s->wait_kind == ES_WAIT_JOIN_ANY) {
        es_strand_t **kids = s->wait_children;
        size_t n = s->wait_child_count;
        s->wait_children = NULL;
        s->wait_child_count = 0;
        for (size_t i = 0; i < n; i++) strand_abandon_locked(kids[i]);
    } else if (s->wait_kind == ES_WAIT_RACE && s->wait_race) {
        es_race_t *r = s->wait_race;
        s->wait_race = NULL;
        for (size_t i = 0; i < r->count; i++) strand_abandon_locked(r->strands[i]);
    }
}

static void yield_to_scheduler_locked(es_strand_t *self) {
    es_strand_save(&self->ctx);
    g_current = NULL;
    hand_over();
    self->my_turn = false;
    tcond_broadcast(&g_sched_wake);
    while (!self->my_turn) tcond_wait(&self->wake, &g_lock);
    take_over();
    g_current = self;
    es_strand_load(&self->ctx);
}

static void run_strand_step_locked(es_strand_t *s, bool on_sched) {
    if (on_sched) es_strand_save(&g_sched_ctx);
    hand_over();
    s->my_turn = true;
    tcond_signal(&s->wake);
    while (s->my_turn) tcond_wait(&g_sched_wake, &g_lock);
    take_over();
    if (on_sched) es_strand_load(&g_sched_ctx);
}

static void strand_abandon_locked(es_strand_t *s) {
    if (!s || s->done) return;
    s->abandoned = true;
    give_up_wait_locked(s);
    s->wait_kind = ES_WAIT_NONE;
    if (g_current == s) return;
    if (g_current != NULL) {
        es_strand_t *caller = g_current;
        es_strand_save(&caller->ctx);
        g_current = NULL;
        while (!s->done) run_strand_step_locked(s, false);
        strand_join_thread(s);
        strand_remove_from_live(s);
        g_current = caller;
        es_strand_load(&caller->ctx);
    } else {
        while (!s->done) run_strand_step_locked(s, true);
        strand_join_thread(s);
        strand_remove_from_live(s);
    }
}

static void trigger_abandon_unwind(void) {
    es_problem p;
    memset(&p, 0, sizeof p);
    p.line = es_line;
    p.teach = ES_T_STRANDS;
    p.own = -1;
    p.problem = "";
    p.recoverable = false;
    es_raise(&p, es_nothing(), es_nothing());
}

static void pause_self(wait_kind_t kind) {
    es_strand_t *self = g_current;
    if (self->hold) hold_leave(self->hold);
    self->since = clock_now();
    self->wait_kind = kind;
    yield_to_scheduler_locked(self);
    if (self->abandoned) trigger_abandon_unwind();
    if (self->has_pending_error) {
        es_problem err = self->pending_error;
        self->has_pending_error = false;
        memset(&self->pending_error, 0, sizeof self->pending_error);
        esv msg = err.message;
        esv hint = err.hint;
        es_keep(es_pool_count, msg);
        es_let_go(msg);
        es_keep(es_pool_count, hint);
        es_let_go(hint);
        es_raise(&err, msg, hint);
    }
}

#if defined(_WIN32)
static DWORD WINAPI strand_entry(LPVOID raw) {
#else
static void *strand_entry(void *raw) {
#endif
    es_strand_t *self = (es_strand_t *)raw;
    tmutex_lock(&g_lock);
    while (!self->my_turn) tcond_wait(&self->wake, &g_lock);
    take_over();
    g_current = self;
    es_strand_load(&self->ctx);
    if (!self->abandoned) {
        es_attempt root;
        es_try(&root, true);
        if (!setjmp(root.place)) {
            self->fn(self->env);
            es_tried(&root);
        } else {
            es_failed(&root);
            if (!self->abandoned) {
                self->failed = true;
                self->failure = es_now;
                self->failure.message = es_hold(es_now.message);
                self->failure.hint = es_hold(es_now.hint);
            }
        }
    }
    if (self->hold) hold_leave(self->hold);
    self->hold = NULL;
    if (self->free_env) {
        self->free_env(self->env);
        self->free_env = NULL;
        self->env = NULL;
    }
    es_drain(0);
    es_strand_save(&self->ctx);
    self->done = true;
    self->wait_kind = ES_WAIT_NONE;
    g_current = NULL;
    hand_over();
    self->my_turn = false;
    tcond_broadcast(&g_sched_wake);
    tmutex_unlock(&g_lock);
#if defined(_WIN32)
    return 0;
#else
    return NULL;
#endif
}

static es_strand_t *strand_begin_locked(void (*fn)(void *env), void (*free_env)(void *env), void *env,
                                        bool alone, es_hold_t *hold, out_buf_t *out_buf,
                                        es_limit_t *const *limits, size_t limit_count) {
    es_strand_t *s = (es_strand_t *)xcalloc(1, sizeof(es_strand_t));
    s->order = g_next_order++;
    s->since = clock_now();
    s->wait_kind = ES_WAIT_NONE;
    s->alone = alone;
    s->hold = hold;
    s->out_buf = out_buf;
    s->fn = fn;
    s->free_env = free_env;
    s->env = env;
    s->refs = 1;
    tcond_init(&s->wake);
    if (limit_count) {
        s->limits = (es_limit_t **)xcalloc(limit_count, sizeof(es_limit_t *));
        s->limit_count = limit_count;
        s->limit_cap = limit_count;
        for (size_t i = 0; i < limit_count; i++) {
            limit_retain(limits[i]);
            s->limits[i] = limits[i];
        }
    }
    if (g_strand_count == g_strand_cap) {
        g_strand_cap = g_strand_cap ? g_strand_cap * 2 : 16;
        g_strands = (es_strand_t **)xrealloc(g_strands, g_strand_cap * sizeof *g_strands);
    }
    g_strands[g_strand_count++] = s;
#if defined(_WIN32)
    s->thread = CreateThread(NULL, 0, strand_entry, s, 0, NULL);
    if (!s->thread) exit(1);
#else
    if (pthread_create(&s->thread, NULL, strand_entry, s) != 0) exit(1);
#endif
    return s;
}

static bool eval_cond_in_strand(es_strand_t *s, bool (*cond)(void *env), void *env, bool with_hold,
                                bool *out_result, es_problem *out_err) {
    es_strand_ctx saved_ctx;
    es_strand_save(&saved_ctx);
    es_strand_load(&s->ctx);
    if (with_hold && s->hold) hold_enter(s->hold);
    es_attempt guard;
    es_try(&guard, true);
    bool ok = true;
    bool res = false;
    if (!setjmp(guard.place)) {
        if (with_hold && s->hold && es_hook_keep) es_hook_keep();
        res = cond(env);
        es_tried(&guard);
    } else {
        es_failed(&guard);
        ok = false;
        *out_err = es_now;
        out_err->message = es_hold(es_now.message);
        out_err->hint = es_hold(es_now.hint);
    }
    if (with_hold && s->hold) hold_leave(s->hold);
    es_strand_save(&s->ctx);
    es_strand_load(&saved_ctx);
    *out_result = res;
    return ok;
}

static bool keep_first(void *env) {
    (void)env;
    es_hook_keep();
    return true;
}

static _Noreturn void stop_with(es_problem err);

static _Noreturn void stop_for_lost(const char *name) {
    es_problem p;
    memset(&p, 0, sizeof p);
    p.line = -1;
    p.teach = ES_T_STRANDS;
    p.own = -1;
    p.problem = es_teachings[ES_T_STRANDS].kind;
    esv parts[] = {es_words("A \"Try\" that waited changed "), es_words(*name ? "\"" : "a variable"), es_words(name),
                   es_words(*name ? "\"" : ""), es_words(" while something else changed it too. A built program can't keep "
                            "both changes to a list, a set or a map yet.")};
    p.message = es_hold(es_join(parts, 5));
    p.hint = es_hold(es_words("Run it with \"python -m englishscript\", or make the change after the wait."));
    stop_with(p);
}

static void enter_hold(es_strand_t *s) {
    if (!s->hold) return;
    hold_enter(s->hold);
    for (es_hold_t *h = s->hold; h; h = h->parent)
        if (h->lost && !s->abandoned) stop_for_lost(h->lost);
    if (s->has_pending_error || s->abandoned || !es_hook_keep) return;
    es_problem err;
    bool looked = false;
    bool moved = es_changed;
    if (!eval_cond_in_strand(s, keep_first, NULL, false, &looked, &err)) {
        s->has_pending_error = true;
        s->pending_error = err;
    }
    es_changed = moved;
}

static bool strand_can_go(es_strand_t *s, double now) {
    if (s->done) return false;
    if (s->wait_kind == ES_WAIT_NONE) return true;
    for (size_t i = 0; i < s->limit_count; i++) {
        if (s->limits[i]->has_deadline && s->limits[i]->deadline <= now) return true;
    }
    if (s->wait_kind == ES_WAIT_TIME) return s->wait_deadline <= now;
    if (s->wait_kind == ES_WAIT_UNTIL) {
        bool holds = false;
        es_problem err;
        memset(&err, 0, sizeof err);
        if (!eval_cond_in_strand(s, s->wait_cond, s->wait_cond_env, true, &holds, &err)) {
            s->has_pending_error = true;
            s->pending_error = err;
            return true;
        }
        return holds;
    }
    if (s->wait_kind == ES_WAIT_JOIN) {
        bool all_done = true;
        for (size_t i = 0; i < s->wait_child_count; i++) {
            if (s->wait_children[i]->failed) return true;
            if (!s->wait_children[i]->done) all_done = false;
        }
        return all_done;
    }
    if (s->wait_kind == ES_WAIT_JOIN_ANY) {
        for (size_t i = 0; i < s->wait_child_count; i++)
            if (s->wait_children[i]->done) return true;
        return false;
    }
    if (s->wait_kind == ES_WAIT_RACE) {
        es_race_t *r = s->wait_race;
        if (r->winner != NULL) return true;
        for (size_t i = 0; i < r->count; i++)
            if (!r->strands[i]->done) return false;
        return true;
    }
    return false;
}

static es_strand_t *pick_ready(double now) {
    es_strand_t *best = NULL;
    for (size_t i = 0; i < g_strand_count; i++) {
        es_strand_t *s = g_strands[i];
        if (s->done) continue;
        if (best != NULL) {
            if (s->since > best->since) continue;
            if (s->since == best->since && s->order > best->order) continue;
        }
        if (strand_can_go(s, now)) best = s;
    }
    return best;
}

static bool check_given_up(es_strand_t *s, double now, es_problem *out_err) {
    for (size_t i = 0; i < s->limit_count; i++) {
        es_limit_t *l = s->limits[i];
        if (l->test != NULL) {
            bool holds = false;
            if (!eval_cond_in_strand(s, l->test, l->test_env, false, &holds, out_err)) return true;
            if (!holds) {
                memset(out_err, 0, sizeof *out_err);
                out_err->line = s->ctx.line;
                out_err->teach = ES_T_INTERRUPTION;
                out_err->own = -1;
                out_err->problem = es_teachings[ES_T_INTERRUPTION].kind;
                out_err->recoverable = true;
                out_err->limit_owner = l;
                esv parts[] = {es_words("This stopped because \""), es_words(l->cond_text),
                               es_words("\" no longer held.")};
                out_err->message = es_hold(es_join(parts, 3));
                out_err->hint = es_nothing();
                return true;
            }
        }
        if (l->has_deadline && l->deadline <= now) {
            memset(out_err, 0, sizeof *out_err);
            out_err->line = s->ctx.line;
            out_err->teach = ES_T_TIMEOUT;
            out_err->own = -1;
            out_err->problem = es_teachings[ES_T_TIMEOUT].kind;
            out_err->recoverable = true;
            out_err->limit_owner = l;
            esv parts[] = {es_words("This took longer than "), es_show(l->seconds, 'T'), es_words(".")};
            out_err->message = es_hold(es_join(parts, 3));
            out_err->hint = es_nothing();
            return true;
        }
    }
    return false;
}

static bool compute_next_due(double *out_due) {
    bool found = false;
    double best = 0.0;
    for (size_t i = 0; i < g_strand_count; i++) {
        es_strand_t *s = g_strands[i];
        if (s->done || s->wait_kind == ES_WAIT_NONE) continue;
        if (s->wait_kind == ES_WAIT_TIME) {
            if (!found || s->wait_deadline < best) {
                best = s->wait_deadline;
                found = true;
            }
        }
        for (size_t j = 0; j < s->limit_count; j++) {
            if (s->limits[j]->has_deadline) {
                if (!found || s->limits[j]->deadline < best) {
                    best = s->limits[j]->deadline;
                    found = true;
                }
            }
        }
    }
    *out_due = best;
    return found;
}

static void abandon_all_other_locked(es_strand_t *keep) {
    while (g_strand_count > (keep ? 1u : 0u)) {
        es_strand_t *victim = NULL;
        for (size_t i = g_strand_count; i > 0; i--) {
            if (g_strands[i - 1] != keep) {
                victim = g_strands[i - 1];
                break;
            }
        }
        if (!victim) break;
        strand_abandon_locked(victim);
    }
}

static void time_on_end(int status) {
    (void)status;
    if (!g_running || g_ending) return;
    g_ending = true;
    es_strand_t *caller = g_current;
    abandon_all_other_locked(caller);
    tmutex_unlock(&g_lock);
}

static void report_stuck(void) {
    esv hint = es_nothing();
    size_t wait_count = 0;
    for (size_t i = 0; i < g_strand_count; i++) {
        es_strand_t *s = g_strands[i];
        if (!s->done && s->wait_kind == ES_WAIT_UNTIL && s->wait_line_text) wait_count++;
    }
    if (wait_count > 0) {
        esv acc = es_words("Waiting:");
        for (size_t i = 0; i < g_strand_count; i++) {
            es_strand_t *s = g_strands[i];
            if (!s->done && s->wait_kind == ES_WAIT_UNTIL && s->wait_line_text) {
                char numbuf[32];
                snprintf(numbuf, sizeof numbuf, "\n  line %d: ", es_lines[s->wait_line].number);
                esv parts[] = {acc, es_words(numbuf), es_words(s->wait_line_text)};
                acc = es_join(parts, 3);
            }
        }
        hint = es_hold(acc);
    }
    abandon_all_other_locked(NULL);
    tmutex_unlock(&g_lock);
    es_problem p;
    memset(&p, 0, sizeof p);
    p.line = -1;
    p.teach = ES_T_STUCK;
    p.own = -1;
    p.problem = es_teachings[ES_T_STUCK].kind;
    p.recoverable = false;
    es_raise(&p, es_words("Nothing is left that could change anything, and every strand is waiting."), hint);
}

static void follow_attempt(es_attempt *attempt, int step) {
    es_hold_t *h = g_current ? g_current->hold : NULL;
    if (step == ES_TRY_BEGUN) {
        attempt->hold = h;
        if (!h) return;
        attempt->hold_adds = h->add_count;
        attempt->hold_floor = h->add_floor;
        h->add_floor = h->add_count;
        return;
    }
    if (!h || attempt->hold != h) return;
    h->add_floor = attempt->hold_floor;
    if (step == ES_TRY_FAILED && !attempt->keeps)
        while (h->add_count > attempt->hold_adds) es_let_go(h->adds[--h->add_count].delta);
}

void es_time_init(esv *globals, size_t global_count, bool shared) {
    es_hook_hold = follow_attempt;
    g_globals = globals;
    g_global_count = global_count;
    g_shared = shared;
    const char *sim = getenv("ES_SIMULATED_TIME");
    g_simulated = (sim != NULL && sim[0] == '1' && sim[1] == '\0');
    g_started = raw_monotonic();
    g_sim_clock = 0.0;
    es_hook_say = time_say_hook;
    es_hook_end = time_on_end;
}

bool es_time_shared(void) {
    return g_shared;
}

bool es_time_is_abandoned(void) {
    return g_current != NULL && g_current->abandoned;
}

static void main_strand_trampoline(void *raw) {
    void (*program)(void) = (void (*)(void))raw;
    program();
}

static _Noreturn void stop_with(es_problem err) {
    esv msg = err.message;
    esv hint = err.hint;
    abandon_all_other_locked(NULL);
    g_running = false;
    tmutex_unlock(&g_lock);
    tcond_destroy(&g_sched_wake);
    tmutex_destroy(&g_lock);
    es_keep(es_pool_count, msg);
    es_let_go(msg);
    es_keep(es_pool_count, hint);
    es_let_go(hint);
    es_raise(&err, msg, hint);
}

static void settle_or_stop(void) {
    es_attempt guard;
    es_try(&guard, true);
    if (!setjmp(guard.place)) {
        es_hook_settle();
        es_tried(&guard);
        return;
    }
    es_failed(&guard);
    es_problem err = es_now;
    es_hold(err.message);
    es_hold(err.hint);
    stop_with(err);
}

void es_time_run(void (*program)(void)) {
    tmutex_init(&g_lock);
    tcond_init(&g_sched_wake);
    g_running = true;
    g_ending = false;
    tmutex_lock(&g_lock);
    es_strand_save(&g_sched_ctx);
    strand_begin_locked(main_strand_trampoline, NULL, (void *)program, true, NULL, NULL, NULL, 0);
    while (g_strand_count > 0) {
        double now = clock_now();
        double passed = 0.0;
        if (compute_next_due(&passed) && passed < now) now = passed;
        es_strand_t *s = pick_ready(now);
        if (s != NULL) {
            if (s->wait_kind != ES_WAIT_NONE && !s->has_pending_error && s->limit_count > 0) {
                es_problem err;
                if (check_given_up(s, now, &err)) {
                    s->has_pending_error = true;
                    s->pending_error = err;
                }
            }
            if (s->has_pending_error) give_up_wait_locked(s);
            s->wait_kind = ES_WAIT_NONE;
            enter_hold(s);
            run_strand_step_locked(s, true);
            if (s->done) {
                s->refs++;
                strand_join_thread(s);
                strand_remove_from_live(s);
                if (s->failed && s->alone) {
                    es_problem err = s->failure;
                    es_hold(err.message);
                    es_hold(err.hint);
                    strand_release(s);
                    stop_with(err);
                }
                strand_release(s);
            }
            if (es_hook_settle) settle_or_stop();
            continue;
        }
        double due = 0.0;
        if (!compute_next_due(&due)) report_stuck();
        if (g_simulated) {
            if (due > g_sim_clock) g_sim_clock = due;
        } else {
            double rem = due - clock_now();
            if (rem > 0.0) {
                tmutex_unlock(&g_lock);
                sleep_seconds(rem);
                tmutex_lock(&g_lock);
            }
        }
    }
    g_running = false;
    es_drain(0);
    tmutex_unlock(&g_lock);
    tcond_destroy(&g_sched_wake);
    tmutex_destroy(&g_lock);
    free(g_strands);
    g_strands = NULL;
    g_strand_cap = 0;
}

void es_time_wait(esv seconds) {
    if (es_compare(seconds, es_int(0)) < 0) {
        esv parts[] = {es_words("I can't wait for "), es_show(seconds, 'T'), es_words(".")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_TIME, true);
    }
    double len = esv_to_double(seconds);
    g_current->wait_deadline = clock_now() + len;
    pause_self(ES_WAIT_TIME);
}

void es_time_check_every(esv seconds) {
    if (es_compare(seconds, es_int(0)) <= 0) {
        esv parts[] = {es_words("\"Every\" needs a time longer than 0 seconds, not "), es_show(seconds, 'T'), es_words(".")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_TIME, true);
    }
}

void es_time_wait_delay(esv seconds) {
    if (es_compare(seconds, es_int(0)) < 0) {
        es_fail(es_words("The wait between attempts cannot be negative."), es_nothing(), ES_T_ROUNDING, true);
    }
    if (es_compare(seconds, es_int(0)) > 0) {
        double len = esv_to_double(seconds);
        g_current->wait_deadline = clock_now() + len;
        pause_self(ES_WAIT_TIME);
    }
}

void es_time_wait_until(bool (*cond)(void *env), void *env, int line, const char *line_text) {
    if (es_hook_keep) es_hook_keep();
    if (cond(env)) return;
    g_current->wait_cond = cond;
    g_current->wait_cond_env = env;
    g_current->wait_line = line;
    g_current->wait_line_text = line_text;
    pause_self(ES_WAIT_UNTIL);
}

void es_time_spawn(void (*fn)(void *env), void (*free_env)(void *env), void *env) {
    out_buf_t *ob = g_current ? g_current->out_buf : NULL;
    strand_begin_locked(fn, free_env, env, true, NULL, ob, NULL, 0);
}

void es_time_join(const es_strand_work *works, size_t count) {
    if (count == 0) return;
    es_strand_t *self = g_current;
    es_strand_t **kids = (es_strand_t **)xcalloc(count, sizeof(es_strand_t *));
    for (size_t i = 0; i < count; i++) {
        kids[i] = strand_begin_locked(works[i].fn, works[i].free_env, works[i].env,
                                      false, self->hold, self->out_buf,
                                      self->limits, self->limit_count);
        kids[i]->refs++;
    }
    self->wait_children = kids;
    self->wait_child_count = count;
    es_attempt cleanup;
    es_try(&cleanup, true);
    if (!setjmp(cleanup.place)) {
        pause_self(ES_WAIT_JOIN);
        es_tried(&cleanup);
    } else {
        es_failed(&cleanup);
        self->wait_children = NULL;
        self->wait_child_count = 0;
        for (size_t i = 0; i < count; i++) {
            strand_abandon_locked(kids[i]);
            strand_release(kids[i]);
        }
        free(kids);
        es_raise_now();
    }
    self->wait_children = NULL;
    self->wait_child_count = 0;
    es_strand_t *failed = NULL;
    for (size_t i = 0; i < count; i++) {
        if (kids[i]->failed && !failed) failed = kids[i];
    }
    if (failed) {
        es_problem err = failed->failure;
        esv msg = es_hold(err.message);
        esv hint = es_hold(err.hint);
        for (size_t i = 0; i < count; i++) {
            strand_abandon_locked(kids[i]);
            strand_release(kids[i]);
        }
        free(kids);
        es_keep(es_pool_count, msg);
        es_let_go(msg);
        es_keep(es_pool_count, hint);
        es_let_go(hint);
        es_raise(&err, msg, hint);
    }
    for (size_t i = 0; i < count; i++) strand_release(kids[i]);
    free(kids);
}

void es_time_join_bounded(const es_strand_work *works, size_t count, esv limit_val) {
    if (limit_val.tag != ES_NUMBER || limit_val.den != 1 || limit_val.u.num < 1) {
        for (size_t i = 0; i < count; i++)
            if (works[i].free_env) works[i].free_env(works[i].env);
        es_fail(es_words("The concurrency limit must be a positive whole number."), es_nothing(), ES_T_COUNT, true);
    }
    if (count == 0) return;
    size_t limit = (size_t)limit_val.u.num;
    es_strand_t *self = g_current;
    es_strand_t **records = (es_strand_t **)xcalloc(count, sizeof(es_strand_t *));
    out_buf_t **bufs = (out_buf_t **)xcalloc(count, sizeof(out_buf_t *));
    es_strand_t **active = (es_strand_t **)xcalloc(limit < count ? limit : count, sizeof(es_strand_t *));
    size_t active_count = 0;
    size_t next_idx = 0;
    size_t flushed = 0;

    es_attempt cleanup;
    es_try(&cleanup, true);
    if (!setjmp(cleanup.place)) {
        while (next_idx < count && active_count < limit) {
            bufs[next_idx] = out_buf_create();
            records[next_idx] = strand_begin_locked(works[next_idx].fn, works[next_idx].free_env, works[next_idx].env,
                                                    false, self->hold, bufs[next_idx],
                                                    self->limits, self->limit_count);
            records[next_idx]->refs++;
            active[active_count++] = records[next_idx];
            next_idx++;
        }
        while (active_count > 0) {
            self->wait_children = active;
            self->wait_child_count = active_count;
            pause_self(ES_WAIT_JOIN_ANY);
            self->wait_children = NULL;
            self->wait_child_count = 0;
            while (flushed < next_idx && records[flushed]->done) {
                out_buf_flush(bufs[flushed]);
                flushed++;
            }
            es_strand_t *failed = NULL;
            for (size_t i = 0; i < active_count; i++) {
                if (active[i]->failed && !failed) failed = active[i];
            }
            if (failed) {
                es_problem err = failed->failure;
                esv msg = es_hold(err.message);
                esv hint = es_hold(err.hint);
                es_keep(es_pool_count, msg);
                es_let_go(msg);
                es_keep(es_pool_count, hint);
                es_let_go(hint);
                es_raise(&err, msg, hint);
            }
            size_t kept = 0;
            for (size_t i = 0; i < active_count; i++) {
                if (!active[i]->done) active[kept++] = active[i];
            }
            active_count = kept;
            while (next_idx < count && active_count < limit) {
                bufs[next_idx] = out_buf_create();
                records[next_idx] = strand_begin_locked(works[next_idx].fn, works[next_idx].free_env, works[next_idx].env,
                                                        false, self->hold, bufs[next_idx],
                                                        self->limits, self->limit_count);
                records[next_idx]->refs++;
                active[active_count++] = records[next_idx];
                next_idx++;
            }
        }
        es_tried(&cleanup);
    } else {
        es_failed(&cleanup);
        self->wait_children = NULL;
        self->wait_child_count = 0;
        for (size_t i = 0; i < active_count; i++) strand_abandon_locked(active[i]);
        while (flushed < next_idx && records[flushed]->done) {
            out_buf_flush(bufs[flushed]);
            flushed++;
        }
        for (size_t i = next_idx; i < count; i++)
            if (works[i].free_env) works[i].free_env(works[i].env);
        for (size_t i = 0; i < next_idx; i++) {
            out_buf_destroy(bufs[i]);
            strand_release(records[i]);
        }
        free(records);
        free(bufs);
        free(active);
        es_raise_now();
    }
    for (size_t i = 0; i < count; i++) {
        out_buf_destroy(bufs[i]);
        strand_release(records[i]);
    }
    free(records);
    free(bufs);
    free(active);
}

typedef struct {
    es_race_t *race;
    es_strand_work work;
    es_hold_t *owned_hold;
} racer_env_t;

static void racer_free(void *raw) {
    racer_env_t *re = (racer_env_t *)raw;
    if (re->owned_hold) {
        hold_discard(re->owned_hold);
        re->owned_hold = NULL;
    }
    if (re->work.free_env) re->work.free_env(re->work.env);
    free(re);
}

static void racer_fn(void *raw) {
    racer_env_t *re = (racer_env_t *)raw;
    es_strand_t *self = g_current;
    es_attempt guard;
    es_try(&guard, true);
    if (!setjmp(guard.place)) {
        re->work.fn(re->work.env);
        es_tried(&guard);
    } else {
        es_failed(&guard);
        es_hold_t *h = self->hold;
        self->hold = NULL;
        re->owned_hold = NULL;
        re->race->failed_last = self;
        hold_drop(h);
        es_raise_now();
    }
    es_hold_t *h = self->hold;
    self->hold = NULL;
    re->owned_hold = NULL;
    if (re->race->winner != NULL) {
        hold_drop(h);
        return;
    }
    re->race->failed_last = self;
    if (h && h->parent) hold_merge(h);
    else if (h) hold_commit(h);
    re->race->winner = self;
    for (size_t i = 0; i < re->race->count; i++) {
        if (re->race->strands[i] != self) strand_abandon_locked(re->race->strands[i]);
    }
}

void es_time_race(const es_strand_work *works, size_t count) {
    if (count == 0) return;
    es_strand_t *self = g_current;
    es_race_t *race = (es_race_t *)xcalloc(1, sizeof(es_race_t));
    race->strands = (es_strand_t **)xcalloc(count, sizeof(es_strand_t *));
    race->count = count;
    for (size_t i = 0; i < count; i++) {
        racer_env_t *re = (racer_env_t *)xcalloc(1, sizeof(racer_env_t));
        re->race = race;
        re->work = works[i];
        es_hold_t *rh = hold_create();
        hold_leave(rh);
        rh->parent = self->hold;
        re->owned_hold = rh;
        race->strands[i] = strand_begin_locked(racer_fn, racer_free, re, false, rh, self->out_buf,
                                               self->limits, self->limit_count);
        race->strands[i]->refs++;
    }
    self->wait_race = race;
    es_attempt cleanup;
    es_try(&cleanup, true);
    if (!setjmp(cleanup.place)) {
        pause_self(ES_WAIT_RACE);
        es_tried(&cleanup);
    } else {
        es_failed(&cleanup);
        self->wait_race = NULL;
        for (size_t i = 0; i < count; i++) {
            strand_abandon_locked(race->strands[i]);
            strand_release(race->strands[i]);
        }
        free(race->strands);
        free(race);
        es_raise_now();
    }
    self->wait_race = NULL;
    if (race->winner == NULL) {
        es_strand_t *last = race->failed_last;
        es_problem err = last->failure;
        esv msg = es_hold(err.message);
        esv hint = es_hold(err.hint);
        for (size_t i = 0; i < count; i++) strand_release(race->strands[i]);
        free(race->strands);
        free(race);
        es_keep(es_pool_count, msg);
        es_let_go(msg);
        es_keep(es_pool_count, hint);
        es_let_go(hint);
        es_raise(&err, msg, hint);
    }
    for (size_t i = 0; i < count; i++) strand_release(race->strands[i]);
    free(race->strands);
    free(race);
}

es_limit_t *es_time_limit_push(bool has_seconds, esv seconds, bool (*cond)(void *env), void *cond_env,
                               const char *cond_text, int line) {
    es_strand_t *self = g_current;
    es_limit_t *l = (es_limit_t *)xcalloc(1, sizeof(es_limit_t));
    l->has_deadline = has_seconds;
    l->deadline = has_seconds ? clock_now() + esv_to_double(seconds) : 0.0;
    l->seconds = has_seconds ? es_hold(seconds) : es_nothing();
    l->test = cond;
    l->test_env = cond_env;
    l->cond_text = cond_text;
    l->line = line;
    l->refcount = 1;
    if (self->limit_count == self->limit_cap) {
        self->limit_cap = self->limit_cap ? self->limit_cap * 2 : 4;
        self->limits = (es_limit_t **)xrealloc(self->limits, self->limit_cap * sizeof *self->limits);
    }
    self->limits[self->limit_count++] = l;
    return l;
}

void es_time_limit_check(es_limit_t *limit) {
    if (!limit || !limit->test) return;
    if (!limit->test(limit->test_env)) {
        es_problem p;
        memset(&p, 0, sizeof p);
        p.line = limit->line;
        p.teach = ES_T_INTERRUPTION;
        p.own = -1;
        p.problem = es_teachings[ES_T_INTERRUPTION].kind;
        p.recoverable = true;
        p.limit_owner = limit;
        esv parts[] = {es_words("This stopped because \""), es_words(limit->cond_text), es_words("\" no longer held.")};
        es_raise(&p, es_join(parts, 3), es_nothing());
    }
}

void es_time_limit_pop(es_limit_t *limit) {
    if (!limit || !g_current) return;
    es_strand_t *self = g_current;
    for (size_t i = self->limit_count; i > 0; i--) {
        if (self->limits[i - 1] == limit) {
            memmove(&self->limits[i - 1], &self->limits[i], (self->limit_count - i) * sizeof *self->limits);
            self->limit_count--;
            limit_release(limit);
            return;
        }
    }
}

bool es_time_matches_limit(const es_limit_t *limit) {
    return es_now.limit_owner == NULL || es_now.limit_owner == (const void *)limit;
}

es_hold_guard es_time_hold_begin(bool may_wait) {
    es_hold_guard g = {NULL, 0, false};
    if (!g_shared || !may_wait || !g_current) return g;
    es_strand_t *self = g_current;
    if (self->hold == NULL) {
        self->hold = hold_create();
        g.hold = self->hold;
        g.mark = (size_t)-1;
        g.active = true;
    } else {
        g.hold = self->hold;
        g.mark = hold_push_mark(self->hold);
        g.active = true;
    }
    return g;
}

void es_time_hold_end(es_hold_guard guard, bool kept) {
    if (!guard.active || !g_current) return;
    es_strand_t *self = g_current;
    es_hold_t *h = (es_hold_t *)guard.hold;
    bool given_up = self->abandoned || !h->entered;
    if (guard.mark != (size_t)-1) {
        hold_pop_mark(h, guard.mark, kept || given_up);
        return;
    }
    self->hold = NULL;
    if (given_up) hold_destroy(h);
    else if (kept) hold_commit(h);
    else hold_discard(h);
}

void es_time_note_add(esv *place, esv delta) {
    if (!g_current || !g_current->hold) return;
    es_hold_t *h = g_current->hold;
    hold_journal(h, place, delta);
}

#endif
