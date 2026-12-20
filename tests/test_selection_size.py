"""The selection route limits body bytes before JSON decoding."""

import pytest
from fastapi import Request
from httpx2 import ASGITransport, AsyncClient

from app.main import create_app


@pytest.mark.anyio
@pytest.mark.parametrize("streamed", [False, True], ids=["content-length", "stream"])
async def test_selection_byte_limit(tmp_path, monkeypatch, streamed):
    transport = ASGITransport(app=create_app(tmp_path / "runs.db"))

    async def chunks(body):
        yield body[:512]
        yield body[512:]

    async def unexpected_decode(self):
        pytest.fail("Oversized selection reached JSON decoding")

    async with AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:

        async def select(size):
            body = b'{"scenario":"rate-limit"}'.ljust(size)
            response = await client.post(
                "/api/runs",
                headers={"Content-Type": "application/json"},
                content=chunks(body) if streamed else body,
            )
            assert ("content-length" not in response.request.headers) == streamed
            return response

        saved = await select(1024)
        assert saved.status_code == 201
        assert saved.json()["scenario"] == "rate-limit"
        export = await client.get("/api/runs/1/evidence")
        assert export.json()["report"] == saved.json()

        with monkeypatch.context() as patch:
            patch.setattr(Request, "json", unexpected_decode)
            rejected = await select(1025)
        assert rejected.status_code == 413
        if streamed:
            assert rejected.json() == {"detail": "Content Too Large"}
        else:
            assert rejected.text == "Content Too Large"

        rows = (await client.get("/api/runs")).json()["items"]
        assert [row["id"] for row in rows] == [1]
        assert (await client.get("/api/runs/1")).json() == saved.json()
        assert (await client.get("/api/runs/1/evidence")).content == export.content
