"""File grants live in the archive. One shell and kernel, repacked only."""
from pathlib import Path
from struct import pack_into
import subprocess
import sys
from tempfile import TemporaryDirectory

import keepsake

HELLO = b"Hello, butterfly!\nhello done\n"
# No final newline, and a newline just past EOF in the same sector: reading
# one byte too many would count 3.
NOTES = b"a\nb\nc"


def disk(work):
    image = keepsake.blank(work)
    image[keepsake.DATA:keepsake.DATA+len(keepsake.NOTE)] = keepsake.NOTE
    image[keepsake.DATA+len(keepsake.NOTE)] = 10
    root = 129 * 512
    pack_into("<11sB12xHHI", image, root+64, b"NOTES   TXT", 0x20, 0x21, 3, len(NOTES))
    for fat in (512, 65 * 512):
        pack_into("<H", image, fat + 6, 0xffff)
    data = keepsake.DATA + 512
    image[data:data+512] = NOTES + b"\n" + b"\xa5" * (511 - len(NOTES))
    return image


def pack(work, *options, apps=("memories", "lines", "other")):
    entries = [f"{name}={work / (name if name != 'other' else 'lines')}.meow" for name in apps]
    subprocess.run([sys.executable, "tools/pack_archive.py", work / "boot",
                    f"shell={work / 'shell.meow'}", f"hello={work / 'hello.meow'}",
                    *entries, *options], check=True)


def boot(work, image, name, turns):
    (work / "test.img").write_bytes(image)
    keys = b"".join(command + b"\n" for command, _ in turns) + b"quit\n"
    out = subprocess.check_output([
        "qemu-system-riscv64", "-machine", "virt", "-smp", "1", "-m", "128M",
        "-bios", "none", "-display", "none", "-monitor", "none", "-serial", "stdio",
        "-nic", "none", "-kernel", "kitchen.bin", "-initrd", "boot",
        "-global", "virtio-mmio.force-legacy=false",
        "-drive", "file=test.img,format=raw,if=none,id=hd0",
        "-device", "virtio-blk-device,drive=hd0",
    ], cwd=work, timeout=30, input=keys)
    expected = b"the kitchen is warm. type help\n" + b"".join(
        b"curiosity> " + command + b"\n" + answer for command, answer in turns
    ) + b"curiosity> quit\ngoodnight!\n@clock:mtime:10000000\n"
    if not out.startswith(expected):
        raise SystemExit(f"{name}: expected {expected!r}, got {out!r}")
    if (work / "test.img").read_bytes() != image:
        raise SystemExit(f"{name}: a run changed the disk")
    print(f"PASS grants: {name}")


with TemporaryDirectory() as tmp:
    work = Path(tmp)
    subprocess.run(["sh", "rv64/disk/build_memories.sh", work], check=True)
    lines = subprocess.check_output([work / "meow", "-a", "tests/grants/lines.masm"])
    (work / "lines.meow").write_bytes(lines)
    image = disk(work)
    note = keepsake.NOTE

    pack(work, "--grant", "memories=2026.TXT", "--file-app", "lines", "--grant", "lines=notes.txt")
    boot(work, image, "each app gets its own file", [
        (b"run memories", note), (b"run lines", b"2\n"), (b"run hello", HELLO)])
    # Only the archive changes: the greeting and the count follow the files.
    pack(work, "--grant", "memories=NOTES.TXT", "--file-app", "lines", "--grant", "lines=2026.TXT")
    boot(work, image, "grants swapped by repacking", [
        (b"run memories", NOTES), (b"run lines", b"1\n"), (b"run hello", HELLO)])
    # Still a file app, but the grant is gone: refused, never a silent 0.
    pack(work, "--grant", "memories=2026.TXT", "--file-app", "lines")
    boot(work, image, "file app without a grant", [
        (b"run lines", b"refused -4\n"), (b"run memories", note), (b"run hello", HELLO)])
    # A grant to a missing file, and a refusal spoils nothing that follows.
    pack(work, "--grant", "memories=2026.TXT", "--grant", "lines=MISSING.TXT",
         "--file-app", "other")
    boot(work, image, "allowed, missing, allowed, no grant, allowed", [
        (b"run memories", note), (b"run lines", b"refused -1\n"),
        (b"run memories", note), (b"run other", b"refused -4\n"),
        (b"run memories", note), (b"spawn lines", b"try run lines\n"),
        (b"run hello", HELLO)])
    pack(work, "--grant", "memories=MISSING.TXT", "--file-app", "lines")
    boot(work, image, "memories names its own refusals", [
        (b"run memories", b"memories: file not found\n")])
    pack(work, "--file-app", "memories")
    boot(work, image, "memories without a grant", [
        (b"run memories", b"memories: no file granted\n")])

    # A refused file app that asks anyway: the transfer ends, her word and
    # the status leave the stack, and the next run is clean.
    for name, source in (("stray", "drop\nyield_value\nret\n"), ("plain", "yield_value\nret\n")):
        (work / f"{name}.masm").write_text(source)
        (work / f"{name}.meow").write_bytes(
            subprocess.check_output([work / "meow", "-a", work / f"{name}.masm"]))
    pack(work, "--grant", "stray=MISSING.TXT", apps=("stray",))
    boot(work, image, "refused app asks anyway", [
        (b"run stray", b"stray: transfer failed\n"), (b"run stray", b"stray: transfer failed\n"),
        (b"run hello", HELLO)])
    # A stock app gets plain resume, so asking is her own fault.
    pack(work, apps=("plain",))
    boot(work, image, "stock app asks for a file", [
        (b"run plain", b"plain crashed! plain:line 1 (sys20): value yield to a plain resume\n"
                       b"everyone else is fine. crash report 1\n"),
        (b"run hello", HELLO)])

    for bad in (["--grant", "nobody=2026.TXT"], ["--file-app", "nobody"],
                ["--grant", "lines=TOOLONGNAME.TXT"], ["--grant", "lines=A.TEXT"],
                ["--grant", "lines=BAD-NAME.TXT"], ["--grant", "lines="]):
        rc = subprocess.run([sys.executable, "tools/pack_archive.py", work / "bad",
                             f"shell={work / 'shell.meow'}", f"lines={work / 'lines.meow'}", *bad],
                            capture_output=True).returncode
        if rc != 2 or (work / "bad").exists():
            raise SystemExit(f"packer accepted {bad}")
    print("PASS grants: packer refuses unknown apps and bad 8.3 names")
