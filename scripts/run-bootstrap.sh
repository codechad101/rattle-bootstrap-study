#!/bin/bash
# Runs Rattle's bootstrap at low priority with GNU coreutils and the pinned Rust first on PATH.
# Safe to run again after a shutdown: it goes on from where it stopped. (rattle/bootstrap.sh on its own
# starts by deleting build/stage1..5.) Finished stages are marked by build/stageN.done.
export RATTLE_SRC=${RATTLE_SRC:-$HOME/src/rattle}          # a clone of github.com/anthropics/rattle
export PATH=${GNU_BIN:-$HOME/src/gnubin}:$HOME/.cargo/bin:$HOME/.local/bin:$PATH
here=$(cd "$(dirname "$0")" && pwd)
exec 9> "$RATTLE_SRC/.lock"
flock -n 9 || { echo "The build is already running."; exit 1; }
cd "$RATTLE_SRC/rattle"
echo "started $(date)"
/usr/bin/time -v nice -n 15 "$here/resume-bootstrap.sh"
echo "exit $? at $(date)"
