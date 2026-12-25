// SPDX-License-Identifier: GPL-3.0-or-later
/* «Il polipo rosso» for the kids' camera (firmware "20260914 V4.2").
 *
 * A port of the game in ~/work/polipo-rosso (web/src/domain: music.js, levels.js, questions.js,
 * session.js, song.js; web/src/presentation/runner.js). The rules and the order of what happens
 * are the original's; what is new is the six-key layer (docs/polipo-game.md).
 *
 * Runs as the task behind the main menu's music tile (task 5). Pictures, palette, piano notes
 * and song timings come from POLIPO/POLIPO.DAT on the card (tools/mkassets.py); the voice and the
 * sung song are MP3 files in the same folder.
 */
#include "fw.h"
#include "assets.h"

#define DIR "POLIPO/"
enum { W = 320, H = 240, FRAME_MS = 60, NOTE_MS = 780, STEP_MS = 950, BEAT_MS = 590 };
enum { STARS_PER_LEVEL = 2, MOST_QUESTIONS = 4, LEVELS_PER_SITTING = 3, HINT_FROM = 2, LEVELS = 7 };

/* ---- the ladder and the scales (music.js) ---- */
static const u8 SEMIS[8] = { 0, 2, 4, 5, 7, 9, 11, 12 };
static const u8 NATURAL[7] = { 0, 2, 4, 5, 7, 9, 11 };
static const u8 TONIC[2] = { 60, 62 };                       /* Do, Re */
static const s8 NOTE_INDEX[15] = NOTE_OF_MIDI;

/* ---- the levels (levels.js) ---- */
enum { UP_DOWN, WHERE, SEEK, FIND, NAME, ECHO };
enum { SONG_ARPEGGIO = -2, SONG_SCALE = -3 };                /* pieces with no recording: played as notes */
static const struct level { u8 kind, rungs; s8 intro, song; } LEVEL[LEVELS] = {
    { UP_DOWN, 0xff, CLIP_SU_GIU, 0 },                       /* rungs: bit i = rung i is in play */
    { WHERE, 0x15, CLIP_DOVE, SONG_ARPEGGIO },
    { SEEK, 0x1f, CLIP_CERCA, 2 },
    { FIND, 0x07, CLIP_POLIPO, 1 },
    { FIND, 0x1f, -1, SONG_SCALE },
    { NAME, 0xff, -1, 3 },
    { ECHO, 0xff, CLIP_ECO, 4 },
};
static const s8 ARPEGGIO[] = { 0, 2, 4, 2, 7, 2, 4, 2, 0, 4, -1 };          /* semitones, half beats */
static const s8 SCALE[] = { 12, 2, 11, 1, 9, 1, 7, 1, 5, 1, 4, 1, 2, 1, 0, 4, -1 };

/* ---- what the session asks the screen and the sound to do (effects.js) ---- */
enum { E_PLAY, E_NOTE, E_WAIT, E_SAY, E_SING, E_MOVE, E_INKED, E_INKSHAKE, E_MOOD, E_LIGHT, E_FLASH, E_HINT, E_BUBBLE,
       E_CHOICES, E_MARK, E_HINTCHOICE, E_STARS, E_CONFETTI, E_GOHOME };
enum { CALM, GLAD, SAD, DANCE };
enum { CH_NONE, CH_UPDOWN, CH_CONFIRM, CH_NAMES };
enum { WAIT_NONE, WAIT_TIME, WAIT_VOICE, WAIT_SONG };
enum { SCREEN_HOME, SCREEN_GAME, SCREEN_SONG };
#define QUEUE 256

struct sprite { u16 w, h; u32 offset; };
struct table { u32 offset, count; };

struct game {
    void *hwin;
    u8 *dat, *fb, *bg, *to;                  /* the card file; the draw buffer; the ladder screen without what moves; where fill() and sprite() draw */
    u8 bg_ready;
    const struct sprite *spr;
    const struct table *note, *song;
    int org, dx, dy;                         /* where (x, y) is in the draw buffer */
    u8 key_sound, screen, dirty, home_level;
    u32 frame_at, rng;
    /* sound */
    int fd;                                  /* the MP3 that is playing, or -1 */
    u8 chatter;                              /* that MP3 is a note name in level 6: keys stay live */
    /* effects */
    u32 queue[QUEUE];
    u16 head, tail;
    u8 waiting;
    u32 until, sing_at;
    const u16 *events; u32 nevents, event;
    /* the screen */
    s16 oy, oy_to;
    u8 mood, inked, goal, got;
    s8 light, hint, flash, flash_right, marker, bubble, sel, mark, mark_right, hint_choice;
    u8 choices, names[3];
    u32 flash_until, shake_until, confetti_until, glad_until;
    /* the sitting (session.js) */
    u8 scale, level, started, sitting, stars, clean, asked, mistakes, near, nused, echo_at, live;
    s8 last, chosen, used[8];
    struct { u8 kind; s8 target, from, to; u8 up, len; s8 way[3]; u8 offered[3]; } q;
};
static struct game *g;

/* The code lives in two places (game.ld): most of it behind the audiobook player, and the functions
 * marked NEAR in one flash sector of the old game code. Both were chosen so that writing the game to
 * flash touches no sector that holds code the camera needs to start or to talk over USB. */
#define NEAR __attribute__((noinline, section(".near")))

/* ---- helpers ---- */
static void wipe(void *p, u32 n) { volatile u8 *d = p; while (n--) *d++ = 0; }
static int rung_y(int r) { return 220 - 16 * SEMIS[r]; }
static int in_play(int r);
static int midi_of(int r) { return TONIC[g->scale] + SEMIS[r]; }
static int name_of(int r)                                  /* step * 2 + sharp, the same for the Do above */
{
    int step = (g->scale + r) % 7;
    return step * 2 + (midi_of(r) % 12 == (NATURAL[step] + 1) % 12);
}
static int name_sprite(int n) { return n == 7 ? SPR_NAME_N3S : n == 1 ? SPR_NAME_N0S : SPR_NAME_N0 + n / 2; }
static int name_clip(int n) { return n == 7 ? CLIP_N3S : n == 1 ? CLIP_N0S : CLIP_N0 + n / 2; }

static u32 rnd(u32 n)                                       /* mulberry32, as questions.js */
{
    u32 t = g->rng += 0x6d2b79f5;
    t = (t ^ t >> 15) * (t | 1);
    t ^= t + (t ^ t >> 7) * (t | 61);
    return ((t ^ t >> 14) >> 16) * n >> 16;
}

/* ---- drawing: straight into the OSD draw buffer ---- */
static void fill(int x0, int y0, int x1, int y1, int c)
{
    int x, y;
    if (x0 < 0) x0 = 0;
    if (y0 < 0) y0 = 0;
    if (x1 > W) x1 = W;
    if (y1 > H) y1 = H;
    for (x = x0; x < x1; x++) {
        u8 *p = g->to + g->org + x * g->dx + y0 * g->dy;
        for (y = y0; y < y1; y++, p += g->dy) *p = c;
    }
}

static void sprite(int id, int x, int y)                    /* 0xff in a sprite is see-through */
{
    const struct sprite *s = &g->spr[id];
    const u8 *src = g->dat + s->offset;
    int i, j;
    for (j = 0; j < s->h; j++, src += s->w) {
        if (y + j < 0 || y + j >= H) continue;
        for (i = 0; i < s->w; i++)
            if (src[i] != 0xff && x + i >= 0 && x + i < W) g->to[g->org + (x + i) * g->dx + (y + j) * g->dy] = src[i];
    }
}

static void centred(int id, int cx, int cy) { sprite(id, cx - g->spr[id].w / 2, cy - g->spr[id].h / 2); }

static void button(int x, int y, int w, int h, int colour, int ring, int id)
{
    if (ring) fill(x - 3, y - 3, x + w + 3, y + h + 3, C_ORANGE);
    fill(x, y, x + w, y + h, colour);
    centred(id, x + w / 2, y + h / 2);
}

static int choice_colour(int i)
{
    return g->mark == i ? (g->mark_right ? C_GREEN : C_RED) : C_CREAM;
}

static void draw_game(u32 now)
{
    int r, i, x;
    /* What never changes is drawn once and copied: redrawing the whole screen each frame took the
     * processor away from the MP3 decoder, and the voice broke up. */
    if (!g->bg_ready) {
        g->to = g->bg;
        fill(0, 0, W, H, C_SEA);
        fill(0, 226, W, H, C_SAND);
        fill(4, 4, 166, 236, C_CARD);
        fill(50, 14, 54, 232, C_RAIL);
        fill(100, 14, 104, 232, C_RAIL);
        g->to = g->fb;
        g->bg_ready = 1;
    }
    fw_memcpy(g->fb, g->bg, W * H);
    for (r = 0; r < 8; r++) {
        int y = rung_y(r), c = r == 0 ? C_YELLOW : r == 3 ? C_PINK : r == 4 ? C_BLUE : C_RUNG, t = c == C_RUNG ? 1 : 3;
        int out = g->screen == SCREEN_GAME && !in_play(r);  /* a rung this level does not use: pale, no numeral */
        if (out) c = C_RAIL, t = 1;
        if (g->light == r || (g->hint == r && (now / 300 & 1))) c = C_ORANGE, t = 4;
        if (g->flash == r && now < g->flash_until) c = g->flash_right ? C_GREEN : C_RED, t = 5;
        fill(54, y - t, 100, y + t, c);
        if (!out) centred(SPR_ROMAN_1 + r, 26, y);
    }
    if (g->marker >= 0) sprite(SPR_MARKER, 106, rung_y(g->marker) - 7);
    x = 112 + (g->marker >= 0 ? 12 : 0);
    if (now < g->shake_until) x += (now / 40 & 1) ? 4 : -4;
    if (g->inked) sprite(SPR_INK, x, g->oy - 24);
    else sprite(SPR_OCTO_CALM + g->mood, x, g->oy - 20 - (now < g->glad_until ? 5 : 0));

    for (i = 0; i < g->goal; i++) sprite(i < g->got ? SPR_STAR_ON : SPR_STAR_OFF, 314 - 20 * (g->goal - i), 6);
    if (g->bubble >= 0) button(196, 34, 104, 44, C_CARD, 0, g->bubble);
    if (g->choices == CH_UPDOWN) {
        button(214, 92, 68, 46, choice_colour(0), g->hint_choice == 0, SPR_ARROW_UP);
        button(214, 148, 68, 46, choice_colour(1), g->hint_choice == 1, SPR_ARROW_DOWN);
    } else if (g->choices == CH_CONFIRM) {
        button(214, 112, 68, 50, C_CREAM, 0, SPR_HERE);
    } else if (g->choices == CH_NAMES) {
        for (i = 0; i < 3; i++) button(198, 88 + 46 * i, 100, 38, choice_colour(i), g->sel == i, name_sprite(g->names[i]));
    }
    if (g->waiting || g->head != g->tail || g->fd >= 0) sprite(SPR_SPEAKER, 298, 204);
    if (now < g->confetti_until) {
        static const u8 colours[4] = { C_YELLOW, C_PINK, C_BLUE, C_ORANGE };
        u32 t = (700 - (g->confetti_until - now)) / 4;
        for (i = 0; i < 24; i++) {
            int cx = (i * 97 + 31) % 312, cy = (i * 53 + t * (3 + i % 3) / 2) % 240;
            fill(cx, cy, cx + 5, cy + 5, colours[i & 3]);
        }
    }
}

static void draw_home(void)
{
    int i;
    fill(0, 0, W, H, C_SEA);
    fill(0, 226, W, H, C_SAND);
    centred(SPR_TITLE, W / 2, 18);
    sprite(SPR_OCTO_BIG, 6, 84);
    for (i = 0; i < LEVELS; i++) {
        if (i == g->home_level) sprite(SPR_LEVEL_RING, 47 + 32 * i, 39);
        sprite(SPR_LEVEL_1 + i, 50 + 32 * i, 42);
    }
    sprite(SPR_PLAY, 206, 82);
    sprite(g->scale ? SPR_CHIP_DO_OFF : SPR_CHIP_DO_ON, 186, 140);
    sprite(g->scale ? SPR_CHIP_RE_ON : SPR_CHIP_RE_OFF, 234, 140);
    sprite(SPR_SONG, 168, 176);
}

/* ---- sound: notes from memory, voice and song through the MP3 decoder. One at a time. ---- */
static int volume(void) { int v = VOLUME_LEVEL; return (v ? v : 1) * 10; }

static void voice_stop(void)
{
    if (mp3_state()) mp3_stop();
    if (g->fd >= 0) { fs_close(g->fd); g->fd = -1; }
    g->chatter = 0;
}

static void note(int midi)
{
    struct ui_snd s;
    const struct table *n;
    if (midi < 60 || midi > 74 || NOTE_INDEX[midi - 60] < 0) return;
    voice_stop();
    if (audio_busy()) ui_snd_stop();
    n = &g->note[NOTE_INDEX[midi - 60]];
    s.format = 6; s.shift = 1; s.rate = 16000; s.bytes = n->count; s.source = 2; s.pad = 0; s.data = g->dat + n->offset;
    dac_set_volume(volume());
    ui_snd_start(&s);
}

static int voice(char kind, int a, int b)                   /* POLIPO/V07.MP3, POLIPO/SD2.MP3 */
{
    static const char name[] = DIR "V00.MP3";
    char path[sizeof name];
    u32 i;
    for (i = 0; i < sizeof name; i++) path[i] = name[i];
    path[7] = kind; path[8] = a; path[9] = b;
    voice_stop();
    if (audio_busy()) ui_snd_stop();
    g->fd = fs_open(path, 1);
    if (g->fd < 0) return -1;
    mp3_play(g->fd, volume());
    if (mp3_state() != 1) { voice_stop(); return -1; }
    return 0;
}
static int say(int clip) { return voice('V', '0' + clip / 10, '0' + clip % 10); }

NEAR static void voice_pump(void)                                /* from the idle handler */
{
    int r;
    if (g->fd < 0 || mp3_state() != 1) return;
    r = mp3_step();
    if (r == 1 && !MP3_STARTED && MP3_RING_COUNT) { MP3_STARTED = 1; mp3_dac_start(); }   /* too short to start by itself */
    if (r == 2) voice_stop();
}

/* ---- the effect queue (runner.js) ---- */
static void em(u32 e)                                       /* e = type | a << 8 | b << 16 */
{
    u16 next = (g->tail + 1) % QUEUE;
    if (next == g->head) return;
    g->queue[g->tail] = e;
    g->tail = next;
}
/* Three ways to say the same, to keep the many call sites small: EM for constants (one instruction to
 * load), emit for a computed argument, emitb when the second argument is used, pause for a wait. */
#define EM(type, a) em((type) | ((a) & 0xff) << 8)
static void emit(int type, int a) { em((u32)type | (u32)(a & 0xff) << 8); }
static void emitb(int type, int a, int b) { em((u32)type | (u32)(a & 0xff) << 8 | (u32)b << 16); }
static void pause(int ms) { em(E_WAIT | (u32)ms << 16); }
static int busy(void) { return g->waiting || g->head != g->tail; }
static void cancel(void) { g->head = g->tail = 0; g->waiting = WAIT_NONE; voice_stop(); if (audio_busy()) ui_snd_stop(); }

static void play(int r) { emit(E_PLAY, r); }
static void hear2(int a, int b) { play(a); pause(NOTE_MS); play(b); pause(NOTE_MS); }

/* ---- the sitting (session.js) ---- */
static int level_goal(void) { int left = LEVELS - g->started; return STARS_PER_LEVEL * (left < LEVELS_PER_SITTING ? left : LEVELS_PER_SITTING); }
static int in_play(int r) { return LEVEL[g->level].rungs >> r & 1; }
static int key_of(int r) { int k = LEVEL[g->level].kind; return k == FIND || k == NAME ? name_of(r) : 100 + r; }
static int was_used(int key) { int i; for (i = 0; i < g->nused; i++) if (key_of(g->used[i]) == key) return 1; return 0; }

static int fresh(void)                                      /* a rung of the level, not the last one, each once per turn */
{
    s8 pick[8], other[8];
    int r, np = 0, no = 0;
    for (r = 0; r < 8; r++) {
        if (!in_play(r) || (g->last >= 0 && key_of(r) == key_of(g->last))) continue;
        other[no++] = r;
        if (!was_used(key_of(r))) pick[np++] = r;
    }
    return np ? pick[rnd(np)] : other[rnd(no)];
}

static void ask(void);

static void teach(void)                                     /* before a level of names the octopus climbs and the voice names each rung */
{
    int r;
    EM(E_SAY, CLIP_GUARDA);
    for (r = 0; r < 8; r++) {
        if (!in_play(r)) continue;
        play(r); emit(E_LIGHT, r); emit(E_MOVE, r); emit(E_BUBBLE, name_sprite(name_of(r))); pause(180);
        emit(E_SAY, name_clip(name_of(r))); pause(STEP_MS - 600);
    }
    EM(E_LIGHT, -1); EM(E_MOVE, 0); EM(E_BUBBLE, -1); pause(450);
}

static void begin_level(void)
{
    g->clean = g->asked = g->near = g->nused = 0;
    g->last = -1;
    EM(E_INKED, 0); EM(E_MOVE, 0); EM(E_MOOD, CALM); EM(E_CHOICES, CH_NONE); EM(E_BUBBLE, -1);
    if (LEVEL[g->level].intro >= 0) emit(E_SAY, LEVEL[g->level].intro);
    if (LEVEL[g->level].kind == FIND) teach();
    ask();
}

NEAR static void present(int show)                               /* the way of the echo: the first note is shown, the others are for the ear */
{
    int k;
    g->echo_at = 1;                                         /* on the camera the first note needs no key */
    EM(E_HINT, -1); EM(E_INKED, 0); EM(E_MOOD, CALM);
    for (k = 0; k < g->q.len; k++) {
        play(g->q.way[k]);
        if (k == 0 || show) { emit(E_MOVE, g->q.way[k]); emit(E_LIGHT, g->q.way[k]); }
        else { EM(E_LIGHT, -1); EM(E_INKED, 1); }
        pause(NOTE_MS);
    }
    EM(E_LIGHT, -1); EM(E_INKED, 0); emit(E_MOVE, g->q.way[0]); emit(E_HINT, g->q.way[0]); EM(E_BUBBLE, SPR_NAME_QUESTION);
}

static void ask(void)
{
    int r, all = 1, kind = LEVEL[g->level].kind, t;
    g->asked++; g->mistakes = 0; g->chosen = -1; g->live = 1;
    for (r = 0; r < 8; r++) if (in_play(r) && !was_used(key_of(r))) all = 0;
    if (all) g->nused = 0;                                  /* a new turn */
    g->q.kind = kind; g->q.target = -1;
    EM(E_HINT, -1); EM(E_LIGHT, -1); EM(E_MOOD, CALM); EM(E_BUBBLE, -1);
    if (kind == UP_DOWN) {                                  /* far apart at first, nearer after every right answer */
        int span = g->near == 0 ? 4 + rnd(4) : g->near == 1 ? 2 + rnd(2) : 1, from;
        do from = rnd(8); while (from - span < 0 && from + span > 7);
        g->q.from = from;
        g->q.to = from + span > 7 ? from - span : from - span < 0 ? from + span : from + (rnd(2) ? span : -span);
        g->q.up = g->q.to > from;
        EM(E_CHOICES, CH_UPDOWN); EM(E_INKED, 1); EM(E_MOVE, 0); hear2(from, g->q.to);
        return;
    }
    if (kind == ECHO) {                                     /* two notes, then three after the first star, by step */
        g->q.len = g->clean >= 1 ? 3 : 2;
        g->q.way[0] = rnd(8);
        for (r = 1; r < g->q.len;) {
            int next = g->q.way[r - 1] + (rnd(2) ? 1 : -1);
            if (next >= 0 && next <= 7) g->q.way[r++] = next;
        }
        EM(E_CHOICES, CH_NONE);
        present(0);
        return;
    }
    t = g->q.target = fresh();
    g->last = t;
    if (g->nused < 8) g->used[g->nused++] = t;
    if (kind == WHERE || kind == SEEK) {
        emit(E_CHOICES, kind == SEEK ? CH_CONFIRM : CH_NONE); EM(E_INKED, 1); EM(E_MOVE, 0); hear2(0, t);
        EM(E_BUBBLE, SPR_NAME_QUESTION);
    } else if (kind == FIND) {
        EM(E_CHOICES, CH_NONE); EM(E_INKED, 0); emit(E_BUBBLE, name_sprite(name_of(t))); emit(E_SAY, name_clip(name_of(t)));
    } else {                                                /* NAME: the right name and two others of the level, shuffled */
        int n = 0, i, right = name_of(t);
        u8 others[8];
        for (r = 0; r < 8; r++) {
            int nm = name_of(r), seen = nm == right || !in_play(r);
            for (i = 0; i < n; i++) if (others[i] == nm) seen = 1;
            if (!seen) others[n++] = nm;
        }
        for (i = 0; i < 2; i++) { int j = i + rnd(n - i), v = others[j]; others[j] = others[i]; g->q.offered[i] = v; }
        g->q.offered[2] = right;
        for (i = 2; i > 0; i--) { int j = rnd(i + 1), v = g->q.offered[j]; g->q.offered[j] = g->q.offered[i]; g->q.offered[i] = v; }
        EM(E_INKED, 0); emit(E_MOVE, t); emit(E_LIGHT, t); play(t); EM(E_BUBBLE, SPR_NAME_QUESTION);
        EM(E_CHOICES, CH_NAMES); pause(500); EM(E_SAY, CLIP_CHE_NOTA);
    }
}

static void sing_notes(const s8 *v)                         /* a piece of the song the recording does not have */
{
    EM(E_MOOD, DANCE); EM(E_INKED, 0);
    for (; v[0] >= 0; v += 2) {
        int r, rung = 7;
        for (r = 0; r < 8; r++) if (SEMIS[r] == v[0]) rung = r;
        emit(E_NOTE, TONIC[g->scale] + v[0]); emit(E_MOVE, rung); emit(E_LIGHT, rung);
        emit(E_BUBBLE, name_sprite(name_of(rung))); pause(v[1] * BEAT_MS / 2);
    }
    EM(E_LIGHT, -1); EM(E_MOOD, CALM); EM(E_MOVE, 0); EM(E_BUBBLE, -1);
}

static void sing(int song)
{
    if (song == SONG_ARPEGGIO) sing_notes(ARPEGGIO);
    else if (song == SONG_SCALE) sing_notes(SCALE);
    else emit(E_SING, song);
}

static void reward(int clip)                                /* a right answer: a star when it came at once, praise, then on */
{
    int song = LEVEL[g->level].song, over, once = g->mistakes == 0;
    g->live = 0;
    if (once) { g->clean++; g->stars++; emit(E_STARS, g->stars); }
    emit(E_CONFETTI, once ? 18 : 6); pause(750);
    if (clip >= 0) emit(E_SAY, clip);
    emit(E_SAY, CLIP_PRAISE1 + rnd(4)); pause(400);
    if (g->clean < STARS_PER_LEVEL && g->asked < MOST_QUESTIONS) { ask(); return; }

    g->level++; g->sitting++;
    over = g->level >= LEVELS;                              /* the path is walked: next time it begins again */
    if (over) g->level = 0;
    g->home_level = g->level;
    EM(E_SAY, CLIP_CANZONE);
    if (over) { EM(E_CONFETTI, 60); pause(700); }
    sing(over ? 4 : song);
    if (!over && g->sitting < LEVELS_PER_SITTING) { EM(E_SAY, CLIP_AVANTI); begin_level(); return; }
    EM(E_CONFETTI, 90); pause(700); EM(E_SAY, CLIP_PARTY); pause(600); EM(E_GOHOME, 0);
}

static void on_rung(int i)                                  /* a rung is chosen. It always sounds. */
{
    int kind = g->q.kind, t = g->q.target, right;
    if (!g->live) return;
    play(i);
    if (kind == SEEK) { g->chosen = i; emit(E_LIGHT, i); emit(E_MOVE, i); return; }     /* only trying */
    if (kind == ECHO) {
        if (i == g->q.way[g->echo_at]) {
            g->echo_at++;
            EM(E_HINT, -1); EM(E_INKED, 0); emit(E_MOVE, i); emit(E_LIGHT, i); emitb(E_FLASH, i, 1);
            if (g->echo_at == g->q.len) { EM(E_MOOD, GLAD); reward(-1); }
            return;
        }
        g->mistakes++;
        emit(E_FLASH, i); pause(900);
        present(g->mistakes >= HINT_FROM);
        return;
    }
    if (kind != WHERE && kind != FIND) return;
    right = kind == FIND ? in_play(i) && name_of(i) == name_of(t) : i == t;                   /* the Do above is a Do too */
    if (right) {
        EM(E_INKED, 0); emitb(E_FLASH, i, 1); emit(E_LIGHT, i); emit(E_MOVE, i); EM(E_MOOD, GLAD);
        reward(-1);
        return;
    }
    g->mistakes++;
    emit(E_FLASH, i); emit(kind == FIND ? E_MOOD : E_INKSHAKE, SAD); pause(850); EM(E_MOOD, CALM);
    if (g->mistakes >= HINT_FROM) emit(E_HINT, t);
    if (kind == FIND) { emit(E_BUBBLE, name_sprite(name_of(t))); emit(E_SAY, name_clip(name_of(t))); }
    else hear2(0, t);
}

static void on_up_down(int up)
{
    if (!g->live) return;
    if (up == g->q.up) {
        g->near++;
        emitb(E_MARK, up ? 0 : 1, 1); emit(E_MOVE, g->q.from); EM(E_INKED, 0); play(g->q.from); emit(E_LIGHT, g->q.from);
        pause(NOTE_MS); emit(E_MOVE, g->q.to); play(g->q.to); emit(E_LIGHT, g->q.to); EM(E_MOOD, GLAD);
        reward(-1);
        return;
    }
    g->mistakes++;
    emit(E_MARK, up ? 0 : 1); pause(800);
    if (g->mistakes >= HINT_FROM) emit(E_HINTCHOICE, g->q.up ? 0 : 1);
    hear2(g->q.from, g->q.to);
}

static void on_confirm(void)                                /* "it is here", on the rung the child stopped on */
{
    int t = g->q.target;
    if (!g->live) return;
    if (g->chosen < 0) { hear2(0, t); return; }
    if (g->chosen == t) { EM(E_INKED, 0); play(t); emitb(E_FLASH, t, 1); EM(E_MOOD, GLAD); reward(-1); return; }
    g->mistakes++;
    EM(E_INKSHAKE, 0); pause(800);
    if (g->mistakes >= HINT_FROM) emit(E_HINT, t);
    hear2(0, t);
}

static void on_name(int index)
{
    int t = g->q.target, right = name_of(t);
    if (!g->live) return;
    if (g->q.offered[index] == right) {
        emitb(E_MARK, index, 1); emit(E_BUBBLE, name_sprite(right)); play(t); emitb(E_FLASH, t, 1); EM(E_MOOD, GLAD);
        reward(name_clip(right));
        return;
    }
    g->mistakes++;
    emit(E_MARK, index); EM(E_MOOD, SAD); pause(750); EM(E_MOOD, CALM); play(t);
}

static void repeat(void)
{
    int t = g->q.target;
    if (!g->live) return;
    switch (g->q.kind) {
    case UP_DOWN: hear2(g->q.from, g->q.to); break;
    case WHERE: case SEEK: hear2(0, t); break;
    case FIND: emit(E_BUBBLE, name_sprite(name_of(t))); emit(E_SAY, name_clip(name_of(t))); break;
    case NAME: play(t); emitb(E_FLASH, t, 1); break;
    case ECHO: present(g->mistakes >= HINT_FROM); break;
    }
}

NEAR static void start(void)
{
    g->screen = SCREEN_GAME;
    g->level = g->started = g->home_level;
    g->sitting = g->stars = g->live = 0;
    g->light = g->hint = g->flash = g->marker = g->bubble = g->mark = g->hint_choice = -1;
    g->choices = CH_NONE; g->inked = 0; g->mood = CALM;
    g->oy = g->oy_to = rung_y(0);
    g->rng ^= tick_ms() ^ rtc_seconds();
    EM(E_STARS, 0);
    begin_level();
}

static void go_home(void)
{
    cancel();
    g->screen = SCREEN_HOME;
    g->dirty = 1;
}

/* ---- playing the effects out ---- */
static void song_done(void)
{
    g->light = -1; g->mood = CALM; g->oy_to = rung_y(0); g->bubble = -1;
    if (g->screen == SCREEN_SONG) go_home();
}

static void apply(u32 e)
{
    int a = (s8)(e >> 8), b = e >> 16;
    switch (e & 0xff) {
    case E_PLAY: note(midi_of(a)); break;
    case E_NOTE: note(a); break;
    case E_WAIT: g->waiting = WAIT_TIME; g->until = tick_ms() + b; break;
    case E_SAY: if (say(a) == 0) g->waiting = WAIT_VOICE; break;
    case E_SING:
        g->hint = g->light = -1; g->inked = 0; g->mood = DANCE; g->marker = -1; g->choices = CH_NONE;
        if (voice('S', g->scale ? 'R' : 'D', '0' + a) == 0) {
            const struct table *t = &g->song[g->scale * SONG_FILES_PER_SCALE + a];
            g->events = (const u16 *)(g->dat + t->offset); g->nevents = t->count; g->event = 0;
            g->sing_at = tick_ms();
            g->waiting = WAIT_SONG;
        } else song_done();
        break;
    case E_MOVE: g->oy_to = rung_y(a); break;
    case E_INKED: g->inked = a; break;
    case E_INKSHAKE: g->shake_until = tick_ms() + 450; break;
    case E_MOOD: g->mood = a; if (a == GLAD) g->glad_until = tick_ms() + 550; if (a == SAD) g->shake_until = tick_ms() + 450; break;
    case E_LIGHT: g->light = a; break;
    case E_FLASH: g->flash = a; g->flash_right = b; g->flash_until = tick_ms() + 500; break;
    case E_HINT: g->hint = a; break;
    case E_BUBBLE: g->bubble = a; break;
    case E_CHOICES:
        g->choices = a; g->mark = g->hint_choice = -1; g->sel = 0; g->marker = -1;
        if (a == CH_NAMES) { g->names[0] = g->q.offered[0]; g->names[1] = g->q.offered[1]; g->names[2] = g->q.offered[2]; }
        break;
    case E_MARK: g->mark = a; g->mark_right = b; break;
    case E_HINTCHOICE: g->hint_choice = a; break;
    case E_STARS: g->got = a; g->goal = level_goal(); break;
    case E_CONFETTI: g->confetti_until = tick_ms() + 700; break;      /* over before the voice speaks: animation and MP3 together stutter */
    case E_GOHOME: go_home(); break;
    }
    g->dirty = 1;
}

static void run(u32 now)
{
    int was = busy() || g->fd >= 0;
    if (g->waiting == WAIT_TIME && (int)(now - g->until) >= 0) g->waiting = WAIT_NONE;
    if (g->waiting == WAIT_VOICE && g->fd < 0) g->waiting = WAIT_NONE;
    if (g->waiting == WAIT_SONG) {                          /* the octopus follows the song (runner.js follow) */
        u32 cs = (now - g->sing_at) / 10;
        while (g->event < g->nevents && g->events[2 * g->event] <= cs) {
            s8 perch = g->events[2 * g->event + 1], named = g->events[2 * g->event + 1] >> 8;
            g->light = named;
            g->bubble = named >= 0 ? name_sprite(name_of(named)) : -1;
            if (named >= 0) g->oy_to = rung_y(named);
            else if (perch >= 0) g->oy_to = rung_y(perch);
            g->event++; g->dirty = 1;
        }
        if (g->fd < 0) { g->waiting = WAIT_NONE; song_done(); g->dirty = 1; }
    }
    while (!g->waiting && g->head != g->tail) {
        u32 e = g->queue[g->head];
        g->head = (g->head + 1) % QUEUE;
        apply(e);
    }
    /* the marker for the levels where a rung is chosen with the arrows and OK */
    if (g->screen == SCREEN_GAME && g->live && !busy() && g->marker < 0 && (g->q.kind == WHERE || g->q.kind == FIND)) {
        int r = 0;
        while (!in_play(r)) r++;
        g->marker = r; g->dirty = 1;
    }
    if (was != (busy() || g->fd >= 0)) g->dirty = 1;        /* the speaker sign comes and goes */
}

/* ---- the task ---- */
static void frame(u32 now)
{
    int moving = g->oy != g->oy_to;
    if (moving) {
        int d = g->oy_to - g->oy, s = d < 0 ? -d : d, step = s / 3 + 4;
        g->oy += s <= step ? d : d < 0 ? -step : step;
    }
    if (g->screen != SCREEN_HOME && (moving || g->hint >= 0 || now < g->flash_until + FRAME_MS || now < g->shake_until + FRAME_MS
                                     || now < g->confetti_until + FRAME_MS || now < g->glad_until + FRAME_MS)) g->dirty = 1;
    if (!g->dirty) return;
    g->dirty = 0;
    if (g->screen == SCREEN_HOME) draw_home(); else draw_game(now);
    osd_present(1);
}

NEAR static void task_idle(int arg)
{
    u32 now;
    (void)arg;
    if (!g || !g->dat) return;
    voice_pump();
    now = tick_ms();
    run(now);
    if ((int)(now - g->frame_at) >= FRAME_MS) { g->frame_at = now; frame(now); voice_pump(); }
}

static void step_marker(int d)                              /* to the next rung of the level in that direction, if any */
{
    int r = g->marker + d;
    while (r >= 0 && r <= 7 && !in_play(r)) r += d;
    if (r >= 0 && r <= 7) { g->marker = r; g->dirty = 1; }
}

static void arrow(int d)                                    /* d: +1 up, -1 down */
{
    if (g->screen == SCREEN_HOME) {
        int l = g->home_level - d;                          /* up = an earlier level */
        if (l >= 0 && l < LEVELS) { g->home_level = l; g->dirty = 1; }
        return;
    }
    if (g->screen != SCREEN_GAME || !g->live || busy()) return;
    switch (g->q.kind) {
    case UP_DOWN: on_up_down(d > 0); break;
    case WHERE: case FIND: step_marker(d); break;
    case SEEK: {
        int r = (g->chosen < 0 ? 0 : g->chosen) + d;
        if (g->chosen < 0 && d < 0) r = 0;
        if (r >= 0 && r <= 7 && in_play(r)) on_rung(r);
        break;
    }
    case NAME:
        if (g->sel - d >= 0 && g->sel - d <= 2) g->sel -= d;                /* up = the bubble above */
        if (say(name_clip(g->names[g->sel])) == 0) g->chatter = 1;          /* the voice reads it out */
        g->dirty = 1;
        break;
    case ECHO: {
        int r = g->q.way[g->echo_at - 1] + d;
        if (r >= 0 && r <= 7) on_rung(r);
        break;
    }
    }
}

static int on_key(int key, int argc, u32 *argv)
{
    if (!g || !g->dat || argc != 1 || argv[0] != EV_PRESS) return 0;
    if (g->chatter && key != MSG_KEY_BACK && g->fd >= 0 && !busy()) voice_stop();   /* a new key cuts the spoken name short */
    if (key == MSG_KEY_BACK) {
        if (g->screen == SCREEN_HOME) task_switch(TASK_MAIN_MENU, 0); else go_home();
    } else if (key == MSG_KEY_1E) arrow(1);
    else if (key == MSG_KEY_1F) arrow(-1);
    else if (g->screen == SCREEN_HOME) {
        if (key == MSG_KEY_OK) start();
        else if (key == MSG_KEY_2C) g->scale ^= 1;
        else if (key == MSG_KEY_24) {                       /* the song, on the ladder */
            start(); cancel();
            g->screen = SCREEN_SONG; g->goal = 0; g->live = 0;
            EM(E_SING, 4);
        }
    } else if (g->screen == SCREEN_SONG) go_home();
    else if (g->live && !busy()) {
        if (key == MSG_KEY_2C) repeat();
        else if (key == MSG_KEY_OK) switch (g->q.kind) {
            case WHERE: case FIND: if (g->marker >= 0) on_rung(g->marker); break;
            case SEEK: on_confirm(); break;
            case NAME: on_name(g->sel); break;
        }
    }
    g->dirty = 1;
    return 0;
}

static int on_up(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_1E, c, v); }
static int on_down(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_1F, c, v); }
static int on_ok(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_OK, c, v); }
static int on_back(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_BACK, c, v); }
static int on_printer(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_2C, c, v); }
static int on_picture(void *w, int c, u32 *v) { (void)w; return on_key(MSG_KEY_24, c, v); }
static int on_redraw(void *w, int c, u32 *v) { (void)w; (void)c; (void)v; if (g) g->dirty = 1; return 0; }

static int load(void)                                       /* POLIPO.DAT, whole, into memory */
{
    int fd = fs_open(DIR "POLIPO.DAT", 1), size, at;
    const u32 *h;
    if (fd < 0) return -1;
    size = fs_size(fd);
    g->dat = size > 0x400 ? fw_malloc((size + 0x3fff) & ~0x3fff, 0x40) : 0;
    for (at = 0; g->dat && at < size; at += 0x4000)
        if (fs_read(fd, g->dat + at, 0x4000) <= 0) { fw_free(g->dat); g->dat = 0; }
    fs_close(fd);
    if (!g->dat) return -1;
    h = (const u32 *)g->dat;
    if (h[0] != 0x494c4f50 || h[3] < SPR_COUNT || h[5] < NOTE_COUNT) { fw_free(g->dat); g->dat = 0; return -1; }
    dcache_writeback(g->dat, size);                         /* the DAC reads the notes by DMA */
    g->spr = (const struct sprite *)(g->dat + h[4]);
    g->note = (const struct table *)(g->dat + h[6]);
    g->song = (const struct table *)(g->dat + h[8]);
    osd_set_palette(0, (const u32 *)(g->dat + h[2]));
    return 0;
}

static int on_open(void *hwin, int argc, u32 *argv)
{
    int rot = osd_rotation();                               /* how (x, y) lies in the draw buffer: 5 on this camera */
    (void)argc; (void)argv;
    g->hwin = hwin;
    if (rot == 5) { g->org = H - 1; g->dx = H; g->dy = -1; }
    else if (rot == 4) { g->org = (W - 1) * H; g->dx = -H; g->dy = 1; }
    else if (rot == 3) { g->org = (H - 1) * W + W - 1; g->dx = -1; g->dy = -W; }
    else { g->org = 0; g->dx = 1; g->dy = W; }
    g->to = g->fb = osd_get_buffer();
    g->bg = fw_malloc(W * H, 0x40);
    /* Mount afresh: after a USB session the firmware still holds the card as it was before the PC changed it. */
    if (!g->bg || SD_STATE < 3 || fs_mount() < 0 || load() < 0) { task_switch(TASK_MAIN_MENU, 0); return 0; }
    g->dirty = 1;
    return 0;
}

static const u32 msg_table[][2] = {
    { MSG_OPEN, (u32)on_open }, { MSG_CLOSE, (u32)on_redraw }, { MSG_FOCUS, (u32)on_redraw },
    { MSG_KEY_1E, (u32)on_up }, { MSG_KEY_1F, (u32)on_down }, { MSG_KEY_OK, (u32)on_ok }, { MSG_KEY_BACK, (u32)on_back },
    { MSG_KEY_2C, (u32)on_printer }, { MSG_KEY_24, (u32)on_picture }, { MSG_1S, (u32)on_redraw },
    { MSG_END, 0 },
};

static u32 layout[2][12] = { W_FRAME(), W_END() };          /* only the window itself: the game draws everything */

static void task_open(int arg)
{
    (void)arg;
    g = fw_malloc(sizeof *g, 0x40);
    if (!g) { task_switch(TASK_MAIN_MENU, 0); return; }
    wipe(g, sizeof *g);
    g->fd = -1;
    g->key_sound = KEY_SOUND_ON;                            /* the firmware's key click would take the DAC from us */
    KEY_SOUND_ON = 0;
    fw_src_stop(0);
    fw_mode(7);
    gbk_load_a();
    gbk_load_b();
    mp3_lib_init(0x40, 0x900, 0x1000);
    osd_layer_init(1);
    window_open((void *)0x0207ef14, 0);                     /* the stock music player's window descriptor, now ours */
}

static void task_close(int arg)
{
    (void)arg;
    if (!g) return;
    cancel();
    dac_stop();
    mp3_lib_free();
    gbk_free_a();
    gbk_free_b();
    KEY_SOUND_ON = g->key_sound;
    if (g->dat) fw_free(g->dat);
    if (g->bg) fw_free(g->bg);
    fw_free(g);
    g = 0;
}

/* For RAM trials: called once over USB after loading, to leave USB mode for the main menu. */
static void go_menu(void) { task_switch(TASK_MAIN_MENU, 0); }

__attribute__((section(".head"), used))
static const u32 head[] = { 0x4c4f5021u /* "!POL" */, (u32)task_open, (u32)task_close, (u32)task_idle,
                            (u32)msg_table, (u32)layout, (u32)go_menu };
