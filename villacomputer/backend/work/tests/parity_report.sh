#!/usr/bin/env bash
# Compares backend/work (source) with backend/site (deployed copy).
# Read-only: nothing is written to backend/site.
set -u
root="$(cd "$(dirname "$0")/../.." && pwd)"
work="$root/work"
site="$root/site"

echo "Paritaet backend/work <-> backend/site"
echo "Quelle: $work"
echo "Ziel:   $site (nur Lesezugriff)"
echo

diff -rq "$work" "$site" | sed -e "s#$work#work#g" -e "s#$site#site#g" || true
echo
differs=$(diff -rq "$work" "$site" | wc -l)
echo "Abweichende Eintraege: $differs"
echo "Hinweis: Abweichungen in tests/ sind erwartet, tests/ liegt nur in work."
