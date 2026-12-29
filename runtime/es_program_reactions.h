#ifndef ES_PROGRAM_REACTIONS_H
#define ES_PROGRAM_REACTIONS_H

#include "es_program.h"

typedef esv (*es_watch_fn)(esv thing);
typedef void (*es_react_fn)(esv thing, int trigger_line);
typedef void (*es_keeper_fn)(void);
typedef void (*es_settler_fn)(int heading_line);

extern bool es_changed;
extern size_t es_rx_count;

void es_reactions_init(void);
void es_add_reaction(int kind, int watch_id, esv *target_slot, es_watch_fn test, es_react_fn run,
                     const char *text, int8_t becomes, bool local);
void es_add_keeper(es_keeper_fn run, int keep_line);
void es_add_settler(es_settler_fn run, int heading_line);
void es_add_unique_rule(int kind, int field, const char *text, char type);

size_t es_noting(esv focus);
void es_react(size_t mark, int trigger_line);
void es_settle(int turn_line);
bool es_unique_clash(esv *message);
void es_keep_note(esv label);
void es_keep_change(esv thing, int field, esv value, char type);
void es_keep_mark(esv thing, int mark, bool on, const char *adj_name);

#endif
