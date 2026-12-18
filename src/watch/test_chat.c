/* SPDX-License-Identifier: Apache-2.0 */
/* test_chat.c: the Chat app's files (chat.h) on the PC.
 *
 *   cc -O1 -fsanitize=address,undefined -Wall -I src/watch -o local/test_chat src/watch/test_chat.c && local/test_chat
 *   local/test_chat FILE   prints the rooms of a chatin.bin, one line per room and message (src/device/test_chatfile.py compares it with the Python encoder) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "chat.h"

static int fails, checks;
static void ok(const char *name, int cond) { checks++; if (!cond) fails++; printf("%s %s\n", cond ? "PASS" : "FAIL", name); }

/* a file with rooms built by hand */
static unsigned int build(ch_u8 *b) {
    ch_u8 *p = b + 20;
    #define ROOM(key, fl, un, nm, t) do { ch_w32(p, key); p[4] = fl; p[5] = un; p[6] = nm; p[7] = (ch_u8)strlen(t); memcpy(p + 8, t, strlen(t)); p += 8 + strlen(t); } while (0)
    #define MSG(w, s, t, min) do { p[0] = w; p[1] = (ch_u8)strlen(s); ch_w16(p + 2, (unsigned)strlen(t)); ch_w16(p + 4, min); memcpy(p + 6, s, strlen(s)); memcpy(p + 6 + strlen(s), t, strlen(t)); p += 6 + strlen(s) + strlen(t); } while (0)
    ROOM(0x11111111u, CH_REPLY, 2, 2, "Alice"); MSG(CH_THEM, "Alice", "hi", 600); MSG(CH_THEM, "Alice", "are you there?", 601);
    ROOM(0x22222222u, CH_GROUP | CH_REPLY, 0, 3, "Team"); MSG(CH_THEM, "Bob", "lunch?", 700); MSG(CH_ME, "", "yes", 701); MSG(CH_FAILED, "", "12:30", 702);
    ROOM(0x33333333u, CH_SELF, 0, 0, "Me");
    unsigned int n = (unsigned int)(p - b), sum = 0;
    for (unsigned int i = 20; i < n; i++) sum += b[i];
    ch_w32(b, CH_IN_MAGIC); ch_w32(b + 4, 7); ch_w32(b + 8, 3); ch_w16(b + 12, n); ch_w16(b + 14, sum & 0xffff); b[16] = 3; b[17] = b[18] = b[19] = 0;
    return n;
}
static void dump(const ch_u8 *b, unsigned int n) {
    int rooms = ch_check(b, n); printf("rooms %d seq %u ack %u\n", rooms, ch_u32(b + 4), ch_u32(b + 8));
    for (int i = 0; i < rooms; i++) {
        ChRoom r; ch_room_at(b, i, &r); printf("room %08x %u %u %u %.*s\n", r.key, r.flags, r.unread, r.nmsg, r.tlen, r.title);
        const ch_u8 *q = r.msgs; ChMsg m;
        for (int k = 0; k < r.nmsg; k++) { q = ch_msg(q, b + n, &m); printf("msg %u %u %.*s|%.*s\n", m.who, m.minute, m.slen, m.sender, m.tlen, m.text); }
    }
}

int main(int argc, char **argv) {
    if (argc > 1) {
        FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
        static ch_u8 b[CH_IN_MAX + 1]; unsigned int n = (unsigned int)fread(b, 1, sizeof b, f); fclose(f);
        dump(b, n); return 0;
    }
    static ch_u8 b[CH_IN_MAX]; unsigned int n = build(b);
    ok("a well-formed file: 3 rooms", ch_check(b, n) == 3);
    ChRoom r; ChMsg m;
    ok("room 1: Alice, can reply, 2 unread, 2 messages", ch_room_at(b, 0, &r) && r.key == 0x11111111u && r.flags == CH_REPLY && r.unread == 2 && r.nmsg == 2 && r.tlen == 5 && !memcmp(r.title, "Alice", 5));
    ok("... its last message is 'are you there?' at 10:01", ch_last(&r, b + n, &m) && m.tlen == 14 && !memcmp(m.text, "are you there?", 14) && m.minute == 601);
    ok("room 2: a group with mine and a failed one", ch_room_at(b, 1, &r) && (r.flags & CH_GROUP) && ch_last(&r, b + n, &m) && m.who == CH_FAILED);
    ok("room 3: no messages", ch_room_at(b, 2, &r) && r.nmsg == 0 && !ch_last(&r, b + n, &m) && (r.flags & CH_SELF));
    ok("no room 4", !ch_room_at(b, 3, &r));
    /* damage */
    ch_u8 c[CH_IN_MAX];
    memcpy(c, b, n); c[30] ^= 1; ok("a changed byte fails the sum", ch_check(c, n) < 0);
    memcpy(c, b, n); ok("a short read (half written) is refused", ch_check(c, n - 5) < 0);
    memcpy(c, b, n); c[0] = 'X'; ok("a wrong magic is refused", ch_check(c, n) < 0);
    { memcpy(c, b, n); c[16] = 4; unsigned int s = 0; for (unsigned int i = 20; i < n; i++) s += c[i]; ch_w16(c + 14, s & 0xffff);
      ok("a room count past the data is refused (with a right sum)", ch_check(c, n) < 0); }
    { memcpy(c, b, n); ch_w16(c + 20 + 8 + 5 + 2, 5000); unsigned int s = 0; for (unsigned int i = 20; i < n; i++) s += c[i]; ch_w16(c + 14, s & 0xffff);
      ok("a message length past the end is refused (with a right sum)", ch_check(c, n) < 0); }
    ok("a file shorter than its header is refused", ch_check(b, 10) < 0);
    /* the outbox */
    static ch_u8 o[CH_OUT_MAX]; ch_out_init(o);
    ok("an empty outbox is valid", ch_out_valid(o, 8) && ch_out_top(o) == 0);
    unsigned int a = ch_out_add(o, 3, 0x11111111u, "ok!", 3), b2 = ch_out_add(o, 3, 0x22222222u, "see you", 7);
    ok("replies get ids above the phone's ack: 4, 5", a == 4 && b2 == 5 && ch_out_valid(o, ch_u16(o + 6)) && ch_u16(o + 4) == 2);
    ok("an empty reply is not added", ch_out_add(o, 3, 1, "", 0) == 0);
    ok("the phone handled 4: it goes, 5 stays", ch_out_prune(o, 4) && ch_u16(o + 4) == 1 && ch_u32(o + 8) == 5 && ch_out_valid(o, ch_u16(o + 6)) && !memcmp(o + 18, "see you", 7));
    ok("nothing more to prune at the same ack", !ch_out_prune(o, 4));
    ok("ids keep growing after a prune: 6", ch_out_add(o, 4, 1, "x", 1) == 6);
    ch_out_prune(o, 6); ok("all handled: an empty outbox, the next id follows the ack (7)", ch_u16(o + 4) == 0 && ch_u16(o + 6) == 8 && ch_out_add(o, 6, 1, "y", 1) == 7);
    ch_out_init(o); for (int i = 0; i < CH_OUT_ENTRIES; i++) ch_out_add(o, 0, 1, "z", 1);
    ok("the outbox holds at most 4 replies", ch_out_add(o, 0, 1, "z", 1) == 0);
    ch_out_init(o); char big[CH_OUT_MAX]; memset(big, 'a', sizeof big);
    ok("a reply that does not fit is refused", ch_out_add(o, 0, 1, big, CH_OUT_MAX - 8) == 0 && ch_out_add(o, 0, 1, big, 600) == 1 && ch_out_add(o, 0, 1, big, 600) == 0);
    ok("a damaged outbox is not valid", (o[6] ^= 1, !ch_out_valid(o, 618)));
    printf("%d/%d passed\n", checks - fails, checks);
    return fails != 0;
}
