# One QEMU virt hart. No firmware, no kernel stack. Only M owns the
# timer, trap frames and UART. The two U programs never yield.
    .option norelax
    .equ MTIME,    0x0200bff8
    .equ MTIMECMP, 0x02004000
    .equ MTIE,     0x80
    .equ SLICE,    83               # 10 MHz ticks; use -icount shift=0

# A frame holds mepc at 0 and x1..31 at 8*register number. The rest
# describes this worker and links to the other frame.
    .equ CODE,     256
    .equ PAGE,     264
    .equ LOOP_PC,  272
    .equ EXIT_PC,  280
    .equ OTHER,    288
    .equ MARK,     296
    .equ EXPECT,   304
    .equ NAME,     312
    .equ TICKED,   320
    .equ DONE,     328
    .macro frame name, other, mark, answer, letter
    .balign 16
frame_\name:
    .quad worker_\name
    .zero 31*8
    .quad worker_\name, page_\name, worker_\name\()_loop, worker_\name\()_done
    .quad frame_\other, \mark, \answer, \letter, 0, 0
    .endm
    .data
    frame a, b, 100, 50005000, 'A'
    frame b, a, 200, 72006000, 'B'

# sp is special: mscratch holds the active frame while U runs.
    .macro registers op
    .irp n,1,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    \op x\n, (8*\n)(sp)
    .endr
    .endm

    .section .text.init,"ax",@progbits
    .globl _start
_start:
    csrw mie, zero
    csrw mstatus, zero
    csrw satp, zero
    csrw mscratch, zero
    la t0, trap
    csrw mtvec, t0
    la sp, frame_a
    j dispatch

    .balign 4
trap:
    csrrw sp, mscratch, sp
    beqz sp, failed                 # unexpected trap in M
    registers sd
    csrrw t0, mscratch, zero
    sd t0, 16(sp)
    csrr t0, mepc
    sd t0, 0(sp)

    csrr t0, mstatus
    li t1, 0x1800                   # MPP must be U
    and t0, t0, t1
    bnez t0, failed
    ld t0, PAGE(sp)
    ld t1, 16(sp)
    bne t0, t1, failed              # private stack frame
    # Every register except sp, t0 (counter) and a0 (sum) carries
    # a distinct marker set by U. Check on entry, not just at exit.
    ld t0, MARK(sp)
    .irp n,1,3,4,6,7,8,9,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    ld t1, (8*\n)(sp)
    addi t2, t0, \n
    bne t1, t2, failed
    .endr
    ld a0, NAME(sp)
    call putc
    csrr t0, mcause
    li t1, 8                       # U ecall
    beq t0, t1, complete
    li t1, (1 << 63) | 7           # machine timer interrupt
    bne t0, t1, failed

    # A counted tick must interrupt the calculation itself. Keep
    # mepc unchanged: the interrupted instruction hasn't run yet.
    ld t0, 0(sp)
    ld t1, LOOP_PC(sp)
    bltu t0, t1, failed
    ld t1, EXIT_PC(sp)
    bgeu t0, t1, failed
    li t0, 1
    sd t0, TICKED(sp)
    la a0, tick
    call puts
    ld a0, 0(sp)
    li a1, 0x10000000
    li a2, 16
    call digits
    j schedule

complete:
    ld t0, EXIT_PC(sp)
    ld t1, 0(sp)
    bne t0, t1, failed
    # Even the first finisher must have seen both workers interrupted.
    ld t0, TICKED(sp)
    beqz t0, failed
    ld t0, OTHER(sp)
    ld t0, TICKED(t0)
    beqz t0, failed
    ld t0, EXPECT(sp)
    ld t1, 80(sp)                   # a0
    bne t0, t1, failed
    ld t1, PAGE(sp)
    ld t2, 8(t1)
    bnez t2, failed
    ld t1, 0(t1)
    bne t0, t1, failed
    ld t1, 40(sp)                   # t0 must have counted down to zero
    bnez t1, failed
    li t0, 1
    sd t0, DONE(sp)
    la a0, finish
    call puts
    ld a0, 80(sp)
    li a1, 10000000
    li a2, 10
    call digits

schedule:
    ld t0, OTHER(sp)
    ld t1, DONE(t0)
    bnez t1, solo
    mv sp, t0
    j dispatch
solo:
    ld t1, DONE(sp)
    bnez t1, passed

dispatch:
    # Each entry covers one 4 KiB page (NAPOT: nine low ones).
    csrw pmpcfg0, zero
    ld t0, CODE(sp)
    srli t0, t0, 2
    ori t0, t0, 0x1ff
    csrw pmpaddr0, t0
    ld t0, PAGE(sp)
    srli t0, t0, 2
    ori t0, t0, 0x1ff
    csrw pmpaddr1, t0
    li t0, 0x1b1d                  # first RX, second RW
    csrw pmpcfg0, t0
    csrr t1, pmpcfg0
    bne t1, t0, failed
    sfence.vma zero, zero
    ld t0, 0(sp)
    csrw mepc, t0
    csrw mstatus, zero             # MPP=U; MTI enabled below M
    li t0, MTIME
    ld t1, 0(t0)
    addi t1, t1, SLICE
    li t0, MTIMECMP
    sd t1, 0(t0)
    li t0, MTIE
    csrw mie, t0
    csrw mscratch, sp
    registers ld
    ld sp, 16(sp)
    mret

passed:
    la a0, success
    call puts
    li t1, 0x5555
    j stop
failed:
    la a0, failure
    call puts
    li t1, 0x13333
stop:
    li t0, 0x10000000
1:  lbu t2, 5(t0)
    andi t2, t2, 0x40
    beqz t2, 1b
    li t0, 0x100000
    sw t1, 0(t0)
2:  j 2b

putc:
    li t0, 0x10000000
1:  lbu t1, 5(t0)
    andi t1, t1, 0x20
    beqz t1, 1b
    sb a0, 0(t0)
    ret
puts:
    mv a3, ra
    mv a4, a0
1:  lbu a0, 0(a4)
    beqz a0, 2f
    call putc
    addi a4, a4, 1
    j 1b
2:  jr a3
# a0: number, a1: highest place, a2: radix. End with newline.
digits:
    mv a3, ra
    mv a4, a0
    la a5, alphabet
1:  divu a0, a4, a1
    remu a4, a4, a1
    add a0, a5, a0
    lbu a0, 0(a0)
    call putc
    divu a1, a1, a2
    bnez a1, 1b
    li a0, 10
    mv ra, a3
    j putc

alphabet: .ascii "0123456789abcdef"
tick:     .asciz " U timer pc=0x"
finish:   .asciz " U done sum="
success:  .asciz "PASS preempt\n"
failure:  .asciz "FAIL preempt\n"

    .section .text.user,"ax",@progbits
    .macro worker name, mark, count
    .balign 4096
    .globl worker_\name, worker_\name\()_loop, worker_\name\()_done
worker_\name:
    la sp, page_\name
    li a0, 0
    .irp n,1,3,4,6,7,8,9,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31
    li x\n, (\mark + \n)
    .endr
    li t0, \count
    sd t0, 8(sp)
    # a0 stays live across iterations. Count down on our own stack.
worker_\name\()_loop:
1:  ld t0, 8(sp)
    add a0, a0, t0
    sd a0, 0(sp)
    addi t0, t0, -1
    sd t0, 8(sp)
    bnez t0, 1b
worker_\name\()_done:
    ecall
    .endm
    worker a, 100, 10000
    worker b, 200, 12000
    .balign 4096

    .bss
    .balign 4096
page_a: .zero 4096
page_b: .zero 4096
