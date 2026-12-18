/* SPDX-License-Identifier: Apache-2.0 */
/* Logic test of hangul.h on the PC: Dubeolsik and Cheonjiin input, finals that move on, double finals and vowels, the cycle of a Cheonjiin consonant key, and delete.
 *   gcc -O1 -fsanitize=address,undefined -Wno-int-to-pointer-cast -Wno-pointer-to-int-cast -I src/watch -o /tmp/test_hangul src/watch/test_hangul.c && /tmp/test_hangul
 * (the keyboard around it is run on the real firmware by src/emu/test_kbd.py) */
#include <stdio.h>
#include <string.h>
#include "ui.h"
#include "hangul.h"

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { printf("FAIL line %d: %s\n", __LINE__, #c); fails++; } } while (0)

/* the text as the keyboard keeps it: committed text, then the syllable being composed */
typedef struct { char done[256]; int n; Hg h, snap; int snap_n; int cji; } Ed;
static void ed_init(Ed *e, int cji) { memset(e, 0, sizeof *e); hg_reset(&e->h); e->cji = cji; }
static void ed_text(const Ed *e, char *out) { memcpy(out, e->done, e->n); int m = hg_render(&e->h, out + e->n); out[e->n + m] = 0; }
static void ed_key(Ed *e, const char *jamo) {
    Hg d; e->snap = e->h; e->snap_n = e->n;
    int r = hg_input(&e->h, hg_cp(jamo), e->cji, &d);
    if (r == 1) e->n += hg_render(&d, e->done + e->n);
}
/* a Cheonjiin consonant key pressed again: the key is replayed on the state before it with the next consonant of its group */
static void ed_again(Ed *e, const char *jamo) {
    Hg d; e->h = e->snap; e->n = e->snap_n;
    if (hg_input(&e->h, hg_cp(jamo), e->cji, &d) == 1) e->n += hg_render(&d, e->done + e->n);
}
static void ed_back(Ed *e) { if (!hg_empty(&e->h)) hg_back(&e->h, e->cji); else if (e->n) { do e->n--; while (e->n && ((unsigned char)e->done[e->n] & 0xc0) == 0x80); } }
/* types a string of jamo, one UTF-8 character per key */
static void ed_type(Ed *e, const char *s) { while (*s) { int c = (unsigned char)*s < 0x80 ? 1 : 3; char one[4] = { 0 }; memcpy(one, s, c); ed_key(e, one); s += c; } }
static int typed(int cji, const char *keys, const char *want) {
    Ed e; char t[300]; ed_init(&e, cji); ed_type(&e, keys); ed_text(&e, t);
    if (strcmp(t, want)) { printf("  %s %s -> %s, want %s\n", cji ? "CJI" : "2B", keys, t, want); return 0; }
    return 1;
}

int main(void) {
    /* ---- Dubeolsik ---- */
    CHECK(typed(0, "ㅇㅏㄴㄴㅕㅇㅎㅏㅅㅔㅇㅛ", "안녕하세요"));
    CHECK(typed(0, "ㄷㅏㄹㄱ", "닭"));                       /* double final */
    CHECK(typed(0, "ㄷㅏㄹㄱㅇㅣ", "닭이"));                 /* a consonant that does not join: the syllable is finished */
    CHECK(typed(0, "ㄷㅏㄹㄱㅣ", "달기"));                   /* a vowel after a double final takes its second half */
    CHECK(typed(0, "ㄱㅏㄹㅏ", "가라"));                     /* the final moves to the next syllable */
    CHECK(typed(0, "ㅂㅏㄹㅂㅏ", "발바"));
    CHECK(typed(0, "ㄱㅂㅅ", "ㄱㅂㅅ"));                     /* consonants alone stay jamo */
    CHECK(typed(0, "ㄲㅗㅊ", "꽃"));
    CHECK(typed(0, "ㄱㅗㅏ", "과"));
    CHECK(typed(0, "ㄱㅗㅐㄴ", "괜"));
    CHECK(typed(0, "ㅇㅜㅓㄴ", "원"));
    CHECK(typed(0, "ㅇㅡㅣ", "의"));
    CHECK(typed(0, "ㅋㅋㅋ", "ㅋㅋㅋ"));
    CHECK(typed(0, "ㅏㅏ", "ㅏㅏ"));
    CHECK(typed(0, "ㅏㄱ", "ㅏㄱ"));                         /* a vowel alone does not take a final */
    CHECK(typed(0, "ㅃㅏㄸ", "빠ㄸ"));                       /* ㄸ ㅃ ㅉ are never finals */
    CHECK(typed(0, "ㅇㅣㅆㅇㅓ", "있어"));
    CHECK(typed(0, "ㅇㅏㄴㅎㅇㅏ", "않아"));
    CHECK(typed(0, "ㄱㅏㅂㅅㅇㅣ", "값이"));
    CHECK(typed(0, "ㄱㅏㅂㅅㅣ", "갑시"));
    /* delete, jamo by jamo while composing, then whole characters */
    { Ed e; char t[64]; ed_init(&e, 0); ed_type(&e, "ㄱㅗㅏ");
      ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "고")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "ㄱ")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "")); CHECK(hg_empty(&e.h)); }
    { Ed e; char t[64]; ed_init(&e, 0); ed_type(&e, "ㄷㅏㄹㄱ"); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "달")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "다")); }
    { Ed e; char t[64]; ed_init(&e, 0); ed_type(&e, "ㅎㅏㄴㄱㅡㄹ"); ed_back(&e); ed_back(&e); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "한")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "")); }
    /* ---- Cheonjiin: ㅣ ㆍ ㅡ ---- */
    CHECK(typed(1, "ㅇㅣㆍㄴㄴㆍㆍㅣㅇ", "안녕"));
    CHECK(typed(1, "ㅎㅣㆍㄴㄱㅡㄹ", "한글"));
    CHECK(typed(1, "ㄱㅡㆍ", "구"));
    CHECK(typed(1, "ㄱㅡㆍㆍ", "규"));
    CHECK(typed(1, "ㄱㅡㆍㆍㅣ", "궈"));
    CHECK(typed(1, "ㄱㅡㆍㆍㅣㅣ", "궤"));
    CHECK(typed(1, "ㄱㅡㆍㅣ", "귀"));
    CHECK(typed(1, "ㄱㆍㅡ", "고"));
    CHECK(typed(1, "ㄱㆍㆍㅡ", "교"));
    CHECK(typed(1, "ㄱㆍㅡㅣㆍ", "과"));
    CHECK(typed(1, "ㄱㆍㅡㅣㆍㅣ", "괘"));
    CHECK(typed(1, "ㄱㆍㅡㅣ", "괴"));
    CHECK(typed(1, "ㄱㆍㅣㅣ", "게"));
    CHECK(typed(1, "ㄱㆍㆍㅣㅣ", "계"));
    CHECK(typed(1, "ㄱㅣㆍㅣ", "개"));
    CHECK(typed(1, "ㄱㅣㆍㆍㅣ", "걔"));
    CHECK(typed(1, "ㅇㅡㅣ", "의"));
    CHECK(typed(1, "ㄱㆍ", "ㄱㆍ"));                         /* a half-built vowel is shown after the consonant */
    CHECK(typed(1, "ㄱㆍㆍ", "ㄱㆍㆍ"));
    CHECK(typed(1, "ㄱㆍㆍㆍ", "ㄱㆍ"));                     /* ᆢ + ㆍ goes back to ㆍ */
    CHECK(typed(1, "ㄱㅣㆍㄹㆍ", "가ㄹㆍ"));                 /* a stroke after a final: the final starts the next syllable */
    CHECK(typed(1, "ㄱㅣㆍㄹㆍㅣ", "가러"));
    CHECK(typed(1, "ㄱㅣㆍㄹㅣ", "가리"));
    /* a consonant key pressed again: ㄱ -> ㅋ -> ㄲ, replayed on the state before the first press */
    { Ed e; char t[64]; ed_init(&e, 1); ed_type(&e, "ㄱㅣㆍ"); ed_key(&e, "ㄱ"); ed_text(&e, t); CHECK(!strcmp(t, "각"));
      ed_again(&e, "ㅋ"); ed_text(&e, t); CHECK(!strcmp(t, "갘")); ed_again(&e, "ㄲ"); ed_text(&e, t); CHECK(!strcmp(t, "갂")); ed_again(&e, "ㄱ"); ed_text(&e, t); CHECK(!strcmp(t, "각")); }
    { Ed e; char t[64]; ed_init(&e, 1); ed_type(&e, "ㄷㅣㆍㄴ"); ed_key(&e, "ㄷ"); ed_text(&e, t); CHECK(!strcmp(t, "단ㄷ"));
      ed_again(&e, "ㅌ"); ed_text(&e, t); CHECK(!strcmp(t, "단ㅌ")); ed_again(&e, "ㄸ"); ed_text(&e, t); CHECK(!strcmp(t, "단ㄸ")); }
    { Ed e; char t[64]; ed_init(&e, 1); ed_type(&e, "ㅇㅣㆍ"); ed_key(&e, "ㄴ"); ed_again(&e, "ㄹ"); ed_text(&e, t); CHECK(!strcmp(t, "알")); ed_key(&e, "ㄱ"); ed_text(&e, t); CHECK(!strcmp(t, "앍")); }
    /* delete in Cheonjiin: the last stroke of the vowel goes */
    { Ed e; char t[64]; ed_init(&e, 1); ed_type(&e, "ㄱㅡㆍㆍ"); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "구")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "그")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "ㄱ")); }
    { Ed e; char t[64]; ed_init(&e, 1); ed_type(&e, "ㄱㆍㆍ"); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "ㄱㆍ")); ed_back(&e); ed_text(&e, t); CHECK(!strcmp(t, "ㄱ")); }
    /* ---- the pieces ---- */
    { u8 ix; CHECK(hg_kind(0x3131, &ix) == 1 && ix == 0); CHECK(hg_kind(0x3133, &ix) == 0); CHECK(hg_kind(0x3163, &ix) == 2 && ix == 20); CHECK(hg_kind(HG_ARAEA, &ix) == 2 && ix == HG_DOT); CHECK(hg_kind('a', &ix) == 0); }
    { Hg h, d; hg_reset(&h); CHECK(hg_input(&h, 'a', 0, &d) == -1 && hg_empty(&h)); }
    CHECK(hg_cp("a") == 'a' && hg_cp("ą") == 0x105 && hg_cp("가") == 0xac00 && hg_cp("ㅎ") == 0x314e);
    { Hg h = { 18, 20, 27 }; char o[16]; CHECK(hg_render(&h, o) == 3 && !memcmp(o, "힣", 3)); }        /* the last syllable, U+D7A3 */
    { int all = 1; for (int c = 0; c < 19; c++) for (int v = 0; v < 21; v++) for (int j = 0; j < 28; j++) {       /* every syllable can be typed in Dubeolsik from its jamo */
        Ed e; char t[16], want[4]; ed_init(&e, 0); char k[4] = { 0 };
        hg_utf8(0x3131 + HG_CHO2C[c], k); ed_key(&e, k); hg_utf8(0x314f + v, k);
        for (int i = 0; i < 7; i++) if (HG_VV[i][2] == v) { hg_utf8(0x314f + HG_VV[i][0], k); ed_key(&e, k); hg_utf8(0x314f + HG_VV[i][1], k); }
        ed_key(&e, k);
        if (j) { int dbl = 0; for (int i = 0; i < 11; i++) if (HG_JJ[i][2] == j) { hg_utf8(0x3131 + HG_JONG2C[HG_JJ[i][0]], k); ed_key(&e, k); hg_utf8(0x3131 + HG_JJ[i][1], k); ed_key(&e, k); dbl = 1; }
                 if (!dbl) { hg_utf8(0x3131 + HG_JONG2C[j], k); ed_key(&e, k); } }
        ed_text(&e, t); want[hg_utf8(0xac00 + (c * 21 + v) * 28 + j, want)] = 0;
        if (strcmp(t, want)) { if (all) printf("  first mismatch: %s, want %s\n", t, want); all = 0; } }
      CHECK(all); }
    printf("%d checks, %d failed\n", checks, fails);
    return fails != 0;
}
