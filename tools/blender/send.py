"""Run Python in the open Blender through the Blender Lab MCP add-on (localhost only).

    python tools/blender/send.py script.py
    python tools/blender/send.py -c "import bpy; result = {'version': bpy.app.version_string}"

The code must put its answer in a dict called `result`. Save the .blend first: this runs
whatever it is given, and the socket has no authentication, so it never leaves localhost.
"""
import argparse
import json
import socket
import sys


def send(code, host="127.0.0.1", port=9876, timeout=300):
    payload = json.dumps({"type": "execute", "code": code, "strict_json": False}).encode() + b"\0"
    with socket.create_connection((host, port), timeout=timeout) as conn:
        conn.sendall(payload)
        data = b""
        while not data.endswith(b"\0"):
            chunk = conn.recv(65536)
            if not chunk:
                break
            data += chunk
    return json.loads(data.rstrip(b"\0"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", nargs="?")
    parser.add_argument("-c", dest="code")
    parser.add_argument("--port", type=int, default=9876)
    args = parser.parse_args()
    code = args.code if args.code else open(args.file, encoding="utf-8").read()
    response = send(code, port=args.port)
    print(json.dumps(response, indent=2))
    sys.exit(0 if response.get("status") == "ok" else 1)


if __name__ == "__main__":
    main()
