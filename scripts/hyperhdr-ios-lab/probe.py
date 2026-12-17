"""Check the HyperHDR root upgrade and WebSocket PING/PONG."""
import base64
import hashlib
import secrets
import socket
import ssl
import sys

port, scheme, header_case, expected = sys.argv[1:]
host = f"127.0.0.1:{port}"
key = base64.b64encode(secrets.token_bytes(16)).decode()
accept = base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
headers = {"Host":host, "Origin":f"{scheme}://{host}", "Upgrade":"websocket", "Connection":"Upgrade",
           "Sec-WebSocket-Key":key, "Sec-WebSocket-Version":"13"}
with socket.create_connection(("127.0.0.1", int(port)), timeout=10) as raw:
    if scheme == "https":
        ctx = ssl.create_default_context(cafile="test-cert.pem")
        con = ctx.wrap_socket(raw, server_hostname="127.0.0.1")
    else:
        con = raw
    with con, con.makefile("rb") as reader:
        request = "GET / HTTP/1.1\r\n" + "".join(
            f"{k.lower() if header_case=='lower' else k}: {v}\r\n" for k,v in headers.items()
        ) + "\r\n"
        con.sendall(request.encode())
        status = reader.readline(8192).decode().split()[1]
        response = {}
        for _ in range(60):
            line = reader.readline(8192).strip()
            if not line:
                break
            k, val = line.decode().split(":",1)
            response[k.lower()] = val.strip()
        print(f"{port} {scheme} {header_case}: {status}; valid accept={response.get('sec-websocket-accept')==accept}", flush=True)
        assert status == expected, (status,response)
        # A valid accept header is not enough: exercise the upgraded socket.
        if expected == "101":
            assert response.get("sec-websocket-accept") == accept
            payload, mask = b"io", secrets.token_bytes(4)
            con.sendall(b"\x89\x82"+mask+bytes(v^mask[i] for i,v in enumerate(payload)))
            assert reader.read(2) == b"\x8a\x02" and reader.read(2) == payload
