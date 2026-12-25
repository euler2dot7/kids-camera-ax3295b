/* Firmware "20260914 V4.2" as seen from our code. Addresses are in fw.ld. */
#ifndef FW_H
#define FW_H

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef short s16;
typedef signed char s8;

void fw_src_stop(int);
void fw_mode(int);
void osd_layer_init(int);
void window_open(void *desc, int nargs);
void *win_child(void *hwin, int id);
void widget_set_res(void *widget, const void *res);
void widget_show(void *widget, int on);
void widget_msg_e(void *widget, int colour);
void widget_msg_d(void *widget, int colour);
void *progress_create(int x, int y, int w, int h, int a, int b, int c);
void progress_after(int);
void progress_set(void *widget, int percent);
void task_switch(int id, int arg);
void idle_reset(int);
int get_setting(int index);
void set_setting(int index, u32 option);
void dac_volume_raw(int vol);
void dac_stop(void);
int audio_busy(void);
int mp3_lib_init(int slots, int slot_bytes, int in_bytes);
void mp3_lib_free(void);
void mp3_play(int fd, int vol);
int mp3_step(void);
void mp3_dac_start(void);
void mp3_pause(void);
void mp3_stop(void);
int mp3_state(void);
u32 mp3_total_seconds(void);
void gbk_load_a(void);
void gbk_load_b(void);
void gbk_free_a(void);
void gbk_free_b(void);
int fs_open(const char *path, int mode);
int fs_close(int fd);
int fs_read(int fd, void *buf, u32 len);
int fs_write(int fd, const void *buf, u32 len);
int fs_lseek(int fd, u32 offset);
int fs_tell(int fd);
int f_findfirst(void *dir, void *info, const char *path, const char *pattern);
int f_findnext(void *dir, void *info);
int f_closedir(void *dir);
int file_type(const char *name);
void *fw_malloc(u32 size, u32 align);
void fw_free(void *p);
u32 tick_ms(void);
void delay_ms(u32 ms);
int msg_post(void *queue, u32 word);
void lcd_get_size(volatile u16 *w, volatile u16 *h);
int jpeg_res_decode(int res, void *y, void *uv, int w, int h);
void stock_draw_background(void);
void stock_battery_update(void *hwin);

/* added for the game */
u8 *osd_get_buffer(void);
void osd_present(int force);
int osd_rotation(void);
int osd_set_palette(int layer, const u32 *palette);
struct ui_snd { u8 format, shift; u16 rate; u32 bytes; u16 source, pad; const void *data; };   /* format 6, shift 1, source 2 = PCM in RAM */
int ui_snd_start(const struct ui_snd *sound);
void ui_snd_stop(void);
int dac_set_volume(int volume);
void dcache_writeback(const void *p, u32 len);
int fs_size(int fd);
u32 rtc_seconds(void);
int fs_mount(void);
void *fw_memcpy(void *dst, const void *src, u32 bytes);

/* global state block */
#define STATE          ((volatile u8 *)0x020886fc)
#define SD_STATE       (STATE[5])                 /* 3 or 4 = card usable, 4 = writable */
#define VOLUME_LEVEL   (STATE[0x70])              /* 0..7 */
#define KEY_SOUND_ON   (STATE[7])                 /* non-zero: the firmware plays a click on every key */
#define MSG_QUEUE      (*(void **)(0x020886fc + 0x80))

/* the stock player's background picture variables, which stock_draw_background() reads */
#define BG_W           (*(volatile u16 *)0x0208519e)
#define BG_H           (*(volatile u16 *)0x0208519c)
#define BG_BUF         (*(void *volatile *)0x020851a0)

/* MP3 library */
struct mp3_input { int fd; void *mem; u32 size; u32 consumed; u8 *buf; u32 inlen; };
#define MP3_IN         ((volatile struct mp3_input *)0x0208a4a8)
#define MP3_CTX        (*(u8 *volatile *)0x0208a4c0)
#define MP3_ID3_LEN    (*(volatile u32 *)(MP3_CTX + 0x74cc))
#define MP3_VOLUME     (*(volatile u8 *)(MP3_CTX + 0x74d0))
#define MP3_STARTED    (*(volatile u8 *)(MP3_CTX + 0x74dc))   /* 1 once the DAC was started for this file */
#define MP3_RING_COUNT (*(volatile u16 *)0x0208a4c6)           /* decoded buffers waiting for the DAC */

/* directory listing (FatFs) */
#define DIR_BYTES      0x4c
#define FILINFO_BYTES  0x11c
#define FILINFO_NAME   0x1a

/* messages */
enum { MSG_SD = 0x01, MSG_500MS = 0x09, MSG_200MS = 0x0a, MSG_1S = 0x0b, MSG_OPEN = 0x10, MSG_CLOSE = 0x11, MSG_FOCUS = 0x12,
       MSG_TRACK_END = 0x1b, MSG_KEY_1E = 0x1e, MSG_KEY_1F = 0x1f, MSG_KEY_24 = 0x24, MSG_KEY_BACK = 0x26,
       MSG_KEY_OK = 0x27, MSG_KEY_2C = 0x2c, MSG_END = 0x2f };
enum { EV_PRESS = 0, EV_HELD = 1, EV_RELEASE = 2 };
enum { TASK_MAIN_MENU = 6 };

/* window layout entries: 12 words each, see docs/internals-ui-tasks.md */
#define W_NONE 0x7fffffffu
#define W_FRAME() \
    { 0x020226b8, 0x0000ffff, 0x01400000, 0x000800f0, 0x000000f9, W_NONE, 0, W_NONE, 0x0000ff00, 0, 0xf9ff0000, 0x0000ffff }
#define W_RECT(id, x, y, w, h, colour) \
    { 0x02025480, (id) | (x) << 16, (y) | (w) << 16, (h), 0xff, W_NONE, 0, W_NONE, \
      (colour) << 8, 0, 0xff000000u | (colour) << 16, 0x0000ffff }
#define W_TEXT(id, x, y, w, h, str, font, colour, align, bg) \
    { 0x020257c0, (id) | (x) << 16, (y) | (w) << 16, (h), 0xff, W_NONE, 0, (u32)(str), \
      (font) | (colour) << 8 | (align) << 16, 0, 0xff000000u | (colour) << 16 | (font), (bg) << 8 | 0xff }
#define W_IMAGE(id, x, y, w, h, icon) \
    { 0x0202295c, (id) | (x) << 16, (y) | (w) << 16, (h), 0xff, (icon), 2, W_NONE, 0x0000ff00, 0, 0xffff0000, 0x0000ffff }
#define W_END() { 0 }
/* icons of the firmware's own screens */
enum { ICON_SPEAKER = 0x80000010, ICON_BATTERY = 0x80000015, ICON_PAUSE = 0x80000019 };
#define ID_STOCK_BATTERY 2          /* stock_battery_update() looks for this widget id */
enum { COL_HALF = 0xf8, COL_CLEAR = 0xf9, COL_BLACK = 0xfa, COL_WHITE = 0xfb, COL_BLUE = 0xfc, COL_GREEN = 0xfd,
       COL_RED = 0xfe };
enum { ALIGN_CENTRE = 0, ALIGN_LEFT = 1, ALIGN_RIGHT = 4 };

#endif
