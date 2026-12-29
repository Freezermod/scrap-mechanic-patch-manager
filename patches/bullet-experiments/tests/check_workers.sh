#!/bin/sh
# Linux x86-64. Check production pool code with synthetic rows and POSIX events.
# Win32 ABI and in-game physics require separate integration checks.
set -eu
cd "$(dirname "$0")"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/bullet-workers.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
for check in address,undefined thread
do
    "${CC:-gcc}" -std=c11 -O2 -g -Wall -Wextra -Werror -pthread \
        -fno-omit-frame-pointer -fno-sanitize-recover=all -fsanitize="$check" \
        test_worker_pool.c -o "$tmp/check"
    printf '%s\n' "$check"
    "$tmp/check"
done
