// One trusted, writable QEMU virtio-blk disk, modern MMIO, little-endian
// RV64. No IOMMU: bus addresses are physical RAM addresses. One hart,
// one request in flight, no interrupt handler, no hotplug or resizing.
#include "driver.h"

typedef unsigned char u8;
typedef unsigned short u16;
typedef unsigned int u32;
typedef unsigned long u64;

// Virtio MMIO registers, byte offsets. All accesses outside device
// configuration space must be 32 bits. The virt timer runs at 10 MHz.
enum {
    MAGIC=0, VERSION=4, DEVICE=8, FEATURES=0x10, FEATURES_SEL=0x14,
    DRIVER=0x20, DRIVER_SEL=0x24, SELECT=0x30, MAX=0x34, SIZE=0x38,
    READY=0x44, NOTIFY=0x50, INTERRUPT=0x60, ACK=0x64, STATUS=0x70,
    DESC=0x80, AVAIL=0x90, USED=0xa0, GENERATION=0xfc, CAPACITY=0x100
};
enum { PRESENT=1, CLAIMED=2, RUNNING=4, ACCEPTED=8, FAILED=128 };
enum { ONLINE=PRESENT|CLAIMED|ACCEPTED|RUNNING, TIMEOUT=20000000 };
enum { READ_ONLY=1<<5, CAN_FLUSH=1<<9, VERSION_1_HIGH=1 };
enum { READ=0, WRITE=1, FLUSH=4, NEXT=1, DEVICE_WRITES=2, N=8 };

static u64 base, sectors;
static void fence(void) { __asm__ volatile("fence iorw, iorw" ::: "memory"); }
static u64 now(void) { return *(volatile u64 *)0x0200bff8UL; }
static u32 get(unsigned reg) {
    fence();
    return *(volatile u32 *)(base+reg);
}
static void set(unsigned reg, u32 value) {
    fence();
    *(volatile u32 *)(base+reg)=value;
}
static void address(unsigned reg, const volatile void *p) {
    set(reg,(u32)(u64)p);
    set(reg+4,(u64)p>>32);
}

// Split ring. Only chain 0 -> 1 -> 2 is needed (0 -> 2 for flush).
// No event-index feature. All DMA storage lives for the whole boot;
// a late completion can never scribble on a caller's local variables.
static _Alignas(16) struct { u64 address; u32 length; u16 flags, next; } desc[N];
static struct { u16 flags, idx, ring[N]; } avail;
static volatile struct {
    u16 flags, idx;
    struct { u32 id, length; } ring[N];
} used;
static struct { u32 type, reserved; u64 sector; } header;
static u8 bounce[512];
static volatile u8 result;

static int offline(void) {
    sectors=0;
    set(STATUS,get(STATUS)|FAILED);
    return 0;
}

int disk_init(void) {
    if (base) return 0; // never reuse buffers after a timeout
    // Never guess which disk to write if two are attached.
    u64 found=0;
    for (base=0x10001000; base<=0x10008000; base+=0x1000) {
        if (get(MAGIC)!=0x74726976 || get(DEVICE)!=2) continue;
        if (found || get(VERSION)!=2) return 0;
        found=base;
    }
    if (!found) return 0;
    base=found;
    set(STATUS,0);
    u64 start=now();
    while (get(STATUS))
        if (now()-start>=TIMEOUT) return 0;

    set(STATUS,PRESENT);
    set(STATUS,PRESENT|CLAIMED);
    set(FEATURES_SEL,0);
    u32 low=get(FEATURES);
    set(FEATURES_SEL,1);
    if ((low & READ_ONLY) || !(low & CAN_FLUSH) || !(get(FEATURES) & VERSION_1_HIGH))
        return offline();
    set(DRIVER_SEL,0);
    set(DRIVER,CAN_FLUSH);
    set(DRIVER_SEL,1);
    set(DRIVER,VERSION_1_HIGH);
    set(STATUS,PRESENT|CLAIMED|ACCEPTED);
    if (get(STATUS)!=(PRESENT|CLAIMED|ACCEPTED)) return offline();

    set(SELECT,0);
    if (get(READY) || get(MAX)<N) return offline();
    set(SIZE,N);
    address(DESC,desc);
    address(AVAIL,&avail);
    address(USED,&used);
    set(READY,1);
    if (!get(READY)) return offline();
    u32 generation=get(GENERATION);
    u64 count=get(CAPACITY);
    count|=(u64)get(CAPACITY+4)<<32;
    if (!count || get(GENERATION)!=generation) return offline();
    set(STATUS,ONLINE);
    if (get(STATUS)!=ONLINE) return offline();
    sectors=count;
    return 1;
}

u64 disk_capacity(void) { return sectors; }

static int request(u32 type, u64 sector) {
    header.type=type;
    header.sector=sector;
    result=0xff;
    desc[0].address=(u64)&header;
    desc[0].length=sizeof header;
    desc[0].flags=NEXT;
    desc[0].next=type==FLUSH ? 2 : 1;
    desc[1].address=(u64)bounce;
    desc[1].length=sizeof bounce;
    desc[1].flags=NEXT | (type==READ ? DEVICE_WRITES : 0);
    desc[1].next=2;
    desc[2].address=(u64)&result;
    desc[2].length=1;
    desc[2].flags=DEVICE_WRITES;

    // Publish the chain before advancing idx, then ring queue 0's bell.
    u16 index=avail.idx, next=index+1;
    avail.ring[index%N]=0;
    fence();
    avail.idx=next;
    set(NOTIFY,0);
    fence();
    u64 start=now();
    while (used.idx==index)
        if (now()-start>=TIMEOUT) return offline();
    fence();
    // Completion must be ours, with *all* writable bytes and status OK.
    if (used.idx!=next || used.ring[index%N].id!=0 ||
        used.ring[index%N].length!=(type==READ ? 513u : 1u) || result!=0 ||
        get(STATUS)!=ONLINE) return offline();
    set(ACK,get(INTERRUPT));
    fence();
    return 1;
}

int disk_read(u64 sector, void *out) {
    if (sector>=sectors || !out || !request(READ,sector)) return 0;
    for (unsigned i=0;i<sizeof bounce;i++) ((u8 *)out)[i]=bounce[i];
    return 1;
}

int disk_write(u64 sector, const void *in) {
    if (sector>=sectors || !in) return 0;
    for (unsigned i=0;i<sizeof bounce;i++) bounce[i]=((const u8 *)in)[i];
    return request(WRITE,sector);
}

int disk_flush(void) { return sectors && request(FLUSH,0); }
