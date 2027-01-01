"""Cold boots, one kitchen. Readback boots get no expected data."""
import os
import secrets
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory


def run(image, command, *, readonly=False, error=None, recipe="disk.meow", kernel="kitchen.bin"):
    mode = ",readonly=on" if readonly else ""
    name = image.name
    if error:
        (work / "inject.conf").write_text(f'[inject-error]\nevent = "{error}"\nerrno = "5"\n')
        name = "blkdebug:inject.conf:" + name
        mode = ",werror=report,rerror=report"
    result = subprocess.run([
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", kernel, "-initrd", recipe,
        "-global", "virtio-mmio.force-legacy=false",
        "-drive", f"file={name},format=raw,if=none,id=hd0{mode}",
        "-device", "virtio-blk-device,drive=hd0",
    ], input=command, stdout=subprocess.PIPE, timeout=10, cwd=work)
    return result


def boot(image, command, expected, **options):
    sectors = image.stat().st_size // 512
    result = run(image, command, **options)
    transcript = f"READY {sectors}\n{expected}OK\n".encode()
    if expected is None:
        transcript = b"FAIL\n" if options.get("readonly") else f"READY {sectors}\nFAIL\n".encode()
    if result.returncode or result.stdout != transcript:
        raise SystemExit(f"{image.name} {command[:1]!r} exit {result.returncode}: {result.stdout!r}")


def readback(image, expected):
    first, last = expected[:512], expected[-512:]
    boot(image, b"R", f"{first.hex()}\n{last.hex()}\n")
    if image.read_bytes() != expected:
        raise SystemExit("read changed the disk")


with TemporaryDirectory() as tmp:
    work = Path(tmp)
    subprocess.run(["sh", "rv64/kitchen.sh", work / "kitchen.bin"],
                   env={**os.environ, "MEOW_DISK": "1"}, check=True)
    subprocess.run(["./build.sh", work / "meow"], check=True)

    def assemble(name, source):
        path = work / (name + ".masm")
        path.write_text(source)
        code = subprocess.check_output([work / "meow", "-a", path])
        (work / (name + ".meow")).write_bytes(code)

    assemble("disk", Path("MEOW/disk.masm").read_text())
    disk, blank = work / "saved.img", work / "blank.img"
    size = 8 * 1024 * 1024
    zero = bytes(size)
    disk.write_bytes(zero)
    blank.write_bytes(zero)
    prefix = b"meow\x00\xffmeow " + secrets.token_hex(12).encode() + b"\n" + bytes(range(256))
    first = prefix.ljust(511, b".") + b"\xa5"
    last = bytes(b ^ 255 for b in first)
    expected = first + zero[512:-512] + last
    boot(disk, b"W" + first.hex().encode(), "")
    if disk.read_bytes() != expected:
        raise SystemExit("write did not change exactly the two expected sectors")
    print("PASS saved sectors 0 and 16383:", first.splitlines()[0])
    readback(disk, expected)
    readback(blank, zero)
    print("PASS same kitchen read 1024 bytes after restart; blank twin read zeroes")
    # Non-power-of-two capacity, unrelated end sectors, no prior guest write.
    odd = bytes(reversed(first)) + bytes(511 * 512) + first
    blank.write_bytes(odd)
    readback(blank, odd)
    print("PASS 513-sector disk: read 0 and 512")
    boot(blank, b"W" + b"00" * 511 + b"0?", None)
    boot(blank, b"R", None, readonly=True)
    if blank.read_bytes() != odd:
        raise SystemExit("failed boot changed the disk")
    print("PASS malformed last digit and read-only device refused")
    boot(blank, b"?", None)
    boot(blank, b"W" + first.hex().upper().encode(), "")
    readback(blank, first + bytes(511 * 512) + last)
    # No command byte, no hex, no end sectors. Only the cartridge changes.
    assemble("inside", """
sys224
say
num 511
num 241
sys226
num 161
sys228
say
sys229
say
num 163
sys227
say
num 511
sys225
say
num 161
sys227
say
num 511
sys225
say
ret
""")
    before = bytearray(blank.read_bytes())
    before[163 * 512 + 511] = 37
    blank.write_bytes(before)
    result = run(blank, b"", recipe="inside.meow")
    before[161 * 512 + 511] = 241
    answers = b"513\n1\n1\n1\n37\n1\n241\n"
    if result.returncode or result.stdout != answers or blank.read_bytes() != before:
        raise SystemExit(f"interior sector swap failed: {result.stdout!r}")
    print("PASS MEOW alone selects 161 and 163 and constructs a different payload")
    # A failed flush is not a promise that earlier writes were undone.
    boot(blank, b"R", None, error="read_aio")
    for event in ("write_aio", "flush_to_disk"):
        boot(blank, b"W" + first.hex().encode(), None, error=event)
    print("PASS device read, write and flush errors reach the caller")

    for bad in ("num 512\nsys225", "num 0\nnum 256\nsys226"):
        assemble("bounds", bad + "\nret\n")
        result = run(blank, b"", recipe="bounds.meow")
        if result.returncode != 1 or b"@line:" not in result.stdout:
            raise SystemExit(f"expected buffer fault: {result.stdout!r}")
    assemble("child", "num 1\nnum 0\nsys2\nresume\nsay\ndrop\nret\nlabel 1\nsys224\nret\n")
    result = run(blank, b"", recipe="child.meow")
    if result.returncode or result.stdout != b"-1\n":
        raise SystemExit(f"expected child fault: {result.stdout!r}")
    print("PASS byte bounds and root-only access")

    # Caller-owned buffers (sys230/sys231). Ari: anything but exactly 512
    # bytes is refused with 0, and neither the buffer nor the disk changes.
    # Every buffer byte is A5 and every disk byte 00, so a silent 512-byte
    # transfer either way would change the count or the image.
    fill = """
sys224
say
num 511
call 1
num 513
call 1
ret
label 1
store 0
load 0
bytes
store 1
num 0
store 2
label 2
load 2
load 0
eq
unless 3
jump 4
label 3
load 1
load 2
num 165
put
load 2
num 1
add
store 2
jump 2
label 4
load 1
num 0
sys230
say
load 1
num 0
sys231
say
num 0
store 2
num 0
store 3
label 5
load 2
load 0
eq
unless 6
jump 7
label 6
load 1
load 2
get
num 165
eq
load 3
add
store 3
load 2
num 1
add
store 2
jump 5
label 7
load 3
say
ret
"""
    assemble("refuse", fill)
    blank.write_bytes(zero)
    result = run(blank, b"", recipe="refuse.meow")
    if result.returncode or result.stdout != b"16384\n0\n0\n511\n0\n0\n513\n":
        raise SystemExit(f"odd-sized buffer transfer: {result.stdout!r}")
    if blank.read_bytes() != zero:
        raise SystemExit("odd-sized buffer changed the disk")
    print("PASS 511- and 513-byte buffers refused; every byte of both and the disk unchanged")

    # Syne and Ari: two pages at once. The relocated FAT16 fixture chains
    # HELLO.TXT 263 -> 523. Cluster 263's FAT entry is sector 2, bytes 14-15.
    # Read it into A, the data sector 422 into B, then A must still say 523
    # (0b 02) with no reread; 523 is sector 682, the final 29 bytes. Then
    # write B, changed, to sector 700 from the caller's own buffer.
    subprocess.run([sys.executable, "rv64/disk/scenic_fixture.py", work / "fat.img", "--relocated"], check=True)
    fat = work / "fat.img"
    assemble("pages", """
num 512
bytes
store 0
num 512
bytes
store 1
load 0
num 2
sys230
say
load 1
num 422
sys230
say
load 0
num 14
get
say
load 0
num 15
get
say
load 1
num 0
get
say
load 1
num 682
sys230
say
load 1
num 0
get
say
load 0
num 14
get
say
load 1
num 0
num 88
put
load 1
num 700
sys231
say
sys229
say
ret
""")
    before = bytearray(fat.read_bytes())
    result = run(fat, b"", recipe="pages.meow")
    if result.returncode or result.stdout != b"1\n1\n11\n2\n72\n1\n77\n11\n1\n1\n":
        raise SystemExit(f"two-page read failed: {result.stdout!r}")
    before[700 * 512:701 * 512] = b"X" + before[682 * 512 + 1:683 * 512]
    if fat.read_bytes() != before:
        raise SystemExit("buffer write did not change exactly sector 700")
    print("PASS two buffers: FAT sector kept 263 -> 523 while data sectors 422 and 682 were read; sector 700 written")

    # run memories: the root reads sector 161 and gives a worker exactly 42
    # bytes of it. She has no disk access of her own; she only emits them.
    memory = b"Mochi remembers the scenic route.\x00\xff\xa5!!!!!!" + bytes(i % 256 for i in range(64, 64 + 470))
    image = bytearray(size)
    image[161 * 512:162 * 512] = memory[:512]
    fat.write_bytes(image)
    assemble("memories", """
num 512
bytes
store 0
load 0
num 161
read_sector
drop
num 1
num 0
worker
store 1
load 1
num 0
resume_with
drop
drop
load 1
load 0
num 0
num 42
give
drop
ret
label 1
drop
drop
num 0
yield_value
store 0
num 0
store 1
label 2
load 1
load 0
size
eq
unless 3
ret
label 3
load 0
load 1
get
emit
load 1
num 1
add
store 1
jump 2
""")
    result = run(fat, b"", recipe="memories.meow")
    if result.returncode or result.stdout != memory[:42] or fat.read_bytes() != image:
        raise SystemExit(f"memories: {result.stdout!r}")
    print("PASS run memories: a worker emits the 42 bytes the root gave her from sector 161")
