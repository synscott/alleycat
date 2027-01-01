// Host-only clock test: guest ticks wrap, the board's mtime does not.
#include <assert.h>
#include <setjmp.h>
#include "runtime.c"

static jmp_buf tripped;
static word mtime, woke;
_Noreturn void panic(void) { longjmp(tripped,1); }
_Noreturn void kitchen_throw(word resume) { (void)resume; panic(); }
word resolve(word label) { return label; }
void event(word kind, word pid) { (void)kind; (void)pid; }
void clock_mode(void) {}
void kitchen_idle(word deadline) { assert(deadline>mtime); woke=deadline; }
word kitchen_now(void) { return mtime; }
word kitchen_wait(word deadline) { (void)deadline; panic(); }
word key(void) { panic(); }
void uart(word byte) { (void)byte; panic(); }

#define WRAP (1UL<<30)
#define HALF (1UL<<29)

static word now(void) { op(40,0,0); return pop(); }
static word later(word x, word y) { push(x); push(y); op(42,0,0); return pop(); }
static word idle(word deadline) { woke=0; push(deadline); op(41,0,0); return woke; }

int main(void) {
    op(39,0,0); // sys8

    // Far past the old 2^31 limit, a reading is still a small integer.
    mtime=5*WRAP+7;
    assert(now()==7);
    mtime=(1UL<<31)+123;
    assert(now()==123);

    // Comparison across the wrap: 10 ticks before it is earlier than 5 after.
    assert(later(WRAP-10,5) && !later(5,WRAP-10));
    assert(!later(42,42));
    // Exactly half the circle apart, neither is after the other.
    assert(later(0,HALF-1) && later(HALF+1,0));
    assert(!later(0,HALF) && !later(HALF,0));

    // Sleep from just below the old 2^31 limit to just above it.
    mtime=(1UL<<31)-100;
    assert(now()==WRAP-100);
    assert(idle(WRAP+150)==(1UL<<31)+150);
    mtime=(1UL<<31)+150;
    assert(now()==150 && later(WRAP-100,now()));

    // A deadline past the wrap is reached in 64-bit mtime, the same delay on.
    mtime=3*WRAP-100;
    word start=now();
    assert(start==WRAP-100);
    assert(idle(start+250)==3*WRAP+150);

    // Now and the recent past return at once, as before.
    assert(!idle(start) && !idle(start-1) && !idle(WRAP-101));

    // The furthest deadline, and the first beyond it, which reads as past.
    assert(idle(start+HALF-1)==mtime+HALF-1);
    assert(!idle(start+HALF));

    // A sum that left the 32-bit profile is still refused.
    if (!setjmp(tripped)) { idle(1UL<<31); assert(0); }
    return 0;
}
