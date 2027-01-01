# Compile a grammar of plain regular rules into one table, as Blood or as C.
# usage: awk -v lang=blood|c -f parser/grammar.awk parser/meow.grammar
# Rules are expanded where they are used, so one may not use itself.
function die(why) { print "grammar: " why > "/dev/stderr"; failed = 1; exit 1 }
function node() { return ++nodes }
function skip_to(from, to) { eps[from, ++neps[from]] = to }

# Recursive descent over the tokens of one rule. Each piece runs from node a to
# the node it returns.
function either(rule, a,    z, b) {
    z = node()
    for (;;) {
        b = node(); skip_to(a, b)
        skip_to(series(rule, b), z)
        if (tok[rule, at[rule, depth]] != "|") return z
        at[rule, depth]++
    }
}
function series(rule, a,    t) {
    for (;;) {
        t = tok[rule, at[rule, depth]]
        if (t == "" || t == "|" || t == ")") return a
        a = piece(rule, a)
    }
}
function piece(rule, a,    b, z, t, end) {
    b = node(); skip_to(a, b)
    t = tok[rule, at[rule, depth]++]
    if (t == "(") {
        end = either(rule, b)
        if (tok[rule, at[rule, depth]++] != ")") die("missing ) in " rule)
    } else if (t ~ /^[0-9]/) {
        end = node()
        edge[b] = t + 0; say[b] = t ~ /:/ ? substr(t, index(t, ":") + 1) : "-"
        goes[b] = end
        used[t + 0] = 1
    } else if (t in size) {
        if (t in open) die(t " uses itself")
        open[t] = 1; depth++
        at[t, depth] = 1
        end = either(t, b)
        if (at[t, depth] <= size[t]) die("stray " tok[t, at[t, depth]] " in " t)
        depth--; delete open[t]
    } else die("unknown " t " in " rule)
    t = tok[rule, at[rule, depth]]
    if (t != "?" && t != "*" && t != "+") return end
    at[rule, depth]++
    z = node()
    skip_to(end, z)
    if (t != "+") skip_to(b, z)
    if (t != "?") skip_to(end, b)
    return z
}

# The set of nodes reachable without reading, as a sorted key.
function closure(    i, n, k, j, key) {
    n = 0
    for (i in mark) stack[++n] = i
    while (n) {
        i = stack[n--]
        for (j = 1; j <= neps[i]; j++) {
            k = eps[i, j]
            if (!(k in mark)) { mark[k] = 1; stack[++n] = k }
        }
    }
    n = 0
    for (i in mark) if (i in edge || i == finish) list[++n] = i + 0
    for (i = 2; i <= n; i++) {
        k = list[i]
        for (j = i - 1; j && list[j] > k; j--) list[j + 1] = list[j]
        list[j + 1] = k
    }
    key = ""
    for (i = 1; i <= n; i++) key = key list[i] " "
    return key
}
function state(key) {
    if (!(key in number)) { number[key] = ++states; keys[states] = key }
    return number[key]
}
function digit64(n) { return substr(ABC, n + 1, 1) }

BEGIN { ABC = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-" }
/^[ \t]*(#|$)/ { next }
{
    name = $1
    if ($2 != "=" || name !~ /^[A-Za-z_][A-Za-z_0-9]*$/) die("line " NR ": want name = rule")
    rest = $0
    sub(/^[^=]*=/, "", rest)
    if (name in size) tok[name, ++size[name]] = "|"
    else size[name] = 0
    while (1) {
        sub(/^[ \t]+/, "", rest)
        if (rest == "") break
        if (match(rest, /^'[!-~]'(:[0-9A-Za-z])?/)) {
            t = index(ASCII33, substr(rest, 2, 1)) + 32 substr(rest, 4, RLENGTH - 3)
        } else if (match(rest, /^[0-9]+(:[0-9A-Za-z])?/)) {
            t = substr(rest, 1, RLENGTH)
            if (t + 0 > 127) die("line " NR ": not ASCII: " t)
        } else if (match(rest, /^[A-Za-z_][A-Za-z_0-9]*/) || match(rest, /^[()|?*+]/)) {
            t = substr(rest, 1, RLENGTH)
        } else die("line " NR ": cannot read " rest)
        tok[name, ++size[name]] = t
        rest = substr(rest, RLENGTH + 1)
    }
}
BEGIN { for (i = 33; i < 127; i++) ASCII33 = ASCII33 sprintf("%c", i) }
END {
    if (failed) exit 1
    if (lang != "blood" && lang != "c") die("want -v lang=blood or -v lang=c")
    if (!("file" in size)) die("no rule named file")
    begin = node(); depth = 1; at["file", 1] = 1; open["file"] = 1
    finish = either("file", begin)
    if (at["file", 1] <= size["file"]) die("stray " tok["file", at["file", 1]] " in file")

    split("", mark); mark[begin] = 1
    state(closure())
    for (s = 1; s <= states; s++) {
        n = split(keys[s], member, " ")
        for (c = 0; c < 128; c++) if (c in used) {
            split("", mark); heard = ""
            for (i = 1; i <= n; i++) {
                k = member[i]
                if (k == finish) { final[s] = 1; continue }
                if (edge[k] != c) continue
                if (heard != "" && heard != say[k])
                    die("byte " c " could mean " heard " or " say[k])
                heard = say[k]; mark[goes[k]] = 1
            }
            if (heard == "") continue
            to[s, c] = state(closure()); out[s, c] = heard
        }
    }

    # Merge states that no input can tell apart.
    for (s = 1; s <= states; s++) group[s] = s in final ? 1 : 2
    groups = 0
    for (;;) {
        split("", seen); n = 0
        for (s = 1; s <= states; s++) {
            key = group[s]
            for (c = 0; c < 128; c++) if (c in used)
                key = key " " ((s, c) in to ? group[to[s, c]] out[s, c] : ".")
            if (!(key in seen)) seen[key] = ++n
            next_group[s] = seen[key]
        }
        for (s = 1; s <= states; s++) group[s] = next_group[s]
        if (n == groups) break
        groups = n
    }
    if (groups > 4095) die("too many states")

    # State 0 refuses. Kind 0 is every byte the grammar never mentions.
    kinds = 1; bytes = ""
    for (c = 0; c < 128; c++) {
        if (c in used) { kind[c] = kinds; bytes = bytes digit64(kinds++) }
        else bytes = bytes "0"
    }
    if (kinds > 64) die("too many different bytes")
    for (s = 1; s <= states; s++) if (!(group[s] in shown)) {
        shown[group[s]] = 1
        line = "00-"
        for (c = 0; c < 128; c++) if (c in used) {
            t = (s, c) in to ? group[to[s, c]] : 0
            line = line digit64(int(t / 64)) digit64(t % 64) (t ? out[s, c] : "-")
        }
        row[group[s]] = line; ends[group[s]] = s in final ? "1" : "0"
    }
    accept = "0"; cells = ""
    for (i = 0; i < kinds; i++) cells = cells "00-"
    for (g = 1; g <= groups; g++) { accept = accept ends[g]; cells = cells "\n" row[g] }
    rows = split(cells, r, "\n")
    print "// Made by parser/grammar.awk from parser/meow.grammar. Edit the grammar."
    if (lang == "c") {
        print "enum { GRAMMAR_KINDS=" kinds " };"
        print "static const char grammar_bytes[]=\n    \"" bytes "\";"
        print "static const char grammar_accept[]=\n    \"" accept "\";"
        print "static const char grammar_cells[]="
        for (i = 1; i <= rows; i++) print "    \"" r[i] "\"" (i == rows ? ";" : "")
        print "static unsigned long grammar_digit(char c) {"
        print "    return c=='_' ? 62 : c=='-' ? 63 : c<='9' ? c-'0' : c<='Z' ? c-'A'+10 : c-'a'+36;"
        print "}"
    } else {
        print "priv fn grammar_kinds() -> i64 { " kinds " }"
        print "priv fn grammar_bytes() -> str { \"" bytes "\" }"
        print "priv fn grammar_accept() -> str { \"" accept "\" }"
        gsub(/\n/, "", cells)
        print "priv fn grammar_cells() -> str { \"" cells "\" }"
    }
}
