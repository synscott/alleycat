// Freestanding RV64 helpers for the Julia MEOW subset. The compiled program
// chooses every task and queue operation. No allocator, scheduler or libc.
// Start with zeroed .bss. Integers and map keys in Julia fit in 32 bits;
// the high byte distinguishes handles and low-address string literals.
#include "images.h"
_Static_assert(sizeof(word) == 8, "RV64 required");
extern void event(word kind, word pid);
extern void clock_mode(void), kitchen_idle(word deadline);
extern word kitchen_now(void);
extern void uart(word byte);
extern word key(void), kitchen_wait(word deadline);
extern _Noreturn void panic(void);
extern _Noreturn void kitchen_throw(word resume);
extern word resolve(word label);

enum { STACK=32, SLOTS=8, FRAMES=8, TASKS=8, OBJECTS=16, WIDTH=16 };
enum { ENQUEUE, RESUME, CANCEL, YIELD, FAULT, DONE };
enum { FONDS=16, WORKER_FUEL=4096 };
enum { KEY=45 }; // sys14
enum { BYTE=66, END_LIFE=67, SLICE=68 }; // sys35, sys36, sys37
enum { EMIT=69, LT=70 }; // sys38, sys39
enum { POST=47, TAKE=48, ENDPOINT=49, GRANT=50 }; // sys16 ... sys19
enum { GRANTS=4 }; // send rights per life, at indexes 1 to 4
enum { YIELD_VALUE=51, RESUME_VALUE=52 }; // sys20, sys21
enum { NEW_BYTES=71, BUFFERS=4, BUFFER_BYTES=1024 }; // sys40
enum { GIVE=72 }; // sys41
// How a child last gave up her turn, so the next resume can match it.
// CUT: her slice ran out before the instruction at dest, which runs next.
enum { FRESH, PLAIN, VALUED, CUT };
#define STRING (0x81UL << 56)
#define VECTOR (0x82UL << 56)
#define TABLE  (0x83UL << 56)
#define FIBER  (0x84UL << 56)
// A retained diagnostic, by fault number. Never an address: a record's storage
// is reused once the root retires it, and its number is not.
#define MESSAGE (0x85UL << 56)
#define BYTES  (0x86UL << 56)
#define KIND(x) ((x) & (0xffUL << 56))
#define END (~0UL)
typedef struct { word back, valid, slot[SLOTS]; } Frame;
typedef struct {
    word dest, sp, fp, parent, pid, active, closed, resumed_at, generation, isolated, in_use;
    const char *image; // immutable boot name, null for same-image tasks
    word fuel;
    word mail, has_mail; // one integer, posted by a holder of a send right to this life
    word grants[GRANTS]; // endpoints this life may post to; 0 is an empty right
    word waits, by_value, yielded_at; // FRESH/PLAIN/VALUED/CUT; this turn came from sys21; sys20's line
    word left; // instructions left in this turn when the root has set a slice
    word stack[STACK];
    Frame frames[FRAMES];
    char diagnostic[160];
} Task;
typedef struct { word len, kind, key[WIDTH], val[WIDTH]; } Object;
// Arena 0 is shared by the root and ordinary fibers. Each isolated worker
// owns its slot's arena; its only input is an integer and only status and
// retained diagnostic strings can cross back to the root.
typedef struct { word len; byte data[BUFFER_BYTES]; } Buffer;
typedef struct { word used, buffers; Object pool[OBJECTS]; Buffer bytes[BUFFERS]; } Arena;
static Task tasks[TASKS];
static Arena arenas[TASKS];
static Frame globals;
// children is the highest slot ever admitted; live counts admitted slots not
// yet released. Each live child holds one reserved crash record (see admit).
static word current, children, live;

static char *decimal(char *p, word x);

// The instruction being executed: dispatch stores both before each one.
word kitchen_line, kitchen_op;
static int unwinding;
static const char *const names[31]={
    "num","text","load","store","global","save","label","jump","unless","call",
    "ret","say","show","dup","drop","add","sub","eq","vector","map","get","put",
    "delete","append","shift","remove","size","fiber","resume","yield","fail",
};
static word leave(word reason);
static Task *task(void);

// Boot-local records, kept until the root retires them; id 0 marks a free one.
// The stack is a raw word snapshot, not a deep copy of collections.
typedef struct {
    word id, slot, generation, pid, line, op, sp, fp, stack[STACK];
    char diagnostic[sizeof tasks[0].diagnostic];
} Fond;
static Fond fonds[FONDS];
// kept counts records in use; issued is the last fault number given out.
static word kept, issued;

static const Fond *fond_lookup(word slot, word generation) {
    for (word i=0; i<FONDS; i++)
        if (fonds[i].id && fonds[i].slot==slot && fonds[i].generation==generation)
            return &fonds[i];
    return 0;
}
static Fond *fond_by_id(word id) {
    for (word i=0; id && i<FONDS; i++) if (fonds[i].id==id) return &fonds[i];
    return 0;
}

static const Fond *retain(void) {
    Task *t=task();
    // admit() reserved this record, so the table can't be full here.
    if (kept>=FONDS || fond_lookup(current,t->generation)) panic();
    Fond *f=fonds;
    while (f->id) f++;
    f->id=++issued;
    f->slot=current;
    f->generation=t->generation;
    f->pid=t->pid;
    f->line=kitchen_line;
    f->op=kitchen_op;
    f->sp=t->sp;
    f->fp=t->fp;
    for (word i=0; i<t->sp; i++) f->stack[i]=t->stack[i];
    for (word i=0; i<sizeof f->diagnostic; i++) {
        f->diagnostic[i]=t->diagnostic[i];
        if (!f->diagnostic[i]) break;
    }
    ++kept;
    return f;
}

static void describe_fault(const char *why) {
    char *p=task()->diagnostic, *last=p+sizeof task()->diagnostic-1;
    if (task()->image) {
        for (const char *s=task()->image; *s && p<last;) *p++=*s++;
        if (p<last) *p++=':';
    }
    const char *parts[]={"line ",0," (",0,"): ",why};
    char num[22], sys[24];
    *decimal(num,kitchen_line)=0;
    if (kitchen_op<=30) parts[3]=names[kitchen_op];
    else if (kitchen_op==EMIT) parts[3]="emit";
    else if (kitchen_op==LT) parts[3]="lt";
    else if (kitchen_op==NEW_BYTES) parts[3]="bytes";
    else if (kitchen_op==GIVE) parts[3]="give";
    else {
        char *q=sys;
        for (const char *s="sys"; *s;) *q++=*s++;
        *decimal(q,kitchen_op-31)=0;
        parts[3]=sys;
    }
    parts[1]=num;
    for (word i=0;i<6;i++)
        for (const char *s=parts[i]; *s && p<last;) *p++=*s++;
    *p=0;
}

// A checked instruction fault abandons the instruction; explicit fail returns
// normally to dispatch. Both use the same record and delivery path.
static word fault(const char *why) {
    if (!current || unwinding) panic();
    unwinding=1;
    describe_fault(why);
    word to=leave(FAULT);
    unwinding=0;
    return to;
}
_Noreturn void trip(const char *why) {
    word to=fault(why);
    kitchen_throw(to+1); // never 0, so the catch point can tell it from its first return
}

// Instructions per isolated worker turn, or 0 for no slice (sys37).
static word quantum;
// Set just before a cut-off leave, so the parent sees status 3.
static word preempted;

// Both dispatchers enter here exactly once per MEOW instruction, including
// labels and direct branches. Only the cartridge caps root and ordinary work;
// preserve its terminal report of the last instruction that ran.
// here is this instruction's own PC. A worker whose slice is spent gives up
// her turn before it runs, so her next turn starts with it. The check comes
// first, before fuel or any effect, so nothing of it has happened yet.
void begin_instruction(word line, word opcode, word *shared_fuel, word here) {
    Task *t=task();
    if (quantum && current && t->isolated && !unwinding) {
        if (!t->left) {
            t->dest=here;
            t->waits=CUT;
            preempted=1;
            kitchen_throw(leave(YIELD)+1);
        }
        --t->left;
    }
    if (!t->isolated && shared_fuel) {
        if (!*shared_fuel) panic();
        --*shared_fuel;
    }
    kitchen_line=line;
    kitchen_op=opcode;
    if (t->isolated) {
        if (!t->fuel) trip("worker out of fuel");
        --t->fuel;
    }
}

// For panic: one line per task slot in use, then its stack, bottom first.
// @task:slot:pid:sp:fp:active:closed and @stack:slot[:value...], decimal.
void fond_tasks(void) {
    char buf[22];
    const char *s;
    for (word i=0; i<=children; i++) {
        Task *t=&tasks[i];
        word field[]={i,t->pid,t->sp,t->fp,t->active,t->closed};
        for (word k=0;k<6;k++) {
            s=k ? ":" : (i==current ? "@task*:" : "@task:");
            while (*s) uart((unsigned char)*s++);
            *decimal(buf,field[k])=0;
            for (s=buf;*s;) uart((unsigned char)*s++);
        }
        uart('\n');
        for (s="@stack:";*s;) uart((unsigned char)*s++);
        *decimal(buf,i)=0;
        for (s=buf;*s;) uart((unsigned char)*s++);
        for (word k=0;k<t->sp && k<STACK;k++) {
            uart(':');
            *decimal(buf,t->stack[k])=0;
            for (s=buf;*s;) uart((unsigned char)*s++);
        }
        uart('\n');
    }
}

static Task *task(void) { return &tasks[current]; }
#if defined(USER_SLICES) || defined(MEOW_DISK)
void require_root(void) {
    if (current) trip("only the root may use this instruction");
}
#endif
word pc(void) { return task()->dest; }
void push(word x) {
    Task *t = task();
    if (t->sp >= STACK) trip("stack full");
    t->stack[t->sp++] = x;
}
word pop(void) {
    Task *t = task();
    if (!t->sp) trip("pop from empty list");
    return t->stack[--t->sp];
}
word integer(word x) {
    // A sign-extended i32 has only zeroes or only ones above bit 30.
    if (x+0x80000000UL>0xffffffffUL) trip("integer out of range");
    return x;
}
void text(const char *s) {
    if (KIND((word)s)) panic();
    push(STRING | (word)s);
}
static const char *string(word x) {
    if (KIND(x) == MESSAGE) {
        const Fond *f=fond_by_id(x ^ MESSAGE);
        if (!f) trip("retired diagnostic");
        return f->diagnostic;
    }
    if (KIND(x) != STRING) trip("expected text");
    return (const char *)(x ^ STRING);
}
static char *decimal(char *p, word x) {
    char digits[20];
    word i=0;
    do { digits[i++] = (char)('0' + x%10); x /= 10; } while (x);
    while (i) *p++ = digits[--i];
    return p;
}
static void show(word x) {
    char buf[22], *p=buf;
    const char *s;
    if (KIND(x) == STRING || KIND(x) == MESSAGE) s=string(x);
    else {
        if (x>>63) { *p++='-'; x=0-x; }
        *decimal(p,x)=0;
        s=buf;
    }
    while (*s) uart((unsigned char)*s++);
}

static word arena_slot(void) { return task()->isolated ? current : 0; }
static Object *object(word id) {
    word slot=arena_slot(), kind=KIND(id);
    Arena *a=&arenas[slot];
    word n=(id ^ kind) - slot*OBJECTS;
    if ((kind!=VECTOR && kind!=TABLE) || n>=a->used || a->pool[n].kind!=kind)
        trip("invalid object or index");
    return &a->pool[n];
}
// Byte buffers have their own small pool per arena, checked like objects.
static Buffer *byte_buffer(word id) {
    word slot=arena_slot();
    Arena *a=&arenas[slot];
    word n=(id ^ BYTES) - slot*BUFFERS;
    if (KIND(id)!=BYTES || n>=a->buffers) trip("invalid object or index");
    return &a->bytes[n];
}
static void new_bytes(void) {
    word n=integer(pop());
    if (!n || n>BUFFER_BYTES) trip("expected size in 1..1024");
    word slot=arena_slot();
    Arena *a=&arenas[slot];
    if (a->buffers>=BUFFERS) trip("out of byte buffers");
    Buffer *b=&a->bytes[a->buffers];
    b->len=n;
    for (word i=0; i<n; i++) b->data[i]=0; // storage may be a released worker's
    push(BYTES | (slot*BUFFERS + a->buffers++));
}
// get, put and size follow hosted vector indexing, negative indices included.
static void bytes_op(word opcode, word id, word key, word value) {
    Buffer *b=byte_buffer(id);
    if (opcode==26) { push(b->len); return; }
    if (opcode<20 || opcode>21) trip("byte buffer has a fixed size");
    if (opcode==21 && value>255) trip("expected byte");
    word i=integer(key);
    if (i>>63) i+=b->len;
    if (i>=b->len) trip("list index out of range");
    if (opcode==20) push(b->data[i]);
    else b->data[i]=(byte)value;
}
#ifdef MEOW_DISK
// A caller's buffer for one whole-sector transfer, or 0 unless exactly 512 bytes.
byte *sector_bytes(word id) {
    Buffer *b=byte_buffer(id);
    return b->len==512 ? b->data : 0;
}
#endif
static word find(Object *o, word key) {
    if (o->kind == VECTOR) return key;
    for (word i=0;i<o->len;i++) if (o->key[i]==key) return i;
    return o->len;
}
static void erase(Object *o, word i) {
    if (i >= o->len) trip("invalid object or index");
    for (--o->len; i<o->len;i++) {
        o->key[i]=o->key[i+1];
        o->val[i]=o->val[i+1];
    }
}

// Guest ticks are serial numbers, as in RFC 1982: mtime mod 2^30, so a
// reading plus any delay below 2^30 stays inside the 32-bit integer profile.
// y is after x when it is 1..2^29-1 ticks ahead, about 53.7 s at 10 MHz.
// The board keeps full 64-bit mtime; only the guest view wraps.
enum { SERIAL_BITS=30 };
#define SERIAL_HALF (1UL<<(SERIAL_BITS-1))
static word serial(word n) { return n & ((1UL<<SERIAL_BITS)-1); }
static word after(word x, word y) {
    word d=serial(y-x);
    return d && d<SERIAL_HALF;
}

// Match the cartridge arithmetic domain on both RV64 execution paths.
static word small(word n) {
    if (n>0x7fffffffUL) trip("tick out of range");
    return n;
}
static word positive_pid(void) {
    word pid=small(pop());
    if (!pid) trip("expected PID");
    return pid;
}

// A fiber handle is FIBER | generation<<8 | slot. A handle from an earlier
// generation is a finished life, whatever holds the slot now: it is never
// dispatched, so the answer doesn't depend on whether the slot was reused.
static word handle_for(word slot) { return FIBER | tasks[slot].generation<<8 | slot; }
static word inactive_child(word handle, int *finished) {
    word child=handle & 0xff, generation=(handle ^ FIBER)>>8;
    if (KIND(handle)!=FIBER || !child || child>children) trip("expected fiber");
    *finished=generation!=tasks[child].generation || tasks[child].closed;
    if (*finished) return child;
    if (current && tasks[child].isolated)
        trip("only the root may control an isolated worker");
    if (tasks[child].active) trip("generator already executing");
    return child;
}

// Gives a new child the lowest free slot with its next generation, and
// reserves the crash record it would need, so a fault can always be kept.
static word admit(void) {
    if (kept+live >= FONDS) trip("out of tasks");
    // Fault numbers are positive i32s and never wrap back to an old one.
    if (issued+live >= 0x7fffffffUL) trip("out of fault numbers");
    word slot=1;
    while (slot<=children && tasks[slot].in_use) slot++;
    if (slot>=TASKS) trip("out of tasks");
    if (slot>children) children=slot;
    Task *t=&tasks[slot];
    t->dest=t->sp=t->fp=t->parent=t->pid=t->active=t->closed=t->resumed_at=0;
    t->waits=FRESH;
    t->isolated=0;
    t->frames[0].valid=0;
    t->diagnostic[0]=0;
    // Nothing posted to an earlier life reaches this one, and it starts
    // with no send rights. A post checks in_use first, so this one clear is enough.
    t->has_mail=0;
    for (word i=0; i<GRANTS; i++) t->grants[i]=0;
    t->generation++;
    t->in_use=1;
    live++;
    return slot;
}

// A finished child (done, or faulted and already kept) gives back its slot,
// its reservation and, if isolated, its private collections.
static void release(word slot) {
    if (tasks[slot].isolated) arenas[slot].used=arenas[slot].buffers=0;
    tasks[slot].in_use=0;
    live--;
}

static void launch(word isolated, word dest, word value, const char *image) {
    word slot=admit();
    Task *child=&tasks[slot];
    child->image=image;
    child->isolated=isolated;
    child->fuel=isolated ? WORKER_FUEL : 0;
    child->dest=dest;
    child->stack[child->sp++]=value;
    push(handle_for(slot));
}

// Called only by the cartridge loader. Looking up an absent program
// must not reserve a slot or a crash record.
void start_image(word dest, word value, const char *name) {
    if (current) trip("only the root may launch an image");
    if (dest==END) { push(0); return; }
    launch(1,dest,value,name);
}

static void spawn(word isolated) {
    if (isolated && current) trip("only the root may spawn an isolated worker");
    if (task()->isolated) trip("isolated worker cannot spawn");
    word value=pop();
    if (isolated) value=integer(value);
    word label=pop();
    word dest=resolve(isolated ? integer(label) : label);
    if (dest==END) trip("no such label");
    launch(isolated,dest,value,0);
}

static int timed;

void op(word opcode, word arg, word line) {
    (void)line;
    Task *t=task();
    // Only the root may resolve a retained diagnostic or read one by ID.
    if (opcode==31) {
        if (current) trip("only the root may inspect a fond");
        word message=pop();
        string(message); // faults unless it is text, and still kept
        if (KIND(message)!=MESSAGE) trip("expected retained diagnostic");
        if (t->sp+3>STACK) trip("stack full");
        const Fond *f=fond_by_id(message ^ MESSAGE);
        push(f->id);
        push(f->slot);
        push(f->generation);
        return;
    }
    if (opcode==32) {
        if (current) trip("only the root may inspect a fond");
        word id=integer(pop());
        push(fond_by_id(id) ? MESSAGE | id : 0);
        return;
    }
    if (opcode==34) {
        if (current) trip("only the root may retire a fond");
        Fond *f=fond_by_id(integer(pop()));
        if (!f) trip("expected retained fault number");
        f->id=0;
        kept--;
        return;
    }
    if (opcode==27 || opcode==33) {
        spawn(opcode==33);
        return;
    }
    // Explicit scheduler events: globals and collection layout are private
    // to the workload. Binding a PID leaves the same fiber on the stack.
    if (opcode==36 || opcode==37) {
        event(opcode==36 ? ENQUEUE : CANCEL,positive_pid());
        return;
    }
    if (opcode==38) {
        word handle=pop();
        int finished;
        Task *child=&tasks[inactive_child(handle,&finished)];
        if (finished) trip("expected inactive live fiber");
        child->pid=positive_pid();
        push(handle);
        return;
    }
    if (opcode==39) {
        if (current || timed) trip("clock mode is for the root, once");
        clock_mode();
        timed=1;
        return;
    }
    if (opcode==35) {
        // sys4: a key, or -1 at the deadline. Waiting costs one instruction.
        if (!timed) trip("clock mode is off");
        if (current) trip("only the root may wait");
        word now=kitchen_now();
        word ahead=serial(small(pop())-serial(now));
        push(ahead && ahead<SERIAL_HALF ? kitchen_wait(now+ahead) : key());
        return;
    }
    if (opcode>=40 && opcode<=44) {
        if (!timed) trip("clock mode is off");
        if (opcode==40) push(serial(kitchen_now()));
        else if (opcode==41) {
            if (current) trip("only the root may idle");
            word now=kitchen_now();
            word ahead=serial(small(pop())-serial(now));
            if (ahead && ahead<SERIAL_HALF) kitchen_idle(now+ahead);
        } else if (opcode==42) {
            word y=small(pop());
            push(after(small(pop()),y));
        } else {
            event(opcode==43 ? 6 : 7,positive_pid());
        }
        return;
    }
    if (opcode >= 2 && opcode <= 5) {
        if (opcode>=4 && t->isolated) trip("isolated worker cannot access globals");
        Frame *f=opcode < 4 ? &t->frames[t->fp] : &globals;
        if (arg >= SLOTS) trip("no such slot");
        word bit=1UL<<arg;
        if (opcode & 1) { f->slot[arg]=pop(); f->valid |= bit; }
        else {
            if (!(f->valid & bit)) trip("slot is empty");
            push(f->slot[arg]);
        }
        return;
    }
    if (opcode==11 || opcode==12) {
        show(pop());
        if (opcode==11) uart(10);
        return;
    }
    if (opcode==EMIT) {
        word value=integer(pop());
        if (value>255) trip("expected byte");
        uart(value);
        return;
    }
    if (opcode==LT) {
        word y=integer(pop());
        word x=integer(pop());
        // integer() checks sign-extended i32s. Comparing directly works
        // even when the difference would be outside that range.
        push((long)x < (long)y);
        return;
    }
    if (opcode==KEY) {
        push(key());
        return;
    }
    // An endpoint is a live fiber's generation<<8 | slot as a positive
    // integer: the root's record of one life. Only a send right lets anyone
    // post to it, and a stale one is refused by the same rule as handles, so
    // a replacement never gets an old life's mail.
    if (opcode==ENDPOINT) {
        if (current) trip("only the root may make an endpoint");
        int finished;
        word child=inactive_child(pop(),&finished);
        if (finished) trip("expected live fiber");
        if (tasks[child].generation > 0x7fffffUL) trip("out of endpoint numbers");
        push(tasks[child].generation<<8 | child);
        return;
    }
    // The root puts an endpoint into a live fiber's table at index 1 to 4, or
    // into its own with holder 0. It replaces what was there.
    if (opcode==GRANT) {
        if (current) trip("only the root may grant a send right");
        word e=integer(pop()), i=integer(pop()), holder=pop();
        if (e > 0x7fffffffUL || !(e & 0xff)) trip("expected endpoint");
        if (!i || i>GRANTS) trip("expected send right index");
        word slot=0;
        if (holder) {
            int finished;
            slot=inactive_child(holder,&finished);
            if (finished) trip("expected live fiber");
        }
        tasks[slot].grants[i-1]=e;
        return;
    }
    // A post names an index in the caller's own table, never an endpoint, so
    // an integer a worker makes up or copies reaches nobody she wasn't granted.
    if (opcode==POST) {
        word value=integer(pop()), i=integer(pop());
        if (!i || i>GRANTS || !t->grants[i-1]) trip("no send right at that index");
        word e=t->grants[i-1], slot=e & 0xff;
        int ok=slot<=children && tasks[slot].in_use && !tasks[slot].closed
            && tasks[slot].generation==e>>8 && !tasks[slot].has_mail;
        if (ok) { tasks[slot].mail=value; tasks[slot].has_mail=1; }
        push(ok);
        return;
    }
    if (opcode==TAKE) {
        // Check for room first: a take that can't push both words keeps the mail.
        if (t->sp+(t->has_mail ? 2 : 1) > STACK) trip("stack full");
        if (t->has_mail) { t->has_mail=0; push(t->mail); push(1); }
        else push(0);
        return;
    }
    // The root ends a suspended child by handle. Nothing in her runs again. Her
    // slot and crash-record reservation come back, as at a normal finish. A
    // handle to a finished life ends nothing, whoever has the slot now.
    if (opcode==END_LIFE) {
        if (current) trip("only the root may end a life");
        int finished;
        word child=inactive_child(pop(),&finished);
        if (!finished) { tasks[child].closed=1; release(child); }
        push(!finished);
        return;
    }
    if (opcode==SLICE) {
        if (current) trip("only the root may set a slice");
        word n=integer(pop());
        if (n>>63) trip("expected slice");
        quantum=n;
        return;
    }
    if (opcode==BYTE) {
        word n=integer(pop());
        if (n>>63) trip("invalid object or index");
        const char *s=string(pop());
        while (n && *s) { ++s; --n; }
        push((unsigned char)*s);
        return;
    }
    // The kitchen's loader answers these itself. A native image is a boot with
    // one program in it, and nothing else to start.
    if (opcode==IMAGE_COUNT) { push(1); return; }
    if (opcode==IMAGE_NAME) {
        if (integer(pop())) push(0);
        else text("main");
        return;
    }
    if (opcode==IMAGE_GRANT) { (void)integer(pop()); push(0); return; }
    if (opcode==IMAGE_START) {
        word value=integer(pop());
        (void)integer(pop());
        start_image(END,value,0);
        return;
    }
    if (opcode==NEW_BYTES) { new_bytes(); return; }
    if (opcode > 30) trip("unsupported system instruction");
    if (opcode==18 || opcode==19) {
        word slot=arena_slot();
        Arena *a=&arenas[slot];
        if (a->used >= OBJECTS) trip("out of collections");
        word tag=opcode==18 ? VECTOR : TABLE;
        Object *o=&a->pool[a->used];
        o->len=0; // stale entries are unreachable until written again
        o->kind=tag;
        push(tag | (slot*OBJECTS + a->used++));
        return;
    }
    word value=opcode==21 ? pop() : 0;
    word key=(opcode==24 || opcode==26) ? 0 : pop();
    word id=pop();
    if (KIND(id)==BYTES) { bytes_op(opcode,id,key,opcode==21 ? integer(value) : 0); return; }
    Object *o=object(id);
    if (opcode==26) { push(o->len); return; }
    if (opcode>=20 && opcode<=22) {
        word i=find(o,key);
        if (opcode==21 && o->kind==TABLE && i==o->len && i<WIDTH) {
            o->key[o->len++]=key;
        }
        if (i>=o->len) trip("invalid object or index");
        if (opcode==20) push(o->val[i]);
        else if (opcode==21) o->val[i]=value;
        else erase(o,i);
        return;
    }
    if (o->kind!=VECTOR) trip("expected vector");
    if (opcode==23) {
        if (o->len>=WIDTH) trip("collection full");
        o->val[o->len++]=key;
    } else if (opcode==24) {
        if (!o->len) trip("pop from empty list");
        push(o->val[0]);
        erase(o,0);
    } else if (opcode==25) {
        word i=0;
        while (i<o->len && o->val[i]!=key) ++i;
        erase(o,i);
    } else panic();
}

void call_at(word back) {
    Task *t=task();
    if (t->fp >= FRAMES-1) trip("call stack full");
    ++t->fp;
    t->frames[t->fp].back=back;
    t->frames[t->fp].valid=0;
}
// A value yield leaves this word for the parent, under status 2.
static word yielded, has_yielded;
static word leave(word reason) {
    for (;;) {
        Task *t=task();
        const Fond *f=reason==FAULT ? retain() : 0;
        t->active=0;
        t->closed=reason!=YIELD;
        if (t->pid) event(reason,t->pid);
        word parent=t->parent;
        if (reason!=YIELD) release(current);
        current=parent;
        if (f) {
            // The child is already recorded. A parent without room for both
            // words faults at its own resume. Walk up without reentering trip.
            if (task()->sp+2>STACK) {
                kitchen_line=task()->resumed_at;
                kitchen_op=28;
                if (!current) panic();
                describe_fault("stack full");
                continue;
            }
            push(MESSAGE | f->id);
        }
        if (reason==YIELD && preempted) {
            preempted=0;
            push(3);
        } else if (reason==YIELD && has_yielded) {
            has_yielded=0;
            push(yielded);
            push(2);
        } else push(reason==FAULT ? END : reason==YIELD);
        return pc();
    }
}
word return_to(void) {
    Task *t=task();
    if (t->fp) return t->frames[t->fp--].back;
    return current ? leave(DONE) : END;
}
// Plain resume and sys21 share this. A child waiting in a value yield must
// get a value: a plain resume faults her, at her own sys20, so an old caller
// sees the usual diagnostic and -1 rather than an extra word.
static word enter(word next, int valued, word value) {
    if (task()->isolated) trip("isolated worker cannot resume");
    int finished;
    word child=inactive_child(pop(),&finished);
    Task *parent=task(), *t=&tasks[child];
    if (finished) { push(0); return next; }
    if (valued && (t->waits==PLAIN || t->waits==CUT))
        trip("child is not waiting for a value");
    parent->resumed_at=kitchen_line;
    parent->dest=next;
    t->parent=current;
    t->active=1;
    // A cut-off turn goes on as the same turn: it keeps how it began.
    if (t->waits!=CUT) t->by_value=valued;
    t->left=quantum;
    if (t->pid) event(RESUME,t->pid);
    current=child;
    if (valued) {
        if (t->sp>=STACK) trip("stack full");
        push(value);
    } else if (t->waits==VALUED) {
        kitchen_line=t->yielded_at;
        kitchen_op=YIELD_VALUE;
        return fault("resumed without a value");
    }
    return pc();
}
word resume_at(word next) { return enter(next,0,0); }
// sys41: fiber rootbuf offset len → status. The root copies a span of her
// buffer into a fresh buffer in a waiting worker's own pool and resumes her
// with it, as sys21 would with an integer. Anything else refuses with -2,
// allocates nothing and resumes no one.
word give_at(word next) {
    if (current) trip("only the root may give");
    word len=integer(pop()), offset=integer(pop());
    Buffer *from=byte_buffer(pop());
    word handle=pop();
    int finished;
    word child=inactive_child(handle,&finished);
    Arena *a=&arenas[child];
    // Negative integers are huge words here, so each test also catches them.
    if (finished || !tasks[child].isolated || tasks[child].waits!=VALUED
        || !len || len>BUFFER_BYTES || offset>from->len || len>from->len-offset
        || a->buffers>=BUFFERS) {
        push(-2UL);
        return next;
    }
    Buffer *to=&a->bytes[a->buffers];
    to->len=len;
    for (word i=0; i<len; i++) to->data[i]=from->data[offset+i];
    word copy=BYTES | (child*BUFFERS + a->buffers++);
    push(handle);
    return enter(next,1,copy);
}
word resume_value_at(word next) {
    word value=integer(pop());
    return enter(next,1,value);
}
word yield_at(word next) {
    task()->dest=next;
    if (current) task()->waits=PLAIN;
    return current ? leave(YIELD) : next;
}
// Only a child resumed by sys21 may yield a value, and her parent needs room
// for the word and the status.
word yield_value_at(word next) {
    Task *t=task();
    if (!current) trip("only a child can yield a value");
    word value=integer(pop());
    if (!t->by_value) trip("value yield to a plain resume");
    if (tasks[t->parent].sp+2>STACK) trip("parent stack full");
    t->dest=next;
    t->waits=VALUED;
    t->yielded_at=kitchen_line;
    yielded=value;
    has_yielded=1;
    return leave(YIELD);
}
word fail_at(word line) {
    if (!current) panic();
    const char *message=string(pop());
    kitchen_line=line;
    kitchen_op=30;
    return fault(message);
}
