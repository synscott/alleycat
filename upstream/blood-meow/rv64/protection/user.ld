SECTIONS {
    /* Only the experimental interpreter supplies this section. */
    .usertext ALIGN(4096) : {
        __user_start = .;
        *(.usertext)
        . = ALIGN(4096);
    } >ram
    ASSERT(SIZEOF(.usertext) <= 4096, "U interpreter exceeds its RX page")
} INSERT BEFORE .rodata;
