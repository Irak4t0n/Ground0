#!/bin/sh
# SPDX-License-Identifier: MIT
# Build the ground0 .deb from a cross-compiled launcher binary and MonsterMesh daemon.
# usage: build-deb.sh <launcher binary> <version> [output directory] [mmd binary]
# The daemon comes from ground0/monstermesh/build-mmd.sh; without it the package is
# built without MonsterMesh multiplayer (the screens are still there).
set -e
BIN=$1; VERSION=$2; OUT=${3:-.}; MMD=$4
[ -f "$BIN" ] && [ -n "$VERSION" ] || { echo "usage: $0 <launcher binary> <version> [output directory] [mmd binary]"; exit 2; }
HERE=$(cd "$(dirname "$0")" && pwd)
SHARE="$HERE/../../projects/APPLaunch/APPLaunch/share"
ROOT=$(mktemp -d)
chmod 0755 "$ROOT"
install -D -m 0755 "$BIN" "$ROOT/usr/share/APPLaunch/bin/M5CardputerZero-APPLaunch"
install -D -m 0755 "$HERE/files/ground0-run" "$ROOT/usr/lib/ground0/ground0-run"
install -D -m 0755 "$HERE/files/ground0" "$ROOT/usr/bin/ground0"
install -D -m 0755 "$HERE/files/ground0-console" "$ROOT/usr/lib/ground0/ground0-console"
install -D -m 0644 "$HERE/files/ground0-console.sh" "$ROOT/etc/profile.d/ground0-console.sh"
install -D -m 0644 "$HERE/files/10-ground0.conf" "$ROOT/usr/lib/systemd/user/APPLaunch.service.d/10-ground0.conf"
install -D -m 0440 "$HERE/files/sudoers" "$ROOT/etc/sudoers.d/ground0"
install -D -m 0755 "$HERE/files/ground0-wifi" "$ROOT/usr/lib/ground0/ground0-wifi"
install -D -m 0644 "$HERE/files/ground0-wifi.service" "$ROOT/usr/lib/systemd/system/ground0-wifi.service"
install -D -m 0644 "$HERE/files/ground0-wifi-keep.service" "$ROOT/usr/lib/systemd/system/ground0-wifi-keep.service"
install -D -m 0644 "$HERE/files/ground0-wifi-keep.timer" "$ROOT/usr/lib/systemd/system/ground0-wifi-keep.timer"
install -D -m 0644 "$HERE/files/20-ground0-wifi-powersave.conf" "$ROOT/usr/lib/NetworkManager/conf.d/20-ground0-wifi-powersave.conf"
install -D -m 0755 "$HERE/files/90-ground0-wifi" "$ROOT/usr/lib/NetworkManager/dispatcher.d/90-ground0-wifi"
install -D -m 0644 "$HERE/files/70-ground0-wifi.rules" "$ROOT/usr/lib/udev/rules.d/70-ground0-wifi.rules"
install -D -m 0644 "$HERE/files/ground0-mt76-usb.conf" "$ROOT/usr/lib/modprobe.d/ground0-mt76-usb.conf"
install -D -m 0644 "$SHARE/ground0/ground0-helper.py" "$ROOT/usr/share/ground0/ground0-helper.py"
# 1999 Online, built in: the desk icons, and steadier internet radio for MeshAmp.
for icon in "$SHARE"/images/ground0_*.png; do
    install -D -m 0644 "$icon" "$ROOT/usr/share/APPLaunch/share/images/$(basename "$icon")"
done
MM="$HERE/../monstermesh"
SUITE="$HERE/../suite"
install -D -m 0644 "$MM/mpv-meshamp.conf" "$ROOT/usr/share/ground0/mpv-meshamp.conf"
# MonsterMesh multiplayer daemon and its helpers (off until "ground0 monstermesh on").
if [ -n "$MMD" ]; then
    [ -f "$MMD" ] || { echo "no such daemon binary: $MMD"; exit 2; }
    TOOLS="$SUITE/monster_mesh/monster_mesh_pi/tools"
    RELAY_TCP="$SUITE/1999-online/scripts/mesh_relay_tcp.py"
    for f in "$TOOLS/mesh_relay.py" "$TOOLS/mqtt_relay.py" "$TOOLS/setup_mm_channel.py" "$RELAY_TCP"; do
        [ -f "$f" ] || { echo "missing $f: git submodule update --init"; exit 2; }
    done
    D="$ROOT/usr/lib/ground0/monstermesh"
    install -D -m 0755 "$MMD" "$D/mmd"
    install -m 0755 "$MM/mm-run" "$MM/mm-node-mqtt.py" "$MM/mm-mqtt-tls.py" "$MM/mm-lean.py" "$D/"
    install -m 0755 "$TOOLS/mesh_relay.py" "$TOOLS/mqtt_relay.py" "$TOOLS/setup_mm_channel.py" "$RELAY_TCP" "$D/"
    patch -s "$D/setup_mm_channel.py" "$MM/setup_mm_channel-keep-name.patch"
    patch -s "$D/mqtt_relay.py" "$MM/patches/mqtt_relay-safety.patch" || { echo "mqtt_relay patch does not apply"; exit 2; }
    rm -f "$D/setup_mm_channel.py.orig" "$D/mqtt_relay.py.orig"
    install -D -m 0644 "$MM/ground0-monstermesh.service" "$ROOT/usr/lib/systemd/user/ground0-monstermesh.service"
    install -D -m 0644 "$MM/ground0-mm-mqtt-tls.service" "$ROOT/usr/lib/systemd/user/ground0-mm-mqtt-tls.service"
fi
mkdir -p "$ROOT/usr/share/ground0/fonts" "$ROOT/usr/share/doc/ground0" "$ROOT/DEBIAN"
cp "$SHARE"/font/ground0/* "$ROOT/usr/share/ground0/fonts/"
chmod 0644 "$ROOT"/usr/share/ground0/fonts/*
install -m 0644 "$HERE/copyright" "$ROOT/usr/share/doc/ground0/copyright"
install -m 0644 "$HERE/../NOTICE.md" "$ROOT/usr/share/doc/ground0/NOTICE.md"
mkdir -p "$ROOT/usr/share/doc/ground0/licenses"
for f in M5Stack-SDK-MIT.txt LVGL-MIT.txt eventpp-Apache-2.0.txt tree.hh-GPL-3.0-only.txt; do
    install -m 0644 "$HERE/../../LICENSES/$f" "$ROOT/usr/share/doc/ground0/licenses/$f"
done
install -m 0644 "$HERE/../../LICENSE" "$ROOT/usr/share/doc/ground0/licenses/launcher-MIT.txt"
install -m 0644 "$SUITE/COPYING" "$ROOT/usr/share/doc/ground0/licenses/GPL-3.0.txt"
install -m 0644 "$SUITE/README.md" "$ROOT/usr/share/doc/ground0/1999-online.md"
install -m 0644 "$MM/README.md" "$ROOT/usr/share/doc/ground0/monstermesh.md"
install -m 0644 "$HERE/../../ext_components/Sigslot/LICENSE" "$ROOT/usr/share/doc/ground0/licenses/sigslot-MIT.txt"
install -m 0644 "$HERE/../../ext_components/Miniaudio/LICENSE" "$ROOT/usr/share/doc/ground0/licenses/miniaudio.txt"
sed "s/@VERSION@/$VERSION/" "$HERE/debian/control.in" > "$ROOT/DEBIAN/control"
echo "Installed-Size: $(du -sk "$ROOT/usr" | cut -f1)" >> "$ROOT/DEBIAN/control"
echo "/etc/sudoers.d/ground0" > "$ROOT/DEBIAN/conffiles"
for script in preinst postinst prerm postrm; do install -m 0755 "$HERE/debian/$script" "$ROOT/DEBIAN/$script"; done
dpkg-deb --root-owner-group -Zxz --build "$ROOT" "$OUT/ground0_${VERSION}_arm64.deb"
# The same package under a name that never changes. A release carries both files, so the
# install line in the README (releases/latest/download/ground0_arm64.deb) works for every version.
cp "$OUT/ground0_${VERSION}_arm64.deb" "$OUT/ground0_arm64.deb"
