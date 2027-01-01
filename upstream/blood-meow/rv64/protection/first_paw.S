# QEMU virt, one hart, no firmware. Two stackless U-mode programs, each
# with one page of code and one page of data. Only M-mode drives the UART.
    .section .text.init,"ax",@progbits
    .globl _start
_start:
    csrw mie, zero
    csrw mstatus, zero
    csrw satp, zero
    la t0, worker_page
    sd zero, 0(t0)
    la t0, sibling_page
    li t1, 7
    sd t1, 0(t0)

    la a0, worker
    la a1, worker_page
    la a2, worker_trap

# M-mode swaps both PMP windows before entering either program. A 4 KiB
# naturally aligned power-of-two region encodes nine low ones in pmpaddr.
enter:
    csrw mtvec, a2
    csrw mepc, a0
    csrw pmpcfg0, zero
    srli t0, a0, 2
    ori t0, t0, 0x1ff
    csrw pmpaddr0, t0
    srli t0, a1, 2
    ori t0, t0, 0x1ff
    csrw pmpaddr1, t0
    li t0, 0x1b1d                # entry 1 NAPOT RW, entry 0 NAPOT RX
    csrw pmpcfg0, t0
    csrr t1, pmpcfg0
    bne t0, t1, failed
    sfence.vma zero, zero
    csrw mstatus, zero           # MPP=U, interrupts off
    mret

# Check both the trap and the memory effects. A failure earlier in the
# worker (for example, writing its own page) must not count as success.
worker_trap:
    csrr t0, mstatus
    li t1, 0x1800                # MPP must name U
    and t0, t0, t1
    bnez t0, failed
    csrr t0, mcause
    li t1, 7                     # store access fault
    bne t0, t1, failed
    csrr t0, mepc
    la t1, denied_store
    bne t0, t1, failed
    csrr t0, mtval
    la t1, sibling_page
    bne t0, t1, failed
    ld t0, 0(t1)
    li t1, 7
    bne t0, t1, failed
    la t0, worker_page
    ld t0, 0(t0)
    li t1, 73
    bne t0, t1, failed
    la a0, fault
    call puts

    # Do not retry the store. Start the sibling with its own permissions.
    la a0, sibling
    la a1, sibling_page
    la a2, sibling_trap
    j enter

sibling_trap:
    csrr t0, mcause
    li t1, 8                     # ecall from U
    bne t0, t1, failed
    csrr t0, mepc
    la t1, complete
    bne t0, t1, failed
    la t0, sibling_page
    ld t0, 0(t0)
    li t1, 8
    bne t0, t1, failed
    la a0, progress
    call puts
    li t1, 0x5555                # virt test finisher: success
    j stop

failed:
    la a0, failure
    call puts
    li t1, 0x13333               # failure, exit 1
stop:
    li t0, 0x10000000
1:  lbu t2, 5(t0)
    andi t2, t2, 0x40
    beqz t2, 1b
    li t0, 0x100000
    sw t1, 0(t0)
2:  j 2b

puts:
    li t0, 0x10000000
1:  lbu t1, 0(a0)
    beqz t1, 3f
2:  lbu t2, 5(t0)
    andi t2, t2, 0x20
    beqz t2, 2b
    sb t1, 0(t0)
    addi a0, a0, 1
    j 1b
3:  ret

fault:    .asciz "worker U: wrote 73, store to sibling trapped (cause 7)\n"
progress: .asciz "sibling U: read 7, wrote 8, returned (cause 8)\n"
failure:  .asciz "unexpected trap or memory value\n"

    .section .text.user,"ax",@progbits
    .balign 4096
worker:
    li t0, 73
    sd t0, 0(a1)
    la t1, sibling_page
denied_store:
    sd t0, 0(t1)
    ecall                        # unexpected if reached

    .balign 4096
sibling:
    ld t0, 0(a1)
    addi t0, t0, 1
    sd t0, 0(a1)
complete:
    ecall
    .balign 4096

    .bss
    .balign 4096
worker_page:  .zero 4096
sibling_page: .zero 4096
