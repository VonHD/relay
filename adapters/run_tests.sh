#!/bin/sh
# Runs every test in its own process, four at a time. Prints failures in full.
cd "$(dirname "$0")" || exit 1
list=$(python3 - <<'P'
import unittest, test_adapter as t
for s in unittest.defaultTestLoader.loadTestsFromModule(t):
    for c in s: print(c.id())
P
)
printf '%s\n' $list | grep -E "${1:-.}" | xargs -P 4 -I{} sh -c 'if out=$(python3 -m unittest -q "$1" 2>&1); then echo "ok   $1"; else echo "FAIL $1"; echo "$out" | tail -12; fi' _ {}
