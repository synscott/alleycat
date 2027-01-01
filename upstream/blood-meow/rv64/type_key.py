"""Send k during wake-on-key's second sys4. test.sh bounds the whole boot."""
import subprocess
import sys

with subprocess.Popen(["sh", "rv64/boot.sh", *sys.argv[1:]],
                      stdin=subprocess.PIPE, stdout=subprocess.PIPE) as guest:
    # The first sys4 polls at an expired deadline. The second arms the UART.
    # Strip only its cue; first3 still checks all answers and both idle pairs.
    for expected in (b"-1\n", b"@keywait\n"):
        line = guest.stdout.readline()
        if line != expected:
            guest.kill()
            raise SystemExit(f"wake-on-key: expected {expected!r}, got {line!r}")
        if line != b"@keywait\n":
            sys.stdout.buffer.write(line)
    guest.stdin.write(b"k")
    guest.stdin.flush()
    for line in guest.stdout:
        sys.stdout.buffer.write(line)
    sys.exit(guest.wait())
