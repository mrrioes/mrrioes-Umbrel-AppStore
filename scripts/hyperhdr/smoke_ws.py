#!/usr/bin/env python3
"""Validate the same WebSocket endpoint the HyperHDR browser client opens."""
import base64
import hashlib
import secrets
import socket
import sys

port = int(sys.argv[1])
key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
accept = base64.b64encode(
    hashlib.sha1(f"{key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11".encode("ascii")).digest()
).decode("ascii")
address = f"127.0.0.1:{port}"
with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
    conn.sendall(
        (
            f"GET / HTTP/1.1\r\nHost: {address}\r\nOrigin: http://{address}\r\n"
            f"Connection: Upgrade\r\nUpgrade: websocket\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")
    )
    with conn.makefile("rb") as response:
        status = response.readline(8192).decode("ascii").strip()
        headers = {}
        for _ in range(50):
            line = response.readline(8192).decode("ascii").strip()
            if not line:
                break
            name, value = line.split(":", 1)
            headers[name.lower()] = value.strip()
        if (
            status.split()[:2] != ["HTTP/1.1", "101"]
            or headers.get("upgrade", "").lower() != "websocket"
            or headers.get("sec-websocket-accept") != accept
        ):
            sys.exit(f"HyperHDR WebSocket handshake rejected: {status}")
