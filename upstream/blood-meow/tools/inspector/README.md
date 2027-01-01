# The cat inspector

Reads a cat before you let it in the house. It never runs the program.

```sh
./meow inspect FILE...
```

A cat may come in only if:

- every `jump`, `unless` and `call` goes forward, so it can't loop or recurse
- there is only one cat: no `fiber`, `resume` or `yield`
- it uses the 31 base instructions and no `sys` calls

It reads the whole program, including lines that would never run. So it turns away
some harmless cats. `nine-lives.meow` is one of them. Its loop always ends, but the
inspector pushes it off the table for chasing its own tail.

Coming in doesn't mean the cat is well behaved. It can still fail partway or print a lot.
It can't loop, but it can still take a very long time: calls that go forward can branch
until the VM's million-instruction limit stops the cat.

## The rehearsal

```sh
./meow rehearse FILE...
```

Runs each program once, with nobody watching, and drops everything it prints. A cat passes
if it reaches the end without failing and within the VM's limits. So `nine-lives.meow`
passes, and so does Julia with all her cats.

One run is enough because `sys` calls are refused first, except `sys5` to `sys7`, which only
label a trace, and the deterministic workload instructions `emit`, `lt` and `bytes`. Without the others a program has no input and no clock, so it does the same
thing every time.

A cat that runs out of lives may have been about to finish. The rehearsal only says that it
didn't finish within the limits: a million instructions, and 64 million values or bytes
walked by printing, comparing and searching.

The verdict is for the hosted VM only. The RV64 kitchen has much less room, so a cat that
passes here can still panic there.

## Exit status

0 if every cat passed, 1 if any was pushed off the table, and 2 if a
file couldn't be read. The probes have their own verifier; see the main README.
