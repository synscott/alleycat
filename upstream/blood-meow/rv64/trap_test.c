// Test-only program for rv64/test.sh: no MEOW instruction can raise a
// machine exception, so this stands in for julia() and executes `unimp`.
typedef unsigned long word;
word resolve(word label) { (void)label; return ~0UL; }
void julia(void) { __asm__ volatile ("unimp"); }
