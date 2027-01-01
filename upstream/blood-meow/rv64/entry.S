    .section .text.init,"ax",@progbits
    .globl _start
    .type _start,@function
_start:
    # QEMU virt, -bios none -smp 1. The reset stub enters in machine mode.
    .option push
    .option norelax
    la gp, __global_pointer$
    .option pop
    la sp, __stack_top
    # Only sleep_until (sys10, sys4) opens a window for interrupt delivery.
    .option push
    .option arch,+zicsr
    csrci mstatus, 8
    csrw mie, zero
    la t0, kitchen_trap
    csrw mtvec, t0
    .option pop
    la t0, __bss_start
    la t1, __bss_end
1:
    bgeu t0, t1, 2f
    sd zero, 0(t0)
    addi t0, t0, 8
    j 1b
2:
    mv a0, a1                 # virt device tree for the cartridge loader
    call julia
    call finish
3:
    j 3b
    .size _start, .-_start

# A minimal setjmp for the fault boundary (clang's builtins don't support this
# target). kitchen_catch saves the callee-saved state and returns 0. A later
# kitchen_throw(v), v != 0, returns v from that same kitchen_catch call. Only
# valid while the function that called kitchen_catch is still running.
    .text
    .globl kitchen_catch
    .type kitchen_catch,@function
kitchen_catch:
    la t0, catch_point
    sd ra, 0(t0)
    sd sp, 8(t0)
    sd s0, 16(t0)
    sd s1, 24(t0)
    sd s2, 32(t0)
    sd s3, 40(t0)
    sd s4, 48(t0)
    sd s5, 56(t0)
    sd s6, 64(t0)
    sd s7, 72(t0)
    sd s8, 80(t0)
    sd s9, 88(t0)
    sd s10, 96(t0)
    sd s11, 104(t0)
    li a0, 0
    ret
    .size kitchen_catch, .-kitchen_catch

    .globl kitchen_throw
    .type kitchen_throw,@function
kitchen_throw:
    la t0, catch_point
    ld ra, 0(t0)
    ld sp, 8(t0)
    ld s0, 16(t0)
    ld s1, 24(t0)
    ld s2, 32(t0)
    ld s3, 40(t0)
    ld s4, 48(t0)
    ld s5, 56(t0)
    ld s6, 64(t0)
    ld s7, 72(t0)
    ld s8, 80(t0)
    ld s9, 88(t0)
    ld s10, 96(t0)
    ld s11, 104(t0)
    ret
    .size kitchen_throw, .-kitchen_throw

    .bss
    .balign 8
catch_point:
    .zero 112
