# Furth: a small Forth that compiles to MASM. The name is Syne's.
# usage: awk -f furth/furth.awk furth/purr.fs > purr.masm
# Words: : ;  do loop i j  if else then  begin until  ." .  emit cr
#        dup drop swap over + - = <  \ and ( ) comments, and decimal numbers.
function die(why) { print "furth: line " NR ": " why > "/dev/stderr"; bad = 1; exit 1 }
function put(s) { if (word == "") top = top s "\n"; else defs = defs s "\n" }
function fresh() { return "furth_" ++labels }
# MASM operands are JSON: escape what JSON would, refuse what has no place here.
function text(s,    n) {
    gsub(/\\/, "&&", s) # awks disagree about a backslash in the replacement
    while (n = index(s, "\t")) s = substr(s, 1, n - 1) "\\t" substr(s, n + 1)
    if (s ~ /[[:cntrl:]]/) die("control character in text")
    put("text \"" s "\"\nshow")
}
function number(t) {
    sub(/^0+/, "", t)
    if (length(t) > 19 || (length(t) == 19 && (t "") > "9223372036854775807")) die("number too big")
    return "num " (t == "" ? 0 : t)
}
function open(kind, name) { kinds[++deep] = kind; names[deep] = name }
function shut(kind) { if (!deep || kinds[deep] != kind) die("no " kind " to finish"); return names[deep--] }
BEGIN {
    split(": ; do loop i j if else then begin until .\" ( \\", w, " ")
    for (n in w) grammar[w[n]] = 1
    op["dup"] = "dup"; op["drop"] = "drop"; op["+"] = "add"; op["-"] = "sub"
    op["="] = "eq"; op["<"] = "lt"; op["emit"] = "emit"
    op["."] = "show\ntext \" \"\nshow"; op["cr"] = "num 10\nemit"
    op["swap"] = "store 7\nstore 6\nload 7\nload 6"
    op["over"] = "store 7\nstore 6\nload 6\nload 7\nload 6"
}
{
    line = $0
    while (match(line, /[^ \t\r]+/)) {
        t = substr(line, RSTART, RLENGTH); line = substr(line, RSTART + RLENGTH)
        if (t == "\\") break
        if (t == "(" || t == ".\"") {
            end = index(line, t == "(" ? ")" : "\"")
            if (!end) die("unfinished " t)
            if (t != "(") text(substr(line, 2, end - 2))
            line = substr(line, end + 1)
        } else if (t == ":") {
            if (word != "" || deep) die(": inside something else")
            if (!match(line, /[^ \t\r]+/)) die(": needs a name")
            word = substr(line, RSTART, RLENGTH); line = substr(line, RSTART + RLENGTH)
            where = word ~ /^[a-z][a-z_0-9]*$/ && word !~ /^furth_/ ? word : fresh()
            if (word in known) die(word " is already a word")
            if (word in grammar) die(word " can't be renamed")
            put("\n# : " word "\nlabel " where)
        } else if (t == ";") {
            if (word == "" || deep) die("; without a finished :")
            put("ret"); known[word] = where; word = ""
        } else if (t == "do") {
            if (loops == 3) die("loops nest three deep")
            open("do", l = fresh())
            put("store " 2 * loops "\nstore " 2 * loops + 1 "\nlabel " l); loops++
        } else if (t == "loop") {
            l = shut("do"); loops--
            put("load " 2 * loops "\nnum 1\nadd\ndup\nstore " 2 * loops "\nload " 2 * loops + 1 "\neq\nunless " l)
        } else if (t == "i" || t == "j") {
            n = loops - (t == "i" ? 1 : 2)
            if (n < 0) die(t " outside its loop")
            put("load " 2 * n)
        } else if (t == "if") { open("if", l = fresh()); put("unless " l) }
        else if (t == "else") { l = shut("if"); open("if", m = fresh()); put("jump " m "\nlabel " l) }
        else if (t == "then") put("label " shut("if"))
        else if (t == "begin") { open("begin", l = fresh()); put("label " l) }
        else if (t == "until") put("unless " shut("begin"))
        else if (t in known) put("call " known[t])
        else if (t in op) put(op[t])
        else if (t ~ /^[0-9]+$/) put(number(t))
        else if (t ~ /^-[0-9]+$/) put("num 0\n" number(substr(t, 2)) "\nsub")
        else die("I don't know " t)
    }
}
END {
    if (bad) exit 1
    if (word != "" || deep) die("unfinished " (word != "" ? ": " word : kinds[deep]))
    printf "%sret\n%s", top, defs
}
