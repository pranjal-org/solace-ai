import uuid

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from solace.config import Settings
from solace.db.models import Message, Thread
from solace.main import create_app


async def test_thread_crud_lifecycle(async_client: AsyncClient) -> None:
    empty = await async_client.get("/api/threads")
    assert empty.status_code == 200
    assert empty.json() == {"items": [], "total": 0, "limit": 50, "offset": 0}

    created_res = await async_client.post("/api/threads", json={})
    assert created_res.status_code == 201
    created = created_res.json()
    assert created["title"] == "New chat"
    assert created["title_is_auto"] is True
    thread_id = created["id"]

    get_res = await async_client.get(f"/api/threads/{thread_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == thread_id

    patch_res = await async_client.patch(
        f"/api/threads/{thread_id}",
        json={"title": "  My renamed thread  "},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["title"] == "My renamed thread"
    assert patch_res.json()["title_is_auto"] is False

    search_res = await async_client.get("/api/threads", params={"q": "renamed"})
    assert search_res.status_code == 200
    assert search_res.json()["total"] == 1

    del_res = await async_client.delete(f"/api/threads/{thread_id}")
    assert del_res.status_code == 204

    missing_res = await async_client.get(f"/api/threads/{thread_id}")
    assert missing_res.status_code == 404


async def test_list_thread_messages_endpoint(
    async_client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    thread = Thread(title="With messages")
    thread.messages.append(Message(role="user", blocks=[{"type": "text", "text": "Ping"}]))
    thread.messages.append(Message(role="assistant", blocks=[{"type": "text", "text": "Pong"}]))
    db_session.add(thread)
    await db_session.commit()

    res = await async_client.get(f"/api/threads/{thread.id}/messages")
    assert res.status_code == 200
    body = res.json()
    assert body["total"] == 2
    assert [m["blocks"] for m in body["items"]] == [
        [{"type": "text", "text": "Ping"}],
        [{"type": "text", "text": "Pong"}],
    ]

    del_res = await async_client.delete(f"/api/threads/{thread.id}")
    assert del_res.status_code == 204

    after_del = await async_client.get(f"/api/threads/{thread.id}/messages")
    assert after_del.status_code == 404


async def test_validation_and_not_found_errors(async_client: AsyncClient) -> None:
    missing_id = str(uuid.uuid4())
    assert (await async_client.get(f"/api/threads/{missing_id}")).status_code == 404
    assert (
        await async_client.patch(
            f"/api/threads/{missing_id}", json={"title": "Updated"}
        )
    ).status_code == 404
    assert (await async_client.delete(f"/api/threads/{missing_id}")).status_code == 404

    assert (await async_client.get("/api/threads/not-a-uuid")).status_code == 422

    too_long = "a" * 51
    assert (
        await async_client.post("/api/threads", json={"title": too_long})
    ).status_code == 422

    created = (await async_client.post("/api/threads", json={"title": "Valid"})).json()
    assert (
        await async_client.patch(
            f"/api/threads/{created['id']}", json={"title": "   "}
        )
    ).status_code == 422
    assert (
        await async_client.patch(
            f"/api/threads/{created['id']}", json={"title": too_long}
        )
    ).status_code == 422


async def test_hosted_mode_sanitizes_unhandled_exceptions() -> None:
    app = create_app(Settings(_env_file=None, runtime_mode="hosted"))

    @app.get("/_boom")
    async def boom() -> None:
        raise RuntimeError("secret stack info")

    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        res = await client.get("/_boom")

    assert res.status_code == 500
    assert res.json() == {"detail": "Internal server error"}
    assert "secret stack info" not in res.text
