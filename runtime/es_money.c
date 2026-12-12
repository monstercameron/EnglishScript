#include "es_money.h"

#include <inttypes.h>
#include <limits.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#if defined(__AVX2__)
#include <immintrin.h>
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
#include <arm_neon.h>
#endif

struct es_money {
    atomic_size_t references;
    bool small;
    int64_t cents;
    es_rat_t *exact;
};

static bool add_i64(int64_t a, int64_t b, int64_t *out) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) return false;
    *out = a + b;
    return true;
}

static bool subtract_i64(int64_t a, int64_t b, int64_t *out) {
    if ((b < 0 && a > INT64_MAX + b) || (b > 0 && a < INT64_MIN + b)) return false;
    *out = a - b;
    return true;
}

static bool money_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out, bool subtract);

static bool multiply_i64(int64_t a, int64_t b, int64_t *out) {
    if (!a || !b) {
        *out = 0;
        return true;
    }
    if ((a == -1 && b == INT64_MIN) || (b == -1 && a == INT64_MIN)) return false;
    if (a > 0) {
        if (b > 0 ? a > INT64_MAX / b : b < INT64_MIN / a) return false;
    } else {
        if (b > 0 ? a < INT64_MIN / b : a < INT64_MAX / b) return false;
    }
    *out = a * b;
    return true;
}

static uint64_t abs_i64(int64_t value) {
    return value < 0 ? (uint64_t)(-(value + 1)) + 1 : (uint64_t)value;
}

static uint64_t gcd_u64(uint64_t a, uint64_t b) {
    while (b) {
        uint64_t remainder = a % b;
        a = b;
        b = remainder;
    }
    return a;
}

static es_money_t *money_allocate(void) {
    es_money_t *value = calloc(1, sizeof(es_money_t));
    if (value) atomic_init(&value->references, 1);
    return value;
}

static bool money_from_rat(es_rat_t *exact, es_money_t **out) {
    if (!exact || !out) return false;
    es_money_t *value = money_allocate();
    if (!value) return false;
    value->exact = exact;
    *out = value;
    return true;
}

static bool money_from_cents(int64_t cents, es_money_t **out) {
    if (!out) return false;
    es_money_t *value = money_allocate();
    if (!value) return false;
    value->small = true;
    value->cents = cents;
    *out = value;
    return true;
}

static bool money_to_rat(const es_money_t *value, es_rat_t **out) {
    if (!value || !out) return false;
    if (value->small) return es_rat_create(value->cents, 100, out);
    return es_rat_retain(value->exact, out);
}

static bool money_binary_rat(const es_money_t *a, const es_money_t *b, es_money_t **out, bool subtract) {
    es_rat_t *left = NULL, *right = NULL, *result = NULL;
    if (!money_to_rat(a, &left) || !money_to_rat(b, &right)) goto fail;
    bool ok = subtract ? es_rat_subtract(left, right, &result) : es_rat_add(left, right, &result);
    es_rat_destroy(left);
    es_rat_destroy(right);
    if (!ok) return false;
    if (!money_from_rat(result, out)) {
        es_rat_destroy(result);
        return false;
    }
    return true;
fail:
    es_rat_destroy(left);
    es_rat_destroy(right);
    return false;
}

static bool exact_cents_from_ratio(int64_t numerator, int64_t denominator, int64_t *cents) {
    if (!denominator) return false;
    uint64_t denominator_magnitude = abs_i64(denominator);
    uint64_t numerator_magnitude = abs_i64(numerator);
    uint64_t common = gcd_u64(denominator_magnitude, 100);
    uint64_t factor = 100 / common;
    uint64_t remaining_denominator = denominator_magnitude / common;
    uint64_t cancelled = gcd_u64(numerator_magnitude, remaining_denominator);
    if (remaining_denominator / cancelled != 1) return false;
    uint64_t reduced_numerator = numerator_magnitude / cancelled;
    if (reduced_numerator > UINT64_MAX / factor) return false;
    uint64_t magnitude = reduced_numerator * factor;
    bool negative = numerator && ((numerator < 0) != (denominator < 0));
    if (negative) {
        if (magnitude > (uint64_t)INT64_MAX + 1) return false;
        *cents = magnitude == (uint64_t)INT64_MAX + 1 ? INT64_MIN : -(int64_t)magnitude;
    } else {
        if (magnitude > INT64_MAX) return false;
        *cents = (int64_t)magnitude;
    }
    return true;
}

bool es_money_create_cents(int64_t cents, es_money_t **out) {
    return money_from_cents(cents, out);
}

bool es_money_create_ratio(int64_t numerator, int64_t denominator, es_money_t **out) {
    if (!out || !denominator) return false;
    int64_t cents = 0;
    if (exact_cents_from_ratio(numerator, denominator, &cents)) return money_from_cents(cents, out);
    es_rat_t *exact = NULL;
    if (!es_rat_create(numerator, denominator, &exact)) return false;
    if (!money_from_rat(exact, out)) {
        es_rat_destroy(exact);
        return false;
    }
    return true;
}

bool es_money_retain(const es_money_t *value, es_money_t **out) {
    if (!value || !out) return false;
    size_t references = atomic_load_explicit(&value->references, memory_order_relaxed);
    while (references && references < SIZE_MAX) {
        if (atomic_compare_exchange_weak_explicit((atomic_size_t *)&value->references, &references, references + 1, memory_order_relaxed, memory_order_relaxed)) {
            *out = (es_money_t *)value;
            return true;
        }
    }
    return false;
}

static bool money_operate(const es_money_t *a, const es_money_t *b, es_money_t **out, bool subtract) {
    if (!a || !b || !out) return false;
    int64_t cents = 0;
    if (a->small && b->small && (subtract ? subtract_i64(a->cents, b->cents, &cents) : add_i64(a->cents, b->cents, &cents))) return money_from_cents(cents, out);
    return money_binary_rat(a, b, out, subtract);
}

bool es_money_add(const es_money_t *a, const es_money_t *b, es_money_t **out) { return money_operate(a, b, out, false); }
bool es_money_subtract(const es_money_t *a, const es_money_t *b, es_money_t **out) { return money_operate(a, b, out, true); }

static bool money_many(const es_money_t *const *left, const es_money_t *const *right, size_t count, es_money_t **out, bool subtract) {
    if (!out || (count && (!left || !right)) || count > SIZE_MAX / sizeof(es_money_t *)) return false;
    es_money_t **results = count ? calloc(count, sizeof(es_money_t *)) : NULL;
    if (count && !results) return false;
    if (count && count <= SIZE_MAX / sizeof(int64_t)) {
        int64_t *left_cents = malloc(count * sizeof(int64_t));
        int64_t *right_cents = malloc(count * sizeof(int64_t));
        if (left_cents && right_cents) {
            bool all_exact_cents = true;
            for (size_t i = 0; i < count; i++) {
                if (!left[i] || !right[i] || !left[i]->small || !right[i]->small) {
                    all_exact_cents = false;
                    break;
                }
                left_cents[i] = left[i]->cents;
                right_cents[i] = right[i]->cents;
            }
            if (all_exact_cents) {
                bool ok = money_cents_many(left_cents, right_cents, count, results, subtract);
                free(left_cents);
                free(right_cents);
                if (!ok) {
                    free(results);
                    return false;
                }
                memcpy(out, results, count * sizeof(es_money_t *));
                free(results);
                return true;
            }
        }
        free(left_cents);
        free(right_cents);
    }
    bool ok = true;
    for (size_t i = 0; i < count && ok; i++) ok = subtract ? es_money_subtract(left[i], right[i], &results[i]) : es_money_add(left[i], right[i], &results[i]);
    if (!ok) {
        for (size_t i = 0; i < count; i++) es_money_destroy(results[i]);
        free(results);
        return false;
    }
    if (count) memcpy(out, results, count * sizeof(es_money_t *));
    free(results);
    return true;
}

bool es_money_add_many(const es_money_t *const *left, const es_money_t *const *right, size_t count, es_money_t **out) {
    return money_many(left, right, count, out, false);
}

bool es_money_subtract_many(const es_money_t *const *left, const es_money_t *const *right, size_t count, es_money_t **out) {
    return money_many(left, right, count, out, true);
}

bool es_money_scale(const es_money_t *value, int64_t numerator, int64_t denominator, es_money_t **out) {
    if (!value || !out || !denominator) return false;
    if (value->small) {
        int64_t product = 0;
        if (multiply_i64(value->cents, numerator, &product) && !(product == INT64_MIN && denominator == -1) && product % denominator == 0) return money_from_cents(product / denominator, out);
    }
    es_rat_t *factor = NULL;
    if (!es_rat_create(numerator, denominator, &factor)) return false;
    bool ok = es_money_scale_rational(value, factor, out);
    es_rat_destroy(factor);
    return ok;
}

static bool money_apply_rational(const es_money_t *value, const es_rat_t *factor, es_money_t **out, bool divide) {
    if (!value || !factor || !out) return false;
    es_rat_t *exact = NULL, *result = NULL;
    if (!money_to_rat(value, &exact)) return false;
    bool ok = divide ? es_rat_divide(exact, factor, &result) : es_rat_multiply(exact, factor, &result);
    es_rat_destroy(exact);
    if (!ok) return false;
    if (!money_from_rat(result, out)) {
        es_rat_destroy(result);
        return false;
    }
    return true;
}

bool es_money_scale_rational(const es_money_t *value, const es_rat_t *factor, es_money_t **out) {
    return money_apply_rational(value, factor, out, false);
}

bool es_money_divide_rational(const es_money_t *value, const es_rat_t *divisor, es_money_t **out) {
    return money_apply_rational(value, divisor, out, true);
}

bool es_money_compare(const es_money_t *a, const es_money_t *b, int64_t *ordering) {
    if (!a || !b || !ordering) return false;
    if (a->small && b->small) {
        *ordering = a->cents < b->cents ? -1 : a->cents > b->cents ? 1 : 0;
        return true;
    }
    es_rat_t *left = NULL, *right = NULL;
    if (!money_to_rat(a, &left) || !money_to_rat(b, &right)) {
        es_rat_destroy(left);
        es_rat_destroy(right);
        return false;
    }
    bool ok = es_rat_compare(left, right, ordering);
    es_rat_destroy(left);
    es_rat_destroy(right);
    return ok;
}

static bool rat_compare_i64(const es_rat_t *value, int64_t integer, int64_t *ordering) {
    es_rat_t *other = NULL;
    if (!es_rat_create(integer, 1, &other)) return false;
    bool ok = es_rat_compare(value, other, ordering);
    es_rat_destroy(other);
    return ok;
}

static bool rat_add_half(const es_rat_t *value, int64_t sign, es_rat_t **out) {
    es_rat_t *half = NULL;
    if (!es_rat_create(sign, 2, &half)) return false;
    bool ok = es_rat_add(value, half, out);
    es_rat_destroy(half);
    return ok;
}

static bool rounded_positive_magnitude(const es_rat_t *magnitude, int64_t *rounded) {
    es_rat_t *shifted = NULL;
    if (!rat_add_half(magnitude, 1, &shifted)) return false;
    int64_t low = 0, high = INT64_MAX;
    bool ok = true;
    while (low < high) {
        uint64_t distance = (uint64_t)high - (uint64_t)low;
        int64_t middle = low + (int64_t)(distance / 2 + distance % 2);
        int64_t ordering = 0;
        if (!rat_compare_i64(shifted, middle, &ordering)) {
            ok = false;
            break;
        }
        if (ordering >= 0) low = middle;
        else high = middle - 1;
    }
    if (ok) *rounded = low;
    es_rat_destroy(shifted);
    return ok;
}

bool es_money_round_cents(const es_money_t *value, int64_t *cents) {
    if (!value || !cents) return false;
    if (value->small) {
        *cents = value->cents;
        return true;
    }
    es_rat_t *scale = NULL, *amount = NULL, *low = NULL, *high = NULL, *min_int = NULL, *max_int = NULL, *zero = NULL;
    es_rat_t *magnitude = NULL, *negative_one = NULL, *min_limit = NULL;
    int64_t ordering = 0;
    int64_t result = 0;
    bool ok = false;
    if (!es_rat_create(100, 1, &scale) || !es_rat_multiply(value->exact, scale, &amount)) goto done;
    es_rat_destroy(scale); scale = NULL;
    if (!es_rat_create(INT64_MIN, 1, &min_int) || !es_rat_create(INT64_MAX, 1, &max_int) || !es_rat_create(0, 1, &zero)) goto done;
    if (!rat_add_half(min_int, -1, &low) || !rat_add_half(max_int, 1, &high)) goto done;
    if (!es_rat_compare(amount, low, &ordering) || ordering <= 0) goto done;
    if (!es_rat_compare(amount, high, &ordering) || ordering >= 0) goto done;
    if (!es_rat_compare(amount, zero, &ordering)) goto done;
    if (ordering < 0) {
        if (!es_rat_create(-1, 1, &negative_one) || !es_rat_multiply(amount, negative_one, &magnitude)) goto done;
        if (!rat_add_half(max_int, 1, &min_limit)) goto done;
        if (!es_rat_compare(magnitude, min_limit, &ordering)) goto done;
        if (ordering >= 0) result = INT64_MIN;
        else {
            if (!rounded_positive_magnitude(magnitude, &result)) goto done;
            if (result == INT64_MIN) goto done;
            result = -result;
        }
    } else {
        if (!es_rat_compare(amount, max_int, &ordering)) goto done;
        if (ordering >= 0) result = INT64_MAX;
        else if (!rounded_positive_magnitude(amount, &result)) goto done;
    }
    *cents = result;
    ok = true;
done:
    es_rat_destroy(scale); es_rat_destroy(amount); es_rat_destroy(low); es_rat_destroy(high); es_rat_destroy(min_int); es_rat_destroy(max_int); es_rat_destroy(zero);
    es_rat_destroy(magnitude); es_rat_destroy(negative_one); es_rat_destroy(min_limit);
    return ok;
}

static bool increment_digits(char *digits, size_t *length, size_t capacity) {
    size_t at = *length;
    while (at && digits[at - 1] == '9') digits[--at] = '0';
    if (at) {
        digits[at - 1]++;
        return true;
    }
    if (*length >= capacity) return false;
    memmove(digits + 1, digits, *length);
    digits[0] = '1';
    (*length)++;
    return true;
}

static bool rat_from_digits(const char *digits, size_t length, es_rat_t **out) {
    es_rat_t *value = NULL, *ten = NULL;
    if (!es_rat_create(0, 1, &value) || !es_rat_create(10, 1, &ten)) goto fail;
    for (size_t i = 0; i < length; i++) {
        es_rat_t *product = NULL, *digit = NULL, *sum = NULL;
        if (!es_rat_multiply(value, ten, &product) || !es_rat_create(digits[i] - '0', 1, &digit) || !es_rat_add(product, digit, &sum)) {
            es_rat_destroy(product); es_rat_destroy(digit); es_rat_destroy(sum);
            goto fail;
        }
        es_rat_destroy(value); es_rat_destroy(product); es_rat_destroy(digit);
        value = sum;
    }
    es_rat_destroy(ten);
    *out = value;
    return true;
fail:
    es_rat_destroy(value);
    es_rat_destroy(ten);
    return false;
}

static bool format_spilled_money(const es_money_t *value, char *buffer, int64_t capacity, int64_t *required) {
    es_rat_t *approximate_value = NULL, *scaled_value = NULL, *scale = NULL, *zero = NULL, *magnitude = NULL;
    es_rat_t *candidate = NULL, *half = NULL, *upper = NULL, *lower = NULL, *adjusted = NULL;
    es_rat_t *one_cent = NULL, *dollars = NULL;
    char *approximate = NULL, *digits = NULL, *dollar_text = NULL, *result = NULL;
    int64_t approximate_size = 0, dollar_size = 0, ordering = 0;
    size_t digit_length = 0;
    bool negative = false, ok = false;
    if (!money_to_rat(value, &approximate_value)) goto done;
    es_rat_format(approximate_value, NULL, 0, &approximate_size);
    if (approximate_size <= 0) goto done;
    approximate = malloc((size_t)approximate_size);
    if (!approximate || !es_rat_format(approximate_value, approximate, approximate_size, &approximate_size)) goto done;
    negative = approximate[0] == '-';
    const char *start = approximate + (negative ? 1 : 0);
    const char *decimal = strchr(start, '.');
    size_t integer_length = decimal ? (size_t)(decimal - start) : strlen(start);
    size_t decimal_length = decimal ? strlen(decimal + 1) : 0;
    size_t source_capacity = strlen(approximate) + 4;
    digits = malloc(source_capacity);
    if (!digits) goto done;
    for (size_t i = 0; i < integer_length; i++) {
        if (start[i] != ',') digits[digit_length++] = start[i];
    }
    digits[digit_length++] = decimal_length > 0 ? decimal[1] : '0';
    digits[digit_length++] = decimal_length > 1 ? decimal[2] : '0';
    char third = decimal_length > 2 ? decimal[3] : '0';
    size_t first_nonzero = 0;
    while (first_nonzero + 1 < digit_length && digits[first_nonzero] == '0') first_nonzero++;
    if (first_nonzero) {
        memmove(digits, digits + first_nonzero, digit_length - first_nonzero);
        digit_length -= first_nonzero;
    }
    if (third >= '5' && !increment_digits(digits, &digit_length, source_capacity)) goto done;
    if (!rat_from_digits(digits, digit_length, &candidate) || !es_rat_create(1, 2, &half) || !es_rat_add(candidate, half, &upper) || !es_rat_subtract(candidate, half, &lower)) goto done;
    if (!es_rat_create(0, 1, &zero) || !es_rat_compare(approximate_value, zero, &ordering)) goto done;
    negative = ordering < 0;
    if (negative) {
        es_rat_t *negative_one = NULL;
        if (!es_rat_create(-1, 1, &negative_one) || !es_rat_multiply(approximate_value, negative_one, &magnitude)) {
            es_rat_destroy(negative_one);
            goto done;
        }
        es_rat_destroy(negative_one);
    } else if (!es_rat_retain(approximate_value, &magnitude)) goto done;
    if (!es_rat_create(100, 1, &scale) || !es_rat_multiply(magnitude, scale, &scaled_value) || !es_rat_compare(scaled_value, upper, &ordering)) goto done;
    if (ordering >= 0) {
        if (!es_rat_create(1, 1, &one_cent) || !es_rat_add(candidate, one_cent, &adjusted)) goto done;
        es_rat_destroy(candidate); candidate = adjusted; adjusted = NULL;
    } else {
        if (!es_rat_compare(scaled_value, lower, &ordering)) goto done;
        if (ordering < 0) {
            if (!es_rat_create(1, 1, &one_cent) || !es_rat_subtract(candidate, one_cent, &adjusted)) goto done;
            es_rat_destroy(candidate); candidate = adjusted; adjusted = NULL;
        }
    }
    if (!es_rat_create(1, 100, &one_cent) || !es_rat_multiply(candidate, one_cent, &dollars)) goto done;
    es_rat_format(dollars, NULL, 0, &dollar_size);
    if (dollar_size <= 0) goto done;
    dollar_text = malloc((size_t)dollar_size);
    if (!dollar_text || !es_rat_format(dollars, dollar_text, dollar_size, &dollar_size)) goto done;
    size_t numeric_length = strlen(dollar_text);
    char *dollar_decimal = strchr(dollar_text, '.');
    if (dollar_decimal && strlen(dollar_decimal + 1) == 1) {
        char *expanded = realloc(dollar_text, numeric_length + 2);
        if (!expanded) goto done;
        dollar_text = expanded;
        dollar_text[numeric_length++] = '0';
        dollar_text[numeric_length] = 0;
    }
    size_t result_length = numeric_length + 1;
    int64_t is_zero = 0;
    if (!rat_compare_i64(candidate, 0, &is_zero)) goto done;
    bool show_sign = negative && is_zero != 0;
    result_length += show_sign ? 1 : 0;
    if (result_length >= INT64_MAX) goto done;
    result = malloc(result_length + 1);
    if (!result) goto done;
    size_t at = 0;
    if (show_sign) result[at++] = '-';
    result[at++] = '$';
    memcpy(result + at, dollar_text, numeric_length + 1);
    *required = (int64_t)result_length + 1;
    if (!buffer || capacity < *required) goto done;
    memcpy(buffer, result, result_length + 1);
    ok = true;
done:
    es_rat_destroy(approximate_value); es_rat_destroy(scaled_value); es_rat_destroy(scale); es_rat_destroy(zero); es_rat_destroy(magnitude);
    es_rat_destroy(candidate); es_rat_destroy(half); es_rat_destroy(upper); es_rat_destroy(lower); es_rat_destroy(adjusted);
    es_rat_destroy(one_cent); es_rat_destroy(dollars);
    free(approximate); free(digits); free(dollar_text); free(result);
    return ok;
}

bool es_money_format(const es_money_t *value, char *buffer, int64_t capacity, int64_t *required) {
    if (!value || !required || capacity < 0) return false;
    if (!value->small) return format_spilled_money(value, buffer, capacity, required);
    int64_t cents = 0;
    if (!es_money_round_cents(value, &cents)) return false;
    uint64_t absolute = cents < 0 ? (uint64_t)(-(cents + 1)) + 1 : (uint64_t)cents;
    uint64_t dollars = absolute / 100;
    unsigned remainder = (unsigned)(absolute % 100);
    char digits[32];
    int digit_count = snprintf(digits, sizeof(digits), "%" PRIu64, dollars);
    if (digit_count < 1 || (size_t)digit_count >= sizeof(digits)) return false;
    size_t dollar_digits = (size_t)digit_count;
    size_t commas = (dollar_digits - 1) / 3;
    bool show_cents = remainder != 0;
    size_t length = (cents < 0 ? 1 : 0) + 1 + dollar_digits + commas + (show_cents ? 3 : 0);
    if (length >= INT64_MAX) return false;
    *required = (int64_t)length + 1;
    if (!buffer || capacity < *required) return false;
    size_t at = 0;
    if (cents < 0) buffer[at++] = '-';
    buffer[at++] = '$';
    for (size_t i = 0; i < dollar_digits; i++) {
        if (i && (dollar_digits - i) % 3 == 0) buffer[at++] = ',';
        buffer[at++] = digits[i];
    }
    if (show_cents) {
        buffer[at++] = '.';
        buffer[at++] = (char)('0' + remainder / 10);
        buffer[at++] = (char)('0' + remainder % 10);
    }
    buffer[at] = 0;
    return true;
}

static uint32_t bulk_add_overflow_mask(const int64_t *left, const int64_t *right, int64_t *sums, bool subtract) {
#if defined(__AVX2__)
    __m256i a = _mm256_loadu_si256((const __m256i *)left);
    __m256i b = _mm256_loadu_si256((const __m256i *)right);
    __m256i sum = subtract ? _mm256_sub_epi64(a, b) : _mm256_add_epi64(a, b);
    __m256i signs = subtract ? _mm256_and_si256(_mm256_xor_si256(a, b), _mm256_xor_si256(a, sum)) : _mm256_and_si256(_mm256_xor_si256(a, sum), _mm256_xor_si256(b, sum));
    __m256i overflow = _mm256_cmpgt_epi64(_mm256_setzero_si256(), signs);
    _mm256_storeu_si256((__m256i *)sums, sum);
    return (uint32_t)_mm256_movemask_pd(_mm256_castsi256_pd(overflow));
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
    int64x2_t a = vld1q_s64(left);
    int64x2_t b = vld1q_s64(right);
    int64x2_t sum = subtract ? vsubq_s64(a, b) : vaddq_s64(a, b);
    int64x2_t signs = subtract ? vandq_s64(veorq_s64(a, b), veorq_s64(a, sum)) : vandq_s64(veorq_s64(a, sum), veorq_s64(b, sum));
    int64x2_t overflow = vcltq_s64(signs, vdupq_n_s64(0));
    int64_t mask[2];
    vst1q_s64(sums, sum);
    vst1q_s64(mask, overflow);
    return (mask[0] < 0 ? 1u : 0u) | (mask[1] < 0 ? 2u : 0u);
#else
    uint32_t mask = 0;
    for (size_t i = 0; i < 2; i++) {
        bool exact = subtract ? subtract_i64(left[i], right[i], &sums[i]) : add_i64(left[i], right[i], &sums[i]);
        if (!exact) mask |= (uint32_t)1 << i;
    }
    return mask;
#endif
}

static bool money_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out, bool subtract) {
    if (!out || (count && (!left || !right)) || count > SIZE_MAX / sizeof(es_money_t *)) return false;
    es_money_t **results = count ? calloc(count, sizeof(es_money_t *)) : NULL;
    if (count && !results) return false;
    size_t index = 0;
    bool ok = true;
    while (index < count && ok) {
#if defined(__AVX2__)
        const size_t width = 4;
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
        const size_t width = 2;
#else
        const size_t width = 2;
#endif
        if (count - index >= width) {
            int64_t sums[4] = {0, 0, 0, 0};
            uint32_t overflow = bulk_add_overflow_mask(left + index, right + index, sums, subtract);
            for (size_t lane = 0; lane < width && ok; lane++) {
                if (overflow & ((uint32_t)1 << lane)) {
                    es_money_t *a = NULL, *b = NULL;
                    if (!es_money_create_cents(left[index + lane], &a) || !es_money_create_cents(right[index + lane], &b)) {
                        es_money_destroy(a);
                        es_money_destroy(b);
                        ok = false;
                    } else {
                        ok = subtract ? es_money_subtract(a, b, &results[index + lane]) : es_money_add(a, b, &results[index + lane]);
                        es_money_destroy(a);
                        es_money_destroy(b);
                    }
                } else {
                    ok = es_money_create_cents(sums[lane], &results[index + lane]);
                }
            }
            index += width;
        } else {
            int64_t sum = 0;
            bool exact = subtract ? subtract_i64(left[index], right[index], &sum) : add_i64(left[index], right[index], &sum);
            if (exact) ok = es_money_create_cents(sum, &results[index]);
            else {
                es_money_t *a = NULL, *b = NULL;
                if (!es_money_create_cents(left[index], &a) || !es_money_create_cents(right[index], &b)) {
                    es_money_destroy(a);
                    es_money_destroy(b);
                    ok = false;
                } else {
                    ok = subtract ? es_money_subtract(a, b, &results[index]) : es_money_add(a, b, &results[index]);
                    es_money_destroy(a);
                    es_money_destroy(b);
                }
            }
            index++;
        }
    }
    if (!ok) {
        for (size_t i = 0; i < count; i++) es_money_destroy(results[i]);
        free(results);
        return false;
    }
    if (count) memcpy(out, results, count * sizeof(es_money_t *));
    free(results);
    return true;
}

bool es_money_add_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out) {
    return money_cents_many(left, right, count, out, false);
}

bool es_money_subtract_cents_many(const int64_t *left, const int64_t *right, size_t count, es_money_t **out) {
    return money_cents_many(left, right, count, out, true);
}

bool es_money_filter_cents(const int64_t *values, size_t count, int64_t minimum, int64_t maximum, size_t *indices, size_t capacity, size_t *required) {
    if (!required || (count && !values) || (capacity && !indices) || minimum > maximum || count > SIZE_MAX / sizeof(size_t)) return false;
    size_t *matches = count ? malloc(count * sizeof(size_t)) : NULL;
    if (count && !matches) return false;
    size_t matched = 0;
    size_t index = 0;
    while (index < count) {
#if defined(__AVX2__)
        uint32_t selected = 0;
        if (count - index >= 4) {
            __m256i value = _mm256_loadu_si256((const __m256i *)(values + index));
            __m256i low = _mm256_cmpgt_epi64(_mm256_set1_epi64x(minimum), value);
            __m256i high = _mm256_cmpgt_epi64(value, _mm256_set1_epi64x(maximum));
            __m256i keep = _mm256_andnot_si256(_mm256_or_si256(low, high), _mm256_set1_epi64x(-1));
            selected = (uint32_t)_mm256_movemask_pd(_mm256_castsi256_pd(keep));
            for (size_t lane = 0; lane < 4; lane++) if (selected & ((uint32_t)1 << lane)) matches[matched++] = index + lane;
            index += 4;
            continue;
        }
#elif defined(__ARM_NEON) || defined(__ARM_NEON__)
        uint32_t selected = 0;
        if (count - index >= 2) {
            int64x2_t value = vld1q_s64(values + index);
            uint64x2_t low = vcgtq_s64(vdupq_n_s64(minimum), value);
            uint64x2_t high = vcgtq_s64(value, vdupq_n_s64(maximum));
            uint64x2_t keep = vreinterpretq_u64_u8(vmvnq_u8(vreinterpretq_u8_u64(vorrq_u64(low, high))));
            uint64_t mask[2];
            vst1q_u64(mask, keep);
            selected = (mask[0] ? 1u : 0u) | (mask[1] ? 2u : 0u);
            for (size_t lane = 0; lane < 2; lane++) if (selected & ((uint32_t)1 << lane)) matches[matched++] = index + lane;
            index += 2;
            continue;
        }
#endif
        if (values[index] >= minimum && values[index] <= maximum) matches[matched++] = index;
        index++;
    }
    *required = matched;
    if (capacity < matched) {
        free(matches);
        return false;
    }
    if (matched) memmove(indices, matches, matched * sizeof(size_t));
    free(matches);
    return true;
}

void es_money_destroy(es_money_t *value) {
    if (!value) return;
    if (atomic_fetch_sub_explicit(&value->references, 1, memory_order_acq_rel) != 1) return;
    es_rat_destroy(value->exact);
    free(value);
}
