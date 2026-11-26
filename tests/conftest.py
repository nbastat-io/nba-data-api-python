from __future__ import annotations

import json
from typing import Callable, List

import httpx
import pytest

from nbastat import NBAStat


class Recorder:
    """An httpx transport that answers from a handler and remembers every request."""

    def __init__(self) -> None:
        self.requests: List[httpx.Request] = []
        self.handler: Callable[[httpx.Request], httpx.Response] = lambda request: ok([])

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.handler(request)


def ok(data, meta=None, headers=None, status=200) -> httpx.Response:
    body = {"data": data, "request_id": "00000000-0000-4000-8000-000000000000"}
    if meta is not None:
        body["meta"] = meta
    return httpx.Response(status, content=json.dumps(body), headers={
        "Content-Type": "application/json", **(headers or {})
    })


def error(status, code, message="nope", headers=None, details=None) -> httpx.Response:
    err = {"code": code, "message": message}
    if details:
        err["details"] = details
    return httpx.Response(status, json={"error": err, "request_id": "req-1"}, headers=headers or {})


def meta(page=1, total_pages=1, per_page=25, total=None):
    return {"page": page, "per_page": per_page, "total": total if total is not None else per_page * total_pages,
            "total_pages": total_pages}


@pytest.fixture
def recorder() -> Recorder:
    return Recorder()


@pytest.fixture
def client(recorder: Recorder) -> NBAStat:
    http = httpx.Client(transport=httpx.MockTransport(recorder))
    nba = NBAStat("test-token", http_client=http)
    nba._sleep = lambda seconds: None
    return nba
