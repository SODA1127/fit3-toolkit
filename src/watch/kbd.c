/* SPDX-License-Identifier: Apache-2.0 */
/* kbd.c: typing a reply of your own to a notification (included by hub.c when REPLY_KBD is set; docs/replies.md).
 *
 * Two parts:
 *   reply_page()  the stock page of quick replies is built by 0x2c1d09d0 (opened by the reply icon; reached through one tail call, 0x2c1d0f92) or, when the phone sends new replies, by 0x2c1d0b94
 *                 (one call, 0x2c1d2598). build_package.py points both at us: we let the stock function build the page, then add one more row on top, "Write reply".
 *   the window    a tap on that row opens a window of our own (KB_ID) with a keyboard: a letter layout, or phone-style multi-tap (in Polish 2 = a b c ą ć). Send hands the
 *                 text to the firmware's own reply sender (0x2c112f58), the function the stock reply rows end in.
 * The keyboard itself (layouts, Korean, the text field) is kbcore.h; this file is the window around it and the row that opens it.
 * No text prediction, no dictionary (it would take most of the free flash). Freestanding C like hub.c: no libc, no static data; the window's state lives in one app-heap block. */
#ifndef KB_ID
#define KB_ID 0x9c                                               /* a window id nobody uses (zeros in the flash image, like 0x10); the record is filled when the first row is shown */
#endif
#define KB_MAGIC 0x3159424bu                                     /* "KBY1": the block passed through wm_open */
#define KB_MAX 100                                               /* bytes of text: the stock buffer is about 100 */
#define KB_SAVE "/user/kbd.sav"

#define notice_screen()     (*(lv_obj_t **)0x201160a0)           /* the screen of the reply page (cleaned and rebuilt by 0x2c1d0b94) */
#define reply_count()       (*(u32 *)0x2011609c)                 /* number of stored quick replies on the page */
#define phone_linked()      F(0x2c0e6ef4, u32, (void))()
#define fetch_notice(buf, a, b, flag) F(0x2c0ed1f8, void, (void *, u32, u32, u32, void *))(buf, 1, a, b, flag)
#define send_reply(seq, text, n)  F(0x2c112f58, u32, (u32, const char *, u32))(seq, text, n)
#define stock_reply_page()  F(0x2c1d0b94, void, (void))()                 /* the refresh variant (event 0x42) */
#define stock_reply_main(a, b, c) F(0x2c1d09d0, void, (u32, u32, u32))(a, b, c)   /* the page the reply icon opens: (screen, index - 1, notice id); it stores them in 0x201160a0/a4/a8 */

#include "kbcore.h"                                             /* the keyboard itself: layouts, Hangul, the header, the text field and the keys */

/* the window's block: the keyboard first (its pointer is the block's), then what the window adds */
typedef struct {
    Kb k; lv_obj_t *scr, *over; lv_timer_t *timer;
    u32 seq, over_t; u8 leaving, ok;
    char buf[KB_MAX + 4], disp[KB_MAX + 8];
} Reply;

static void kb_leave(Reply *R) {
    if (R->leaving) return;
    R->leaving = 1; wm_open(3, -1, 0, BACK_ANIM);
}
static void kb_sent(Reply *R, const char *msg) {
    if (R->over) return;
    R->over = mk_root(R->scr); mk_text(R->over, 0, 170, SCREEN_W, FT_NAME, C_WHITE, ALIGN_CENTER, msg); R->over_t = lv_tick_get(); R->k.locked = 1;
}
static void kb_send(Kb *k) {
    Reply *R = (Reply *)k;
    if (!k->len || R->over) return;
    if (!phone_linked()) { motor_once(4, 1); kb_sent(R, "Phone not connected"); return; }
    send_reply(R->seq, k->buf, k->len); motor_once(1, 1); kb_sent(R, "Sent"); R->ok = 1;
}
static void kb_wtick(lv_timer_t *t) {
    Reply *R = (Reply *)timer_user_data(t); u32 now = lv_tick_get();
    kb_tick(&R->k, now);
    if (R->over && now - R->over_t > (R->ok ? 700u : 1500u)) { if (R->ok) kb_leave(R); else { lv_obj_del(R->over); R->over = 0; R->k.locked = 0; } }
}
static void kb_screen(lv_event_t *e) {
    Reply *R = (Reply *)lv_event_get_user_data(e); u32 code = lv_event_get_code(e);
    if (code == EV_DELETE) { if (R->timer) lv_timer_del(R->timer); app_free(R); return; }
    if (code == EV_GESTURE && lv_indev_get_gesture_dir(lv_indev_get_act()) == 2) { kb_leave(R); ui_gesture_consume(); }
}

/* create(param) of the window record: param is the block the row passed to wm_open */
static lv_obj_t *kb_create(u32 param) {
    lv_obj_t *scr = lv_obj_create(0);
    Reply *R = (Reply *)app_malloc(sizeof(Reply)); if (!R) return scr;
    fill8(R, 0, sizeof(Reply)); R->scr = scr; *(void **)((u8 *)scr + 0x10) = R;
    lv_obj_clear_flag(scr, FL_SCROLLABLE); set_bg_color(scr, C_BLACK); set_bg_opa(scr, 255);
    u32 *blk = (u32 *)param;
    /* the block comes from app_malloc: on the watch the heap is not necessarily in the first 8 MB of RAM (the emulator's is), so any aligned RAM address is read and the magic decides */
    if (param >= 0x20000000u && param < 0x40000000u && (param & 3) == 0 && blk[0] == KB_MAGIC) { R->seq = blk[1]; blk[0] = 0; app_free(blk); R->ok = 0; }
    else {
        char b[TXT_MAX], *p = put(b, "0x"); for (int i = 28; i >= 0; i -= 4) *p++ = "0123456789abcdef"[(param >> i) & 15]; *p = 0;
        mk_text(scr, 14, 130, 228, FT_BTN, C_WHITE, ALIGN_CENTER, "Open this from a message"); mk_text(scr, 14, 230, 228, FT_SMALL, C_MUTED, ALIGN_CENTER, b);     /* the argument, to tell a wrong block from none */
        lv_obj_add_event_cb(scr, kb_screen, 0, R); return scr;
    }
    kb_ui(&R->k, scr, R->buf, R->disp, KB_MAX, KB_SAVE, "Send", kb_send, 0);      /* the header (layout switch, language, Send), the text field, the keys */
    R->timer = lv_timer_create(kb_wtick, 100, R);
    lv_obj_add_event_cb(scr, kb_screen, 0, R);
    return scr;
}
static u32 kb_event(u32 cls, u32 kind, void *data) {
    (void)data; cls &= 0xff; kind &= 0xff;
    if (cls == 0 && kind == 0) { wm_set_current(KB_ID); return 0; }
    if (cls == 0 && kind == 8) return 0x2c4;                     /* key policy: the same answer as every window of ours (docs/details.md) */
    return 0;
}
static void kb_nop(void) { }
static void kb_register(void) {
    u32 *r = (u32 *)(0x200fb4e4u + KB_ID * 0x30u);
    if (r[7] == (u32)kb_create) return;
    r[2] = 0x0a; r[3] = 2; r[7] = (u32)kb_create; r[8] = 0; r[9] = (u32)kb_event; r[10] = (u32)kb_nop; r[11] = (u32)kb_nop;
    r[0] = 0x01d30000u | KB_ID;
}

/* ---- the row on the page of quick replies ---- */
static lv_obj_t *kid(lv_obj_t *o, u32 i) {
    u8 *spec = *(u8 **)((u8 *)o + 8); if (!spec || i >= *(u32 *)(spec + 4)) return 0;
    return (*(lv_obj_t ***)spec)[i];
}
static u32 nkids(lv_obj_t *o) { u8 *spec = *(u8 **)((u8 *)o + 8); return spec ? *(u32 *)(spec + 4) : 0; }
static void kb_row_click(lv_event_t *e) {
    if (lv_event_get_code(e) != EV_CLICKED) return;
    u8 *rec = (u8 *)app_malloc(0x600); u32 *blk = (u32 *)app_malloc(8); u8 flag = 0;
    if (!rec || !blk) { if (rec) app_free(rec); if (blk) app_free(blk); return; }
    fill8(rec, 0, 0x600);
    fetch_notice(rec, *(u32 *)0x201160a8, *(u32 *)0x201160a4, &flag);    /* the same lookup as the stock reply rows (0x2c1d0770) */
    blk[0] = KB_MAGIC; blk[1] = *(u32 *)(rec + 0x124); app_free(rec);
    kb_register(); motor_once(1, 1);
    wm_open(2, KB_ID, (i32)(u32)blk, 0xf);
}
/* the row: our row above the stock ones (their positions are fixed once, so they are moved down by hand). It copies what the stock rows are: the font of app_get_font(0) and, when there are
 * stored replies, the height of the first stock row (the stock rows are as high as their text, LV_SIZE_CONTENT, so a fixed height looks wrong). */
static void kb_add_row(void) {
    lv_obj_t *scr = notice_screen(); if (!scr) return;
    lv_obj_t *cont = kid(scr, 0); if (!cont) return;
    lv_obj_update_layout(cont);
    const void *font = app_get_font(0);                         /* the font the stock rows use */
    const i32 GAP = 10, TOP = 20;
    i32 *cc = (i32 *)((u8 *)cont + 0x14), *f0 = nkids(cont) ? (i32 *)((u8 *)kid(cont, 0) + 0x14) : 0;
    i32 RH = reply_count() > 0 && f0 ? f0[3] - f0[1] + 1 : kb_lh(font) + 24;
    lv_obj_t *row = mk_box(cont, 0, TOP, 254, RH, 26, C_BTN);                 /* the blue of our buttons (Send): it is an action, not a stored reply */
    mk_text(row, 0, (RH - kb_lh(font)) / 2, 254, font, C_WHITE, ALIGN_CENTER, "Write reply");
    lv_obj_add_event_cb(row, kb_row_click, 0, 0);
    u32 n = nkids(cont) - 1;                                     /* the stock children (ours is the last) */
    if (reply_count() > 0) {
        for (u32 i = 0; i < n; i++) { lv_obj_t *c = kid(cont, i); i32 *b = (i32 *)((u8 *)c + 0x14); lv_obj_set_pos(c, b[0] - cc[0], b[1] - cc[1] + RH + GAP); }
    } else if (n) {                                              /* "no replies": our row goes below the text */
        lv_obj_set_pos(row, 0, f0[3] - cc[1] + 24);
    }
}
/* the two hooks (build_package.py): the page that the reply icon opens (a tail call, 0x2c1d0f92: our function gets the same arguments and returns to the same caller), and the refresh of
 * the page when the phone sends new replies (event 0x42, 0x2c1d2598). Both rebuild the page from nothing, so both get the row. */
__attribute__((section(".text.entry.reply"))) void reply_page(u32 screen, u32 index, u32 id) {
    stock_reply_main(screen, index, id);
    kb_add_row();
}
__attribute__((section(".text.entry.reply2"))) void reply_refresh(void) {
    stock_reply_page();
    kb_add_row();
}
