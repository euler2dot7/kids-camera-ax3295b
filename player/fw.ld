/* Link script for code that lives inside firmware "20260914 V4.2".
 *
 * Our code replaces the games. Free ranges in the program image (see
 * docs/internals-ui-tasks.md):
 *   0x0201831c .. 0x0201ad9b   10,880 bytes  (stage 0 key test lives here)
 *   0x0201ae20 .. 0x0201fb8f   19,824 bytes  (the player)
 * Variables go into the games' variables, 0x020851f8 .. 0x02085833. That area
 * is not initialised from flash, so the player clears it itself.
 */
MEMORY
{
  CODE (rwx) : ORIGIN = 0x0201ae20, LENGTH = 19824
  VARS (rw)  : ORIGIN = 0x020851f8, LENGTH = 1596
}

SECTIONS
{
  .text : { KEEP(*(.head)) *(.text*) *(.rodata*) *(.data*) . = ALIGN(4); } > CODE
  .bss (NOLOAD) : { __bss_start = .; *(.bss*) *(.sbss*) *(COMMON) . = ALIGN(4); __bss_end = .; } > VARS
  /DISCARD/ : { *(.comment) *(.eh_frame*) *(.note*) }
}

INCLUDE fw-symbols.ld
