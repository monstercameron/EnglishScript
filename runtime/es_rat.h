#ifndef ES_RAT_H
#define ES_RAT_H

#include <stdbool.h>
#include <stdint.h>

typedef struct es_rat es_rat_t;

#if defined(_WIN32)
#define ES_RAT_API __declspec(dllexport)
#else
#define ES_RAT_API
#endif

ES_RAT_API bool es_rat_create(int64_t numerator, int64_t denominator, es_rat_t **out);
ES_RAT_API bool es_rat_retain(const es_rat_t *value, es_rat_t **out);
ES_RAT_API bool es_rat_add(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);
ES_RAT_API bool es_rat_subtract(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);
ES_RAT_API bool es_rat_multiply(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);
ES_RAT_API bool es_rat_divide(const es_rat_t *a, const es_rat_t *b, es_rat_t **out);
ES_RAT_API bool es_rat_compare(const es_rat_t *a, const es_rat_t *b, int64_t *ordering);
ES_RAT_API bool es_rat_format(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required);
ES_RAT_API bool es_rat_format_exact(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required);
ES_RAT_API bool es_rat_small(const es_rat_t *value, int64_t *numerator, int64_t *denominator);
ES_RAT_API bool es_rat_floor(const es_rat_t *value, es_rat_t **out);
ES_RAT_API void es_rat_destroy(es_rat_t *value);

#endif
