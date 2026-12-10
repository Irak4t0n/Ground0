#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# Cross-compile the MonsterMesh daemon (mmd) from the monster_mesh submodule.
# usage: build-mmd.sh [output directory]      (default: ./mmd-build)
# Needs an aarch64 C++17 compiler (CXX, default aarch64-linux-gnu-g++).
# The sources and options are those of the "mmd" target in his
# monster_mesh_pi/CMakeLists.txt; that file also wants curses for the terminal
# app, which the daemon does not use, so the daemon is compiled directly.
set -e
HERE=$(cd "$(dirname "$0")" && pwd)
SRC="$HERE/../suite/monster_mesh/monster_mesh_pi/src"
OUT=${1:-mmd-build}
[ -f "$SRC/daemon/main.cpp" ] || { echo "monster_mesh submodule is missing: git submodule update --init ground0/suite/monster_mesh"; exit 2; }
mkdir -p "$OUT"
"${CXX:-aarch64-linux-gnu-g++}" -std=c++17 -O2 -DNDEBUG \
    -I"$SRC/daemon" -I"$SRC/shared" -I"$SRC/battle" \
    "$SRC/daemon/main.cpp" "$SRC/daemon/MonsterMeshDaemon.cpp" "$SRC/daemon/MeshSerial.cpp" \
    "$SRC/daemon/SaveWatcher.cpp" "$SRC/daemon/IpcServer.cpp" "$SRC/daemon/PokemonDaycare.cpp" \
    "$SRC/daemon/DaycareEventGen.cpp" "$SRC/battle/Gen1BattleEngine.cpp" \
    -o "$OUT/mmd" -lm
"${STRIP:-aarch64-linux-gnu-strip}" "$OUT/mmd"
echo "$OUT/mmd"
