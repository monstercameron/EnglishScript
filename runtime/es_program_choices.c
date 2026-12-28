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

esv es_choice_show(esv choice, unsigned char set) {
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
        parts[at++] = es_show_held(items[i + 1], es_held_shape(items[0], items[i], set));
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
