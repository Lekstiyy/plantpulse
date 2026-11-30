"""Lightweight read-only PostgreSQL MCP server over JSON-RPC 2.0 stdio.

Designed for Cursor / MCP clients to inspect the PlantPulse PostgreSQL database
using a strictly read-only database role (SELECT only).
"""
import json
import os
import re
import sys
from typing import Any

import psycopg
from psycopg.rows import dict_row

SERVER_INFO = {"name": "plantpulse-postgres-readonly", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "list_tables",
        "description": "List tables available in the public schema of the PlantPulse PostgreSQL database.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "get_plant_by_id",
        "description": "Fetch a single plant record and its care logs by numeric plant_id (read-only).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plant_id": {"type": "integer", "description": "Numeric ID of the plant record"}
            },
            "required": ["plant_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "query_readonly",
        "description": "Execute a single read-only SQL SELECT query inside a READ ONLY transaction.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sql": {"type": "string", "description": "Single SELECT SQL statement"}
            },
            "required": ["sql"],
            "additionalProperties": False,
        },
    },
]

FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|CALL)\b",
    re.IGNORECASE,
)


def get_dsn() -> str:
    raw = os.environ.get("MCP_DATABASE_URL") or os.environ.get("DATABASE_URL", "")
    if not raw:
        raise RuntimeError("MCP_DATABASE_URL or DATABASE_URL environment variable is required")
    return raw.replace("postgresql+psycopg://", "postgresql://")


def run_readonly_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    dsn = get_dsn()
    with psycopg.connect(dsn, row_factory=dict_row) as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")

            if name == "list_tables":
                cur.execute(
                    """
                    SELECT table_name
                    FROM information_schema.tables
                    WHERE table_schema = 'public'
                    ORDER BY table_name
                    """
                )
                rows = cur.fetchall()
                return {"tables": [r["table_name"] for r in rows]}

            if name == "get_plant_by_id":
                plant_id = int(arguments["plant_id"])
                cur.execute("SELECT * FROM plants WHERE id = %s", (plant_id,))
                plant = cur.fetchone()
                if not plant:
                    return {"found": False, "plant": None, "care_logs": []}
                cur.execute(
                    "SELECT * FROM care_logs WHERE plant_id = %s ORDER BY performed_at DESC",
                    (plant_id,),
                )
                logs = cur.fetchall()
                return {"found": True, "plant": plant, "care_logs": logs}

            if name == "query_readonly":
                query_text = str(arguments.get("sql", "")).strip().rstrip(";")
                if not query_text.lower().startswith("select"):
                    raise ValueError("Only SELECT queries are permitted")
                if ";" in query_text or FORBIDDEN_SQL_RE.search(query_text):
                    raise ValueError("Forbidden SQL keyword or multi-statement query detected")
                cur.execute(query_text)
                rows = cur.fetchall()
                return {"row_count": len(rows), "rows": rows}

            raise ValueError(f"Unknown tool: {name}")


def handle_request(req: dict[str, Any]) -> dict[str, Any] | None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = params.get("name", "")
        arguments = params.get("arguments") or {}
        try:
            payload = run_readonly_tool(tool_name, arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(payload, ensure_ascii=False, default=str, indent=2),
                        }
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"MCP error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError as exc:
            err = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(exc)}}
            sys.stdout.write(json.dumps(err) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False, default=str) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
