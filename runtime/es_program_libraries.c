#include "es_program_libraries.h"

#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#if defined(_WIN32)
#include <direct.h>
#else
#include <unistd.h>
#endif

typedef unsigned __int128 u128;
typedef __int128 i128;

static int cli_argc;
static char **cli_argv;

static uint64_t rng_state;
static uint64_t *rng_stack;
static size_t rng_depth, rng_capacity;
static void (*prev_try)(es_attempt *);
static void (*prev_tried)(es_attempt *);
static void (*prev_failed)(es_attempt *);
static bool rng_hooked;

static _Noreturn void lib_oom(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static void *lib_alloc(size_t size) {
    void *out = calloc(1, size ? size : 1);
    if (!out) lib_oom();
    return out;
}

static void *lib_realloc(void *old, size_t size) {
    void *out = realloc(old, size ? size : 1);
    if (!out) lib_oom();
    return out;
}

static const char *text_bytes(esv value, size_t *len) {
    es_text_object *obj = (es_text_object *)value.u.object;
    if (len) *len = obj->head.count;
    return obj->bytes;
}

static uint32_t rotr32(uint32_t x, unsigned n) { return (x >> n) | (x << (32u - n)); }

static void sha256_block(uint32_t h[8], const uint8_t block[64]) {
    static const uint32_t k[64] = {
        0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
        0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
        0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
        0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
        0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
        0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
        0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
        0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
    };
    uint32_t w[64];
    for (int i = 0; i < 16; i++) {
        w[i] = ((uint32_t)block[i * 4] << 24) | ((uint32_t)block[i * 4 + 1] << 16)
             | ((uint32_t)block[i * 4 + 2] << 8) | (uint32_t)block[i * 4 + 3];
    }
    for (int i = 16; i < 64; i++) {
        uint32_t s0 = rotr32(w[i - 15], 7) ^ rotr32(w[i - 15], 18) ^ (w[i - 15] >> 3);
        uint32_t s1 = rotr32(w[i - 2], 17) ^ rotr32(w[i - 2], 19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
    for (int i = 0; i < 64; i++) {
        uint32_t s1 = rotr32(e, 6) ^ rotr32(e, 11) ^ rotr32(e, 25);
        uint32_t ch = (e & f) ^ ((~e) & g);
        uint32_t t1 = hh + s1 + ch + k[i] + w[i];
        uint32_t s0 = rotr32(a, 2) ^ rotr32(a, 13) ^ rotr32(a, 22);
        uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
        uint32_t t2 = s0 + maj;
        hh = g; g = f; f = e; e = d + t1;
        d = c; c = b; b = a; a = t1 + t2;
    }
    h[0] += a; h[1] += b; h[2] += c; h[3] += d;
    h[4] += e; h[5] += f; h[6] += g; h[7] += hh;
}

static void sha256_bytes(const uint8_t *data, size_t len, uint8_t digest[32]) {
    uint32_t h[8] = {
        0x6a09e667u, 0xbb67ae85u, 0x3c6ef372u, 0xa54ff53au,
        0x510e527fu, 0x9b05688cu, 0x1f83d9abu, 0x5be0cd19u
    };
    size_t pos = 0;
    while (pos + 64 <= len) {
        sha256_block(h, data + pos);
        pos += 64;
    }
    uint8_t tail[128];
    memset(tail, 0, sizeof tail);
    size_t rem = len - pos;
    if (rem) memcpy(tail, data + pos, rem);
    tail[rem] = 0x80u;
    size_t total_blocks = (rem + 9 <= 64) ? 1 : 2;
    uint64_t bits = (uint64_t)len * 8u;
    size_t end = total_blocks * 64;
    for (int i = 0; i < 8; i++) tail[end - 8 + i] = (uint8_t)(bits >> (56 - i * 8));
    sha256_block(h, tail);
    if (total_blocks == 2) sha256_block(h, tail + 64);
    for (int i = 0; i < 8; i++) {
        digest[i * 4] = (uint8_t)(h[i] >> 24);
        digest[i * 4 + 1] = (uint8_t)(h[i] >> 16);
        digest[i * 4 + 2] = (uint8_t)(h[i] >> 8);
        digest[i * 4 + 3] = (uint8_t)h[i];
    }
}

void es_libraries_args(int argc, char **argv) {
    cli_argc = argc;
    cli_argv = argv;
}

static void rng_push(void) {
    if (rng_depth == rng_capacity) {
        rng_capacity = rng_capacity ? rng_capacity * 2 : 16;
        rng_stack = lib_realloc(rng_stack, rng_capacity * sizeof *rng_stack);
    }
    rng_stack[rng_depth++] = rng_state;
}

static void rng_pop(bool restore) {
    if (!rng_depth) return;
    uint64_t saved = rng_stack[--rng_depth];
    if (restore) rng_state = saved;
}

static void on_try(es_attempt *attempt) {
    if (prev_try) prev_try(attempt);
    if (!attempt->keeps) rng_push();
}

static void on_tried(es_attempt *attempt) {
    if (!attempt->keeps) rng_pop(false);
    if (prev_tried) prev_tried(attempt);
}

static void on_failed(es_attempt *attempt) {
    if (!attempt->keeps) rng_pop(true);
    if (prev_failed) prev_failed(attempt);
}

void es_libraries_init(void) {
    if (rng_hooked) return;
    rng_hooked = true;
    prev_try = es_hook_try;
    prev_tried = es_hook_tried;
    prev_failed = es_hook_failed;
    es_hook_try = on_try;
    es_hook_tried = on_tried;
    es_hook_failed = on_failed;
}

static uint64_t next_u64(void) {
    rng_state += UINT64_C(0x9E3779B97F4A7C15);
    uint64_t z = rng_state;
    z = (z ^ (z >> 30)) * UINT64_C(0xBF58476D1CE4E5B9);
    z = (z ^ (z >> 27)) * UINT64_C(0x94D049BB133111EB);
    return z ^ (z >> 31);
}

static uint64_t next_below(uint64_t span) {
    if (span <= 1) return 0;
    u128 two64 = (u128)1 << 64;
    uint64_t rem = (uint64_t)(two64 % span);
    uint64_t limit = (uint64_t)(two64 - rem);
    for (;;) {
        uint64_t z = next_u64();
        if (rem == 0 || z < limit) return z % span;
    }
}

static uint64_t whole_to_u64(esv value) {
    if (value.tag == ES_NUMBER) return (uint64_t)value.u.num;
    esv mod = es_remainder(value, es_written("18446744073709551616", "1"));
    esv text = es_show(mod, 'n');
    size_t len = 0;
    const char *s = text_bytes(text, &len);
    uint64_t out = 0;
    for (size_t i = 0; i < len; i++) {
        if (s[i] >= '0' && s[i] <= '9') out = out * 10u + (uint64_t)(s[i] - '0');
    }
    return out;
}

void es_rng_seed_num(esv seed) {
    if (!es_is_whole(seed)) {
        es_fail(es_words("A numeric random seed must be a whole number."), es_nothing(), ES_T_ROUNDING, true);
    }
    rng_state = whole_to_u64(seed);
}

void es_rng_seed_text(esv text) {
    size_t len = 0;
    const char *bytes = text_bytes(text, &len);
    uint8_t digest[32];
    sha256_bytes((const uint8_t *)bytes, len, digest);
    uint64_t out = 0;
    for (int i = 0; i < 8; i++) out = (out << 8) | digest[i];
    rng_state = out;
}

static esv plain_whole(esv value) {
    if (value.tag == ES_NUMBER) {
        char buf[32];
        int n = snprintf(buf, sizeof buf, "%" PRId64, value.u.num);
        return es_text(buf, (size_t)n);
    }
    return es_show(value, 'n');
}

esv es_rng_draw_int(esv lo, esv hi) {
    if (!es_is_whole(lo) || !es_is_whole(hi)) {
        es_fail(es_words("The ends of \"Draw a whole number from ... to ...\" must be whole numbers."),
                es_nothing(), ES_T_ROUNDING, true);
    }
    if (es_compare(lo, hi) > 0) {
        esv parts[] = {
            es_words("The first number ("), plain_whole(lo),
            es_words(") cannot be greater than the second ("), plain_whole(hi), es_words(").")
        };
        es_fail(es_join(parts, 5), es_nothing(), ES_T_ROUNDING, true);
    }
    if (lo.tag == ES_NUMBER && hi.tag == ES_NUMBER) {
        i128 diff = (i128)hi.u.num - (i128)lo.u.num;
        u128 span128 = (u128)diff + 1;
        if (span128 < ((u128)1 << 64)) {
            uint64_t off = next_below((uint64_t)span128);
            i128 res = (i128)lo.u.num + (i128)off;
            if (res >= INT64_MIN && res <= INT64_MAX) return es_int((int64_t)res);
        }
    }
    esv span_v = es_add(es_subtract(hi, lo), es_int(1));
    uint64_t off = next_below(whole_to_u64(span_v));
    char buf[32];
    snprintf(buf, sizeof buf, "%" PRIu64, off);
    return es_add(lo, es_written(buf, "1"));
}

esv es_rng_draw_chance(void) {
    uint64_t num = next_u64() >> 11;
    if (num == 0) return es_int(0);
    unsigned shift = 53;
    while (shift > 0 && (num & 1u) == 0) {
        num >>= 1;
        shift--;
    }
    uint64_t den = UINT64_C(1) << shift;
    if (den <= UINT32_MAX) return es_ratio((int64_t)num, (uint32_t)den);
    char nbuf[32], dbuf[32];
    snprintf(nbuf, sizeof nbuf, "%" PRIu64, num);
    snprintf(dbuf, sizeof dbuf, "%" PRIu64, den);
    return es_written(nbuf, dbuf);
}

esv es_rng_pick(esv list) {
    size_t n = es_size(list);
    if (!n) return es_nothing();
    return es_item(list, (size_t)next_below((uint64_t)n));
}

esv es_rng_shuffle(esv list) {
    size_t n = es_size(list);
    if (n <= 1) return list;
    esv *arr = lib_alloc(n * sizeof *arr);
    for (size_t i = 0; i < n; i++) arr[i] = es_item(list, i);
    for (size_t i = n - 1; i > 0; i--) {
        size_t j = (size_t)next_below((uint64_t)(i + 1));
        esv tmp = arr[i];
        arr[i] = arr[j];
        arr[j] = tmp;
    }
    esv out = es_list(arr, n);
    free(arr);
    return out;
}

esv es_sys_cli_args(void) {
    if (cli_argc <= 1) return es_list(NULL, 0);
    size_t n = (size_t)(cli_argc - 1);
    esv *items = lib_alloc(n * sizeof *items);
    for (size_t i = 0; i < n; i++) items[i] = es_words(cli_argv[i + 1]);
    esv out = es_list(items, n);
    free(items);
    return out;
}

esv es_sys_current_folder(void) {
    size_t cap = 256;
    char *buf = lib_alloc(cap);
    for (;;) {
#if defined(_WIN32)
        if (_getcwd(buf, (int)cap)) break;
#else
        if (getcwd(buf, cap)) break;
#endif
        cap *= 2;
        buf = lib_realloc(buf, cap);
    }
    esv out = es_words(buf);
    free(buf);
    return out;
}

static bool is_reserved_env(const char *key, size_t len) {
    static const char *const reserved[] = {
        "ENGLISHSCRIPT_REVISION_LEDGER_KEY",
        "ENGLISHSCRIPT_REVISION_LEDGER_MINIMUM_EPOCH"
    };
    for (size_t i = 0; i < sizeof reserved / sizeof *reserved; i++) {
        if (strlen(reserved[i]) == len && !memcmp(key, reserved[i], len)) return true;
    }
    return false;
}

esv es_sys_env(esv key) {
    size_t len = 0;
    const char *bytes = text_bytes(key, &len);
    if (memchr(bytes, '\0', len) || is_reserved_env(bytes, len)) return es_nothing();
    char *copy = lib_alloc(len + 1);
    memcpy(copy, bytes, len);
    copy[len] = '\0';
    const char *val = getenv(copy);
    free(copy);
    return val ? es_words(val) : es_nothing();
}

typedef struct {
    const char *root;
    size_t root_len;
    const char **parts;
    size_t *lens;
    size_t count;
} posix_path;

static posix_path parse_posix_path(const char *s, size_t len) {
    posix_path p = {"", 0, NULL, NULL, 0};
    size_t pos = 0;
    if (len >= 2 && s[0] == '/' && s[1] == '/' && (len == 2 || s[2] != '/')) {
        p.root = "//";
        p.root_len = 2;
        pos = 2;
    } else if (len >= 1 && s[0] == '/') {
        p.root = "/";
        p.root_len = 1;
        while (pos < len && s[pos] == '/') pos++;
    }
    size_t cap = 0;
    while (pos < len) {
        while (pos < len && s[pos] == '/') pos++;
        if (pos >= len) break;
        size_t start = pos;
        while (pos < len && s[pos] != '/') pos++;
        size_t clen = pos - start;
        if (clen == 1 && s[start] == '.') continue;
        if (p.count == cap) {
            cap = cap ? cap * 2 : 8;
            p.parts = lib_realloc(p.parts, cap * sizeof *p.parts);
            p.lens = lib_realloc(p.lens, cap * sizeof *p.lens);
        }
        p.parts[p.count] = s + start;
        p.lens[p.count] = clen;
        p.count++;
    }
    return p;
}

static void free_posix_path(posix_path *p) {
    free(p->parts);
    free(p->lens);
}

static esv format_posix_path(const posix_path *p, size_t count) {
    if (p->root_len == 0 && count == 0) return es_text(".", 1);
    size_t total = p->root_len;
    for (size_t i = 0; i < count; i++) total += p->lens[i] + (i > 0 ? 1 : 0);
    char *buf = lib_alloc(total + 1);
    size_t at = 0;
    if (p->root_len) {
        memcpy(buf, p->root, p->root_len);
        at += p->root_len;
    }
    for (size_t i = 0; i < count; i++) {
        if (i > 0) buf[at++] = '/';
        memcpy(buf + at, p->parts[i], p->lens[i]);
        at += p->lens[i];
    }
    esv out = es_text(buf, at);
    free(buf);
    return out;
}

esv es_sys_parent_folder(esv target) {
    size_t len = 0;
    const char *s = text_bytes(target, &len);
    posix_path p = parse_posix_path(s, len);
    esv out = format_posix_path(&p, p.count > 0 ? p.count - 1 : 0);
    free_posix_path(&p);
    return out;
}

esv es_sys_filename(esv target) {
    size_t len = 0;
    const char *s = text_bytes(target, &len);
    posix_path p = parse_posix_path(s, len);
    esv out = p.count ? es_text(p.parts[p.count - 1], p.lens[p.count - 1]) : es_text("", 0);
    free_posix_path(&p);
    return out;
}

static size_t suffix_start(const char *name, size_t len) {
    if (!len) return len;
    size_t i = len;
    while (i > 0 && name[i - 1] != '.') i--;
    if (i == 0) return len;
    size_t dot = i - 1;
    if (dot > 0 && dot < len - 1) return dot;
    return len;
}

esv es_sys_file_stem(esv target) {
    size_t len = 0;
    const char *s = text_bytes(target, &len);
    posix_path p = parse_posix_path(s, len);
    esv out = es_text("", 0);
    if (p.count) {
        const char *name = p.parts[p.count - 1];
        size_t nlen = p.lens[p.count - 1];
        out = es_text(name, suffix_start(name, nlen));
    }
    free_posix_path(&p);
    return out;
}

esv es_sys_file_extension(esv target) {
    size_t len = 0;
    const char *s = text_bytes(target, &len);
    posix_path p = parse_posix_path(s, len);
    esv out = es_text("", 0);
    if (p.count) {
        const char *name = p.parts[p.count - 1];
        size_t nlen = p.lens[p.count - 1];
        size_t cut = suffix_start(name, nlen);
        out = es_text(name + cut, nlen - cut);
    }
    free_posix_path(&p);
    return out;
}

esv es_sys_path_join(esv leaf, esv folder) {
    size_t flen = 0, llen = 0;
    const char *fs = text_bytes(folder, &flen);
    const char *ls = text_bytes(leaf, &llen);
    posix_path lp = parse_posix_path(ls, llen);
    if (lp.root_len > 0) {
        esv out = format_posix_path(&lp, lp.count);
        free_posix_path(&lp);
        return out;
    }
    posix_path fp = parse_posix_path(fs, flen);
    size_t total = fp.count + lp.count;
    if (total > fp.count) {
        fp.parts = lib_realloc(fp.parts, total * sizeof *fp.parts);
        fp.lens = lib_realloc(fp.lens, total * sizeof *fp.lens);
        for (size_t i = 0; i < lp.count; i++) {
            fp.parts[fp.count + i] = lp.parts[i];
            fp.lens[fp.count + i] = lp.lens[i];
        }
        fp.count = total;
    }
    esv out = format_posix_path(&fp, fp.count);
    free_posix_path(&fp);
    free_posix_path(&lp);
    return out;
}

esv es_sys_base64(esv content) {
    static const char alpha[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    size_t len = 0;
    const uint8_t *in = (const uint8_t *)text_bytes(content, &len);
    size_t out_len = ((len + 2) / 3) * 4;
    char *out = lib_alloc(out_len + 1);
    size_t i = 0, o = 0;
    while (i + 3 <= len) {
        uint32_t v = ((uint32_t)in[i] << 16) | ((uint32_t)in[i + 1] << 8) | in[i + 2];
        out[o++] = alpha[(v >> 18) & 63u];
        out[o++] = alpha[(v >> 12) & 63u];
        out[o++] = alpha[(v >> 6) & 63u];
        out[o++] = alpha[v & 63u];
        i += 3;
    }
    if (i < len) {
        uint32_t v = (uint32_t)in[i] << 16;
        if (i + 1 < len) v |= (uint32_t)in[i + 1] << 8;
        out[o++] = alpha[(v >> 18) & 63u];
        out[o++] = alpha[(v >> 12) & 63u];
        out[o++] = (i + 1 < len) ? alpha[(v >> 6) & 63u] : '=';
        out[o++] = '=';
    }
    esv res = es_text(out, o);
    free(out);
    return res;
}

static int b64_val(unsigned char c) {
    if (c >= 'A' && c <= 'Z') return c - 'A';
    if (c >= 'a' && c <= 'z') return c - 'a' + 26;
    if (c >= '0' && c <= '9') return c - '0' + 52;
    if (c == '+') return 62;
    if (c == '/') return 63;
    return -1;
}

static bool valid_utf8(const uint8_t *s, size_t len) {
    size_t i = 0;
    while (i < len) {
        uint8_t c = s[i];
        if (c < 0x80u) {
            i++;
        } else if ((c & 0xE0u) == 0xC0u) {
            if (i + 1 >= len || (s[i + 1] & 0xC0u) != 0x80u) return false;
            uint32_t cp = ((uint32_t)(c & 0x1Fu) << 6) | (s[i + 1] & 0x3Fu);
            if (cp < 0x80u) return false;
            i += 2;
        } else if ((c & 0xF0u) == 0xE0u) {
            if (i + 2 >= len || (s[i + 1] & 0xC0u) != 0x80u || (s[i + 2] & 0xC0u) != 0x80u) return false;
            uint32_t cp = ((uint32_t)(c & 0x0Fu) << 12) | ((uint32_t)(s[i + 1] & 0x3Fu) << 6) | (s[i + 2] & 0x3Fu);
            if (cp < 0x800u || (cp >= 0xD800u && cp <= 0xDFFFu)) return false;
            i += 3;
        } else if ((c & 0xF8u) == 0xF0u) {
            if (i + 3 >= len || (s[i + 1] & 0xC0u) != 0x80u || (s[i + 2] & 0xC0u) != 0x80u
                || (s[i + 3] & 0xC0u) != 0x80u) return false;
            uint32_t cp = ((uint32_t)(c & 0x07u) << 18) | ((uint32_t)(s[i + 1] & 0x3Fu) << 12)
                        | ((uint32_t)(s[i + 2] & 0x3Fu) << 6) | (s[i + 3] & 0x3Fu);
            if (cp < 0x10000u || cp > 0x10FFFFu) return false;
            i += 4;
        } else {
            return false;
        }
    }
    return true;
}

esv es_sys_decoded_base64(esv content) {
    size_t len = 0;
    const unsigned char *in = (const unsigned char *)text_bytes(content, &len);
    if (len % 4 != 0) return es_nothing();
    if (len == 0) return es_text("", 0);
    uint8_t *out = lib_alloc((len / 4) * 3 + 1);
    size_t o = 0;
    for (size_t i = 0; i < len; i += 4) {
        int a = b64_val(in[i]), b = b64_val(in[i + 1]);
        if (a < 0 || b < 0) { free(out); return es_nothing(); }
        bool last = (i + 4 == len);
        if (in[i + 2] == '=') {
            if (!last || in[i + 3] != '=') { free(out); return es_nothing(); }
            out[o++] = (uint8_t)((a << 2) | (b >> 4));
        } else {
            int c = b64_val(in[i + 2]);
            if (c < 0) { free(out); return es_nothing(); }
            if (in[i + 3] == '=') {
                if (!last) { free(out); return es_nothing(); }
                out[o++] = (uint8_t)((a << 2) | (b >> 4));
                out[o++] = (uint8_t)(((b & 15) << 4) | (c >> 2));
            } else {
                int d = b64_val(in[i + 3]);
                if (d < 0) { free(out); return es_nothing(); }
                out[o++] = (uint8_t)((a << 2) | (b >> 4));
                out[o++] = (uint8_t)(((b & 15) << 4) | (c >> 2));
                out[o++] = (uint8_t)(((c & 3) << 6) | d);
            }
        }
    }
    if (!valid_utf8(out, o)) {
        free(out);
        return es_nothing();
    }
    esv res = es_text((const char *)out, o);
    free(out);
    return res;
}

esv es_sys_sha256(esv content) {
    static const char hex[] = "0123456789abcdef";
    size_t len = 0;
    const uint8_t *in = (const uint8_t *)text_bytes(content, &len);
    uint8_t digest[32];
    sha256_bytes(in, len, digest);
    char out[64];
    for (int i = 0; i < 32; i++) {
        out[i * 2] = hex[digest[i] >> 4];
        out[i * 2 + 1] = hex[digest[i] & 15u];
    }
    return es_text(out, 64);
}

static void check_dynamics_duration(esv dur) {
    if (es_compare(dur, es_int(0)) < 0) {
        es_fail(es_words("A dynamics duration cannot be negative."), es_nothing(), ES_T_FAIL, false);
    }
    if (es_compare(dur, es_int(86400)) > 0) {
        es_fail(es_words("One dynamics calculation cannot exceed 24 hours."), es_nothing(), ES_T_FAIL, false);
    }
}

esv es_dyn_position(esv start, esv vel, esv acc, esv dur) {
    check_dynamics_duration(dur);
    esv vt = es_multiply(vel, dur);
    esv half_at2 = es_divide(es_multiply(es_multiply(acc, dur), dur), es_int(2), NULL);
    return es_add(es_add(start, vt), half_at2);
}

esv es_dyn_velocity(esv start, esv acc, esv dur) {
    check_dynamics_duration(dur);
    return es_add(start, es_multiply(acc, dur));
}

esv es_dyn_crossing(esv boundary, esv start, esv vel, esv acc, esv dur) {
    check_dynamics_duration(dur);
    esv offset = es_subtract(start, boundary);
    esv zero = es_int(0);
    esv pts[3];
    int count = 0;
    pts[count++] = zero;
    if (es_compare(acc, zero) != 0) {
        esv turn = es_divide(es_negative(vel), acc, NULL);
        if (es_compare(turn, zero) > 0 && es_compare(turn, dur) < 0) pts[count++] = turn;
    }
    pts[count++] = dur;
    int prev_sign = 0;
    for (int i = 0; i < count; i++) {
        esv t = pts[i];
        esv val = es_add(es_add(offset, es_multiply(vel, t)),
                         es_divide(es_multiply(es_multiply(acc, t), t), es_int(2), NULL));
        int cmp = es_compare(val, zero);
        if (cmp == 0) return es_bool(true);
        int sign = cmp < 0 ? -1 : 1;
        if (i > 0 && sign != prev_sign) return es_bool(true);
        prev_sign = sign;
    }
    return es_bool(false);
}
