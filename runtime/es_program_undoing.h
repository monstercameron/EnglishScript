#ifndef ES_PROGRAM_UNDOING_H
#define ES_PROGRAM_UNDOING_H

#include "es_program.h"

extern const short es_field_kinds[];

int64_t es_retry_count(esv count);
void es_remove_thing_and_inside(esv root);

#endif
