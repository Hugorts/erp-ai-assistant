"""Loopback publication shim for Docker engines that ignore internal-only ports.

No DNS, request parsing, credentials, Docker socket or destination selection.
The sole upstream is the application socket.
"""

import asyncio


async def serve():
    active = asyncio.Semaphore(40)

    async def forward(src, dst):
        while buf := await asyncio.wait_for(src.read(65536), 90):
            dst.write(buf)
            await asyncio.wait_for(dst.drain(), 15)
        if dst.can_write_eof():
            dst.write_eof()

    async def accept(client, browser):
        if active.locked():
            browser.close()
            return
        async with active:
            upstream = None
            try:
                server, upstream = await asyncio.wait_for(
                    asyncio.open_unix_connection("/opt/assistant/run/api.sock"), 4
                )
                tasks = [
                    asyncio.create_task(forward(client, upstream)),
                    asyncio.create_task(forward(server, browser)),
                ]
                try:
                    await asyncio.gather(*tasks)
                finally:
                    for task in tasks:
                        task.cancel()
            except (OSError, TimeoutError, RuntimeError):
                pass
            finally:
                browser.close()
                if upstream:
                    upstream.close()

    gateway = await asyncio.start_server(accept, "0.0.0.0", 8000, backlog=40)
    async with gateway:
        await gateway.serve_forever()


asyncio.run(serve())
