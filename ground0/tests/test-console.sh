#!/bin/sh
# SPDX-License-Identifier: MIT
# Tests for files/ground0-console, run against a pretend tty, systemd and /etc,
# so they need neither root nor a console.
#   sh ground0/tests/test-console.sh
HERE=$(cd "$(dirname "$0")" && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT
mkdir -p "$T/bin" "$T/getty" "$T/etc/ground0" "$T/home/.config/ground0"

sed -e "s#^PATH=.*#PATH=$T/bin:/usr/bin:/bin#" \
    -e "s#^AUTOLOGIN_DIR=.*#AUTOLOGIN_DIR=$T/getty#" \
    -e "s#^OPT_OUT_ALL=.*#OPT_OUT_ALL=$T/etc/ground0/console-shell#" \
    "$HERE/../packaging/files/ground0-console" > "$T/guard"

# Pretend world: one file per fact under $T.
cat > "$T/bin/tty" <<EOF2
#!/bin/sh
cat "$T/tty"
EOF2
cat > "$T/bin/systemctl" <<EOF2
#!/bin/sh
case "\$*" in
get-default) cat "$T/default" ;;
"is-enabled --quiet display-manager.service") [ -e "$T/dm-enabled" ] ;;
*) exit 1 ;;
esac
EOF2
cat > "$T/bin/stty" <<EOF2
#!/bin/sh
echo "\$*" > "$T/stty-args"
EOF2
chmod +x "$T/bin/tty" "$T/bin/systemctl" "$T/bin/stty"

checks=0; fails=0
check() {   # name, expected, actual
    checks=$((checks + 1))
    [ "$2" = "$3" ] && return
    fails=$((fails + 1)); echo "FAIL: $1"; echo "  expected: $2"; echo "  got:      $3"
}
wanted() { HOME="$T/home" sh "$T/guard" wanted >/dev/null 2>&1 && echo hold || echo shell; }
status() { HOME="$T/home" sh "$T/guard" status; }
lean_device() {   # the case this exists for: tty1 logs in by itself, no desktop at boot
    echo /dev/tty1 > "$T/tty"; echo multi-user.target > "$T/default"
    rm -f "$T/dm-enabled" "$T/etc/ground0/console-shell" "$T/home/.config/ground0/console-shell"
    printf '[Service]\nExecStart=\nExecStart=-/sbin/agetty --autologin someone --noclear %%I $TERM\n' > "$T/getty/autologin.conf"
}

lean_device
check "autologin console with no desktop is held" hold "$(wanted)"
check "status says held" "console: held (the keyboard does not reach a shell behind the launcher)" "$(status)"

echo /dev/pts/0 > "$T/tty"
check "an SSH or terminal login is never held" shell "$(wanted)"
echo /dev/tty2 > "$T/tty"
check "another console is never held" shell "$(wanted)"
echo "not a tty" > "$T/tty"
check "no terminal at all is never held" shell "$(wanted)"

lean_device; rm -f "$T/getty/autologin.conf"
check "a console that asks for a password is left alone" shell "$(wanted)"
check "status says login prompt" "console: a normal login prompt (tty1 does not log in by itself)" "$(status)"
printf '[Service]\nExecStart=-/sbin/agetty --noclear %%I $TERM\n' > "$T/getty/other.conf"
check "a drop-in without autologin is left alone" shell "$(wanted)"

lean_device; echo graphical.target > "$T/default"; : > "$T/dm-enabled"
check "a desktop that starts at boot keeps the shell" shell "$(wanted)"
check "status says desktop" "console: a normal shell (the desktop starts at boot and takes the keyboard)" "$(status)"
rm -f "$T/dm-enabled"
check "graphical target with no display manager is held" hold "$(wanted)"
echo multi-user.target > "$T/default"; : > "$T/dm-enabled"
check "a display manager that is enabled but not booted into is held" hold "$(wanted)"

lean_device; : > "$T/home/.config/ground0/console-shell"
check "the user's opt-out keeps the shell" shell "$(wanted)"
check "status says chosen" "console: a normal shell (chosen with 'ground0 console shell')" "$(status)"
lean_device; : > "$T/etc/ground0/console-shell"
check "the device-wide opt-out keeps the shell" shell "$(wanted)"

# hold: the keyboard is read and thrown away, nothing typed is run or echoed.
lean_device
out=$(printf 'rm -rf /tmp/should-not-run\nreboot\n\003\032' | HOME="$T/home" sh "$T/guard" hold 2>&1)
check "hold ends only when its input ends" 0 $?
check "hold prints its two lines and none of the input" 2 "$(printf '%s\n' "$out" | wc -l | tr -d ' ')"
check "nothing typed is echoed" 0 "$(printf '%s\n' "$out" | grep -c -e 'should-not-run' -e reboot)"
check "terminal is set not to echo or signal" "-echo -icanon -isig -ixon min 1 time 0" "$(cat "$T/stty-args")"

HOME="$T/home" sh "$T/guard" >/dev/null 2>&1; check "no argument is a usage error" 2 $?

# The profile hook only asks the guard; it must be harmless when sourced anywhere.
check "profile hook is valid sh" 0 "$(sh -n "$HERE/../packaging/files/ground0-console.sh" 2>&1 | wc -l | tr -d ' ')"

if [ "$fails" -ne 0 ]; then echo "console: $fails of $checks checks FAILED"; exit 1; fi
echo "console: $checks checks passed"
