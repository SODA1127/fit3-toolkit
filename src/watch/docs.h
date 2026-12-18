/* SPDX-License-Identifier: Apache-2.0 */
/* docs.h: the Docs app's files (the phone side: src/device/docsfile.py). All little-endian.
 *
 * /user/doc0.txt .. /user/doc7.txt: the documents as plain UTF-8 text (the phone turns Markdown into text and takes the text out of a PDF).
 * /user/docs.bin, written by the phone after the documents it names:
 *   "DOX1", u32 seq, u16 n, u16 len (the whole file), u16 sum of bytes 16..len-1, u16 0,
 *   n entries: u8 slot (0..7), u8 kind (low nibble: 0 text, 1 Markdown, 2 PDF; high nibble: its images), u32 size (bytes of doc<slot>.txt), u8 title length, title (UTF-8)
 * /user/di<slot>_<n>.bin: image n of a document (n from 1), marked in its text by a line "[image n...]": "DIM1", u16 w, u16 h (at most 236 x 300), then
 *   LV_IMG_CF_INDEXED_4BIT: 16 palette entries (B, G, R, A) and 4 bits a pixel, the left one in the high nibble, rows padded to a byte.
 * The phone writes a new document into a slot no entry names, so a document shown is never changed under the reader. */
#include "ui.h"
#define DX_F static __attribute__((unused))
#define DX_MAGIC 0x31584f44u                                     /* "DOX1" */
#define DX_MAX 8
#define DX_IDX "/user/docs.bin"
#define DX_IDX_MAX 1024

typedef struct { u8 slot, kind, nimg, tlen; u32 size; const char *title; } DxDoc;
#define DX_IMG_W 236
#define DX_IMG_H 300

DX_F u32 dx_u16(const u8 *p) { return p[0] | p[1] << 8; }
DX_F u32 dx_u32(const u8 *p) { return p[0] | p[1] << 8 | p[2] << 16 | (u32)p[3] << 24; }
/* the number of documents of a whole index (n bytes), or -1 when it is not one */
DX_F int dx_check(const u8 *b, u32 n) {
    if (n < 16 || dx_u32(b) != DX_MAGIC || dx_u16(b + 10) != n) return -1;
    u32 sum = 0; for (u32 i = 16; i < n; i++) sum += b[i];
    if ((sum & 0xffff) != dx_u16(b + 12)) return -1;
    u32 k = dx_u16(b + 8), p = 16; if (k > DX_MAX) return -1;
    for (u32 i = 0; i < k; i++) { if (p + 7 > n || b[p] >= DX_MAX) return -1; p += 7 + b[p + 6]; if (p > n) return -1; }
    return p == n ? (int)k : -1;
}
/* entry i of a checked index */
DX_F void dx_doc(const u8 *b, u32 i, DxDoc *d) {
    u32 p = 16; while (i--) p += 7 + b[p + 6];
    d->slot = b[p]; d->kind = b[p + 1] & 15; d->nimg = b[p + 1] >> 4; d->size = dx_u32(b + p + 2); d->tlen = b[p + 6]; d->title = (const char *)b + p + 7;
}
DX_F void dx_path(char *t, u32 slot) { const char *a = "/user/doc"; u32 i = 0; while (a[i]) { t[i] = a[i]; i++; } t[i++] = (char)('0' + slot); t[i++] = '.'; t[i++] = 't'; t[i++] = 'x'; t[i++] = 't'; t[i] = 0; }
/* the start of the page after the one at `off`: at most `max` bytes on, at the last line break of its last quarter, else at a character */
DX_F u32 dx_next(const u8 *b, u32 got, u32 max) {
    if (got <= max) return got;
    u32 e = max; for (u32 i = max; i > max - max / 4; i--) if (b[i - 1] == '\n') return i;
    while (e && (b[e] & 0xc0) == 0x80) e--;
    return e;
}
