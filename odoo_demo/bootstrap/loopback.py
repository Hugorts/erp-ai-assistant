"""Loopback publication shim for Docker engines that ignore internal-only ports.

No DNS, request parsing, credentials, Docker socket or destination selection.
The sole upstream is the Odoo web process on the private bridge.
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
                server, upstream = await asyncio.wait_for(asyncio.open_connection("10.211.197.4", 8069), 4)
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

    gateway = await asyncio.start_server(accept, "10.192.19.3", 8069, backlog=40)
    async with gateway:
        await gateway.serve_forever()


asyncio.run(serve())
