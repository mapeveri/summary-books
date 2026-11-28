import asyncio
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict[str, str]
    body: bytes

    @property
    def text(self) -> str:
        return self.body.decode()


def request(app, method, url, body=b"", content_type=None):
    location = urlsplit(url)
    headers = [(b"host", b"localhost")]
    if content_type:
        headers.append((b"content-type", content_type.encode()))
    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.4"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": location.path,
        "query_string": location.query.encode(),
        "headers": headers,
        "server": ("localhost", 80),
    }
    messages = []

    received = False

    async def receive():
        nonlocal received
        if received:
            await asyncio.Future()
        received = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(message):
        messages.append(message)

    async def exchange():
        task = asyncio.ensure_future(app(scope, receive, send))
        for _ in range(500):
            if task.done():
                break
            await asyncio.sleep(.01)
        else:
            task.cancel()
        await task

    asyncio.run(exchange())
    start = messages[0]
    return Response(
        start["status"],
        {key.decode(): value.decode() for key, value in start["headers"]},
        b"".join(message.get("body", b"") for message in messages[1:]),
    )


def submit_form(app, url, **fields):
    return request(app, "POST", url, urlencode(fields).encode(), "application/x-www-form-urlencoded")


def upload_pdf(app, filename, content):
    boundary = "test-upload-boundary"
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        "Content-Type: application/pdf\r\n\r\n"
    ).encode() + content + f"\r\n--{boundary}--\r\n".encode()
    return request(app, "POST", "/books", body, f"multipart/form-data; boundary={boundary}")
