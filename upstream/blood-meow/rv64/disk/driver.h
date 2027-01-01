#ifndef DISK_DRIVER_H
#define DISK_DRIVER_H

// QEMU virt, one hart. Initialize once. Each transfer is exactly 512 bytes.
// Return 1 on success, 0 on failure. A failed transport is not reusable.
int disk_init(void);
unsigned long disk_capacity(void); // sectors; 0 when offline
int disk_read(unsigned long sector, void *out);
int disk_write(unsigned long sector, const void *in);
int disk_flush(void);

#endif
