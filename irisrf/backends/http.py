"""Tiny stdlib HTTP helpers (no SDK dependencies; every base URL is configurable, which also makes testing easy)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
import uuid


class HttpError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status, self.body = status, body


def request(url: str, data: bytes | None = None, headers: dict | None = None, timeout: float = 30.0,
            method: str | None = None) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode(errors="replace")) from None


def post_json(url: str, body: dict, headers: dict | None = None, timeout: float = 30.0) -> dict:
    h = {"Content-Type": "application/json", **(headers or {})}
    return json.loads(request(url, json.dumps(body).encode(), h, timeout))


def post_json_raw(url: str, body: dict, headers: dict | None = None, timeout: float = 30.0) -> bytes:
    h = {"Content-Type": "application/json", **(headers or {})}
    return request(url, json.dumps(body).encode(), h, timeout)


def get_json(url: str, headers: dict | None = None, timeout: float = 10.0) -> dict:
    return json.loads(request(url, None, headers, timeout))


def post_multipart(url: str, fields: dict[str, str], file_field: str, filename: str, file_bytes: bytes,
                   content_type: str = "audio/wav", headers: dict | None = None, timeout: float = 30.0) -> dict:
    b = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode())
    parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\n"
                 f"Content-Type: {content_type}\r\n\r\n".encode() + file_bytes + b"\r\n")
    parts.append(f"--{b}--\r\n".encode())
    h = {"Content-Type": f"multipart/form-data; boundary={b}", **(headers or {})}
    return json.loads(request(url, b"".join(parts), h, timeout))


def bearer(key: str) -> dict:
    return {"Authorization": f"Bearer {key}"} if key else {}
