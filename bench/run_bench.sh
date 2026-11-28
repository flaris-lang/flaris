#!/usr/bin/env bash
# Integer-kernel benchmarks: recursive fib, sieve of Eratosthenes, Collatz.
# These are tight arithmetic and call-heavy loops with no library work, so they
# measure the VM dispatch loop itself rather than Flaris's C builtins - see
# run_bench_realworld.sh, run_bench_io.sh and run_bench_scenarios.sh for the
# rest of the picture.
#
# Writes a dated snapshot to results/ and then hands off to the other runners,
# which append their sections to the same file.
#
# Runtimes are discovered on PATH; override any of them by environment, e.g.
#   FLARISVM=../flarisvm LUA=~/src/lua-5.4.7/src/lua ./run_bench.sh
set -euo pipefail
cd "$(dirname "$0")"
BENCH_ROOT="$PWD"
source ./lib.sh

resolve_all_tools || exit 1
report_missing_tools

BENCH_TMP=$(mktemp -d "${TMPDIR:-/tmp}/flaris_bench.XXXXXX")
trap 'rm -rf "$BENCH_TMP"' EXIT

mkdir -p "$BENCH_ROOT/results"
REPORT="${BENCH_REPORT:-$BENCH_ROOT/results/$(date +%Y-%m-%d)-$(machine_slug).md}"

cd "$BENCH_ROOT/kernels"

# ── compile ──────────────────────────────────────────────────────────────────
if [[ -n "$CC" ]]; then
    log "Compiling C ($CC -O2)..."
    for b in fib sieve collatz tailcall; do
        "$CC" -O2 -o "bench_${b}_c" "bench_${b}.c" || warn "C: $b failed to build"
    done
fi
if [[ -n "$RUSTC" ]]; then
    log "Compiling Rust ($RUSTC -O)..."
    for b in fib sieve collatz tailcall; do
        "$RUSTC" -O -o "bench_${b}_rs" "bench_${b}.rs" \
            || warn "Rust: $b failed to build"
    done
fi
if [[ -n "$GO" ]]; then
    log "Compiling Go..."
    for b in fib sieve collatz tailcall; do
        "$GO" build -o "bench_${b}_go" "bench_${b}.go" || warn "Go: $b failed to build"
    done
fi
if [[ -n "$NIM" ]]; then
    log "Compiling Nim (-d:release --opt:speed -O3)..."
    for b in fib sieve collatz tailcall; do
        "$NIM" c -d:release --opt:speed --passC:"-O3" --hints:off --warnings:off \
            -o:"bench_${b}_nim" "bench_${b}.nim" >/dev/null 2>&1 \
            || warn "Nim: $b failed to build"
    done
fi
if [[ -n "$DOTNET" ]]; then
    # PublishAot=false keeps this lane on RyuJIT: SDK 10 file-based apps publish
    # native-AOT by default, which would measure a third AOT compiler rather
    # than the managed-JIT tier this lane exists to represent.
    log "Compiling C# (dotnet publish -c Release, RyuJIT)..."
    for b in fib sieve collatz tailcall; do
        "$DOTNET" publish "bench_${b}.cs" -c Release -o "csout_${b}" \
            -p:PublishAot=false >/dev/null 2>&1 \
            || warn "C#: $b failed to build"
    done
fi

if [[ -n "$ZIG" ]]; then
    log "Compiling Zig (-O ReleaseFast)..."
    for b in fib sieve collatz tailcall; do
        "$ZIG" build-exe -O ReleaseFast -femit-bin="bench_${b}_zig" "bench_${b}.zig" \
            || warn "Zig: $b failed to build"
    done
fi
if [[ -n "$SWIFTC" ]]; then
    log "Compiling Swift (swiftc -O)..."
    for b in fib sieve collatz tailcall; do
        "$SWIFTC" -O -o "bench_${b}_swift" "bench_${b}.swift" || warn "Swift: $b failed to build"
    done
fi
if [[ -n "$JAVAC" && -n "$JAVA" ]]; then
    log "Compiling Java (javac)..."
    for b in fib sieve collatz tailcall; do
        "$JAVAC" -d javaout "bench_${b}.java" || warn "Java: $b failed to build"
    done
fi

# ── run ──────────────────────────────────────────────────────────────────────
LANGS=(c rs go zig swift nim cs java py pypy rb rbj php phpj lua luajit luau luauc wren janet nut duk mpy rhai js node bun fls flsj)

# Tail-call elimination is a language/compiler property, not something every
# lane here has - a smaller, deliberately curated set rather than LANGS, so a
# language we didn't implement this for is simply never attempted (no bogus
# "failed" warning) instead of being conflated with one that crashed for the
# reason this benchmark exists to show.
TAILCALL_LANGS=(c rs go zig swift nim cs java py pypy lua luajit js node bun fls flsj)

run_lang() {  # run_lang <bench> <lang>
    local b="$1" l="$2" f
    case "$l" in
      c)      f=$(bin_path "bench_${b}_c");   [[ -n "$f" ]] && run_one "$b" c   "$f" ;;
      rs)     f=$(bin_path "bench_${b}_rs");  [[ -n "$f" ]] && run_one "$b" rs  "$f" ;;
      go)     f=$(bin_path "bench_${b}_go");  [[ -n "$f" ]] && run_one "$b" go  "$f" ;;
      nim)    f=$(bin_path "bench_${b}_nim"); [[ -n "$f" ]] && run_one "$b" nim "$f" ;;
      zig)    f=$(bin_path "bench_${b}_zig"); [[ -n "$f" ]] && run_one "$b" zig "$f" ;;
      swift)  f=$(bin_path "bench_${b}_swift"); [[ -n "$f" ]] && run_one "$b" swift "$f" ;;
      java)   [[ -f "javaout/bench_${b}.class" ]] && run_one "$b" java "$JAVA" -cp javaout "bench_${b}" ;;
      # A framework-dependent apphost needs its .dll and runtimeconfig beside
      # it, so this lane runs out of the publish directory rather than copying
      # the launcher up next to the other binaries.
      cs)     f=$(bin_path "csout_${b}/bench_${b}"); [[ -n "$f" ]] && run_one "$b" cs "$f" ;;
      py)     run_one "$b" py     "$PYTHON" "bench_${b}.py" ;;
      pypy)   run_one "$b" pypy   "$PYPY" "bench_${b}.py" ;;
      lua)    run_one "$b" lua    "$LUA"    "bench_${b}.lua" ;;
      luajit) f="bench_${b}.lua"; [[ -f "bench_${b}_jit.lua" ]] && f="bench_${b}_jit.lua"
              run_one "$b" luajit "$LUAJIT" "$f" ;;
      # Luau's two lanes mirror Flaris's own: the register VM alone, and the
      # same VM with native code generation switched on. -O2 in both, because
      # the CLI defaults to -O1 and nobody ships a game at -O1.
      luau)   run_one "$b" luau   "$LUAU" -O2 "bench_${b}.luau" ;;
      luauc)  run_one "$b" luauc  "$LUAU" -O2 --codegen "bench_${b}.luau" ;;
      # The embeddable peer group - small VMs a host links into its own
      # program, which is the category Flaris competes in.
      wren)   run_one "$b" wren   "$WREN"     "bench_${b}.wren" ;;
      janet)  run_one "$b" janet  "$JANET"    "bench_${b}.janet" ;;
      nut)    run_one "$b" nut    "$SQUIRREL" "bench_${b}.nut" ;;
      # Duktape is ES5.1, so it gets its own sources rather than the qjs ones.
      duk)    run_one "$b" duk    "$DUK"      "bench_${b}_duk.js" ;;
      # MicroPython's default heap is sized for a microcontroller; the sieve
      # needs 10 MB of bytearray, so the unix port has to be told.
      mpy)    run_one "$b" mpy    "$MICROPYTHON" -X heapsize=64M "bench_${b}_mpy.py" ;;
      # Rhai is the engine Rust programs usually embed; no tail-call port.
      rhai)   [[ -f "bench_${b}.rhai" ]] && run_one "$b" rhai "$RHAI" "bench_${b}.rhai" ;;
      rb)     run_one "$b" rb     "$RUBY" --yjit-disable "bench_${b}.rb" ;;
      rbj)    run_one "$b" rbj    "$RUBY" --yjit          "bench_${b}.rb" ;;
      php)    run_one "$b" php    "$PHP" -d opcache.enable_cli=0 "bench_${b}.php" ;;
      phpj)   run_one "$b" phpj   "$PHP" -d opcache.enable_cli=1 -d opcache.jit_buffer_size=64M \
                                        -d opcache.jit=tracing "bench_${b}.php" ;;
      js)     run_one "$b" js     "$QJS"    "bench_${b}.js" ;;
      node)   run_one "$b" node   "$NODE"   "bench_${b}_node.js" ;;
      bun)    run_one "$b" bun    "$BUN"    "bench_${b}_node.js" ;;
      # The JIT is on by default, so the plain-VM lane has to switch it OFF.
      fls)    run_one "$b" fls    "$FLARISVM" --strip --jit-disable "bench_${b}.fls" ;;
      flsj)   run_one "$b" flsj   "$FLARISVM" --strip "bench_${b}.fls" ;;
    esac
    return 0
}

log "Running fib(38)..."
for l in "${LANGS[@]}"; do run_lang fib "$l"; done
log "Running sieve(N=10M)..."
for l in "${LANGS[@]}"; do run_lang sieve "$l"; done
log "Running collatz(N=1M)..."
for l in "${LANGS[@]}"; do run_lang collatz "$l"; done
log "Running tailcall(depth=2,000,000)..."
for l in "${TAILCALL_LANGS[@]}"; do run_lang tailcall "$l"; done

log "Checking result consistency..."
for b in fib sieve collatz; do check_bench "$b" "${LANGS[@]}"; done
check_bench tailcall "${TAILCALL_LANGS[@]}"

# Mean of a language's three ×C ratios, as "<sortkey> <display>". A language
# with no usable ratio yields a key that sorts last instead of first.
kernel_avg() {   # kernel_avg <lang>
    awk -v a="$(ratio "$(get_ms fib "$1")" "$FIB_BASE")" \
        -v b="$(ratio "$(get_ms sieve "$1")" "$SIEVE_BASE")" \
        -v c="$(ratio "$(get_ms collatz "$1")" "$COLL_BASE")" 'BEGIN{
        n=0; sum=0
        gsub(/x$/,"",a); gsub(/x$/,"",b); gsub(/x$/,"",c)
        if(a!="N/A" && a+0>0){sum+=a+0; n++}
        if(b!="N/A" && b+0>0){sum+=b+0; n++}
        if(c!="N/A" && c+0>0){sum+=c+0; n++}
        if(n>0) printf "%.4f %.1fx", sum/n, sum/n; else printf "999999 N/A"
    }'
}

# ── report ───────────────────────────────────────────────────────────────────
FIB_BASE=$(get_ms fib c);     [[ "$FIB_BASE"  == "N/A" ]] && FIB_BASE=$(min_ms fib "${LANGS[@]}")
SIEVE_BASE=$(get_ms sieve c); [[ "$SIEVE_BASE" == "N/A" ]] && SIEVE_BASE=$(min_ms sieve "${LANGS[@]}")
COLL_BASE=$(get_ms collatz c);[[ "$COLL_BASE"  == "N/A" ]] && COLL_BASE=$(min_ms collatz "${LANGS[@]}")
TAILCALL_BASE=$(get_ms tailcall c); [[ "$TAILCALL_BASE" == "N/A" ]] && TAILCALL_BASE=$(min_ms tailcall "${TAILCALL_LANGS[@]}")

{
cat <<HEADER
# Flaris benchmark results

**Date:** $(date +%Y-%m-%d)
**Machine:** $(cpu_name), $(os_name) ($(uname -m))
**Flaris VM:** $(flaris_version)

Generated by \`bench/run_bench.sh\`. Every number is $(runs_phrase),
measured inside the program, so process startup is excluded. Lower is better.
Interpretation of these numbers lives in [../README.md](../README.md).

## Toolchain

| Language | Version | Mode |
| -------- | ------- | ---- |
| C | $(tool_version "$CC" --version) | -O2 |
| Rust | $(tool_version "$RUSTC" --version) | rustc -O |
| Go | $(tool_version "$GO" version) | go build |
| Nim | $(tool_version "$NIM" --version) | -d:release --opt:speed -O3 |
| Zig | $(tool_version "$ZIG" version) | -O ReleaseFast |
| Swift | $(tool_version "$SWIFTC" --version) | swiftc -O |
| C# | .NET SDK $(tool_version "$DOTNET" --version) | -c Release, RyuJIT (not AOT) |
| Java | $(tool_version "$JAVA" -version) | javac, HotSpot JIT |
| Python | $(tool_version "$PYTHON" --version) | CPython interpreted |
| PyPy | $(tool_version "$PYPY" -c 'import sys; print("PyPy %d.%d.%d, Python %d.%d" % (sys.pypy_version_info[:3] + sys.version_info[:2]))') | tracing JIT, same sources as Python |
| Lua | $(tool_version "$LUA" -v) | interpreted |
| LuaJIT | $(tool_version "$LUAJIT" -v) | tracing JIT |
| Luau | $(luau_version) | register VM, \`-O2\` |
| Luau (codegen) | $(luau_version) | \`-O2 --codegen\`, native code generation |
| Wren | $(tool_version "$WREN" --version) | embeddable VM |
| Janet | $(tool_version "$JANET" -v) | embeddable VM |
| Squirrel | $(tool_version "$SQUIRREL" -v) | embeddable VM |
| Duktape | $(duk_version) | embeddable VM, ES5.1 |
| MicroPython | $(tool_version "$MICROPYTHON" --version) | embedded-target VM, \`-X heapsize=64M\` |
| Rhai | $(rhai_version) | AST interpreter, the Rust embedding engine |
| Ruby | $(tool_version "$RUBY" --version) | CRuby; separate YJIT lane |
| PHP | $(tool_version "$PHP" --version) | Zend VM; separate tracing-JIT lane |
| Node | $(tool_version "$NODE" --version) | V8 |
| Bun | $(tool_version "$BUN" --version) | JavaScriptCore, same sources as Node |
| QuickJS | $(tool_version "$QJS" --help) | interpreted |
| Flaris | $(flaris_version) | bytecode VM (\`--strip\`) |

## Integer kernels

Pure arithmetic and control flow, no library calls. These measure the VM's
dispatch loop and JIT backend.

### 1. Recursive Fibonacci - \`fib(38)\` = 39,088,169

Roughly 126 M recursive calls. Measures function-call overhead and branch
prediction.

HEADER

emit_table fib "$FIB_BASE" "vs C" 0 "${LANGS[@]}"

cat <<'SIEVE'
### 2. Sieve of Eratosthenes - `N = 10,000,000`, 664,579 primes

Byte-array write-heavy inner loop. Tests memory bandwidth and array indexing
overhead. Each language uses its typed byte buffer (C `uint8_t*`, Nim
`seq[uint8]`, Rust `Vec<u8>`, Zig `[]u8`, Swift `[UInt8]`, C# and Java
`byte[]`, Python `bytearray`, JS `Uint8Array`, Rhai `blob`, Lua table,
Flaris `Buffer`).

SIEVE

emit_table sieve "$SIEVE_BASE" "vs C" 0 "${LANGS[@]}"

cat <<'COLLATZ'
### 3. Collatz total steps - `N = 1,000,000`

Sum of Collatz sequence lengths for n = 1…1 M, where each step is
`n = odd ? 3n+1 : n/2`. Data-dependent branching that cannot be vectorised.

COLLATZ

emit_table collatz "$COLL_BASE" "vs C" 0 "${LANGS[@]}"

cat <<'TAILCALL'
### 4. Tail-call elimination - self-recursive `tailsum(n, acc)`, depth 2,000,000

A tail call in tail position, summing 1..2,000,000 through 2 million recursive
calls with no other work per frame. This is not primarily a throughput test:
it is a test of whether a language/runtime can take this call shape without
growing its call stack at all, and the table below is as much about who is
*in* it as about the times.

A language without tail-call elimination is expected to exhaust its call
stack partway through and is silently absent from the table - the same
"never reported as a zero or a failure" convention this suite already uses
for a language that isn't installed. That absence is the finding for this
benchmark, not a harness bug. C, Rust, Nim (via their C/LLVM backend's
sibling-call optimization at this optimization level) and Lua/LuaJIT (which
specify proper tail calls in the language itself) are expected to complete
in well under a second; Go survives by growing its goroutine stack rather
than via tail-call elimination, which is a different mechanism reaching the
same result; C#, Java, Python and Node/V8 are expected to be absent, since
RyuJIT, HotSpot, CPython and V8 do not eliminate this call. Zig and Swift
complete through LLVM's sibling-call optimization, like C and Rust. Bun runs
the very file Node fails on and completes it: JavaScriptCore implements the
ES2015 proper tail calls that V8 never shipped. Flaris appears twice and is
expected to complete both ways: the JIT compiles a self-recursive tail call
to a native loop-back branch with no call instruction and no stack growth,
and the interpreter reuses the call frame for a tail call independently of
the JIT.

TAILCALL

emit_table tailcall "$TAILCALL_BASE" "vs C" 0 "${TAILCALL_LANGS[@]}"

cat <<'SUMMARY'
### Kernel summary

| Language | fib(38) | sieve(10M) | collatz(1M) | avg ×C |
| -------- | ------: | ---------: | ----------: | -----: |
SUMMARY

# Rows sorted by avg ×C so the summary reads as a ranking, like the
# per-benchmark tables above. The leading key is stripped after sorting;
# a language with no ratio at all sorts last rather than to the top.
for l in "${LANGS[@]}"; do
    f=$(get_ms fib "$l"); s=$(get_ms sieve "$l"); co=$(get_ms collatz "$l")
    [[ "$f" == "N/A" && "$s" == "N/A" && "$co" == "N/A" ]] && continue
    read -r key disp <<EOF
$(kernel_avg "$l")
EOF
    printf '%s\t| %s | %s ms | %s ms | %s ms | %s |\n' \
        "$key" "$(lang_name "$l")" "$f" "$s" "$co" "$disp"
done | sort -n | cut -f2-
echo ""
} > "$REPORT"

log "Kernel results written - $REPORT"

# ── console summary ──────────────────────────────────────────────────────────
echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  INTEGER KERNELS  (ms, lower is better)"
echo "═══════════════════════════════════════════════════════════"
printf "  %-12s %10s %12s %13s %8s\n" "Language" "fib(38)" "sieve(10M)" "collatz(1M)" "avg xC"
for l in "${LANGS[@]}"; do
    f=$(get_ms fib "$l"); s=$(get_ms sieve "$l"); co=$(get_ms collatz "$l")
    [[ "$f" == "N/A" && "$s" == "N/A" && "$co" == "N/A" ]] && continue
    read -r key disp <<EOF
$(kernel_avg "$l")
EOF
    printf "%s\t  %-12s %8s ms %9s ms %10s ms %8s\n" \
        "$key" "$(lang_name "$l")" "$f" "$s" "$co" "$disp"
done | sort -n | cut -f2-
echo "═══════════════════════════════════════════════════════════"

if [[ -n "$TIME_TOOL_MODE" ]]; then
    echo ""
    echo "  PEAK RSS  (MB, lower is better - includes runtime baseline)"
    printf "  %-12s %10s %12s %13s\n" "Language" "fib(38)" "sieve(10M)" "collatz(1M)"
    for l in "${LANGS[@]}"; do
        f=$(get_mb fib "$l"); s=$(get_mb sieve "$l"); co=$(get_mb collatz "$l")
        [[ "$f" == "N/A" && "$s" == "N/A" && "$co" == "N/A" ]] && continue
        printf "  %-12s %8s MB %9s MB %10s MB\n" "$(lang_name "$l")" "$f" "$s" "$co"
    done
    echo "═══════════════════════════════════════════════════════════"
fi

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  TAIL-CALL ELIMINATION  tailsum(2000000, 0)  (ms, absent = no TCO)"
echo "═══════════════════════════════════════════════════════════"
printf "  %-12s %10s\n" "Language" "time"
for l in "${TAILCALL_LANGS[@]}"; do
    t=$(get_ms tailcall "$l"); [[ "$t" == "N/A" ]] && continue
    printf '%s\t  %-12s %8s ms\n' "$t" "$(lang_name "$l")" "$t"
done | sort -n | cut -f2-
echo "═══════════════════════════════════════════════════════════"

# ── hand off to the other halves, appending to the same snapshot ─────────────
if [[ -x "$BENCH_ROOT/run_bench_realworld.sh" ]]; then
    echo ""
    BENCH_REPORT="$REPORT" BENCH_APPEND=1 "$BENCH_ROOT/run_bench_realworld.sh" \
        || warn "real-world benchmarks failed"
fi
if [[ -x "$BENCH_ROOT/run_bench_io.sh" ]]; then
    echo ""
    BENCH_REPORT="$REPORT" BENCH_APPEND=1 "$BENCH_ROOT/run_bench_io.sh" \
        || warn "I/O benchmarks failed"
fi
if [[ -x "$BENCH_ROOT/run_bench_scenarios.sh" ]]; then
    echo ""
    BENCH_REPORT="$REPORT" BENCH_APPEND=1 "$BENCH_ROOT/run_bench_scenarios.sh" \
        || warn "scenario benchmarks failed"
fi

cat >> "$REPORT" <<'METHOD'
## Methodology

- Times are wall-clock, measured inside the program with the language's own
  monotonic clock, so interpreter startup and input reading are never counted.
- Each figure is the median of several runs (`RUNS`, default 3).
- Every language must produce the same `result:` integer for a benchmark; the
  runner cross-checks them and warns on any disagreement.
- Flaris runs with `--strip` so debug metadata is not loaded, and appears twice:
  the plain bytecode VM (`--jit-disable`), and the default build with the native
  JIT backend enabled.
- Lua reports `os.clock()` (CPU time); everything else uses a wall clock. On an
  idle machine these agree for single-threaded work.
- Runtimes that are not installed are skipped and omitted from the tables
  rather than reported as zero.

### Reading the peak RSS column

Peak resident set size is measured from outside the process with `time(1)`, so
unlike the timings it **includes the runtime's own baseline** - interpreter,
JIT code cache, garbage-collector heap high-water mark and allocator arenas.
Two consequences worth keeping in mind:

- On the small integer kernels the figure is dominated by startup footprint,
  not by the benchmark. `fib` allocates essentially nothing, so that column is
  really "what does this runtime cost to have running at all".
- Runtimes with a tracing collector are measured at their heap high-water mark,
  which is a scheduling artefact as much as a workload property: a collector
  that runs less often looks worse here without being less efficient. Flaris
  uses reference counting over pre-allocated SLAB pools and has no tracing
  collector, so its figure tracks live data more directly than Go's or Node's.

The memory numbers are therefore best read within a row-group of similar
runtimes, and on the workloads that actually build a large object graph - the
JSON benchmark most of all - rather than as a single cross-language ranking.
METHOD

echo ""
log "Full snapshot - $REPORT"
