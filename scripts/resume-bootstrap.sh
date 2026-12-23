#!/bin/bash
# Adapted from rattle/bootstrap.sh in github.com/anthropics/rattle (Copyright 2026 Anthropic PBC, Apache-2.0).
# Changed: it can resume, marks finished stages, and sets aside files a crash may have damaged.
# The steps are those of bootstrap.sh (without a given compiler), except that it keeps what is already built.
# Stage 1 goes on within itself, as reference/stage0/stage0.sh allows; stages 2 to 5 restart as a whole.
set -euo pipefail
cd "${RATTLE_SRC:-$HOME/src/rattle}/rattle"
source bootstrap/steps.sh
finished() { sync; touch "build/stage$1.done"; sync; }
fresh() { rm -rf "build/stage$1"; mkdir -p "build/stage$1"; }

# A power cut leaves empty or partial files that would count as finished. So whatever was written in the
# last 5 minutes of the interrupted run is set aside, and is made again.
set_aside() {
  local last work=build/stage1/bootstrap.work aside
  [ -d "$work/src" ] || return 0
  last=$(find build/stage1 -type f -printf '%T@\n' | sort -n | tail -1 | cut -d. -f1)
  aside=build/set-aside/$(date +%Y%m%d-%H%M%S)
  mkdir -p "$aside"
  find build/stage1 -type f -newermt "@$((last - 300))" ! -path "$work/src/Lib.antt" -printf '%P\0' > "$aside.list"
  tar -C build/stage1 --null -T "$aside.list" -cf "$aside/files.tar"
  (cd build/stage1 && xargs -0 -r rm -f --) < "$aside.list"
  echo "set aside $(tr -cd '\0' < "$aside.list" | wc -c) files from the end of the last run"
  # The list of modules has to name each module that is there.
  cp "$work/src/Lib.antt" "$aside/Lib.antt"
  { tr -d '\0' < "$aside/Lib.antt" | grep -xE 'pub mod [A-Za-z0-9_]+' || :
    ls "$work/src" | sed -n '/^Lib\.antt$/d; s/^\(.*\)\.antt$/pub mod \1/p'; } | awk '!seen[$0]++' |
    while read -r a b module; do [ ! -e "$work/src/$module.antt" ] || echo "$a $b $module"; done > "$work/src/Lib.new"
  mv "$work/src/Lib.new" "$work/src/Lib.antt"
  sync
}

mkdir -p build/stage{1..5}
export ANTT_CACHE_DIR=$PWD/build/stage1/antt-cache

echo "Stage 0"
build_antt
generate_sources
bootstrap/mounts/generate.sh

echo "Stage 1"
if [ ! -e build/stage1.done ]; then
  set_aside
  compile_with_antt build/stage1/bootstrap
  finished 1
fi

echo "Stage 2"
if [ ! -e build/stage2.done ]; then
  fresh 2
  compile_with_prover build/stage1/bootstrap build/stage2
  build_image
  link build/stage1/bootstrap build/stage2 rattle --image $image
  finished 2
fi

echo "Stage 3"
if [ ! -e build/stage3.done ]; then
  fresh 3
  optimize build/stage2/rattle build/stage3
  link build/stage2/rattle build/stage3 rattle --image $image
  finished 3
fi

for stage in 4 5; do
  echo "Stage $stage"
  [ ! -e build/stage$stage.done ] || continue
  fresh $stage
  optimize build/stage$((stage - 1))/rattle build/stage$stage -O3 --profile compiler/cli/rattle/profile.txt
  link build/stage$((stage - 1))/rattle build/stage$stage rattle --image $image
  finished $stage
done

diff --recursive --brief build/stage4 build/stage5
install build/stage5/rattle build/rattle
echo "Stages 4 and 5 are equal. The compiler is build/rattle, and no theorem covers it."
sha256sum build/rattle
