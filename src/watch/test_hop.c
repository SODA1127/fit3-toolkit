/* SPDX-License-Identifier: Apache-2.0 */
/* test_hop.c: the rules of Hop (hop.h) and its stages (hop_levels.h) on the PC.
 *
 *   cc -O1 -fsanitize=address,undefined -Wall -I src/watch -o local/test_hop src/watch/test_hop.c && local/test_hop */
#include <stdio.h>
#include <string.h>
typedef unsigned int u32; typedef unsigned short u16; typedef unsigned char u8; typedef int i32;
#include "hop.h"
#include "hop_levels.h"

static int fails, checks;
static void ok(const char *name, int cond) { checks++; if (!cond) fails++; printf("%s %s\n", cond ? "PASS" : "FAIL", name); }

static u8 grid[(60 * HOP_ROWS * 2 + 7) / 8];
static void put(int c, int r, int v) { u32 i = (u32)c * HOP_ROWS + (u32)r; grid[i >> 2] = (u8)((grid[i >> 2] & ~(3 << ((i & 3) * 2))) | v << ((i & 3) * 2)); }
static void ground(int a, int b, int h) { for (int c = a; c < b; c++) for (int r = HOP_ROWS - h; r < HOP_ROWS; r++) put(c, r, 1); }
static HopLevel lvl(int goal) { HopLevel L = {grid, 60, (u16)goal, 0, 0, 0, 0, "t"}; return L; }

/* the highest Pip goes and how far it goes until it lands again, with the touch held for `hold` steps */
static void arc(int hold, i32 *up, i32 *across) {
    memset(grid, 0, sizeof grid); ground(0, 60, 2); HopLevel L = lvl(59); Hop h; hop_start(&h, &L);
    i32 y0 = h.y, x0 = h.x, top = h.y; hop_step(&h, 1, 1);
    for (int i = 1; i < 200; i++) { hop_step(&h, i < hold, 0); if (h.y < top) top = h.y; if (h.ground) break; }
    *up = (y0 - top) / HOP_S; *across = (h.x - x0) / HOP_S;
}

int main(void) {
    memset(grid, 0, sizeof grid); ground(0, 60, 3); HopLevel L = lvl(50); Hop h; hop_start(&h, &L);
    ok("Pip starts on the ground of the third column", h.ground && h.y + PH == (HOP_ROWS - 3) * TU && h.x / TU == 2);
    i32 x = h.x; for (int i = 0; i < 60; i++) hop_step(&h, 0, 0);
    ok("it runs right by itself, 90 px a second, staying on the ground", h.x - x == 60 * RUN && h.ground && h.y + PH == (HOP_ROWS - 3) * TU);
    i32 up, across; arc(0, &up, &across); i32 up2, across2; arc(99, &up2, &across2);
    printf("  a tap: %d px up, %d px across; held: %d px up, %d px across\n", up, across, up2, across2);
    ok("a tap jumps about 3 tiles; held, over 4 tiles up and 3.5 across", up >= 44 && up < 56 && up2 > 64 && across2 > 56);

    memset(grid, 0, sizeof grid); ground(0, 10, 3); ground(13, 60, 3); L = lvl(50); hop_start(&h, &L);
    while (h.x < 9 * TU) hop_step(&h, 0, 0);
    int ev = 0; for (int i = 0; i < 200 && !h.dead; i++) ev |= hop_step(&h, 0, 0);
    ok("without a jump a pit ends the try", h.dead && (ev & HOP_DIED));
    hop_start(&h, &L); while (h.x < 8 * TU + 8 * HOP_S) hop_step(&h, 0, 0);
    hop_step(&h, 1, 1); for (int i = 0; i < 120; i++) hop_step(&h, 1, 0);
    ok("a held jump just before it crosses a pit of 3", !h.dead && h.ground && h.x > 13 * TU);
    hop_start(&h, &L); while (h.x < 10 * TU + 4 * HOP_S) hop_step(&h, 0, 0);
    hop_step(&h, 1, 1); ok("a jump is still allowed a moment after the edge", h.vy < 0);

    memset(grid, 0, sizeof grid); ground(0, 12, 3); ground(12, 60, 6); L = lvl(50); hop_start(&h, &L);
    for (int i = 0; i < 200; i++) hop_step(&h, 0, 0);
    ok("a step of 3 tiles stops it: it waits at the wall", h.wall && h.x + PW == 12 * TU);
    hop_step(&h, 1, 1); for (int i = 0; i < 80; i++) hop_step(&h, 1, 0);
    ok("... and a held jump gets it up", h.x > 12 * TU && h.y + PH == (HOP_ROWS - 6) * TU);
    memset(grid, 0, sizeof grid); ground(0, 60, 3); L = lvl(50); hop_start(&h, &L);
    hop_step(&h, 0, 1); while (!(h.vy > 0 && (HOP_ROWS - 3) * TU - (h.y + PH) < 3 * h.vy)) hop_step(&h, 0, 0);
    int again = 0; hop_step(&h, 0, 1); for (int i = 0; i < 6; i++) if (hop_step(&h, 0, 0) & HOP_JUMPED) again = 1;
    ok("a tap just before landing is kept: it jumps on landing", again);

    memset(grid, 0, sizeof grid); ground(0, 60, 3); put(8, HOP_ROWS - 6, 2);
    static const u8 coin[] = {10, HOP_ROWS - 4}; L = lvl(50); L.coins = coin; L.nc = 1; hop_start(&h, &L);
    ev = 0; for (int i = 0; i < 200; i++) ev |= hop_step(&h, 0, 0);
    ok("a coin in its way is taken once", h.coins == 1 && hop_has(&h, 0) && (ev & HOP_COIN));
    hop_start(&h, &L); while (h.x < 7 * TU) hop_step(&h, 0, 0);
    hop_step(&h, 1, 1); i32 top = h.y; for (int i = 0; i < 40; i++) { hop_step(&h, 1, 0); if (h.y < top) top = h.y; }
    ok("a block above stops the jump at its underside", top >= (HOP_ROWS - 5) * TU - 2 * HOP_S && !h.dead);

    static const u8 walker[] = {14, HOP_ROWS - 4};
    memset(grid, 0, sizeof grid); ground(0, 60, 3); L = lvl(50); L.enemies = walker; L.ne = 1; hop_start(&h, &L);
    ev = 0; for (int i = 0; i < 400 && !h.dead; i++) ev |= hop_step(&h, 0, 0);
    ok("a walker touched from the side ends the try", h.dead && (ev & HOP_DIED));
    hop_start(&h, &L); ev = 0;
    for (int i = 0; i < 400 && !h.dead && !(ev & HOP_STOMP); i++) { i32 d = h.e[0].x - h.x; ev |= hop_step(&h, 0, d < 52 * HOP_S && d > 40 * HOP_S && h.ground); }
    ok("a hop on its head clears it and bounces", (ev & HOP_STOMP) && !h.e[0].alive && h.vy < 0 && !h.dead);
    memset(grid, 0, sizeof grid); ground(0, 20, 3); ground(20, 22, 6); ground(22, 60, 3); L = lvl(50); L.enemies = walker; L.ne = 1; hop_start(&h, &L);
    h.x = 40 * TU; int turns = 0; signed char d0 = h.e[0].dir;
    for (int i = 0; i < 3000; i++) { hop_mob(&h, &h.e[0]); if (h.e[0].dir != d0) { turns++; d0 = h.e[0].dir; } if (h.e[0].x + EW > 20 * TU || h.e[0].x < 0) break; }
    ok("a walker turns at the walls and keeps to its ground", h.e[0].alive && turns >= 2 && h.e[0].x + EW <= 20 * TU && h.e[0].x >= 0);

    memset(grid, 0, sizeof grid); ground(0, 60, 3); L = lvl(20); hop_start(&h, &L);
    ev = 0; for (int i = 0; i < 1000 && !h.won; i++) ev |= hop_step(&h, 0, 0);
    ok("the door clears the stage, and then nothing moves", h.won && (ev & HOP_WON) && hop_step(&h, 1, 1) == 0);
    ok("the camera keeps Pip left of the middle and within the stage", hop_camera(&h, 256 * HOP_S) == h.x - 80 * HOP_S || hop_camera(&h, 256 * HOP_S) == 60 * TU - 256 * HOP_S);

    /* the stages: a simple player (held jumps before pits, walls and walkers) gets through each */
    for (int k = 0; k < HOP_NLEVELS; k++) {
        HopLevel S; hop_level(k, &S); hop_start(&h, &S); int jumps = 0, holdn = 0;
        for (int i = 0; i < 60 * 120 && !h.dead && !h.won; i++) {
            int c = (h.x + PW) / TU, need = 0, r = (h.y + PH) / TU;
            for (int d = 0; d <= 1; d++) { if (!hop_tile(&S, c + d, r) && d == 0) need = 1; if (hop_tile(&S, c + d, r - 1)) need = 1; }       /* at the edge, or a wall a tile ahead */
            for (int j = 0; j < h.ne; j++) if (h.e[j].alive && h.e[j].x > h.x && h.e[j].x - h.x < 40 * HOP_S && h.e[j].y + EH > h.y) need = 1;
            int tap = need && h.ground; if (tap) { jumps++; holdn = HOLD; }
            hop_step(&h, holdn > 0, tap); if (holdn) holdn--;
        }
        char name[120]; snprintf(name, sizeof name, "stage %d (%s) can be cleared: %d jumps, %d coins of %d (ended at column %d)", k + 1, S.name, jumps, h.coins, S.nc, h.x / TU); ok(name, h.won);
    }
    printf("%d/%d passed\n", checks - fails, checks); return fails != 0;
}
