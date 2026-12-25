/* Audiobook player for the kids' camera, firmware "20260914 V4.2".
 *
 * Runs as the task behind the Game icon (task 7), inside the firmware: it uses
 * the firmware's window system, file system and MP3 decoder. See
 * docs/audiobook-player.md.
 *
 * Build options:
 *   -DFEATURE_BOOKMARK_FILE   keep positions in ABOOK.DAT on the card (writes to the card)
 */
#include "fw.h"

/* ---- controls: which key message does what (docs/audiobook-player.md) ---- */
#define KEY_FORWARD    MSG_KEY_1E     /* short: 30 s forward, held: volume up   */
#define KEY_BACKWARD   MSG_KEY_1F     /* short: 30 s back,    held: volume down */
#define MIN_VOLUME     1              /* level 0 switches the output stage off: looks like "playback stopped" */
#define KEY_PREV_BOOK  MSG_KEY_24     /* the key with the picture symbol */
#define KEY_NEXT_BOOK  MSG_KEY_2C     /* the key with the printer symbol; held: this book from the beginning */
#define SKIP_SECONDS   30
#define BACKGROUND_RES 20             /* JPEG resource drawn behind the text; 0 = plain black. 20: our picture, in a slot freed by the games */
#define RESUME_REWIND  5              /* on resume, start this many seconds earlier */

#define MAX_BOOKS      64
#define NAME_LEN       128
#define LINE_CHARS     22
#define BOOKMARK_FILE  "ABOOK.DAT"
#define BOOKMARK_MAGIC 0x314b4241u    /* "ABK1" */

#define TEXT_BG (BACKGROUND_RES ? 0xff : COL_BLACK)   /* 0xff: no box behind the text */
enum { ID_BG = 30, ID_TITLE1 = 40, ID_TITLE2, ID_STATE, ID_INDEX, ID_ELAPSED, ID_TOTAL, ID_VOLUME, ID_SPEAKER,
       ID_PAUSE };

struct bookmark_file { u32 magic, last, count; struct { u32 hash, offset; } e[62]; u32 pad; };

static struct {
    void *hwin, *bar;
    char *names;                 /* MAX_BOOKS * NAME_LEN */
    int count, cur, fd;
    u32 size, id3, total, bps;   /* of the open file; bps = bytes per second */
    int pos_delta;               /* decoder's byte counter minus file position */
    u32 unmute_at;
    u8 muted, ended, end_posted, held, dirty, key_sound;
    int shown_state;
    u32 shown_sec;
    u32 held_at, saved_at;
    u32 hash[MAX_BOOKS], mark[MAX_BOOKS];
} g;

static char s_title1[LINE_CHARS + 2], s_title2[LINE_CHARS + 2];
static char s_state[12], s_index[12], s_elapsed[12], s_total[12], s_volume[12];

extern char __bss_start[], __bss_end[];

/* ---- small helpers (no C library) ---- */
static void clear(void *p, u32 n) { volatile u8 *d = p; while (n--) *d++ = 0; }
static void copy(void *dst, const void *src, u32 n) { volatile u8 *d = dst; const u8 *s = src; while (n--) *d++ = *s++; }
static u32 length(const char *s) { u32 n = 0; while (s[n]) n++; return n; }
static void set(char *dst, const char *src) { while ((*dst++ = *src++)) {} }
static int lower(int c) { return c >= 'A' && c <= 'Z' ? c + 32 : c; }

static int compare(const char *a, const char *b)
{
    for (;; a++, b++) {
        int x = lower((u8)*a), y = lower((u8)*b);
        if (x != y || !x) return x - y;
    }
}

static u32 hash_name(const char *s)
{
    u32 h = 2166136261u;
    while (*s) h = (h ^ (u8)lower((u8)*s++)) * 16777619u;
    return h ? h : 1;
}

static char *put_num(char *p, u32 v, int digits)
{
    char tmp[10];
    int n = 0;
    do { tmp[n++] = '0' + v % 10; v /= 10; } while (v || n < digits);
    while (n) *p++ = tmp[--n];
    return p;
}

static void put_time(char *p, u32 sec, int hours)
{
    if (hours) { p = put_num(p, sec / 3600, 1); *p++ = ':'; }
    p = put_num(p, sec / 60 % 60, 2); *p++ = ':';
    p = put_num(p, sec % 60, 2); *p = 0;
}

static char *name_of(int i) { return g.names + i * NAME_LEN; }
static int card_ok(void) { return SD_STATE == 3 || SD_STATE == 4; }
static void label(int id, const char *text) { widget_set_res(win_child(g.hwin, id), text); }

/* ---- position ---- */
static u32 file_pos(void) { return MP3_IN->consumed - g.pos_delta; }

static void seek_to(u32 off)
{
    u32 last = g.size > 0x4000 ? (g.size - 0x4000) & ~0x1ffu : 0;
    if (off < g.id3) off = g.id3;
    off &= ~0x1ffu;                      /* the decoder reads whole sectors */
    if (off > last) off = last;
    fs_lseek(g.fd, off);
    MP3_IN->consumed = off + g.pos_delta;
}

static void apply_volume(void)
{
    int v = VOLUME_LEVEL * 10;
    if (MP3_CTX) MP3_VOLUME = v;
    dac_volume_raw(v);
    g.muted = 0;
}

/* ---- screen ---- */
static void show_title(void)
{
    const char *n = g.count ? name_of(g.cur) : "";
    char full[NAME_LEN];
    u32 len = length(n), i, cut;
    if (len > 4 && n[len - 4] == '.') len -= 4;          /* drop ".mp3" */
    for (i = 0; i < len; i++) full[i] = n[i] == '_' ? ' ' : n[i];
    full[len] = 0;
    cut = len;
    if (len > LINE_CHARS) {                               /* break at the last space that fits */
        for (cut = LINE_CHARS; cut > 8 && full[cut] != ' '; cut--) {}
        if (full[cut] != ' ') cut = LINE_CHARS;
    }
    copy(s_title1, full, cut); s_title1[cut] = 0;
    while (full[cut] == ' ') cut++;
    for (i = 0; i < LINE_CHARS && full[cut + i]; i++) s_title2[i] = full[cut + i];
    s_title2[i] = 0;
    label(ID_TITLE1, s_title1);
    label(ID_TITLE2, s_title2);

    char *p = put_num(s_index, g.count ? g.cur + 1 : 0, 1);
    *p++ = ' '; *p++ = '/'; *p++ = ' ';
    *put_num(p, g.count, 1) = 0;
    label(ID_INDEX, s_index);
}

static void show_volume(void)
{
    *put_num(s_volume, VOLUME_LEVEL, 1) = 0;
    label(ID_VOLUME, s_volume);
}

/* Redraw only what changed: every label update repaints its widget. */
static void show_progress(int force)
{
    static const char *const words[] = { "", "", "", "END", "NO FILES", "NO CARD" };
    int st = mp3_state(), what;
    u32 pos = 0, data = g.size - g.id3, sec;
    what = !card_ok() ? 5 : !g.count ? 4 : g.ended ? 3 : st == 1 ? 1 : st == 2 ? 2 : 0;
    if (force || what != g.shown_state) {
        g.shown_state = what;
        set(s_state, words[what]);
        label(ID_STATE, s_state);
        widget_show(win_child(g.hwin, ID_PAUSE), what == 2 || what == 0);   /* paused or stopped */
    }
    if (st && g.fd >= 0) {
        pos = file_pos();
        pos = pos > g.id3 ? pos - g.id3 : 0;
    }
    sec = g.bps ? pos / g.bps : 0;
    if (sec > g.total) sec = g.total;
    if (force || sec != g.shown_sec) {
        g.shown_sec = sec;
        put_time(s_elapsed, sec, g.total >= 3600);
        label(ID_ELAPSED, s_elapsed);
        progress_set(g.bar, data >> 8 ? (pos >> 8) * 100 / (data >> 8) : 0);
    }
    if (force) {
        put_time(s_total, g.total, g.total >= 3600);
        label(ID_TOTAL, s_total);
    }
}

/* ---- background picture: decoded and shown the way the stock player does it ---- */
static void show_background(void)
{
#if BACKGROUND_RES
    lcd_get_size(&BG_W, &BG_H);
    BG_W = (BG_W + 0x1f) & 0xffe0;
    if (!BG_BUF) BG_BUF = fw_malloc((u32)BG_W * BG_H * 3 / 2, 0x20);
    if (!BG_BUF) return;
    if (jpeg_res_decode(BACKGROUND_RES, BG_BUF, (u8 *)BG_BUF + (u32)BG_W * BG_H, BG_W, BG_H) == 0) {
        delay_ms(30);
        stock_draw_background();
    }
    fw_free(BG_BUF);                                      /* the video layer has its own copy now */
    BG_BUF = 0;                                           /* the stock player must not find our pointer */
#endif
}

/* ---- bookmarks ---- */
static void remember(void)
{
    u32 pos, back;
    if (!g.count || g.fd < 0 || !mp3_state()) return;
    pos = file_pos();
    back = RESUME_REWIND * g.bps;
    g.mark[g.cur] = g.ended || pos <= g.id3 + back ? 0 : (pos - back) & ~0x1ffu;
    g.dirty = 1;
}

#ifdef FEATURE_BOOKMARK_FILE
static void bookmarks_load(void)
{
    struct bookmark_file *b = fw_malloc(sizeof *b, 0x40);
    int fd, i;
    u32 k;
    if (!b) return;
    fd = fs_open(BOOKMARK_FILE, 1);
    if (fd >= 0) {
        if (fs_read(fd, b, sizeof *b) == (int)sizeof *b && b->magic == BOOKMARK_MAGIC && b->count <= 62)
            for (i = 0; i < g.count; i++) {
                for (k = 0; k < b->count; k++)
                    if (b->e[k].hash == g.hash[i]) g.mark[i] = b->e[k].offset;
                if (b->last == g.hash[i]) g.cur = i;
            }
        fs_close(fd);
    }
    fw_free(b);
}

static void bookmarks_save(void)
{
    struct bookmark_file *b;
    int fd, i;
    if (!g.dirty || SD_STATE != 4 || !g.count) return;
    b = fw_malloc(sizeof *b, 0x40);
    if (!b) return;
    clear(b, sizeof *b);
    b->magic = BOOKMARK_MAGIC;
    b->last = g.hash[g.cur];
    for (i = 0; i < g.count && b->count < 62; i++)
        if (g.mark[i]) { b->e[b->count].hash = g.hash[i]; b->e[b->count].offset = g.mark[i]; b->count++; }
    fd = fs_open(BOOKMARK_FILE, 3);
    if (fd < 0) fd = fs_open(BOOKMARK_FILE, 7);
    if (fd >= 0) {
        fs_lseek(fd, 0);
        fs_write(fd, b, sizeof *b);
        fs_close(fd);
        g.dirty = 0;
    }
    fw_free(b);
}
#else
static void bookmarks_load(void) {}
static void bookmarks_save(void) {}
#endif

/* ---- playback ---- */
static void stop_playback(void)
{
    if (mp3_state()) mp3_stop();
    if (g.fd >= 0) { fs_close(g.fd); g.fd = -1; }
}

static void start_book(int idx)
{
    char path[NAME_LEN + 8];
    u32 off, data;
    int tell;
    stop_playback();
    g.ended = g.end_posted = 0;
    g.total = g.size = g.id3 = 0;
    if (!card_ok() || !g.count) return;
    g.cur = idx;
    set(path, "MP3/");
    set(path + 4, name_of(idx));
    g.fd = fs_open(path, 1);
    if (g.fd < 0) return;
    off = g.mark[idx];
    mp3_play(g.fd, off ? 0 : VOLUME_LEVEL * 10);     /* silent start if we are about to jump */
    if (mp3_state() != 1) { stop_playback(); return; }
    g.size = MP3_IN->size;
    g.id3 = MP3_ID3_LEN;
    g.total = mp3_total_seconds();
    data = g.size - g.id3;
    g.bps = g.total ? data / g.total : 0;
    if (!g.bps) g.bps = 16000;
    tell = fs_tell(g.fd);
    g.pos_delta = tell >= 0 ? (int)(MP3_IN->consumed - (u32)tell) : 0;
    if (off) {
        seek_to(off);
        g.muted = 1;                                  /* until the audio decoded from the file start has drained */
        g.unmute_at = tick_ms() + 700;
    }
    g.saved_at = tick_ms();
}

static void toggle_play(void)
{
    int st = mp3_state();
    if (st == 1) {
        mp3_pause();
        remember();
        bookmarks_save();
    } else if (st == 2) {
        while (audio_busy() == 1) delay_ms(10);
        mp3_dac_start();
        apply_volume();
    } else {
        start_book(g.cur);
        show_progress(1);
    }
}

static void change_book(int step)
{
    if (!g.count) return;
    remember();
    start_book((g.cur + step + g.count) % g.count);
    bookmarks_save();
    show_title();
}

static void skip(int seconds)
{
    u32 pos, d;
    if (!mp3_state() || g.fd < 0) return;
    pos = file_pos();
    d = (u32)(seconds < 0 ? -seconds : seconds) * g.bps;
    seek_to(seconds < 0 ? (pos > d ? pos - d : 0) : pos + d);
}

static void change_volume(int step)
{
    int v = VOLUME_LEVEL + step;
    if (v < MIN_VOLUME || v > 7) return;
    VOLUME_LEVEL = v;
    set_setting(30, 0x8100001fu + v);
    if (!g.muted) apply_volume();
    show_volume();
}

/* ---- file list ---- */
static void scan(void)
{
    enum { WORK = 0x80 + FILINFO_BYTES + 4 + NAME_LEN + 0x20 };
    u8 *tmp = fw_malloc(WORK, 0x40);
    u8 *dir = tmp, *info = tmp + 0x80;
    char *swap = (char *)tmp + 0x80 + FILINFO_BYTES + 4, *name;
    int i, j;
    g.count = 0;
    g.cur = 0;
    if (!tmp || !g.names || !card_ok()) { if (tmp) fw_free(tmp); return; }
    clear(tmp, WORK);                                     /* so that closing a directory that never opened is harmless */
    if (f_findfirst(dir, info, "MP3", "*.*") == 0) {
        while (info[FILINFO_NAME] && g.count < MAX_BOOKS) {
            name = (char *)info + FILINFO_NAME;
            if (name[0] != '.' && length(name) < NAME_LEN && file_type(name) == 3)
                set(name_of(g.count++), name);
            if (f_findnext(dir, info) != 0) break;
        }
    }
    f_closedir(dir);
    for (i = 1; i < g.count; i++)                         /* sort by name */
        for (j = i; j > 0 && compare(name_of(j - 1), name_of(j)) > 0; j--) {
            copy(swap, name_of(j), NAME_LEN);
            copy(name_of(j), name_of(j - 1), NAME_LEN);
            copy(name_of(j - 1), swap, NAME_LEN);
        }
    for (i = 0; i < g.count; i++) { g.hash[i] = hash_name(name_of(i)); g.mark[i] = 0; }
    fw_free(tmp);
}

/* ---- message handlers: (window, argc, argv); argv[0] is the key event ---- */
static int on_open(void *hwin, int argc, u32 *argv)
{
    (void)argc; (void)argv;
    g.hwin = hwin;
    g.bar = progress_create(20, 216, 280, 10, 0, 8, 0);
    widget_msg_e(g.bar, COL_WHITE);
    widget_msg_d(g.bar, 0xf1);
    progress_after(0);
    show_background();
    scan();
    bookmarks_load();
    if (VOLUME_LEVEL < MIN_VOLUME) change_volume(MIN_VOLUME - VOLUME_LEVEL);
    show_volume();
    stock_battery_update(hwin);
    start_book(g.cur);
    show_title();
    show_progress(1);
    return 0;
}

static int on_nothing(void *hwin, int argc, u32 *argv) { (void)hwin; (void)argc; (void)argv; return 0; }

static int on_tick(void *hwin, int argc, u32 *argv)
{
    (void)hwin; (void)argc; (void)argv;
    if (g.muted && (int)(tick_ms() - g.unmute_at) >= 0) apply_volume();
    if (mp3_state() == 1) {
        idle_reset(1);                                    /* the firmware would power off while we play */
        if (tick_ms() - g.saved_at >= 60000) { g.saved_at = tick_ms(); remember(); bookmarks_save(); }
    }
    show_progress(0);
    return 0;
}

static int on_second(void *hwin, int argc, u32 *argv)
{
    (void)argc; (void)argv;
    stock_battery_update(hwin);                           /* level, or the charging animation */
    return 0;
}

static int on_track_end(void *hwin, int argc, u32 *argv)
{
    (void)hwin; (void)argc; (void)argv;
    if (g.ended) return 0;
    g.ended = 1;
    remember();                                           /* finished: next time from the beginning */
    stop_playback();
    bookmarks_save();
    show_progress(0);
    return 0;
}

static int on_sd(void *hwin, int argc, u32 *argv)
{
    (void)hwin; (void)argc; (void)argv;
    if (!card_ok()) {
        if (mp3_state()) mp3_stop();
        g.fd = -1;                                        /* the card is gone, the handle with it */
        g.count = 0;
    } else if (!g.count) {
        scan();
        bookmarks_load();
    }
    show_title();
    show_progress(1);
    return 0;
}

static int arrow(int dir, int argc, u32 *argv)           /* dir -1 backward key, +1 forward key */
{
    u32 now = tick_ms();
    if (argc != 1) return 0;
    if (argv[0] == EV_PRESS) {
        g.held = 0;
    } else if (argv[0] == EV_HELD) {
        if (!g.held || now - g.held_at >= 400) { g.held = 1; g.held_at = now; change_volume(dir); }
    } else if (argv[0] == EV_RELEASE) {
        if (!g.held) { skip(dir * SKIP_SECONDS); show_progress(0); }
        g.held = 0;
    }
    return 0;
}

static int on_backward(void *hwin, int argc, u32 *argv) { (void)hwin; return arrow(-1, argc, argv); }
static int on_forward(void *hwin, int argc, u32 *argv) { (void)hwin; return arrow(1, argc, argv); }

static int on_ok(void *hwin, int argc, u32 *argv)
{
    (void)hwin;
    if (argc == 1 && argv[0] == EV_PRESS) { toggle_play(); show_progress(0); }
    return 0;
}

static int on_prev(void *hwin, int argc, u32 *argv)
{
    (void)hwin;
    if (argc == 1 && argv[0] == EV_PRESS) { change_book(-1); show_progress(1); }
    return 0;
}

static int on_next(void *hwin, int argc, u32 *argv)
{
    (void)hwin;
    if (argc != 1) return 0;
    if (argv[0] == EV_PRESS) {
        g.held = 0;
    } else if (argv[0] == EV_HELD) {
        if (!g.held && g.count) {                         /* long press: this book from the beginning */
            g.held = 1;
            g.mark[g.cur] = 0;
            g.dirty = 1;
            start_book(g.cur);
            bookmarks_save();
            show_progress(1);
        }
    } else if (argv[0] == EV_RELEASE) {
        if (!g.held) { change_book(1); show_progress(1); }
        g.held = 0;
    }
    return 0;
}

static int on_back(void *hwin, int argc, u32 *argv)
{
    (void)hwin;
    if (argc == 1 && argv[0] == EV_PRESS) task_switch(TASK_MAIN_MENU, 0);   /* task_close does the rest */
    return 0;
}

/* ---- the task ---- */
static const u32 msg_table[][2] = {
    { MSG_OPEN, (u32)on_open }, { MSG_CLOSE, (u32)on_nothing },
    { KEY_BACKWARD, (u32)on_backward }, { KEY_FORWARD, (u32)on_forward },
    { MSG_KEY_OK, (u32)on_ok }, { KEY_PREV_BOOK, (u32)on_prev }, { KEY_NEXT_BOOK, (u32)on_next },
    { MSG_KEY_BACK, (u32)on_back },
    { MSG_500MS, (u32)on_tick }, { MSG_1S, (u32)on_second }, { MSG_SD, (u32)on_sd },
    { MSG_TRACK_END, (u32)on_track_end },
    { MSG_END, 0 },
};

static const u32 layout[][12] = {
    W_FRAME(),
    W_RECT(ID_BG, 0, 0, 320, 240, BACKGROUND_RES ? COL_HALF : COL_BLACK),
    W_IMAGE(ID_SPEAKER, 4, 4, 24, 24, ICON_SPEAKER),
    W_TEXT(ID_VOLUME, 30, 0, 30, 32, s_volume, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_IMAGE(ID_STOCK_BATTERY, 287, 0, 33, 32, ICON_BATTERY),
    W_TEXT(ID_TITLE1, 0, 36, 320, 28, s_title1, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_TEXT(ID_TITLE2, 0, 66, 320, 28, s_title2, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_IMAGE(ID_PAUSE, 136, 100, 48, 48, ICON_PAUSE),
    W_TEXT(ID_STATE, 60, 110, 200, 28, s_state, 2, COL_GREEN, ALIGN_CENTRE, TEXT_BG),
    W_TEXT(ID_INDEX, 60, 152, 200, 28, s_index, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_TEXT(ID_ELAPSED, 10, 184, 110, 28, s_elapsed, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_TEXT(ID_TOTAL, 200, 184, 110, 28, s_total, 2, COL_WHITE, ALIGN_CENTRE, TEXT_BG),
    W_END(),
};

static void task_open(int arg)
{
    (void)arg;
    clear(__bss_start, __bss_end - __bss_start);
    g.fd = -1;
    /* The firmware clicks on every key through the same DAC, which takes it away from the decoder:
     * the book went silent after a skip or a volume change until pause + play. It spares only the
     * stock player (task 5). So switch the click off while we are open. */
    g.key_sound = KEY_SOUND_ON;
    KEY_SOUND_ON = 0;
    fw_src_stop(0);
    fw_mode(7);
    gbk_load_a();
    gbk_load_b();
    mp3_lib_init(0x40, 0x900, 0x1000);
    g.names = fw_malloc(MAX_BOOKS * NAME_LEN, 0x40);
    osd_layer_init(1);
    window_open((void *)0x0207f7f8, 0);                   /* the Game menu's window descriptor, now ours */
}

static void task_close(int arg)
{
    (void)arg;
    remember();
    stop_playback();
    bookmarks_save();
    dac_stop();
    mp3_lib_free();
    gbk_free_a();
    gbk_free_b();
    if (g.names) { fw_free(g.names); g.names = 0; }
    g.count = 0;
    KEY_SOUND_ON = g.key_sound;
}

static void task_idle(int arg)
{
    (void)arg;
    if (mp3_state() == 1 && mp3_step() == 2 && !g.end_posted) {
        g.end_posted = 1;
        msg_post(MSG_QUEUE, MSG_TRACK_END | 2u << 16);
    }
}

/* For RAM tests: called once over USB after loading, to leave USB mode for the main menu. */
static void go_menu(void) { task_switch(TASK_MAIN_MENU, 0); }

/* first words of the image: what the loader and the patcher need to hook us in */
__attribute__((section(".head"), used))
static const u32 head[] = { 0x4b424121u /* "!ABK" */, (u32)task_open, (u32)task_close, (u32)task_idle,
                            (u32)msg_table, (u32)layout, (u32)go_menu };
