/* SPDX-License-Identifier: Apache-2.0 */
/* apps/docs.c: documents shared to the phone app (Markdown, text, the text of a PDF), read on the watch (the files: ../docs.h; the phone side: the Android app's Docs).
 *
 * The list: one card per document, newest first: its title, its kind and size, how far it was read. A tap opens it at that place: one page of about 1.2 kB (scrolled
 * with a finger), then "<" and ">" for the pages before and after, and where in the document the page is. The place in each document is kept in /user/docs.pos.
 * The app reads the header of docs.bin every 3 s and redraws the list when the phone wrote a new one. Text: the keyboard's text font, so Korean and the firmware's emoji
 * show ("kbcore.h"; the keyboard itself is not used). */
#ifndef KB_FONT_HEADER
#define KB_FONT_HEADER "kbfont.h"
#endif
#include "ui.h"
#include "kbcore.h"
#include "docs.h"

#define DOCS_POLL 3000
#define DOCS_POS "/user/docs.pos"
#define PAGE 1200u                                               /* bytes of text a page shows at most */
#define MAXP 96                                                  /* page starts kept going back: 96 pages of a 64 kB document */
#define lv_label_set_long_mode(o, m) F(0x2c28eb48, void, (lv_obj_t *, u32))(o, m)
#define lv_obj_get_height(o)        F(0x2c277d90, i32, (lv_obj_t *))(o)
#define LONG_DOT 1
#define C_DOC 0x0b8f                                             /* the kind's mark: teal */

typedef struct { u32 size, off; } DocPos;                        /* a slot's place, for the document of that size */
typedef struct {
    Kb kb;
    lv_obj_t *root, *title, *page, *row[DX_MAX], *prev, *next;
    lv_timer_t *timer;
    const void *lf; u32 lfont[8];
    u8 idx[DX_IDX_MAX]; u32 idx_n, seq, poll_t; int docs;        /* docs.bin as last read (docs < 0: none or damaged) */
    i32 cur; DxDoc d;                                            /* the open document (-1: the list) */
    u32 starts[MAXP], np, off, end;                              /* the open page: the starts of the pages before it (back), its own start and end */
    DocPos pos[DX_MAX];
    u8 buf[PAGE + 8]; char t_title[TXT_MAX];
} Docs;

static u32 docs_read(const char *path, u8 *b, u32 cap) {
    i32 fd = f_open(path, "r"); if (fd < 0) return 0;
    u32 got = 0; while (got < cap) { i32 r = f_read(fd, b + got, cap - got); if (r <= 0) break; got += (u32)r; }
    f_close(fd); return got;
}
/* n bytes of a document from `off` (there is no seek: the bytes before are read and dropped) */
static u32 docs_read_at(u32 slot, u32 off, u8 *b, u32 n) {
    char p[20]; dx_path(p, slot); i32 fd = f_open(p, "r"); if (fd < 0) return 0;
    while (off) { u32 k = off < n ? off : n; i32 r = f_read(fd, b, k); if (r <= 0) { f_close(fd); return 0; } off -= (u32)r; }
    u32 got = 0; while (got < n) { i32 r = f_read(fd, b + got, n - got); if (r <= 0) break; got += (u32)r; }
    f_close(fd); return got;
}
static int docs_load(Docs *s) {                                  /* 1 when the list must change */
    u8 h[16]; if (docs_read(DX_IDX, h, 16) < 16 || dx_u32(h) != DX_MAGIC) { if (s->docs != -1) { s->docs = -1; return 1; } return 0; }
    if (s->docs >= 0 && dx_u32(h + 4) == s->seq) return 0;
    u32 n = dx_u16(h + 10); if (n > DX_IDX_MAX || n < 16) return 0;
    u32 got = docs_read(DX_IDX, s->idx, n); int k = got == n ? dx_check(s->idx, n) : -1;
    if (k < 0) return 0;                                         /* caught half written: the last good list stays, read again at the next poll */
    s->idx_n = n; s->docs = k; s->seq = dx_u32(s->idx + 4); return 1;
}
static u32 docs_pos(Docs *s, const DxDoc *d) { DocPos *p = &s->pos[d->slot]; return p->size == d->size && p->off < d->size ? p->off : 0; }
static void docs_pos_save(Docs *s) { blob_save(DOCS_POS, s->pos, sizeof s->pos); }

static void docs_open_cb(lv_event_t *e);
static void docs_turn_cb(lv_event_t *e);

static void docs_list(Docs *s) {
    lv_obj_clean(s->page); fill8(s->row, 0, sizeof s->row); s->cur = -1; s->prev = s->next = 0;
    lv_label_set_text(s->title, "Docs"); set_text_font(s->title, FT_SMALL);
    if (s->docs <= 0) {
        mk_text(s->page, 0, 90, SCREEN_W, FT_SMALL, C_WHITE, ALIGN_CENTER, "No documents");
        mk_text(s->page, 10, 130, SCREEN_W - 20, FT_SMALL, C_MUTED, ALIGN_CENTER, "On the phone: Share a file, then Fit3 Toolkit");
        return;
    }
    i32 lh = kb_lh(s->lf), rh = lh + 50, y = 0;
    for (int i = 0; i < s->docs; i++) {
        DxDoc d; dx_doc(s->idx, (u32)i, &d);
        lv_obj_t *c = s->row[i] = mk_box(s->page, 1, y, 254, rh, 20, C_CARD); lv_obj_add_event_cb(c, docs_open_cb, 0, s);
        char t[80]; u32 n = d.tlen > 70 ? 70 : d.tlen; while (n < d.tlen && n && ((u8)d.title[n] & 0xc0) == 0x80) n--;
        mcopy(t, d.title, n); t[n] = 0;
        lv_obj_t *l = mk_text(c, 14, 10, 226, s->lf, C_WHITE, ALIGN_LEFT, t); lv_label_set_long_mode(l, LONG_DOT); lv_obj_set_size(l, 226, lh);
        char m[40], *p = put(m, d.kind == 2 ? "PDF" : d.kind == 1 ? "Markdown" : "Text"); p = put(p, "  ");
        u32 kb = (d.size + 1023) / 1024; p = putn(p, kb ? kb : 1, 1); p = put(p, " kB");
        u32 at = docs_pos(s, &d); if (at) { p = put(p, "  "); p = putn(p, at / (d.size / 100 + 1), 1); p = put(p, "%"); }
        mk_text(c, 14, 14 + lh, 226, FT_SMALL, C_MUTED, ALIGN_LEFT, m);
        y += rh + 8;
    }
}
/* the page at `off` of the open document: its text, then the turns and where it is */
static void docs_page(Docs *s) {
    lv_obj_clean(s->page); s->prev = s->next = 0;
    u32 got = docs_read_at(s->d.slot, s->off, s->buf, PAGE + 4);
    s->end = s->off + dx_next(s->buf, got, PAGE);
    if (s->end == s->off) s->end = s->off + got;                 /* nothing to cut at: the rest */
    u32 n = s->end - s->off; s->buf[n] = 0;
    for (u32 i = 0; i < n; i++) if (s->buf[i] == '\r' || s->buf[i] == '\t') s->buf[i] = ' ';
    lv_obj_t *l = mk_text(s->page, 10, 4, SCREEN_W - 20, s->lf, C_WHITE, ALIGN_LEFT, n ? (const char *)s->buf : "(empty)");
    lv_obj_update_layout(l); i32 y = 4 + lv_obj_get_height(l) + 14;
    char m[24], *p = putn(m, s->d.size ? (s->end >= s->d.size ? 100 : s->end / (s->d.size / 100 + 1)) : 100, 1); put(p, "%");
    mk_text(s->page, 0, y + 14, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, m);
    if (s->off) s->prev = mk_pill(s->page, 10, y, 76, "<", 0, docs_turn_cb, s);
    if (s->end < s->d.size) s->next = mk_pill(s->page, SCREEN_W - 86, y, 76, ">", 0, docs_turn_cb, s);
    mk_box(s->page, 0, y + 70, 10, 10, 0, C_BLACK);              /* room under the turns */
    lv_obj_scroll_to_y(s->page, 0, 0);
    s->pos[s->d.slot].size = s->d.size; s->pos[s->d.slot].off = s->off; docs_pos_save(s);
}
static void docs_open(Docs *s, int i) {
    dx_doc(s->idx, (u32)i, &s->d); s->cur = i; s->np = 0;
    char t[80]; u32 n = s->d.tlen > 70 ? 70 : s->d.tlen; while (n < s->d.tlen && n && ((u8)s->d.title[n] & 0xc0) == 0x80) n--;
    mcopy(t, s->d.title, n); t[n] = 0; lv_label_set_text(s->title, t); set_text_font(s->title, s->lf);
    s->off = docs_pos(s, &s->d);
    if (s->off) {                                                /* back at the place it was read to: the pages before it found again, for "<" */
        u32 o = 0; while (o < s->off && s->np < MAXP) { s->starts[s->np++] = o; u32 g = docs_read_at(s->d.slot, o, s->buf, PAGE + 4); u32 e = o + dx_next(s->buf, g, PAGE); if (e <= o) break; o = e; }
        if (o != s->off) { s->np = 0; s->off = 0; }               /* the pages fall elsewhere now: from the start */
    }
    docs_page(s);
}
static void docs_open_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    for (int i = 0; i < DX_MAX; i++) if (s->row[i] == t) { motor_once(1, 1); docs_open(s, i); return; }
}
static void docs_turn_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || s->cur < 0) return;
    if (t == s->next && s->end < s->d.size) { if (s->np < MAXP) s->starts[s->np++] = s->off; else { for (u32 i = 1; i < MAXP; i++) s->starts[i - 1] = s->starts[i]; s->starts[MAXP - 1] = s->off; } s->off = s->end; }
    else if (t == s->prev && s->off) s->off = s->np ? s->starts[--s->np] : 0;
    else return;
    motor_once(1, 1); docs_page(s);
}
static void docs_tick(lv_timer_t *t) {
    Docs *s = (Docs *)timer_user_data(t); u32 now = lv_tick_get();
    if (now - s->poll_t < DOCS_POLL) return;
    s->poll_t = now;
    if (docs_load(s) && s->cur < 0) docs_list(s);               /* the reader stays: the document open is never one the phone rewrites */
}

static void *docs_create(lv_obj_t *root) {
    Docs *s = (Docs *)app_malloc(sizeof(Docs)); if (!s) return 0;
    fill8(s, 0, sizeof(Docs)); s->root = root; s->cur = -1; s->docs = -1;
    if (docs_read(DOCS_POS, (u8 *)s->pos, sizeof s->pos) != sizeof s->pos) fill8(s->pos, 0, sizeof s->pos);
    kb_text_font(&s->kb);
    if (s->kb.tf == s->kb.tfont) { mcopy(s->lfont, s->kb.tfont, sizeof s->lfont); s->lf = s->lfont; } else s->lf = s->kb.tf;
    s->title = mk_text(root, 16, 8, SCREEN_W - 32, FT_SMALL, C_MUTED, ALIGN_CENTER, "Docs"); lv_label_set_long_mode(s->title, LONG_DOT);
    s->page = mk_box(root, 0, 44, SCREEN_W, SCREEN_H - 44, 0, C_BLACK); lv_obj_add_flag(s->page, FL_SCROLLABLE); lv_obj_set_scrollbar_mode(s->page, 0);
    docs_load(s); docs_list(s);
    s->poll_t = lv_tick_get(); s->timer = lv_timer_create(docs_tick, 200, s);
    return s;
}
static int docs_back(void *st) {
    Docs *s = (Docs *)st;
    if (s->cur >= 0) { docs_load(s); docs_list(s); return 1; }
    return 0;
}
static void docs_destroy(void *st) { Docs *s = (Docs *)st; if (s->timer) lv_timer_del(s->timer); s->timer = 0; app_free(s); }
APP_EXPORT(docs, "Docs", 0, docs_create, docs_back, docs_destroy)
