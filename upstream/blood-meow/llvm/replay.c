// Native test host. The generated LLVM handles all control flow and arithmetic.
// Helpers own the event buffer, counts, histogram, and bounded PID map.
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <inttypes.h>

enum { LIMIT = 4096 };
typedef struct { uint64_t kind; int64_t pid; uint64_t ns; } Event;
typedef struct {
    uint64_t counts[6], buckets[5], emitted, lost, waiting;
    Event events[LIMIT];
    struct { int64_t pid; uint64_t ns; } marks[LIMIT];
} Trace;
static Trace trace;
extern int32_t purrf_probe(Trace *, uint64_t, int64_t, uint64_t);

void purrf_count(Trace *t, uint64_t kind) { t->counts[kind]++; }
void purrf_bucket(Trace *t, uint64_t ns) {
    size_t i = ns < 1000 ? 0 : ns < 10000 ? 1 : ns < 100000 ? 2 : ns < 1000000 ? 3 : 4;
    t->buckets[i]++;
}
void purrf_emit(Trace *t, uint64_t kind, int64_t pid, uint64_t ns) {
    if (t->emitted == LIMIT) { t->lost++; return; }
    t->events[t->emitted++] = (Event){kind, pid, ns};
}

int32_t purrf_mark(Trace *t, int64_t pid, uint64_t ns) {
    if (t->waiting == LIMIT) return -1;
    for (size_t i = 0; i < t->waiting; i++)
        if (t->marks[i].pid == pid) return -1;
    t->marks[t->waiting].pid = pid;
    t->marks[t->waiting++].ns = ns;
    return 0;
}
int32_t purrf_take(Trace *t, int64_t pid, uint64_t *out) {
    for (size_t i = 0; i < t->waiting; i++) {
        if (t->marks[i].pid != pid) continue;
        *out = t->marks[i].ns;
        t->marks[i] = t->marks[--t->waiting];
        return 0;
    }
    return -1;
}

static void faults(void) {
    memset(&trace, 0, sizeof trace);
    assert(purrf_probe(&trace, 1, 5, 0) == -1); // no enqueue
    memset(&trace, 0, sizeof trace);
    assert(purrf_probe(&trace, 0, 5, 5) == 1);
    assert(purrf_probe(&trace, 0, 5, 8) == -1); // duplicate
    memset(&trace, 0, sizeof trace);
    assert(purrf_probe(&trace, 0, 5, 10) == 1);
    assert(purrf_probe(&trace, 1, 5, 9) == -1); // unsigned subtraction underflow
    assert(trace.waiting == 0 && trace.buckets[4] == 0);
    memset(&trace, 0, sizeof trace);
    for (int i = 0; i < LIMIT; i++) assert(purrf_probe(&trace, 0, i, i) == 1);
    assert(purrf_probe(&trace, 0, LIMIT, LIMIT) == -1);
    assert(trace.waiting == LIMIT && trace.emitted == LIMIT && trace.lost == 1);
}

int main(int argc, char **argv) {
    const char *names[] = {"enqueue", "resume", "cancel", "yield", "fault", "done"};
    assert(argc == 2);
    int wait = !strcmp(argv[1], "wait");
    assert(wait || !strcmp(argv[1], "resume"));
    char name[16];
    int64_t pid;
    unsigned n = 0, matches = 0;
    while (scanf("%15s %" SCNd64, name, &pid) == 2) {
        size_t k = 0;
        while (k < 6 && strcmp(names[k], name)) k++;
        assert(k < 6);
        uint64_t now = ++n * 2000ULL; // synthetic 2 microsecond ticks
        int32_t rc = purrf_probe(&trace, k, pid, now);
        assert(rc == (wait || k == 1));
        matches += rc;
        if (wait) {
            assert(trace.emitted == n);
            Event e = trace.events[n - 1];
            assert(e.kind == k && e.pid == pid && e.ns == now);
        }
    }
    assert(feof(stdin) && n == 26 && matches == (wait ? 26 : 8));
    assert(trace.waiting == 0 && trace.lost == 0);
    if (wait) {
        const uint64_t counts[] = {9,8,1,5,1,2}, buckets[] = {0,3,5,0,0};
        assert(!memcmp(counts, trace.counts, sizeof counts));
        assert(!memcmp(buckets, trace.buckets, sizeof buckets));
        faults();
    } else assert(trace.emitted == 0);
    printf("%s: %u events, %u matches\n", argv[1], n, matches);
}
