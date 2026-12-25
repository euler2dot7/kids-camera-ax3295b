// SPDX-License-Identifier: GPL-3.0-or-later
/* Runs the unmodified game (../polipo.c) on the PC, without a camera and without its firmware.
 *
 * Build and run with render.py. The firmware routines the game calls are replaced by the small
 * stand-ins below; its fixed RAM addresses are mapped at the same place, which needs a 32-bit,
 * non-PIE program. The draw buffer is rotated as on the camera, so the game's own mapping is used.
 *
 * A player that always answers correctly walks through every level. It writes a picture of the
 * screens worth seeing and fails if a level does not end as it should. Sound is only timed, not
 * played; speed and decoder load on the real camera cannot be judged from here.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include "../polipo.c"

extern int close(int);                      /* unistd.h would clash with the game's pause() */
extern long read(int, void *, unsigned long);

static u32 clock_ms = 1000, mp3_end;
static int mp3_now, left_to_menu;
static u8 screen[W * H];
static u32 palette[256];
static const char *card, *out;

/* ---- the firmware, as far as the game sees it ---- */
u32 tick_ms(void) { return clock_ms; }
u32 rtc_seconds(void) { return 1; }
void *fw_malloc(u32 size, u32 align) { (void)align; return calloc(1, size + 63); }
void fw_free(void *p) { free(p); }
void *fw_memcpy(void *d, const void *s, u32 n) { return memcpy(d, s, n); }
u8 *osd_get_buffer(void) { return screen; }
int osd_rotation(void) { return 5; }
void osd_present(int force) { (void)force; }
int osd_set_palette(int layer, const u32 *p) { (void)layer; memcpy(palette, p, sizeof palette); return 0; }
int fs_mount(void) { return 0; }
int fs_open(const char *path, int mode)
{
    char full[1024];
    (void)mode;
    snprintf(full, sizeof full, "%s/%s", card, path);
    return open(full, O_RDONLY);
}
int fs_close(int fd) { return close(fd); }
int fs_read(int fd, void *b, u32 n) { return (int)read(fd, b, n); }
int fs_size(int fd) { struct stat s; return fstat(fd, &s) ? -1 : (int)s.st_size; }
void mp3_play(int fd, int vol) { (void)vol; mp3_now = 1; mp3_end = clock_ms + fs_size(fd) / 8; }  /* 64 kbit/s */
int mp3_state(void) { return mp3_now; }
int mp3_step(void) { return clock_ms >= mp3_end ? 2 : 0; }
void mp3_stop(void) { mp3_now = 0; }
void mp3_dac_start(void) {}
int mp3_lib_init(int a, int b, int c) { (void)a; (void)b; (void)c; return 0; }
void mp3_lib_free(void) {}
int audio_busy(void) { return 0; }
int ui_snd_start(const struct ui_snd *s) { (void)s; return 0; }
void ui_snd_stop(void) {}
int dac_set_volume(int v) { (void)v; return 0; }
void dac_stop(void) {}
void dcache_writeback(const void *p, u32 n) { (void)p; (void)n; }
void fw_src_stop(int a) { (void)a; }
void fw_mode(int a) { (void)a; }
void osd_layer_init(int a) { (void)a; }
void gbk_load_a(void) {}
void gbk_load_b(void) {}
void gbk_free_a(void) {}
void gbk_free_b(void) {}
void task_switch(int id, int arg) { (void)id; (void)arg; left_to_menu = 1; }
void window_open(void *desc, int n) { (void)desc; (void)n; on_open(0, 0, 0); }

/* ---- the player ---- */
static void fail(const char *why) { fprintf(stderr, "FAILED: %s\n", why); exit(1); }
static void pass(u32 ms)
{
    u32 end = clock_ms + ms;
    if (end > 3600000) fail("still not finished after an hour of game time");
    while (clock_ms < end) { task_idle(0); clock_ms += 10; }
}
static void key(int k) { u32 press = EV_PRESS; on_key(k, 1, &press); pass(20); }

static void shot(const char *name)
{
    char path[1024];
    FILE *f;
    int x, y;
    snprintf(path, sizeof path, "%s/%s.ppm", out, name);
    if (!(f = fopen(path, "wb"))) fail(path);
    fprintf(f, "P6 %d %d 255\n", W, H);
    for (y = 0; y < H; y++)
        for (x = 0; x < W; x++) {
            u32 c = palette[screen[x * H + (H - 1 - y)]];
            fputc((c >> 11 & 31) * 255 / 31, f);
            fputc((c >> 5 & 63) * 255 / 63, f);
            fputc((c & 31) * 255 / 31, f);
        }
    fclose(f);
}

static void until_asked(void)
{
    int n = 0;
    while (g->screen == SCREEN_GAME && (!g->live || busy())) { pass(10); if (++n > 60000) fail("no question came"); }
    pass(200);
}

static void to_rung(int r)
{
    int n = 0;
    while (g->marker != r) { key(g->marker < r ? MSG_KEY_1E : MSG_KEY_1F); if (++n > 8) fail("rung not reachable"); }
}

static void answer(void)                    /* the right answer to the question on the screen, with the camera's keys */
{
    int i, n = 0, before = g->stars;
    switch (g->q.kind) {
    case UP_DOWN: key(g->q.up ? MSG_KEY_1E : MSG_KEY_1F); break;
    case WHERE: case FIND: to_rung(g->q.target); key(MSG_KEY_OK); break;
    case SEEK:
        while (g->chosen != g->q.target) { key(MSG_KEY_1E); until_asked(); if (++n > 8) fail("rung not reachable"); }
        key(MSG_KEY_OK);
        break;
    case NAME:
        for (i = 0; g->q.offered[i] != name_of(g->q.target); i++) {}
        while (g->sel != i) { key(MSG_KEY_1F); if (++n > 3) fail("name not reachable"); }
        key(MSG_KEY_OK);
        break;
    case ECHO:
        while (g->stars == before) {            /* the last right step gives the star and asks the next question */
            key(g->q.way[g->echo_at] > g->q.way[g->echo_at - 1] ? MSG_KEY_1E : MSG_KEY_1F);
            if (g->stars == before) until_asked();
            if (++n > 8) fail("the echo does not end");
        }
        break;
    }
    if (g->stars != before + 1 || g->mistakes) fail("a right answer was counted as a mistake");
}

int main(int argc, char **argv)
{
    static const char *const names[LEVELS] = { "1-up-or-down", "2-where", "3-seek", "4-find", "5-find-five", "6-name", "7-echo" };
    char name[64];
    int level, q;
    if (argc != 3) fail("usage: host CARD_FOLDER OUTPUT_FOLDER");
    card = argv[1]; out = argv[2];
    if (mmap((void *)0x02080000, 0x10000, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE, -1, 0)
        != (void *)0x02080000) fail("cannot map the firmware's variables");
    SD_STATE = 4; VOLUME_LEVEL = 3; KEY_SOUND_ON = 1;
    task_open(0);
    if (!g->dat || left_to_menu) fail("the game did not open (is POLIPO.DAT in the card folder?)");
    pass(200); shot("home");
    for (level = 0; level < LEVELS; level++) {
        while (g->home_level != level) key(g->home_level < level ? MSG_KEY_1F : MSG_KEY_1E);
        key(MSG_KEY_OK);
        for (q = 0; q < STARS_PER_LEVEL; q++) {
            until_asked();
            if (g->level != level) fail("wrong level");
            if (q == 0) { snprintf(name, sizeof name, "level-%s", names[level]); shot(name); }
            answer();
            if (level == 0 && q == 0) { while (g->confetti_until <= clock_ms) pass(10); pass(250); shot("right-answer"); }
        }
        if (g->stars != STARS_PER_LEVEL) fail("not every right answer gave a star");
        printf("level %d: %d stars\n", level + 1, g->stars);
        key(MSG_KEY_BACK); pass(100);
        if (g->screen != SCREEN_HOME) fail("back key did not return home");
    }
    key(MSG_KEY_24); pass(9000);
    if (g->screen != SCREEN_SONG) fail("the song did not start");
    shot("song");
    key(MSG_KEY_BACK); key(MSG_KEY_BACK);
    if (!left_to_menu) fail("back key on the home screen did not leave the game");
    task_close(0);
    if (g || KEY_SOUND_ON != 1) fail("the game did not clean up");
    puts("OK");
    return 0;
}
