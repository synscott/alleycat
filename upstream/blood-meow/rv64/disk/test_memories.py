"""Run the same disk shell against FAT16 fixtures, then check the worker protocol."""
from pathlib import Path
from struct import pack_into
import subprocess
import sys
from tempfile import TemporaryDirectory

import keepsake


def boot(work, name, image, answer, *, runs=1):
    args = [
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", "kitchen.bin", "-initrd", "boot",
        "-global", "virtio-mmio.force-legacy=false",
    ]
    if image is not None:
        disk = work / "test.img"
        disk.write_bytes(image)
        args += ["-drive", "file=test.img,format=raw,if=none,id=hd0",
                 "-device", "virtio-blk-device,drive=hd0"]
    # Repeated commands share one boot and one root buffer.
    keys = b"run memories\n" * runs + b"spawn memories\nrun hello\nquit\n"
    out = subprocess.check_output(args, cwd=work, timeout=30, input=keys)
    turn = b"curiosity> run memories\n" + answer
    expected = (b"the kitchen is warm. type help\n" + turn * runs
                + b"curiosity> spawn memories\ntry run memories\n"
                + b"curiosity> run hello\nHello, butterfly!\nhello done\n"
                  b"curiosity> quit\ngoodnight!\n")
    # Compare raw bytes up to the clock trace, including the very next prompt.
    if not out.startswith(expected + b"@clock:mtime:10000000\n"):
        raise SystemExit(f"{name}: expected {expected!r} before trace, got {out!r}")
    if image is not None and disk.read_bytes() != image:
        raise SystemExit(f"{name}: run memories changed the disk")
    print(f"PASS memories: {name} ×{runs}, spawn refused, then run hello")


ROOT = 129 * 512
ENTRY = ROOT + 32
LAST = 16384 - 161 + 1  # cluster 2 starts at sector 161


def relocated(original, note):
    # Move the entry into the second root sector. Keep the original 42 bytes
    # as a decoy in the now-free cluster 2 and poison the new sector's slack.
    disk = original.copy()
    dest = ROOT + 18 * 32
    disk[dest:dest+32] = disk[ENTRY:ENTRY+32]
    for offset in range(ENTRY, dest, 32):
        disk[offset] = 0xe5
    pack_into("<HI", disk, dest+26, LAST, len(note))
    for fat in (512, 65 * 512):
        pack_into("<H", disk, fat+4, 0)
        pack_into("<H", disk, fat+2*LAST, 0xffff)
    disk[-512:] = note.ljust(512, b"\xa5")
    return disk


def worker(work, recipe, *, granted=True):
    # Keep the production shell and kernel, replace just the worker.
    source = work / "worker.masm"
    source.write_text(recipe)
    child = work / "worker.meow"
    with child.open("wb") as out:
        subprocess.run([work / "meow", "-a", source], stdout=out, check=True)
    grant = ["--grant", "memories=2026.TXT"] if granted else ["--file-app", "memories"]
    subprocess.run([sys.executable, "tools/pack_archive.py", work / "boot",
                    f"shell={work / 'shell.meow'}", f"hello={work / 'hello.meow'}",
                    f"memories={child}", *grant], check=True)


with TemporaryDirectory() as tmp:
    work = Path(tmp)
    subprocess.run(["sh", "rv64/disk/build_memories.sh", work], check=True)
    # Let the real MEOW writer create the first keepsake. The shell, worker
    # and kernel stay identical across every disk below.
    disk = work / "test.img"
    original = keepsake.blank(work)
    disk.write_bytes(original)
    keepsake.boot(work, "MEOW/keepsake.masm", b"OK\n")
    original[keepsake.DATA:keepsake.DATA+42] = keepsake.NOTE
    if disk.read_bytes() != original:
        raise AssertionError("keepsake writer changed the wrong bytes")
    boot(work, "original", original, keepsake.NOTE, runs=6)
    note = keepsake.NOTE[:-1] + b"!\n"
    moved = relocated(original, note)
    boot(work, "last cluster", moved, note, runs=6)

    full = bytes(range(256)) * 2
    boot(work, "512 bytes", relocated(original, full), full)
    # A valid two-cluster chain. Size, not a broken link, must rule it out.
    longer = original.copy()
    pack_into("<I", longer, ENTRY+28, 513)
    for fat in (512, 65 * 512):
        pack_into("<HH", longer, fat+4, 3, 0xffff)
    longer[keepsake.DATA:keepsake.DATA+513] = full + b"!"
    boot(work, "513 bytes", longer, b"memories: file too large\n")

    missing = original.copy()
    missing[ENTRY:ENTRY+11] = b"2025    TXT"
    boot(work, "missing", missing, b"memories: file not found\n")
    empty = original.copy()
    pack_into("<HI", empty, ENTRY+26, 0, 0)
    for fat in (512, 65 * 512):
        pack_into("<H", empty, fat+4, 0)
    boot(work, "empty", empty, b"")
    error = b"memories: disk read failed\n"
    broken = original.copy()
    pack_into("<H", broken, ENTRY+26, LAST+1)
    boot(work, "outside volume", broken, error)
    boot(work, "no disk", None, error)

    # See the supplied length and the size of the buffer the worker gets,
    # not just how many bytes it chooses to print.
    worker(work, "drop\ndup\nsay\nyield_value\nsize\nsay\nret\n")
    boot(work, "worker sees exactly 43 bytes", moved, b"43\n43\n")
    worker(work, "yield\nret\n")
    boot(work, "plain yield", moved, b"memories: transfer failed\n", runs=8)
    # Asking for the whole sector must not expose the bytes past EOF.
    worker(work, "drop\ndrop\nnum 512\nyield_value\nsize\nsay\nret\n")
    boot(work, "oversized request", moved, b"memories: transfer failed\n")
    # More than 32 requests catch a leaked stack word. Clean up both the
    # yielded word and the child, and let the shell handle another command.
    worker(work, "drop\ndup\nyield_value\ndrop\nyield_value\nret\n")
    boot(work, "second request", moved, b"memories: transfer failed\n", runs=33)

    # Root just read the last sector. Even a worker with a full-size copy
    # cannot repeat that read. This checks the kitchen, not hardware isolation.
    worker(work, "drop\nyield_value\nnum 16383\nread_sector\nsay\nret\n")
    boot(work, "disk stays with root", relocated(original, full),
         b"memories crashed! memories:line 4 (sys230): only the root may use this instruction\n"
         b"everyone else is fine. crash report 1\n")

    # Reuse the memories slot with an independently built file app.
    lines = subprocess.check_output([sys.executable, "MEOW/lines.py"], text=True)
    worker(work, lines)
    boot(work, "lines empty", empty, b"0\n")
    boot(work, "lines missing", missing, b"-1\n")
    boot(work, "lines no disk", None, b"-2\n")
    boot(work, "lines too large", longer, b"-3\n")
    boot(work, "lines short", moved, b"1\n")
    # The long tail at 511 bytes costs more instructions than a full sector.
    boot(work, "lines longest tail", relocated(original, b"\n" * 511), b"511\n")
    boot(work, "lines full sector", relocated(original, full), b"2\n")
    worker(work, lines, granted=False)
    boot(work, "lines no grant", original, b"-4\n")
