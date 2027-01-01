// A single U-mode life. A timer slice saves the registers and this stack;
// only completion or a checked error calls back into the machine.
#include "../instruction.h"

__attribute__((section(".usertext")))
void user_main(const struct instruction *code, unsigned long count) {
    enum { STACK=32, SLOTS=8 };
    long stack[STACK], slots[SLOTS];
    unsigned depth=0, valid=0, fuel=4096, line=0;
    unsigned long pc=0;
    register long result __asm__("a0");
    register long failed __asm__("a1");

    while (pc<count) {
        const struct instruction *ins=&code[pc++];
        line=ins->line;
        if (!fuel) goto error;
        --fuel;
        unsigned long a=ins->arg;
        switch (ins->opcode) {
        case 0: // num: decoded literals are nonnegative
            if (a>2147483647UL || depth==STACK) goto error;
            stack[depth++]=(long)a;
            break;
        case 2: // load
            if (a>=SLOTS || !(valid & (1u<<a)) || depth==STACK) goto error;
            stack[depth++]=slots[a];
            break;
        case 3: // store
            if (a>=SLOTS || !depth) goto error;
            slots[a]=stack[--depth];
            valid|=1u<<a;
            break;
        case 6: break; // label
        case 7: pc=a; break; // jump
        case 8: // unless
            if (!depth) goto error;
            if (!stack[--depth]) pc=a;
            break;
        case 10: // ret
            if (!depth) goto error;
            result=stack[depth-1];
            failed=0;
            goto finish;
        case 13: // dup
            if (!depth || depth==STACK) goto error;
            stack[depth]=stack[depth-1];
            ++depth;
            break;
        case 14: // drop
            if (!depth) goto error;
            --depth;
            break;
        case 15: case 16: case 17: { // add, sub, eq
            if (depth<2) goto error;
            // Signed 32-bit operands always fit the RV64 long intermediate.
            long y=stack[--depth], x=stack[depth-1];
            long z=ins->opcode==17 ? x==y : ins->opcode==15 ? x+y : x-y;
            if (z < -2147483648L || z > 2147483647L) goto error;
            stack[depth-1]=z;
            break;
        }
        default: goto error;
        }
    }
error: // Falling off the image reports the final instruction.
    result=line;
    failed=1;
finish:
    __asm__ volatile ("ecall\n1: j 1b" : : "r"(result), "r"(failed) : "memory");
    __builtin_unreachable();
}
