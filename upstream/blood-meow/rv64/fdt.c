// QEMU virt, 128 MiB. Read only the two /chosen properties we need.
// FDT v17 words are big-endian; 64-bit values need not be 8-byte aligned.
typedef unsigned char byte;
typedef unsigned long addr;
extern _Noreturn void panic(void);

static addr be32(const byte *p) {
    return (addr)p[0] << 24 | (addr)p[1] << 16 | (addr)p[2] << 8 | p[3];
}

static int equal(const byte *p, const char *s) {
    while (*s && *p == *s) { ++p; ++s; }
    return !*s && !*p;
}

static addr name_len(const byte *p, addr n) {
    for (addr i = 0; i < n; ++i) if (!p[i]) return i;
    panic();
}

void initrd(const void *dtb, const byte **start, const byte **end) {
    const addr ram = 0x80000000UL, limit = 0x88000000UL;
    const byte *b = dtb;
    if ((addr)b < ram || (addr)b > limit - 40 || ((addr)b & 7)) panic();
    addr size = be32(b+4), pos = be32(b+8), strings = be32(b+12);
    addr names = be32(b+32), len = be32(b+36);
    if (be32(b) != 0xd00dfeed || be32(b+20) != 17 || be32(b+24) > 17 ||
        size > limit - (addr)b || pos < 40 || ((pos | len) & 3) ||
        pos + len > strings || strings + names > size) panic();

    addr stop = pos + len, depth = 0, lo = 0, hi = 0;
    int root = 0, chosen = 0, found = 0;
    while (pos < stop) {
        addr token = be32(b+pos);
        pos += 4;
        if (token == 1) { // BEGIN_NODE
            addr n = name_len(b+pos, stop-pos);
            if (!depth && (n || root)) panic();
            root = 1;
            if (depth == 1 && equal(b+pos, "chosen")) {
                if (found) panic();
                chosen = found = 1;
            }
            ++depth;
            pos += (n + 4) & ~3UL;
        } else if (token == 2) { // END_NODE
            if (!depth) panic();
            if (depth == 2) chosen = 0;
            --depth;
        } else if (token == 3) { // PROP
            if (!depth || stop-pos < 8) panic();
            addr n = be32(b+pos), off = be32(b+pos+4);
            pos += 8;
            if (n > stop-pos || off >= names) panic();
            if (chosen && depth == 2) {
                const byte *key = b + strings + off;
                name_len(key, names-off);
                addr *slot = equal(key, "linux,initrd-start") ? &lo :
                             equal(key, "linux,initrd-end") ? &hi : 0;
                if (slot) {
                    if (*slot || (n != 4 && n != 8)) panic();
                    *slot = be32(b+pos);
                    if (n == 8) *slot = (*slot << 32) | be32(b+pos+4);
                    if (*slot < ram || *slot > limit) panic();
                }
            }
            pos += (n + 3) & ~3UL;
        } else if (token == 9) { // END
            if (pos != stop || depth || !lo || lo >= hi ||
                (lo < (addr)b + size && hi > (addr)b)) panic();
            *start = (const byte *)lo;
            *end = (const byte *)hi;
            return;
        } else if (token != 4) panic(); // NOP
    }
    panic();
}
