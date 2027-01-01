# Deglaze · Curiosity Fond reader

Save [index.html](index.html) as a raw file and open it in a browser with
BigInt support. No server, packages or network needed.

**Child crash** shows a historical [QEMU capture](child.fond) from
`83487a2` (before #22). The cartridge and AOT runs produced identical bytes.
The child underflowed its stack: slot 1 was current, slot 0 still held
the parent's 7, and both tracing PIDs were zero. This is a terminal panic,
not a recording of the supervisor recovering.

**Open capture** or **Paste** one serial capture (up to 1 MiB, LF or CRLF).
Keep the `!` before the [Fond header](../../REFERENCE.md) and the final
newline. Earlier kitchen chatter is ignored. An optional `@line:N` immediately
after the header reports a one-based source line, not a machine PC.

Deglaze stops at the first malformed pair. Even a well-formed prefix might
be cut short: there is no end marker. The dump has no generation, recovery
record or parent links. It cannot prove a restart or identify a later occupant.

Run `node --test tools/deglaze/test.mjs` from the repository root (Node 20+).
