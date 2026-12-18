/* SPDX-License-Identifier: Apache-2.0 */
/* apps/chat.c: the chat rooms the phone saw in its message notifications, and replies typed on the watch (the files: ../chat.h; the phone side: the Android app's Chat sync).
 *
 * The list: one card per room, newest first: its name, its last message, the time and the unread count. A tap opens the room: its last messages as bubbles (theirs on the left with the
 * sender's name in a group, ours on the right), then Chat, which opens the keyboard of the replies (kbcore.h) with Send. A tap on one of their bubbles opens it too, in a group with "@name "
 * already typed (the messenger's own quoting reply is not something a notification can send). A sent reply waits in /user/chatout.bin ("Sending...") until the
 * phone has handed it to the messenger, which it shows by its `ack` in /user/chatin.bin; a reply the phone could not send comes back marked "Not sent".
 * The app reads the header of chatin.bin every 2 s and redraws when the phone wrote a new one. Text: the keyboard's text font, so Korean and the firmware's emoji show (kbcore.h).
 * The files are plain: anyone in Bluetooth range of a watch with the file-service patches can read them (docs/chat.md). */
#ifndef KB_FONT_HEADER
#define KB_FONT_HEADER "kbfont.h"
#endif
#include "ui.h"
#include "kbcore.h"
#include "chat.h"

#ifndef CHAT_IN                                                 /* another app can use these screens on files of its own (apps/agent.c) */
#define CHAT_IN "/user/chatin.bin"
#define CHAT_OUT "/user/chatout.bin"
#define CHAT_KB "/user/chat.kb"
#define CHAT_TITLE "Chats"
#define CHAT_HINT "Turn on Chat sync in the phone app"
#endif
#define CHAT_IN_CAP 12288u                                       /* the phone keeps the file under 12000 bytes */
#define CHAT_MAX 200                                             /* bytes of one reply */
#define CHAT_POLL 2000
#define BUBBLE_W 200                                             /* the widest bubble's text */
#define SIZE_CONTENT 0x200007d1                                  /* LV_SIZE_CONTENT (LVGL 8.3, 32-bit coordinates) */
#define LONG_DOT 1
#define lv_label_set_long_mode(o, m) F(0x2c28eb48, void, (lv_obj_t *, u32))(o, m)
#define lv_obj_get_width(o)         F(0x2c277d68, i32, (lv_obj_t *))(o)
#define lv_obj_get_height(o)        F(0x2c277d90, i32, (lv_obj_t *))(o)
#define C_MINE 0x2b5a                                            /* our bubbles: a deep blue */
#define C_WAIT 0x4a69
typedef struct {
    Kb kb;
    lv_obj_t *root, *title, *page, *ed, *row[12], *bub[16]; u8 bub_msg[16]; int nbub;      /* bub: their bubbles in the open room, and which message each one is */
    lv_timer_t *timer;
    const void *lf; u32 lfont[8];
    u8 *in; u32 in_n, seq, poll_t; int rooms;                    /* chatin.bin as last read (rooms < 0: none or damaged) */
    i32 cur; u32 cur_key;                                        /* the open room (-1: the list) and its key, to find it again in a new file */
    u32 out_n; u8 out[CH_OUT_MAX];
    char buf[CHAT_MAX + 4], disp[CHAT_MAX + 8], t_title[TXT_MAX];
} Chat;

static int memeq(const char *a, const char *b, u32 n) { while (n--) if (*a++ != *b++) return 0; return 1; }
static u32 chat_read(const char *path, u8 *b, u32 cap) {
    i32 fd = f_open(path, "r"); if (fd < 0) return 0;
    u32 got = 0; while (got < cap) { i32 r = f_read(fd, b + got, cap - got); if (r <= 0) break; got += (u32)r; }
    f_close(fd); return got;
}
static void chat_out_save(Chat *s) { s->out_n = ch_u16(s->out + 6); blob_save(CHAT_OUT, s->out, s->out_n); }
/* the sum of chatin.bin's bytes 20..n-1 matches, read in small pieces: a file caught half written is found before it replaces the one shown */
static int chat_sum_ok(u32 n, u32 want) {
    i32 fd = f_open(CHAT_IN, "r"); if (fd < 0) return 0;
    u8 b[128]; u32 got = 0, sum = 0;
    while (got < n) { i32 r = f_read(fd, b, n - got < sizeof b ? n - got : sizeof b); if (r <= 0) break; for (i32 i = 0; i < r; i++) if (got + (u32)i >= 20) sum += b[i]; got += (u32)r; }
    u8 extra; i32 more = got == n ? f_read(fd, &extra, 1) : 0;    /* a longer file than its header says is not whole either */
    f_close(fd); return got == n && more <= 0 && (sum & 0xffffu) == want;
}
/* a new chatin.bin: 1 if what is shown must change (a new whole file, or a bad one after a good sum); the phone's ack drops the replies it handled */
static int chat_load(Chat *s) {
    u8 h[20]; if (chat_read(CHAT_IN, h, 20) < 20 || ch_u32(h) != CH_IN_MAGIC) return 0;
    if (s->rooms >= 0 && ch_u32(h + 4) == s->seq) return 0;      /* nothing new */
    u32 n = ch_u16(h + 12); if (n > CHAT_IN_CAP || n < 20 || !chat_sum_ok(n, ch_u16(h + 14))) return 0;    /* caught half written: the last good file stays, read again at the next poll */
    if (chat_read(CHAT_IN, s->in, n) != n) { s->rooms = -1; s->seq = 0; return 1; }
    int r = ch_check(s->in, n); if (r < 0) { s->rooms = -1; s->seq = 0; return 1; }       /* changed between the two reads or not ours: nothing to show until a good one */
    s->in_n = n; s->rooms = r; s->seq = ch_u32(s->in + 4);
    if (ch_out_prune(s->out, ch_u32(s->in + 8))) chat_out_save(s);
    return 1;
}

static char *put_minute(char *b, u32 m) { if (m >= 1440) { *b = 0; return b; } b = putn(b, m / 60, 2); b = put(b, ":"); return putn(b, m % 60, 2); }
/* a text of n bytes into t (cap bytes), cut at a character, ending in "..." if cut; line breaks become spaces when flat */
static void chat_text(char *t, u32 cap, const char *x, u32 n, int flat) {
    u32 m = n; if (m > cap - 4) { m = cap - 4; while (m && ((u8)x[m] & 0xc0) == 0x80) m--; }
    for (u32 i = 0; i < m; i++) t[i] = flat && x[i] == '\n' ? ' ' : x[i];
    if (m < n) put(t + m, "..."); else t[m] = 0;
}
static lv_obj_t *chat_line(lv_obj_t *p, i32 x, i32 y, i32 w, const void *f, u16 c, const char *t) {      /* one line, "..." when too long */
    lv_obj_t *l = mk_text(p, x, y, w, f, c, ALIGN_LEFT, t); lv_label_set_long_mode(l, LONG_DOT); lv_obj_set_size(l, w, kb_lh(f)); return l;
}

static void chat_room_cb(lv_event_t *e);
static void chat_reply_cb(lv_event_t *e);

static void chat_list(Chat *s) {
    lv_obj_clean(s->page); fill8(s->row, 0, sizeof s->row); s->cur = -1;
    lv_label_set_text(s->title, CHAT_TITLE); set_text_font(s->title, FT_SMALL); s->t_title[0] = 0;
    if (s->rooms <= 0) {
        mk_text(s->page, 0, 90, SCREEN_W, FT_SMALL, C_WHITE, ALIGN_CENTER, s->rooms < 0 ? "No chats yet" : "No rooms");
        mk_text(s->page, 10, 130, SCREEN_W - 20, FT_SMALL, C_MUTED, ALIGN_CENTER, CHAT_HINT);
        return;
    }
    i32 lh = kb_lh(s->lf), rh = 2 * lh + 22, y = 0;
    for (int i = 0; i < s->rooms && i < 12; i++) {
        ChRoom r; ChMsg m; if (!ch_room_at(s->in, i, &r)) break;
        lv_obj_t *c = s->row[i] = mk_box(s->page, 1, y, 254, rh, 20, C_CARD); lv_obj_add_event_cb(c, chat_room_cb, 0, s);
        char t[120]; chat_text(t, 70, r.title, r.tlen, 1);
        int last = ch_last(&r, s->in + s->in_n, &m);
        char tm[8]; put_minute(tm, last ? m.minute : 0xffff);
        i32 right = r.unread ? 44 : 0;
        lv_obj_t *l = chat_line(c, 14, 8, 226 - right - (tm[0] ? 62 : 0), s->lf, C_WHITE, t); lv_obj_clear_flag(l, FL_CLICKABLE);
        if (tm[0]) mk_text(c, 170 - right, 14, 70, FT_SMALL, C_MUTED, 3, tm);
        if (r.unread) {
            lv_obj_t *b = mk_box(c, 254 - 48, 10, 36, 28, 14, C_WARN); lv_obj_clear_flag(b, FL_CLICKABLE);
            char u[6]; if (r.unread > 99) put(u, "99"); else putn(u, r.unread, 1); mk_text(b, 0, 2, 36, FT_SMALL, C_WHITE, ALIGN_CENTER, u);
        }
        if (last) {
            char p[100]; u32 k = 0;
            if ((r.flags & CH_GROUP) && m.who == CH_THEM && m.slen) { chat_text(p, 30, m.sender, m.slen, 1); while (p[k]) k++; p[k++] = ':'; p[k++] = ' '; }
            else if (m.who != CH_THEM) { put(p, "Me: "); k = 4; }
            chat_text(p + k, sizeof p - k, m.text, m.tlen, 1);
            l = chat_line(c, 14, 12 + lh, 226, s->lf, C_MUTED, p); lv_obj_clear_flag(l, FL_CLICKABLE);
        }
        y += rh + 8;
    }
    lv_obj_scroll_to_y(s->page, 0, 0);
}

static void chat_bubble_cb(lv_event_t *e);
/* a bubble at y: returns the y under it. msg >= 0: one of theirs, which a tap answers */
static i32 chat_bubble(Chat *s, i32 y, const char *x, u32 n, int mine, u16 col, const char *note, int msg) {
    char t[CHAT_MAX + 120]; chat_text(t, sizeof t, x, n, 0);
    lv_obj_t *b = mk_box(s->page, 0, y, 40, 40, 16, col);
    if (msg >= 0 && s->nbub < 16) { s->bub[s->nbub] = b; s->bub_msg[s->nbub++] = (u8)msg; lv_obj_add_event_cb(b, chat_bubble_cb, 0, s); }
    else lv_obj_clear_flag(b, FL_CLICKABLE);
    lv_obj_t *l = mk_text(b, 12, 8, SIZE_CONTENT, s->lf, C_WHITE, ALIGN_LEFT, t);
    lv_obj_update_layout(l);
    if (lv_obj_get_width(l) > BUBBLE_W) { lv_obj_set_width(l, BUBBLE_W); lv_obj_update_layout(l); }
    i32 w = lv_obj_get_width(l) + 24, h = lv_obj_get_height(l) + 16;
    lv_obj_set_size(b, w, h); lv_obj_set_pos(b, mine ? SCREEN_W - 6 - w : 6, y); y += h + 6;
    if (note) { mk_text(s->page, mine ? 6 : 14, y - 2, SCREEN_W - 20, FT_SMALL, mine ? C_MUTED : C_WARN, mine ? 3 : ALIGN_LEFT, note); y += 30; }
    return y;
}
static void chat_room(Chat *s, int i) {
    ChRoom r; if (i < 0 || i >= s->rooms || !ch_room_at(s->in, i, &r)) { chat_list(s); return; }
    lv_obj_clean(s->page); fill8(s->row, 0, sizeof s->row); s->nbub = 0; s->cur = i; s->cur_key = r.key;
    char t[80]; chat_text(t, 70, r.title, r.tlen, 1); lv_label_set_text(s->title, t); set_text_font(s->title, s->lf); s->t_title[0] = 0;
    i32 y = 0; const u8 *q = r.msgs, *end = s->in + s->in_n; ChMsg m; const char *prev = 0; u32 prev_n = 0;
    for (int k = 0; k < r.nmsg; k++) {
        q = ch_msg(q, end, &m);
        if ((r.flags & CH_GROUP) && m.who == CH_THEM && m.slen && !(prev && prev_n == m.slen && memeq(prev, m.sender, m.slen))) {
            char nm[40]; chat_text(nm, sizeof nm, m.sender, m.slen, 1); mk_text(s->page, 14, y, 230, s->lf, C_MUTED, ALIGN_LEFT, nm); y += kb_lh(s->lf) + 2;
        }
        if (m.who == CH_THEM) { prev = m.sender; prev_n = m.slen; } else prev = 0;
        y = chat_bubble(s, y, m.text, m.tlen, m.who != CH_THEM, m.who == CH_FAILED ? C_WARN : m.who == CH_ME ? C_MINE : C_CARD, m.who == CH_FAILED ? "Not sent" : 0, m.who == CH_THEM && (r.flags & CH_REPLY) ? k : -1);
    }
    const u8 *p = s->out + 8;                                    /* our replies the phone has not handled yet */
    for (u32 k = 0; k < ch_u16(s->out + 4); k++) {
        if (ch_u32(p + 4) == r.key) y = chat_bubble(s, y, (const char *)p + 10, ch_u16(p + 8), 1, C_WAIT, "Sending...", -1);
        p += 10 + ch_u16(p + 8);
    }
    if (!r.nmsg && !ch_u16(s->out + 4)) { mk_text(s->page, 0, y + 20, SCREEN_W, FT_SMALL, C_MUTED, ALIGN_CENTER, "No messages"); y += 70; }
    int can = (r.flags & CH_REPLY) != 0;
    lv_obj_t *b = mk_pill(s->page, 40, y + 6, 176, can ? "Chat" : "Can't send", 0, chat_reply_cb, s);
    if (!can) { set_bg_color(b, C_BTN_OFF); mk_text(s->page, 10, y + 64, SCREEN_W - 20, FT_SMALL, C_MUTED, ALIGN_CENTER, "Wait for a new message"); y += 40; }
    y += 70;
    lv_obj_update_layout(s->page);
    i32 ph = SCREEN_H - 44; lv_obj_scroll_to_y(s->page, y > ph ? y - ph : 0, 0);    /* the newest at the bottom, with Chat */
}
static void chat_show(Chat *s) {                                  /* redraw what is open, in a new file: the room by its key */
    if (s->cur < 0) { chat_list(s); return; }
    for (int i = 0; i < s->rooms; i++) { ChRoom r; if (ch_room_at(s->in, i, &r) && r.key == s->cur_key) { chat_room(s, i); return; } }
    chat_list(s);                                                /* the room is gone from the phone's list */
}

static void chat_send(Kb *k);
static void chat_close_editor(Chat *s) { if (!s->ed) return; lv_obj_del(s->ed); s->ed = 0; chat_show(s); }
static void chat_send(Kb *k) {
    Chat *s = (Chat *)k->ud; u32 ack = s->rooms >= 0 ? ch_u32(s->in + 8) : 0;
    if (!k->len) { chat_close_editor(s); return; }
    if (!ch_out_add(s->out, ack, s->cur_key, s->buf, k->len)) { motor_once(4, 1); return; }      /* the outbox is full: the phone has not been by for a while */
    chat_out_save(s); motor_once(1, 1); chat_close_editor(s);
}
/* the keyboard for the open room, with `pre` (n bytes) already typed */
static void chat_editor(Chat *s, const char *pre, u32 n) {
    ChRoom r; if (s->ed || s->cur < 0 || !ch_room_at(s->in, s->cur, &r) || !(r.flags & CH_REPLY)) { motor_once(4, 1); return; }
    s->ed = mk_root(s->root);
    kb_ui(&s->kb, s->ed, s->buf, s->disp, CHAT_MAX, CHAT_KB, "Send", chat_send, s);
    if (n) kb_set_text(&s->kb, pre, n);
}
static void chat_reply_cb(lv_event_t *e) {
    Chat *s = (Chat *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) == EV_CLICKED) chat_editor(s, "", 0);
}
static void chat_bubble_cb(lv_event_t *e) {                      /* a tap on their message: answer it; in a group, to its sender */
    Chat *s = (Chat *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || s->ed || s->cur < 0) return;
    int k = 0; while (k < s->nbub && s->bub[k] != t) k++;
    ChRoom r; ChMsg m; if (k == s->nbub || !ch_room_at(s->in, s->cur, &r)) return;
    const u8 *q = r.msgs, *end = s->in + s->in_n;
    for (int j = 0; j <= s->bub_msg[k]; j++) if (!(q = ch_msg(q, end, &m))) return;
    char pre[40]; u32 n = 0;
    if ((r.flags & CH_GROUP) && m.slen) { u32 sl = m.slen > 30 ? 30 : m.slen; while (sl < m.slen && sl && ((u8)m.sender[sl] & 0xc0) == 0x80) sl--; pre[n++] = '@'; mcopy(pre + n, m.sender, sl); n += sl; pre[n++] = ' '; }
    motor_once(1, 1); chat_editor(s, pre, n);
}
static void chat_room_cb(lv_event_t *e) {
    Chat *s = (Chat *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || s->ed) return;
    for (int i = 0; i < 12; i++) if (s->row[i] == t) { motor_once(1, 1); chat_room(s, i); return; }
}
static void chat_tick(lv_timer_t *t) {
    Chat *s = (Chat *)timer_user_data(t); u32 now = lv_tick_get();
    if (s->ed) { kb_tick(&s->kb, now); return; }                 /* no redraw under the keyboard */
    if (now - s->poll_t >= CHAT_POLL) { s->poll_t = now; if (chat_load(s)) chat_show(s); }
}

static void *chat_create(lv_obj_t *root) {
    Chat *s = (Chat *)app_malloc(sizeof(Chat)); if (!s) return 0;
    fill8(s, 0, sizeof(Chat)); s->root = root; s->cur = -1; s->rooms = -1;
    s->in = (u8 *)app_malloc(CHAT_IN_CAP); if (!s->in) { app_free(s); return 0; }
    s->out_n = chat_read(CHAT_OUT, s->out, CH_OUT_MAX); if (!ch_out_valid(s->out, s->out_n)) ch_out_init(s->out);
    kb_text_font(&s->kb);
    if (s->kb.tf == s->kb.tfont) { mcopy(s->lfont, s->kb.tfont, sizeof s->lfont); s->lf = s->lfont; } else s->lf = s->kb.tf;
    s->title = mk_text(root, 16, 8, SCREEN_W - 32, FT_SMALL, C_MUTED, ALIGN_CENTER, "Chats"); lv_label_set_long_mode(s->title, LONG_DOT);
    s->page = mk_box(root, 0, 44, SCREEN_W, SCREEN_H - 44, 0, C_BLACK); lv_obj_add_flag(s->page, FL_SCROLLABLE); lv_obj_set_scrollbar_mode(s->page, 0);
    chat_load(s); chat_list(s);
    s->poll_t = lv_tick_get(); s->timer = lv_timer_create(chat_tick, 100, s);
    return s;
}
static int chat_back(void *st) {
    Chat *s = (Chat *)st;
    if (s->ed) { chat_close_editor(s); return 1; }               /* the typed text is dropped */
    if (s->cur >= 0) { chat_list(s); return 1; }
    return 0;
}
static void chat_destroy(void *st) { Chat *s = (Chat *)st; if (s->timer) lv_timer_del(s->timer); s->timer = 0; app_free(s->in); app_free(s); }
#ifndef CHAT_NO_EXPORT
APP_EXPORT(chat, "Chat", 0, chat_create, chat_back, chat_destroy)
#endif
