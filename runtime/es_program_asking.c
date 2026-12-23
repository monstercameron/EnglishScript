#include "es_program_asking.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static const int64_t POWERS_OF_TEN[10] = {
    1, 10, 100, 1000, 10000, 100000, 1000000, 10000000, 100000000, 1000000000
};

static _Noreturn void asking_out_of_memory(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static bool is_ascii_digit(char ch) { return ch >= '0' && ch <= '9'; }

static char lower_ascii(char ch) { return ch >= 'A' && ch <= 'Z' ? (char)(ch + ('a' - 'A')) : ch; }

static bool equals_word(const char *bytes, size_t length, const char *word) {
    size_t want = strlen(word);
    if (length != want) return false;
    for (size_t i = 0; i < length; i++)
        if (lower_ascii(bytes[i]) != word[i]) return false;
    return true;
}

static char *read_stdin_line(size_t *length_out) {
    size_t capacity = 64, length = 0;
    char *buffer = malloc(capacity);
    if (!buffer) asking_out_of_memory();
    int ch;
    while ((ch = fgetc(stdin)) != EOF) {
        if (ch == '\n') break;
        if (length + 1 >= capacity) {
            if (capacity > SIZE_MAX / 2) {
                free(buffer);
                asking_out_of_memory();
            }
            capacity *= 2;
            char *next = realloc(buffer, capacity);
            if (!next) {
                free(buffer);
                asking_out_of_memory();
            }
            buffer = next;
        }
        buffer[length++] = (char)ch;
    }
    if (ch == EOF && length == 0) {
        free(buffer);
        return NULL;
    }
    buffer[length] = '\0';
    *length_out = length;
    return buffer;
}

static bool match_number(const char *text, size_t length, size_t *int_start_out, size_t *int_end_out,
                         size_t *frac_start_out, size_t *frac_end_out, bool *negative_out) {
    if (!length) return false;
    size_t i = 0;
    bool negative = false;
    if (text[i] == '-') {
        negative = true;
        i++;
    }
    if (i >= length || !is_ascii_digit(text[i])) return false;
    size_t int_start = i;
    while (i < length && is_ascii_digit(text[i])) i++;
    if (i < length && text[i] == ',') {
        size_t first_group = i - int_start;
        if (first_group < 1 || first_group > 3 || text[int_start] == '0') return false;
        while (i < length && text[i] == ',') {
            i++;
            if (i + 3 > length || !is_ascii_digit(text[i]) || !is_ascii_digit(text[i + 1]) || !is_ascii_digit(text[i + 2]))
                return false;
            i += 3;
        }
    }
    size_t int_end = i;
    size_t frac_start = 0, frac_end = 0;
    if (i < length && text[i] == '.') {
        i++;
        frac_start = i;
        while (i < length && is_ascii_digit(text[i])) i++;
        if (i == frac_start) return false;
        frac_end = i;
    }
    if (i != length) return false;
    *int_start_out = int_start;
    *int_end_out = int_end;
    *frac_start_out = frac_start;
    *frac_end_out = frac_end;
    *negative_out = negative;
    return true;
}

static esv add_digits(esv acc, const char *text, size_t start, size_t end, size_t *count_out) {
    int64_t chunk = 0;
    int width = 0;
    size_t count = 0;
    for (size_t i = start; i < end; i++) {
        if (text[i] == ',') continue;
        chunk = chunk * 10 + (text[i] - '0');
        width++;
        count++;
        if (width == 9) {
            acc = es_add(es_multiply(acc, es_int(1000000000)), es_int(chunk));
            chunk = 0;
            width = 0;
        }
    }
    if (width > 0) acc = es_add(es_multiply(acc, es_int(POWERS_OF_TEN[width])), es_int(chunk));
    if (count_out) *count_out = count;
    return acc;
}

static esv power_of_ten(size_t count) {
    esv out = es_int(1);
    while (count >= 9) {
        out = es_multiply(out, es_int(1000000000));
        count -= 9;
    }
    if (count > 0) out = es_multiply(out, es_int(POWERS_OF_TEN[count]));
    return out;
}

static bool parse_number(const char *text, size_t length, esv *out) {
    size_t int_start, int_end, frac_start, frac_end;
    bool negative;
    if (!match_number(text, length, &int_start, &int_end, &frac_start, &frac_end, &negative)) return false;
    while (int_start < int_end && (text[int_start] == '0' || text[int_start] == ',')) int_start++;
    while (frac_end > frac_start && text[frac_end - 1] == '0') frac_end--;
    esv value = add_digits(es_int(0), text, int_start, int_end, NULL);
    if (frac_end > frac_start) {
        size_t frac_digits = 0;
        value = add_digits(value, text, frac_start, frac_end, &frac_digits);
        value = es_arithmetic(value, power_of_ten(frac_digits), '/');
    }
    *out = negative ? es_negative(value) : value;
    return true;
}

static esv trim_slice(const char *bytes, size_t length) {
    return es_text_trim(es_text(bytes, length));
}

static bool parse_reply(const char *line, size_t length, char kind, esv *out) {
    if (kind == 't') {
        while (length && (line[length - 1] == '\r' || line[length - 1] == '\n')) length--;
        *out = es_text(line, length);
        return true;
    }
    esv trimmed = trim_slice(line, length);
    const char *bytes = ((es_text_object *)trimmed.u.object)->bytes;
    size_t size = trimmed.u.object->count;
    if (kind == 'b') {
        if (equals_word(bytes, size, "yes") || equals_word(bytes, size, "y")) {
            *out = es_bool(true);
            return true;
        }
        if (equals_word(bytes, size, "no") || equals_word(bytes, size, "n")) {
            *out = es_bool(false);
            return true;
        }
        return false;
    }
    if (kind == 'm') {
        bool negative = size > 0 && bytes[0] == '-';
        if (negative) {
            trimmed = trim_slice(bytes + 1, size - 1);
            bytes = ((es_text_object *)trimmed.u.object)->bytes;
            size = trimmed.u.object->count;
        }
        if (size > 0 && bytes[0] == '$') {
            trimmed = trim_slice(bytes + 1, size - 1);
            bytes = ((es_text_object *)trimmed.u.object)->bytes;
            size = trimmed.u.object->count;
        } else if (size >= 4 && !memcmp(bytes + size - 4, " USD", 4)) {
            trimmed = trim_slice(bytes, size - 4);
            bytes = ((es_text_object *)trimmed.u.object)->bytes;
            size = trimmed.u.object->count;
        }
        if (size > 0 && bytes[0] == '-') return false;
        if (!parse_number(bytes, size, out)) return false;
        if (negative) *out = es_negative(*out);
        return true;
    }
    if (kind == 'p') {
        if (!size || bytes[size - 1] != '%') return false;
        trimmed = trim_slice(bytes, size - 1);
        bytes = ((es_text_object *)trimmed.u.object)->bytes;
        size = trimmed.u.object->count;
        if (!parse_number(bytes, size, out)) return false;
        *out = es_arithmetic(*out, es_int(100), '/');
        return true;
    }
    return parse_number(bytes, size, out);
}

static const char *retry_message(char kind) {
    switch (kind) {
    case 'n': return "Please answer with a number, such as 7 or 2.5.";
    case 'm': return "Please answer with an amount of money, such as $5 or $2.50.";
    case 'p': return "Please answer with a percentage, such as 10%.";
    case 'b': return "Please answer yes or no.";
    default: return "Please enter text that fits.";
    }
}

esv es_ask(esv prompt, char kind) {
    es_text_object *text = (es_text_object *)prompt.u.object;
    size_t mark = es_pool_count;
    for (;;) {
        fwrite(text->bytes, 1, text->head.count, stdout);
        fputc(' ', stdout);
        fflush(stdout);
        size_t length = 0;
        char *line = read_stdin_line(&length);
        if (!line) {
            fputc('\n', stdout);
            es_end(0);
        }
        esv value = es_nothing();
        bool ok = parse_reply(line, length, kind, &value);
        free(line);
        if (ok) return es_keep(mark, value);
        es_say(es_words(retry_message(kind)), false);
        es_tidy(mark);
    }
}
