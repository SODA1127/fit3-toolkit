/* SPDX-License-Identifier: Apache-2.0 */
/* merge.h: the rules of the Merge puzzle (apps/merge.c), with no LVGL, so that the PC can test them (test_merge.c).
 *
 * A 4 x 4 board of tiles, each a power of two kept as its exponent (0 empty, 1 = 2, 2 = 4, ...). A slide moves every tile as far as it goes in one direction; two equal tiles that meet become one
 * of the next power, once per move (2 2 2 2 -> 4 4, 4 4 8 -> 8 8), and the new tile's value is added to the score. After a move that changed the board one tile appears on an empty cell:
 * a 2, or one time in ten a 4. The game is over when no slide changes the board. Freestanding C: plain loops, no library calls. */
#ifndef F3_MERGE_H
#define F3_MERGE_H
#define MG_N 4
#define MG_MAXE 17                                               /* 2^17 = 131072: the largest tile a 4 x 4 board can hold */
enum { MG_LEFT, MG_RIGHT, MG_UP, MG_DOWN };
typedef struct { unsigned char c[MG_N * MG_N]; unsigned int score; } Mg;

/* the cell that is k-th from the edge the tiles move towards, on line `line` */
static int mg_at(int dir, int line, int k) {
    switch (dir) {
    case MG_LEFT: return line * MG_N + k;
    case MG_RIGHT: return line * MG_N + (MG_N - 1 - k);
    case MG_UP: return k * MG_N + line;
    default: return (MG_N - 1 - k) * MG_N + line;
    }
}
/* one move: 1 if the board changed (then the score has grown by the merged tiles), 0 if nothing moved. Optional, for the animation: *merged gets a bit per cell that holds a
 * merged tile, dest[cell] the cell each tile went to (-1 for an empty cell; the two tiles of a merge go to the same cell) */
static int mg_slide_m(Mg *g, int dir, unsigned int *merged, signed char *dest) {
    int moved = 0; if (merged) *merged = 0;
    if (dest) for (int i = 0; i < MG_N * MG_N; i++) dest[i] = -1;
    for (int line = 0; line < MG_N; line++) {
        unsigned char v[MG_N], out[MG_N], joined[MG_N]; int n = 0, m = 0, from[MG_N];
        for (int k = 0; k < MG_N; k++) { int at = mg_at(dir, line, k); unsigned char x = g->c[at]; if (x) { from[n] = at; v[n++] = x; } }
        for (int k = 0; k < MG_N; k++) { out[k] = 0; joined[k] = 0; }
        for (int i = 0; i < n; i++) {
            if (i + 1 < n && v[i] == v[i + 1] && v[i] < MG_MAXE) { if (dest) dest[from[i]] = dest[from[i + 1]] = (signed char)mg_at(dir, line, m);
                                                                     joined[m] = 1; out[m++] = (unsigned char)(v[i] + 1); g->score += 1u << (v[i] + 1); i++; }
            else { if (dest) dest[from[i]] = (signed char)mg_at(dir, line, m); out[m++] = v[i]; }
        }
        for (int k = 0; k < MG_N; k++) { int at = mg_at(dir, line, k); if (g->c[at] != out[k]) moved = 1; g->c[at] = out[k]; if (joined[k] && merged) *merged |= 1u << at; }
    }
    return moved;
}
static __attribute__((unused)) int mg_slide(Mg *g, int dir) { return mg_slide_m(g, dir, 0, 0); }
static int mg_empty(const Mg *g) { int n = 0; for (int i = 0; i < MG_N * MG_N; i++) n += !g->c[i]; return n; }
/* a slide would change the board: an empty cell, or two equal neighbours */
static int mg_can_move(const Mg *g) {
    for (int i = 0; i < MG_N * MG_N; i++) {
        if (!g->c[i]) return 1;
        if (i % MG_N < MG_N - 1 && g->c[i] == g->c[i + 1] && g->c[i] < MG_MAXE) return 1;
        if (i < MG_N * (MG_N - 1) && g->c[i] == g->c[i + MG_N] && g->c[i] < MG_MAXE) return 1;
    }
    return 0;
}
/* a new tile on the empty cell picked by r: a 2, or a 4 when (r >> 16) % 10 == 0. Returns its cell, -1 if the board is full */
static int mg_spawn(Mg *g, unsigned int r) {
    int n = mg_empty(g); if (!n) return -1;
    int pick = (int)(r % (unsigned int)n);
    for (int i = 0; i < MG_N * MG_N; i++) if (!g->c[i] && pick-- == 0) { g->c[i] = (r >> 16) % 10u == 0 ? 2 : 1; return i; }
    return -1;
}
static int mg_top(const Mg *g) { int t = 0; for (int i = 0; i < MG_N * MG_N; i++) if (g->c[i] > t) t = g->c[i]; return t; }
/* a board read from a file: every exponent in range */
static int mg_valid(const Mg *g) { for (int i = 0; i < MG_N * MG_N; i++) if (g->c[i] > MG_MAXE) return 0; return 1; }
#endif
