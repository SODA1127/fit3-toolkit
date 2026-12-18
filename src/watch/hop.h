/* SPDX-License-Identifier: Apache-2.0 */
/* hop.h: the rules of Hop, a small platformer of our own (apps/hop.c draws it; test_hop.c checks the rules on the host).
 *
 * Pip runs to the right by itself; a tap jumps, and holding the touch jumps higher. Coins count, a hop on a walker's head
 * clears it, touching one from the side or falling in a pit ends the try, the door at the end clears the stage.
 * A stage is a grid of 16 px tiles, HOP_ROWS high (row 0 at the top), two bits a tile (0 sky, 1 ground, 2 block), column by column.
 * Positions are in 1/16 px; one step is 1/60 s. */
#ifndef HOP_H
#define HOP_H
/* no LVGL and no includes: the includer has u8, u16, u32, i32 (ui.h on the watch, test_hop.c on the PC) */
#define HOP_F static __attribute__((unused))

#define HOP_ROWS 18
#define HOP_T 16                                                  /* px a tile */
#define HOP_S 16                                                  /* units a px */
#define TU (HOP_T * HOP_S)
#define HOP_MAXE 16
#define HOP_MAXC 64
#define PW (12 * HOP_S)                                           /* Pip: 12 x 14 px */
#define PH (14 * HOP_S)
#define EW (14 * HOP_S)                                           /* a walker: 14 x 12 px */
#define EH (12 * HOP_S)
#define RUN 24                                                    /* 1.5 px a step: 90 px/s */
#define WALK 7
#define GRAV 6
#define GRAV_HOLD 3                                               /* while the touch is held on the way up */
#define HOLD 15                                                   /* steps a held touch lifts */
#define JUMP 98
#define BOUNCE 72
#define VMAX 112
#define GRACE 6                                                   /* steps a tap is kept before landing, and a jump still allowed after a ledge */

enum { HOP_JUMPED = 1, HOP_COIN = 2, HOP_STOMP = 4, HOP_DIED = 8, HOP_WON = 16 };

typedef struct { const u8 *tiles; u16 w, goal; u8 nc, ne; const u8 *coins, *enemies; const char *name; } HopLevel;   /* coins, enemies: col, row pairs */
typedef struct { i32 x, y, vy; signed char dir; u8 alive, seen; } HopMob;
typedef struct {
    const HopLevel *L;
    i32 x, y, vy; int ground, hold, buf, coyote, dead, won, wall;
    HopMob e[HOP_MAXE]; int ne;
    u8 got[HOP_MAXC / 8]; int coins;
    u32 steps;
} Hop;

HOP_F int hop_tile(const HopLevel *L, i32 col, i32 row) {
    if (col < 0) return 1;                                        /* a wall at the start */
    if (col >= L->w || row < 0 || row >= HOP_ROWS) return 0;      /* open past the end, above, and below (a pit) */
    u32 i = (u32)col * HOP_ROWS + (u32)row; return (L->tiles[i >> 2] >> ((i & 3) * 2)) & 3;
}
HOP_F i32 hop_div(i32 v) { return v < 0 ? -((-v + TU - 1) / TU) : v / TU; }    /* the tile of a position, rounding down below zero too */
/* 1 when the box at (x, y), w x h units, overlaps no ground or block */
HOP_F int hop_free(const HopLevel *L, i32 x, i32 y, i32 w, i32 h) {
    for (i32 c = hop_div(x); c <= hop_div(x + w - 1); c++)
        for (i32 r = hop_div(y); r <= hop_div(y + h - 1); r++) if (hop_tile(L, c, r)) return 0;
    return 1;
}
HOP_F void hop_start(Hop *h, const HopLevel *L) {
    u8 *p = (u8 *)h; for (u32 i = 0; i < sizeof *h; i++) p[i] = 0;
    h->L = L; h->x = 2 * TU + 2 * HOP_S;
    i32 r = 0; while (r < HOP_ROWS && !hop_tile(L, 2, r)) r++;    /* on the ground of the third column */
    h->y = r * TU - PH; h->ground = 1;
    h->ne = L->ne > HOP_MAXE ? HOP_MAXE : L->ne;
    for (int i = 0; i < h->ne; i++) { HopMob *e = &h->e[i]; e->x = L->enemies[2 * i] * TU + (TU - EW) / 2; e->y = (L->enemies[2 * i + 1] + 1) * TU - EH; e->dir = -1; e->alive = 1; }
}
HOP_F int hop_has(const Hop *h, int i) { return (h->got[i >> 3] >> (i & 7)) & 1; }
static int hop_hit(i32 ax, i32 ay, i32 aw, i32 ah, i32 bx, i32 by, i32 bw, i32 bh) { return ax < bx + bw && bx < ax + aw && ay < by + bh && by < ay + ah; }

static void hop_mob(Hop *h, HopMob *e) {
    const HopLevel *L = h->L;
    if (!e->seen) { if (e->x - h->x > 20 * TU) return; e->seen = 1; }    /* it starts walking once Pip is near */
    i32 nx = e->x + e->dir * WALK;
    i32 foot = e->dir < 0 ? nx : nx + EW - 1;                     /* turns at a wall and at the edge of what it walks on */
    if (!hop_free(L, nx, e->y, EW, EH) || (hop_tile(L, hop_div(foot), hop_div(e->y + EH)) == 0 && !hop_free(L, e->x, e->y + 1, EW, EH))) e->dir = (signed char)-e->dir;
    else e->x = nx;
    e->vy += GRAV; if (e->vy > VMAX) e->vy = VMAX;
    i32 ny = e->y + e->vy;
    if (hop_free(L, e->x, ny, EW, EH)) e->y = ny; else { e->y = (hop_div(ny + EH - 1)) * TU - EH; e->vy = 0; }
    if (e->y > HOP_ROWS * TU) e->alive = 0;
}

/* one step: `held` the touch is down now, `tap` it went down since the last step. Returns the HOP_ events of the step */
HOP_F int hop_step(Hop *h, int held, int tap) {
    const HopLevel *L = h->L; int ev = 0;
    if (h->dead || h->won) return 0;
    h->steps++;
    if (tap) h->buf = GRACE; else if (h->buf) h->buf--;
    if (h->ground) h->coyote = GRACE; else if (h->coyote) h->coyote--;
    if (h->buf && h->coyote) { h->vy = -JUMP; h->hold = HOLD; h->buf = h->coyote = 0; h->ground = 0; ev |= HOP_JUMPED; }
    if (!held) h->hold = 0;
    int g = h->hold && h->vy < 0 ? GRAV_HOLD : GRAV; if (h->hold) h->hold--;
    h->vy += g; if (h->vy > VMAX) h->vy = VMAX;
    i32 nx = h->x + RUN;                                          /* running: against a wall it waits there */
    if (hop_free(L, nx, h->y, PW, PH)) { h->x = nx; h->wall = 0; } else { h->x = hop_div(nx + PW - 1) * TU - PW; h->wall = 1; }
    i32 ny = h->y + h->vy, was = h->y + PH, fell = h->vy > 0;      /* (a landing on ground and on a head in one step is still a hop on the head) */
    if (hop_free(L, h->x, ny, PW, PH)) { h->y = ny; h->ground = 0; }
    else if (h->vy > 0) { h->y = hop_div(ny + PH - 1) * TU - PH; h->vy = 0; h->ground = 1; }
    else { h->y = (hop_div(ny) + 1) * TU; h->vy = 0; h->hold = 0; }
    for (int i = 0; i < L->nc && i < HOP_MAXC; i++) if (!hop_has(h, i)) {
        i32 cx = L->coins[2 * i] * TU + 3 * HOP_S, cy = L->coins[2 * i + 1] * TU + 3 * HOP_S;
        if (hop_hit(h->x, h->y, PW, PH, cx, cy, 10 * HOP_S, 10 * HOP_S)) { h->got[i >> 3] |= (u8)(1 << (i & 7)); h->coins++; ev |= HOP_COIN; }
    }
    for (int i = 0; i < h->ne; i++) {
        HopMob *e = &h->e[i]; if (!e->alive) continue;
        hop_mob(h, e);
        if (!e->alive || !hop_hit(h->x, h->y, PW, PH, e->x, e->y, EW, EH)) continue;
        if (fell && was <= e->y + 4 * HOP_S) { e->alive = 0; h->vy = -BOUNCE; h->hold = held ? HOLD / 2 : 0; ev |= HOP_STOMP; }    /* from above: it is cleared */
        else { h->dead = 1; return ev | HOP_DIED; }
    }
    if (h->y > (HOP_ROWS + 1) * TU) { h->dead = 1; return ev | HOP_DIED; }
    if (h->x + PW >= L->goal * TU + TU / 2) { h->won = 1; ev |= HOP_WON; }
    return ev;
}
/* the left edge of the view (units), Pip a little left of the middle, within the stage */
HOP_F i32 hop_camera(const Hop *h, i32 view_w) {
    i32 c = h->x - 80 * HOP_S, max = h->L->w * TU - view_w;
    if (c > max) c = max;
    return c < 0 ? 0 : c;
}
#endif
