from scripts.pg_readonly_mcp import handle_request


def test_mcp_initialize_and_tools_list():
    init_resp = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
    assert init_resp["result"]["serverInfo"]["name"] == "plantpulse-postgres-readonly"

    list_resp = handle_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
    tool_names = [t["name"] for t in list_resp["result"]["tools"]]
    assert "get_plant_by_id" in tool_names
    assert "query_readonly" in tool_names
    assert "list_tables" in tool_names


def test_mcp_rejects_mutating_sql(monkeypatch):
    monkeypatch.setenv("MCP_DATABASE_URL", "postgresql://user:pass@localhost:5432/db")
    # Avoid real DB connection by verifying SQL guard runs after connect or raises cleanly;
    # Here we test the guard regex directly too:
    from scripts.pg_readonly_mcp import FORBIDDEN_SQL_RE

    assert FORBIDDEN_SQL_RE.search("DELETE FROM plants WHERE id = 1")
    assert FORBIDDEN_SQL_RE.search("UPDATE plants SET name = 'x'")
    assert FORBIDDEN_SQL_RE.search("DROP TABLE plants")
    assert not FORBIDDEN_SQL_RE.search("SELECT id, name FROM plants WHERE id = 1")
