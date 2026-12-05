from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app


def test_remote_mcp_authentication_and_streamable_http_endpoint():
    with TestClient(app, base_url="http://localhost") as client:
        test_token = "mcp-test-token-" + ("x" * 32)
        with patch.dict("os.environ", {"MCP_API_TOKEN": test_token}):
            unauthorized = client.get("/mcp")
            initialized = client.post(
                "/mcp",
                headers={
                    "Authorization": f"Bearer {test_token}",
                    "Accept": "application/json, text/event-stream",
                },
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test-client", "version": "1.0"},
                    },
                },
            )
        with patch.dict("os.environ", {"MCP_API_TOKEN": "short-token"}):
            weak_token = client.get("/mcp")
        with patch.dict("os.environ", {}, clear=True):
            missing_token = client.get("/mcp")

    assert unauthorized.status_code == 401
    assert unauthorized.headers["www-authenticate"] == "Bearer"
    assert initialized.status_code == 200
    assert initialized.headers.get("mcp-session-id")
    assert weak_token.status_code == 503
    assert weak_token.json()["detail"] == "MCP_API_TOKEN must contain at least 32 characters."
    assert missing_token.status_code == 503
    assert missing_token.json()["detail"] == "MCP_API_TOKEN is not configured."
