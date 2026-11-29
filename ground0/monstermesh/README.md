# MonsterMesh daemon on the Cardputer Zero

Service files and helpers that run GoatsAndMonkeys' MonsterMesh daemon (`mmd`,
from the `monster_mesh` submodule) beside Ground0. Set up by hand on one
device so far; not yet installed by the `.deb`.

| Situation | MonsterMesh channel travels by |
|---|---|
| LoRa cap on, radio in MESH | LoRa through MeshZero, and MQTT from the node at the same time |
| No cap, or radio handed to another app | MQTT only, straight from the daemon |

The primary channel is never sent to MQTT.

| File | Installed as | Purpose |
|---|---|---|
| `mm-run` | `/opt/monstermesh/bin/mm-run` | picks the mode, sets the channel up once, restarts the daemon when the cap goes on or off |
| `monstermesh.service` | `/etc/systemd/system/` | runs `mm-run` |
| `mm-node-mqtt.py` | `/opt/monstermesh/bin/` | points the node's own MQTT link at the broker and records the node id |
| `mm-mqtt-tls.py`, `mm-mqtt-tls.service` | same places | MeshZero's radio service cannot do TLS and the broker needs it: listens on `127.0.0.1:1883` only and carries the node's connection to the broker inside TLS |
| `setup_mm_channel-keep-name.patch` | applied to his `tools/setup_mm_channel.py` | adds the MonsterMesh channel without renaming the node (set `MM_SET_OWNER=1` for his original behaviour) |
| `mpv-meshamp.conf` | `~/.config/mpv/mpv.conf` | about 8 s of buffer for the player MeshAmp starts, and rejoin on a dropped stream; other uses of mpv are untouched |

Also needed in `/opt/monstermesh/bin`: `mmd` (built from the submodule), his
`tools/mesh_relay.py` and `tools/mqtt_relay.py`, `scripts/mesh_relay_tcp.py`
from 1999 Online, and a venv at `.venv` with `meshtastic`, `paho-mqtt` and
`cryptography`.

Broker details are read from `mqtt_relay.py`'s own configuration (or
`/etc/monstermesh/config.json`); none are stored here.

Seen working once each on the device: cap on (packet reached the broker), cap
off (same), and switching both ways. Not yet tested: a second player's packet
arriving, and LoRa between two radios.
