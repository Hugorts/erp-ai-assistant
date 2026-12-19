"""ASGI body ceiling before JSON parsing and a bounded single-user request budget."""

import re
from collections import deque
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse

LIMIT = 8192
HEADERS = {
    "content-security-policy": "default-src 'self'; base-uri 'none'; script-src 'self'; style-src 'self'; object-src 'none'; frame-ancestors 'none'; connect-src 'self'; form-action 'none'",
    "referrer-policy": "no-referrer",
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "permissions-policy": "camera=(), microphone=(), geolocation=()",
    "cache-control": "no-store",
}


def reject(detail, status):
    return JSONResponse({"detail": detail}, status_code=status, headers=HEADERS)


class LocalOnly:
    def __init__(self, app):
        self.app = app
        self.recent = deque()

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        host = headers.get("host", "").lower()
        origin = headers.get("origin")
        if (
            not re.fullmatch(r"(?:localhost|127\.0\.0\.1)(?::\d{1,5})?", host)
            or (origin and origin != f"{scope['scheme']}://{host}")
            or headers.get("sec-fetch-site") == "cross-site"
        ):
            return await reject("Доступ открыт только из локального интерфейса.", 403)(scope, receive, send)

        if scope["method"] in {"POST", "DELETE"}:
            if headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                return await reject("Нужен JSON.", 415)(scope, receive, send)
            now = monotonic()
            while self.recent and self.recent[0] <= now - 60:
                self.recent.popleft()
            if len(self.recent) >= 60:
                return await reject("Слишком много запросов. Повторите через минуту.", 429)(
                    scope, receive, send
                )
            self.recent.append(now)
            path = scope["path"]
            maximum = (
                65536
                if path == "/api/v3/knowledge"
                or (path.startswith("/api/v3/knowledge/") and path.endswith("/edit"))
                else LIMIT
            )
            body = bytearray()
            while True:
                chunk = await receive()
                if chunk["type"] == "http.disconnect":
                    return
                part = chunk.get("body", b"")
                if len(body) + len(part) > maximum:
                    return await reject("Слишком большой запрос.", 413)(scope, receive, send)
                body.extend(part)
                if not chunk.get("more_body"):
                    break
            original = receive
            pending = True

            async def replay():
                nonlocal pending
                if pending:
                    pending = False
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await original()

            receive = replay

        started = False

        async def secured(event):
            nonlocal started
            if event["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=event).update(HEADERS)
            await send(event)

        try:
            await self.app(scope, receive, secured)
        except Exception:
            if started:
                raise RuntimeError("The response was interrupted.") from None
            # One outward message, with neither traceback nor user content.
            await reject("Запрос не выполнен. Начните новый диалог или повторите позже.", 500)(
                scope, receive, send
            )
