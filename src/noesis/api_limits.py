"""Bound API bodies before JSON parsing, including requests without Content-Length."""

from starlette.responses import JSONResponse


class RequestSizeLimitMiddleware:
    def __init__(self, app, max_bytes=524288):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if (
            scope["type"] != "http" or not scope["path"].startswith("/api/")
            or scope["method"] not in {"POST", "PUT", "PATCH"}
        ):
            return await self.app(scope, receive, send)
        frames, total = [], 0
        while True:
            frame = await receive()
            if frame["type"] == "http.disconnect":
                return
            total += len(frame.get("body", b""))
            if total > self.max_bytes:
                response = JSONResponse(status_code=413, content={"detail": "API body exceeds 512 KiB."})
                return await response(scope, receive, send)
            frames.append(frame)
            if not frame.get("more_body", False):
                break
        index = 0
        async def replay():
            nonlocal index
            if index < len(frames):
                frame = frames[index]
                index += 1
                return frame
            return await receive()
        return await self.app(scope, replay, send)
