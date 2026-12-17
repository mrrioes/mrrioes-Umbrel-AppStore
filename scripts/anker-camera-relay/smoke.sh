#!/usr/bin/env bash
set -euo pipefail
image=${1:?pass the tested companion image}
fixture="$PWD/mrrioes-ankerctl/camera-relay/test_relay.py"
transport="$PWD/mrrioes-ankerctl/hooks/pppp-transport.py"
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --user 1000:1000 --pids-limit 24 --memory 96m --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m \
  -v "$fixture:/tests/test_relay.py:ro" -v "$transport:/tests/pppp-transport.py:ro" \
  --entrypoint python3 "$image" -B - <<'PY'
import asyncio
import importlib.util
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location('relay', '/opt/camera-relay.py')
relay = importlib.util.module_from_spec(spec)
sys.modules['relay'] = relay
spec.loader.exec_module(relay)
async def check_transport(path):
    async def echo(reader, writer):
        request = await reader.read()
        writer.write(b"reply:" + request)
        await writer.drain()
        writer.close()
        await writer.wait_closed()

    fixture = '/tests/pppp-transport.py'
    host = runpy.run_path(fixture)['run']
    bridge = runpy.run_path(fixture)['run']
    host.__globals__['SOCKET'] = path
    bridge.__globals__['SOCKET'] = path
    async with await asyncio.start_server(echo, '127.0.0.1', 0) as server:
        host.__globals__['PORT'] = server.sockets[0].getsockname()[1]
        assert bridge.__globals__['PORT'] == 4470
        tasks = [asyncio.create_task(host('host')), asyncio.create_task(bridge('bridge'))]
        try:
            for _ in range(50):
                for task in tasks:
                    if task.done():
                        task.result()
                if path.is_socket():
                    try:
                        reader, writer = await asyncio.open_connection('127.0.0.1', 4470)
                        break
                    except ConnectionRefusedError:
                        pass
                await asyncio.sleep(.02)
            else:
                raise RuntimeError('Transport did not start')
            try:
                writer.write(b'camera transport fixture')
                await writer.drain()
                writer.write_eof()
                assert await asyncio.wait_for(reader.read(), 3) == b'reply:camera transport fixture'
            finally:
                writer.close()
                await writer.wait_closed()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)


with tempfile.TemporaryDirectory() as directory:
    original_umask = os.umask(0o077)
    try:
        # The real host transport sets a process-wide socket umask.
        asyncio.run(check_transport(Path(directory) / 'backend.sock'))
    finally:
        os.umask(original_umask)

tests = runpy.run_path('/tests/test_relay.py')
suite = unittest.defaultTestLoader.loadTestsFromTestCase(tests['RelayTest'])
assert suite.countTestCases() > 0
sys.exit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
PY
