#include "es_program_units.h"

#include <stdio.h>
#include <stdlib.h>

enum { DATE_MIN_ORDINAL = 1, DATE_MAX_ORDINAL = 3652059, CURRENCY_SLOT_BASE = 128 };

static const int64_t CURRENCY_SCALES[7] = {1, 10, 100, 1000, 10000, 100000, 1000000};
static const char *const WEEKDAYS[7] = {
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"
};

static const es_currency *active_currencies;
static int active_currency_count;

void es_units_currencies(const es_currency *table, int count) {
    active_currencies = table;
    active_currency_count = count;
}

static esv nearest(esv value) {
    esv size = es_floor(es_add(es_absolute(value), es_ratio(1, 2)));
    return es_compare(value, es_int(0)) < 0 ? es_negative(size) : size;
}

static bool is_leap_year(int year) {
    return (year % 4 == 0 && year % 100 != 0) || year % 400 == 0;
}

static int days_in_month(int year, int month) {
    static const int lengths[12] = {31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31};
    return month == 2 && is_leap_year(year) ? 29 : lengths[month - 1];
}

static void date_from_ordinal(int64_t ordinal, int *year, int *month, int *day) {
    int64_t z = ordinal + 305;
    int64_t era = (z >= 0 ? z : z - 146096) / 146097;
    int64_t doe = z - era * 146097;
    int64_t yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    int64_t y = yoe + era * 400;
    int64_t doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    int64_t mp = (5 * doy + 2) / 153;
    int64_t d = doy - (153 * mp + 2) / 5 + 1;
    int64_t m = mp + (mp < 10 ? 3 : -9);
    *year = (int)(y + (m <= 2));
    *month = (int)m;
    *day = (int)d;
}

static int64_t ordinal_from_date(int year, int month, int day) {
    int64_t yr = year - (month <= 2);
    int64_t era = (yr >= 0 ? yr : yr - 399) / 400;
    int64_t yoe = yr - era * 400;
    int64_t doy = (153 * (month + (month > 2 ? -3 : 9)) + 2) / 5 + day - 1;
    int64_t doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 305;
}

static int64_t checked_ordinal(esv date) {
    if (date.tag != ES_NUMBER || date.den != 1 || date.u.num < DATE_MIN_ORDINAL || date.u.num > DATE_MAX_ORDINAL)
        es_fail(es_words("That date is out of range."), es_nothing(), ES_T_FAIL, true);
    return date.u.num;
}

static esv show_date(esv value) {
    int year, month, day;
    date_from_ordinal(checked_ordinal(value), &year, &month, &day);
    char text[16];
    int length = snprintf(text, sizeof text, "%04d-%02d-%02d", year, month, day);
    return es_text(text, (size_t)length);
}

static esv show_time(esv value) {
    bool one = es_equal(value, es_int(1));
    esv parts[] = {es_show(value, 'n'), es_words(one ? " second" : " seconds")};
    return es_join(parts, 2);
}

static esv show_measure(esv value) {
    char text[64];
    int length;
    if (value.den == 1) length = snprintf(text, sizeof text, "%lld", (long long)value.u.num);
    else length = snprintf(text, sizeof text, "%lld/%u", (long long)value.u.num, value.den);
    return es_text(text, (size_t)length);
}

static esv show_currency(esv value, const es_currency *currency) {
    if (currency->blank) return es_show(value, 'n');
    int decimals = currency->decimals;
    int64_t scale = CURRENCY_SCALES[decimals];
    esv units = decimals ? nearest(es_multiply(value, es_int(scale))) : nearest(value);
    bool negative = es_compare(units, es_int(0)) < 0;
    units = es_absolute(units);
    esv whole = decimals ? es_floor(es_arithmetic(units, es_int(scale), '/')) : units;
    char tail[16] = "";
    if (decimals) {
        int64_t rest = es_subtract(units, es_multiply(whole, es_int(scale))).u.num;
        if (rest) snprintf(tail, sizeof tail, ".%0*lld", decimals, (long long)rest);
    }
    if (currency->symbol && currency->symbol[0]) {
        esv parts[] = {es_words(negative ? "-" : ""), es_words(currency->symbol), es_show(whole, 'n'), es_words(tail)};
        return es_join(parts, 4);
    }
    esv parts[] = {es_words(negative ? "-" : ""), es_show(whole, 'n'), es_words(tail), es_words(" "), es_words(currency->code)};
    return es_join(parts, 5);
}

esv es_units_show(esv value, char type) {
    unsigned char code = (unsigned char)type;
    if (code == 'D') return show_date(value);
    if (code == 'T') return show_time(value);
    if (code == 'M') return show_measure(value);
    if (code >= CURRENCY_SLOT_BASE) {
        int index = (int)code - CURRENCY_SLOT_BASE;
        if (active_currencies && index < active_currency_count)
            return show_currency(value, &active_currencies[index]);
    }
    abort();
}

esv es_currency_convert(esv amount, esv rate) {
    if (es_compare(rate, es_int(0)) <= 0)
        es_fail(es_words("An exchange rate must be more than 0."), es_nothing(), ES_T_ROUNDING, true);
    return es_multiply(amount, rate);
}

esv es_date_add_days(esv date, esv days) {
    if (!es_is_whole(days))
        es_fail(es_words("A date shifts by a whole number of days."), es_nothing(), ES_T_FAIL, true);
    esv result = es_add(date, days);
    checked_ordinal(result);
    return result;
}

esv es_date_diff_days(esv start, esv end) {
    checked_ordinal(start);
    checked_ordinal(end);
    return es_subtract(end, start);
}

esv es_date_part(esv date, char part) {
    int64_t ordinal = checked_ordinal(date);
    if (part == 'w') return es_words(WEEKDAYS[(ordinal - 1) % 7]);
    int year, month, day;
    date_from_ordinal(ordinal, &year, &month, &day);
    if (part == 'y') return es_int(year);
    if (part == 'm') return es_int(month);
    if (part == 'd') return es_int(day);
    abort();
}

static bool parse_digits(const char *bytes, int count, int *out) {
    int value = 0;
    for (int i = 0; i < count; i++) {
        if (bytes[i] < '0' || bytes[i] > '9') return false;
        value = value * 10 + (bytes[i] - '0');
    }
    *out = value;
    return true;
}

esv es_date_parse(esv text) {
    esv trimmed = es_text_trim(text);
    const char *bytes = ((es_text_object *)trimmed.u.object)->bytes;
    if (trimmed.u.object->count != 10 || bytes[4] != '-' || bytes[7] != '-') return es_nothing();
    int year, month, day;
    if (!parse_digits(bytes, 4, &year) || !parse_digits(bytes + 5, 2, &month) || !parse_digits(bytes + 8, 2, &day))
        return es_nothing();
    if (year < 1 || month < 1 || month > 12 || day < 1 || day > days_in_month(year, month)) return es_nothing();
    return es_int(ordinal_from_date(year, month, day));
}

esv es_shown_in(esv value, esv offset, esv scale, esv label) {
    esv scaled = es_arithmetic(es_subtract(value, offset), scale, '/');
    esv parts[] = {es_show(scaled, 'n'), es_words(" "), label};
    return es_join(parts, 3);
}

esv es_shown_per(esv value, esv scale, char currency, esv label) {
    esv scaled = es_multiply(value, scale);
    esv parts[] = {es_show(scaled, currency), es_words(" "), label};
    return es_join(parts, 3);
}
