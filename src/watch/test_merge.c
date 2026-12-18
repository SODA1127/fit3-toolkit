/* SPDX-License-Identifier: Apache-2.0 */
/* test_merge.c: the rules of the Merge puzzle (merge.h) on the PC.
 *
 *   cc -O1 -fsanitize=address,undefined -Wall -I src/watch -o local/test_merge src/watch/test_merge.c && local/test_merge */
#include <stdio.h>
#include <string.h>
#include "merge.h"

static int fails, checks;
static void ok(const char *name, int cond) { checks++; if (!cond) fails++; printf("%s %s\n", cond ? "PASS" : "FAIL", name); }
/* a board from 16 tile values (0 = empty) */
static Mg board(const int *v) { Mg g; memset(&g, 0, sizeof g); for (int i = 0; i < 16; i++) { int e = 0; while (v[i] >> e > 1) e++; g.c[i] = (unsigned char)(v[i] ? e : 0); } return g; }
static int same(const Mg *g, const int *v) { Mg h = board(v); return memcmp(g->c, h.c, 16) == 0; }

int main(void) {
    { int a[16] = { 2,2,2,2, 4,4,8,0, 2,0,2,0, 0,0,0,2 }; Mg g = board(a);
      int r[16] = { 4,4,0,0, 8,8,0,0, 4,0,0,0, 2,0,0,0 };
      ok("left: 2 2 2 2 -> 4 4 (once per move), 4 4 8 -> 8 8, gaps close", mg_slide(&g, MG_LEFT) && same(&g, r));
      ok("... the score grows by the new tiles: 4 + 4 + 8 + 4 = 20", g.score == 20);
      Mg h = board(a); unsigned int mask = 0; signed char dest[16]; mg_slide_m(&h, MG_LEFT, &mask, dest);
      ok("the merged cells are reported: row 0 cells 0 and 1, row 1 cell 0 (its 8 only moved), row 2 cell 0", mask == ((1u << 0) | (1u << 1) | (1u << 4) | (1u << 8)));
      signed char want[16] = { 0,0,1,1, 4,4,5,-1, 8,-1,8,-1, -1,-1,-1,12 };
      ok("where each tile went: the pairs of a merge to one cell, the rest packed to the left, empty cells -1", memcmp(dest, want, 16) == 0); }
    { int a[16] = { 2,2,4,0, 0,0,0,0, 0,0,0,0, 0,0,0,0 }; Mg g = board(a);
      int r[16] = { 0,0,4,4, 0,0,0,0, 0,0,0,0, 0,0,0,0 };
      ok("right: 2 2 4 -> _ _ 4 4 (the pair nearest the edge first)", mg_slide(&g, MG_RIGHT) && same(&g, r)); }
    { int a[16] = { 2,0,0,0, 2,0,0,0, 4,0,0,0, 4,0,0,0 }; Mg g = board(a);
      int up[16] = { 4,0,0,0, 8,0,0,0, 0,0,0,0, 0,0,0,0 };
      ok("up: a column 2 2 4 4 -> 4 8", mg_slide(&g, MG_UP) && same(&g, up));
      int dn[16] = { 0,0,0,0, 0,0,0,0, 4,0,0,0, 8,0,0,0 };
      ok("down: the same column moves to the bottom", mg_slide(&g, MG_DOWN) && same(&g, dn)); }
    { int a[16] = { 2,4,8,16, 0,0,0,0, 0,0,0,0, 0,0,0,0 }; Mg g = board(a);
      ok("a slide that moves nothing returns 0 and keeps the score", !mg_slide(&g, MG_LEFT) && g.score == 0 && same(&g, a)); }
    { int a[16] = { 4,2,2,0, 0,0,0,0, 0,0,0,0, 0,0,0,0 }; Mg g = board(a);
      int r[16] = { 4,4,0,0, 0,0,0,0, 0,0,0,0, 0,0,0,0 };
      ok("a merged tile does not merge again in the same move: 4 2 2 -> 4 4", mg_slide(&g, MG_LEFT) && same(&g, r)); }
    { int a[16] = { 2,4,2,4, 4,2,4,2, 2,4,2,4, 4,2,4,2 }; Mg g = board(a);
      ok("a full board with no equal neighbours: game over", !mg_can_move(&g));
      g.c[15] = g.c[14]; ok("two equal neighbours in a row: a move is possible", mg_can_move(&g));
      g = board(a); g.c[12] = g.c[8]; ok("two equal neighbours in a column: a move is possible", mg_can_move(&g));
      g = board(a); g.c[5] = 0; ok("an empty cell: a move is possible", mg_can_move(&g)); }
    { Mg g; memset(&g, 0, sizeof g); int seen2 = 0, seen4 = 0;
      for (unsigned int r = 0; r < 2000000u; r += 7919u) { Mg h = g; int at = mg_spawn(&h, r); if (at < 0 || mg_empty(&h) != 15) { seen2 = -1000; break; } seen2 += h.c[at] == 1; seen4 += h.c[at] == 2; }
      ok("a spawn fills one empty cell with a 2 or a 4, mostly 2", seen2 > 0 && seen4 > 0 && seen2 > 5 * seen4);
      int a[16] = { 2,4,2,4, 4,2,4,2, 2,4,2,4, 4,2,4,2 }; Mg f = board(a); ok("a full board takes no new tile", mg_spawn(&f, 12345) == -1);
      int b[16] = { 2,4,2,4, 4,2,4,2, 2,4,0,4, 4,2,4,2 }; Mg one = board(b); ok("the only empty cell is the one filled", mg_spawn(&one, 99) == 10 && mg_empty(&one) == 0); }
    { Mg g; memset(&g, 0, sizeof g); g.c[0] = g.c[1] = MG_MAXE;
      ok("two of the largest tile do not merge past it", mg_slide(&g, MG_LEFT) == 0 && g.c[0] == MG_MAXE && g.c[1] == MG_MAXE);
      g.c[2] = MG_MAXE + 1; ok("an exponent out of range is not a valid board", !mg_valid(&g)); }
    { /* a long random game: the board stays valid, the score only grows, and the game ends */
      Mg g; memset(&g, 0, sizeof g); unsigned int x = 2463534242u, last = 0; int moves = 0, bad = 0;
      mg_spawn(&g, x); mg_spawn(&g, x * 7u + 1u);
      while (mg_can_move(&g) && moves < 100000) {
          x ^= x << 13; x ^= x >> 17; x ^= x << 5;
          if (mg_slide(&g, (int)(x & 3u))) { mg_spawn(&g, x >> 2); moves++; }
          if (!mg_valid(&g) || g.score < last) bad = 1;
          last = g.score;
      }
      printf("     (random game: %d moves, score %u, top tile %u)\n", moves, g.score, 1u << mg_top(&g));
      ok("a random game ends, the board stays valid and the score never shrinks", !bad && !mg_can_move(&g)); }
    printf("%d/%d passed\n", checks - fails, checks);
    return fails != 0;
}
