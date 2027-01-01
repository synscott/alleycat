# Hairball

From the repository root:

```sh
./meow lint hairball/hairball.meow MEOW/julia.meow
./meow lint hairball/hairball.meow hairball/hairball.meow
./meow lint hairball/hairball.meow hairball/bad.meow
```

The first two are silent. The third prints
`line 4: HB001: yield on the root fiber does not suspend` and exits 1.
Lines refer to the target .meow file, not comments stripped by the assembler.

Only the **policy** executes; use a trusted policy. Blood parses the target
without running it. A generated prelude supplies integer vectors indexed by
instruction PC: globals 10 (opcode), 11 (resolved label PC for jumps, branches
and calls), and 12 (one-based source line).

The MEOW policy walks reverse edges from returns, so even recursive calls
only gain fallthrough if their callee might return. Then it walks forward
from the root, reporting each reachable yield once. A fiber entry is not an
edge from its creator; a direct jump or call to that same entry still counts.
Both arms of `unless` count, without predicting stack values. The rule targets
ordinary workloads, not system probes. Except for explicit `fail`, it does
not model faults, unsupported opcodes or resource exhaustion. A warning
therefore describes a possible control-flow path, not proof of execution.

For parsed inputs: 0 for no diagnostics, 1 for diagnostics, 2 for a policy
fault or limit. The adapter caps the target at 4,096 instructions and the
policy including setup at 2,000,000 VM steps. These are not parser byte limits.
