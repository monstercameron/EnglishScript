#ifndef ES_PROGRAM_UNITS_H
#define ES_PROGRAM_UNITS_H

#include "es_program.h"

typedef struct {
    const char *code;
    const char *symbol;
    int decimals;
    bool blank;
} es_currency;

void es_units_currencies(const es_currency *table, int count);
esv es_units_show(esv value, char type);
esv es_currency_convert(esv amount, esv rate);
esv es_date_add_days(esv date, esv days);
esv es_date_diff_days(esv start, esv end);
esv es_date_part(esv date, char part);
esv es_date_parse(esv text);
esv es_shown_in(esv value, esv offset, esv scale, esv label, esv one);
esv es_shown_per(esv value, esv scale, char currency, esv label);

#endif
