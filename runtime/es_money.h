#ifndef ES_MONEY_H
#define ES_MONEY_H

#include "es_rat.h"

#include <stddef.h>

#if defined(_WIN32)
#define ES_MONEY_API __declspec(dllexport)
#else
#define ES_MONEY_API
#endif

typedef struct es_money es_money_t;

ES_MONEY_API bool es_money_create_cents(int64_t cents, es_money_t **out);
ES_MONEY_API bool es_money_create_ratio(int64_t numerator, int64_t denominator, es_money_t **out);
ES_MONEY_API bool es_money_retain(const es_money_t *value, es_money_t **out);
ES_MONEY_API bool es_money_add(const es_money_t *a, const es_money_t *b, es_money_t **out);
ES_MONEY_API bool es_money_subtract(const es_money_t *a, const es_money_t *b, es_money_t **out);
ES_MONEY_API bool es_money_add_many(const es_money_t *const *left, const es_money_t *const *right, size_t count, es_money_t **out);
ES_MONEY_API bool es_money_subtract_many(const es_money_t *const *left, const es_money_t *const *right, size_t count, es_money_t **out);
ES_MONEY_API bool es_money_scale(const es_money_t *value, int64_t numerator, int64_t denominator, es_money_t **out);
ES_MONEY_API bool es_money_scale_rational(const es_money_t *value, const es_rat_t *factor, es_money_t **out);
ES_MONEY_API bool es_money_divide_rational(const es_money_t *value, const es_rat_t *divisor, es_money_t **out);
ES_MONEY_API bool es_money_compare(const es_money_t *a, const es_money_t *b, int64_t *ordering);
ES_MONEY_API bool es_money_round_cents(const es_money_t *value, int64_t *cents);
ES_MONEY_API bool es_money_format(const es_money_t *value, char *buffer, int64_t capacity, int64_t *required);
ES_MONEY_API bool es_money_add_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out);
ES_MONEY_API bool es_money_subtract_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out);
ES_MONEY_API bool es_money_filter_cents(const int64_t *values, size_t count, int64_t minimum, int64_t maximum, size_t *indices, size_t capacity, size_t *required);
ES_MONEY_API void es_money_destroy(es_money_t *value);

#endif
