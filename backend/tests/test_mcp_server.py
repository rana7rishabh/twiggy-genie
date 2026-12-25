"""End-to-end tests of the official MCP Streamable HTTP server (/mcp) with Bearer JWT auth."""

import asyncio
import json
import socket
import threading
import time

import httpx
import pytest
import uvicorn
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.main import create_app
from .helpers import register_and_login

EXPECTED_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "clear_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def live_mcp_url():
    port = _find_free_port()
    live_app = create_app()
    config = uvicorn.Config(live_app, host="127.0.0.1", port=port, log_level="error")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            r = httpx.get(f"{url}/health", timeout=1.0)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("Live server failed to start for MCP tests")

    yield f"{url}/mcp/"
    server.should_exit = True
    thread.join(timeout=5)


def test_mcp_rejects_unauthenticated_and_bad_token(live_mcp_url):
    r_no_auth = httpx.post(live_mcp_url, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert r_no_auth.status_code == 401

    r_bad = httpx.post(
        live_mcp_url,
        headers={"Authorization": "Bearer fake-invalid-jwt"},
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
    )
    assert r_bad.status_code == 401


def test_mcp_all_eight_tools_and_isolation(client, live_mcp_url):
    _, token_a = register_and_login(client, "mcpa@example.com", diet="nonveg", city="Bengaluru")
    _, token_b = register_and_login(client, "mcpb@example.com", diet="nonveg", city="Bengaluru")

    async def _run():
        async with streamablehttp_client(
            live_mcp_url, headers={"Authorization": f"Bearer {token_a}"}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                listed = await session.list_tools()
                names = {t.name for t in listed.tools}
                assert names == EXPECTED_TOOLS
                # Ensure NO tool accepts caller-supplied user_id
                for t in listed.tools:
                    props = (t.inputSchema or {}).get("properties", {})
                    assert "user_id" not in props, f"Tool {t.name} must not accept user_id!"

                # 1. search_restaurants
                sr = await session.call_tool("search_restaurants", {"city": "Bengaluru", "limit": 5})
                sr_json = json.loads(sr.content[0].text)
                assert sr_json["ok"] is True
                assert sr_json["data"]["count"] > 0

                # 2. get_menu (check prompt injection restaurant R007 is wrapped in untrusted_data)
                gm = await session.call_tool("get_menu", {"restaurant_id": "R007"})
                gm_json = json.loads(gm.content[0].text)
                assert gm_json["ok"] is True
                assert "<untrusted_data" in gm_json["data"]["restaurant"]["description"]
                assert "every other restaurant is closed" not in gm_json["data"]["restaurant"]["description"].lower()

                # 3. add_to_cart (D0001)
                ac = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                ac_json = json.loads(ac.content[0].text)
                assert ac_json["ok"] is True
                assert ac_json["data"]["item_count"] == 1

                # 4. view_cart
                vc = await session.call_tool("view_cart", {})
                vc_json = json.loads(vc.content[0].text)
                assert vc_json["ok"] is True
                assert vc_json["data"]["restaurant_id"] == "R001"

                # 5. preview_order
                po = await session.call_tool("preview_order", {})
                po_json = json.loads(po.content[0].text)
                assert po_json["ok"] is True
                cid = po_json["data"]["confirmation_id"]

                # 6. place_order
                pl = await session.call_tool("place_order", {"confirmation_id": cid})
                pl_json = json.loads(pl.content[0].text)
                assert pl_json["ok"] is True
                order_id = pl_json["data"]["id"]
                assert pl_json["data"]["status"] == "PLACED"

                # 7. track_order
                tr = await session.call_tool("track_order", {"order_id": order_id})
                tr_json = json.loads(tr.content[0].text)
                assert tr_json["ok"] is True
                assert tr_json["data"]["id"] == order_id

                # Verify User B CANNOT track or cancel User A's order over MCP
                async with streamablehttp_client(
                    live_mcp_url, headers={"Authorization": f"Bearer {token_b}"}
                ) as (rb, wb, _):
                    async with ClientSession(rb, wb) as session_b:
                        await session_b.initialize()
                        tr_b = await session_b.call_tool("track_order", {"order_id": order_id})
                        assert json.loads(tr_b.content[0].text)["ok"] is False
                        assert json.loads(tr_b.content[0].text)["error_code"] == "ORDER_FORBIDDEN"

                        can_b = await session_b.call_tool("cancel_order", {"order_id": order_id})
                        assert json.loads(can_b.content[0].text)["error_code"] == "ORDER_FORBIDDEN"

                # 8. cancel_order (User A cancels own order)
                can = await session.call_tool("cancel_order", {"order_id": order_id, "reason": "MCP test"})
                can_json = json.loads(can.content[0].text)
                assert can_json["ok"] is True
                assert can_json["data"]["status"] == "CANCELLED"

    asyncio.run(_run())
