"""Addresses identified in firmware "20260914 V4.2" (RAM addresses).

The names are ours, chosen from what the code does; the firmware has no symbols.
file offset in flash.bin = address - 0x02000000 + 0x2200
"""
SYMBOLS = {
    # boot
    0x020000BC: "boot_init",              # hardware init; shows the power-on image at 0x020002dc
    0x020004E0: "boot_main",              # boot_init -> 0x02005ac8 -> sd_update
    0x02005AC8: "boot_after_logo",        # not analysed
    # settings / UI
    0x02005878: "get_setting",            # r3 = setting index -> numeric value
    0x02005B04: "show_image",             # draw JPEG resource; returns -1 if decode fails
    0x02005CE4: "ui_sound_play",          # play WAV resource
    0x02005E88: "power_screen",           # (play_sound, wait, mode): 1 = image 70 + sound 50, 2 = image 78, else image 69; sound 49
    0x0200D248: "key_sound_a",
    0x0200D318: "key_sound_b",
    # "Photo Encode" task (camera mode); message table at 0x0207d558
    0x02008048: "photo_task_open",
    0x02009630: "photo_msg_10_open",      # sets volume at 0x02009788
    0x02008A58: "photo_msg_11",
    0x02008EBC: "photo_msg_12",
    0x02008F2C: "photo_msg_27",
    0x02009884: "photo_msg_28",
    0x02009324: "photo_msg_24",
    0x02009DFC: "photo_msg_1e",
    0x02009384: "photo_msg_1f",
    0x02009270: "photo_msg_26",
    0x0200917C: "photo_msg_2c",
    0x020090C4: "photo_msg_01",
    0x02008468: "photo_msg_02",
    0x02008430: "photo_msg_03",
    0x02008148: "photo_msg_06",
    0x020087E8: "photo_msg_0b",
    # other tasks (task table entries: name, 0, three handlers)
    0x0200A778: "playback_task_open",
    0x0200C990: "poweroff_task_open",
    0x0200D9CC: "usb_task_open",
    0x0200E958: "video_task_open",
    0x02015B90: "mainmenu_task_open",
    0x02016434: "settings_task_open",
    0x020182FC: "upgrade_task_open",
    0x0201BE54: "game_task_open",
    0x0201C3D0: "gamemenu_task_open",
    # settings storage
    0x0200338C: "set_setting",            # (index, option id) -> array at 0x02080c20
    0x020030D4: "settings_save",          # called after set_setting; name is a guess
    # settings menu: option list handlers
    0x02012860: "menu_option_list_open",
    0x020127E0: "menu_option_list_select", # applies the volume if the item is setting 30
    # "Audio Player" task (MP3 player); message table at 0x0207ef24
    0x02013E44: "audio_task_open",
    0x020153AC: "audio_msg_10_open",      # loads volume level into 0x020886fc+0x70
    0x02015AC4: "audio_msg_11",
    0x02015108: "audio_msg_1e_key",       # arrow key; long press (event 1): volume up, max 7; short (event 2): previous track
    0x02014F88: "audio_msg_1f_key",       # arrow key; long press (event 1): volume down, min 0; short (event 2): next track
    0x02014CE4: "audio_msg_24",
    0x02014DFC: "audio_msg_27",
    0x02014D44: "audio_msg_26",
    0x02014BFC: "audio_msg_09",
    0x02014C70: "audio_msg_0b",
    0x0201571C: "audio_msg_01",
    0x020149BC: "audio_msg_1b",
    0x02014820: "audio_start_track",
    0x020152A0: "audio_scan_mp3_dir",     # uses "MP3/" and "*.*"
    0x0201405C: "audio_show_volume",      # name is a guess
    # SD-card updater
    0x02017DEC: "sd_update",              # looks for DestBin.bin, erases and rewrites the flash
    # caches
    0x020283D4: "icache_flush_all",
    0x02028418: "dcache_flush",           # (addr, len)
    0x02028494: "dcache_invalidate",      # (addr, len)
    # SPI bus
    0x0202B0F8: "spi_send_byte",
    0x0202B14C: "spi_recv_byte",
    0x0202B258: "spi_dma_rx",
    0x0202B310: "spi_cs",
    # SPI NOR flash
    0x02038180: "flash_jedec_id",
    0x020381E0: "flash_write_enable",
    0x02038298: "flash_page_read",
    0x02038310: "spi_read",               # (flash_addr, buf, len)
    0x02038404: "flash_program_a",        # DANGER: writes flash
    0x02038458: "flash_program_b",        # DANGER: writes flash
    0x020384F4: "flash_sector_erase",     # DANGER
    0x02038584: "flash_block_erase",      # DANGER (address approximate)
    0x020385C4: "flash_chip_erase",       # DANGER
    # USB vendor command 0xCD helpers (SDK table 0x118 / 0x110 jump here)
    0x020422FC: "usb_dbg_read",           # optional cb(buf, len, param), then send(buf, len)
    0x02042374: "usb_dbg_write",          # receive(buf, len), then cb(buf, len, param)
    # audio output
    0x0204429C: "audio_busy",             # returns 1 while audio is playing
    0x02044390: "dac_set_volume",         # r3 = 0..100; wrapper that ends in dac_volume_raw
    0x02033FF4: "dac_volume_raw",         # r3 = 0..100, clamped; writes v*32767/100 to the DAC
    0x0202CD60: "dac_write_volume_reg",   # 15-bit digital volume register
    # JPEG
    0x02047350: "jpeg_decode",
}

DATA = {
    0x00000100: "SDK jump table (SRAM): 0x110 -> usb_dbg_write, 0x118 -> usb_dbg_read",
    0x00008040: "USB tx buffer",
    0x00008250: "USB rx buffer",
    0x0206DF28: "numeric value per option number (u32 each)",
    0x0206E334: '"DestBin.bin"',
    0x0207D0B8: "settings menu: 16 items of (setting index, icon, title id, option count, options ptr)",
    0x0207D558: "Photo Encode task message table: pairs (msg id, handler)",
    0x0207EF24: "Audio Player task message table: pairs (msg id, handler)",
    0x020886FC: "state structure; +0x70 = current volume level 0..7",
    0x02080C20: "settings array: one option id (0x81000001 + n) per setting",
    0x02089E70: "USB mass-storage state",
    0x02089EAC: "vendor command state",
}
