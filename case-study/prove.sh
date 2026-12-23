#!/bin/bash
# Proves the case study, then checks that three deliberate mistakes are each rejected.
# Needs a built compiler, Bazel (or Bazelisk) and about 10 GB of free memory.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "${RATTLE_SRC:-$HOME/src/rattle}/rattle"
[ ! -e candle_study ] || { echo "$PWD/candle_study is in the way"; exit 1; }
cp -r "$here" candle_study; trap 'rm -rf candle_study' EXIT
bazel=(bazel ${BAZEL_ROOT:+--output_user_root="$BAZEL_ROOT"})
"${bazel[@]}" build //candle_study
"${bazel[@]}" run //candle_study
mistake() {
  sed -i "$2" candle_study/src/candle.rt
  if cmp -s candle_study/src/candle.rt "$here/src/candle.rt"; then echo "mistake was not made: $1"; exit 1; fi
  local out; out=$("${bazel[@]}" run //candle_study:candle_study.dev 2>&1) && { echo "NOT CAUGHT: $1"; exit 1; }
  grep -q "goals that its tactic doesn't prove" <<< "$out" || { echo "failed for another reason: $1"; echo "$out" | tail -20; exit 1; }
  echo "rejected: $1"
  cp "$here/src/candle.rt" candle_study/src/candle.rt
}
mistake "the peak can fall"                 's/{ price } else { peak }/{ price } else { price }/'
mistake "the low ignores a lower price"     's/if price < self.low { price }/if price < self.low { self.low }/'
mistake "a join ignores the later high"     's/{ later.high } else/{ self.high } else/'
