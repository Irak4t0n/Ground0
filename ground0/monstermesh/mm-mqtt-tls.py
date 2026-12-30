#!/usr/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local doorway to the MonsterMesh MQTT broker for the radio node.

The radio service on the Cardputer cannot speak TLS and the broker only accepts
TLS. This listens on 127.0.0.1:1883 (this device only) and carries each
connection to the broker inside TLS. It adds nothing and reads nothing.
"""
import asyncio, os, ssl, subprocess, sys

# Where the broker is comes from mqtt_relay.py's own configuration. It is asked for
# in a process that ends, not loaded into this one: with it came the MQTT, crypto
# and Meshtastic libraries, 30 MB that this doorway then carried for good.
HERE = os.path.dirname(os.path.abspath(__file__))
ANSWER = subprocess.run([sys.executable, os.path.join(HERE, "mm-lean.py"), "broker"],
                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=120).stdout.split()
if len(ANSWER) < 2:
    sys.exit("[mqtt-tls] could not read the broker's address from mqtt_relay.py")
HOST, PORT = ANSWER[-2], int(ANSWER[-1])
# The broker has to prove it is the broker. This used to carry on unverified when its
# certificate did not check out, which is exactly what a stand-in on the same Wi-Fi
# would present, and the node's MQTT login goes through here. MM_MQTT_INSECURE=1 is
# for a broker of your own with a certificate nobody else signed.
CONTEXT = ssl.create_default_context()
if os.environ.get("MM_MQTT_INSECURE") == "1":
    CONTEXT.check_hostname = False
    CONTEXT.verify_mode = ssl.CERT_NONE

async def pipe(r, w):
    try:
        while True:
            data = await r.read(16384)
            if not data: break
            w.write(data); await w.drain()
    except Exception:
        pass
    finally:
        try: w.close()
        except Exception: pass

async def handle(cr, cw):
    try:
        ur, uw = await asyncio.wait_for(asyncio.open_connection(HOST, PORT, ssl=CONTEXT, server_hostname=HOST), 20)
    except ssl.SSLCertVerificationError as e:
        print("[mqtt-tls] refused: the broker's certificate did not check out (%s)" % (e.verify_message or "not trusted"), flush=True)
        cw.close(); return
    except Exception as e:
        print("[mqtt-tls] broker not reachable: %s" % type(e).__name__, flush=True)
        cw.close(); return
    print("[mqtt-tls] node connected through to %s:%d" % (HOST, PORT), flush=True)
    await asyncio.gather(pipe(cr, uw), pipe(ur, cw))
    print("[mqtt-tls] connection closed", flush=True)

async def main():
    server = await asyncio.start_server(handle, "127.0.0.1", 1883)
    print("[mqtt-tls] listening on 127.0.0.1:1883 for %s:%d" % (HOST, PORT), flush=True)
    async with server: await server.serve_forever()

asyncio.run(main())
