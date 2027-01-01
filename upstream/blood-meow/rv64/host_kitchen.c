// The kitchen on the host, for tests that boot thousands of recipes: the real
// runtime.c and loader.c with a scripted serial port. It has no board,
// interrupts or native image. Its clock moves only when the recipe waits.
// usage: host_kitchen RECIPE.meow [KEYS]
// KEYS is what gets typed, all of it ready at once. A zero byte is a pause: one
// wait finds no key and lasts to its deadline.
#include <setjmp.h>
#include <stdio.h>
#include <stdlib.h>
#include "runtime.c"
enum { MAX_KEYS=65536 };

static jmp_buf caught;
// loader.c declares kitchen_catch(void) and calls kitchen_catch(); setjmp has
// to run in the caller's frame, so the call becomes one and the rest stays.
#define kitchen_catch(x) CATCH_##x
#define CATCH_void board_catch(void)
#define CATCH_ ((word)setjmp(caught))
#include "archive.c"
#include "loader.c"

static byte source[MAX_SOURCE+1];
static size_t length;
void initrd(const void *dtb, const byte **begin, const byte **end) {
    (void)dtb;
    *begin=source;
    *end=source+length;
}
_Noreturn void panic(void) {
    printf("!\n@line:%lu\n",kitchen_line);
    exit(1);
}
_Noreturn void kitchen_throw(word resume) { longjmp(caught,(int)resume); }
void event(word kind, word pid) { (void)kind; (void)pid; }
void clock_mode(void) {}
static byte keys[MAX_KEYS];
static size_t typed, taken;
static word now;
word kitchen_waited; // set after a wait that no key cut short, as on the board
word kitchen_now(void) { return now; }
void kitchen_idle(word deadline) {
    if (deadline<=now) return;
    now=deadline;
    kitchen_waited=1;
}
word key(void) { return taken<typed && keys[taken] ? keys[taken++] : ~0UL; }
word kitchen_wait(word deadline) {
    word k=key();
    if (k!=~0UL) return k;
    kitchen_idle(deadline);
    if (taken<typed) ++taken; // that pause is over
    return k;
}
void uart(word c) { putchar((int)c); }

int main(int argc, char **argv) {
    FILE *f=argc==2 || argc==3 ? fopen(argv[1],"rb") : 0;
    if (!f) return 2;
    length=fread(source,1,sizeof source,f);
    fclose(f);
    if (argc==3) {
        if (!(f=fopen(argv[2],"rb"))) return 2;
        typed=fread(keys,1,sizeof keys,f);
        if (getc(f)!=EOF) return 2; // more than it holds: say so, don't lose the end
        fclose(f);
    }
    julia(0);
    return 0;
}
