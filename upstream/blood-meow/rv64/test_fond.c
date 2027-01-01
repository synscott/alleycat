// Host-only lifetime test. White-box slot reuse is not a guest restart API.
#include <assert.h>
#include <setjmp.h>
#include <stdio.h>
#include <string.h>
#include "runtime.c"

static jmp_buf caught, full;
static int expecting_full;
_Noreturn void panic(void) { assert(expecting_full); longjmp(full,1); }
// A fault in the root panics, so "the root faults on X" is "X panics".
#define PANICS(x) do { \
    word sp_=task()->sp, op_=kitchen_op; \
    expecting_full=1; \
    if (!setjmp(full)) { x; assert(!"expected a fault"); } \
    expecting_full=0; \
    task()->sp=sp_; \
    kitchen_op=op_; \
} while (0)
_Noreturn void kitchen_throw(word resume) { assert(resume==41); longjmp(caught,1); }
word resolve(word label) { return label; }
void event(word kind, word pid) { assert(pid==5 && (kind==RESUME || kind==FAULT)); }
void clock_mode(void) { panic(); }
void kitchen_idle(word deadline) { (void)deadline; panic(); }
word kitchen_now(void) { panic(); }
word kitchen_wait(word deadline) { (void)deadline; panic(); }
word key(void) { panic(); }
void uart(word byte) { (void)byte; panic(); }

static const char first[]="line 12 (load): slot is empty";
static const char second[]="line 20 (fail): cold soup";

static void check(word id, word gen, word message, const char *expected) {
    const Fond *f=fond_lookup(1,gen);
    assert(f && f->id==id && f->slot==1 && f->generation==gen && f->pid==5);
    assert(f->line==(gen==1 ? 12 : 20) && f->op==(gen==1 ? 2 : 30));
    assert(f->fp==(gen==1) && f->sp==1 && f->stack[0]==100+gen);
    assert(!strcmp(f->diagnostic,expected) && !strcmp(string(message),expected));
    push(message);
    op(31,0,0); // sys0: get identity from the original parent result
    assert(pop()==gen);
    assert(pop()==1);
    assert(pop()==f->id);
    push(f->id);
    op(32,0,0); // sys1: read it by ID
    assert(!strcmp(string(pop()),expected));
}

static void fail_again(word generation) {
    assert(tasks[1].closed);
    tasks[1]=(Task){.generation=generation,.pid=5,.dest=20,.in_use=1};
    live++; // as admit() would: the child holds a reservation
    push(handle_for(1));
    assert(resume_at(40)==20);
    push(100+generation);
    text("cold soup");
    kitchen_line=20;
    kitchen_op=30;
    assert(fail_at(20)==40);
    assert(current==0 && tasks[1].closed && pop()==END);
}

int main(void) {
    push(7); // parent sentinel
    push(5); push(12); push(101);
    op(27,0,0); // fiber
    op(38,0,0); // bind PID
    assert(resume_at(40)==12 && current==1);
    call_at(18);
    kitchen_line=12;
    kitchen_op=2;
    if (!setjmp(caught)) {
        op(2,0,12); // checked fault: unset local
        assert(0);
    }
    assert(current==0 && tasks[1].closed && pop()==END);
    word original=pop();
    strcpy(tasks[1].diagnostic,"overwritten");
    tasks[1].stack[0]=999;
    check(1,1,original,first);
    assert(!fond_lookup(1,2) && !fond_lookup(2,1));

    fail_again(2);
    word next=pop();
    check(2,2,next,second);
    check(1,1,original,first);
    push(99); op(32,0,0); assert(pop()==0);
    assert(pop()==7 && !task()->sp);

    tasks[1]=(Task){.generation=3,.pid=5,.dest=20,.in_use=1};
    live++;
    push(handle_for(1));
    assert(resume_at(40)==20);
    for (word i=1;i<FRAMES;i++) call_at(18);
    if (!setjmp(caught)) {
        call_at(18);
        assert(0);
    }
    assert(current==0 && pop()==END);
    assert(strstr(string(pop()),"call stack full"));
    assert(fond_lookup(1,3)->fp==FRAMES-1);

    for (word id=4;id<=FONDS;id++) {
        fail_again(id+1); // skip a generation so ID != generation
        check(id,id+1,pop(),second); // identical text, different identities
    }
    expecting_full=1;
    if (!setjmp(full)) {
        fail_again(FONDS+2);
        assert(0);
    }
    assert(kept==FONDS && !fond_lookup(1,FONDS+2));
    expecting_full=0;
    assert(!strcmp(fond_lookup(1,1)->diagnostic,first));
    assert(!strcmp(fond_lookup(1,2)->diagnostic,second));

    // The refused crash above jumped out of the child; put the root back.
    unwinding=0;
    live--;
    tasks[1].closed=1;
    current=0;
    task()->sp=0;

    // Retire fault 1 and let another crash take its storage. The message the
    // parent kept, and a copy of it in a vector, must not tell the new story.
    op(18,0,0); // vector
    word vector=pop();
    push(vector); push(original); op(23,0,0); // append
    push(1); op(34,0,0); // sys3: retire fault 1
    fail_again(FONDS+3);
    word newest=pop();
    check(FONDS+1,FONDS+3,newest,second);
    push(1); op(32,0,0); assert(pop()==0);
    PANICS(string(original));
    PANICS((push(original), op(31,0,0)));
    push(vector); push(0); op(20,0,0); // get
    word copy=pop();
    assert(copy==original);
    PANICS(string(copy));
    // Retiring twice, or a number never given out, is a fault too.
    PANICS((push(1), op(34,0,0)));
    PANICS((push(0), op(34,0,0)));
    PANICS((push(FONDS+2), op(34,0,0)));
    // The other reports keep their numbers and their words.
    check(2,2,next,second);
    for (word id=4;id<=FONDS;id++) {
        push(id); op(32,0,0);
        check(id,id+1,pop(),second);
    }
    // Retired storage serves many more crashes, each with a new number.
    for (word id=FONDS+2;id<=5000;id++) {
        push(id-1); op(34,0,0);
        fail_again(id+2);
        check(id,id+2,pop(),second);
    }
    PANICS(string(newest));
    puts("PASS retained Fond: slot reuse, checked fault, fail, identity and capacity");
}
