#!/bin/sh
# SPDX-License-Identifier: MIT
# The start wrapper: which launcher it starts, and when it decides Ground0 is in a crash loop.
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d); trap 'rm -r "$T"' EXIT
printf '#!/bin/sh\necho ground0\n' > "$T/g0"; printf '#!/bin/sh\necho stock\n' > "$T/stock"; chmod +x "$T/g0" "$T/stock"
# "date" is replaced so the test can say what time it is.
printf '#!/bin/sh\ncat "%s/now"\n' "$T" > "$T/date"; chmod +x "$T/date"
sed -e "s#^G0=.*#G0=$T/g0#" -e "s#^STOCK=.*#STOCK=$T/stock#" "$HERE/../packaging/files/ground0-run" > "$T/run"
mkdir "$T/home" "$T/rt"
checks=0; fails=0
start() { echo "$1" > "$T/now"; PATH="$T:$PATH" HOME="$T/home" XDG_RUNTIME_DIR="$T/rt" sh "$T/run"; }
check() { checks=$((checks + 1)); [ "$2" = "$3" ] || { fails=$((fails + 1)); echo "FAIL $1: got '$2', wanted '$3'"; }; }

check "a first start is Ground0" "$(start 1000)" ground0
# restarts a minute apart, as many as you like
for t in 1060 1120 1180 1240 1300 1360 1420; do last=$(start $t); done
check "restarts a minute apart never count as a crash loop" "$last" ground0
# restarts half a minute apart (updates that restart the home screen)
for t in 1450 1480 1510 1540 1570 1600; do last=$(start $t); done
check "nor do restarts half a minute apart" "$last" ground0
# four quick ones in a row are still tolerated, a fifth is a loop
start 2000 >/dev/null; start 2004 >/dev/null; start 2008 >/dev/null
check "four quick starts in a row are tolerated" "$(start 2012)" ground0
check "the fifth is a crash loop: stock launcher" "$(start 2016 2>/dev/null)" stock
check "and it stays on the stock launcher" "$(start 2500)" stock
rm "$T/rt/ground0-fallback" "$T/rt/ground0-starts"            # what "ground0 on" does
check "ground0 on brings Ground0 back" "$(start 2600)" ground0
# a quick run broken by a long one starts the count again
start 3000 >/dev/null; start 3004 >/dev/null; start 3008 >/dev/null; start 3012 >/dev/null
check "a longer run in between starts the count again" "$(start 3100; start 3104; start 3108; start 3112)" "ground0
ground0
ground0
ground0"
# the file an older version left behind (one time per line) is understood
printf '4000\n4001\n4002\n4003\n' > "$T/rt/ground0-starts"
check "an older version's file does not confuse it" "$(start 4005)" ground0
: > "$T/home/.off"; mkdir -p "$T/home/.config/ground0"; : > "$T/home/.config/ground0/disabled"
check "switched off means the stock launcher" "$(start 5000)" stock
rm "$T/home/.config/ground0/disabled"
# No runtime folder of its own: nothing is counted, and nothing is written into /tmp
# (a shared folder, where anyone could have put a "fallback" file or a link).
sed -e 's#/run/user/$(id -u)#'"$T/none#" "$T/run" > "$T/run-nort"
nort() { echo "$1" > "$T/now"; env -u XDG_RUNTIME_DIR PATH="$T:$PATH" HOME="$T/home" sh "$T/run-nort"; }
before=$(ls /tmp | grep -c '^ground0-')
for t in 6000 6001 6002 6003 6004 6005; do last=$(nort $t); done
check "without a runtime folder Ground0 still starts, however often" "$last" ground0
check "and nothing was written to the shared temporary folder" "$(ls /tmp | grep -c '^ground0-')" "$before"
check "the wrapper has no path into /tmp left" "$(grep -v '^#' "$HERE/../packaging/files/ground0-run" | grep -c '/tmp')" 0
rm "$T/stock"
check "without a stock launcher Ground0 always starts" "$(start 5001; start 5002; start 5003; start 5004; start 5005; start 5006 | tail -1)" "ground0
ground0
ground0
ground0
ground0
ground0"
if [ "$fails" -gt 0 ]; then echo "start wrapper: $fails of $checks checks FAILED"; exit 1; fi
echo "start wrapper: $checks checks passed"
