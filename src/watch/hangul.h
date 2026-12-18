/* SPDX-License-Identifier: Apache-2.0 */
/* hangul.h: composing Hangul syllables from jamo, for the reply keyboard (kbd.c; docs/replies.md). Freestanding like the rest of the watch code: no libc, no static data, const tables only.
 *
 * The syllable being composed is kept as its three parts (Hg: initial, medial, final). The keyboard keeps the text before it as committed text and writes the rendered syllable after it,
 * so every key rewrites only the tail. hg_input() takes one jamo (a Unicode compatibility jamo U+3131..U+3163, or U+318D, the arae-a stroke of Cheonjiin) and returns 1 when the
 * syllable that was being composed is finished: it is then in *done and must be committed before the new state.
 *
 *   Dubeolsik (two-set, QWERTY):  final consonants move to the next syllable (갈 + ㅏ = 가라), double finals (ㄳ ㄵ ㄶ ㄺ ...), compound vowels (ㅘ ㅙ ㅚ ㅝ ㅞ ㅟ ㅢ).
 *   Cheonjiin (the 3 x 4 pad):    vowels are built from three strokes, ㅣ ㆍ ㅡ (ㅣ+ㆍ = ㅏ, ㆍ+ㅣ = ㅓ, ㆍ+ㆍ = ᆢ, ㅡ+ㆍ = ㅜ, ...); the half-built vowels ㆍ and ᆢ are shown as one or two
 *                                 U+318D after the consonant. The consonants (ㄱ ㅋ ㄲ on one key) are cycled by the keyboard, which replays the key on the state before it (hg_input on a copy).
 * hg_back() removes the last jamo of the syllable being composed (과 -> 고 -> ㄱ). */
#ifndef F3_HANGUL_H
#define F3_HANGUL_H

typedef struct { u8 cho, jung, jong; } Hg;                       /* cho 0..18 or HG_NONE; jung 0..20, HG_DOT (ㆍ), HG_DOT2 (ᆢ) or HG_NONE; jong 0 (none) .. 27 */
#define HG_NONE 0xff
#define HG_DOT  21
#define HG_DOT2 22
#define HG_ARAEA 0x318d                                          /* ㆍ: the Cheonjiin stroke and how a half-built vowel is shown */
#define HG_I 20                                                  /* ㅣ */
#define HG_EU 18                                                 /* ㅡ */

/* compatibility consonant (U+3131 + index, 0..29) -> initial (0..18) / final (1..27), HG_NONE / 0 where there is none */
static const u8 HG_C2CHO[30] = { 0, 1, HG_NONE, 2, HG_NONE, HG_NONE, 3, 4, 5, HG_NONE, HG_NONE, HG_NONE, HG_NONE, HG_NONE, HG_NONE, HG_NONE, 6, 7, 8, HG_NONE, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18 };
static const u8 HG_C2JONG[30] = { 1, 2, 3, 4, 5, 6, 7, 0, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 0, 18, 19, 20, 21, 22, 0, 23, 24, 25, 26, 27 };
static const u8 HG_CHO2C[19] = { 0, 1, 3, 6, 7, 8, 16, 17, 18, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29 };
static const u8 HG_JONG2C[28] = { HG_NONE, 0, 1, 2, 3, 4, 5, 6, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 19, 20, 21, 22, 23, 25, 26, 27, 28, 29 };
/* {final, consonant, double final}: ㄱㅅ ㄴㅈ ㄴㅎ ㄹㄱ ㄹㅁ ㄹㅂ ㄹㅅ ㄹㅌ ㄹㅍ ㄹㅎ ㅂㅅ */
static const u8 HG_JJ[11][3] = { { 1, 20, 3 }, { 4, 23, 5 }, { 4, 29, 6 }, { 8, 0, 9 }, { 8, 16, 10 }, { 8, 17, 11 }, { 8, 20, 12 }, { 8, 27, 13 }, { 8, 28, 14 }, { 8, 29, 15 }, { 17, 20, 18 } };
/* {vowel, vowel, compound} of the two-set layout: ㅗㅏ ㅗㅐ ㅗㅣ ㅜㅓ ㅜㅔ ㅜㅣ ㅡㅣ */
static const u8 HG_VV[7][3] = { { 8, 0, 9 }, { 8, 1, 10 }, { 8, 20, 11 }, { 13, 4, 14 }, { 13, 5, 15 }, { 13, 20, 16 }, { 18, 20, 19 } };
/* {vowel so far, stroke, vowel} of Cheonjiin (strokes: ㅣ 20, ㅡ 18, ㆍ HG_DOT) */
static const u8 HG_CJ[21][3] = {
    { HG_I, HG_DOT, 0 }, { 0, HG_DOT, 2 }, { 0, HG_I, 1 }, { 2, HG_I, 3 },                       /* ㅏ ㅑ ㅐ ㅒ */
    { HG_DOT, HG_DOT, HG_DOT2 }, { HG_DOT, HG_I, 4 }, { HG_DOT2, HG_I, 6 }, { 4, HG_I, 5 }, { 6, HG_I, 7 },   /* ᆢ ㅓ ㅕ ㅔ ㅖ */
    { HG_DOT, HG_EU, 8 }, { HG_DOT2, HG_EU, 12 }, { 8, HG_I, 11 }, { 11, HG_DOT, 9 }, { 9, HG_I, 10 },        /* ㅗ ㅛ ㅚ ㅘ ㅙ */
    { HG_EU, HG_DOT, 13 }, { 13, HG_DOT, 17 }, { 13, HG_I, 16 }, { 17, HG_I, 14 }, { 14, HG_I, 15 },          /* ㅜ ㅠ ㅟ ㅝ ㅞ */
    { HG_EU, HG_I, 19 }, { HG_DOT2, HG_DOT, HG_DOT },                                                       /* ㅢ, and ᆢ + ㆍ goes back to ㆍ */
};

static void hg_reset(Hg *h) { h->cho = HG_NONE; h->jung = HG_NONE; h->jong = 0; }
static int hg_empty(const Hg *h) { return h->cho == HG_NONE && h->jung == HG_NONE; }
/* the jamo kinds: 1 = consonant (index in *ix, 0..29), 2 = vowel or stroke (index in *ix, 0..20 or HG_DOT), 0 = not a jamo */
static int hg_kind(u32 cp, u8 *ix) {
    if (cp >= 0x3131 && cp <= 0x314e) { *ix = (u8)(cp - 0x3131); return HG_C2CHO[*ix] == HG_NONE ? 0 : 1; }   /* double finals (ㄳ ...) are never typed alone */
    if (cp >= 0x314f && cp <= 0x3163) { *ix = (u8)(cp - 0x314f); return 2; }
    if (cp == HG_ARAEA) { *ix = HG_DOT; return 2; }
    return 0;
}
static u8 hg_vowel(u8 cur, u8 add, int cji) {
    if (cji) { for (int i = 0; i < 21; i++) if (HG_CJ[i][0] == cur && HG_CJ[i][1] == add) return HG_CJ[i][2]; }
    else for (int i = 0; i < 7; i++) if (HG_VV[i][0] == cur && HG_VV[i][1] == add) return HG_VV[i][2];
    return HG_NONE;
}
/* one jamo into the syllable; 1: the old syllable is finished and is in *done (commit it first). Returns -1 for something that is not a jamo (the caller commits and inserts it as text) */
static int hg_input(Hg *h, u32 cp, int cji, Hg *done) {
    u8 ix; int kind = hg_kind(cp, &ix);
    if (!kind) return -1;
    if (kind == 1) {
        u8 cho = HG_C2CHO[ix];
        if (hg_empty(h)) { h->cho = cho; return 0; }
        if (h->cho != HG_NONE && h->jung < HG_DOT) {             /* a syllable with a vowel: the consonant may be its final, or join its final */
            if (!h->jong && HG_C2JONG[ix]) { h->jong = HG_C2JONG[ix]; return 0; }
            if (h->jong) for (int i = 0; i < 11; i++) if (HG_JJ[i][0] == h->jong && HG_JJ[i][1] == ix) { h->jong = HG_JJ[i][2]; return 0; }
        }
        *done = *h; hg_reset(h); h->cho = cho; return 1;
    }
    if (hg_empty(h)) { h->jung = ix; return 0; }
    if (h->jong) {                                               /* a vowel after a final: the final (or the second half of a double one) starts the next syllable */
        u8 first = 0, moved = HG_JONG2C[h->jong];
        for (int i = 0; i < 11; i++) if (HG_JJ[i][2] == h->jong) { first = HG_JJ[i][0]; moved = HG_JJ[i][1]; }
        *done = *h; done->jong = first; hg_reset(h); h->cho = HG_C2CHO[moved]; h->jung = ix; return 1;
    }
    if (h->jung == HG_NONE) { h->jung = ix; return 0; }
    u8 v = hg_vowel(h->jung, ix, cji);
    if (v != HG_NONE) { h->jung = v; return 0; }
    *done = *h; hg_reset(h); h->jung = ix; return 1;
}
/* removes the last jamo: the final (a double one loses its second half), then the vowel (a compound one, or one made of strokes, loses its last part), then the initial */
static void hg_back(Hg *h, int cji) {
    if (h->jong) { u8 f = 0; for (int i = 0; i < 11; i++) if (HG_JJ[i][2] == h->jong) f = HG_JJ[i][0]; h->jong = f; return; }
    if (h->jung != HG_NONE) {
        u8 prev = HG_NONE;
        if (cji) { if (h->jung != HG_DOT) for (int i = 0; i < 21; i++) if (HG_CJ[i][2] == h->jung) { prev = HG_CJ[i][0]; break; } }
        else for (int i = 0; i < 7; i++) if (HG_VV[i][2] == h->jung) prev = HG_VV[i][0];
        h->jung = prev; return;
    }
    h->cho = HG_NONE;
}
static int hg_utf8(u32 cp, char *o) { o[0] = (char)(0xe0 | (cp >> 12)); o[1] = (char)(0x80 | ((cp >> 6) & 0x3f)); o[2] = (char)(0x80 | (cp & 0x3f)); return 3; }
/* the syllable as UTF-8 (at most 9 bytes, not terminated); returns the length */
static int hg_render(const Hg *h, char *o) {
    int n = 0;
    if (h->cho != HG_NONE && h->jung < HG_DOT) return hg_utf8(0xac00 + ((u32)h->cho * 21 + h->jung) * 28 + h->jong, o);
    if (h->cho != HG_NONE) n += hg_utf8(0x3131 + HG_CHO2C[h->cho], o);
    if (h->jung < HG_DOT) n += hg_utf8(0x314f + h->jung, o + n);
    else if (h->jung != HG_NONE) { n += hg_utf8(HG_ARAEA, o + n); if (h->jung == HG_DOT2) n += hg_utf8(HG_ARAEA, o + n); }
    return n;
}
/* the code point of the UTF-8 character at s (1 to 3 bytes; the keyboard types nothing longer) */
static u32 hg_cp(const char *s) {
    u8 c = (u8)s[0];
    if (c < 0x80) return c;
    if ((c >> 5) == 6) return ((u32)(c & 0x1f) << 6) | ((u8)s[1] & 0x3f);
    return ((u32)(c & 0x0f) << 12) | ((u32)((u8)s[1] & 0x3f) << 6) | ((u8)s[2] & 0x3f);
}
#endif
