# MonsterMesh daemon on the Cardputer Zero

What the `ground0` package installs to run GoatsAndMonkeys' MonsterMesh daemon
(`mmd`, from the `monster_mesh` submodule) beside Ground0.

It is **off until you switch it on**:

```
ground0 monstermesh on        # start it now and at every login
ground0 monstermesh off
ground0 monstermesh status
```

Switching it on does two things you should know about. With the LoRa cap on,
it adds a "MonsterMesh" channel to this device's radio node as a secondary
channel, and points the node's own MQTT link at a doorway on this device (your
node keeps its name; the primary channel is never sent to MQTT). And it talks
to the MonsterMesh MQTT broker over the internet.

| Situation | MonsterMesh channel travels by |
|---|---|
| LoRa cap on, radio in MESH | LoRa through MeshZero, and MQTT from the node at the same time |
| No cap, or radio handed to another app | MQTT only, straight from the daemon |

The daemon checks every 15 seconds and restarts itself in the other mode when
the cap goes on or off.

| Installed file | Purpose |
|---|---|
| `/usr/lib/ground0/monstermesh/mmd` | the daemon, built by `build-mmd.sh` from the submodule |
| `…/mm-run` | picks the mode, sets the channel up once, restarts the daemon when the cap goes on or off |
| `…/mesh_relay.py`, `mqtt_relay.py`, `setup_mm_channel.py` | his helpers from `monster_mesh_pi/tools`; the last carries `setup_mm_channel-keep-name.patch` (the node keeps its name unless `MM_SET_OWNER=1`) |
| `…/mesh_relay_tcp.py` | from 1999 Online: runs those helpers against MeshZero over TCP |
| `…/mm-node-mqtt.py` | points the node's own MQTT link at the doorway and records the node id |
| `…/mm-mqtt-tls.py` | MeshZero's radio service cannot do TLS and the broker needs it: listens on `127.0.0.1:1883` only and carries the node's connection to the broker inside TLS |
| `/usr/lib/systemd/user/ground0-monstermesh.service`, `ground0-mm-mqtt-tls.service` | run the two as your own user |
| `/usr/share/ground0/mpv-meshamp.conf` | about 8 s of buffer for the player MeshAmp starts, and rejoin on a dropped stream; included from `/etc/mpv/mpv.conf`, other uses of mpv are untouched |

State (channel set up, node id, saves) is kept in `~/.local/state/monstermesh`.
The helpers use the system's Python libraries: `python3-meshtastic`,
`python3-paho-mqtt` and `python3-cryptography` (installed with the package as
recommended packages). Set `MM_VENV` in the service to use a venv instead.

Broker details are read from `mqtt_relay.py`'s own configuration (or
`/etc/monstermesh/config.json`); none are stored in Ground0's own files.

Seen working on one device: cap on (packet reached the broker), cap off (same),
and switching both ways. Not yet tested: a second player's packet arriving, and
LoRa between two radios.
