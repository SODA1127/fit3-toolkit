/* SPDX-License-Identifier: Apache-2.0 */
/* chat.h: the two files of the Chat app (apps/chat.c), with no LVGL, so that the PC can test them (test_chat.c). The phone writes the format with src/device/chatfile.py.
 *
 * /user/chatin.bin, written by the phone: the chat rooms it saw in its notifications, newest first, each with its last messages, oldest first. Little endian:
 *   0  u32 magic "CHI1"     4  u32 seq (grows with every write)     8  u32 ack (the last outbox id the phone has handled)
 *   12 u16 length of the file   14 u16 sum of the bytes 20..length-1 (mod 65536: a file caught half written fails it)   16 u8 rooms   17..19 0
 *   20 the rooms: u32 key, u8 flags (CH_GROUP, CH_REPLY, CH_SELF), u8 unread, u8 messages, u8 title length, the title (UTF-8), then each message:
 *      u8 who (CH_THEM, CH_ME, CH_FAILED), u8 sender length, u16 text length, u16 minute of the day (0xffff: unknown), the sender, the text
 * /user/chatout.bin, written by the watch: the replies typed on it that the phone has not handled yet:
 *   0 u32 magic "CHO1"   4 u16 entries   6 u16 length of the file   8 the entries: u32 id, u32 room key, u16 text length, the text
 * The phone reads it, sends each reply whose id is above the last it handled, and writes that id as `ack`; the watch then drops those entries. Freestanding C: plain loops. */
#ifndef F3_CHAT_H
#define F3_CHAT_H
#define CH_IN_MAGIC 0x31494843u                                  /* "CHI1" */
#define CH_OUT_MAGIC 0x314f4843u                                 /* "CHO1" */
#define CH_IN_MAX 16384u                                         /* the largest chatin.bin the watch reads */
#define CH_OUT_MAX 1200u                                         /* chatout.bin: a few replies */
#define CH_OUT_ENTRIES 4
enum { CH_GROUP = 1, CH_REPLY = 2, CH_SELF = 4 };
enum { CH_THEM = 0, CH_ME = 1, CH_FAILED = 2 };
typedef unsigned char ch_u8;
#define CH_F static __attribute__((unused))
typedef struct { unsigned int key; ch_u8 flags, unread, nmsg, tlen; const char *title; const ch_u8 *msgs; } ChRoom;
typedef struct { ch_u8 who, slen; unsigned short tlen, minute; const char *sender, *text; } ChMsg;

CH_F unsigned int ch_u16(const ch_u8 *p) { return (unsigned int)p[0] | (unsigned int)p[1] << 8; }
CH_F unsigned int ch_u32(const ch_u8 *p) { return ch_u16(p) | ch_u16(p + 2) << 16; }
CH_F void ch_w16(ch_u8 *p, unsigned int v) { p[0] = (ch_u8)v; p[1] = (ch_u8)(v >> 8); }
CH_F void ch_w32(ch_u8 *p, unsigned int v) { ch_w16(p, v); ch_w16(p + 2, v >> 16); }

/* reads one message at p (end: the end of the file): the next message, 0 if it does not fit */
static const ch_u8 *ch_msg(const ch_u8 *p, const ch_u8 *end, ChMsg *m) {
    if (end - p < 6) return 0;
    m->who = p[0]; m->slen = p[1]; m->tlen = (unsigned short)ch_u16(p + 2); m->minute = (unsigned short)ch_u16(p + 4);
    if (end - p - 6 < (long)m->slen + m->tlen) return 0;
    m->sender = (const char *)p + 6; m->text = m->sender + m->slen;
    return p + 6 + m->slen + m->tlen;
}
/* reads the room at p: the next room, 0 if it does not fit */
static const ch_u8 *ch_room(const ch_u8 *p, const ch_u8 *end, ChRoom *r) {
    if (end - p < 8) return 0;
    r->key = ch_u32(p); r->flags = p[4]; r->unread = p[5]; r->nmsg = p[6]; r->tlen = p[7];
    if (end - p - 8 < (long)r->tlen) return 0;
    r->title = (const char *)p + 8; r->msgs = p + 8 + r->tlen;
    const ch_u8 *q = r->msgs; ChMsg m;
    for (int i = 0; i < r->nmsg; i++) if (!(q = ch_msg(q, end, &m))) return 0;
    return q;
}
/* a whole chatin.bin of n bytes: the number of rooms, -1 if the file is not one (wrong magic or length, a bad sum, a room or message that runs past the end) */
CH_F int ch_check(const ch_u8 *b, unsigned int n) {
    if (n < 20 || ch_u32(b) != CH_IN_MAGIC || ch_u16(b + 12) != n || n > CH_IN_MAX) return -1;
    unsigned int sum = 0; for (unsigned int i = 20; i < n; i++) sum += b[i];
    if ((sum & 0xffffu) != ch_u16(b + 14)) return -1;
    const ch_u8 *p = b + 20, *end = b + n; ChRoom r;
    for (int i = 0; i < b[16]; i++) if (!(p = ch_room(p, end, &r))) return -1;
    return p == end ? b[16] : -1;
}
/* the i-th room of a checked file */
CH_F int ch_room_at(const ch_u8 *b, int i, ChRoom *r) {
    const ch_u8 *p = b + 20, *end = b + ch_u16(b + 12);
    for (int k = 0; k <= i; k++) { if (k >= b[16] || !(p = ch_room(p, end, r))) return 0; }
    return 1;
}
/* the last message of a room (0 if it has none) */
CH_F int ch_last(const ChRoom *r, const ch_u8 *end, ChMsg *m) {
    const ch_u8 *q = r->msgs; for (int i = 0; i < r->nmsg; i++) q = ch_msg(q, end, m);
    return r->nmsg > 0;
}

/* ---- the outbox (chatout.bin): o holds the file, at most CH_OUT_MAX bytes ---- */
CH_F void ch_out_init(ch_u8 *o) { ch_w32(o, CH_OUT_MAGIC); ch_w16(o + 4, 0); ch_w16(o + 6, 8); }
CH_F int ch_out_valid(const ch_u8 *o, unsigned int n) {
    if (n < 8 || ch_u32(o) != CH_OUT_MAGIC || ch_u16(o + 6) != n || n > CH_OUT_MAX) return 0;
    const ch_u8 *p = o + 8, *end = o + n;
    for (unsigned int i = 0; i < ch_u16(o + 4); i++) { if (end - p < 10 || end - p - 10 < (long)ch_u16(p + 8)) return 0; p += 10 + ch_u16(p + 8); }
    return p == end;
}
/* the highest id in the outbox (0 when empty) */
CH_F unsigned int ch_out_top(const ch_u8 *o) {
    unsigned int top = 0; const ch_u8 *p = o + 8;
    for (unsigned int i = 0; i < ch_u16(o + 4); i++) { if (ch_u32(p) > top) top = ch_u32(p); p += 10 + ch_u16(p + 8); }
    return top;
}
/* drops the entries the phone has handled (id <= ack); 1 if any went */
CH_F int ch_out_prune(ch_u8 *o, unsigned int ack) {
    unsigned int n = ch_u16(o + 4), len = ch_u16(o + 6), kept = 0; ch_u8 *p = o + 8, *w = o + 8; int gone = 0;
    for (unsigned int i = 0; i < n; i++) {
        unsigned int sz = 10 + ch_u16(p + 8);
        if (ch_u32(p) <= ack) { gone = 1; len -= sz; }
        else { if (w != p) for (unsigned int k = 0; k < sz; k++) w[k] = p[k]; w += sz; kept++; }
        p += sz;
    }
    ch_w16(o + 4, kept); ch_w16(o + 6, len); return gone;
}
/* adds a reply (id: the next one, above `ack` and the outbox's own); 0 if the outbox is full */
CH_F unsigned int ch_out_add(ch_u8 *o, unsigned int ack, unsigned int room, const char *text, unsigned int tlen) {
    unsigned int n = ch_u16(o + 4), len = ch_u16(o + 6);
    if (n >= CH_OUT_ENTRIES || len + 10 + tlen > CH_OUT_MAX || !tlen) return 0;
    unsigned int id = ch_out_top(o); if (id < ack) id = ack; id++;
    ch_u8 *p = o + len; ch_w32(p, id); ch_w32(p + 4, room); ch_w16(p + 8, tlen);
    for (unsigned int k = 0; k < tlen; k++) p[10 + k] = (ch_u8)text[k];
    ch_w16(o + 4, n + 1); ch_w16(o + 6, len + 10 + tlen); return id;
}
#endif
