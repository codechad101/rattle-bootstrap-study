#!/bin/bash
# Tests resume-bootstrap.sh on a fake build in a temporary folder: a crash in stage 1, then a crash in stage 3.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
export RATTLE_SRC; RATTLE_SRC=$(mktemp -d); trap 'rm -rf "$RATTLE_SRC"' EXIT
root=$RATTLE_SRC/rattle; work=$root/build/stage1/bootstrap.work
mkdir -p "$root/bootstrap/mounts" "$work/src"
cat > "$root/bootstrap/steps.sh" <<'S'
image=image
build_antt() { :; }; generate_sources() { :; }; build_image() { :; }
compile_with_antt() { echo stage1 >> calls; local w=build/stage1/bootstrap.work m
  for m in Old Recent Empty; do [ -s "$w/src/$m.antt" ] || echo "redone" > "$w/src/$m.antt"; done; }
compile_with_prover() { echo stage2 >> calls; }
optimize() { echo "${2##*/}" >> calls; [ "${2##*/}" != "${CRASH:-}" ] || exit 9; }
link() { echo compiler > "$2/$3"; }
S
printf '#!/bin/bash\n' > "$root/bootstrap/mounts/generate.sh"; chmod +x "$root/bootstrap/mounts/generate.sh"

# What a power cut leaves: a good old file, a recent one, an empty one, and a module list with NUL bytes.
echo old > "$work/src/Old.antt"; touch -d '1 hour ago' "$work/src/Old.antt"
echo half > "$work/src/Recent.antt"; : > "$work/src/Empty.antt"
printf 'pub mod Old\npub mod Gone\n\0\0\0\0' > "$work/src/Lib.antt"

if CRASH=stage3 "$here/../scripts/resume-bootstrap.sh" > "$RATTLE_SRC/1.log" 2>&1; then echo "FAIL: the crash was hidden"; exit 1; fi
check() { [ "$2" = "$3" ] || { echo "FAIL $1: expected '$3', got '$2'"; exit 1; }; echo "ok   $1"; }
check "older work is kept"            "$(cat "$work/src/Old.antt")" old
check "recent file is made again"     "$(cat "$work/src/Recent.antt")" redone
check "empty file is made again"      "$(cat "$work/src/Empty.antt")" redone
check "module list is repaired"       "$(cat "$work/src/Lib.antt")" "pub mod Old"
check "damaged files are saved"       "$(tar -tf "$root"/build/set-aside/*/files.tar | grep -c antt)" 2
"$here/../scripts/resume-bootstrap.sh" > "$RATTLE_SRC/2.log" 2>&1
check "finished stages are not rerun" "$(paste -sd' ' "$root/calls")" "stage1 stage2 stage3 stage3 stage4 stage5"
check "the compiler is installed"     "$(cat "$root/build/rattle")" compiler
