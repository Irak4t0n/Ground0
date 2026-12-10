#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Point the radio node's own MQTT link at the MonsterMesh broker, so the
MonsterMesh channel travels over the internet as well as LoRa while the cap is
on. Broker details come from mqtt_relay.py's own configuration (and
/etc/monstermesh/config.json when present); nothing is printed that is secret.
Also records the node id so the no-radio MQTT mode uses the same identity.

  mm-node-mqtt.py          show and apply
  mm-node-mqtt.py show     show only
"""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mqtt_relay
import meshtastic.tcp_interface

show_only = len(sys.argv) > 1 and sys.argv[1] == "show"
cfg = mqtt_relay.load_config()
iface = meshtastic.tcp_interface.TCPInterface("127.0.0.1")
node = iface.localNode
for _ in range(30):
    if node.channels: break
    time.sleep(0.5)
num = iface.myInfo.my_node_num
try:
    state_dir = os.environ.get("MM_STATE") or os.path.expanduser("~/.local/state/monstermesh")
    os.makedirs(state_dir, exist_ok=True)
    with open(os.path.join(state_dir, "node-id"), "w") as f: f.write("0x%08x\n" % num)
except OSError as e:
    print("[node-mqtt] could not record node id:", e)
m = node.moduleConfig.mqtt
def state():
    return "enabled=%s address=%s root=%s tls=%s encrypted=%s" % (m.enabled, m.address or "(default)", m.root or "(default)", m.tls_enabled, m.encryption_enabled)
print("[node-mqtt] node 0x%08x now: %s" % (num, state()))
for c in node.channels:
    if c.role:
        print("[node-mqtt] channel %d '%s' uplink=%s downlink=%s" % (c.index, c.settings.name or "(primary)", c.settings.uplink_enabled, c.settings.downlink_enabled))
# The radio service cannot do TLS, and the broker requires it: the node talks to
# the local doorway (mm-mqtt-tls) on this device, which carries it to the broker.
want = dict(enabled=True, address="127.0.0.1", username=cfg["user"], password=cfg["pass"], root=cfg["root"],
            tls_enabled=False, encryption_enabled=True, proxy_to_client_enabled=False, json_enabled=False)
diff = [k for k, v in want.items() if getattr(m, k) != v]
if show_only or not diff:
    print("[node-mqtt] " + ("no change needed" if not diff else "would change: " + ", ".join(diff)))
    iface.close(); sys.exit(0)
for k, v in want.items(): setattr(m, k, v)
node.writeConfig("mqtt")
print("[node-mqtt] applied: %s (changed %s)" % (state(), ", ".join(diff)))
time.sleep(2)
try: iface.close()
except Exception: pass
