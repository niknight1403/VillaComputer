#!/usr/bin/env bash
# Runs the syntax check and every PHP test in backend/work.
# Exit code 0 only if all of them pass.
set -u
cd "$(dirname "$0")/.."

status=0
echo "== syntax"
while IFS= read -r -d '' f; do
    if ! php -l "$f" >/dev/null 2>&1; then
        echo "FAIL syntax: $f"; status=1
    fi
done < <(find . -name '*.php' -print0)
[ $status -eq 0 ] && echo "ok   all files"

for t in tests/*_test.php; do
    echo "== $t"
    out=$(php "$t" 2>&1); rc=$?
    if [ "$rc" -eq 0 ]; then
        echo "$out" | tail -n 1
    else
        echo "$out" | tail -n 40
        echo "FAIL $t"; status=1
    fi
done

echo
if [ $status -eq 0 ]; then echo "ALL GREEN"; else echo "FAILURES"; fi
exit $status
