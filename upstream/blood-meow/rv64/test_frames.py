from check import check

prefix = b"boot\n@enqueue:recipe\n@0:1:0\n@1:1:"
ref = b"enqueue\t1\nresume\t1\n"
check(prefix + b"18446744073709551615\n", b"boot\n", ref)
for suffix in [b"26", b"2_6\n", b"18446744073709551616\n", b"-1\n",
               b"26\r\n", b"26\n\n", b"+26\n", b" 26\n", b"26\njunk"]:
    try:
        check(prefix + suffix, b"boot\n", ref)
    except ValueError:
        continue
    raise AssertionError(suffix)

for marker in (b"", b"@enqueue:recipe\n" * 2, b"@enqueue:unknown\n"):
    try:
        check(prefix.replace(b"@enqueue:recipe\n", marker) + b"1\n", b"boot\n", ref)
    except ValueError:
        continue
    raise AssertionError(marker)
