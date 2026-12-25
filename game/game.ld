/* Link script for the game, inside firmware "20260914 V4.2".
 *
 * The game replaces dead code of the stock games. Two places, chosen by flash sector (4 KiB; flash
 * offset = address - 0x02000000 + 0x2200), so that making the game permanent rewrites no sector that
 * the camera needs in order to start or to enter USB mode:
 *
 *   NEAR  0x02018e00 .. 0x02019dff   flash sector 0x1b000: old game code and nothing else
 *   MAIN  0x0201ca40 .. 0x0201edff   flash 0x1ec40 .. 0x20fff: the free end of the audiobook player's
 *                                    sector (the player ends at 0x0201ca24 and has no room to grow
 *                                    unless this moves), then two sectors of old game code
 *
 * Left alone on purpose: sector 0x1a000 (holds the end of the SD updater, which runs at every start),
 * 0x1c000 and 0x1d000 (a routine the USB task calls), 0x21000 (timers and message queue).
 * The only variable outside the heap is one pointer, at the end of the old games' variables.
 */
MEMORY
{
  NEAR (rwx) : ORIGIN = 0x02018e00, LENGTH = 0x1000
  MAIN (rwx) : ORIGIN = 0x0201ca40, LENGTH = 0x23c0
  VARS (rw)  : ORIGIN = 0x02085800, LENGTH = 0x34
}

SECTIONS
{
  .text : { KEEP(*(.head)) *(.near) . = ALIGN(4); } > NEAR
  .far : { *(.text*) *(.rodata*) *(.data*) . = ALIGN(4); } > MAIN
  .bss (NOLOAD) : { *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); } > VARS
  /DISCARD/ : { *(.comment) *(.eh_frame*) *(.note*) }
}

INCLUDE fw-symbols.ld
