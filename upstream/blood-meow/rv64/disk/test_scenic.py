"""Boot read-only MEOW recipes against disposable FAT16 volumes."""
import os
import subprocess
import sys
from pathlib import Path
from random import Random
from struct import pack_into
from tempfile import TemporaryDirectory

from hypothesis import example, given, settings, strategies as st


def boot(name, image, expected, *, quiet=False, recipe="scenic.meow"):
    disk = work / "test.img"
    disk.write_bytes(image)
    output = subprocess.check_output([
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", "kitchen.bin", "-initrd", recipe,
        "-global", "virtio-mmio.force-legacy=false",
        "-drive", "file=test.img,format=raw,if=none,id=hd0",
        "-device", "virtio-blk-device,drive=hd0",
    ], cwd=work, stdin=subprocess.DEVNULL, timeout=10)
    if output != expected:
        raise AssertionError(f"{name}: unexpected output {output!r}")
    if disk.read_bytes() != image:
        raise AssertionError(f"{name}: disk changed")
    if not quiet:
        print(f"PASS scenic: {name}")


def layout(template, slot, chain, payload):
    # Reuse scenic_fixture's geometry, volume label and short-name entry.
    # Start with empty tables so none of its original links survive.
    image = bytearray(len(template))
    image[:512] = template[:512]
    root = 129 * 512
    image[root:root+32] = template[root:root+32]
    offset = root + slot * 32
    for deleted in range(root+32, offset, 32):
        image[deleted] = 0xe5
    image[offset:offset+32] = template[root+32:root+64]
    pack_into("<HI", image, offset+26, chain[0], len(payload))
    for fat in (512, 65 * 512):
        image[fat:fat+4] = template[512:516]
        for cluster, link in zip(chain, chain[1:] + [0xffff]):
            pack_into("<H", image, fat + 2*cluster, link)
    for i, cluster in enumerate(chain):
        offset = (161 + cluster - 2) * 512
        # Non-text slack must not affect validation or show up in output.
        image[offset:offset+512] = payload[i*512:(i+1)*512].ljust(512, b"\xff")
    return image


@st.composite
def layouts(draw):
    length = draw(st.integers(1, 2048))
    n = (length + 511) // 512
    slots = draw(st.lists(st.integers(1, 511), min_size=2, max_size=2, unique=True))
    # Disjoint chains in the data area (sectors 161 through 16383).
    clusters = draw(st.lists(st.integers(2, 16224), min_size=2*n, max_size=2*n, unique=True))
    return length, draw(st.integers(0, 65535)), slots, clusters[:n], clusters[n:]


with TemporaryDirectory() as tmp:
    work = Path(tmp)
    subprocess.run(["sh", "rv64/kitchen.sh", work / "kitchen.bin"],
                   env={**os.environ, "MEOW_DISK": "1"}, check=True)
    subprocess.run(["./build.sh", work / "meow"], check=True)
    code = subprocess.check_output([work / "meow", "-a", "MEOW/scenic.masm"])
    (work / "scenic.meow").write_bytes(code)

    fixture = work / "fixture.img"
    expected = b"Hello from Curiosity!\n" + b"." * 489 + b"\nMochi took the scenic route.\n"
    for options, name in [([], "2 -> 4"), (["--relocated"], "263 -> 523")]:
        subprocess.run([sys.executable, "rv64/disk/scenic_fixture.py", fixture, *options], check=True)
        image = fixture.read_bytes()
        boot(name, image, expected)
        if not options:
            original = image

    # Move both the FAT and the data area. Use a single 65-sector FAT,
    # two reserved sectors and a 256-entry root. Read all four clusters,
    # including every supported character and a last byte other than LF.
    volume = bytearray(len(original))
    volume[:512] = original[:512]
    pack_into("<HBH", volume, 14, 2, 1, 256)
    pack_into("<H", volume, 22, 65)
    volume[2*512:3*512] = original[512:1024]
    volume[67*512:68*512] = original[129*512:130*512]
    data = (b"\n" + bytes(range(32, 127))) * 21 + b"~" * 32
    pack_into("<I", volume, 67*512 + 32 + 28, len(data))
    for i, (cluster, link) in enumerate([(2, 4), (4, 5), (5, 6), (6, 0xfff8)]):
        pack_into("<H", volume, 2*512 + 2*cluster, link)
        offset = (83 + cluster - 2) * 512
        volume[offset:offset+512] = data[i*512:(i+1)*512]
    boot("different BPB, 2048 bytes, no final LF", volume, data)

    # Corrupt one field at a time. Even a late error must not leak a prefix.
    bad = b"disk: invalid, unsupported or unreadable\n"
    missing = b"disk: HELLO.TXT not found\n"
    entry = 129*512 + 32
    for name, offset, patch, outcome in [
        ("no signature", 510, b"\0", bad),
        ("wrong cluster size", 13, b"\x02", bad),
        ("short FAT", 22, b"\x01", bad),
        ("capacity mismatch", 19, b"\x01", bad),
        ("deleted", entry, b"\xe5", missing),
        ("wrong extension", entry+10, b"X", missing),
        ("directory", entry+11, b"\x10", missing),
        ("too long", entry+28, b"\x01\x08", bad),
        ("short chain", 516, b"\xff\xff", bad),
        ("bad cluster", 516, b"\xf7\xff", bad),
        ("cycle", 520, b"\x02\0", bad),
        ("binary last byte", 163*512 + 28, b"\0", bad),
        ("below space", 163*512 + 28, b"\x1f", bad),
        ("DEL", 163*512 + 28, b"\x7f", bad),
    ]:
        image = bytearray(original)
        image[offset:offset+len(patch)] = patch
        boot(name, image, outcome)

    # Each example boots the same payload twice. Neither the directory slot
    # nor any physical cluster is shared between layouts. Pin a backwards
    # FAT-sector crossing and the final root slot even on short runs.
    @settings(max_examples=24, deadline=None, database=None, derandomize=True)
    @given(layouts())
    @example((513, 0, [15, 511], [2, 4], [256, 255]))
    @example((2048, 1, [16, 1], [16224, 2, 512, 5], [255, 256, 4, 511]))
    def same_file(case):
        length, seed, slots, first, second = case
        data = bytes(Random(seed).choices([10, *range(32, 127)], k=length))
        for slot, chain in zip(slots, (first, second)):
            name = f"{length} bytes, seed {seed}, slot {slot}, chain {chain}"
            boot(name, layout(original, slot, chain, data), data, quiet=True)

    same_file()
    print("PASS scenic: same bytes across generated FAT16 layouts")

    # One buffer, eight calls, no waits. Reject short and long names
    # before scanning. A last-byte miss must not poison a hit.
    # Check both stack balance (123) and all bytes, including NUL and FF.
    source = work / "lookup.masm"
    source.write_text("""adopt "fat16"
num 123
num 512
bytes
store 0
load 0
text "HELLO   TX"
call fat16.read
say
load 0
text "HELLO   TXT0"
call fat16.read
say
load 0
text "HELLO   TXZ"
call fat16.read
say
num 5
store 1
label again
load 0
text "HELLO   TXT"
call fat16.read
dup
say
store 2
load 1
num 1
sub
dup
store 1
unless output
jump again
label output
num 0
store 3
label next
load 3
load 2
lt
unless done
load 0
load 3
get
emit
load 3
num 1
add
store 3
jump next
label done
say
ret
""")
    (work / "lookup.meow").write_bytes(subprocess.check_output(
        [work / "meow", "-a", source, "MEOW/lib"]))

    def lookup(name, image, count, payload=b"", miss=-1):
        expected = (f"-2\n-2\n{miss}\n" + f"{count}\n"*5).encode() + payload + b"123\n"
        boot("fat16.read " + name, image, expected, recipe="lookup.meow")

    binary = bytes(range(256))*2
    lookup("last slot and cluster", layout(original, 511, [16224], binary), 512, binary)
    lookup("one byte", layout(original, 1, [256], b"A"), 1, b"A")
    lookup("513 bytes", layout(original, 1, [2, 4], b"B"*513), -3)
    image = layout(original, 1, [2], b"C")
    pack_into("<H", image, 516, 2)
    lookup("cycle", image, -2)
    pack_into("<HI", image, entry+26, 0, 0)
    lookup("empty", image, 0)
    pack_into("<I", image, entry+28, 0x80000000)
    lookup("high size bit", image, -3)
    image[entry+11] = 0x10
    lookup("directory", image, -1)
    image[510] = 0
    lookup("bad signature", image, -2, miss=-2)
