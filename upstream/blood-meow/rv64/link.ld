OUTPUT_ARCH(riscv)
ENTRY(_start)
MEMORY {
    ram (rwx) : ORIGIN = 0x80000000, LENGTH = 128M
}
SECTIONS {
    . = ORIGIN(ram);
    .text : { KEEP(*(.text.init)) *(.text .text.*) } >ram
    .rodata : { *(.rodata .rodata.* .srodata .srodata.*) } >ram
    .data : {
        *(.data .data.* .got .got.*)
        . = ALIGN(8);
        __global_pointer$ = . + 0x800;
        *(.sdata .sdata.*)
    } >ram
    .bss (NOLOAD) : {
        . = ALIGN(8);
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(8);
        __bss_end = .;
    } >ram
    __stack_top = ORIGIN(ram) + LENGTH(ram);
    ASSERT(__bss_end <= 0x84000000, "image overlaps cartridge area")
    ASSERT(__bss_end <= __stack_top - 1M, "image leaves less than 1 MiB for stack")
    /DISCARD/ : { *(.eh_frame .eh_frame.* .comment) }
}
