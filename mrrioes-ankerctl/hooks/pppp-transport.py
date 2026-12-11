"""Copy TCP bytes between the app bridge and the host loopback backend."""
import asyncio
import os
from pathlib import Path
import sys

SOCKET = Path("/run/anker-transport/backend.sock")
PORT = 4470
MAX_CONNECTIONS = 64


async def pump(source, destination):
    while data := await source.read(65536):
        destination.write(data)
        await destination.drain()
    destination.write_eof()


async def run(side):
    active = 0

    async def relay(reader, writer):
        nonlocal active
        if active >= MAX_CONNECTIONS:
            writer.close()
            return
        active += 1
        upstream_writer = None
        tasks = []
        try:
            if side == "host":
                upstream = asyncio.open_connection("127.0.0.1", PORT)
            else:
                upstream = asyncio.open_unix_connection(SOCKET)
            upstream_reader, upstream_writer = await asyncio.wait_for(upstream, timeout=3)
            tasks = [
                asyncio.create_task(pump(reader, upstream_writer)),
                asyncio.create_task(pump(upstream_reader, writer)),
            ]
            await asyncio.gather(*tasks)
        except (OSError, TimeoutError):
            pass
        finally:
            for task in tasks:
                task.cancel()
            for stream in (writer, upstream_writer):
                if stream is not None:
                    stream.close()
            active -= 1

    if side == "host":
        os.umask(0o177)
        SOCKET.unlink(missing_ok=True)
        listener = await asyncio.start_unix_server(relay, path=SOCKET)
    else:
        listener = await asyncio.start_server(relay, host="0.0.0.0", port=PORT)
    async with listener:
        await listener.serve_forever()


if __name__ == "__main__":
    side, = sys.argv[1:]
    if side not in {"host", "bridge"}:
        raise SystemExit("Expected host or bridge")
    asyncio.run(run(side))
