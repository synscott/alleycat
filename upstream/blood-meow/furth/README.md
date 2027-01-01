# Furth

A Forth for cats. 🦋 asked how long until somebody wrote

```forth
: purr  9 0 do meow loop ;
```

and compiled it down to MASM, then down to MEOW. It took about a minute. Syne
named it.

```sh
awk -f furth/furth.awk furth/purr.fs > purr.masm
./meow -a purr.masm > purr.meow
./meow purr.meow
```

That prints [purr.fs](purr.fs): 27 meows, in three-part harmony.

| Words | What they do |
| --- | --- |
| `: name … ;` | define a word, before its first use |
| `do … loop`, `i`, `j` | count from the top number up to the one under it, at most three deep |
| `if … else … then` | 0 is false, anything else is true |
| `begin … until` | repeat until the top is not 0 |
| `." text"` `.` `emit` `cr` | print text, a number and a space, a byte, a new line |
| `dup` `drop` `swap` `over` | the usual stack shuffling |
| `+` `-` `=` `<` | arithmetic, and comparisons that leave 1 or 0 |
| `\ …` `( … )` | comments |

Each word becomes a `call`, and a call gets its own locals, so loops in
different words never meet. True is 1 here, not Forth's -1. Like Forth's, a
`do` loop runs once before it checks, so equal ends don't mean zero turns. A word can't call itself yet.
There is no `quiet`.

Source is UTF-8. Numbers go up to what MASM can carry; the cat OS itself stops
at 2147483647 and refuses to load a program with anything bigger.
