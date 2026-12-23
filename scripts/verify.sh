#!/bin/bash
# Checks a finished build: stages 4 and 5 are equal, and the compiler has the SHA-256 in results/SHA256SUMS.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
read -r expected _ < "$here/../results/SHA256SUMS"
cd "${RATTLE_SRC:-$HOME/src/rattle}/rattle/build"
diff --recursive --brief stage4 stage5
echo "stages 4 and 5: equal ($(find stage5 -type f | wc -l) files)"
read -r actual _ < <(sha256sum rattle)
[ "$actual" = "$expected" ] || { echo "SHA-256 differs: $actual"; exit 1; }
echo "SHA-256: matches ($actual)"
