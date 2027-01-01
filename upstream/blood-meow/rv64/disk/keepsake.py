"""Boot twice to write and read 2026.TXT. Save the verified image to a new file."""
import argparse
import os
import subprocess
import sys
from pathlib import Path
from struct import pack_into
from tempfile import NamedTemporaryFile, TemporaryDirectory

NOTE = b"meow\\x00\\xffmeow 6c7a9a6ff7f9ae9451401559\n"
DATA = 161 * 512


def blank(work):
    # Borrow the scenic fixture's BPB, reserved FAT entries and volume label.
    # The sole file is a placeholder with nonzero slack to catch over-writes.
    template = work / "template.img"
    subprocess.run([sys.executable, "rv64/disk/scenic_fixture.py", template], check=True)
    source = template.read_bytes()
    image = bytearray(len(source))
    image[:512] = source[:512]
    for fat in (512, 65 * 512):
        image[fat:fat+4] = source[512:516]
        pack_into("<H", image, fat + 4, 0xffff)
    root = 129 * 512
    image[root:root+32] = source[root:root+32]
    pack_into("<11sB12xHHI", image, root+32, b"2026    TXT", 0x20, 0x21, 2, len(NOTE))
    image[DATA+len(NOTE):DATA+512] = b"\xa5" * (512-len(NOTE))
    return image


def boot(work, source, expected):
    recipe = subprocess.check_output([work / "meow", "-a", source])
    (work / "root.meow").write_bytes(recipe)
    output = subprocess.check_output([
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", "kitchen.bin", "-initrd", "root.meow",
        "-global", "virtio-mmio.force-legacy=false",
        "-drive", "file=test.img,format=raw,if=none,id=hd0",
        "-device", "virtio-blk-device,drive=hd0",
    ], cwd=work, stdin=subprocess.DEVNULL, timeout=10)
    if output != expected:
        raise AssertionError(f"{source}: unexpected output {output!r}")
    return output


def publish(dest, image):
    # A failed write must leave the destination free for a retry.
    tmp = NamedTemporaryFile(dir=dest.parent, delete=False)
    try:
        with tmp:
            if tmp.write(image) != len(image):
                raise OSError("short image write")
        os.link(tmp.name, dest)
    finally:
        os.unlink(tmp.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    dest = parser.parse_args().image
    if dest.exists() or dest.is_symlink():
        parser.error(f"refusing to overwrite {dest}")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        subprocess.run(["sh", "rv64/kitchen.sh", work / "kitchen.bin"],
                       env={**os.environ, "MEOW_DISK": "1"}, check=True)
        subprocess.run(["./build.sh", work / "meow"], check=True)
        disk = work / "test.img"
        expected = blank(work)
        disk.write_bytes(expected)
        boot(work, "MEOW/keepsake.masm", b"OK\n")
        expected[DATA:DATA+len(NOTE)] = NOTE
        if disk.read_bytes() != expected:
            raise AssertionError("writer changed the wrong bytes")
        print(f"PASS write: only the {len(NOTE)} bytes of 2026.TXT changed")
        reader = work / "reader.masm"
        source = Path("MEOW/scenic.masm").read_text()
        reader.write_text(source.replace("HELLO   TXT", "2026    TXT").replace("HELLO.TXT", "2026.TXT"))
        output = boot(work, reader, NOTE)
        result = disk.read_bytes()
        if result != expected:
            raise AssertionError("reader changed the disk")
        print("PASS cold read, unchanged disk:", output.decode("ascii").rstrip("\n"))
        publish(dest, result)


if __name__ == "__main__":
    main()
