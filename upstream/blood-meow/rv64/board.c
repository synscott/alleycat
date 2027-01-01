// QEMU virt RV64, one hart, machine mode. No libc or host calls.
typedef unsigned long word;
#define UART ((volatile unsigned char *)0x10000000UL)
#define FINISHER (*(volatile unsigned int *)0x100000UL)

// Hart 0 CLINT, 10 MHz. RV64 accesses each register with a single ld/sd.
#define MTIME (*(volatile word *)0x0200bff8UL)
#define MTIMECMP (*(volatile word *)0x02004000UL)
#define MTIE (1UL << 7)

// Hart 0 machine-mode PLIC context on virt. The UART raises source 10.
#define PLIC_PRIORITY(n) (*(volatile unsigned int *)(0x0c000000UL + 4*(n)))
#define PLIC_ENABLE (*(volatile unsigned int *)0x0c002000UL)
#define PLIC_THRESHOLD (*(volatile unsigned int *)0x0c200000UL)
#define PLIC_CLAIM (*(volatile unsigned int *)0x0c200004UL)
#define UART_IRQ 10
#define MEIE (1UL << 11)

word kitchen_now(void) { return MTIME; }

static unsigned char last = '\n';

void uart(word byte) {
    while (!(UART[5] & 0x20)) {} // 16550 transmit holding register empty
    last = (unsigned char)byte;
    UART[0] = last;
}

// sys14: the next received byte, or -1 if none is waiting. Never blocks.
word key(void) {
    return UART[5] & 0x01 ? UART[0] : ~0UL; // 16550 data ready
}

static _Noreturn void stop(unsigned int result) {
    while (!(UART[5] & 0x40)) {} // transmitter empty
    FINISHER = result;
    for (;;) {}
}

static void decimal(word n);
extern void fond_tasks(void);
extern word kitchen_line;

// Trap CSRs describe the crash only when the panic came from kitchen_trap.
// After an acknowledged alarm they still hold that alarm, so say "runtime".
static word trapped, trap_cause, trap_epc, trap_tval, panicking;

static void out(const char *s) { while (*s) uart((unsigned char)*s++); }

// The fond follows the `!`: what the cat held when it went wrong.
_Noreturn void panic(void) {
    if (panicking++) stop(0x13333); // a fault while writing the fond
    uart('!'); uart('\n');
    if (trapped) {
        out("@fond:trap:"); decimal(trap_cause);
        uart(':'); decimal(trap_epc);
        uart(':'); decimal(trap_tval);
    } else out("@fond:runtime");
    uart('\n');
    if (kitchen_line) { // unknown before the first instruction: leave it out
        out("@line:"); decimal(kitchen_line); uart('\n');
    }
    fond_tasks();
    stop(0x13333); // SiFive test device FAIL, exit code 1
}

struct sample { word kind, pid, ticks; };
static struct sample events[256];
static word count, timed, dropped;

// Select the clock before the first event; never mix units in a stream.
void clock_mode(void) {
    if (count && !timed) panic();
    timed = 1;
}

void event(word kind, word pid) {
    // Single writer: machine timer delivery is enabled only in the idle
    // window, never during a task event. Revisit before adding async IRQs.
    if (count == sizeof events / sizeof events[0]) {
        if (dropped != ~0UL) ++dropped;
        return;
    }
    word ticks;
    if (timed) ticks = kitchen_now();
    else __asm__ volatile (".option push\n.option arch,+zicsr\nrdcycle %0\n.option pop"
                      : "=r"(ticks) :: "memory");
    events[count].kind = kind;
    events[count].pid = pid;
    events[count].ticks = ticks;
    ++count;
}

// Clang's machine interrupt ABI saves clobbered registers and emits mret.
// The handler acknowledges a one-shot only; it never switches tasks.
__attribute__((interrupt("machine"), aligned(4)))
void kitchen_trap(void) {
    word cause;
    __asm__ volatile (".option push\n.option arch,+zicsr\ncsrr %0, mcause\n.option pop"
                      : "=r"(cause));
    if (cause != ((1UL << 63) | 7) && cause != ((1UL << 63) | 11)) {
        __asm__ volatile (".option push\n.option arch,+zicsr\n"
                          "csrr %0, mepc\ncsrr %1, mtval\n.option pop"
                          : "=r"(trap_epc), "=r"(trap_tval));
        trap_cause = cause;
        trapped = 1;
        panic();
    }
    if (cause == ((1UL << 63) | 11)) {
        // A byte is waiting. Leave it in the UART for key() and stop listening.
        // The hart is awake either way, so close the idle interval like an alarm.
        unsigned int source = PLIC_CLAIM;
        PLIC_CLAIM = source;
        __asm__ volatile (".option push\n.option arch,+zicsr\ncsrw mie, zero\n.option pop"
                          ::: "memory");
        event(8, 0);
        return;
    }
    if (kitchen_now() < MTIMECMP) return; // stale pending bit after rearm
    __asm__ volatile (".option push\n.option arch,+zicsr\ncsrw mie, zero\n.option pop"
                      ::: "memory");
    MTIMECMP = ~0UL;
    event(8, 0);
}

static void sleep_until(word deadline, word enabled);

// Set when no enabled wake-up was pending just before WFI. One can still arrive
// between that look and WFI itself. The loader reads and clears it to refill the shared instruction budget.
word kitchen_waited;

void kitchen_idle(word deadline) {
    if (deadline <= kitchen_now()) return;
    sleep_until(deadline, MTIE);
}

// Sleep as kitchen_idle does, but a received byte also wakes the hart. A byte
// always wins: key() is checked before the deadline on every pass, so a byte
// that arrives with the alarm is returned, never dropped or left behind.
static void sleep_until(word deadline, word enabled) {
    MTIMECMP = deadline;
    event(9, 0);
#if MEOW_TEST_KEYWAIT
    // The UART receive interrupt is armed and this idle interval has begun.
    if (enabled & MEIE) out("@keywait\n");
#endif
    word due;
    __asm__ volatile (".option push\n.option arch,+zicsr\nfence iorw, iorw\ncsrr %0, mip\n.option pop"
                      : "=r"(due) :: "memory");
    if (!(due & enabled)) kitchen_waited = 1;
    // MIE stays clear across WFI: a pending interrupt wakes us but cannot be
    // serviced before we sleep. Open MIE immediately afterwards, then close
    // it before testing the handler's acknowledgement. Retry spurious wakes.
    word armed;
    __asm__ volatile (
        ".option push\n.option arch,+zicsr\n"
        "fence iorw, iorw\n"
        "csrw mie, %1\n"
        "1: wfi\n"
        "csrsi mstatus, 8\n"
        "csrci mstatus, 8\n"
        "csrr %0, mie\n"
        "bnez %0, 1b\n"
        ".option pop" : "=r"(armed) : "r"(enabled) : "memory");
}

word kitchen_wait(word deadline) {
    for (;;) {
        word k = key();
        if (k != ~0UL) return k;
        if (deadline <= kitchen_now()) return key(); // a byte seen late still wins
        PLIC_PRIORITY(UART_IRQ) = 1;
        PLIC_ENABLE = 1U << UART_IRQ;
        PLIC_THRESHOLD = 0;
        UART[1] = 0x01; // interrupt when a byte is received
        sleep_until(deadline, MTIE | MEIE);
        UART[1] = 0;
        MTIMECMP = ~0UL; // a key woke us first; the alarm is no longer wanted
    }
}

static void decimal(word n) {
    char digits[20];
    unsigned int used = 0;
    do {
        digits[used++] = '0' + n % 10;
        n /= 10;
    } while (n);
    while (used) uart(digits[--used]);
}

_Noreturn void finish(void) {
    if ((count || timed) && last != '\n') uart('\n');
    if (timed) {
        const char *header = "@clock:mtime:10000000\n";
        while (*header) uart(*header++);
    }
    if (count) {
        const char *source = "@enqueue:recipe\n";
        while (*source) uart(*source++);
    }
    for (word i = 0; i < count; ++i) {
        uart('@'); decimal(events[i].kind);
        uart(':'); decimal(events[i].pid);
        uart(':'); decimal(events[i].ticks);
        uart('\n');
    }
    if (dropped) {
        const char *marker = "@dropped:";
        while (*marker) uart(*marker++);
        decimal(dropped);
        uart('\n');
    }
    stop(0x5555); // PASS
}
