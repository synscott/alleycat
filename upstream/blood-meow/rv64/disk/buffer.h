// Included only by the opt-in cartridge loader. The root owns one zeroed
// sector. The device only sees the driver's separate, fixed DMA storage.
#include "driver.h"
extern void require_root(void);
extern byte *sector_bytes(word id);
static byte sector_buffer[512];

static word disk_size(void) {
    static int tried;
    if (!tried) {
        tried=1;
        if (!disk_init()) return 0;
    }
    // Recheck on every operation: a failed transport goes offline.
    word count=disk_capacity();
    return count<=0x7fffffffUL ? count : 0;
}

static void disk_op(word n) {
    if (n==224) { push(disk_size()); return; }
    if (n==229) { push(disk_size() && disk_flush()); return; }
    if (n==230 || n==231) {
        // bytes sector → bit. The driver still copies through its own DMA buffer.
        word sector=integer(pop());
        byte *data=sector_bytes(pop());
        if (!data || sector>=disk_size()) { push(0); return; }
        push(n==230 ? disk_read(sector,data) : disk_write(sector,data));
        return;
    }
    word value=n==226 ? integer(pop()) : 0;
    word index=integer(pop());
    if (n==225 || n==226) {
        if (index>=sizeof sector_buffer) trip("invalid sector buffer index");
        if (value>255) trip("expected byte");
        if (n==225) push(sector_buffer[index]);
        else sector_buffer[index]=(byte)value;
        return;
    }
    if (index>=disk_size()) { push(0); return; }
    if (n==227) push(disk_read(index,sector_buffer));
    else if (n==228) push(disk_write(index,sector_buffer));
    else trip("unknown disk instruction");
}
