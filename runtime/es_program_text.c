#include "es_program_text.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static _Noreturn void out_of_memory(void) {
    fflush(stdout);
    fputs("\nThe program needs more memory than there is.\n", stderr);
    exit(1);
}

static void *checked_malloc(size_t size) {
    void *out = malloc(size ? size : 1);
    if (!out) out_of_memory();
    return out;
}

static void *checked_realloc(void *ptr, size_t size) {
    void *out = realloc(ptr, size ? size : 1);
    if (!out) out_of_memory();
    return out;
}

static const char *bytes_of(esv text) { return ((es_text_object *)text.u.object)->bytes; }
static esv *items_of(esv value) { return ((es_items *)value.u.object)->items; }

static size_t letter_size(const char *at, size_t left) {
    unsigned char first = (unsigned char)*at;
    size_t width = first < 0x80 ? 1 : first < 0xE0 ? 2 : first < 0xF0 ? 3 : 4;
    return width <= left ? width : left;
}

static uint32_t decode_utf8(const char *at, size_t width) {
    const unsigned char *s = (const unsigned char *)at;
    if (width == 1) return s[0];
    if (width == 2) return ((uint32_t)(s[0] & 0x1F) << 6) | (s[1] & 0x3F);
    if (width == 3) return ((uint32_t)(s[0] & 0x0F) << 12) | ((uint32_t)(s[1] & 0x3F) << 6) | (s[2] & 0x3F);
    return ((uint32_t)(s[0] & 0x07) << 18) | ((uint32_t)(s[1] & 0x3F) << 12) | ((uint32_t)(s[2] & 0x3F) << 6) | (s[3] & 0x3F);
}

static size_t encode_utf8(uint32_t cp, char out[4]) {
    if (cp < 0x80) {
        out[0] = (char)cp;
        return 1;
    }
    if (cp < 0x800) {
        out[0] = (char)(0xC0 | (cp >> 6));
        out[1] = (char)(0x80 | (cp & 0x3F));
        return 2;
    }
    if (cp < 0x10000) {
        out[0] = (char)(0xE0 | (cp >> 12));
        out[1] = (char)(0x80 | ((cp >> 6) & 0x3F));
        out[2] = (char)(0x80 | (cp & 0x3F));
        return 3;
    }
    out[0] = (char)(0xF0 | (cp >> 18));
    out[1] = (char)(0x80 | ((cp >> 12) & 0x3F));
    out[2] = (char)(0x80 | ((cp >> 6) & 0x3F));
    out[3] = (char)(0x80 | (cp & 0x3F));
    return 4;
}

static size_t space_at(const char *at, size_t left) {
    unsigned char first = (unsigned char)*at;
    if (first == ' ' || (first >= 9 && first <= 13) || (first >= 28 && first <= 31)) return 1;
    if (left >= 2 && first == 0xC2 && ((unsigned char)at[1] == 0x85 || (unsigned char)at[1] == 0xA0)) return 2;
    static const char *const wide_spaces[] = {
        "\xE1\x9A\x80", "\xE2\x80\x80", "\xE2\x80\x81", "\xE2\x80\x82", "\xE2\x80\x83", "\xE2\x80\x84", "\xE2\x80\x85",
        "\xE2\x80\x86", "\xE2\x80\x87", "\xE2\x80\x88", "\xE2\x80\x89", "\xE2\x80\x8A", "\xE2\x80\xA8", "\xE2\x80\xA9",
        "\xE2\x80\xAF", "\xE2\x81\x9F", "\xE3\x80\x80"};
    if (left >= 3)
        for (size_t i = 0; i < sizeof wide_spaces / sizeof *wide_spaces; i++)
            if (!memcmp(at, wide_spaces[i], 3)) return 3;
    return 0;
}

typedef struct { uint32_t start, end; uint8_t step; int32_t delta; } es_case_run;
typedef struct { uint32_t code; uint8_t len; uint32_t out[3]; } es_case_multi;
typedef struct { uint32_t lo, hi; } es_cp_range;

static const es_case_run es_lower_runs[] = {
    {0x41u, 0x5Au, 1, 32}, {0xC0u, 0xD6u, 1, 32}, {0xD8u, 0xDEu, 1, 32}, {0x100u, 0x12Eu, 2, 1},
    {0x132u, 0x136u, 2, 1}, {0x139u, 0x147u, 2, 1}, {0x14Au, 0x176u, 2, 1}, {0x178u, 0x178u, 1, -121},
    {0x179u, 0x17Du, 2, 1}, {0x181u, 0x181u, 1, 210}, {0x182u, 0x184u, 2, 1}, {0x186u, 0x186u, 1, 206},
    {0x187u, 0x187u, 1, 1}, {0x189u, 0x18Au, 1, 205}, {0x18Bu, 0x18Bu, 1, 1}, {0x18Eu, 0x18Eu, 1, 79},
    {0x18Fu, 0x18Fu, 1, 202}, {0x190u, 0x190u, 1, 203}, {0x191u, 0x191u, 1, 1}, {0x193u, 0x193u, 1, 205},
    {0x194u, 0x194u, 1, 207}, {0x196u, 0x196u, 1, 211}, {0x197u, 0x197u, 1, 209}, {0x198u, 0x198u, 1, 1},
    {0x19Cu, 0x19Cu, 1, 211}, {0x19Du, 0x19Du, 1, 213}, {0x19Fu, 0x19Fu, 1, 214}, {0x1A0u, 0x1A4u, 2, 1},
    {0x1A6u, 0x1A6u, 1, 218}, {0x1A7u, 0x1A7u, 1, 1}, {0x1A9u, 0x1A9u, 1, 218}, {0x1ACu, 0x1ACu, 1, 1},
    {0x1AEu, 0x1AEu, 1, 218}, {0x1AFu, 0x1AFu, 1, 1}, {0x1B1u, 0x1B2u, 1, 217}, {0x1B3u, 0x1B5u, 2, 1},
    {0x1B7u, 0x1B7u, 1, 219}, {0x1B8u, 0x1B8u, 1, 1}, {0x1BCu, 0x1BCu, 1, 1}, {0x1C4u, 0x1C4u, 1, 2},
    {0x1C5u, 0x1C5u, 1, 1}, {0x1C7u, 0x1C7u, 1, 2}, {0x1C8u, 0x1C8u, 1, 1}, {0x1CAu, 0x1CAu, 1, 2},
    {0x1CBu, 0x1DBu, 2, 1}, {0x1DEu, 0x1EEu, 2, 1}, {0x1F1u, 0x1F1u, 1, 2}, {0x1F2u, 0x1F4u, 2, 1},
    {0x1F6u, 0x1F6u, 1, -97}, {0x1F7u, 0x1F7u, 1, -56}, {0x1F8u, 0x21Eu, 2, 1}, {0x220u, 0x220u, 1, -130},
    {0x222u, 0x232u, 2, 1}, {0x23Au, 0x23Au, 1, 10795}, {0x23Bu, 0x23Bu, 1, 1}, {0x23Du, 0x23Du, 1, -163},
    {0x23Eu, 0x23Eu, 1, 10792}, {0x241u, 0x241u, 1, 1}, {0x243u, 0x243u, 1, -195}, {0x244u, 0x244u, 1, 69},
    {0x245u, 0x245u, 1, 71}, {0x246u, 0x24Eu, 2, 1}, {0x370u, 0x372u, 2, 1}, {0x376u, 0x376u, 1, 1},
    {0x37Fu, 0x37Fu, 1, 116}, {0x386u, 0x386u, 1, 38}, {0x388u, 0x38Au, 1, 37}, {0x38Cu, 0x38Cu, 1, 64},
    {0x38Eu, 0x38Fu, 1, 63}, {0x391u, 0x3A1u, 1, 32}, {0x3A3u, 0x3ABu, 1, 32}, {0x3CFu, 0x3CFu, 1, 8},
    {0x3D8u, 0x3EEu, 2, 1}, {0x3F4u, 0x3F4u, 1, -60}, {0x3F7u, 0x3F7u, 1, 1}, {0x3F9u, 0x3F9u, 1, -7},
    {0x3FAu, 0x3FAu, 1, 1}, {0x3FDu, 0x3FFu, 1, -130}, {0x400u, 0x40Fu, 1, 80}, {0x410u, 0x42Fu, 1, 32},
    {0x460u, 0x480u, 2, 1}, {0x48Au, 0x4BEu, 2, 1}, {0x4C0u, 0x4C0u, 1, 15}, {0x4C1u, 0x4CDu, 2, 1},
    {0x4D0u, 0x52Eu, 2, 1}, {0x531u, 0x556u, 1, 48}, {0x10A0u, 0x10C5u, 1, 7264}, {0x10C7u, 0x10C7u, 1, 7264},
    {0x10CDu, 0x10CDu, 1, 7264}, {0x13A0u, 0x13EFu, 1, 38864}, {0x13F0u, 0x13F5u, 1, 8}, {0x1C90u, 0x1CBAu, 1, -3008},
    {0x1CBDu, 0x1CBFu, 1, -3008}, {0x1E00u, 0x1E94u, 2, 1}, {0x1E9Eu, 0x1E9Eu, 1, -7615}, {0x1EA0u, 0x1EFEu, 2, 1},
    {0x1F08u, 0x1F0Fu, 1, -8}, {0x1F18u, 0x1F1Du, 1, -8}, {0x1F28u, 0x1F2Fu, 1, -8}, {0x1F38u, 0x1F3Fu, 1, -8},
    {0x1F48u, 0x1F4Du, 1, -8}, {0x1F59u, 0x1F5Fu, 2, -8}, {0x1F68u, 0x1F6Fu, 1, -8}, {0x1F88u, 0x1F8Fu, 1, -8},
    {0x1F98u, 0x1F9Fu, 1, -8}, {0x1FA8u, 0x1FAFu, 1, -8}, {0x1FB8u, 0x1FB9u, 1, -8}, {0x1FBAu, 0x1FBBu, 1, -74},
    {0x1FBCu, 0x1FBCu, 1, -9}, {0x1FC8u, 0x1FCBu, 1, -86}, {0x1FCCu, 0x1FCCu, 1, -9}, {0x1FD8u, 0x1FD9u, 1, -8},
    {0x1FDAu, 0x1FDBu, 1, -100}, {0x1FE8u, 0x1FE9u, 1, -8}, {0x1FEAu, 0x1FEBu, 1, -112}, {0x1FECu, 0x1FECu, 1, -7},
    {0x1FF8u, 0x1FF9u, 1, -128}, {0x1FFAu, 0x1FFBu, 1, -126}, {0x1FFCu, 0x1FFCu, 1, -9}, {0x2126u, 0x2126u, 1, -7517},
    {0x212Au, 0x212Au, 1, -8383}, {0x212Bu, 0x212Bu, 1, -8262}, {0x2132u, 0x2132u, 1, 28}, {0x2160u, 0x216Fu, 1, 16},
    {0x2183u, 0x2183u, 1, 1}, {0x24B6u, 0x24CFu, 1, 26}, {0x2C00u, 0x2C2Fu, 1, 48}, {0x2C60u, 0x2C60u, 1, 1},
    {0x2C62u, 0x2C62u, 1, -10743}, {0x2C63u, 0x2C63u, 1, -3814}, {0x2C64u, 0x2C64u, 1, -10727}, {0x2C67u, 0x2C6Bu, 2, 1},
    {0x2C6Du, 0x2C6Du, 1, -10780}, {0x2C6Eu, 0x2C6Eu, 1, -10749}, {0x2C6Fu, 0x2C6Fu, 1, -10783}, {0x2C70u, 0x2C70u, 1, -10782},
    {0x2C72u, 0x2C72u, 1, 1}, {0x2C75u, 0x2C75u, 1, 1}, {0x2C7Eu, 0x2C7Fu, 1, -10815}, {0x2C80u, 0x2CE2u, 2, 1},
    {0x2CEBu, 0x2CEDu, 2, 1}, {0x2CF2u, 0x2CF2u, 1, 1}, {0xA640u, 0xA66Cu, 2, 1}, {0xA680u, 0xA69Au, 2, 1},
    {0xA722u, 0xA72Eu, 2, 1}, {0xA732u, 0xA76Eu, 2, 1}, {0xA779u, 0xA77Bu, 2, 1}, {0xA77Du, 0xA77Du, 1, -35332},
    {0xA77Eu, 0xA786u, 2, 1}, {0xA78Bu, 0xA78Bu, 1, 1}, {0xA78Du, 0xA78Du, 1, -42280}, {0xA790u, 0xA792u, 2, 1},
    {0xA796u, 0xA7A8u, 2, 1}, {0xA7AAu, 0xA7AAu, 1, -42308}, {0xA7ABu, 0xA7ABu, 1, -42319}, {0xA7ACu, 0xA7ACu, 1, -42315},
    {0xA7ADu, 0xA7ADu, 1, -42305}, {0xA7AEu, 0xA7AEu, 1, -42308}, {0xA7B0u, 0xA7B0u, 1, -42258}, {0xA7B1u, 0xA7B1u, 1, -42282},
    {0xA7B2u, 0xA7B2u, 1, -42261}, {0xA7B3u, 0xA7B3u, 1, 928}, {0xA7B4u, 0xA7C2u, 2, 1}, {0xA7C4u, 0xA7C4u, 1, -48},
    {0xA7C5u, 0xA7C5u, 1, -42307}, {0xA7C6u, 0xA7C6u, 1, -35384}, {0xA7C7u, 0xA7C9u, 2, 1}, {0xA7D0u, 0xA7D0u, 1, 1},
    {0xA7D6u, 0xA7D8u, 2, 1}, {0xA7F5u, 0xA7F5u, 1, 1}, {0xFF21u, 0xFF3Au, 1, 32}, {0x10400u, 0x10427u, 1, 40},
    {0x104B0u, 0x104D3u, 1, 40}, {0x10570u, 0x1057Au, 1, 39}, {0x1057Cu, 0x1058Au, 1, 39}, {0x1058Cu, 0x10592u, 1, 39},
    {0x10594u, 0x10595u, 1, 39}, {0x10C80u, 0x10CB2u, 1, 64}, {0x118A0u, 0x118BFu, 1, 32}, {0x16E40u, 0x16E5Fu, 1, 32},
    {0x1E900u, 0x1E921u, 1, 34},
};

static const es_case_multi es_lower_multi[] = {
    {0x130u, 2, {0x69u, 0x307u, 0x0u}},
};

static const es_case_run es_upper_runs[] = {
    {0x61u, 0x7Au, 1, -32}, {0xB5u, 0xB5u, 1, 743}, {0xE0u, 0xF6u, 1, -32}, {0xF8u, 0xFEu, 1, -32},
    {0xFFu, 0xFFu, 1, 121}, {0x101u, 0x12Fu, 2, -1}, {0x131u, 0x131u, 1, -232}, {0x133u, 0x137u, 2, -1},
    {0x13Au, 0x148u, 2, -1}, {0x14Bu, 0x177u, 2, -1}, {0x17Au, 0x17Eu, 2, -1}, {0x17Fu, 0x17Fu, 1, -300},
    {0x180u, 0x180u, 1, 195}, {0x183u, 0x185u, 2, -1}, {0x188u, 0x188u, 1, -1}, {0x18Cu, 0x18Cu, 1, -1},
    {0x192u, 0x192u, 1, -1}, {0x195u, 0x195u, 1, 97}, {0x199u, 0x199u, 1, -1}, {0x19Au, 0x19Au, 1, 163},
    {0x19Eu, 0x19Eu, 1, 130}, {0x1A1u, 0x1A5u, 2, -1}, {0x1A8u, 0x1A8u, 1, -1}, {0x1ADu, 0x1ADu, 1, -1},
    {0x1B0u, 0x1B0u, 1, -1}, {0x1B4u, 0x1B6u, 2, -1}, {0x1B9u, 0x1B9u, 1, -1}, {0x1BDu, 0x1BDu, 1, -1},
    {0x1BFu, 0x1BFu, 1, 56}, {0x1C5u, 0x1C5u, 1, -1}, {0x1C6u, 0x1C6u, 1, -2}, {0x1C8u, 0x1C8u, 1, -1},
    {0x1C9u, 0x1C9u, 1, -2}, {0x1CBu, 0x1CBu, 1, -1}, {0x1CCu, 0x1CCu, 1, -2}, {0x1CEu, 0x1DCu, 2, -1},
    {0x1DDu, 0x1DDu, 1, -79}, {0x1DFu, 0x1EFu, 2, -1}, {0x1F2u, 0x1F2u, 1, -1}, {0x1F3u, 0x1F3u, 1, -2},
    {0x1F5u, 0x1F5u, 1, -1}, {0x1F9u, 0x21Fu, 2, -1}, {0x223u, 0x233u, 2, -1}, {0x23Cu, 0x23Cu, 1, -1},
    {0x23Fu, 0x240u, 1, 10815}, {0x242u, 0x242u, 1, -1}, {0x247u, 0x24Fu, 2, -1}, {0x250u, 0x250u, 1, 10783},
    {0x251u, 0x251u, 1, 10780}, {0x252u, 0x252u, 1, 10782}, {0x253u, 0x253u, 1, -210}, {0x254u, 0x254u, 1, -206},
    {0x256u, 0x257u, 1, -205}, {0x259u, 0x259u, 1, -202}, {0x25Bu, 0x25Bu, 1, -203}, {0x25Cu, 0x25Cu, 1, 42319},
    {0x260u, 0x260u, 1, -205}, {0x261u, 0x261u, 1, 42315}, {0x263u, 0x263u, 1, -207}, {0x265u, 0x265u, 1, 42280},
    {0x266u, 0x266u, 1, 42308}, {0x268u, 0x268u, 1, -209}, {0x269u, 0x269u, 1, -211}, {0x26Au, 0x26Au, 1, 42308},
    {0x26Bu, 0x26Bu, 1, 10743}, {0x26Cu, 0x26Cu, 1, 42305}, {0x26Fu, 0x26Fu, 1, -211}, {0x271u, 0x271u, 1, 10749},
    {0x272u, 0x272u, 1, -213}, {0x275u, 0x275u, 1, -214}, {0x27Du, 0x27Du, 1, 10727}, {0x280u, 0x280u, 1, -218},
    {0x282u, 0x282u, 1, 42307}, {0x283u, 0x283u, 1, -218}, {0x287u, 0x287u, 1, 42282}, {0x288u, 0x288u, 1, -218},
    {0x289u, 0x289u, 1, -69}, {0x28Au, 0x28Bu, 1, -217}, {0x28Cu, 0x28Cu, 1, -71}, {0x292u, 0x292u, 1, -219},
    {0x29Du, 0x29Du, 1, 42261}, {0x29Eu, 0x29Eu, 1, 42258}, {0x345u, 0x345u, 1, 84}, {0x371u, 0x373u, 2, -1},
    {0x377u, 0x377u, 1, -1}, {0x37Bu, 0x37Du, 1, 130}, {0x3ACu, 0x3ACu, 1, -38}, {0x3ADu, 0x3AFu, 1, -37},
    {0x3B1u, 0x3C1u, 1, -32}, {0x3C2u, 0x3C2u, 1, -31}, {0x3C3u, 0x3CBu, 1, -32}, {0x3CCu, 0x3CCu, 1, -64},
    {0x3CDu, 0x3CEu, 1, -63}, {0x3D0u, 0x3D0u, 1, -62}, {0x3D1u, 0x3D1u, 1, -57}, {0x3D5u, 0x3D5u, 1, -47},
    {0x3D6u, 0x3D6u, 1, -54}, {0x3D7u, 0x3D7u, 1, -8}, {0x3D9u, 0x3EFu, 2, -1}, {0x3F0u, 0x3F0u, 1, -86},
    {0x3F1u, 0x3F1u, 1, -80}, {0x3F2u, 0x3F2u, 1, 7}, {0x3F3u, 0x3F3u, 1, -116}, {0x3F5u, 0x3F5u, 1, -96},
    {0x3F8u, 0x3F8u, 1, -1}, {0x3FBu, 0x3FBu, 1, -1}, {0x430u, 0x44Fu, 1, -32}, {0x450u, 0x45Fu, 1, -80},
    {0x461u, 0x481u, 2, -1}, {0x48Bu, 0x4BFu, 2, -1}, {0x4C2u, 0x4CEu, 2, -1}, {0x4CFu, 0x4CFu, 1, -15},
    {0x4D1u, 0x52Fu, 2, -1}, {0x561u, 0x586u, 1, -48}, {0x10D0u, 0x10FAu, 1, 3008}, {0x10FDu, 0x10FFu, 1, 3008},
    {0x13F8u, 0x13FDu, 1, -8}, {0x1C80u, 0x1C80u, 1, -6254}, {0x1C81u, 0x1C81u, 1, -6253}, {0x1C82u, 0x1C82u, 1, -6244},
    {0x1C83u, 0x1C84u, 1, -6242}, {0x1C85u, 0x1C85u, 1, -6243}, {0x1C86u, 0x1C86u, 1, -6236}, {0x1C87u, 0x1C87u, 1, -6181},
    {0x1C88u, 0x1C88u, 1, 35266}, {0x1D79u, 0x1D79u, 1, 35332}, {0x1D7Du, 0x1D7Du, 1, 3814}, {0x1D8Eu, 0x1D8Eu, 1, 35384},
    {0x1E01u, 0x1E95u, 2, -1}, {0x1E9Bu, 0x1E9Bu, 1, -59}, {0x1EA1u, 0x1EFFu, 2, -1}, {0x1F00u, 0x1F07u, 1, 8},
    {0x1F10u, 0x1F15u, 1, 8}, {0x1F20u, 0x1F27u, 1, 8}, {0x1F30u, 0x1F37u, 1, 8}, {0x1F40u, 0x1F45u, 1, 8},
    {0x1F51u, 0x1F57u, 2, 8}, {0x1F60u, 0x1F67u, 1, 8}, {0x1F70u, 0x1F71u, 1, 74}, {0x1F72u, 0x1F75u, 1, 86},
    {0x1F76u, 0x1F77u, 1, 100}, {0x1F78u, 0x1F79u, 1, 128}, {0x1F7Au, 0x1F7Bu, 1, 112}, {0x1F7Cu, 0x1F7Du, 1, 126},
    {0x1FB0u, 0x1FB1u, 1, 8}, {0x1FBEu, 0x1FBEu, 1, -7205}, {0x1FD0u, 0x1FD1u, 1, 8}, {0x1FE0u, 0x1FE1u, 1, 8},
    {0x1FE5u, 0x1FE5u, 1, 7}, {0x214Eu, 0x214Eu, 1, -28}, {0x2170u, 0x217Fu, 1, -16}, {0x2184u, 0x2184u, 1, -1},
    {0x24D0u, 0x24E9u, 1, -26}, {0x2C30u, 0x2C5Fu, 1, -48}, {0x2C61u, 0x2C61u, 1, -1}, {0x2C65u, 0x2C65u, 1, -10795},
    {0x2C66u, 0x2C66u, 1, -10792}, {0x2C68u, 0x2C6Cu, 2, -1}, {0x2C73u, 0x2C73u, 1, -1}, {0x2C76u, 0x2C76u, 1, -1},
    {0x2C81u, 0x2CE3u, 2, -1}, {0x2CECu, 0x2CEEu, 2, -1}, {0x2CF3u, 0x2CF3u, 1, -1}, {0x2D00u, 0x2D25u, 1, -7264},
    {0x2D27u, 0x2D27u, 1, -7264}, {0x2D2Du, 0x2D2Du, 1, -7264}, {0xA641u, 0xA66Du, 2, -1}, {0xA681u, 0xA69Bu, 2, -1},
    {0xA723u, 0xA72Fu, 2, -1}, {0xA733u, 0xA76Fu, 2, -1}, {0xA77Au, 0xA77Cu, 2, -1}, {0xA77Fu, 0xA787u, 2, -1},
    {0xA78Cu, 0xA78Cu, 1, -1}, {0xA791u, 0xA793u, 2, -1}, {0xA794u, 0xA794u, 1, 48}, {0xA797u, 0xA7A9u, 2, -1},
    {0xA7B5u, 0xA7C3u, 2, -1}, {0xA7C8u, 0xA7CAu, 2, -1}, {0xA7D1u, 0xA7D1u, 1, -1}, {0xA7D7u, 0xA7D9u, 2, -1},
    {0xA7F6u, 0xA7F6u, 1, -1}, {0xAB53u, 0xAB53u, 1, -928}, {0xAB70u, 0xABBFu, 1, -38864}, {0xFF41u, 0xFF5Au, 1, -32},
    {0x10428u, 0x1044Fu, 1, -40}, {0x104D8u, 0x104FBu, 1, -40}, {0x10597u, 0x105A1u, 1, -39}, {0x105A3u, 0x105B1u, 1, -39},
    {0x105B3u, 0x105B9u, 1, -39}, {0x105BBu, 0x105BCu, 1, -39}, {0x10CC0u, 0x10CF2u, 1, -64}, {0x118C0u, 0x118DFu, 1, -32},
    {0x16E60u, 0x16E7Fu, 1, -32}, {0x1E922u, 0x1E943u, 1, -34},
};

static const es_case_multi es_upper_multi[] = {
    {0xDFu, 2, {0x53u, 0x53u, 0x0u}},
    {0x149u, 2, {0x2BCu, 0x4Eu, 0x0u}},
    {0x1F0u, 2, {0x4Au, 0x30Cu, 0x0u}},
    {0x390u, 3, {0x399u, 0x308u, 0x301u}},
    {0x3B0u, 3, {0x3A5u, 0x308u, 0x301u}},
    {0x587u, 2, {0x535u, 0x552u, 0x0u}},
    {0x1E96u, 2, {0x48u, 0x331u, 0x0u}},
    {0x1E97u, 2, {0x54u, 0x308u, 0x0u}},
    {0x1E98u, 2, {0x57u, 0x30Au, 0x0u}},
    {0x1E99u, 2, {0x59u, 0x30Au, 0x0u}},
    {0x1E9Au, 2, {0x41u, 0x2BEu, 0x0u}},
    {0x1F50u, 2, {0x3A5u, 0x313u, 0x0u}},
    {0x1F52u, 3, {0x3A5u, 0x313u, 0x300u}},
    {0x1F54u, 3, {0x3A5u, 0x313u, 0x301u}},
    {0x1F56u, 3, {0x3A5u, 0x313u, 0x342u}},
    {0x1F80u, 2, {0x1F08u, 0x399u, 0x0u}},
    {0x1F81u, 2, {0x1F09u, 0x399u, 0x0u}},
    {0x1F82u, 2, {0x1F0Au, 0x399u, 0x0u}},
    {0x1F83u, 2, {0x1F0Bu, 0x399u, 0x0u}},
    {0x1F84u, 2, {0x1F0Cu, 0x399u, 0x0u}},
    {0x1F85u, 2, {0x1F0Du, 0x399u, 0x0u}},
    {0x1F86u, 2, {0x1F0Eu, 0x399u, 0x0u}},
    {0x1F87u, 2, {0x1F0Fu, 0x399u, 0x0u}},
    {0x1F88u, 2, {0x1F08u, 0x399u, 0x0u}},
    {0x1F89u, 2, {0x1F09u, 0x399u, 0x0u}},
    {0x1F8Au, 2, {0x1F0Au, 0x399u, 0x0u}},
    {0x1F8Bu, 2, {0x1F0Bu, 0x399u, 0x0u}},
    {0x1F8Cu, 2, {0x1F0Cu, 0x399u, 0x0u}},
    {0x1F8Du, 2, {0x1F0Du, 0x399u, 0x0u}},
    {0x1F8Eu, 2, {0x1F0Eu, 0x399u, 0x0u}},
    {0x1F8Fu, 2, {0x1F0Fu, 0x399u, 0x0u}},
    {0x1F90u, 2, {0x1F28u, 0x399u, 0x0u}},
    {0x1F91u, 2, {0x1F29u, 0x399u, 0x0u}},
    {0x1F92u, 2, {0x1F2Au, 0x399u, 0x0u}},
    {0x1F93u, 2, {0x1F2Bu, 0x399u, 0x0u}},
    {0x1F94u, 2, {0x1F2Cu, 0x399u, 0x0u}},
    {0x1F95u, 2, {0x1F2Du, 0x399u, 0x0u}},
    {0x1F96u, 2, {0x1F2Eu, 0x399u, 0x0u}},
    {0x1F97u, 2, {0x1F2Fu, 0x399u, 0x0u}},
    {0x1F98u, 2, {0x1F28u, 0x399u, 0x0u}},
    {0x1F99u, 2, {0x1F29u, 0x399u, 0x0u}},
    {0x1F9Au, 2, {0x1F2Au, 0x399u, 0x0u}},
    {0x1F9Bu, 2, {0x1F2Bu, 0x399u, 0x0u}},
    {0x1F9Cu, 2, {0x1F2Cu, 0x399u, 0x0u}},
    {0x1F9Du, 2, {0x1F2Du, 0x399u, 0x0u}},
    {0x1F9Eu, 2, {0x1F2Eu, 0x399u, 0x0u}},
    {0x1F9Fu, 2, {0x1F2Fu, 0x399u, 0x0u}},
    {0x1FA0u, 2, {0x1F68u, 0x399u, 0x0u}},
    {0x1FA1u, 2, {0x1F69u, 0x399u, 0x0u}},
    {0x1FA2u, 2, {0x1F6Au, 0x399u, 0x0u}},
    {0x1FA3u, 2, {0x1F6Bu, 0x399u, 0x0u}},
    {0x1FA4u, 2, {0x1F6Cu, 0x399u, 0x0u}},
    {0x1FA5u, 2, {0x1F6Du, 0x399u, 0x0u}},
    {0x1FA6u, 2, {0x1F6Eu, 0x399u, 0x0u}},
    {0x1FA7u, 2, {0x1F6Fu, 0x399u, 0x0u}},
    {0x1FA8u, 2, {0x1F68u, 0x399u, 0x0u}},
    {0x1FA9u, 2, {0x1F69u, 0x399u, 0x0u}},
    {0x1FAAu, 2, {0x1F6Au, 0x399u, 0x0u}},
    {0x1FABu, 2, {0x1F6Bu, 0x399u, 0x0u}},
    {0x1FACu, 2, {0x1F6Cu, 0x399u, 0x0u}},
    {0x1FADu, 2, {0x1F6Du, 0x399u, 0x0u}},
    {0x1FAEu, 2, {0x1F6Eu, 0x399u, 0x0u}},
    {0x1FAFu, 2, {0x1F6Fu, 0x399u, 0x0u}},
    {0x1FB2u, 2, {0x1FBAu, 0x399u, 0x0u}},
    {0x1FB3u, 2, {0x391u, 0x399u, 0x0u}},
    {0x1FB4u, 2, {0x386u, 0x399u, 0x0u}},
    {0x1FB6u, 2, {0x391u, 0x342u, 0x0u}},
    {0x1FB7u, 3, {0x391u, 0x342u, 0x399u}},
    {0x1FBCu, 2, {0x391u, 0x399u, 0x0u}},
    {0x1FC2u, 2, {0x1FCAu, 0x399u, 0x0u}},
    {0x1FC3u, 2, {0x397u, 0x399u, 0x0u}},
    {0x1FC4u, 2, {0x389u, 0x399u, 0x0u}},
    {0x1FC6u, 2, {0x397u, 0x342u, 0x0u}},
    {0x1FC7u, 3, {0x397u, 0x342u, 0x399u}},
    {0x1FCCu, 2, {0x397u, 0x399u, 0x0u}},
    {0x1FD2u, 3, {0x399u, 0x308u, 0x300u}},
    {0x1FD3u, 3, {0x399u, 0x308u, 0x301u}},
    {0x1FD6u, 2, {0x399u, 0x342u, 0x0u}},
    {0x1FD7u, 3, {0x399u, 0x308u, 0x342u}},
    {0x1FE2u, 3, {0x3A5u, 0x308u, 0x300u}},
    {0x1FE3u, 3, {0x3A5u, 0x308u, 0x301u}},
    {0x1FE4u, 2, {0x3A1u, 0x313u, 0x0u}},
    {0x1FE6u, 2, {0x3A5u, 0x342u, 0x0u}},
    {0x1FE7u, 3, {0x3A5u, 0x308u, 0x342u}},
    {0x1FF2u, 2, {0x1FFAu, 0x399u, 0x0u}},
    {0x1FF3u, 2, {0x3A9u, 0x399u, 0x0u}},
    {0x1FF4u, 2, {0x38Fu, 0x399u, 0x0u}},
    {0x1FF6u, 2, {0x3A9u, 0x342u, 0x0u}},
    {0x1FF7u, 3, {0x3A9u, 0x342u, 0x399u}},
    {0x1FFCu, 2, {0x3A9u, 0x399u, 0x0u}},
    {0xFB00u, 2, {0x46u, 0x46u, 0x0u}},
    {0xFB01u, 2, {0x46u, 0x49u, 0x0u}},
    {0xFB02u, 2, {0x46u, 0x4Cu, 0x0u}},
    {0xFB03u, 3, {0x46u, 0x46u, 0x49u}},
    {0xFB04u, 3, {0x46u, 0x46u, 0x4Cu}},
    {0xFB05u, 2, {0x53u, 0x54u, 0x0u}},
    {0xFB06u, 2, {0x53u, 0x54u, 0x0u}},
    {0xFB13u, 2, {0x544u, 0x546u, 0x0u}},
    {0xFB14u, 2, {0x544u, 0x535u, 0x0u}},
    {0xFB15u, 2, {0x544u, 0x53Bu, 0x0u}},
    {0xFB16u, 2, {0x54Eu, 0x546u, 0x0u}},
    {0xFB17u, 2, {0x544u, 0x53Du, 0x0u}},
};

static const es_case_run es_casefold_runs[] = {
    {0x41u, 0x5Au, 1, 32}, {0xB5u, 0xB5u, 1, 775}, {0xC0u, 0xD6u, 1, 32}, {0xD8u, 0xDEu, 1, 32},
    {0x100u, 0x12Eu, 2, 1}, {0x132u, 0x136u, 2, 1}, {0x139u, 0x147u, 2, 1}, {0x14Au, 0x176u, 2, 1},
    {0x178u, 0x178u, 1, -121}, {0x179u, 0x17Du, 2, 1}, {0x17Fu, 0x17Fu, 1, -268}, {0x181u, 0x181u, 1, 210},
    {0x182u, 0x184u, 2, 1}, {0x186u, 0x186u, 1, 206}, {0x187u, 0x187u, 1, 1}, {0x189u, 0x18Au, 1, 205},
    {0x18Bu, 0x18Bu, 1, 1}, {0x18Eu, 0x18Eu, 1, 79}, {0x18Fu, 0x18Fu, 1, 202}, {0x190u, 0x190u, 1, 203},
    {0x191u, 0x191u, 1, 1}, {0x193u, 0x193u, 1, 205}, {0x194u, 0x194u, 1, 207}, {0x196u, 0x196u, 1, 211},
    {0x197u, 0x197u, 1, 209}, {0x198u, 0x198u, 1, 1}, {0x19Cu, 0x19Cu, 1, 211}, {0x19Du, 0x19Du, 1, 213},
    {0x19Fu, 0x19Fu, 1, 214}, {0x1A0u, 0x1A4u, 2, 1}, {0x1A6u, 0x1A6u, 1, 218}, {0x1A7u, 0x1A7u, 1, 1},
    {0x1A9u, 0x1A9u, 1, 218}, {0x1ACu, 0x1ACu, 1, 1}, {0x1AEu, 0x1AEu, 1, 218}, {0x1AFu, 0x1AFu, 1, 1},
    {0x1B1u, 0x1B2u, 1, 217}, {0x1B3u, 0x1B5u, 2, 1}, {0x1B7u, 0x1B7u, 1, 219}, {0x1B8u, 0x1B8u, 1, 1},
    {0x1BCu, 0x1BCu, 1, 1}, {0x1C4u, 0x1C4u, 1, 2}, {0x1C5u, 0x1C5u, 1, 1}, {0x1C7u, 0x1C7u, 1, 2},
    {0x1C8u, 0x1C8u, 1, 1}, {0x1CAu, 0x1CAu, 1, 2}, {0x1CBu, 0x1DBu, 2, 1}, {0x1DEu, 0x1EEu, 2, 1},
    {0x1F1u, 0x1F1u, 1, 2}, {0x1F2u, 0x1F4u, 2, 1}, {0x1F6u, 0x1F6u, 1, -97}, {0x1F7u, 0x1F7u, 1, -56},
    {0x1F8u, 0x21Eu, 2, 1}, {0x220u, 0x220u, 1, -130}, {0x222u, 0x232u, 2, 1}, {0x23Au, 0x23Au, 1, 10795},
    {0x23Bu, 0x23Bu, 1, 1}, {0x23Du, 0x23Du, 1, -163}, {0x23Eu, 0x23Eu, 1, 10792}, {0x241u, 0x241u, 1, 1},
    {0x243u, 0x243u, 1, -195}, {0x244u, 0x244u, 1, 69}, {0x245u, 0x245u, 1, 71}, {0x246u, 0x24Eu, 2, 1},
    {0x345u, 0x345u, 1, 116}, {0x370u, 0x372u, 2, 1}, {0x376u, 0x376u, 1, 1}, {0x37Fu, 0x37Fu, 1, 116},
    {0x386u, 0x386u, 1, 38}, {0x388u, 0x38Au, 1, 37}, {0x38Cu, 0x38Cu, 1, 64}, {0x38Eu, 0x38Fu, 1, 63},
    {0x391u, 0x3A1u, 1, 32}, {0x3A3u, 0x3ABu, 1, 32}, {0x3C2u, 0x3C2u, 1, 1}, {0x3CFu, 0x3CFu, 1, 8},
    {0x3D0u, 0x3D0u, 1, -30}, {0x3D1u, 0x3D1u, 1, -25}, {0x3D5u, 0x3D5u, 1, -15}, {0x3D6u, 0x3D6u, 1, -22},
    {0x3D8u, 0x3EEu, 2, 1}, {0x3F0u, 0x3F0u, 1, -54}, {0x3F1u, 0x3F1u, 1, -48}, {0x3F4u, 0x3F4u, 1, -60},
    {0x3F5u, 0x3F5u, 1, -64}, {0x3F7u, 0x3F7u, 1, 1}, {0x3F9u, 0x3F9u, 1, -7}, {0x3FAu, 0x3FAu, 1, 1},
    {0x3FDu, 0x3FFu, 1, -130}, {0x400u, 0x40Fu, 1, 80}, {0x410u, 0x42Fu, 1, 32}, {0x460u, 0x480u, 2, 1},
    {0x48Au, 0x4BEu, 2, 1}, {0x4C0u, 0x4C0u, 1, 15}, {0x4C1u, 0x4CDu, 2, 1}, {0x4D0u, 0x52Eu, 2, 1},
    {0x531u, 0x556u, 1, 48}, {0x10A0u, 0x10C5u, 1, 7264}, {0x10C7u, 0x10C7u, 1, 7264}, {0x10CDu, 0x10CDu, 1, 7264},
    {0x13F8u, 0x13FDu, 1, -8}, {0x1C80u, 0x1C80u, 1, -6222}, {0x1C81u, 0x1C81u, 1, -6221}, {0x1C82u, 0x1C82u, 1, -6212},
    {0x1C83u, 0x1C84u, 1, -6210}, {0x1C85u, 0x1C85u, 1, -6211}, {0x1C86u, 0x1C86u, 1, -6204}, {0x1C87u, 0x1C87u, 1, -6180},
    {0x1C88u, 0x1C88u, 1, 35267}, {0x1C90u, 0x1CBAu, 1, -3008}, {0x1CBDu, 0x1CBFu, 1, -3008}, {0x1E00u, 0x1E94u, 2, 1},
    {0x1E9Bu, 0x1E9Bu, 1, -58}, {0x1EA0u, 0x1EFEu, 2, 1}, {0x1F08u, 0x1F0Fu, 1, -8}, {0x1F18u, 0x1F1Du, 1, -8},
    {0x1F28u, 0x1F2Fu, 1, -8}, {0x1F38u, 0x1F3Fu, 1, -8}, {0x1F48u, 0x1F4Du, 1, -8}, {0x1F59u, 0x1F5Fu, 2, -8},
    {0x1F68u, 0x1F6Fu, 1, -8}, {0x1FB8u, 0x1FB9u, 1, -8}, {0x1FBAu, 0x1FBBu, 1, -74}, {0x1FBEu, 0x1FBEu, 1, -7173},
    {0x1FC8u, 0x1FCBu, 1, -86}, {0x1FD8u, 0x1FD9u, 1, -8}, {0x1FDAu, 0x1FDBu, 1, -100}, {0x1FE8u, 0x1FE9u, 1, -8},
    {0x1FEAu, 0x1FEBu, 1, -112}, {0x1FECu, 0x1FECu, 1, -7}, {0x1FF8u, 0x1FF9u, 1, -128}, {0x1FFAu, 0x1FFBu, 1, -126},
    {0x2126u, 0x2126u, 1, -7517}, {0x212Au, 0x212Au, 1, -8383}, {0x212Bu, 0x212Bu, 1, -8262}, {0x2132u, 0x2132u, 1, 28},
    {0x2160u, 0x216Fu, 1, 16}, {0x2183u, 0x2183u, 1, 1}, {0x24B6u, 0x24CFu, 1, 26}, {0x2C00u, 0x2C2Fu, 1, 48},
    {0x2C60u, 0x2C60u, 1, 1}, {0x2C62u, 0x2C62u, 1, -10743}, {0x2C63u, 0x2C63u, 1, -3814}, {0x2C64u, 0x2C64u, 1, -10727},
    {0x2C67u, 0x2C6Bu, 2, 1}, {0x2C6Du, 0x2C6Du, 1, -10780}, {0x2C6Eu, 0x2C6Eu, 1, -10749}, {0x2C6Fu, 0x2C6Fu, 1, -10783},
    {0x2C70u, 0x2C70u, 1, -10782}, {0x2C72u, 0x2C72u, 1, 1}, {0x2C75u, 0x2C75u, 1, 1}, {0x2C7Eu, 0x2C7Fu, 1, -10815},
    {0x2C80u, 0x2CE2u, 2, 1}, {0x2CEBu, 0x2CEDu, 2, 1}, {0x2CF2u, 0x2CF2u, 1, 1}, {0xA640u, 0xA66Cu, 2, 1},
    {0xA680u, 0xA69Au, 2, 1}, {0xA722u, 0xA72Eu, 2, 1}, {0xA732u, 0xA76Eu, 2, 1}, {0xA779u, 0xA77Bu, 2, 1},
    {0xA77Du, 0xA77Du, 1, -35332}, {0xA77Eu, 0xA786u, 2, 1}, {0xA78Bu, 0xA78Bu, 1, 1}, {0xA78Du, 0xA78Du, 1, -42280},
    {0xA790u, 0xA792u, 2, 1}, {0xA796u, 0xA7A8u, 2, 1}, {0xA7AAu, 0xA7AAu, 1, -42308}, {0xA7ABu, 0xA7ABu, 1, -42319},
    {0xA7ACu, 0xA7ACu, 1, -42315}, {0xA7ADu, 0xA7ADu, 1, -42305}, {0xA7AEu, 0xA7AEu, 1, -42308}, {0xA7B0u, 0xA7B0u, 1, -42258},
    {0xA7B1u, 0xA7B1u, 1, -42282}, {0xA7B2u, 0xA7B2u, 1, -42261}, {0xA7B3u, 0xA7B3u, 1, 928}, {0xA7B4u, 0xA7C2u, 2, 1},
    {0xA7C4u, 0xA7C4u, 1, -48}, {0xA7C5u, 0xA7C5u, 1, -42307}, {0xA7C6u, 0xA7C6u, 1, -35384}, {0xA7C7u, 0xA7C9u, 2, 1},
    {0xA7D0u, 0xA7D0u, 1, 1}, {0xA7D6u, 0xA7D8u, 2, 1}, {0xA7F5u, 0xA7F5u, 1, 1}, {0xAB70u, 0xABBFu, 1, -38864},
    {0xFF21u, 0xFF3Au, 1, 32}, {0x10400u, 0x10427u, 1, 40}, {0x104B0u, 0x104D3u, 1, 40}, {0x10570u, 0x1057Au, 1, 39},
    {0x1057Cu, 0x1058Au, 1, 39}, {0x1058Cu, 0x10592u, 1, 39}, {0x10594u, 0x10595u, 1, 39}, {0x10C80u, 0x10CB2u, 1, 64},
    {0x118A0u, 0x118BFu, 1, 32}, {0x16E40u, 0x16E5Fu, 1, 32}, {0x1E900u, 0x1E921u, 1, 34},
};

static const es_case_multi es_casefold_multi[] = {
    {0xDFu, 2, {0x73u, 0x73u, 0x0u}},
    {0x130u, 2, {0x69u, 0x307u, 0x0u}},
    {0x149u, 2, {0x2BCu, 0x6Eu, 0x0u}},
    {0x1F0u, 2, {0x6Au, 0x30Cu, 0x0u}},
    {0x390u, 3, {0x3B9u, 0x308u, 0x301u}},
    {0x3B0u, 3, {0x3C5u, 0x308u, 0x301u}},
    {0x587u, 2, {0x565u, 0x582u, 0x0u}},
    {0x1E96u, 2, {0x68u, 0x331u, 0x0u}},
    {0x1E97u, 2, {0x74u, 0x308u, 0x0u}},
    {0x1E98u, 2, {0x77u, 0x30Au, 0x0u}},
    {0x1E99u, 2, {0x79u, 0x30Au, 0x0u}},
    {0x1E9Au, 2, {0x61u, 0x2BEu, 0x0u}},
    {0x1E9Eu, 2, {0x73u, 0x73u, 0x0u}},
    {0x1F50u, 2, {0x3C5u, 0x313u, 0x0u}},
    {0x1F52u, 3, {0x3C5u, 0x313u, 0x300u}},
    {0x1F54u, 3, {0x3C5u, 0x313u, 0x301u}},
    {0x1F56u, 3, {0x3C5u, 0x313u, 0x342u}},
    {0x1F80u, 2, {0x1F00u, 0x3B9u, 0x0u}},
    {0x1F81u, 2, {0x1F01u, 0x3B9u, 0x0u}},
    {0x1F82u, 2, {0x1F02u, 0x3B9u, 0x0u}},
    {0x1F83u, 2, {0x1F03u, 0x3B9u, 0x0u}},
    {0x1F84u, 2, {0x1F04u, 0x3B9u, 0x0u}},
    {0x1F85u, 2, {0x1F05u, 0x3B9u, 0x0u}},
    {0x1F86u, 2, {0x1F06u, 0x3B9u, 0x0u}},
    {0x1F87u, 2, {0x1F07u, 0x3B9u, 0x0u}},
    {0x1F88u, 2, {0x1F00u, 0x3B9u, 0x0u}},
    {0x1F89u, 2, {0x1F01u, 0x3B9u, 0x0u}},
    {0x1F8Au, 2, {0x1F02u, 0x3B9u, 0x0u}},
    {0x1F8Bu, 2, {0x1F03u, 0x3B9u, 0x0u}},
    {0x1F8Cu, 2, {0x1F04u, 0x3B9u, 0x0u}},
    {0x1F8Du, 2, {0x1F05u, 0x3B9u, 0x0u}},
    {0x1F8Eu, 2, {0x1F06u, 0x3B9u, 0x0u}},
    {0x1F8Fu, 2, {0x1F07u, 0x3B9u, 0x0u}},
    {0x1F90u, 2, {0x1F20u, 0x3B9u, 0x0u}},
    {0x1F91u, 2, {0x1F21u, 0x3B9u, 0x0u}},
    {0x1F92u, 2, {0x1F22u, 0x3B9u, 0x0u}},
    {0x1F93u, 2, {0x1F23u, 0x3B9u, 0x0u}},
    {0x1F94u, 2, {0x1F24u, 0x3B9u, 0x0u}},
    {0x1F95u, 2, {0x1F25u, 0x3B9u, 0x0u}},
    {0x1F96u, 2, {0x1F26u, 0x3B9u, 0x0u}},
    {0x1F97u, 2, {0x1F27u, 0x3B9u, 0x0u}},
    {0x1F98u, 2, {0x1F20u, 0x3B9u, 0x0u}},
    {0x1F99u, 2, {0x1F21u, 0x3B9u, 0x0u}},
    {0x1F9Au, 2, {0x1F22u, 0x3B9u, 0x0u}},
    {0x1F9Bu, 2, {0x1F23u, 0x3B9u, 0x0u}},
    {0x1F9Cu, 2, {0x1F24u, 0x3B9u, 0x0u}},
    {0x1F9Du, 2, {0x1F25u, 0x3B9u, 0x0u}},
    {0x1F9Eu, 2, {0x1F26u, 0x3B9u, 0x0u}},
    {0x1F9Fu, 2, {0x1F27u, 0x3B9u, 0x0u}},
    {0x1FA0u, 2, {0x1F60u, 0x3B9u, 0x0u}},
    {0x1FA1u, 2, {0x1F61u, 0x3B9u, 0x0u}},
    {0x1FA2u, 2, {0x1F62u, 0x3B9u, 0x0u}},
    {0x1FA3u, 2, {0x1F63u, 0x3B9u, 0x0u}},
    {0x1FA4u, 2, {0x1F64u, 0x3B9u, 0x0u}},
    {0x1FA5u, 2, {0x1F65u, 0x3B9u, 0x0u}},
    {0x1FA6u, 2, {0x1F66u, 0x3B9u, 0x0u}},
    {0x1FA7u, 2, {0x1F67u, 0x3B9u, 0x0u}},
    {0x1FA8u, 2, {0x1F60u, 0x3B9u, 0x0u}},
    {0x1FA9u, 2, {0x1F61u, 0x3B9u, 0x0u}},
    {0x1FAAu, 2, {0x1F62u, 0x3B9u, 0x0u}},
    {0x1FABu, 2, {0x1F63u, 0x3B9u, 0x0u}},
    {0x1FACu, 2, {0x1F64u, 0x3B9u, 0x0u}},
    {0x1FADu, 2, {0x1F65u, 0x3B9u, 0x0u}},
    {0x1FAEu, 2, {0x1F66u, 0x3B9u, 0x0u}},
    {0x1FAFu, 2, {0x1F67u, 0x3B9u, 0x0u}},
    {0x1FB2u, 2, {0x1F70u, 0x3B9u, 0x0u}},
    {0x1FB3u, 2, {0x3B1u, 0x3B9u, 0x0u}},
    {0x1FB4u, 2, {0x3ACu, 0x3B9u, 0x0u}},
    {0x1FB6u, 2, {0x3B1u, 0x342u, 0x0u}},
    {0x1FB7u, 3, {0x3B1u, 0x342u, 0x3B9u}},
    {0x1FBCu, 2, {0x3B1u, 0x3B9u, 0x0u}},
    {0x1FC2u, 2, {0x1F74u, 0x3B9u, 0x0u}},
    {0x1FC3u, 2, {0x3B7u, 0x3B9u, 0x0u}},
    {0x1FC4u, 2, {0x3AEu, 0x3B9u, 0x0u}},
    {0x1FC6u, 2, {0x3B7u, 0x342u, 0x0u}},
    {0x1FC7u, 3, {0x3B7u, 0x342u, 0x3B9u}},
    {0x1FCCu, 2, {0x3B7u, 0x3B9u, 0x0u}},
    {0x1FD2u, 3, {0x3B9u, 0x308u, 0x300u}},
    {0x1FD3u, 3, {0x3B9u, 0x308u, 0x301u}},
    {0x1FD6u, 2, {0x3B9u, 0x342u, 0x0u}},
    {0x1FD7u, 3, {0x3B9u, 0x308u, 0x342u}},
    {0x1FE2u, 3, {0x3C5u, 0x308u, 0x300u}},
    {0x1FE3u, 3, {0x3C5u, 0x308u, 0x301u}},
    {0x1FE4u, 2, {0x3C1u, 0x313u, 0x0u}},
    {0x1FE6u, 2, {0x3C5u, 0x342u, 0x0u}},
    {0x1FE7u, 3, {0x3C5u, 0x308u, 0x342u}},
    {0x1FF2u, 2, {0x1F7Cu, 0x3B9u, 0x0u}},
    {0x1FF3u, 2, {0x3C9u, 0x3B9u, 0x0u}},
    {0x1FF4u, 2, {0x3CEu, 0x3B9u, 0x0u}},
    {0x1FF6u, 2, {0x3C9u, 0x342u, 0x0u}},
    {0x1FF7u, 3, {0x3C9u, 0x342u, 0x3B9u}},
    {0x1FFCu, 2, {0x3C9u, 0x3B9u, 0x0u}},
    {0xFB00u, 2, {0x66u, 0x66u, 0x0u}},
    {0xFB01u, 2, {0x66u, 0x69u, 0x0u}},
    {0xFB02u, 2, {0x66u, 0x6Cu, 0x0u}},
    {0xFB03u, 3, {0x66u, 0x66u, 0x69u}},
    {0xFB04u, 3, {0x66u, 0x66u, 0x6Cu}},
    {0xFB05u, 2, {0x73u, 0x74u, 0x0u}},
    {0xFB06u, 2, {0x73u, 0x74u, 0x0u}},
    {0xFB13u, 2, {0x574u, 0x576u, 0x0u}},
    {0xFB14u, 2, {0x574u, 0x565u, 0x0u}},
    {0xFB15u, 2, {0x574u, 0x56Bu, 0x0u}},
    {0xFB16u, 2, {0x57Eu, 0x576u, 0x0u}},
    {0xFB17u, 2, {0x574u, 0x56Du, 0x0u}},
};

static const es_cp_range es_cased_ranges[] = {
    {0x41u, 0x5Au}, {0x61u, 0x7Au}, {0xAAu, 0xAAu}, {0xB5u, 0xB5u}, {0xBAu, 0xBAu},
    {0xC0u, 0xD6u}, {0xD8u, 0xF6u}, {0xF8u, 0x1BAu}, {0x1BCu, 0x1BFu}, {0x1C4u, 0x293u},
    {0x295u, 0x2AFu}, {0x370u, 0x373u}, {0x376u, 0x377u}, {0x37Bu, 0x37Du}, {0x37Fu, 0x37Fu},
    {0x386u, 0x386u}, {0x388u, 0x38Au}, {0x38Cu, 0x38Cu}, {0x38Eu, 0x3A1u}, {0x3A3u, 0x3F5u},
    {0x3F7u, 0x481u}, {0x48Au, 0x52Fu}, {0x531u, 0x556u}, {0x560u, 0x588u}, {0x10A0u, 0x10C5u},
    {0x10C7u, 0x10C7u}, {0x10CDu, 0x10CDu}, {0x10D0u, 0x10FAu}, {0x10FDu, 0x10FFu}, {0x13A0u, 0x13F5u},
    {0x13F8u, 0x13FDu}, {0x1C80u, 0x1C88u}, {0x1C90u, 0x1CBAu}, {0x1CBDu, 0x1CBFu}, {0x1D00u, 0x1D2Bu},
    {0x1D6Bu, 0x1D77u}, {0x1D79u, 0x1D9Au}, {0x1E00u, 0x1F15u}, {0x1F18u, 0x1F1Du}, {0x1F20u, 0x1F45u},
    {0x1F48u, 0x1F4Du}, {0x1F50u, 0x1F57u}, {0x1F59u, 0x1F59u}, {0x1F5Bu, 0x1F5Bu}, {0x1F5Du, 0x1F5Du},
    {0x1F5Fu, 0x1F7Du}, {0x1F80u, 0x1FB4u}, {0x1FB6u, 0x1FBCu}, {0x1FBEu, 0x1FBEu}, {0x1FC2u, 0x1FC4u},
    {0x1FC6u, 0x1FCCu}, {0x1FD0u, 0x1FD3u}, {0x1FD6u, 0x1FDBu}, {0x1FE0u, 0x1FECu}, {0x1FF2u, 0x1FF4u},
    {0x1FF6u, 0x1FFCu}, {0x2102u, 0x2102u}, {0x2107u, 0x2107u}, {0x210Au, 0x2113u}, {0x2115u, 0x2115u},
    {0x2119u, 0x211Du}, {0x2124u, 0x2124u}, {0x2126u, 0x2126u}, {0x2128u, 0x2128u}, {0x212Au, 0x212Du},
    {0x212Fu, 0x2134u}, {0x2139u, 0x2139u}, {0x213Cu, 0x213Fu}, {0x2145u, 0x2149u}, {0x214Eu, 0x214Eu},
    {0x2160u, 0x217Fu}, {0x2183u, 0x2184u}, {0x24B6u, 0x24E9u}, {0x2C00u, 0x2C7Bu}, {0x2C7Eu, 0x2CE4u},
    {0x2CEBu, 0x2CEEu}, {0x2CF2u, 0x2CF3u}, {0x2D00u, 0x2D25u}, {0x2D27u, 0x2D27u}, {0x2D2Du, 0x2D2Du},
    {0xA640u, 0xA66Du}, {0xA680u, 0xA69Bu}, {0xA722u, 0xA76Fu}, {0xA771u, 0xA787u}, {0xA78Bu, 0xA78Eu},
    {0xA790u, 0xA7CAu}, {0xA7D0u, 0xA7D1u}, {0xA7D3u, 0xA7D3u}, {0xA7D5u, 0xA7D9u}, {0xA7F5u, 0xA7F6u},
    {0xA7FAu, 0xA7FAu}, {0xAB30u, 0xAB5Au}, {0xAB60u, 0xAB68u}, {0xAB70u, 0xABBFu}, {0xFB00u, 0xFB06u},
    {0xFB13u, 0xFB17u}, {0xFF21u, 0xFF3Au}, {0xFF41u, 0xFF5Au}, {0x10400u, 0x1044Fu}, {0x104B0u, 0x104D3u},
    {0x104D8u, 0x104FBu}, {0x10570u, 0x1057Au}, {0x1057Cu, 0x1058Au}, {0x1058Cu, 0x10592u}, {0x10594u, 0x10595u},
    {0x10597u, 0x105A1u}, {0x105A3u, 0x105B1u}, {0x105B3u, 0x105B9u}, {0x105BBu, 0x105BCu}, {0x10C80u, 0x10CB2u},
    {0x10CC0u, 0x10CF2u}, {0x118A0u, 0x118DFu}, {0x16E40u, 0x16E7Fu}, {0x1D400u, 0x1D454u}, {0x1D456u, 0x1D49Cu},
    {0x1D49Eu, 0x1D49Fu}, {0x1D4A2u, 0x1D4A2u}, {0x1D4A5u, 0x1D4A6u}, {0x1D4A9u, 0x1D4ACu}, {0x1D4AEu, 0x1D4B9u},
    {0x1D4BBu, 0x1D4BBu}, {0x1D4BDu, 0x1D4C3u}, {0x1D4C5u, 0x1D505u}, {0x1D507u, 0x1D50Au}, {0x1D50Du, 0x1D514u},
    {0x1D516u, 0x1D51Cu}, {0x1D51Eu, 0x1D539u}, {0x1D53Bu, 0x1D53Eu}, {0x1D540u, 0x1D544u}, {0x1D546u, 0x1D546u},
    {0x1D54Au, 0x1D550u}, {0x1D552u, 0x1D6A5u}, {0x1D6A8u, 0x1D6C0u}, {0x1D6C2u, 0x1D6DAu}, {0x1D6DCu, 0x1D6FAu},
    {0x1D6FCu, 0x1D714u}, {0x1D716u, 0x1D734u}, {0x1D736u, 0x1D74Eu}, {0x1D750u, 0x1D76Eu}, {0x1D770u, 0x1D788u},
    {0x1D78Au, 0x1D7A8u}, {0x1D7AAu, 0x1D7C2u}, {0x1D7C4u, 0x1D7CBu}, {0x1DF00u, 0x1DF09u}, {0x1DF0Bu, 0x1DF1Eu},
    {0x1DF25u, 0x1DF2Au}, {0x1E900u, 0x1E943u}, {0x1F130u, 0x1F149u}, {0x1F150u, 0x1F169u}, {0x1F170u, 0x1F189u},
};

static const es_cp_range es_case_ign_ranges[] = {
    {0x27u, 0x27u}, {0x2Eu, 0x2Eu}, {0x3Au, 0x3Au}, {0x5Eu, 0x5Eu}, {0x60u, 0x60u},
    {0xA8u, 0xA8u}, {0xADu, 0xADu}, {0xAFu, 0xAFu}, {0xB4u, 0xB4u}, {0xB7u, 0xB8u},
    {0x2B0u, 0x36Fu}, {0x374u, 0x375u}, {0x37Au, 0x37Au}, {0x384u, 0x385u}, {0x387u, 0x387u},
    {0x483u, 0x489u}, {0x559u, 0x559u}, {0x55Fu, 0x55Fu}, {0x591u, 0x5BDu}, {0x5BFu, 0x5BFu},
    {0x5C1u, 0x5C2u}, {0x5C4u, 0x5C5u}, {0x5C7u, 0x5C7u}, {0x5F4u, 0x5F4u}, {0x600u, 0x605u},
    {0x610u, 0x61Au}, {0x61Cu, 0x61Cu}, {0x640u, 0x640u}, {0x64Bu, 0x65Fu}, {0x670u, 0x670u},
    {0x6D6u, 0x6DDu}, {0x6DFu, 0x6E8u}, {0x6EAu, 0x6EDu}, {0x70Fu, 0x70Fu}, {0x711u, 0x711u},
    {0x730u, 0x74Au}, {0x7A6u, 0x7B0u}, {0x7EBu, 0x7F5u}, {0x7FAu, 0x7FAu}, {0x7FDu, 0x7FDu},
    {0x816u, 0x82Du}, {0x859u, 0x85Bu}, {0x888u, 0x888u}, {0x890u, 0x891u}, {0x898u, 0x89Fu},
    {0x8C9u, 0x902u}, {0x93Au, 0x93Au}, {0x93Cu, 0x93Cu}, {0x941u, 0x948u}, {0x94Du, 0x94Du},
    {0x951u, 0x957u}, {0x962u, 0x963u}, {0x971u, 0x971u}, {0x981u, 0x981u}, {0x9BCu, 0x9BCu},
    {0x9C1u, 0x9C4u}, {0x9CDu, 0x9CDu}, {0x9E2u, 0x9E3u}, {0x9FEu, 0x9FEu}, {0xA01u, 0xA02u},
    {0xA3Cu, 0xA3Cu}, {0xA41u, 0xA42u}, {0xA47u, 0xA48u}, {0xA4Bu, 0xA4Du}, {0xA51u, 0xA51u},
    {0xA70u, 0xA71u}, {0xA75u, 0xA75u}, {0xA81u, 0xA82u}, {0xABCu, 0xABCu}, {0xAC1u, 0xAC5u},
    {0xAC7u, 0xAC8u}, {0xACDu, 0xACDu}, {0xAE2u, 0xAE3u}, {0xAFAu, 0xAFFu}, {0xB01u, 0xB01u},
    {0xB3Cu, 0xB3Cu}, {0xB3Fu, 0xB3Fu}, {0xB41u, 0xB44u}, {0xB4Du, 0xB4Du}, {0xB55u, 0xB56u},
    {0xB62u, 0xB63u}, {0xB82u, 0xB82u}, {0xBC0u, 0xBC0u}, {0xBCDu, 0xBCDu}, {0xC00u, 0xC00u},
    {0xC04u, 0xC04u}, {0xC3Cu, 0xC3Cu}, {0xC3Eu, 0xC40u}, {0xC46u, 0xC48u}, {0xC4Au, 0xC4Du},
    {0xC55u, 0xC56u}, {0xC62u, 0xC63u}, {0xC81u, 0xC81u}, {0xCBCu, 0xCBCu}, {0xCBFu, 0xCBFu},
    {0xCC6u, 0xCC6u}, {0xCCCu, 0xCCDu}, {0xCE2u, 0xCE3u}, {0xD00u, 0xD01u}, {0xD3Bu, 0xD3Cu},
    {0xD41u, 0xD44u}, {0xD4Du, 0xD4Du}, {0xD62u, 0xD63u}, {0xD81u, 0xD81u}, {0xDCAu, 0xDCAu},
    {0xDD2u, 0xDD4u}, {0xDD6u, 0xDD6u}, {0xE31u, 0xE31u}, {0xE34u, 0xE3Au}, {0xE46u, 0xE4Eu},
    {0xEB1u, 0xEB1u}, {0xEB4u, 0xEBCu}, {0xEC6u, 0xEC6u}, {0xEC8u, 0xECEu}, {0xF18u, 0xF19u},
    {0xF35u, 0xF35u}, {0xF37u, 0xF37u}, {0xF39u, 0xF39u}, {0xF71u, 0xF7Eu}, {0xF80u, 0xF84u},
    {0xF86u, 0xF87u}, {0xF8Du, 0xF97u}, {0xF99u, 0xFBCu}, {0xFC6u, 0xFC6u}, {0x102Du, 0x1030u},
    {0x1032u, 0x1037u}, {0x1039u, 0x103Au}, {0x103Du, 0x103Eu}, {0x1058u, 0x1059u}, {0x105Eu, 0x1060u},
    {0x1071u, 0x1074u}, {0x1082u, 0x1082u}, {0x1085u, 0x1086u}, {0x108Du, 0x108Du}, {0x109Du, 0x109Du},
    {0x10FCu, 0x10FCu}, {0x135Du, 0x135Fu}, {0x1712u, 0x1714u}, {0x1732u, 0x1733u}, {0x1752u, 0x1753u},
    {0x1772u, 0x1773u}, {0x17B4u, 0x17B5u}, {0x17B7u, 0x17BDu}, {0x17C6u, 0x17C6u}, {0x17C9u, 0x17D3u},
    {0x17D7u, 0x17D7u}, {0x17DDu, 0x17DDu}, {0x180Bu, 0x180Fu}, {0x1843u, 0x1843u}, {0x1885u, 0x1886u},
    {0x18A9u, 0x18A9u}, {0x1920u, 0x1922u}, {0x1927u, 0x1928u}, {0x1932u, 0x1932u}, {0x1939u, 0x193Bu},
    {0x1A17u, 0x1A18u}, {0x1A1Bu, 0x1A1Bu}, {0x1A56u, 0x1A56u}, {0x1A58u, 0x1A5Eu}, {0x1A60u, 0x1A60u},
    {0x1A62u, 0x1A62u}, {0x1A65u, 0x1A6Cu}, {0x1A73u, 0x1A7Cu}, {0x1A7Fu, 0x1A7Fu}, {0x1AA7u, 0x1AA7u},
    {0x1AB0u, 0x1ACEu}, {0x1B00u, 0x1B03u}, {0x1B34u, 0x1B34u}, {0x1B36u, 0x1B3Au}, {0x1B3Cu, 0x1B3Cu},
    {0x1B42u, 0x1B42u}, {0x1B6Bu, 0x1B73u}, {0x1B80u, 0x1B81u}, {0x1BA2u, 0x1BA5u}, {0x1BA8u, 0x1BA9u},
    {0x1BABu, 0x1BADu}, {0x1BE6u, 0x1BE6u}, {0x1BE8u, 0x1BE9u}, {0x1BEDu, 0x1BEDu}, {0x1BEFu, 0x1BF1u},
    {0x1C2Cu, 0x1C33u}, {0x1C36u, 0x1C37u}, {0x1C78u, 0x1C7Du}, {0x1CD0u, 0x1CD2u}, {0x1CD4u, 0x1CE0u},
    {0x1CE2u, 0x1CE8u}, {0x1CEDu, 0x1CEDu}, {0x1CF4u, 0x1CF4u}, {0x1CF8u, 0x1CF9u}, {0x1D2Cu, 0x1D6Au},
    {0x1D78u, 0x1D78u}, {0x1D9Bu, 0x1DFFu}, {0x1FBDu, 0x1FBDu}, {0x1FBFu, 0x1FC1u}, {0x1FCDu, 0x1FCFu},
    {0x1FDDu, 0x1FDFu}, {0x1FEDu, 0x1FEFu}, {0x1FFDu, 0x1FFEu}, {0x200Bu, 0x200Fu}, {0x2018u, 0x2019u},
    {0x2024u, 0x2024u}, {0x2027u, 0x2027u}, {0x202Au, 0x202Eu}, {0x2060u, 0x2064u}, {0x2066u, 0x206Fu},
    {0x2071u, 0x2071u}, {0x207Fu, 0x207Fu}, {0x2090u, 0x209Cu}, {0x20D0u, 0x20F0u}, {0x2C7Cu, 0x2C7Du},
    {0x2CEFu, 0x2CF1u}, {0x2D6Fu, 0x2D6Fu}, {0x2D7Fu, 0x2D7Fu}, {0x2DE0u, 0x2DFFu}, {0x2E2Fu, 0x2E2Fu},
    {0x3005u, 0x3005u}, {0x302Au, 0x302Du}, {0x3031u, 0x3035u}, {0x303Bu, 0x303Bu}, {0x3099u, 0x309Eu},
    {0x30FCu, 0x30FEu}, {0xA015u, 0xA015u}, {0xA4F8u, 0xA4FDu}, {0xA60Cu, 0xA60Cu}, {0xA66Fu, 0xA672u},
    {0xA674u, 0xA67Du}, {0xA67Fu, 0xA67Fu}, {0xA69Cu, 0xA69Fu}, {0xA6F0u, 0xA6F1u}, {0xA700u, 0xA721u},
    {0xA770u, 0xA770u}, {0xA788u, 0xA78Au}, {0xA7F2u, 0xA7F4u}, {0xA7F8u, 0xA7F9u}, {0xA802u, 0xA802u},
    {0xA806u, 0xA806u}, {0xA80Bu, 0xA80Bu}, {0xA825u, 0xA826u}, {0xA82Cu, 0xA82Cu}, {0xA8C4u, 0xA8C5u},
    {0xA8E0u, 0xA8F1u}, {0xA8FFu, 0xA8FFu}, {0xA926u, 0xA92Du}, {0xA947u, 0xA951u}, {0xA980u, 0xA982u},
    {0xA9B3u, 0xA9B3u}, {0xA9B6u, 0xA9B9u}, {0xA9BCu, 0xA9BDu}, {0xA9CFu, 0xA9CFu}, {0xA9E5u, 0xA9E6u},
    {0xAA29u, 0xAA2Eu}, {0xAA31u, 0xAA32u}, {0xAA35u, 0xAA36u}, {0xAA43u, 0xAA43u}, {0xAA4Cu, 0xAA4Cu},
    {0xAA70u, 0xAA70u}, {0xAA7Cu, 0xAA7Cu}, {0xAAB0u, 0xAAB0u}, {0xAAB2u, 0xAAB4u}, {0xAAB7u, 0xAAB8u},
    {0xAABEu, 0xAABFu}, {0xAAC1u, 0xAAC1u}, {0xAADDu, 0xAADDu}, {0xAAECu, 0xAAEDu}, {0xAAF3u, 0xAAF4u},
    {0xAAF6u, 0xAAF6u}, {0xAB5Bu, 0xAB5Fu}, {0xAB69u, 0xAB6Bu}, {0xABE5u, 0xABE5u}, {0xABE8u, 0xABE8u},
    {0xABEDu, 0xABEDu}, {0xFB1Eu, 0xFB1Eu}, {0xFBB2u, 0xFBC2u}, {0xFE00u, 0xFE0Fu}, {0xFE13u, 0xFE13u},
    {0xFE20u, 0xFE2Fu}, {0xFE52u, 0xFE52u}, {0xFE55u, 0xFE55u}, {0xFEFFu, 0xFEFFu}, {0xFF07u, 0xFF07u},
    {0xFF0Eu, 0xFF0Eu}, {0xFF1Au, 0xFF1Au}, {0xFF3Eu, 0xFF3Eu}, {0xFF40u, 0xFF40u}, {0xFF70u, 0xFF70u},
    {0xFF9Eu, 0xFF9Fu}, {0xFFE3u, 0xFFE3u}, {0xFFF9u, 0xFFFBu}, {0x101FDu, 0x101FDu}, {0x102E0u, 0x102E0u},
    {0x10376u, 0x1037Au}, {0x10780u, 0x10785u}, {0x10787u, 0x107B0u}, {0x107B2u, 0x107BAu}, {0x10A01u, 0x10A03u},
    {0x10A05u, 0x10A06u}, {0x10A0Cu, 0x10A0Fu}, {0x10A38u, 0x10A3Au}, {0x10A3Fu, 0x10A3Fu}, {0x10AE5u, 0x10AE6u},
    {0x10D24u, 0x10D27u}, {0x10EABu, 0x10EACu}, {0x10EFDu, 0x10EFFu}, {0x10F46u, 0x10F50u}, {0x10F82u, 0x10F85u},
    {0x11001u, 0x11001u}, {0x11038u, 0x11046u}, {0x11070u, 0x11070u}, {0x11073u, 0x11074u}, {0x1107Fu, 0x11081u},
    {0x110B3u, 0x110B6u}, {0x110B9u, 0x110BAu}, {0x110BDu, 0x110BDu}, {0x110C2u, 0x110C2u}, {0x110CDu, 0x110CDu},
    {0x11100u, 0x11102u}, {0x11127u, 0x1112Bu}, {0x1112Du, 0x11134u}, {0x11173u, 0x11173u}, {0x11180u, 0x11181u},
    {0x111B6u, 0x111BEu}, {0x111C9u, 0x111CCu}, {0x111CFu, 0x111CFu}, {0x1122Fu, 0x11231u}, {0x11234u, 0x11234u},
    {0x11236u, 0x11237u}, {0x1123Eu, 0x1123Eu}, {0x11241u, 0x11241u}, {0x112DFu, 0x112DFu}, {0x112E3u, 0x112EAu},
    {0x11300u, 0x11301u}, {0x1133Bu, 0x1133Cu}, {0x11340u, 0x11340u}, {0x11366u, 0x1136Cu}, {0x11370u, 0x11374u},
    {0x11438u, 0x1143Fu}, {0x11442u, 0x11444u}, {0x11446u, 0x11446u}, {0x1145Eu, 0x1145Eu}, {0x114B3u, 0x114B8u},
    {0x114BAu, 0x114BAu}, {0x114BFu, 0x114C0u}, {0x114C2u, 0x114C3u}, {0x115B2u, 0x115B5u}, {0x115BCu, 0x115BDu},
    {0x115BFu, 0x115C0u}, {0x115DCu, 0x115DDu}, {0x11633u, 0x1163Au}, {0x1163Du, 0x1163Du}, {0x1163Fu, 0x11640u},
    {0x116ABu, 0x116ABu}, {0x116ADu, 0x116ADu}, {0x116B0u, 0x116B5u}, {0x116B7u, 0x116B7u}, {0x1171Du, 0x1171Fu},
    {0x11722u, 0x11725u}, {0x11727u, 0x1172Bu}, {0x1182Fu, 0x11837u}, {0x11839u, 0x1183Au}, {0x1193Bu, 0x1193Cu},
    {0x1193Eu, 0x1193Eu}, {0x11943u, 0x11943u}, {0x119D4u, 0x119D7u}, {0x119DAu, 0x119DBu}, {0x119E0u, 0x119E0u},
    {0x11A01u, 0x11A0Au}, {0x11A33u, 0x11A38u}, {0x11A3Bu, 0x11A3Eu}, {0x11A47u, 0x11A47u}, {0x11A51u, 0x11A56u},
    {0x11A59u, 0x11A5Bu}, {0x11A8Au, 0x11A96u}, {0x11A98u, 0x11A99u}, {0x11C30u, 0x11C36u}, {0x11C38u, 0x11C3Du},
    {0x11C3Fu, 0x11C3Fu}, {0x11C92u, 0x11CA7u}, {0x11CAAu, 0x11CB0u}, {0x11CB2u, 0x11CB3u}, {0x11CB5u, 0x11CB6u},
    {0x11D31u, 0x11D36u}, {0x11D3Au, 0x11D3Au}, {0x11D3Cu, 0x11D3Du}, {0x11D3Fu, 0x11D45u}, {0x11D47u, 0x11D47u},
    {0x11D90u, 0x11D91u}, {0x11D95u, 0x11D95u}, {0x11D97u, 0x11D97u}, {0x11EF3u, 0x11EF4u}, {0x11F00u, 0x11F01u},
    {0x11F36u, 0x11F3Au}, {0x11F40u, 0x11F40u}, {0x11F42u, 0x11F42u}, {0x13430u, 0x13440u}, {0x13447u, 0x13455u},
    {0x16AF0u, 0x16AF4u}, {0x16B30u, 0x16B36u}, {0x16B40u, 0x16B43u}, {0x16F4Fu, 0x16F4Fu}, {0x16F8Fu, 0x16F9Fu},
    {0x16FE0u, 0x16FE1u}, {0x16FE3u, 0x16FE4u}, {0x1AFF0u, 0x1AFF3u}, {0x1AFF5u, 0x1AFFBu}, {0x1AFFDu, 0x1AFFEu},
    {0x1BC9Du, 0x1BC9Eu}, {0x1BCA0u, 0x1BCA3u}, {0x1CF00u, 0x1CF2Du}, {0x1CF30u, 0x1CF46u}, {0x1D167u, 0x1D169u},
    {0x1D173u, 0x1D182u}, {0x1D185u, 0x1D18Bu}, {0x1D1AAu, 0x1D1ADu}, {0x1D242u, 0x1D244u}, {0x1DA00u, 0x1DA36u},
    {0x1DA3Bu, 0x1DA6Cu}, {0x1DA75u, 0x1DA75u}, {0x1DA84u, 0x1DA84u}, {0x1DA9Bu, 0x1DA9Fu}, {0x1DAA1u, 0x1DAAFu},
    {0x1E000u, 0x1E006u}, {0x1E008u, 0x1E018u}, {0x1E01Bu, 0x1E021u}, {0x1E023u, 0x1E024u}, {0x1E026u, 0x1E02Au},
    {0x1E030u, 0x1E06Du}, {0x1E08Fu, 0x1E08Fu}, {0x1E130u, 0x1E13Du}, {0x1E2AEu, 0x1E2AEu}, {0x1E2ECu, 0x1E2EFu},
    {0x1E4EBu, 0x1E4EFu}, {0x1E8D0u, 0x1E8D6u}, {0x1E944u, 0x1E94Bu}, {0x1F3FBu, 0x1F3FFu}, {0xE0001u, 0xE0001u},
    {0xE0020u, 0xE007Fu}, {0xE0100u, 0xE01EFu},
};

static bool in_ranges(uint32_t cp, const es_cp_range *ranges, size_t count) {
    size_t lo = 0, hi = count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (cp < ranges[mid].lo) hi = mid;
        else if (cp > ranges[mid].hi) lo = mid + 1;
        else return true;
    }
    return false;
}

static size_t lookup_case(uint32_t cp, const es_case_run *runs, size_t run_count,
                          const es_case_multi *multis, size_t multi_count, uint32_t out[3]) {
    size_t lo = 0, hi = multi_count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (cp < multis[mid].code) hi = mid;
        else if (cp > multis[mid].code) lo = mid + 1;
        else {
            for (size_t i = 0; i < multis[mid].len; i++) out[i] = multis[mid].out[i];
            return multis[mid].len;
        }
    }
    lo = 0;
    hi = run_count;
    while (lo < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (cp < runs[mid].start) hi = mid;
        else if (cp > runs[mid].end) lo = mid + 1;
        else {
            if ((cp - runs[mid].start) % runs[mid].step == 0) {
                out[0] = (uint32_t)((int32_t)cp + runs[mid].delta);
                return 1;
            }
            break;
        }
    }
    out[0] = cp;
    return 1;
}

static bool is_final_sigma(const uint32_t *cps, size_t count, size_t index) {
    bool before = false;
    for (size_t i = index; i > 0; i--) {
        uint32_t prev = cps[i - 1];
        if (in_ranges(prev, es_cased_ranges, sizeof es_cased_ranges / sizeof *es_cased_ranges)) {
            before = true;
            break;
        }
        if (!in_ranges(prev, es_case_ign_ranges, sizeof es_case_ign_ranges / sizeof *es_case_ign_ranges)) break;
    }
    if (!before) return false;
    for (size_t i = index + 1; i < count; i++) {
        uint32_t next = cps[i];
        if (in_ranges(next, es_cased_ranges, sizeof es_cased_ranges / sizeof *es_cased_ranges)) return false;
        if (!in_ranges(next, es_case_ign_ranges, sizeof es_case_ign_ranges / sizeof *es_case_ign_ranges)) break;
    }
    return true;
}

static esv map_case(esv text, int mode) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count;
    if (!length) return text;
    if (mode == 0) {
        bool has_sigma = false;
        for (size_t at = 0; at + 1 < length; at++)
            if ((unsigned char)bytes[at] == 0xCE && (unsigned char)bytes[at + 1] == 0xA3) {
                has_sigma = true;
                break;
            }
        if (has_sigma) {
            size_t cap = length, count = 0;
            uint32_t *cps = checked_malloc(cap * sizeof *cps);
            for (size_t at = 0; at < length;) {
                size_t width = letter_size(bytes + at, length - at);
                cps[count++] = decode_utf8(bytes + at, width);
                at += width;
            }
            size_t out_cap = length + 16, out_len = 0;
            char *buf = checked_malloc(out_cap);
            for (size_t i = 0; i < count; i++) {
                uint32_t mapped[3];
                size_t mlen;
                if (cps[i] == 0x03A3u) {
                    mapped[0] = is_final_sigma(cps, count, i) ? 0x03C2u : 0x03C3u;
                    mlen = 1;
                } else {
                    mlen = lookup_case(cps[i], es_lower_runs, sizeof es_lower_runs / sizeof *es_lower_runs,
                                       es_lower_multi, sizeof es_lower_multi / sizeof *es_lower_multi, mapped);
                }
                if (out_len + mlen * 4 > out_cap) {
                    out_cap = out_cap * 2 + mlen * 4;
                    buf = checked_realloc(buf, out_cap);
                }
                for (size_t k = 0; k < mlen; k++) out_len += encode_utf8(mapped[k], buf + out_len);
            }
            free(cps);
            esv out = es_text(buf, out_len);
            free(buf);
            return out;
        }
    }
    const es_case_run *runs = mode == 0 ? es_lower_runs : mode == 1 ? es_upper_runs : es_casefold_runs;
    size_t run_count = mode == 0 ? sizeof es_lower_runs / sizeof *es_lower_runs
                     : mode == 1 ? sizeof es_upper_runs / sizeof *es_upper_runs
                                 : sizeof es_casefold_runs / sizeof *es_casefold_runs;
    const es_case_multi *multis = mode == 0 ? es_lower_multi : mode == 1 ? es_upper_multi : es_casefold_multi;
    size_t multi_count = mode == 0 ? sizeof es_lower_multi / sizeof *es_lower_multi
                       : mode == 1 ? sizeof es_upper_multi / sizeof *es_upper_multi
                                   : sizeof es_casefold_multi / sizeof *es_casefold_multi;
    size_t out_cap = length + 16, out_len = 0;
    char *buf = checked_malloc(out_cap);
    for (size_t at = 0; at < length;) {
        size_t width = letter_size(bytes + at, length - at);
        uint32_t cp = decode_utf8(bytes + at, width);
        uint32_t mapped[3];
        size_t mlen = lookup_case(cp, runs, run_count, multis, multi_count, mapped);
        if (out_len + mlen * 4 > out_cap) {
            out_cap = out_cap * 2 + mlen * 4;
            buf = checked_realloc(buf, out_cap);
        }
        for (size_t k = 0; k < mlen; k++) out_len += encode_utf8(mapped[k], buf + out_len);
        at += width;
    }
    esv out = es_text(buf, out_len);
    free(buf);
    return out;
}

esv es_text_lower(esv text) { return map_case(text, 0); }
esv es_text_upper(esv text) { return map_case(text, 1); }
esv es_text_casefold(esv text) { return map_case(text, 2); }

static int compare_text_bytes(esv a, esv b) {
    size_t la = a.u.object->count, lb = b.u.object->count;
    size_t common = la < lb ? la : lb;
    int cmp = common ? memcmp(bytes_of(a), bytes_of(b), common) : 0;
    if (cmp != 0) return cmp < 0 ? -1 : 1;
    return la < lb ? -1 : la > lb ? 1 : 0;
}

int es_casefold_compare(esv a, esv b) {
    return compare_text_bytes(es_text_casefold(a), es_text_casefold(b));
}

static esv keep_one(size_t mark, esv value) { return es_keep(mark, value); }

static void keep_two(size_t mark, esv *a, esv *b) {
    es_hold(*a);
    es_hold(*b);
    es_drain(mark);
    if (es_boxed(*a)) a->u.object->held--;
    if (es_boxed(*b)) b->u.object->held--;
    *a = es_keep(es_pool_count, *a);
    *b = es_keep(es_pool_count, *b);
}

esv es_text_words(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, at = 0, cap = 0, count = 0;
    esv *items = NULL;
    while (at < length) {
        size_t space = space_at(bytes + at, length - at);
        if (space) {
            at += space;
            continue;
        }
        size_t start = at;
        while (at < length && !space_at(bytes + at, length - at)) at += letter_size(bytes + at, length - at);
        if (count == cap) {
            cap = cap ? cap * 2 : 8;
            items = checked_realloc(items, cap * sizeof *items);
        }
        items[count++] = es_text(bytes + start, at - start);
    }
    esv list = es_list(items, count);
    free(items);
    return list;
}

esv es_text_letters(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, count = 0;
    for (size_t at = 0; at < length; at += letter_size(bytes + at, length - at)) count++;
    esv list = es_list_room(count);
    for (size_t at = 0; at < length;) {
        size_t width = letter_size(bytes + at, length - at);
        es_list_push(list, es_text(bytes + at, width));
        at += width;
    }
    return list;
}

esv es_text_lines(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, at = 0, start = 0, cap = 0, count = 0;
    esv *items = NULL;
    while (at < length) {
        if (bytes[at] == '\r' || bytes[at] == '\n') {
            if (count == cap) {
                cap = cap ? cap * 2 : 8;
                items = checked_realloc(items, cap * sizeof *items);
            }
            items[count++] = es_text(bytes + start, at - start);
            if (bytes[at] == '\r' && at + 1 < length && bytes[at + 1] == '\n') at += 2;
            else at += 1;
            start = at;
        } else {
            at++;
        }
    }
    if (at > start) {
        if (count == cap) {
            cap = cap ? cap * 2 : 8;
            items = checked_realloc(items, cap * sizeof *items);
        }
        items[count++] = es_text(bytes + start, at - start);
    }
    esv list = es_list(items, count);
    free(items);
    return list;
}

esv es_item_at_opt(esv list, esv place) {
    if (place.tag != ES_NUMBER || place.den != 1 || place.u.num < 1 || (uint64_t)place.u.num > list.u.object->count)
        return es_nothing();
    return items_of(list)[(size_t)place.u.num - 1];
}

esv es_letter_at(esv text, esv place) {
    if (place.tag != ES_NUMBER || place.den != 1 || place.u.num < 1) return es_nothing();
    size_t target = (size_t)place.u.num;
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, at = 0, index = 1;
    while (at < length) {
        size_t width = letter_size(bytes + at, length - at);
        if (index == target) return es_text(bytes + at, width);
        at += width;
        index++;
    }
    return es_nothing();
}

static bool is_ascii_digit(char c) { return c >= '0' && c <= '9'; }

esv es_text_as_number(esv text) {
    const char *bytes = bytes_of(text);
    size_t length = text.u.object->count, start = 0, end = 0, at = 0, space;
    while (start < length && (space = space_at(bytes + start, length - start))) start += space;
    at = end = start;
    while (at < length) {
        space = space_at(bytes + at, length - at);
        at += space ? space : letter_size(bytes + at, length - at);
        if (!space) end = at;
    }
    if (start >= end) return es_nothing();
    size_t p = start;
    bool negative = false;
    if (bytes[p] == '-') {
        negative = true;
        p++;
    }
    if (p >= end || !is_ascii_digit(bytes[p])) return es_nothing();
    size_t int_start = p;
    bool has_comma = false;
    for (size_t q = p; q < end && bytes[q] != '.'; q++)
        if (bytes[q] == ',') has_comma = true;
    if (has_comma) {
        if (bytes[p] < '1' || bytes[p] > '9') return es_nothing();
        size_t lead = 0;
        while (p < end && is_ascii_digit(bytes[p])) {
            lead++;
            p++;
        }
        if (lead < 1 || lead > 3 || p >= end || bytes[p] != ',') return es_nothing();
        while (p < end && bytes[p] == ',') {
            p++;
            for (int k = 0; k < 3; k++) {
                if (p >= end || !is_ascii_digit(bytes[p])) return es_nothing();
                p++;
            }
        }
    } else {
        while (p < end && is_ascii_digit(bytes[p])) p++;
    }
    size_t int_end = p;
    size_t frac_start = p, frac_end = p;
    if (p < end) {
        if (bytes[p] != '.') return es_nothing();
        p++;
        frac_start = p;
        if (p >= end || !is_ascii_digit(bytes[p])) return es_nothing();
        while (p < end && is_ascii_digit(bytes[p])) p++;
        frac_end = p;
    }
    if (p != end) return es_nothing();
    size_t digit_count = 0;
    for (size_t q = int_start; q < int_end; q++)
        if (bytes[q] != ',') digit_count++;
    size_t frac_len = frac_end - frac_start;
    if (digit_count + frac_len > 4300) return es_nothing();
    if (digit_count + frac_len <= 18 && frac_len <= 9) {
        int64_t whole = 0;
        for (size_t q = int_start; q < int_end; q++)
            if (bytes[q] != ',') whole = whole * 10 + (bytes[q] - '0');
        uint32_t den = 1;
        for (size_t q = frac_start; q < frac_end; q++) {
            whole = whole * 10 + (bytes[q] - '0');
            den *= 10;
        }
        if (negative) whole = -whole;
        return den == 1 ? es_int(whole) : es_arithmetic(es_int(whole), es_int((int64_t)den), '/');
    }
    size_t mark = es_pool_count;
    esv value = es_int(0);
    uint64_t chunk = 0, scale = 1;
    for (size_t q = int_start; q < int_end; q++) {
        if (bytes[q] == ',') continue;
        chunk = chunk * 10 + (uint64_t)(bytes[q] - '0');
        scale *= 10;
        if (scale == 1000000000u) {
            value = es_keep(mark, es_add(es_multiply(value, es_int((int64_t)scale)), es_int((int64_t)chunk)));
            chunk = 0;
            scale = 1;
        }
    }
    if (scale > 1) value = es_keep(mark, es_add(es_multiply(value, es_int((int64_t)scale)), es_int((int64_t)chunk)));
    if (frac_len) {
        esv den = es_int(1);
        chunk = 0;
        scale = 1;
        for (size_t q = frac_start; q < frac_end; q++) {
            chunk = chunk * 10 + (uint64_t)(bytes[q] - '0');
            scale *= 10;
            if (scale == 1000000000u) {
                value = es_add(es_multiply(value, es_int((int64_t)scale)), es_int((int64_t)chunk));
                den = es_multiply(den, es_int((int64_t)scale));
                keep_two(mark, &value, &den);
                chunk = 0;
                scale = 1;
            }
        }
        if (scale > 1) {
            value = es_add(es_multiply(value, es_int((int64_t)scale)), es_int((int64_t)chunk));
            den = es_multiply(den, es_int((int64_t)scale));
        }
        value = es_arithmetic(value, den, '/');
    }
    return negative ? es_negative(value) : value;
}

esv es_find_by_name(int kind, esv name, esv one, esv hint) {
    esv wanted = es_text_lower(name);
    esv found = es_nothing();
    bool seen = false;
    for (size_t at = 0; at < es_groups[kind].count; at++) {
        esv thing = es_groups[kind].items[at];
        if (es_equal(es_text_lower(es_thing_of(thing)->name), wanted)) {
            if (seen) {
                esv parts[] = {one, name, es_words("\".")};
                es_fail(es_join(parts, 3), hint, ES_T_FAIL, true);
            }
            found = thing;
            seen = true;
        }
    }
    return found;
}

static void merge_sort(size_t *order, size_t *scratch, size_t count,
                       int (*cmp)(size_t a, size_t b, const void *ctx), const void *ctx) {
    if (count < 2) return;
    size_t mid = count / 2;
    merge_sort(order, scratch, mid, cmp, ctx);
    merge_sort(order + mid, scratch, count - mid, cmp, ctx);
    size_t i = 0, j = mid, k = 0;
    while (i < mid && j < count) {
        if (cmp(order[i], order[j], ctx) <= 0) scratch[k++] = order[i++];
        else scratch[k++] = order[j++];
    }
    while (i < mid) scratch[k++] = order[i++];
    while (j < count) scratch[k++] = order[j++];
    memcpy(order, scratch, count * sizeof *order);
}

typedef struct {
    const esv *values;
    bool is_text;
    bool descending;
} value_sort_ctx;

static int cmp_value_entry(size_t a, size_t b, const void *raw) {
    const value_sort_ctx *ctx = raw;
    esv va = ctx->values[a], vb = ctx->values[b];
    bool na = va.tag == ES_NOTHING, nb = vb.tag == ES_NOTHING;
    int cmp;
    if (na != nb) cmp = na ? 1 : -1;
    else if (na) cmp = 0;
    else if (ctx->is_text) cmp = compare_text_bytes(va, vb);
    else cmp = es_compare(va, vb);
    return ctx->descending ? -cmp : cmp;
}

esv es_sort_values(esv items, bool is_text, bool descending) {
    size_t count = es_size(items);
    if (!count) return es_list(NULL, 0);
    esv *values = checked_malloc(count * sizeof *values);
    size_t *order = checked_malloc(count * sizeof *order);
    size_t *scratch = checked_malloc(count * sizeof *scratch);
    for (size_t i = 0; i < count; i++) {
        esv item = es_item(items, i);
        values[i] = (is_text && item.tag != ES_NOTHING) ? es_text_casefold(item) : item;
        order[i] = i;
    }
    value_sort_ctx ctx = {values, is_text, descending};
    merge_sort(order, scratch, count, cmp_value_entry, &ctx);
    esv out = es_list_room(count);
    for (size_t i = 0; i < count; i++) es_list_push(out, es_item(items, order[i]));
    free(values);
    free(order);
    free(scratch);
    return out;
}

typedef struct {
    const esv *items;
} serial_sort_ctx;

static int cmp_serial_entry(size_t a, size_t b, const void *raw) {
    const serial_sort_ctx *ctx = raw;
    uint32_t sa = es_thing_of(ctx->items[a])->serial;
    uint32_t sb = es_thing_of(ctx->items[b])->serial;
    return sa < sb ? -1 : sa > sb ? 1 : 0;
}

typedef struct {
    const esv *keys;
    size_t num_keys;
    size_t col;
    bool is_text;
    bool descending;
} key_sort_ctx;

static int cmp_key_entry(size_t a, size_t b, const void *raw) {
    const key_sort_ctx *ctx = raw;
    esv va = ctx->keys[a * ctx->num_keys + ctx->col];
    esv vb = ctx->keys[b * ctx->num_keys + ctx->col];
    bool na = va.tag == ES_NOTHING, nb = vb.tag == ES_NOTHING;
    int cmp;
    if (na != nb) cmp = na ? 1 : -1;
    else if (na) cmp = 0;
    else if (ctx->is_text) cmp = compare_text_bytes(va, vb);
    else cmp = es_compare(va, vb);
    return ctx->descending ? -cmp : cmp;
}

esv es_sort_by_keys(esv items, const esv *keys, size_t num_keys, const bool *is_text, const bool *descending, bool made_order) {
    size_t count = es_size(items);
    if (!count) return es_list(NULL, 0);
    esv *folded = checked_malloc(count * num_keys * sizeof *folded);
    size_t *order = checked_malloc(count * sizeof *order);
    size_t *scratch = checked_malloc(count * sizeof *scratch);
    for (size_t i = 0; i < count; i++) {
        order[i] = i;
        for (size_t c = 0; c < num_keys; c++) {
            esv v = keys[i * num_keys + c];
            folded[i * num_keys + c] = (is_text[c] && v.tag != ES_NOTHING) ? es_text_casefold(v) : v;
        }
    }
    if (made_order) {
        serial_sort_ctx sctx = {items_of(items)};
        merge_sort(order, scratch, count, cmp_serial_entry, &sctx);
    }
    for (size_t c = num_keys; c > 0; c--) {
        size_t col = c - 1;
        key_sort_ctx kctx = {folded, num_keys, col, is_text[col], descending[col]};
        merge_sort(order, scratch, count, cmp_key_entry, &kctx);
    }
    esv out = es_list_room(count);
    for (size_t i = 0; i < count; i++) es_list_push(out, es_item(items, order[i]));
    free(folded);
    free(order);
    free(scratch);
    return out;
}

esv es_median(esv items) {
    size_t count = es_size(items);
    if (!count) return es_nothing();
    esv sorted = es_sort_values(items, false, false);
    size_t middle = count / 2;
    if (count % 2) return es_item(sorted, middle);
    return es_arithmetic(es_add(es_item(sorted, middle - 1), es_item(sorted, middle)), es_int(2), '/');
}

static uint64_t isqrt_u64(uint64_t n) {
    if (n < 2) return n;
    uint64_t x = (uint64_t)1 << ((64 - __builtin_clzll(n) + 1) / 2);
    for (;;) {
        uint64_t y = (x + n / x) / 2;
        if (y >= x) return x;
        x = y;
    }
}

static esv pow_u64(esv base, uint64_t exp) {
    size_t mark = es_pool_count;
    esv result = es_int(1);
    esv factor = base;
    while (exp) {
        if (exp & 1) result = es_multiply(result, factor);
        exp >>= 1;
        if (exp) factor = es_multiply(factor, factor);
        keep_two(mark, &result, &factor);
    }
    return result;
}

static size_t bit_length_esv(esv n) {
    if (n.tag == ES_NUMBER) return n.u.num == 0 ? 0 : (size_t)(64 - __builtin_clzll((uint64_t)n.u.num));
    size_t mark = es_pool_count;
    size_t lo = 63, hi = 64;
    esv cur = pow_u64(es_int(2), 64);
    while (es_compare(cur, n) <= 0) {
        lo = hi;
        hi *= 2;
        cur = keep_one(mark, es_multiply(cur, cur));
    }
    while (lo + 1 < hi) {
        size_t mid = lo + (hi - lo) / 2;
        if (es_compare(pow_u64(es_int(2), mid), n) <= 0) lo = mid;
        else hi = mid;
        es_drain(mark);
    }
    return lo + 1;
}

static esv root_esv(esv n, uint64_t k) {
    if (es_compare(n, es_int(2)) < 0) return n;
    if (k == 2 && n.tag == ES_NUMBER) return es_int((int64_t)isqrt_u64((uint64_t)n.u.num));
    size_t mark = es_pool_count;
    size_t bits = bit_length_esv(n);
    uint64_t shift = (uint64_t)((bits + k - 1) / k);
    esv x = es_keep(mark, pow_u64(es_int(2), shift));
    esv km1 = es_int((int64_t)(k - 1));
    esv kv = es_int((int64_t)k);
    for (;;) {
        esv xk1 = pow_u64(x, k - 1);
        esv y = es_floor(es_arithmetic(es_add(es_multiply(km1, x), es_floor(es_arithmetic(n, xk1, '/'))), kv, '/'));
        if (es_compare(y, x) >= 0) return x;
        x = keep_one(mark, y);
    }
}

static esv to_places_pq(esv p, esv q, uint64_t k) {
    esv rp = root_esv(p, k);
    esv rq = root_esv(q, k);
    if (es_equal(pow_u64(rp, k), p) && es_equal(pow_u64(rq, k), q)) return es_arithmetic(rp, rq, '/');
    esv scale = es_int(INT64_C(10000000000000));
    esv scale_k = pow_u64(scale, k);
    esv scaled = es_floor(es_arithmetic(es_multiply(p, scale_k), q, '/'));
    esv tenfold = root_esv(scaled, k);
    esv rounded = es_floor(es_arithmetic(es_add(tenfold, es_int(5)), es_int(10), '/'));
    return es_arithmetic(rounded, es_int(INT64_C(1000000000000)), '/');
}

static esv to_places_esv(esv value, uint64_t k) {
    if (es_is_whole(value)) {
        esv r = root_esv(value, k);
        if (es_equal(pow_u64(r, k), value)) return r;
    }
    esv scale = es_int(INT64_C(10000000000000));
    esv scale_k = pow_u64(scale, k);
    esv scaled = es_floor(es_multiply(value, scale_k));
    esv tenfold = root_esv(scaled, k);
    esv rounded = es_floor(es_arithmetic(es_add(tenfold, es_int(5)), es_int(10), '/'));
    return es_arithmetic(rounded, es_int(INT64_C(1000000000000)), '/');
}

esv es_square_root(esv value) {
    if (es_compare(value, es_int(0)) < 0) {
        esv parts[] = {es_words("A negative number, "), es_show(value, 'n'), es_words(", has no square root.")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_ROUNDING, true);
    }
    if (value.tag == ES_NUMBER) return to_places_pq(es_int(value.u.num), es_int((int64_t)value.den), 2);
    return to_places_esv(value, 2);
}

esv es_power(esv base, esv exponent) {
    bool is_zero_base = es_equal(base, es_int(0));
    if (es_is_whole(exponent)) {
        int exp_cmp = es_compare(exponent, es_int(0));
        if (is_zero_base && exp_cmp < 0)
            es_fail(es_words("Nothing raised to a negative power: that would divide by zero."), es_nothing(), ES_T_ZERO, true);
        if (exp_cmp == 0) return es_int(1);
        if (is_zero_base) return es_int(0);
        if (es_equal(base, es_int(1))) return es_int(1);
        if (es_equal(base, es_int(-1)))
            return es_int(es_is_whole(es_arithmetic(exponent, es_int(2), '/')) ? 1 : -1);
        if (exponent.tag == ES_NUMBER) {
            uint64_t abs_exp = exponent.u.num < 0 ? 0u - (uint64_t)exponent.u.num : (uint64_t)exponent.u.num;
            esv result = pow_u64(base, abs_exp);
            return exp_cmp < 0 ? es_arithmetic(es_int(1), result, '/') : result;
        }
        out_of_memory();
    }
    if (es_compare(base, es_int(0)) < 0) {
        esv parts[] = {es_words("A negative number, "), es_show(base, 'n'),
                       es_words(", can't be raised to a power that is not whole.")};
        es_fail(es_join(parts, 3), es_nothing(), ES_T_ROUNDING, true);
    }
    if (is_zero_base) {
        if (es_compare(exponent, es_int(0)) < 0)
            es_fail(es_words("Nothing raised to a negative power: that would divide by zero."), es_nothing(), ES_T_ZERO, true);
        return es_int(0);
    }
    if (exponent.tag != ES_NUMBER) out_of_memory();
    uint64_t abs_num = exponent.u.num < 0 ? 0u - (uint64_t)exponent.u.num : (uint64_t)exponent.u.num;
    uint64_t k = exponent.den;
    if (base.tag == ES_NUMBER) {
        esv bp = pow_u64(es_int(base.u.num), abs_num);
        esv bq = pow_u64(es_int((int64_t)base.den), abs_num);
        if (exponent.u.num < 0) {
            esv tmp = bp;
            bp = bq;
            bq = tmp;
        }
        return to_places_pq(bp, bq, k);
    }
    esv whole = pow_u64(base, abs_num);
    if (exponent.u.num < 0) whole = es_arithmetic(es_int(1), whole, '/');
    return to_places_esv(whole, k);
}
