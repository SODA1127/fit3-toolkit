/* SPDX-License-Identifier: Apache-2.0 */
/* apps/memo.c: short notes typed on the watch, with the keyboard of the replies (kbcore.h): Korean (Dubeolsik, Cheonjiin) and the Latin layouts the file was built with.
 *
 * The list: "+ New memo" and one card per memo (its first two lines). A tap on a card edits it; a long press arms it for deletion (red), and a second tap within 2.5 s deletes it.
 * The editor: the keyboard with Done. Done or the back gesture keeps the text; a memo emptied there is deleted.
 * Each memo is its own small file, /user/memo0.sav .. memo7.sav (8 bytes and the text, at most 248), written once when the editor closes and only if the text changed. The layout choice is
 * kept in /user/memo.kb. An installed app (.f3x): build_f3x.py puts the keyboard's font and layouts into the file (--kb-lang). */
#ifndef KB_FONT_HEADER
#define KB_FONT_HEADER "kbfont.h"                                /* written by src/watch/gen.py next to kblang.h */
#endif
#include "ui.h"
#include "kbcore.h"

#define MEMO_N 8
#define MEMO_MAX 240                                             /* bytes of one memo: 80 Korean syllables, 240 Latin letters */
#define MEMO_MAGIC 0x314d454du                                   /* "MEM1" */
#define MEMO_KB "/user/memo.kb"
#define MEMO_ROW_H 76
#define MEMO_PREVIEW 60                                          /* bytes of a memo shown on its card */
typedef struct { u32 magic; u16 len, pad; char t[MEMO_MAX]; } MemoFile;
typedef struct {
    Kb kb;
    lv_obj_t *root, *title, *list, *b_new, *ed, *row[MEMO_N], *view[MEMO_N];
    lv_timer_t *timer;
    const void *lf; u32 lfont[8];                                /* the font of the cards: the keyboard's text font (a copy, the keyboard rewrites its own) */
    i32 cur, arm; u32 arm_t; u8 lp;                              /* cur: the memo in the editor (-1: none); arm: the card armed for deletion (-1: none); lp: the press was a long one */
    u16 len[MEMO_N];
    char text[MEMO_N][MEMO_MAX + 1];
    char buf[MEMO_MAX + 4], disp[MEMO_MAX + 8], t_title[TXT_MAX];
} Memo;

static void memo_path(char *p, int i) { put(p, "/user/memo0.sav"); p[10] = (char)('0' + i); }
static void memo_load(Memo *s, int i) {
    char p[20]; memo_path(p, i); s->len[i] = 0; s->text[i][0] = 0;
    MemoFile f; i32 fd = f_open(p, "r"); if (fd < 0) return;
    u32 got = 0; while (got < sizeof f) { i32 r = f_read(fd, (u8 *)&f + got, sizeof f - got); if (r <= 0) break; got += (u32)r; }
    f_close(fd);
    if (got < 8 || f.magic != MEMO_MAGIC || f.len > MEMO_MAX || f.len > got - 8) return;      /* not ours, damaged or cut short: an empty slot */
    mcopy(s->text[i], f.t, f.len); s->text[i][f.len] = 0; s->len[i] = f.len;
}
static void memo_save(Memo *s, int i) {
    char p[20]; memo_path(p, i);
    MemoFile f; f.magic = MEMO_MAGIC; f.len = s->len[i]; f.pad = 0; mcopy(f.t, s->text[i], f.len);
    blob_save(p, &f, 8 + f.len);
}

static void memo_row(lv_event_t *e);
static void memo_new(lv_event_t *e);
static void memo_title(Memo *s) { set_txt(s->title, s->t_title, s->arm >= 0 ? "Tap again to delete" : "Memo"); }
static void memo_list(Memo *s) {
    lv_obj_clean(s->list); fill8(s->row, 0, sizeof s->row); fill8(s->view, 0, sizeof s->view);
    int nfree = 0, n = 0; for (int i = 0; i < MEMO_N; i++) if (!s->len[i]) nfree++;
    s->b_new = mk_pill(s->list, 1, 0, 254, nfree ? "+ New memo" : "8 memos: full", 0, memo_new, s);
    if (!nfree) set_bg_color(s->b_new, C_BTN_OFF);
    i32 lh = kb_lh(s->lf), vh = 2 * lh > MEMO_ROW_H - 12 ? MEMO_ROW_H - 12 : 2 * lh;
    for (int i = 0; i < MEMO_N; i++) {
        if (!s->len[i]) continue;
        lv_obj_t *c = s->row[i] = mk_box(s->list, 1, 64 + n * (MEMO_ROW_H + 8), 254, MEMO_ROW_H, 22, i == s->arm ? C_WARN : C_CARD);
        lv_obj_add_event_cb(c, memo_row, 0, s);
        lv_obj_t *v = s->view[i] = mk_box(c, 14, (MEMO_ROW_H - vh) / 2, 226, vh, 0, i == s->arm ? C_WARN : C_CARD);   /* two lines: the rest is clipped */
        lv_obj_clear_flag(v, FL_CLICKABLE);                      /* the card takes the touch */
        char t[MEMO_PREVIEW + 8]; u32 m = s->len[i];
        if (m > MEMO_PREVIEW) { m = MEMO_PREVIEW; while (m && ((u8)s->text[i][m] & 0xc0) == 0x80) m--; }
        mcopy(t, s->text[i], m); if (m < s->len[i]) put(t + m, "..."); else t[m] = 0;
        mk_text(v, 0, 0, 226, s->lf, C_WHITE, ALIGN_LEFT, t);
        n++;
    }
    if (!n) mk_text(s->list, 0, 110, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, "No memos yet");
    memo_title(s);
}
/* the armed card is red; the list is not rebuilt for it (the card being pressed must stay) */
static void memo_paint(Memo *s, int i, u16 col) { if (s->row[i]) { set_bg_color(s->row[i], col); set_bg_color(s->view[i], col); } }
static void memo_arm(Memo *s, int i) { s->arm = i; s->arm_t = lv_tick_get(); memo_paint(s, i, C_WARN); memo_title(s); }
static void memo_disarm(Memo *s) { if (s->arm < 0) return; memo_paint(s, s->arm, C_CARD); s->arm = -1; memo_title(s); }

static void memo_done(Kb *k);
static void memo_open(Memo *s, int i) {
    s->cur = i; s->ed = mk_root(s->root);
    kb_ui(&s->kb, s->ed, s->buf, s->disp, MEMO_MAX, MEMO_KB, "Done", memo_done, s);
    kb_set_text(&s->kb, s->text[i], s->len[i]);
}
/* the editor's text goes back into its memo, and to the file if it changed */
static void memo_keep(Memo *s) {
    if (s->cur < 0) return;
    int i = s->cur; u16 n = s->kb.len; int same = n == s->len[i];
    for (u16 j = 0; same && j < n; j++) same = s->buf[j] == s->text[i][j];
    if (!same) { mcopy(s->text[i], s->buf, n); s->text[i][n] = 0; s->len[i] = n; memo_save(s, i); }
}
static void memo_close(Memo *s) {
    if (!s->ed) return;
    memo_keep(s); lv_obj_del(s->ed); s->ed = 0; s->cur = -1; memo_list(s);
}
static void memo_done(Kb *k) { memo_close((Memo *)k->ud); }

static void memo_new(lv_event_t *e) {
    Memo *s = (Memo *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_CLICKED || s->ed) return;
    if (s->arm >= 0) { memo_disarm(s); return; }                 /* a tap elsewhere cancels the deletion */
    for (int i = 0; i < MEMO_N; i++) if (!s->len[i]) { motor_once(1, 1); memo_open(s, i); return; }
    motor_once(4, 1);                                            /* full */
}
static void memo_row(lv_event_t *e) {
    Memo *s = (Memo *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e); u32 code = lv_event_get_code(e);
    if (s->ed) return;
    int i = 0; while (i < MEMO_N && s->row[i] != t) i++;
    if (i == MEMO_N) return;
    if (code == EV_PRESSED) s->lp = 0;
    else if (code == EV_LONG_PRESSED) { s->lp = 1; memo_disarm(s); memo_arm(s, i); motor_once(4, 1); }
    else if (code == EV_CLICKED) {
        if (s->lp) { s->lp = 0; return; }                        /* the release after a long press is not a tap */
        if (s->arm == i) { s->arm = -1; s->len[i] = 0; s->text[i][0] = 0; memo_save(s, i); motor_once(4, 1); memo_list(s); }
        else if (s->arm >= 0) memo_disarm(s);
        else { motor_once(1, 1); memo_open(s, i); }
    }
}
static void memo_tick(lv_timer_t *t) {
    Memo *s = (Memo *)timer_user_data(t); u32 now = lv_tick_get();
    if (s->ed) kb_tick(&s->kb, now);
    if (s->arm >= 0 && now - s->arm_t > 2500) memo_disarm(s);
}

static void *memo_create(lv_obj_t *root) {
    Memo *s = (Memo *)app_malloc(sizeof(Memo)); if (!s) return 0;
    fill8(s, 0, sizeof(Memo)); s->root = root; s->cur = -1; s->arm = -1;
    for (int i = 0; i < MEMO_N; i++) memo_load(s, i);
    kb_text_font(&s->kb);
    if (s->kb.tf == s->kb.tfont) { mcopy(s->lfont, s->kb.tfont, sizeof s->lfont); s->lf = s->lfont; } else s->lf = s->kb.tf;
    s->title = mk_text(root, 0, 8, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, "");
    s->list = mk_box(root, 0, 40, SCREEN_W, SCREEN_H - 40, 0, C_BLACK); lv_obj_add_flag(s->list, FL_SCROLLABLE); lv_obj_set_scrollbar_mode(s->list, 0);
    memo_list(s);
    s->timer = lv_timer_create(memo_tick, 100, s);
    return s;
}
static int memo_back(void *st) {
    Memo *s = (Memo *)st;
    if (s->ed) { memo_close(s); return 1; }                      /* the editor closes, its text is kept */
    if (s->arm >= 0) { memo_disarm(s); return 1; }
    return 0;
}
static void memo_destroy(void *st) {
    Memo *s = (Memo *)st;
    if (s->timer) lv_timer_del(s->timer);
    s->timer = 0; memo_keep(s); app_free(s);                     /* the widgets are the host's to delete */
}
APP_EXPORT(memo, "Memo", 0, memo_create, memo_back, memo_destroy)
