#!/usr/bin/env bash
# run_bench_libs.sh [name...] - one realistic operation per library (bench/libs/*.fls), timed with the
# JIT and interpreted, plus the hot functions the JIT refused. Flaris only: this finds slow library and
# VM paths, it is not a cross-language comparison.
#
# Each workload warms up once, then prints "<name> <best of 5, ms> <checksum>". The two modes must agree
# on the checksum; a disagreement is a VM bug and is flagged. INTERP=0 skips the interpreted run.
set -euo pipefail
cd "$(dirname "$0")/.."   # the repo root: some workloads read test fixtures by relative path
export LC_ALL=C
VM="${FLARISVM:-flarisvm}"
LIBS="$PWD/libs"
TMP="$(mktemp -d "${TMPDIR:-/tmp}/flaris_bench_libs.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

files=()
if [[ $# -gt 0 ]]; then for n in "$@"; do files+=("bench/libs/$n.fls"); done; else files=(bench/libs/*.fls); fi

printf '| %-14s | %10s | %10s | %7s | %s |\n' workload "JIT ms" "interp ms" ratio "JIT refused"
printf '|%s|%s|%s|%s|%s|\n' "----------------" "-----------:" "-----------:" "--------:" "---"
for f in "${files[@]}"; do
    name="$(basename "$f" .fls)"
    path="$PWD/$f"
    jit="$(FLARIS_NATIVE_TRACE=1 "$VM" --libs="$LIBS" "$path" 2>"$TMP/trace" | tail -1)" || jit="$name FAILED -"
    refused="$(grep '^\[native\]' "$TMP/trace" | grep -v ': compiled' | sed 's/^\[native\] //; s/:.*//' | sort -u | tr '\n' ' ' || true)"
    int="- - -"
    if [[ "${INTERP:-1}" != 0 ]]; then
        int="$("$VM" --jit-disable --libs="$LIBS" "$path" 2>/dev/null | tail -1)" || int="$name FAILED -"
    fi
    read -r _ jms jcheck <<<"$jit"
    read -r _ ims icheck <<<"$int"
    ratio="-"
    if [[ "$jms" =~ ^[0-9.]+$ && "$ims" =~ ^[0-9.]+$ ]]; then ratio="$(awk "BEGIN { printf \"%.1fx\", $ims / $jms }")"; fi
    if [[ "$icheck" != "-" && "$jcheck" != "$icheck" ]]; then refused="CHECKSUM DIFFERS ($jcheck vs $icheck) $refused"; fi
    printf '| %-14s | %10s | %10s | %7s | %s |\n' "$name" "$jms" "$ims" "$ratio" "${refused:-}"
done
