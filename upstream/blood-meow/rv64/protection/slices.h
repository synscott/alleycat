// Included by the experimental loader only. Each of two archive images
// gets a single life. The saved machine context stays outside U memory.
extern void require_root(void);
extern void user_main(const struct instruction *, word);
extern word user_turn(word *frame, const void *code, void *stack, word ticks);

enum { PAGE_BYTES=4096, PAGE_CODE=PAGE_BYTES/sizeof(struct instruction) };
static struct worker {
    _Alignas(PAGE_BYTES) struct instruction code[PAGE_CODE];
    _Alignas(PAGE_BYTES) byte stack[PAGE_BYTES];
    word frame[32]; // mepc, x1..31
    word done;
} workers[2];

static void slice(word index) {
    if (!index || index>2 || index>=loaded) trip("expected U image 1 or 2");
    struct worker *w=&workers[index-1];
    const struct image *im=&images[index];
    if (w->done) trip("U worker already finished");
    if (!w->frame[0]) {
        if (im->count>PAGE_CODE) trip("U image too large");
        for (word i=0;i<im->count;++i) {
            struct instruction ins=im->code[i];
            if (ins.opcode==7 || ins.opcode==8) ins.arg-=index*STRIDE;
            w->code[i]=ins;
        }
        w->frame[0]=(word)user_main;
        w->frame[2]=(word)(w->stack+PAGE_BYTES);
        w->frame[10]=(word)w->code;
        w->frame[11]=im->count;
    }
    word reason=user_turn(w->frame,w->code,w->stack,50);
    if (reason==3) { push(0); push(3); return; }
    w->done=1;
    if (reason) { push(0); push(END); return; }
    push(integer(w->frame[10]));
    push(w->frame[11] ? END : 0);
}
