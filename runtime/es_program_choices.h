#ifndef ES_PROGRAM_CHOICES_H
#define ES_PROGRAM_CHOICES_H

#include "es_program.h"

esv es_choice(esv tag, const esv *names, const esv *values, size_t count);
esv es_choice_get(esv choice, esv name);
esv es_choice_show(esv choice, unsigned char set);
bool es_choice_equal(esv a, esv b);
bool es_choice_equals_text(esv choice, esv text);
bool es_choice_tag_is(esv a, esv b);
esv es_map_keys(esv map);
esv es_map_values(esv map);
esv es_char_code(esv text);

#endif
