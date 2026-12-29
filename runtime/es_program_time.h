#ifndef ES_PROGRAM_TIME_H
#define ES_PROGRAM_TIME_H

#include "es_program.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>

typedef struct {
    void (*fn)(void *env);
    void (*free_env)(void *env);
    void *env;
} es_strand_work;

typedef struct es_limit es_limit_t;

typedef struct {
    void *hold;
    size_t mark;
    bool active;
} es_hold_guard;

void es_time_init(esv *globals, size_t global_count, bool shared);
void es_time_run(void (*program)(void));
void es_time_wait(esv seconds);
void es_time_check_every(esv seconds);
void es_time_wait_delay(esv seconds);
void es_time_wait_until(bool (*cond)(void *env), void *env, int line, const char *line_text);
void es_time_spawn(void (*fn)(void *env), void (*free_env)(void *env), void *env);
void es_time_join(const es_strand_work *works, size_t count);
void es_time_join_bounded(const es_strand_work *works, size_t count, esv limit_val);
void es_time_race(const es_strand_work *works, size_t count);
es_limit_t *es_time_limit_push(bool has_seconds, esv seconds, bool (*cond)(void *env), void *cond_env,
                               const char *cond_text, int line);
void es_time_limit_check(es_limit_t *limit);
void es_time_limit_pop(es_limit_t *limit);
bool es_time_matches_limit(const es_limit_t *limit);
es_hold_guard es_time_hold_begin(bool may_wait);
void es_time_hold_end(es_hold_guard guard, bool kept);
void es_time_note_add(esv *place, esv delta);
bool es_time_is_abandoned(void);
bool es_time_shared(void);

#endif
