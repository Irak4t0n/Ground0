#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Run one of MonsterMesh's Python helpers without the whole Meshtastic client.

  mm-lean.py                      -> mqtt_relay.py (what the daemon starts)
  mm-lean.py broker               -> print the broker's host and port, one a line

mqtt_relay.py needs three message definitions out of the `meshtastic` package.
Importing anything from that package first runs the package itself, and that
loads the complete radio client: serial ports, HTTP, tables, some 350 modules.
On a Cardputer Zero that is 13 MB of memory and most of a second, for as long
as the relay runs, on a device with 400 MB. Here the package is entered in
Python's module table as an empty shelf with the right folder, so its message
definitions load and the rest does not. mqtt_relay.py itself is run unchanged.

When mqtt_relay.py ends badly (the broker cannot be reached and it gives up
after five tries, a library is missing, an error), the daemon starts it again at
once: a 30 MB program started over and over for as long as the cause lasts. Here
the next try waits first (half a minute, then one, two, four, eight, at most ten
minutes), in a process that has loaded nothing yet, and what the daemon sends
meanwhile is read and dropped so that the daemon never blocks on a full pipe.
After ten minutes of running, the waits start from the beginning.

If the definitions do not load that way (a Meshtastic version laid out
differently), the shelf is taken away again and everything loads as it always did.
"""
import importlib.util
import os
import runpy
import select
import sys
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))


def lean_meshtastic():
    if "meshtastic" in sys.modules:
        return
    try:
        spec = importlib.util.find_spec("meshtastic")
        folders = list(spec.submodule_search_locations or []) if spec else []
        if not folders:
            return
        shelf = types.ModuleType("meshtastic")
        shelf.__path__ = folders
        sys.modules["meshtastic"] = shelf
        try:
            from meshtastic.protobuf import mqtt_pb2, mesh_pb2, portnums_pb2  # noqa: F401
        except ImportError:
            from meshtastic import mqtt_pb2, mesh_pb2, portnums_pb2  # noqa: F401
    except Exception:
        for name in [n for n in sys.modules if n == "meshtastic" or n.startswith("meshtastic.")]:
            del sys.modules[name]


WAIT_ENV = "MM_RELAY_FAILS"
WORKED = 600             # seconds; a relay that ran this long had a connection
FIRST_WAIT, LONGEST_WAIT = 30, 600


def wait_for(failures):
    """Seconds to wait after this many tries in a row that found no broker."""
    if failures <= 0:
        return 0
    return min(FIRST_WAIT * 2 ** min(failures - 1, 10), LONGEST_WAIT)


def read_all(fd, count):
    data = b""
    while len(data) < count:
        piece = os.read(fd, count - len(data))
        if not piece:
            return None
        data += piece
    return data


def sit_out(seconds, fd=0):
    """Wait, reading and dropping the daemon's frames whole. False: the daemon is gone."""
    until = time.monotonic() + seconds
    while True:
        left = until - time.monotonic()
        if left <= 0:
            return True
        try:
            ready = select.select([fd], [], [], left)[0]
        except (OSError, ValueError):
            time.sleep(left)
            return True
        if ready:
            head = read_all(fd, 6)
            if head is None or read_all(fd, int.from_bytes(head[4:6], "big")) is None:
                return False


def failures_so_far():
    try:
        return max(0, min(int(os.environ.get(WAIT_ENV, "0")), 64))
    except ValueError:
        return 0


def run_relay():
    failures = failures_so_far()
    wait = wait_for(failures)
    if wait:
        sys.stderr.write("[mm-lean] the relay ended %d time(s) in a row; next try in %d s\n" % (failures, wait))
        sys.stderr.flush()
        if not sit_out(wait):
            sys.exit(0)
    lean_meshtastic()
    target = os.path.join(HERE, "mqtt_relay.py")
    argv = list(sys.argv)
    sys.argv[0] = target
    sys.path.insert(0, HERE)
    began = time.monotonic()
    code = 0
    try:
        runpy.run_path(target, run_name="__main__")
    except SystemExit as stop:
        code = stop.code
    except Exception:
        import traceback
        traceback.print_exc()
        code = 1
    if not code:
        sys.exit(0)
    # It ended badly: no broker (4), a library missing (3), an error nobody foresaw.
    # The daemon would start it again at once, whatever the reason. Start over
    # here instead, as a new, empty program: the wait is then spent at a quarter
    # of the memory, and the daemon sees one relay that is still trying.
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except (OSError, ValueError):
        pass
    os.environ[WAIT_ENV] = "1" if time.monotonic() - began > WORKED else str(failures + 1)
    try:
        os.execv(sys.executable, [sys.executable, os.path.abspath(__file__)] + argv[1:])
    except OSError:
        sys.exit(code)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "broker":
        lean_meshtastic()
        sys.path.insert(0, HERE)
        import mqtt_relay
        config = mqtt_relay.load_config()
        print(config["host"])
        print(int(config["port"]))
    else:
        run_relay()
