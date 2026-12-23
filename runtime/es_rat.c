#include "es_rat.h"

#include <limits.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define ES_RAT_BASE 1000000000u

typedef struct {
    uint32_t *limbs;
    size_t count;
} es_big_t;

struct es_rat {
    atomic_size_t references;
    bool small;
    int64_t numerator;
    int64_t denominator;
    int sign;
    es_big_t big_numerator;
    es_big_t big_denominator;
};

static void big_free(es_big_t *value) {
    free(value->limbs);
    value->limbs = NULL;
    value->count = 0;
}

static void big_trim(es_big_t *value) {
    while (value->count && value->limbs[value->count - 1] == 0) value->count--;
    if (!value->count) {
        free(value->limbs);
        value->limbs = NULL;
    }
}

static bool big_from_u64(uint64_t number, es_big_t *out) {
    es_big_t result = {0};
    while (number) {
        uint32_t *next = realloc(result.limbs, (result.count + 1) * sizeof(uint32_t));
        if (!next) {
            big_free(&result);
            return false;
        }
        result.limbs = next;
        result.limbs[result.count++] = (uint32_t)(number % ES_RAT_BASE);
        number /= ES_RAT_BASE;
    }
    *out = result;
    return true;
}

static bool big_copy(const es_big_t *value, es_big_t *out) {
    es_big_t result = {0};
    if (value->count) {
        result.limbs = malloc(value->count * sizeof(uint32_t));
        if (!result.limbs) return false;
        memcpy(result.limbs, value->limbs, value->count * sizeof(uint32_t));
        result.count = value->count;
    }
    *out = result;
    return true;
}

static int big_compare(const es_big_t *a, const es_big_t *b) {
    if (a->count != b->count) return a->count < b->count ? -1 : 1;
    for (size_t i = a->count; i; i--) {
        if (a->limbs[i - 1] != b->limbs[i - 1]) return a->limbs[i - 1] < b->limbs[i - 1] ? -1 : 1;
    }
    return 0;
}

static bool big_add(const es_big_t *a, const es_big_t *b, es_big_t *out) {
    size_t count = a->count > b->count ? a->count : b->count;
    if (count == SIZE_MAX / sizeof(uint32_t)) return false;
    es_big_t result = {0};
    result.limbs = calloc(count + 1, sizeof(uint32_t));
    if (!result.limbs) return false;
    result.count = count + 1;
    uint64_t carry = 0;
    for (size_t i = 0; i < count; i++) {
        uint64_t sum = carry;
        if (i < a->count) sum += a->limbs[i];
        if (i < b->count) sum += b->limbs[i];
        result.limbs[i] = (uint32_t)(sum % ES_RAT_BASE);
        carry = sum / ES_RAT_BASE;
    }
    result.limbs[count] = (uint32_t)carry;
    big_trim(&result);
    *out = result;
    return true;
}

static bool big_subtract(const es_big_t *a, const es_big_t *b, es_big_t *out) {
    if (big_compare(a, b) < 0) return false;
    es_big_t result = {0};
    if (a->count) {
        result.limbs = calloc(a->count, sizeof(uint32_t));
        if (!result.limbs) return false;
        result.count = a->count;
    }
    int64_t borrow = 0;
    for (size_t i = 0; i < a->count; i++) {
        int64_t digit = (int64_t)a->limbs[i] - borrow - (i < b->count ? b->limbs[i] : 0);
        if (digit < 0) {
            digit += ES_RAT_BASE;
            borrow = 1;
        } else borrow = 0;
        result.limbs[i] = (uint32_t)digit;
    }
    big_trim(&result);
    *out = result;
    return true;
}

static bool big_multiply(const es_big_t *a, const es_big_t *b, es_big_t *out) {
    es_big_t result = {0};
    if (!a->count || !b->count) {
        *out = result;
        return true;
    }
    if (a->count > SIZE_MAX - b->count || a->count + b->count > SIZE_MAX / sizeof(uint32_t)) return false;
    result.count = a->count + b->count;
    result.limbs = calloc(result.count, sizeof(uint32_t));
    if (!result.limbs) return false;
    for (size_t i = 0; i < a->count; i++) {
        uint64_t carry = 0;
        for (size_t j = 0; j < b->count; j++) {
            uint64_t current = (uint64_t)result.limbs[i + j] + (uint64_t)a->limbs[i] * b->limbs[j] + carry;
            result.limbs[i + j] = (uint32_t)(current % ES_RAT_BASE);
            carry = current / ES_RAT_BASE;
        }
        size_t k = i + b->count;
        while (carry && k < result.count) {
            uint64_t current = (uint64_t)result.limbs[k] + carry;
            result.limbs[k++] = (uint32_t)(current % ES_RAT_BASE);
            carry = current / ES_RAT_BASE;
        }
    }
    big_trim(&result);
    *out = result;
    return true;
}

static bool big_mul_small(const es_big_t *a, uint32_t b, es_big_t *out) {
    es_big_t factor = {0};
    if (!big_from_u64(b, &factor)) return false;
    bool ok = big_multiply(a, &factor, out);
    big_free(&factor);
    return ok;
}

static bool big_shift_digit(es_big_t *value, uint32_t digit) {
    if (!value->count) return big_from_u64(digit, value);
    if (value->count >= SIZE_MAX / sizeof(uint32_t)) return false;
    uint32_t *next = realloc(value->limbs, (value->count + 1) * sizeof(uint32_t));
    if (!next) return false;
    value->limbs = next;
    memmove(value->limbs + 1, value->limbs, value->count * sizeof(uint32_t));
    value->limbs[0] = digit;
    value->count++;
    big_trim(value);
    return true;
}

static bool big_divmod(const es_big_t *a, const es_big_t *b, es_big_t *quotient, es_big_t *remainder) {
    if (!b->count) return false;
    es_big_t q = {0}, r = {0};
    if (a->count) {
        q.limbs = calloc(a->count, sizeof(uint32_t));
        if (!q.limbs) return false;
        q.count = a->count;
    }
    for (size_t pos = a->count; pos; pos--) {
        if (!big_shift_digit(&r, a->limbs[pos - 1])) goto fail;
        uint32_t low = 0, high = ES_RAT_BASE - 1, digit = 0;
        while (low <= high) {
            uint32_t mid = low + (uint32_t)(((uint64_t)high - low) / 2);
            es_big_t product = {0};
            if (!big_mul_small(b, mid, &product)) goto fail;
            int comparison = big_compare(&product, &r);
            big_free(&product);
            if (comparison <= 0) {
                digit = mid;
                if (mid == ES_RAT_BASE - 1) break;
                low = mid + 1;
            } else {
                if (!mid) break;
                high = mid - 1;
            }
        }
        q.limbs[pos - 1] = digit;
        if (digit) {
            es_big_t product = {0}, next = {0};
            if (!big_mul_small(b, digit, &product)) goto fail;
            bool ok = big_subtract(&r, &product, &next);
            big_free(&product);
            if (!ok) goto fail;
            big_free(&r);
            r = next;
        }
    }
    big_trim(&q);
    *quotient = q;
    *remainder = r;
    return true;
fail:
    big_free(&q);
    big_free(&r);
    return false;
}

static bool big_gcd(const es_big_t *a, const es_big_t *b, es_big_t *out) {
    es_big_t x = {0}, y = {0};
    if (!big_copy(a, &x) || !big_copy(b, &y)) goto fail;
    while (y.count) {
        es_big_t q = {0}, r = {0};
        if (!big_divmod(&x, &y, &q, &r)) goto fail;
        big_free(&q);
        big_free(&x);
        x = y;
        y = r;
    }
    big_free(&y);
    *out = x;
    return true;
fail:
    big_free(&x);
    big_free(&y);
    return false;
}

static bool big_div_exact(const es_big_t *a, const es_big_t *b, es_big_t *out) {
    es_big_t q = {0}, r = {0};
    if (!big_divmod(a, b, &q, &r)) return false;
    bool exact = !r.count;
    big_free(&r);
    if (!exact) {
        big_free(&q);
        return false;
    }
    *out = q;
    return true;
}

static bool big_to_u64(const es_big_t *value, uint64_t *out) {
    uint64_t result = 0;
    for (size_t i = value->count; i; i--) {
        if (result > (UINT64_MAX - value->limbs[i - 1]) / ES_RAT_BASE) return false;
        result = result * ES_RAT_BASE + value->limbs[i - 1];
    }
    *out = result;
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

static bool add_i64(int64_t a, int64_t b, int64_t *out) {
    if ((b > 0 && a > INT64_MAX - b) || (b < 0 && a < INT64_MIN - b)) return false;
    *out = a + b;
    return true;
}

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

static bool rat_small_build(int64_t numerator, int64_t denominator, es_rat_t **out) {
    if (!out || denominator <= 0) return false;
    if (!numerator) denominator = 1;
    uint64_t divisor = gcd_u64(abs_i64(numerator), (uint64_t)denominator);
    if (divisor) {
        if (divisor == (uint64_t)INT64_MAX + 1) {
            if (numerator != INT64_MIN) return false;
            numerator = -1;
        } else numerator /= (int64_t)divisor;
        denominator /= (int64_t)divisor;
    }
    es_rat_t *result = calloc(1, sizeof(es_rat_t));
    if (!result) return false;
    atomic_init(&result->references, 1);
    result->small = true;
    result->numerator = numerator;
    result->denominator = denominator;
    *out = result;
    return true;
}

static bool rat_fast_operate(const es_rat_t *a, const es_rat_t *b, es_rat_t **out, int operation) {
    if (!a->small || !b->small) return false;
    int64_t numerator = 0, denominator = 0;
    if (operation == 0 || operation == 1) {
        uint64_t divisor = gcd_u64((uint64_t)a->denominator, (uint64_t)b->denominator);
        int64_t left_factor = b->denominator / (int64_t)divisor;
        int64_t right_factor = a->denominator / (int64_t)divisor;
        int64_t left = 0, right = 0;
        if (!multiply_i64(a->numerator, left_factor, &left) || !multiply_i64(b->numerator, right_factor, &right)) return false;
        if (operation == 1) {
            if (right == INT64_MIN) return false;
            right = -right;
        }
        if (!add_i64(left, right, &numerator) || !multiply_i64(a->denominator, left_factor, &denominator)) return false;
    } else if (operation == 2) {
        if (!multiply_i64(a->numerator, b->numerator, &numerator) || !multiply_i64(a->denominator, b->denominator, &denominator)) return false;
    } else {
        if (!b->numerator || b->numerator == INT64_MIN) return false;
        if (!multiply_i64(a->numerator, b->denominator, &numerator) || !multiply_i64(a->denominator, b->numerator, &denominator)) return false;
        if (denominator < 0) {
            if (denominator == INT64_MIN || numerator == INT64_MIN) return false;
            denominator = -denominator;
            numerator = -numerator;
        }
    }
    if (denominator <= 0) return false;
    return rat_small_build(numerator, denominator, out);
}

static bool rat_parts(const es_rat_t *value, int *sign, es_big_t *numerator, es_big_t *denominator) {
    if (value->small) {
        *sign = value->numerator < 0 ? -1 : value->numerator > 0 ? 1 : 0;
        if (!big_from_u64(abs_i64(value->numerator), numerator) || !big_from_u64((uint64_t)value->denominator, denominator)) {
            big_free(numerator);
            big_free(denominator);
            return false;
        }
    } else {
        *sign = value->sign;
        if (!big_copy(&value->big_numerator, numerator) || !big_copy(&value->big_denominator, denominator)) {
            big_free(numerator);
            big_free(denominator);
            return false;
        }
    }
    return true;
}

static bool rat_build(int sign, es_big_t *numerator, es_big_t *denominator, es_rat_t **out) {
    if (!denominator->count) return false;
    if (!numerator->count) {
        big_free(denominator);
        if (!big_from_u64(1, denominator)) return false;
        sign = 0;
    } else {
        es_big_t gcd = {0}, reduced_n = {0}, reduced_d = {0};
        if (!big_gcd(numerator, denominator, &gcd)) return false;
        bool ok = big_div_exact(numerator, &gcd, &reduced_n) && big_div_exact(denominator, &gcd, &reduced_d);
        big_free(&gcd);
        if (!ok) {
            big_free(&reduced_n);
            big_free(&reduced_d);
            return false;
        }
        big_free(numerator);
        big_free(denominator);
        *numerator = reduced_n;
        *denominator = reduced_d;
    }
    uint64_t n = 0, d = 0;
    bool n_fits = big_to_u64(numerator, &n);
    bool d_fits = big_to_u64(denominator, &d);
    bool signed_fits = sign < 0 ? n <= (uint64_t)INT64_MAX + 1 : n <= INT64_MAX;
    es_rat_t *result = calloc(1, sizeof(es_rat_t));
    if (!result) return false;
    atomic_init(&result->references, 1);
    if (n_fits && d_fits && d <= INT64_MAX && signed_fits) {
        result->small = true;
        result->numerator = sign < 0 ? (n == (uint64_t)INT64_MAX + 1 ? INT64_MIN : -(int64_t)n) : (int64_t)n;
        result->denominator = (int64_t)d;
        big_free(numerator);
        big_free(denominator);
    } else {
        result->small = false;
        result->sign = sign;
        result->big_numerator = *numerator;
        result->big_denominator = *denominator;
        numerator->limbs = NULL;
        numerator->count = 0;
        denominator->limbs = NULL;
        denominator->count = 0;
    }
    *out = result;
    return true;
}

static bool rat_operate(const es_rat_t *a, const es_rat_t *b, es_rat_t **out, int operation) {
    if (!a || !b || !out) return false;
    if (rat_fast_operate(a, b, out, operation)) return true;
    int sa = 0, sb = 0;
    es_big_t na = {0}, da = {0}, nb = {0}, db = {0};
    es_big_t left = {0}, right = {0}, numerator = {0}, denominator = {0};
    bool ok = false;
    if (!rat_parts(a, &sa, &na, &da) || !rat_parts(b, &sb, &nb, &db)) goto done;
    if (!da.count || !db.count) goto done;
    if (operation == 0 || operation == 1) {
        if (!big_multiply(&na, &db, &left) || !big_multiply(&nb, &da, &right) || !big_multiply(&da, &db, &denominator)) goto done;
        int second_sign = operation == 0 ? sb : -sb;
        if (!sa) {
            numerator = right;
            right = (es_big_t){0};
            sa = second_sign;
        } else if (!second_sign) {
            numerator = left;
            left = (es_big_t){0};
        } else if (sa == second_sign) {
            if (!big_add(&left, &right, &numerator)) goto done;
        } else {
            int order = big_compare(&left, &right);
            if (order >= 0) {
                if (!big_subtract(&left, &right, &numerator)) goto done;
            } else {
                if (!big_subtract(&right, &left, &numerator)) goto done;
                sa = second_sign;
            }
            if (!numerator.count) sa = 0;
        }
    } else if (operation == 2) {
        if (!big_multiply(&na, &nb, &numerator) || !big_multiply(&da, &db, &denominator)) goto done;
        sa *= sb;
    } else {
        if (!sb) goto done;
        if (!big_multiply(&na, &db, &numerator) || !big_multiply(&da, &nb, &denominator)) goto done;
        sa *= sb;
    }
    ok = rat_build(sa, &numerator, &denominator, out);
done:
    big_free(&na); big_free(&da); big_free(&nb); big_free(&db);
    big_free(&left); big_free(&right); big_free(&numerator); big_free(&denominator);
    return ok;
}

bool es_rat_create(int64_t numerator, int64_t denominator, es_rat_t **out) {
    if (!out || !denominator) return false;
    es_big_t n = {0}, d = {0};
    if (!big_from_u64(abs_i64(numerator), &n) || !big_from_u64(abs_i64(denominator), &d)) {
        big_free(&n); big_free(&d);
        return false;
    }
    int sign = numerator == 0 ? 0 : ((numerator < 0) != (denominator < 0) ? -1 : 1);
    bool ok = rat_build(sign, &n, &d, out);
    big_free(&n); big_free(&d);
    return ok;
}

bool es_rat_retain(const es_rat_t *value, es_rat_t **out) {
    if (!value || !out) return false;
    size_t references = atomic_load_explicit(&value->references, memory_order_relaxed);
    while (references && references < SIZE_MAX) {
        if (atomic_compare_exchange_weak_explicit((atomic_size_t *)&value->references, &references, references + 1, memory_order_relaxed, memory_order_relaxed)) {
            *out = (es_rat_t *)value;
            return true;
        }
    }
    return false;
}

bool es_rat_add(const es_rat_t *a, const es_rat_t *b, es_rat_t **out) { return rat_operate(a, b, out, 0); }
bool es_rat_subtract(const es_rat_t *a, const es_rat_t *b, es_rat_t **out) { return rat_operate(a, b, out, 1); }
bool es_rat_multiply(const es_rat_t *a, const es_rat_t *b, es_rat_t **out) { return rat_operate(a, b, out, 2); }
bool es_rat_divide(const es_rat_t *a, const es_rat_t *b, es_rat_t **out) { return rat_operate(a, b, out, 3); }

bool es_rat_compare(const es_rat_t *a, const es_rat_t *b, int64_t *ordering) {
    if (!a || !b || !ordering) return false;
    if (a->small && b->small && a->denominator == b->denominator) {
        *ordering = a->numerator < b->numerator ? -1 : a->numerator > b->numerator ? 1 : 0;
        return true;
    }
    int sa = 0, sb = 0;
    es_big_t na = {0}, da = {0}, nb = {0}, db = {0}, left = {0}, right = {0};
    bool ok = false;
    int result = 0;
    if (!rat_parts(a, &sa, &na, &da) || !rat_parts(b, &sb, &nb, &db)) goto done;
    if (!da.count || !db.count) goto done;
    if (sa != sb) result = sa < sb ? -1 : 1;
    else if (sa) {
        if (!big_multiply(&na, &db, &left) || !big_multiply(&nb, &da, &right)) goto done;
        result = big_compare(&left, &right) * sa;
    }
    *ordering = result;
    ok = true;
done:
    big_free(&na); big_free(&da); big_free(&nb); big_free(&db); big_free(&left); big_free(&right);
    return ok;
}

static bool big_decimal(const es_big_t *value, char **out, size_t *length) {
    if (!value->count) {
        char *zero = malloc(2);
        if (!zero) return false;
        zero[0] = '0'; zero[1] = 0;
        *out = zero; *length = 1;
        return true;
    }
    if (value->count > (SIZE_MAX - 2) / 9) return false;
    size_t capacity = value->count * 9 + 1;
    char *text = malloc(capacity);
    if (!text) return false;
    int count = snprintf(text, capacity, "%u", value->limbs[value->count - 1]);
    if (count < 0 || (size_t)count >= capacity) { free(text); return false; }
    size_t used = (size_t)count;
    for (size_t i = value->count - 1; i; i--) {
        count = snprintf(text + used, capacity - used, "%09u", value->limbs[i - 1]);
        if (count != 9) { free(text); return false; }
        used += 9;
    }
    *out = text; *length = used;
    return true;
}

bool es_rat_format(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required) {
    if (!value || !required || capacity < 0) return false;
    int sign = 0;
    es_big_t n = {0}, d = {0};
    es_big_t scale = {0}, scaled = {0}, quotient = {0}, remainder = {0}, twice = {0}, one = {0}, rounded = {0};
    char *digits = NULL, *text = NULL;
    size_t digit_count = 0;
    bool ok = false;
    if (!rat_parts(value, &sign, &n, &d)) goto done;
    if (!d.count || !big_from_u64(10000, &scale) || !big_multiply(&n, &scale, &scaled) || !big_divmod(&scaled, &d, &quotient, &remainder)) goto done;
    if (!big_from_u64(2, &one) || !big_multiply(&remainder, &one, &twice)) goto done;
    int round_cmp = big_compare(&twice, &d);
    if (round_cmp >= 0) {
        es_big_t increment = {0};
        if (!big_from_u64(1, &increment) || !big_add(&quotient, &increment, &rounded)) {
            big_free(&increment);
            goto done;
        }
        big_free(&increment);
    } else if (!big_copy(&quotient, &rounded)) goto done;
    if (!big_decimal(&rounded, &digits, &digit_count)) goto done;
    size_t padded_count = digit_count < 5 ? 5 : digit_count;
    if (padded_count > SIZE_MAX - 1) goto done;
    char *padded = malloc(padded_count + 1);
    if (!padded) goto done;
    size_t zeros = padded_count - digit_count;
    memset(padded, '0', zeros);
    memcpy(padded + zeros, digits, digit_count + 1);
    size_t whole_count = padded_count - 4;
    size_t commas = whole_count ? (whole_count - 1) / 3 : 0;
    size_t fraction_end = padded_count;
    while (fraction_end > whole_count && padded[fraction_end - 1] == '0') fraction_end--;
    size_t fraction_count = fraction_end - whole_count;
    bool show_sign = sign < 0 && rounded.count;
    if (whole_count > SIZE_MAX - commas - fraction_count - 4) { free(padded); goto done; }
    size_t length = (show_sign ? 1 : 0) + whole_count + commas + (fraction_count ? 1 + fraction_count : 0);
    if (length >= INT64_MAX) { free(padded); goto done; }
    text = malloc(length + 1);
    if (!text) { free(padded); goto done; }
    size_t at = 0;
    if (show_sign) text[at++] = '-';
    for (size_t i = 0; i < whole_count; i++) {
        if (i && (whole_count - i) % 3 == 0) text[at++] = ',';
        text[at++] = padded[i];
    }
    if (fraction_count) {
        text[at++] = '.';
        memcpy(text + at, padded + whole_count, fraction_count);
        at += fraction_count;
    }
    text[at] = 0;
    free(padded);
    *required = (int64_t)length + 1;
    if (!buffer || capacity < *required) goto done;
    memcpy(buffer, text, length + 1);
    ok = true;
done:
    free(digits); free(text); big_free(&n); big_free(&d); big_free(&scale); big_free(&scaled); big_free(&quotient); big_free(&remainder); big_free(&twice); big_free(&one); big_free(&rounded);
    return ok;
}

bool es_rat_format_exact(const es_rat_t *value, char *buffer, int64_t capacity, int64_t *required) {
    if (!value || !required || capacity < 0) return false;
    int sign = 0;
    es_big_t n = {0}, d = {0};
    char *num = NULL, *den = NULL;
    size_t num_len = 0, den_len = 0;
    bool ok = false;
    if (!rat_parts(value, &sign, &n, &d)) goto done;
    if (!big_decimal(&n, &num, &num_len) || !big_decimal(&d, &den, &den_len)) goto done;
    bool show_sign = sign < 0 && n.count;
    bool whole = d.count == 1 && d.limbs[0] == 1;
    size_t length = (show_sign ? 1 : 0) + num_len + (whole ? 0 : 1 + den_len);
    if (length >= INT64_MAX) goto done;
    *required = (int64_t)length + 1;
    if (!buffer || capacity < *required) goto done;
    size_t at = 0;
    if (show_sign) buffer[at++] = '-';
    memcpy(buffer + at, num, num_len);
    at += num_len;
    if (!whole) {
        buffer[at++] = '/';
        memcpy(buffer + at, den, den_len);
        at += den_len;
    }
    buffer[at] = 0;
    ok = true;
done:
    free(num); free(den); big_free(&n); big_free(&d);
    return ok;
}

bool es_rat_small(const es_rat_t *value, int64_t *numerator, int64_t *denominator) {
    if (!value || !value->small) return false;
    *numerator = value->numerator;
    *denominator = value->denominator;
    return true;
}

bool es_rat_floor(const es_rat_t *value, es_rat_t **out) {
    if (!value || !out) return false;
    int sign = 0;
    es_big_t n = {0}, d = {0}, quotient = {0}, remainder = {0}, one = {0}, next = {0}, whole = {0};
    bool ok = false;
    if (!rat_parts(value, &sign, &n, &d) || !big_divmod(&n, &d, &quotient, &remainder) || !big_from_u64(1, &one)) goto done;
    if (sign < 0 && remainder.count) {
        if (!big_add(&quotient, &one, &next)) goto done;
        whole = next;
        next = (es_big_t){0};
    } else {
        whole = quotient;
        quotient = (es_big_t){0};
    }
    ok = rat_build(sign, &whole, &one, out);
done:
    big_free(&n); big_free(&d); big_free(&quotient); big_free(&remainder); big_free(&one); big_free(&next); big_free(&whole);
    return ok;
}

void es_rat_destroy(es_rat_t *value) {
    if (!value) return;
    if (atomic_fetch_sub_explicit(&value->references, 1, memory_order_acq_rel) != 1) return;
    big_free(&value->big_numerator);
    big_free(&value->big_denominator);
    free(value);
}
