/* SPDX-License-Identifier: Apache-2.0 */
/* apps/hop.c: Hop, a small platformer of our own (the rules: ../hop.h; the stages: ../../assets/mkhop.py -> ../hop_levels.h).
 *
 * The stage list: three stages, each open once the one before is cleared, with the most coins taken. A tap on one starts it: "Tap to start", then Pip runs;
 * a tap jumps, a held touch jumps higher. Falling in a pit or running into a walker starts the stage again; the door clears it. Back: from a stage to the list,
 * from the list out. The stages cleared and the coins are kept in /user/hop.sav.
 * The world is LVGL boxes: the ground and blocks as rectangles merged from the tiles, coins, walkers, Pip and the door, in one container moved under the view. */
#include "ui.h"
#include "hop.h"
#include "hop_levels.h"

#define HOP_SAV "/user/hop.sav"
#define VIEW_Y 44
#define VIEW_H (HOP_ROWS * HOP_T)                                  /* 288 px */
#define FRAME 20                                                   /* ms between redraws; the rules step at 60 a second */
#define EV_PRESSED 1
#define EV_PRESS_LOST 3
#define EV_RELEASED 8
#define C_SKY 0x10a7
#define C_DIRT 0x7a85
#define C_GRASS 0x3d86
#define C_BLOCK 0xc4a6
#define C_BLOCK_IN 0xdd89
#define C_COIN 0xfe60
#define C_WALKER 0x9a1f
#define C_PIP 0xfc60
#define C_LEAF 0x3f88
#define C_DOOR 0xfea0
#define C_DOOR_IN 0x3186

enum { S_LIST, S_READY, S_RUN, S_DEAD, S_WON };
typedef struct { u8 cleared[HOP_NLEVELS], best[HOP_NLEVELS], magic; } Sav;
typedef struct {
    lv_obj_t *root, *title, *coins, *page, *view, *world, *pip, *coin[HOP_MAXC], *walker[HOP_MAXE], *weye[HOP_MAXE], *note, *card[HOP_NLEVELS];
    lv_timer_t *timer;
    HopLevel L; Hop h; int k, state, held, tap, tries; u32 last, acc, until;
    Sav sav;
} HopApp;

static void hop_list(HopApp *s);
static void hop_card_cb(lv_event_t *e);

static void sav_load(HopApp *s) {
    i32 fd = f_open(HOP_SAV, "r"); fill8(&s->sav, 0, sizeof s->sav);
    if (fd >= 0) { if (f_read(fd, &s->sav, sizeof s->sav) != (i32)sizeof s->sav || s->sav.magic != 0x48) fill8(&s->sav, 0, sizeof s->sav); f_close(fd); }
    s->sav.magic = 0x48;
}
static void set_text(lv_obj_t *l, const char *t) { lv_label_set_text(l, t); }
static void hud(HopApp *s) { char t[16], *p = put(t, "o "); p = putn(p, (u32)s->h.coins, 1); p = put(p, "/"); putn(p, s->L.nc, 1); set_text(s->coins, t); }

/* a box of the world: it takes no taps, so a tap anywhere on the view reaches the view (a box under the finger would take it, and Pip would not jump) */
static lv_obj_t *wbox(lv_obj_t *p, i32 x, i32 y, i32 w, i32 h, i32 r, u16 c) { lv_obj_t *o = mk_box(p, x, y, w, h, r, c); lv_obj_clear_flag(o, FL_CLICKABLE); return o; }
/* the ground and blocks of the stage as rectangles: in each column the runs of one kind, merged with the same runs of the columns after */
static void hop_build(HopApp *s) {
    const HopLevel *L = &s->L;
    for (i32 c = 0; c < L->w; c++) {
        for (i32 r = 0; r < HOP_ROWS; ) {
            int t = hop_tile(L, c, r); if (!t) { r++; continue; }
            i32 r2 = r; while (r2 < HOP_ROWS && hop_tile(L, c, r2) == t) r2++;
            int top = r == 0 || hop_tile(L, c, r - 1) == 0;
            if (c > 0 && hop_tile(L, c - 1, r) == t && (r == 0 || hop_tile(L, c - 1, r - 1) != t)) {      /* the column before had this run already: drawn with it */
                i32 q = r; while (q < HOP_ROWS && hop_tile(L, c - 1, q) == t) q++;
                if (q == r2 && (r == 0 || (hop_tile(L, c - 1, r - 1) == 0) == top)) { r = r2; continue; }
            }
            i32 c2 = c + 1;                                        /* how far the same run goes on */
            while (c2 < L->w) {
                if (hop_tile(L, c2, r) != t || (r > 0 && hop_tile(L, c2, r - 1) == t)) break;
                i32 q = r; while (q < HOP_ROWS && hop_tile(L, c2, q) == t) q++;
                if (q != r2 || (r > 0 && (hop_tile(L, c2, r - 1) == 0) != top)) break;
                c2++;
            }
            i32 x = c * HOP_T, y = r * HOP_T, w = (c2 - c) * HOP_T, hh = (r2 - r) * HOP_T;
            if (t == 1) { wbox(s->world, x, y, w, hh, 0, C_DIRT); if (top) wbox(s->world, x, y, w, 5, 0, C_GRASS); }
            else { lv_obj_t *b = wbox(s->world, x, y, w, hh, 2, C_BLOCK); wbox(b, 2, 2, w - 4, hh - 4, 1, C_BLOCK_IN); }
            r = r2;
        }
    }
    i32 gr = 0; while (gr < HOP_ROWS && !hop_tile(L, L->goal, gr)) gr++;           /* the door, on the ground at the goal */
    lv_obj_t *d = wbox(s->world, L->goal * HOP_T - 2, gr * HOP_T - 34, 20, 34, 4, C_DOOR); wbox(d, 3, 3, 14, 31, 3, C_DOOR_IN);
    for (int i = 0; i < L->nc && i < HOP_MAXC; i++) s->coin[i] = wbox(s->world, L->coins[2 * i] * HOP_T + 3, L->coins[2 * i + 1] * HOP_T + 3, 10, 10, 5, C_COIN);
    for (int i = 0; i < s->h.ne; i++) { s->walker[i] = wbox(s->world, 0, 0, EW / HOP_S, EH / HOP_S, 6, C_WALKER); s->weye[i] = wbox(s->walker[i], 2, 3, 5, 3, 1, C_WHITE); }
    s->pip = wbox(s->world, 0, 0, PW / HOP_S, PH / HOP_S, 5, C_PIP);
    wbox(s->pip, 6, 3, 4, 4, 2, C_WHITE); wbox(s->pip, 8, 4, 2, 2, 1, C_BLACK); wbox(s->pip, 3, 0, 5, 2, 1, C_LEAF);
}
static void hop_draw(HopApp *s) {
    const Hop *h = &s->h;
    lv_obj_set_pos(s->world, -(hop_camera(h, SCREEN_W * HOP_S) / HOP_S), 0);
    lv_obj_set_pos(s->pip, h->x / HOP_S, h->y / HOP_S);
    for (int i = 0; i < h->ne; i++) {
        const HopMob *e = &h->e[i];
        if (!e->alive) { lv_obj_add_flag(s->walker[i], FL_HIDDEN); continue; }
        lv_obj_set_pos(s->walker[i], e->x / HOP_S, e->y / HOP_S); lv_obj_set_pos(s->weye[i], e->dir < 0 ? 2 : 7, 3);
    }
    for (int i = 0; i < s->L.nc && i < HOP_MAXC; i++) if (hop_has(h, i)) lv_obj_add_flag(s->coin[i], FL_HIDDEN);
    hud(s);
}
static void hop_note(HopApp *s, const char *a, const char *b) {
    if (s->note) lv_obj_del(s->note);
    s->note = mk_box(s->view, 18, 84, 220, 120, 18, C_CARD); lv_obj_clear_flag(s->note, FL_CLICKABLE);
    mk_text(s->note, 0, 18, 220, FT_SMALL, C_WHITE, ALIGN_CENTER, a);
    for (int i = 0; b[i]; i++) if (b[i] == '\n') { char t[40]; u32 k = (u32)i < 39 ? (u32)i : 39; mcopy(t, b, k); t[k] = 0;   /* two short lines, each on its own label: none wraps */
        mk_text(s->note, 0, 56, 220, FT_SMALL, C_MUTED, ALIGN_CENTER, t); mk_text(s->note, 0, 86, 220, FT_SMALL, C_MUTED, ALIGN_CENTER, b + i + 1); return; }
    mk_text(s->note, 0, 62, 220, FT_SMALL, C_MUTED, ALIGN_CENTER, b);
}
static void hop_unnote(HopApp *s) { if (s->note) lv_obj_del(s->note); s->note = 0; }

static void hop_play(HopApp *s, int k) {
    s->k = k; hop_level(k, &s->L); hop_start(&s->h, &s->L);
    lv_obj_clean(s->world); fill8(s->coin, 0, sizeof s->coin); s->note = 0;
    lv_obj_clear_flag(s->view, FL_HIDDEN); lv_obj_add_flag(s->page, FL_HIDDEN);
    lv_obj_set_size(s->world, s->L.w * HOP_T, VIEW_H);
    hop_build(s); hop_draw(s);
    set_text(s->title, s->L.name);
    s->state = S_READY; s->held = s->tap = 0;
    hop_note(s, s->tries ? "Try again" : "Tap to start", "Tap: jump\nHold: higher");
}
static void hop_end(HopApp *s, int won) {
    if (won) {
        s->sav.cleared[s->k] = 1; if (s->h.coins > s->sav.best[s->k]) s->sav.best[s->k] = (u8)s->h.coins;
        blob_save(HOP_SAV, &s->sav, sizeof s->sav);
        char t[24], *p = put(t, "Coins "); p = putn(p, (u32)s->h.coins, 1); p = put(p, "/"); putn(p, s->L.nc, 1);
        s->state = S_WON; motor_once(1, 1); hop_note(s, "Stage clear!", t); s->tries = 0;
    } else { s->state = S_DEAD; s->until = lv_tick_get() + 900; motor_once(4, 1); s->tries++; }
}
static void hop_tick(lv_timer_t *t) {
    HopApp *s = (HopApp *)timer_user_data(t); u32 now = lv_tick_get(), dt = now - s->last; s->last = now;
    if (s->state == S_DEAD && (i32)(now - s->until) >= 0) { hop_play(s, s->k); return; }
    if (s->state != S_RUN) return;
    s->acc += (dt > 100 ? 100 : dt) * 60;                          /* a long frame does not throw Pip far */
    int ev = 0, n = 0;
    while (s->acc >= 1000 && n < 6) { s->acc -= 1000; n++; ev |= hop_step(&s->h, s->held, s->tap); s->tap = 0; if (s->h.dead || s->h.won) break; }
    if (ev & HOP_STOMP) motor_once(1, 1);
    hop_draw(s);
    if (ev & HOP_DIED) hop_end(s, 0); else if (ev & HOP_WON) hop_end(s, 1);
}
static void hop_touch_cb(lv_event_t *e) {
    HopApp *s = (HopApp *)lv_event_get_user_data(e); u32 c = lv_event_get_code(e);
    if (c == EV_PRESSED) {
        if (s->state == S_READY) { hop_unnote(s); s->state = S_RUN; s->last = lv_tick_get(); s->acc = 0; s->held = 1; return; }    /* the first tap starts, it does not jump */
        if (s->state == S_WON) { hop_unnote(s); if (s->k + 1 < HOP_NLEVELS) hop_play(s, s->k + 1); else hop_list(s); return; }
        s->held = 1; s->tap = 1;
    } else if (c == EV_RELEASED || c == EV_PRESS_LOST) s->held = 0;
}

static void hop_list(HopApp *s) {
    s->state = S_LIST; lv_obj_add_flag(s->view, FL_HIDDEN); lv_obj_clear_flag(s->page, FL_HIDDEN); lv_obj_clean(s->page);
    set_text(s->title, "Hop"); set_text(s->coins, "");
    for (int k = 0; k < HOP_NLEVELS; k++) {
        int open = k == 0 || s->sav.cleared[k - 1];
        HopLevel L; hop_level(k, &L);
        lv_obj_t *c = s->card[k] = mk_box(s->page, 8, 10 + k * 96, 240, 84, 20, open ? C_CARD : C_BTN_OFF);
        char t[24], *p = putn(t, (u32)k + 1, 1); p = put(p, ". "); put(p, L.name);
        mk_text(c, 18, 14, 210, FT_SMALL, open ? C_WHITE : C_MUTED, ALIGN_LEFT, t);
        char m[32]; p = m;
        if (!open) p = put(p, "Locked");
        else if (s->sav.cleared[k]) { p = put(p, "Cleared  o "); p = putn(p, s->sav.best[k], 1); p = put(p, "/"); putn(p, L.nc, 1); }
        else put(p, "New");
        mk_text(c, 18, 46, 210, FT_SMALL, s->sav.cleared[k] ? C_GRASS : C_MUTED, ALIGN_LEFT, m);
        if (open) lv_obj_add_event_cb(c, hop_card_cb, 0, s); else lv_obj_clear_flag(c, FL_CLICKABLE);
    }
}
static void hop_card_cb(lv_event_t *e) {
    HopApp *s = (HopApp *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || s->state != S_LIST) return;
    for (int k = 0; k < HOP_NLEVELS; k++) if (s->card[k] == t) { motor_once(1, 1); s->tries = 0; hop_play(s, k); return; }
}

static void *hop_create(lv_obj_t *root) {
    HopApp *s = (HopApp *)app_malloc(sizeof(HopApp)); if (!s) return 0;
    fill8(s, 0, sizeof(HopApp)); s->root = root; sav_load(s);
    s->title = mk_text(root, 16, 8, 150, FT_SMALL, C_MUTED, ALIGN_LEFT, "Hop");
    s->coins = mk_text(root, 150, 8, 90, FT_SMALL, C_COIN, 3, "");
    s->page = mk_box(root, 0, VIEW_Y, SCREEN_W, SCREEN_H - VIEW_Y, 0, C_BLACK); lv_obj_clear_flag(s->page, FL_CLICKABLE);
    s->view = mk_box(root, 0, VIEW_Y, SCREEN_W, VIEW_H, 0, C_SKY); lv_obj_clear_flag(s->view, FL_SCROLLABLE);
    lv_obj_add_event_cb(s->view, hop_touch_cb, 0, s);
    s->world = mk_box(s->view, 0, 0, SCREEN_W, VIEW_H, 0, C_SKY); lv_obj_clear_flag(s->world, FL_CLICKABLE); lv_obj_clear_flag(s->world, FL_SCROLLABLE);
    hop_list(s);
    s->last = lv_tick_get(); s->timer = lv_timer_create(hop_tick, FRAME, s);
    return s;
}
static int hop_back(void *st) {
    HopApp *s = (HopApp *)st;
    if (s->state != S_LIST) { lv_obj_clean(s->world); s->note = 0; hop_list(s); return 1; }
    return 0;
}
static void hop_destroy(void *st) { HopApp *s = (HopApp *)st; if (s->timer) lv_timer_del(s->timer); s->timer = 0; app_free(s); }
APP_EXPORT(hop, "Hop", 0, hop_create, hop_back, hop_destroy)
