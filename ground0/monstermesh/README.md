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
| `…/mm-lean.py` | starts `mqtt_relay.py` unchanged, without the whole Meshtastic client it would otherwise load (13 MB on a Cardputer Zero) |
| `…/mm-node-mqtt.py` | points the node's own MQTT link at the doorway and records the node id |
| `…/mm-mqtt-tls.py` | MeshZero's radio service cannot do TLS and the broker needs it: listens on `127.0.0.1:1883` only and carries the node's connection to the broker inside TLS |
| `/usr/lib/systemd/user/ground0-monstermesh.service`, `ground0-mm-mqtt-tls.service` | run the two as your own user; the doorway runs only while the radio is in use (`mm-run` starts and stops it) |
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

## Ground0's fixes to the daemon and its relay

The daemon and the relays are GoatsAndMonkeys' code, pinned as a submodule and left
as published. Three fixes are applied on top when the package is built
(`patches/`), until they are in his repository:

- `mmd-relay-frame.patch`: the daemon read a frame from its relay into a 256-byte
  buffer whatever length the frame claimed (up to 65535). MQTT delivers packets of
  any length, so one long packet on the MonsterMesh topic stopped the daemon.
- `mmd-beacon-bounds.patch`: a daycare beacon's party count (0 to 255, from the
  sender) indexed six party slots as it came, and names were read without an end.
- `mqtt_relay-safety.patch`: the relay passes on nothing longer than a mesh packet,
  and checks that the broker's certificate is for the broker's name (that check was
  switched off).

The TLS doorway (`mm-mqtt-tls.py`) no longer carries on unverified when the broker's
certificate does not check out. For a broker of your own with a self-signed
certificate, set `MM_MQTT_INSECURE=1` for both services
(`systemctl --user edit ground0-monstermesh ground0-mm-mqtt-tls`).

`sh ground0/tests/test-monstermesh.sh` builds the daemon with the address checker
and feeds it those frames.

