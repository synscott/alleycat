"""Build a deterministic, unpartitioned 8 MiB FAT16 disk with a fragmented HELLO.TXT."""
import argparse
from pathlib import Path
from struct import pack_into

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("image", type=Path)
parser.add_argument("--relocated", action="store_true", help="move HELLO to the next root sector and use larger cluster numbers")
args = parser.parse_args()

# 1 reserved sector, two 64-sector FATs, 512 root entries, one sector per cluster.
disk = bytearray(16384 * 512)
label = b"CURIOSITY  "
pack_into("<3s8sHBHBHHBHHHIIBBBI11s8s", disk, 0,
          b"\xeb\x3c\x90", b"MEOW    ", 512, 1, 1, 2, 512, 16384, 0xf0,
          64, 32, 16, 0, 0, 0, 0, 0x29, 0x1659e020, label, b"FAT16   ")
disk[510:512] = b"\x55\xaa"

first, last = (263, 523) if args.relocated else (2, 4)
decoy = first + 1
for sector in (1, 65):
    for cluster, link in [(0, 0xfff0), (1, 0xffff), (first, last), (last, 0xffff), (decoy, 0xffff)]:
        pack_into("<H", disk, sector * 512 + cluster * 2, link)


def entry(slot, name, attr, start, size):
    # Last write: 1980-01-01 at midnight.
    pack_into("<11sB12xHHI", disk, 129 * 512 + slot * 32, name, attr, 0x21, start, size)


def put(cluster, data):
    offset = (161 + cluster - 2) * 512
    disk[offset:offset + len(data)] = data


hello = b"Hello from Curiosity!\n".ljust(511, b".") + b"\nMochi took the scenic route.\n"
marker = b"WRONG CLUSTER! LINEAR READ!\n".ljust(512, b"!")
entry(0, label, 0x08, 0, 0)
# Deleted slots, not end-of-directory markers, lead into the second root sector.
slot = 18 if args.relocated else 1
for unused in range(1, slot):
    disk[129 * 512 + unused * 32] = 0xe5
entry(slot, b"HELLO   TXT", 0x20, first, len(hello))
entry(slot + 1, b"MARKER  TXT", 0x20, decoy, len(marker))
put(first, hello[:512])
put(decoy, marker)
put(last, hello[512:])
args.image.write_bytes(disk)
