"""Check the HyperHDR root upgrade and initial read-only UI request."""
import base64
import hashlib
import json
import secrets
import socket
import ssl
import sys

port, scheme, header_case, expected = sys.argv[1:]
tls_name = "umbrel.local" if scheme == "https" else "127.0.0.1"
host = f"{tls_name}:{port}"
key = base64.b64encode(secrets.token_bytes(16)).decode()
accept = base64.b64encode(hashlib.sha1((key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
headers = {"Host":host, "Origin":f"{scheme}://{host}", "Upgrade":"websocket", "Connection":"Upgrade",
           "Sec-WebSocket-Key":key, "Sec-WebSocket-Version":"13"}
with socket.create_connection(("127.0.0.1", int(port)), timeout=10) as raw:
    if scheme == "https":
        ctx = ssl.create_default_context(cafile="test-cert.pem")
        con = ctx.wrap_socket(raw, server_hostname=tls_name)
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
            payload = b'{"command":"authorize","subcommand":"adminRequired","tan":17}'
            mask = secrets.token_bytes(4)
            con.sendall(bytes((0x81, 0x80 | len(payload))) + mask + bytes(v ^ mask[i % 4] for i,v in enumerate(payload)))
            matched = False
            for _ in range(10):
                frame = reader.read(2)
                assert len(frame) == 2, frame
                size = frame[1] & 127
                if size in (126,127):
                    size = int.from_bytes(reader.read(2 if size == 126 else 8), "big")
                body = reader.read(size)
                if frame[0] & 15 == 1:
                    message = json.loads(body)
                    if message.get("tan") == 17:
                        assert message.get("success") is True, message
                        matched = True
                        break
            assert matched, "No reply to the initial UI request"
