/* SPDX-License-Identifier: Apache-2.0 */
/* apps/merge.c: Merge, a sliding puzzle: swipe on the board, equal tiles join into the next power of two (the rules: ../merge.h).
 *
 * The board takes the swipes in all four directions; elsewhere on the page a swipe to the right still leaves the app (the board keeps its gestures from bubbling up to the host).
 * Undo takes back the last move; New asks twice while a game is going. The game, the score and the best score are kept in /user/merge.sav (28 bytes), written 3 s after the last move and when
 * the app is closed. The tiles change colour from cool to warm as they grow; the numbers get a smaller font as they get longer.
 * A move is animated: the tiles slide from their cells to their new ones (4 frames), then a merged tile pops (grows a little and settles) and the new tile grows from small (6 frames),
 * 25 ms a frame, on a timer that exists only while it plays. Each cell is a fixed background with a tile above it that can move; a swipe during the animation ends it at once. */
#include "ui.h"
#include "merge.h"

#define MERGE_PATH "/user/merge.sav"
#define MERGE_MAGIC 0x3147524du                                  /* "MRG1" */
#define FL_GESTURE_BUBBLE (1u << 15)                             /* LV_OBJ_FLAG_GESTURE_BUBBLE (LVGL 8.3) */
#define DIR_LEFT 1
#define DIR_RIGHT 2
#define DIR_TOP 4
#define DIR_BOTTOM 8
#define BOARD_X 5
#define BOARD_Y 44
#define BOARD_W 246
#define CELL 54                                                  /* (246 - 5 gaps of 6) / 4 */
#define GAP 6
#define SLIDE_FRAMES 4
#define POP_FRAMES 6
#define ANIM_MS 25
#define RGB(r, g, b) ((u16)((((r) >> 3) << 11) | (((g) >> 2) << 5) | ((b) >> 3)))
typedef struct { u32 magic; u8 c[16]; u32 score, best; } MergeFile;
typedef struct {
    Mg g, undo; u32 best, rng, dirty_t, armed_t; u8 can_undo, dirty, armed, over;
    lv_obj_t *board, *bg[16], *tile[16], *lab[16], *l_score, *l_best, *b_undo, *b_new, *l_new, *l_hint;
    lv_timer_t *timer, *anim; u32 pop, grow; u8 frame;           /* the animation: frames 0..SLIDE_FRAMES-1 slide, then POP_FRAMES pop (merged cells) and grow (the new tile) */
    Mg from; signed char dest[16];                               /* the board before the move and where each of its tiles went */
    u8 shown[16];                                                /* the exponent each tile shows now (0xff: not drawn yet) */
    char t_score[TXT_MAX], t_best[TXT_MAX], t_new[TXT_MAX], t_hint[TXT_MAX];
} Merge;

static u16 merge_color(int e) {                                  /* our own scale: slate, blues, teal, greens, gold, orange, red, magenta, violet */
    switch (e) {
    case 0: return RGB(40, 44, 52);
    case 1: return RGB(62, 76, 112);
    case 2: return RGB(46, 98, 160);
    case 3: return RGB(30, 136, 190);
    case 4: return RGB(24, 160, 160);
    case 5: return RGB(40, 170, 110);
    case 6: return RGB(120, 180, 60);
    case 7: return RGB(200, 170, 40);
    case 8: return RGB(230, 130, 40);
    case 9: return RGB(220, 80, 60);
    case 10: return RGB(200, 60, 130);
    case 11: return RGB(140, 70, 200);
    default: return RGB(90, 60, 220);
    }
}
/* the text of a tile and its font, so that it fits the 54 px cell: up to 64 in 36 px, 128..512 in 28 px, 1024..8192 in 20 px, then 16k..64k in 28 px and 128k in 20 px */
static const void *merge_font(int e) { return e <= 6 ? ROBOTO_MEDIUM(4) : e <= 9 ? ROBOTO_MEDIUM(7) : e <= 13 ? ROBOTO_MEDIUM(10) : e <= 16 ? ROBOTO_MEDIUM(7) : ROBOTO_MEDIUM(10); }
static void merge_text(char *b, int e) { if (!e) b[0] = 0; else if (e < 14) putn(b, 1u << e, 1); else put(putn(b, 1u << (e - 10), 1), "k"); }
static u32 merge_rand(Merge *s) { u32 x = s->rng ^ lv_tick_get(); x ^= x << 13; x ^= x >> 17; x ^= x << 5; s->rng = x ? x : 1u; return x; }

static i32 cell_x(int i) { return GAP + (i % 4) * (CELL + GAP); }
static i32 cell_y(int i) { return GAP + (i / 4) * (CELL + GAP); }
static i32 font_lh(const void *f) { return f ? *(const i32 *)((const u8 *)f + 8) : 30; }      /* lv_font_t.line_height */
/* tile i shows exponent e (0: hidden) */
static void merge_show(Merge *s, int i, int e) {
    if (s->shown[i] == e) return;
    s->shown[i] = (u8)e;
    if (!e) { lv_obj_add_flag(s->tile[i], FL_HIDDEN); return; }
    lv_obj_clear_flag(s->tile[i], FL_HIDDEN); set_bg_color(s->tile[i], merge_color(e));
    char b[12]; merge_text(b, e); lv_label_set_text(s->lab[i], b);
    const void *f = merge_font(e); if (f) set_text_font(s->lab[i], f);
}
/* tile i, `size` px wide, centred on the point (x, y) + CELL / 2; its number stays centred */
static void merge_place(Merge *s, int i, i32 x, i32 y, i32 size) {
    lv_obj_set_size(s->tile[i], size, size); lv_obj_set_pos(s->tile[i], x + (CELL - size) / 2, y + (CELL - size) / 2);
    lv_obj_set_width(s->lab[i], size); lv_obj_set_pos(s->lab[i], 0, (size - font_lh(merge_font(s->shown[i] == 0xff ? 0 : s->shown[i]))) / 2);
}
/* every tile in its own cell, at full size, showing board g */
static void merge_board(Merge *s, const Mg *g) { for (int i = 0; i < 16; i++) { merge_show(s, i, g->c[i]); merge_place(s, i, cell_x(i), cell_y(i), CELL); } }
static i32 merge_pop_size(int grow, int f) {
    if (grow) { switch (f) { case 0: return 24; case 1: return 34; case 2: return 44; case 3: return 50; case 4: return 53; default: return CELL; } }
    switch (f) { case 0: return 60; case 1: return 62; case 2: return 60; case 3: return 57; case 4: return 55; default: return CELL; }
}
/* the picture of frame s->frame */
static void merge_frame(Merge *s) {
    int f = s->frame;
    if (f < SLIDE_FRAMES) {                                      /* the old tiles on their way: frame f is (f + 1) / SLIDE_FRAMES of the way */
        for (int i = 0; i < 16; i++) {
            int d = s->dest[i]; if (d < 0 || d == i) continue;
            merge_place(s, i, cell_x(i) + (cell_x(d) - cell_x(i)) * (f + 1) / SLIDE_FRAMES, cell_y(i) + (cell_y(d) - cell_y(i)) * (f + 1) / SLIDE_FRAMES, CELL);
        }
        return;
    }
    if (f == SLIDE_FRAMES) merge_board(s, &s->g);                /* arrived: the new board, merged tiles with their new value */
    for (int i = 0; i < 16; i++) if ((s->pop | s->grow) >> i & 1) merge_place(s, i, cell_x(i), cell_y(i), merge_pop_size(s->grow >> i & 1, f - SLIDE_FRAMES));
}
static void merge_anim_stop(Merge *s) {
    if (s->anim) lv_timer_del(s->anim);
    s->anim = 0; s->pop = s->grow = 0; merge_board(s, &s->g);  /* the end of any animation: the board as it is */
}
static void merge_anim(lv_timer_t *t) {
    Merge *s = (Merge *)timer_user_data(t);
    if (++s->frame >= SLIDE_FRAMES + POP_FRAMES) { merge_anim_stop(s); return; }    /* the last frame deletes this timer */
    merge_frame(s);
}
static void merge_render(Merge *s) {
    if (!s->anim) merge_board(s, &s->g);
    char b[TXT_MAX], *p = put(b, "Score "); putn(p, s->g.score, 1); set_txt(s->l_score, s->t_score, b);
    p = put(b, "Best "); putn(p, s->best, 1); set_txt(s->l_best, s->t_best, b);
    set_bg_color(s->b_undo, s->can_undo ? C_BTN : C_BTN_OFF);
    set_txt(s->l_new, s->t_new, s->armed ? "Sure?" : "New");
    set_bg_color(s->b_new, s->armed ? C_WARN : s->over ? C_BTN : C_BTN_OFF);
    set_txt(s->l_hint, s->t_hint, s->over ? "No moves left" : "Swipe on the board");
    set_text_color(s->l_hint, s->over ? C_WARN : C_MUTED);
}
static void merge_changed(Merge *s) { if (s->g.score > s->best) s->best = s->g.score; s->dirty = 1; s->dirty_t = lv_tick_get(); }
static void merge_save(Merge *s) {
    MergeFile f; f.magic = MERGE_MAGIC; mcopy(f.c, s->g.c, 16); f.score = s->g.score; f.best = s->best; blob_save(MERGE_PATH, &f, sizeof f);
}
static void merge_flush(Merge *s) { if (s->dirty) { s->dirty = 0; merge_save(s); } }
static void merge_new(Merge *s) {
    fill8(&s->g, 0, sizeof s->g); mg_spawn(&s->g, merge_rand(s)); mg_spawn(&s->g, merge_rand(s));
    s->can_undo = 0; s->over = 0; s->armed = 0; merge_changed(s);
}
static void merge_move(Merge *s, int dir) {
    if (s->over) return;
    Mg before = s->g;
    if (s->anim) merge_anim_stop(s);                             /* a quick second swipe: the last animation ends at once */
    u32 pop; signed char dest[16]; if (!mg_slide_m(&s->g, dir, &pop, dest)) return;    /* nothing moved: no new tile, nothing to undo */
    s->undo = before; s->can_undo = 1; s->armed = 0;
    int at = mg_spawn(&s->g, merge_rand(s));
    if (!mg_can_move(&s->g)) { s->over = 1; motor_once(4, 1); }
    s->from = before; mcopy(s->dest, dest, 16); s->pop = pop; s->grow = at >= 0 ? 1u << at : 0; s->frame = 0;
    s->anim = lv_timer_create(merge_anim, ANIM_MS, s);           /* the tiles still show the old board: they slide from there */
    merge_changed(s); merge_render(s); merge_frame(s);
}
static void merge_gesture(lv_event_t *e) {
    Merge *s = (Merge *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_GESTURE) return;
    u32 d = lv_indev_get_gesture_dir(lv_indev_get_act());
    int dir = d == DIR_LEFT ? MG_LEFT : d == DIR_RIGHT ? MG_RIGHT : d == DIR_TOP ? MG_UP : d == DIR_BOTTOM ? MG_DOWN : -1;
    ui_gesture_consume();                                        /* the swipe was ours: the window manager does not see it */
    if (dir >= 0) merge_move(s, dir);
}
static void merge_click(lv_event_t *e) {
    Merge *s = (Merge *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    if (s->anim) merge_anim_stop(s);
    if (t == s->b_undo) {
        if (!s->can_undo) return;
        s->g = s->undo; s->can_undo = 0; s->over = 0; s->armed = 0; motor_once(1, 1); merge_changed(s);
    } else if (t == s->b_new) {
        if (s->armed || s->over || !s->g.score) { merge_new(s); motor_once(4, 1); }            /* a game going on asks first; a finished or untouched one starts over at once */
        else { s->armed = 1; s->armed_t = lv_tick_get(); motor_once(1, 1); }
    }
    merge_render(s);
}
static void merge_tick(lv_timer_t *t) {
    Merge *s = (Merge *)timer_user_data(t); u32 now = lv_tick_get();
    if (s->armed && now - s->armed_t > 2500) { s->armed = 0; merge_render(s); }
    if (s->dirty && now - s->dirty_t > 3000) merge_flush(s);
}

static void *merge_create(lv_obj_t *root) {
    Merge *s = (Merge *)app_malloc(sizeof(Merge)); if (!s) return 0;
    fill8(s, 0, sizeof(Merge)); s->rng = lv_tick_get() | 1u;
    MergeFile f;
    if (blob_load(MERGE_PATH, &f, sizeof f) && f.magic == MERGE_MAGIC) {
        mcopy(s->g.c, f.c, 16); s->g.score = f.score; s->best = f.best >= f.score ? f.best : f.score;
        if (!mg_valid(&s->g)) fill8(&s->g, 0, sizeof s->g);
        else s->over = !mg_can_move(&s->g);
    }
    s->l_score = mk_text(root, 10, 12, 124, ROBOTO_MEDIUM(10), C_WHITE, ALIGN_LEFT, "");     /* 20 px: "Score 123456" stays on one line */
    s->l_best = mk_text(root, 122, 12, 124, ROBOTO_MEDIUM(10), C_MUTED, 3, "");           /* right-aligned */
    s->board = mk_box(root, BOARD_X, BOARD_Y, BOARD_W, BOARD_W, 14, C_CARD);
    lv_obj_clear_flag(s->board, FL_GESTURE_BUBBLE);              /* a swipe on the board is a move, not the host's back gesture */
    lv_obj_add_event_cb(s->board, merge_gesture, EV_GESTURE, s);
    for (int i = 0; i < 16; i++) { s->bg[i] = mk_box(s->board, cell_x(i), cell_y(i), CELL, CELL, 8, merge_color(0)); lv_obj_clear_flag(s->bg[i], FL_CLICKABLE); }   /* the empty cells */
    for (int i = 0; i < 16; i++) {                               /* the tiles, above them: the board takes the touch, so the gesture is the board's */
        s->tile[i] = mk_box(s->board, cell_x(i), cell_y(i), CELL, CELL, 8, merge_color(1)); lv_obj_clear_flag(s->tile[i], FL_CLICKABLE); lv_obj_add_flag(s->tile[i], FL_HIDDEN);
        s->lab[i] = mk_text(s->tile[i], 0, 10, CELL, 0, C_WHITE, ALIGN_CENTER, "");
    }
    fill8(s->shown, 0, 16);                                      /* the tiles start hidden: they show exponent 0 */
    s->b_undo = mk_pill(root, 6, 300, 118, "Undo", 0, merge_click, s);
    s->b_new = mk_pill(root, 132, 300, 118, "New", &s->l_new, merge_click, s);
    s->l_hint = mk_text(root, 0, 364, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, "");
    if (mg_top(&s->g) == 0) { merge_new(s); s->dirty = 0; }   /* no saved game: a new one (written after the first move) */
    s->timer = lv_timer_create(merge_tick, 500, s);
    merge_render(s);
    return s;
}
static int merge_back(void *st) { Merge *s = (Merge *)st; if (s->armed) { s->armed = 0; merge_render(s); return 1; } return 0; }
static void merge_destroy(void *st) { Merge *s = (Merge *)st; if (s->anim) lv_timer_del(s->anim); s->anim = 0; if (s->timer) lv_timer_del(s->timer); s->timer = 0; merge_flush(s); app_free(s); }
APP_EXPORT(merge, "Merge", 0, merge_create, merge_back, merge_destroy)
