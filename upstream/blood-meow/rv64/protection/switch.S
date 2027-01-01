# QEMU virt, one hart. The kitchen calls with machine interrupts off,
# no pending sleep and no active PMP windows. All three pages are aligned.
# user_turn(a0=frame, a1=decoded page, a2=stack page, a3=quantum in ticks)
    .text
    .option norelax
    .equ MTIME,    0x0200bff8
    .equ MTIMECMP, 0x02004000

# The M stack holds the caller's ABI state, four CSRs, the U frame address
# and a temporary for U's t0. M never uses a stack pointer supplied by U.
    .macro caller op
    \op ra, 0(sp)
    \op gp, 8(sp)
    \op tp, 16(sp)
    .irp n,0,1,2,3,4,5,6,7,8,9,10,11
    \op s\n, (24+8*\n)(sp)
    .endr
    .endm
    .equ VECTOR, 120
    .equ SCRATCH,128
    .equ STATUS, 136
    .equ ENABLE, 144
    .equ FRAME,  152
    .equ TEMP,   160
    .equ SIZE,   176

# U frame: mepc at word 0, then x1..31. t0 (x5) addresses the frame;
# sp (x2) crosses the privilege boundary via mscratch.
    .macro user op
    .irp n,1,3,4,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    \op x\n, (8*\n)(t0)
    .endr
    .endm

    .macro window csr, page
    srli t0, \page, 2
    ori t0, t0, 0x1ff             # 4 KiB NAPOT
    csrw \csr, t0
    .endm

    .globl user_turn
    .type user_turn,@function
user_turn:
    addi sp, sp, -SIZE
    caller sd
    sd a0, FRAME(sp)
    csrr t0, mtvec
    sd t0, VECTOR(sp)
    csrr t0, mscratch
    sd t0, SCRATCH(sp)
    csrr t0, mstatus
    sd t0, STATUS(sp)
    csrrw t0, mie, zero
    sd t0, ENABLE(sp)

    la t1, __user_start
    window pmpaddr0, t1
    window pmpaddr1, a1
    window pmpaddr2, a2
    li t0, 0x1b191d               # shared RX, instructions R, private RW
    csrw pmpcfg0, t0
    csrr t1, pmpcfg0
    bne t1, t0, .Lfault
    sfence.vma zero, zero

    ld t0, 0(a0)
    csrw mepc, t0
    csrw mstatus, zero            # MPP=U; MTIE alone can interrupt U
    li t0, MTIME
    ld t1, 0(t0)
    add t1, t1, a3
    li t0, MTIMECMP
    sd t1, 0(t0)
    li t0, 0x80
    csrw mie, t0
    csrw mscratch, sp
    la t0, .Ltrap
    csrw mtvec, t0
    mv t0, a0
    user ld
    ld sp, 16(t0)
    ld t0, 40(t0)
    mret

    .balign 4
.Ltrap:
    csrrw sp, mscratch, sp
    sd t0, TEMP(sp)
    ld t0, FRAME(sp)
    user sd
    csrr t1, mscratch
    sd t1, 16(t0)
    ld t1, TEMP(sp)
    sd t1, 40(t0)
    csrr t1, mepc                 # preserve the exact interrupted PC
    sd t1, 0(t0)

    csrr t0, mstatus
    li t1, 0x1800                 # only accept traps from U
    and t0, t0, t1
    bnez t0, .Lfault
    csrr t0, mcause
    li t1, (1 << 63) | 7
    li a0, 3
    beq t0, t1, .Lreturn
    li t1, 8                      # U ecall; result in saved a0/a1
    li a0, 0
    beq t0, t1, .Lreturn
.Lfault:
    li a0, -1
.Lreturn:
    csrw mie, zero
    li t0, MTIMECMP
    li t1, -1
    sd t1, 0(t0)
    csrw pmpcfg0, zero
    sfence.vma zero, zero
    ld t0, VECTOR(sp)
    csrw mtvec, t0
    ld t0, SCRATCH(sp)
    csrw mscratch, t0
    ld t0, STATUS(sp)
    csrw mstatus, t0
    ld t0, ENABLE(sp)
    csrw mie, t0
    caller ld
    addi sp, sp, SIZE
    ret
    .size user_turn, .-user_turn
