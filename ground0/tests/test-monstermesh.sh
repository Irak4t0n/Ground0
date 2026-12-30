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

# Memory: the doorway runs only while the radio needs it, and the MQTT relay is
# started through mm-lean.py. mm-run is run here with stand-ins for everything.
F="$T/fake"; mkdir -p "$F/bin" "$F/mm" "$F/state"
cat > "$F/bin/systemctl" <<SH
#!/bin/sh
echo "\$*" >> "$F/systemctl.log"
case "\$*" in *is-active*) [ -e "$F/radio-on" ];; esac
SH
printf '#!/bin/sh\n[ -e "%s/radio-on" ]\n' "$F" > "$F/bin/meshzerod"
printf '#!/bin/sh\necho "$*" > "%s/mmd.args"\nsleep 1\n' "$F" > "$F/mm/mmd"
printf '#!/bin/sh\nexit 0\n' > "$F/bin/sleep"          # the waits in mm-run are not what is tested
chmod +x "$F/bin/systemctl" "$F/bin/meshzerod" "$F/bin/sleep" "$F/mm/mmd"
mmrun() { : > "$F/systemctl.log"; PATH="$F/bin:$PATH" MM_BIN="$F/mm" MM_STATE="$F/state" HOME="$F" timeout 20 sh "$MM/mm-run" >"$F/run.log" 2>&1; }
mmrun
check "without a radio the TLS doorway is stopped" "$(grep -c -- '--user stop ground0-mm-mqtt-tls.service' "$F/systemctl.log")" 1
check "and never started" "$(grep -c -- '--user start ground0-mm-mqtt-tls.service' "$F/systemctl.log")" 0
check "and the relay is started the lean way" "$(grep -c -- "--relay $F/mm/mm-lean.py " "$F/mmd.args")" 1
: > "$F/radio-on"; touch "$F/state/channel-ok" "$F/state/node-mqtt-ok"
mmrun
check "with the radio on the doorway is started" "$(grep -c -- '--user start ground0-mm-mqtt-tls.service' "$F/systemctl.log")" 1
check "and the radio's own relay is used" "$(grep -c -- "--relay $F/mm/mesh_relay_tcp.py " "$F/mmd.args")" 1
check "out of memory, the mesh helpers are stopped before the home screen" "$(cat "$MM"/ground0-monstermesh.service "$MM"/ground0-mm-mqtt-tls.service | grep -cx "OOMScoreAdjust=500")" 2
check "the unit no longer starts the doorway by itself" "$(grep -c 'mm-mqtt-tls' "$MM/ground0-monstermesh.service")" 0
if python3 -c "import paho.mqtt.client, meshtastic" 2>/dev/null; then
    L="$T/lean"; mkdir -p "$L"; cp "$MM/mm-lean.py" "$R" "$L/"
    check "mm-lean.py reads the broker's address from the relay's own settings" "$(cd "$L" && MM_MQTT_HOST=broker.example MM_MQTT_PORT=1234 python3 mm-lean.py broker 2>/dev/null | tr '\n' ' ')" "broker.example 1234 "
    check "without loading the Meshtastic client" "$(cd "$L" && python3 -c "
import runpy, sys
sys.argv = ['mm-lean.py', 'broker']
runpy.run_path('mm-lean.py', run_name='__main__')
print('lean' if getattr(sys.modules.get('meshtastic'), '__file__', None) is None and 'meshtastic.protobuf.mesh_pb2' in sys.modules else 'client')" 2>/dev/null | tail -1)" lean
else
    echo "monstermesh: note: paho-mqtt or meshtastic not installed here, mm-lean.py not run"
fi

# A broker that is away: the next try waits, in an empty process, and the daemon's
# frames are dropped whole meanwhile. A stand-in relay gives up the first time.
B="$T/backoff"; mkdir -p "$B"; cp "$MM/mm-lean.py" "$B/"
cat > "$B/mqtt_relay.py" <<'PY'
import os, sys
open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "runs"), "a").write(
    "%d %s %s %d\n" % (os.getpid(), os.environ.get("MM_RELAY_FAILS", "-"), sys.argv[1], len(sys.modules)))
if os.environ.get("MM_RELAY_FAILS", "0") == "0":
    raise RuntimeError("an error nobody foresaw")
print(repr(sys.stdin.buffer.read(9)))       # what is left for the relay after the wait
PY
check "the waits grow from half a minute to ten minutes and no further" "$(python3 - "$B/mm-lean.py" <<'PY'
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location("mm_lean", sys.argv[1]); lean = importlib.util.module_from_spec(spec); spec.loader.exec_module(lean)
r, w = os.pipe()
os.write(w, b"\x00\x00\x00\x01\x00\x03abc" + b"\x00\x00\x00\x02\x00\x00"); whole = lean.sit_out(0.3, r)
os.write(w, b"\x00\x00\x00\x01\x00\x09ab"); os.close(w); cut = lean.sit_out(5, r)
print([lean.wait_for(n) for n in (0, 1, 2, 3, 4, 5, 6, 60)], whole, cut)
PY
)" "[0, 30, 60, 120, 240, 480, 600, 600] True False"
( { sleep 3; printf '\000\000\000\001\000\003abc'; sleep 2; printf '\000\000\000\002\000\000'; sleep 40; printf 'for-relay'; } | timeout 90 python3 "$B/mm-lean.py" /dev/null >"$B/out" 2>"$B/err" ) &
bpid=$!; start=$(date +%s); wait $bpid; took=$(( $(date +%s) - start ))
check "a relay that ended badly is tried again, by the same process" "$(awk '{print $1}' "$B/runs" | sort -u | wc -l) $(awk '{printf "%s ", $2}' "$B/runs")" "1 - 1 "
check "after a wait of half a minute" "$([ "$took" -ge 30 ] && echo waited || echo "$took s")" waited
check "what the daemon sent meanwhile was dropped frame by frame" "$(cat "$B/out")" "b'for-relay'"
check "and it said so in the log" "$(grep -c 'next try in 30 s' "$B/err")" 1

if [ "$fails" -gt 0 ]; then echo "monstermesh: $fails of $checks checks FAILED"; exit 1; fi
echo "monstermesh: $checks checks passed"
