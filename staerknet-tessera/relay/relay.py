import asyncio


async def copy(reader, writer):
    while data := await reader.read(65536):
        writer.write(data)
        await writer.drain()
    if writer.can_write_eof():
        writer.write_eof()


async def relay(reader, writer):
    upstream = None
    try:
        source, upstream = await asyncio.open_connection('127.0.0.1', 8099)
        await asyncio.gather(copy(reader, upstream), copy(source, writer))
    except (ConnectionError, OSError):
        pass
    finally:
        if upstream:
            upstream.close()
        writer.close()


async def main():
    server = await asyncio.start_server(relay, '0.0.0.0', 18099)
    async with server:
        await server.serve_forever()


if __name__ == '__main__':
    asyncio.run(main())
