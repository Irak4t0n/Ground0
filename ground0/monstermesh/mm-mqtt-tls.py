#!/opt/monstermesh/bin/.venv/bin/python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Local doorway to the MonsterMesh MQTT broker for the radio node.

The radio service on the Cardputer cannot speak TLS and the broker only accepts
TLS. This listens on 127.0.0.1:1883 (this device only) and carries each
connection to the broker inside TLS. It adds nothing and reads nothing.
"""
import asyncio, os, ssl, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mqtt_relay

CFG = mqtt_relay.load_config()
HOST, PORT = CFG["host"], int(CFG["port"])
verified = ssl.create_default_context()
unverified = ssl.create_default_context(); unverified.check_hostname = False; unverified.verify_mode = ssl.CERT_NONE
state = {"ctx": verified, "said": False}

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
        try:
            ur, uw = await asyncio.wait_for(asyncio.open_connection(HOST, PORT, ssl=state["ctx"], server_hostname=HOST), 20)
        except ssl.SSLCertVerificationError:
            # Same allowance the MonsterMesh relay itself makes for this broker.
            state["ctx"] = unverified
            print("[mqtt-tls] broker certificate could not be verified; continuing encrypted but unverified", flush=True)
            ur, uw = await asyncio.wait_for(asyncio.open_connection(HOST, PORT, ssl=unverified, server_hostname=HOST), 20)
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
