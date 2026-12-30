#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-or-later
# The MonsterMesh daemon with Ground0's fixes: what arrives from the network must not
# be able to bring it down. Builds the daemon for this machine with the address
# checker and feeds it frames the way its relay does. Needs g++, python3 and the
# monster_mesh submodule; says so and passes when one is missing.
HERE=$(cd "$(dirname "$0")" && pwd)
MM="$HERE/../monstermesh"
[ -f "$MM/../suite/monster_mesh/monster_mesh_pi/src/daemon/main.cpp" ] || { echo "monstermesh: note: submodule not checked out, not tested"; exit 0; }
command -v g++ >/dev/null && command -v python3 >/dev/null || { echo "monstermesh: note: no g++ or python3, not tested"; exit 0; }
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
checks=0; fails=0
check() { checks=$((checks + 1)); [ "$2" = "$3" ] || { fails=$((fails + 1)); echo "FAIL $1: got '$2', wanted '$3'"; }; }

CXX=g++ MMD_KEEP_SYMBOLS=1 MMD_FLAGS="-g -fsanitize=address -fno-omit-frame-pointer" sh "$MM/build-mmd.sh" "$T" >"$T/build.log" 2>&1
check "the daemon builds with every patch applied" "$([ -x "$T/mmd" ] && echo yes || tail -3 "$T/build.log")" yes
[ -x "$T/mmd" ] || { echo "monstermesh: $fails of $checks checks FAILED"; exit 1; }

# A stand-in for the relay: the node-id frame, the frames under test, then one
# ordinary text frame. The daemon has to be alive to log that last one.
cat > "$T/relay.py" <<'PY'
import struct, sys, time
out = sys.stdout.buffer
def frame(sender, body):
    out.write(struct.pack(">IH", sender, len(body)) + body); out.flush(); time.sleep(0.3)
out.write(struct.pack(">IHI", 0, 4, 0x11223344)); out.flush(); time.sleep(0.5)
kind = open(sys.argv[0] + ".kind").read().strip()
if kind == "long":
    frame(0x0BADF00D, b"A" * 4000)                       # far longer than a mesh packet
    frame(0x0BADF00D, b"B" * 65535)
elif kind == "beacon":
    # A daycare beacon (type 0x60) claiming 255 party members, no name ended.
    frame(0x0BADF00D, bytes([0x60]) + b"\xff" * 122)
frame(0xFFFFFFF1, struct.pack(">I", 0x0BADF00D) + b"still here")
time.sleep(2)
PY
run() {
    echo "$1" > "$T/relay.py.kind"; mkdir -p "$T/saves"
    ASAN_OPTIONS=detect_leaks=0 timeout 15 "$T/mmd" --relay "$T/relay.py" /dev/null "$T/saves" >"$T/$1.log" 2>&1 &
    pid=$!; sleep 6
    kill -0 $pid 2>/dev/null && alive=yes || alive=no
    kill $pid 2>/dev/null; wait $pid 2>/dev/null
    echo "$alive"
}
check "a frame far longer than a mesh packet does not bring the daemon down" "$(run long)" yes
check "and nothing was written outside a buffer" "$(grep -c 'AddressSanitizer\|buffer overflow\|stack smashing' "$T/long.log")" 0
check "a beacon with an impossible party count does not either" "$(run beacon)" yes
check "and nothing was read or written outside a buffer" "$(grep -c 'AddressSanitizer\|buffer overflow\|stack smashing' "$T/beacon.log")" 0

# The relay itself: no over-long packet is passed on, and the broker's name is checked.
R="$T/mqtt_relay.py"; cp "$MM/../suite/monster_mesh/monster_mesh_pi/tools/mqtt_relay.py" "$R"
patch -s "$R" "$MM/patches/mqtt_relay-safety.patch"; check "the relay patch applies" "$?" 0
check "the relay no longer switches the certificate's name check off" "$(grep -c 'tls_insecure_set(True)' "$R")" 0
python3 - "$MM/mm-mqtt-tls.py" <<'PY' ; check "the doorway only skips verification when asked to" "$?" 0
import re, sys
text = open(sys.argv[1]).read()
sys.exit(0 if text.count("CERT_NONE") == 1 and 'MM_MQTT_INSECURE") == "1"' in text.split("CERT_NONE")[0][-200:] else 1)
PY
if [ "$fails" -gt 0 ]; then echo "monstermesh: $fails of $checks checks FAILED"; exit 1; fi
echo "monstermesh: $checks checks passed"
