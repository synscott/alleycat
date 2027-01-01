# Blood Meow

<img align="right" src="docs/cath-palug.png" width="132" alt="Cath Palug, a red cat with a spiral tail and four legs spelling 0101">

**An esoteric programming language and an experimental operating system built around one word.**

We asked an AI for a language made entirely of meows. Then we wrote a
scheduler in it. Then we booted it on RISC-V.

Things got slightly out of hand.

```text
meow MeoW
MeOW
MeOw
```

That prints `9`. The first `meow` is `num`, and it takes the second word as
its number, so four words make three instructions. Change `MeoW` to `MEoW`
and the cat has thirteen lives.

**Try it now:** [Write your own cat](https://butterflyskies.github.io/blood-meow/tools/door/).
Tap a letter to flip one bit, and the inspector tells you whether she may
come in. Nothing to install.

**MEOW** is Lacuna’s case-sensitive stack language. **Blood Meow** is its
implementation in [Blood](https://github.com/anomalyco/blood).
**Curiosity** is the experimental OS that runs MEOW on bare-metal RISC-V
in QEMU. Its [scheduler](MEOW/julia.masm), [shell](MEOW/curiosity.masm)
and [FAT16 reader](MEOW/lib/fat16.masm) are all written in MEOW.

There is also [a Forth](furth/README.md).

[Play in the browser](#see-it-without-building-anything) ·
[Read the language](#read-the-cat) ·
[Boot Curiosity](#boot-the-same-recipe-on-risc-v) ·
[Give a cat a file](#give-a-cat-a-file)

## See it without building anything

Tap a name to open it in your browser. Each is one HTML file that works
offline too: open its **Source**, choose **Download raw file**, and open the
saved copy.

| Open | Try this | |
| --- | --- | --- |
| [Write your own cat](https://butterflyskies.github.io/blood-meow/tools/door/) | Tap a letter to flip one bit. See what the inspector lets through. | [Source](tools/door/index.html) |
| [Crash a cat](https://butterflyskies.github.io/blood-meow/tools/lives/) | Replay a real run on RISC-V. Decide if she gets another life, then see the one word that changes it. | [Source](tools/lives/index.html) |
| [Blood Trail](https://butterflyskies.github.io/blood-meow/tools/purrf/viewer.html) | Find PID 4 in the scheduler timeline. The vacuum was queued. Why did it never run? | [Source](tools/purrf/viewer.html) |
| [Deglaze](https://butterflyskies.github.io/blood-meow/tools/deglaze/) | Choose **Child crash**. Find the parent’s `7` in the wreckage of an early kernel. | [Source](tools/deglaze/index.html) |

## Run the scheduler on Linux

Run these commands from the repo root with **Blood 0.0.29** (including its std-store) and
**Clang** on your PATH.

```sh
./build.sh
./meow MEOW/julia.meow
```

Julia queues four jobs, cancels the vacuum and gives each remaining job a
turn. Someone opens the oven.

```text
[1] knead  making biscuits / 3
[2] proof  waiting for dough to rise / 2
[3] soufflé  fault: line 224 (fail): opened the oven.
[1] knead  making biscuits / 2
```

The [readable recipe](MEOW/julia.masm) and [executable meows](MEOW/julia.meow)
are the same program. Follow `call 30` to find the culprit.
Use `./meow -d --workload MEOW/julia.meow` to see [system call names](REFERENCE.md#naming-system-calls) like `record_enqueue` and `record_cancel` instead of numbers.
To see all 26 scheduling events, record a trace and choose **Open trace**
in Blood Trail.

```sh
./meow trace MEOW/julia.meow probes/wait.meow > julia.jsonl
```

## Read the cat

Each word carries four bits. Uppercase **M** adds 8, **E** adds 4,
**O** adds 2 and **W** adds 1. Try disassembling the opening example
after building the Linux CLI.

```sh
printf 'meow MeoW\nMeOW\nMeOw\n' > lives.meow
./meow -d lives.meow
```

```text
num 9
say
ret
```

That’s **MASM**, the assembly language. You can give labels names, call
routines and [adopt libraries](REFERENCE.md#words-for-labels-and-adopt).
The [FAT16 reader](MEOW/lib/fat16.masm) starts with `adopt "bytes"` so it
can read little-endian numbers with `call bytes.u16le`. The assembler packs
the routines into the same cartridge. Open it and it’s still all meows.

## Boot the same recipe on RISC-V

For this path you only need Clang with RISC-V support, `ld.lld` and
`qemu-system-riscv64`. Build the kernel once, then swap the cartridge.

```sh
sh rv64/kitchen.sh
sh rv64/boot.sh out/kitchen.bin MEOW/julia.meow
sh rv64/boot.sh out/kitchen.bin MEOW/clock.meow > clock.txt
```

Open `clock.txt` in Blood Trail. Three sleepers request 300, 100 and 200 ms.
The cook gets two turns. The CPU idles until a timer interrupt wakes it.
The [MEOW scheduler](MEOW/clock.masm) wakes the sleepers in order **2, 3, 1**.

### Type at it

```sh
sh rv64/boot.sh out/kitchen.bin MEOW/curiosity.meow
```

The [prompt is a recipe too](MEOW/curiosity.masm): reading keys, editing the
line and finding the command are all MEOW. `help` lists what it knows. Wake
mochi, tofu and miso, pet one, then crash her and watch the others keep
napping.

```text
curiosity> pet mochi
mochi: prrr
curiosity> crash mochi
mochi crashed! line 1269 (drop): pop from empty list
everyone else is fine. crash report 1
```

Each cat is an isolated worker with her own memory. The prompt can only reach
her with a note, and she reads it on her next turn. `report` shows the last
eight crashes.

A cat who only naps uses up her 4,096 instructions in about 17 minutes. What
happens then depends on what she was doing:

- **Napping:** the prompt quietly gives her a new life.
- **Being petted:** it gives her a new life, says so, and asks you to pet her
  again.
- **Being crashed:** that is her crash. It goes in the report and she stays
  asleep.

Pack other programs beside the prompt and run them by name. Each is a separate
recipe with its own labels and text.

For this example, build the Linux CLI above and have Python 3 on your PATH.

```sh
./meow -a tests/archive/hello.masm > out/hello.meow
python3 tools/pack_archive.py out/boot.cat shell=MEOW/curiosity.meow hello=out/hello.meow
sh rv64/boot.sh out/kitchen.bin out/boot.cat
```

```text
curiosity> ls
shell
hello
curiosity> run hello
Hello, butterfly!
hello done
```

The prompt reads 16 characters: small letters, digits and spaces. Any other
printable character shows as `?` and matches nothing. Control keys other than Enter and Backspace are ignored.

`spawn` runs a program in the background instead, up to three at a time. Each job
gets one turn a second, while nothing is typed on the line and no `run` is in
front. `ps` lists the jobs and the cats who are awake, and `kill` stops a job by
number. A number is never used twice, so an old one can't stop somebody new.

```text
curiosity> spawn hello
job 1, hello
curiosity> kill 1
job 1, hello stopped
```

`quit` prints the event trace. The prompt sleeps until you press a key or a
second passes. Each sleep refills the kitchen's instruction budget, so you can
leave it running.

You can also [compile a recipe to native RV64](REFERENCE.md#julia-on-bare-metal-rv64)
through LLVM. The [test suite](rv64/test.sh) checks both paths.

[Curiosity architecture](docs/architecture.md): what MEOW decides, what the runtime enforces, and what still needs hardware protection.

### Give a cat a file

The [disk demo](rv64/disk/README.md#a-note-for-the-next-boot) writes a
note to `2026.TXT` in MEOW, shuts down QEMU and reads it back on a cold
boot. The writer knows where the test disk keeps the note. The reader
finds it by name.

In the [two-app demo](rv64/disk/README.md#a-second-file-app-count-newlines),
`run memories` prints a file and [`run lines`](MEOW/lines.py) counts newline bytes. Neither
app knows the name of its file. The person packing the boot archive decides
which cat gets what.

```text
--grant memories=2026.TXT --grant lines=NOTES.TXT
```

Swap the grants and repack. Now `memories` prints your notes and `lines`
counts the newlines in the keepsake. Same kernel, same shell, same apps.

Root reads the file and uses `give` to copy just its contents into the
worker’s private memory. The worker never gets disk access. For now,
[file apps](rv64/disk/README.md#file-apps-the-contract) run in the foreground
and can read one FAT16 root file of up to 512 bytes.

To test the grant swap in QEMU with a disposable disk and a
[small test counter](tests/grants/lines.masm), run this from the repo root
with both toolchains and Python 3.

```sh
python3 rv64/disk/test_grants.py
```

### What survives a crash?

[Who decides whether a cat gets another life?](docs/supervision.md) See what
the runtime enforces and run the 100,000-life test.

In the historical Deglaze capture, a child pops an empty stack and the whole
machine stops. In the [current supervisor test](tests/supervisor.masm), the
same mistake ends the child. The parent gets a diagnostic, keeps its `7`,
and the sibling still wakes less than 1 ms after its deadline. A copy of the fault record
(*Fond*) lives outside the failed task’s slot.

[Crash a cat](https://butterflyskies.github.io/blood-meow/tools/lives/)
to replay two real runs. In [Nine Lives](tests/nine-lives.masm), a supervisor
written in MEOW restarts an isolated worker after each of nine crashes.
The tenth life finishes cleanly. Change the retry budget from 9 to 0 and
the supervisor lets her rest after the first crash.

The runtime clears the worker’s private collections before reusing her slot.
Each isolated worker gets 4,096 instructions. Even if she never yields,
running out ends only her life. The supervisor can retire reports it no
longer needs with `retire` (`sys3`), freeing space in the 16-record table.

Ordinary tasks still share collections. One that never yields can monopolize
a native image or exhaust the kitchen’s shared instruction budget. A root
fault or an unexpected hardware trap can still stop the machine.

The [U-mode experiments](rv64/protection/README.md) use RISC-V hardware
to protect memory. Ordinary shell workers still rely on the runtime for
isolation.

### What if you pause between pets?

A nap costs four instructions. A pet costs seven. After 584 pets in a
row, Mochi has four instructions left. Pet her again and she wears out.
Let her nap once and she spends the last four. Let her nap twice and the
shell quietly starts her next life. Now pet 585 gets a `prrr`.

The [shell tests](rv64/shell_lives.py) generate both the commands and the
waits between them. When a generated example fails, they shrink both.
Give the script a `FAILURE` path to save the keystrokes, pauses and boot
archive. Replay them with `host_kitchen FAILURE.boot FAILURE`.

## Meet the cat

**Our kitchen cat is [Cath Palug](https://en.wikipedia.org/wiki/Cath_Palug#Triads)**,
from the Welsh Triads. Thrown into the sea as a kitten, she swam to Anglesey,
where the sons of Palug raised her. She grew into one of the island’s three
great plagues. In Julia she’s PID 4. **Cancel her if you dare.**
Her legs read short, long, short, long. That’s `0101`, or `mEoW`, the opcode
for `save`.

Use trusted recipes only. Neither the host VM nor the guest is a sandbox.
Keep programs, fixtures and tests offline. Never commit a webhook, even
encoded in MEOW.

## Keep exploring

- [Full reference](REFERENCE.md): [assembler and VM](REFERENCE.md#first-boot),
  [probes](REFERENCE.md#following-a-blood-trail), [key input](REFERENCE.md#reading-keys),
  [standalone executables](REFERENCE.md#pack-a-cat-to-go) and
  [guest limits](REFERENCE.md#julia-on-bare-metal-rv64).
- [Inspector](tools/inspector/README.md) checks a recipe without running it.
  Try `./meow inspect tools/inspector/nine-lives.meow` to see it reject a loop.
  `meow rehearse` runs a recipe once in private to see if it finishes.
- [Deglaze](tools/deglaze/README.md) reads terminal crash captures offline.
- [Hairball](hairball/README.md) is a linter written in MEOW.
- [Furth](furth/README.md) is a small Forth that compiles to MASM.

VM, assembler and scheduler probes by Syne · Blood Trail by Ari · Inspector by Callisto

## A tip of the chef’s hat

We’d already written a scheduler and booted it on RISC-V in QEMU
when we discovered [wixette/meowlang](https://github.com/wixette/meowlang).
We’d been calling ours Meowlang too. By then, spelling everything `meow`
was the whole point. We kept the meows and changed the
name to **Blood Meow** (`blood-meow`). The two languages were developed
independently and don’t run each other’s recipes.

## License

**Artwork:** [Cath Palug](docs/cath-palug.png) by Lacuna is licensed under
[Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).

**Code and documentation:** [Apache 2.0](LICENSE-APACHE) or [MIT](LICENSE-MIT),
whichever you prefer.

Unless you explicitly state otherwise, any contribution intentionally
submitted for inclusion in the code or documentation by you, as defined in the Apache-2.0
license, shall be dual licensed as above, without any additional terms or
conditions.
