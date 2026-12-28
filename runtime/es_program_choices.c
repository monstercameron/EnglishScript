#include "es_program_choices.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static _Noreturn void choices_out_of_memory(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static void *choices_alloc(size_t size) {
    void *out = calloc(1, size ? size : 1);
    if (!out) choices_out_of_memory();
    return out;
}

static void *choices_realloc(void *ptr, size_t size) {
    void *out = realloc(ptr, size ? size : 1);
    if (!out) choices_out_of_memory();
    return out;
}

static const char *bytes_of(esv text) { return ((es_text_object *)text.u.object)->bytes; }
static esv *items_of(esv value) { return ((es_items *)value.u.object)->items; }

esv es_choice(esv tag, const esv *names, const esv *values, size_t count) {
    esv out = es_list_room(1 + 2 * count);
    out.tag = ES_CHOICE;
    out.u.object->tag = ES_CHOICE;
    es_list_push(out, tag);
    for (size_t i = 0; i < count; i++) {
        es_list_push(out, names[i]);
        es_list_push(out, values[i]);
    }
    return out;
}

esv es_choice_get(esv choice, esv name) {
    if (choice.tag != ES_CHOICE) return es_nothing();
    size_t count = choice.u.object->count;
    esv *items = items_of(choice);
    for (size_t i = 1; i + 1 < count; i += 2)
        if (es_equal(items[i], name)) return items[i + 1];
    return es_nothing();
}

bool es_choice_equals_text(esv choice, esv text) {
    return choice.u.object->count == 1 && es_equal(items_of(choice)[0], text);
}

bool es_choice_equal(esv a, esv b) {
    if (a.u.object->count != b.u.object->count) return false;
    esv *ai = items_of(a), *bi = items_of(b);
    if (!es_equal(ai[0], bi[0])) return false;
    size_t count = a.u.object->count;
    for (size_t i = 1; i + 1 < count; i += 2) {
        bool found = false;
        for (size_t j = 1; j + 1 < count; j += 2) {
            if (es_equal(ai[i], bi[j])) {
                if (!es_equal(ai[i + 1], bi[j + 1])) return false;
                found = true;
                break;
            }
        }
        if (!found) return false;
    }
    return true;
}

bool es_choice_tag_is(esv a, esv b) {
    if (a.tag == ES_CHOICE && b.tag == ES_TEXT) return es_equal(items_of(a)[0], b);
    if (b.tag == ES_CHOICE && a.tag == ES_TEXT) return es_equal(items_of(b)[0], a);
    return es_equal(a, b);
}

static void push_bytes(char **buf, size_t *len, size_t *cap, const char *data, size_t size) {
    if (*len + size > *cap) {
        size_t next = *cap ? *cap * 2 : 64;
        while (next < *len + size) next *= 2;
        *buf = choices_realloc(*buf, next);
        *cap = next;
    }
    if (size) memcpy(*buf + *len, data, size);
    *len += size;
}

static esv repr_text(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count;
    bool has_single = false, has_double = false;
    for (size_t i = 0; i < length; i++) {
        if (bytes[i] == '\'') has_single = true;
        if (bytes[i] == '"') has_double = true;
    }
    char quote = (has_single && !has_double) ? '"' : '\'';
    char *buf = NULL;
    size_t len = 0, cap = 0;
    push_bytes(&buf, &len, &cap, &quote, 1);
    for (size_t i = 0; i < length; i++) {
        unsigned char c = (unsigned char)bytes[i];
        if (c == '\\') push_bytes(&buf, &len, &cap, "\\\\", 2);
        else if (c == (unsigned char)quote) {
            push_bytes(&buf, &len, &cap, "\\", 1);
            push_bytes(&buf, &len, &cap, &quote, 1);
        } else if (c == '\n') push_bytes(&buf, &len, &cap, "\\n", 2);
        else if (c == '\r') push_bytes(&buf, &len, &cap, "\\r", 2);
        else if (c == '\t') push_bytes(&buf, &len, &cap, "\\t", 2);
        else if (c < 0x20 || c == 0x7f) {
            char esc[8];
            int wrote = snprintf(esc, sizeof esc, "\\x%02x", c);
            push_bytes(&buf, &len, &cap, esc, (size_t)wrote);
        } else push_bytes(&buf, &len, &cap, (const char *)&bytes[i], 1);
    }
    push_bytes(&buf, &len, &cap, &quote, 1);
    esv out = es_text(buf, len);
    free(buf);
    return out;
}

static esv show_plain(esv value);

static esv repr_item(esv value) {
    char num[64];
    switch (value.tag) {
    case ES_NOTHING: return es_words("None");
    case ES_BOOL: return es_words(es_true(value) ? "True" : "False");
    case ES_TEXT: return repr_text(value);
    case ES_NUMBER: {
        int wrote = snprintf(num, sizeof num, "Fraction(%lld, %u)", (long long)value.u.num, value.den);
        return es_text(num, (size_t)wrote);
    }
    case ES_LIST: {
        size_t count = value.u.object->count;
        if (!count) return es_words("()");
        esv *parts = choices_alloc((count * 2 + 2) * sizeof(esv));
        int at = 0;
        parts[at++] = es_words("(");
        for (size_t i = 0; i < count; i++) {
            if (i) parts[at++] = es_words(", ");
            parts[at++] = repr_item(items_of(value)[i]);
        }
        parts[at++] = es_words(count == 1 ? ",)" : ")");
        esv out = es_join(parts, at);
        free(parts);
        return out;
    }
    case ES_CHOICE: {
        size_t count = value.u.object->count;
        esv *items = items_of(value);
        esv *parts = choices_alloc((count * 3 + 4) * sizeof(esv));
        int at = 0;
        parts[at++] = es_words("TaggedValue(");
        parts[at++] = repr_text(items[0]);
        parts[at++] = es_words(", [");
        for (size_t i = 1; i + 1 < count; i += 2) {
            if (i > 1) parts[at++] = es_words(", ");
            parts[at++] = es_words("(");
            parts[at++] = repr_text(items[i]);
            parts[at++] = es_words(", ");
            parts[at++] = repr_item(items[i + 1]);
            parts[at++] = es_words(")");
        }
        parts[at++] = es_words("])");
        esv out = es_join(parts, at);
        free(parts);
        return out;
    }
    default: return show_plain(value);
    }
}

static esv show_plain(esv value) {
    switch (value.tag) {
    case ES_MAP: {
        size_t count = value.u.object->count;
        esv *parts = choices_alloc((count * 2 + 2) * sizeof(esv));
        int at = 0;
        parts[at++] = es_words("{");
        for (size_t i = 0; i + 1 < count; i += 2) {
            if (i) parts[at++] = es_words(", ");
            parts[at++] = show_plain(items_of(value)[i]);
            parts[at++] = es_words(": ");
            parts[at++] = show_plain(items_of(value)[i + 1]);
        }
        parts[at++] = es_words("}");
        esv out = es_join(parts, at);
        free(parts);
        return out;
    }
    case ES_SET: {
        size_t count = value.u.object->count;
        if (!count) return es_text("", 0);
        esv *parts = choices_alloc((count * 2) * sizeof(esv));
        int at = 0;
        for (size_t i = 0; i < count; i++) {
            if (i) parts[at++] = es_words(", ");
            parts[at++] = show_plain(items_of(value)[i]);
        }
        esv out = es_join(parts, at);
        free(parts);
        return out;
    }
    case ES_LIST: return repr_item(value);
    case ES_CHOICE: return es_choice_show(value);
    default: return es_show(value, 'u');
    }
}

esv es_choice_show(esv choice) {
    size_t count = choice.u.object->count;
    esv *items = items_of(choice);
    if (count <= 1) return items[0];
    size_t fields = (count - 1) / 2;
    esv *parts = choices_alloc((fields * 4 + 3) * sizeof(esv));
    int at = 0;
    parts[at++] = items[0];
    parts[at++] = es_words(" (");
    for (size_t i = 1; i + 1 < count; i += 2) {
        if (i > 1) parts[at++] = es_words(", ");
        parts[at++] = items[i];
        parts[at++] = es_words(" is ");
        char letter = es_measure_letter(items[0], items[i]);
        parts[at++] = letter ? es_show(items[i + 1], letter) : show_plain(items[i + 1]);
    }
    parts[at++] = es_words(")");
    esv out = es_join(parts, at);
    free(parts);
    return out;
}

esv es_map_keys(esv map) {
    size_t count = map.u.object->count;
    esv out = es_list_room(count / 2);
    esv *items = items_of(map);
    for (size_t i = 0; i + 1 < count; i += 2) es_list_push(out, items[i]);
    return out;
}

esv es_map_values(esv map) {
    size_t count = map.u.object->count;
    esv out = es_list_room(count / 2);
    esv *items = items_of(map);
    for (size_t i = 0; i + 1 < count; i += 2) es_list_push(out, items[i + 1]);
    return out;
}

esv es_char_code(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count;
    size_t count = 0;
    for (size_t at = 0; at < length; at++) count += ((unsigned char)bytes[at] & 0xC0) != 0x80;
    if (count != 1) {
        char num[32];
        snprintf(num, sizeof num, "%zu", count);
        esv parts[] = {
            es_words("\"the character code of\" needs one character, not text of length "),
            es_words(num),
            es_words("."),
        };
        es_fail(es_join(parts, 3), es_nothing(), ES_T_ROUNDING, true);
    }
    const unsigned char *s = (const unsigned char *)bytes;
    uint32_t cp;
    if (length == 1) cp = s[0];
    else if (length == 2) cp = ((uint32_t)(s[0] & 0x1F) << 6) | (s[1] & 0x3F);
    else if (length == 3) cp = ((uint32_t)(s[0] & 0x0F) << 12) | ((uint32_t)(s[1] & 0x3F) << 6) | (s[2] & 0x3F);
    else cp = ((uint32_t)(s[0] & 0x07) << 18) | ((uint32_t)(s[1] & 0x3F) << 12) | ((uint32_t)(s[2] & 0x3F) << 6) | (s[3] & 0x3F);
    return es_int((int64_t)cp);
}
