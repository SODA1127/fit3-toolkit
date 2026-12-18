/* SPDX-License-Identifier: Apache-2.0 */
/* apps/docs.c: documents shared to the phone app (Markdown, text, the text of a PDF), read on the watch (the files: ../docs.h; the phone side: the Android app's Docs).
 *
 * The list: one card per document, newest first: its title, its kind and size, how far it was read. A tap opens it at that place: one page, as much text as fits the
 * screen (no scrolling: a long label redraws slowly), a tap on the right half for the next page and on the left half for the one before, and where in the document it is.
 * The place in each document is kept in /user/docs.pos.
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
    lv_obj_t *root, *title, *page, *row[DX_MAX], *prev, *next, *iv; int pimg;     /* iv: the image open over the page; pimg: the first image the page marks */
    u8 *ibuf; Icon dsc[32]; u32 di; int lp;                      /* dsc: a new one for each image shown (LVGL may keep an image's colours and size by its address) */                                  /* lp: a long press turned the page, the click after it does not */
    int inum, zoomed, hasz; u32 zw, zh, zx, zy; lv_obj_t *zone[9];   /* the image open: its number, zoomed in, its zoom image's size and the part shown */
    lv_timer_t *timer;
    const void *lf; u32 lfont[8];
    u8 idx[DX_IDX_MAX]; u32 idx_n, seq, poll_t; int docs;        /* docs.bin as last read (docs < 0: none or damaged) */
    i32 cur; DxDoc d;                                            /* the open document (-1: the list) */
    u32 starts[MAXP], np, off, end, bpp;                         /* the open page: the starts of the pages seen before it (back), its own start and end; bpp: bytes a page holds */
    DocPos pos[DX_MAX];
    u8 buf[PAGE + 8]; char t_title[TXT_MAX];
} Docs;

static int memeq8(const u8 *a, const char *b, u32 n) { while (n--) if (*a++ != (u8)*b++) return 0; return 1; }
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
static void docs_img_cb(lv_event_t *e);
/* the number n of the first line "[image n" in the n bytes at b, 0 when none */
static int docs_marker(const u8 *b, u32 n) {
    for (u32 i = 0; i + 8 < n; i++) if ((i == 0 || b[i - 1] == '\n') && b[i] == '[' && memeq8(b + i + 1, "image ", 6)) {
        int v = 0; u32 k = i + 7; while (k < n && b[k] >= '0' && b[k] <= '9' && v < 100) v = v * 10 + (b[k++] - '0');
        if (v) return v;
    }
    return 0;
}

static void docs_list(Docs *s) {
    lv_obj_clean(s->page); lv_obj_add_flag(s->page, FL_SCROLLABLE); fill8(s->row, 0, sizeof s->row); s->cur = -1; s->prev = s->next = 0;
    lv_label_set_text(s->title, "Docs"); set_text_font(s->title, FT_SMALL);
    if (s->docs <= 0) {
        mk_text(s->page, 0, 90, SCREEN_W, FT_SMALL, C_WHITE, ALIGN_CENTER, "No documents");
        mk_text(s->page, 10, 130, SCREEN_W - 20, FT_SMALL, C_MUTED, ALIGN_CENTER, "On the phone: Share a file, then Fit3 Toolkit");
        return;
    }
    /* a card: the title (at most two lines, measured: the Korean font's lines are taller than its nominal height), the kind and size under it, the card as tall as both */
    lv_obj_t *pr = mk_text(s->page, 0, 0, 226, s->lf, C_WHITE, ALIGN_LEFT, "가A"); lv_obj_update_layout(pr); i32 lh = lv_obj_get_height(pr); lv_obj_del(pr);
    if (lh <= 0) lh = kb_lh(s->lf);
    i32 y = 0;
    for (int i = 0; i < s->docs; i++) {
        DxDoc d; dx_doc(s->idx, (u32)i, &d);
        lv_obj_t *c = s->row[i] = mk_box(s->page, 1, y, 254, 80, 20, C_CARD); lv_obj_add_event_cb(c, docs_open_cb, 0, s);
        char t[80]; u32 n = d.tlen > 70 ? 70 : d.tlen; while (n < d.tlen && n && ((u8)d.title[n] & 0xc0) == 0x80) n--;
        mcopy(t, d.title, n); t[n] = 0;
        lv_obj_t *l = mk_text(c, 14, 10, 226, s->lf, C_WHITE, ALIGN_LEFT, t); lv_obj_update_layout(l);
        i32 th = lv_obj_get_height(l); if (th <= 0) th = lh;
        if (th > 2 * lh) { lv_label_set_long_mode(l, LONG_DOT); lv_obj_set_size(l, 226, 2 * lh); th = 2 * lh; }
        char m[40], *p = put(m, d.kind == 2 ? "PDF" : d.kind == 1 ? "Markdown" : "Text"); if (d.nimg) p = put(p, "+img"); p = put(p, "  ");
        u32 kb = (d.size + 1023) / 1024; p = putn(p, kb ? kb : 1, 1); p = put(p, " kB");
        u32 at = docs_pos(s, &d); if (at) { p = put(p, "  "); p = putn(p, at / (d.size / 100 + 1), 1); p = put(p, "%"); }
        lv_obj_t *ml = mk_text(c, 14, 10 + th + 4, 226, FT_SMALL, C_MUTED, ALIGN_LEFT, m); lv_obj_update_layout(ml);
        i32 mh = lv_obj_get_height(ml), ch = 10 + th + 4 + (mh > 0 ? mh : 26) + 12;
        lv_obj_set_size(c, 254, ch);
        y += ch + 8;
    }
}
#define TEXT_H (SCREEN_H - 44 - 58)                              /* the text's room: no scrolling, a page is what fits */
/* a cut at or before n: the last line break or space of its last quarter, else a character's start */
static u32 docs_cut(const u8 *b, u32 n) {
    for (u32 i = n; i > n - n / 4; i--) if (b[i - 1] == '\n' || b[i - 1] == ' ') return i;
    while (n && (b[n] & 0xc0) == 0x80) n--;
    return n;
}
/* the end of the page at `off`: about s->bpp bytes (what a page holds, measured once when the document opens), made smaller only when the label would not fit TEXT_H.
 * Each try is a layout of the label, and a layout of Korean text is slow on the watch (each glyph goes through the font chain): one, at most three. The text is left in s->buf */
static u32 docs_fit(Docs *s, lv_obj_t *l, u32 off, u32 *shown) {
    u32 want = s->bpp < PAGE ? s->bpp : PAGE, got = docs_read_at(s->d.slot, off, s->buf, want + 4), n = got > want ? docs_cut(s->buf, want) : got;
    for (u32 i = 0; i < got; i++) if (s->buf[i] == '\r' || s->buf[i] == '\t') s->buf[i] = ' ';
    if (!n && got) n = got > want ? want : got;
    for (int tries = 0; n; tries++) {
        u8 c = s->buf[n]; s->buf[n] = 0; lv_label_set_text(l, (const char *)s->buf); s->buf[n] = c; lv_obj_update_layout(l);
        i32 h = lv_obj_get_height(l); if (h <= TEXT_H || tries >= 2) break;
        u32 m = (u32)((n * (u32)TEXT_H) / (u32)h) * 9 / 10; if (m >= n) m = n - 1;
        u32 k = docs_cut(s->buf, m); n = k ? k : m;
    }
    *shown = n; return off + n;
}
/* what a page holds: a sample of the document's start laid out once, scaled to TEXT_H, a little less */
static void docs_measure(Docs *s, lv_obj_t *l) {
    u32 got = docs_read_at(s->d.slot, 0, s->buf, 400), n = got >= 400 ? docs_cut(s->buf, 396) : got;
    s->bpp = 600; if (n < 40) return;
    s->buf[n] = 0; lv_label_set_text(l, (const char *)s->buf); lv_obj_update_layout(l);
    i32 h = lv_obj_get_height(l); if (h <= 0) return;
    u32 b = (u32)((n * (u32)TEXT_H) / (u32)h) * 9 / 10;
    s->bpp = b < 120 ? 120 : b > PAGE ? PAGE : b;
}
/* the page at `off` of the open document: the text that fits the screen; a tap on the right half turns on, on the left half back */
static void docs_page(Docs *s) {
    lv_obj_clean(s->page); lv_obj_clear_flag(s->page, FL_SCROLLABLE); lv_obj_scroll_to_y(s->page, 0, 0);
    lv_obj_t *l = mk_text(s->page, 10, 4, SCREEN_W - 20, s->lf, C_WHITE, ALIGN_LEFT, "");
    if (!s->bpp) docs_measure(s, l);
    u32 n; s->end = docs_fit(s, l, s->off, &n);
    if (!n) lv_label_set_text(l, "(empty)");
    char m[24], *p = putn(m, s->d.size ? (s->end >= s->d.size ? 100 : s->end / (s->d.size / 100 + 1)) : 100, 1); put(p, "%");
    i32 y = TEXT_H + 12;
    s->pimg = docs_marker(s->buf, n); if (s->pimg > s->d.nimg) s->pimg = 0;
    if (!s->pimg) mk_text(s->page, 0, y + 12, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, m);
    mk_text(s->page, 16, y + 12, 60, FT_SMALL, s->off ? C_WHITE : C_LINE, ALIGN_LEFT, "<");
    mk_text(s->page, SCREEN_W - 76, y + 12, 60, FT_SMALL, s->end < s->d.size ? C_WHITE : C_LINE, 3, ">");
    /* the halves that turn, see-through, over everything: a tap on a label goes to its parent, so the text must not be over them */
    if (s->pimg) { char t[16]; p = put(t, "Image "); putn(p, (u32)s->pimg, 1); mk_pill(s->page, 68, TEXT_H + 4, 120, t, 0, docs_img_cb, s); }
    i32 hh = s->pimg ? TEXT_H + 4 : SCREEN_H - 44;                /* a page with an image: its button below the halves */
    s->prev = mk_box(s->page, 0, 0, SCREEN_W / 2, hh, 0, C_BLACK); set_bg_opa(s->prev, 0); lv_obj_add_event_cb(s->prev, docs_turn_cb, 0, s);
    s->next = mk_box(s->page, SCREEN_W / 2, 0, SCREEN_W / 2, hh, 0, C_BLACK); set_bg_opa(s->next, 0); lv_obj_add_event_cb(s->next, docs_turn_cb, 0, s);

    s->pos[s->d.slot].size = s->d.size; s->pos[s->d.slot].off = s->off; docs_pos_save(s);
}
static void docs_open(Docs *s, int i) {
    dx_doc(s->idx, (u32)i, &s->d); s->cur = i; s->np = 0; s->bpp = 0;
    char t[80]; u32 n = s->d.tlen > 70 ? 70 : s->d.tlen; while (n < s->d.tlen && n && ((u8)s->d.title[n] & 0xc0) == 0x80) n--;
    mcopy(t, s->d.title, n); t[n] = 0; lv_label_set_text(s->title, t); set_text_font(s->title, s->lf);
    s->off = docs_pos(s, &s->d);
    docs_page(s);
}
/* the start of a page before `off` when the pages before it were not seen (opened at a place): a page's worth back, at the start of a line when there is one near */
static u32 docs_back_from(Docs *s, u32 off) {
    if (off <= s->bpp) return 0;
    u32 o = off - s->bpp, got = docs_read_at(s->d.slot, o, s->buf, 160);
    for (u32 i = 0; i < got && o + i < off; i++) if (s->buf[i] == '\n') return o + i + 1;
    u32 k = 0; while (k < got && (s->buf[k] & 0xc0) == 0x80) k++;
    return o + k;
}
static void docs_open_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    for (int i = 0; i < DX_MAX; i++) if (s->row[i] == t) { motor_once(1, 1); docs_open(s, i); return; }
}
static void docs_turn_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    u32 code = lv_event_get_code(e);
    if (s->cur < 0) return;
    if (code == EV_PRESSED) { s->lp = 0; return; }
    if (code == EV_LONG_PRESSED) {                               /* held: the first page (left) or the last (right) */
        s->lp = 1;
        if (t == s->prev && s->off) { s->off = 0; s->np = 0; }
        else if (t == s->next && s->end < s->d.size) { s->off = docs_back_from(s, s->d.size); s->np = 0; }
        else { motor_once(4, 1); return; }
        motor_once(2, 1); docs_page(s); return;
    }
    if (code != EV_CLICKED || s->lp) return;
    if (t == s->next && s->end < s->d.size) { if (s->np < MAXP) s->starts[s->np++] = s->off; else { for (u32 i = 1; i < MAXP; i++) s->starts[i - 1] = s->starts[i]; s->starts[MAXP - 1] = s->off; } s->off = s->end; }
    else if (t == s->prev && s->off) s->off = s->np ? s->starts[--s->np] : docs_back_from(s, s->off);
    else { motor_once(4, 1); return; }                           /* the first or the last page */
    motor_once(1, 1); docs_page(s);
}
/* image n of the open document over the page: read whole when the memory is there, else every other row and pixel (half the size, a quarter of the bytes).
 * A 3 x 3 grid of see-through zones over it: a tap on one zooms in there, on the zoom image (twice the size, from the phone, /user/dz<slot>_<n>.bin) of which only the part
 * shown is read, the size of the image; zoomed in, a tap on an outer zone moves that way by half a screen, on the middle one zooms out. Back zooms out, then closes */
static void docs_img_close(Docs *s) { if (s->iv) lv_obj_del(s->iv); s->iv = 0; if (s->ibuf) app_free(s->ibuf); s->ibuf = 0; s->zoomed = 0; }
static void docs_zone_cb(lv_event_t *e);
static i32 docs_img_open(Docs *s, char dz, u8 *h) {
    char path[24], *p = put(path, dz ? "/user/dz" : "/user/di"); p = putn(p, s->d.slot, 1); p = put(p, "_"); p = putn(p, (u32)s->inum, 1); put(p, ".bin");
    i32 fd = f_open(path, "r");
    if (fd >= 0 && (f_read(fd, h, 8) != 8 || dx_u32(h) != 0x314d4944u)) { f_close(fd); fd = -1; }       /* "DIM1" */
    return fd;
}
static u32 docs_read_n(i32 fd, u8 *b, u32 n) { u32 got = 0; while (got < n) { i32 r = f_read(fd, b + got, n - got); if (r <= 0) break; got += (u32)r; } return got; }
static const char *docs_img_fit(Docs *s, u32 *pw, u32 *ph) {
    u8 h[8]; i32 fd = docs_img_open(s, 0, h); if (fd < 0) return "No image";
    const char *err = 0; u32 w = dx_u16(h + 4), hgt = dx_u16(h + 6);
    if (!w || !hgt || w > DX_IMG_W || hgt > DX_IMG_H) err = "Bad image";
    else {
        u32 st = (w + 1) / 2, half = 0;
        s->ibuf = (u8 *)app_malloc(64 + hgt * st);
        if (!s->ibuf) { half = 1; w = (w + 1) / 2; s->ibuf = (u8 *)app_malloc(64 + ((hgt + 1) / 2) * ((w + 1) / 2)); }
        if (!s->ibuf) err = "Not enough memory";
        else if (docs_read_n(fd, s->ibuf, 64) != 64) err = "Bad image";
        else if (!half) { if (docs_read_n(fd, s->ibuf + 64, hgt * st) != hgt * st) err = "Bad image"; }
        else {
            u8 row[DX_IMG_W / 2 + 1]; u32 st2 = (w + 1) / 2, y2 = 0;
            for (u32 y = 0; y < hgt; y++) {
                if (docs_read_n(fd, row, st) != st) { err = "Bad image"; break; }
                if (y & 1) continue;
                u8 *o = s->ibuf + 64 + y2++ * st2; fill8(o, 0, st2);
                for (u32 x = 0; x < w; x++) { u8 v = row[x] >> 4; o[x / 2] |= (u8)((x & 1) ? v : v << 4); }      /* every other pixel: the high nibble of each byte */
            }
            hgt = y2;
        }
    }
    f_close(fd); *pw = w; *ph = hgt; return err;
}
#define ZWIN_W(s) ((s)->zw < DX_IMG_W ? (s)->zw : DX_IMG_W)
#define ZWIN_H(s) ((s)->zh < DX_IMG_H ? (s)->zh : DX_IMG_H)
static const char *docs_img_zoom(Docs *s, u32 *pw, u32 *ph) {
    u8 h[8]; i32 fd = docs_img_open(s, 1, h); if (fd < 0) return "No zoom";
    const char *err = 0; u32 bw = dx_u16(h + 4), bh = dx_u16(h + 6), w = ZWIN_W(s), hgt = ZWIN_H(s), st = (bw + 1) / 2, wst = (w + 1) / 2;
    if (bw != s->zw || bh != s->zh) err = "Bad image";
    else if (!(s->ibuf = (u8 *)app_malloc(64 + hgt * wst))) err = "Not enough memory";
    else if (docs_read_n(fd, s->ibuf, 64) != 64) err = "Bad image";
    else {
        u8 row[DX_IMG_W + 1];                                   /* a row of the zoom image: 472 pixels at most */
        for (u32 y = 0; y < s->zy + hgt; y++) {
            if (docs_read_n(fd, row, st) != st) { err = "Bad image"; break; }
            if (y >= s->zy) mcopy(s->ibuf + 64 + (y - s->zy) * wst, row + s->zx / 2, wst);
        }
    }
    f_close(fd); *pw = w; *ph = hgt; return err;
}
static void docs_img_show(Docs *s) {
    if (s->ibuf) { app_free(s->ibuf); s->ibuf = 0; }
    if (s->iv) lv_obj_clean(s->iv); else s->iv = mk_box(s->root, 0, 0, SCREEN_W, SCREEN_H, 0, C_BLACK);
    u32 w = 0, hgt = 0; const char *err = s->zoomed ? docs_img_zoom(s, &w, &hgt) : docs_img_fit(s, &w, &hgt);
    if (err) { if (s->ibuf) app_free(s->ibuf); s->ibuf = 0; mk_text(s->iv, 0, 180, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, err); motor_once(4, 1); s->zoomed = 0; return; }
    Icon *d = &s->dsc[s->di = (s->di + 1) & 31];
    d->hdr = ICON_HDR_I4(w, hgt); d->data_size = 64 + hgt * ((w + 1) / 2); d->data = s->ibuf; d->pad = 0;
    lv_obj_t *im = lv_img_create(s->iv); lv_img_set_src(im, d); lv_obj_set_pos(im, (SCREEN_W - (i32)w) / 2, (SCREEN_H - (i32)hgt) / 2);
    char c[32], *p;
    if (s->zoomed) p = put(c, "2x  (middle: back)"); else { p = put(c, "Image "); p = putn(p, (u32)s->inum, 1); p = put(p, " of "); putn(p, s->d.nimg, 1); }
    mk_text(s->iv, 0, 10, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, c);
    if (!s->zoomed) mk_text(s->iv, 0, SCREEN_H - 40, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, s->hasz ? "Tap a part to zoom" : "Tap to close");
    for (int k = 0; k < 9; k++) {                                /* over everything, see-through */
        s->zone[k] = mk_box(s->iv, (k % 3) * SCREEN_W / 3, (k / 3) * SCREEN_H / 3, SCREEN_W / 3 + 1, SCREEN_H / 3 + 1, 0, C_BLACK);
        set_bg_opa(s->zone[k], 0); lv_obj_add_event_cb(s->zone[k], docs_zone_cb, 0, s);
    }
}
static u32 docs_clamp(i32 v, u32 max) { return v < 0 ? 0 : (u32)v > max ? max : (u32)v; }
static void docs_zone_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || !s->iv) return;
    int k = 0; while (k < 9 && s->zone[k] != t) k++;
    if (k == 9) return;
    i32 c = k % 3, r = k / 3; u32 ww = ZWIN_W(s), wh = ZWIN_H(s), mx = s->zw - ww, my = s->zh - wh;
    if (!s->zoomed) {
        if (!s->hasz) { docs_img_close(s); return; }
        /* the middle of the zone, as a place on the zoom image: the fitted image is the whole zoom image at half the size, centred */
        i32 fw = (i32)(s->zw / 2), fh = (i32)(s->zh / 2), ox = (SCREEN_W - fw) / 2, oy = (SCREEN_H - fh) / 2;
        i32 px = ((2 * c + 1) * SCREEN_W / 6 - ox) * 2, py = ((2 * r + 1) * SCREEN_H / 6 - oy) * 2;
        s->zx = docs_clamp(px - (i32)ww / 2, mx) & ~1u; s->zy = docs_clamp(py - (i32)wh / 2, my); s->zoomed = 1;
    } else if (k == 4) s->zoomed = 0;
    else {
        u32 x = docs_clamp((i32)s->zx + (c - 1) * (i32)ww / 2, mx) & ~1u, y = docs_clamp((i32)s->zy + (r - 1) * (i32)wh / 2, my);
        if (x == s->zx && y == s->zy) { motor_once(4, 1); return; }   /* already at that edge */
        s->zx = x; s->zy = y;
    }
    motor_once(1, 1); docs_img_show(s);
}
static void docs_img(Docs *s, int n) {
    docs_img_close(s); s->inum = n;
    u8 h[8]; i32 fd = docs_img_open(s, 1, h); s->hasz = fd >= 0;
    if (fd >= 0) { s->zw = dx_u16(h + 4); s->zh = dx_u16(h + 6); f_close(fd); if (!s->zw || !s->zh || s->zw > 2 * DX_IMG_W || s->zh > 2 * DX_IMG_H) s->hasz = 0; }
    docs_img_show(s);
}
static void docs_img_cb(lv_event_t *e) {
    Docs *s = (Docs *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) == EV_CLICKED && s->pimg && !s->iv) { motor_once(1, 1); docs_img(s, s->pimg); }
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
    if (s->iv && s->zoomed) { s->zoomed = 0; docs_img_show(s); return 1; }
    if (s->iv) { docs_img_close(s); return 1; }
    if (s->cur >= 0) { docs_load(s); docs_list(s); return 1; }
    return 0;
}
static void docs_destroy(void *st) { Docs *s = (Docs *)st; if (s->timer) lv_timer_del(s->timer); s->timer = 0; if (s->ibuf) app_free(s->ibuf); app_free(s); }
APP_EXPORT(docs, "Docs", 0, docs_create, docs_back, docs_destroy)
