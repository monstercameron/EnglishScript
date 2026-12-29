#ifndef ES_PROGRAM_TEXT_H
#define ES_PROGRAM_TEXT_H

#include "es_program.h"

esv es_text_words(esv text);
esv es_text_letters(esv text);
esv es_text_lines(esv text);
esv es_item_at_opt(esv list, esv place);
esv es_letter_at(esv text, esv place);
esv es_text_as_number(esv text);
esv es_text_lower(esv text);
esv es_text_upper(esv text);
esv es_text_casefold(esv text);
int es_casefold_compare(esv a, esv b);
esv es_find_by_name(int kind, esv name, esv one, esv hint);
esv es_sort_values(esv items, bool is_text, bool descending);
esv es_sort_by_keys(esv items, const esv *keys, size_t num_keys, const bool *is_text, const bool *descending, bool made_order);
esv es_median(esv items);
esv es_power(esv base, esv exponent);
esv es_square_root(esv value);

#endif
