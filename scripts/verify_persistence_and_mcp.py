"""End-to-end verification of PostgreSQL persistence across server restarts and read-only MCP inspection."""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
import psycopg
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")
PYTHON = sys.executable
PORT = 8011
BASE_URL = f"http://127.0.0.1:{PORT}"


def wait_for_server(timeout: float = 15.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{BASE_URL}/api/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise RuntimeError("Uvicorn server failed to become healthy in time")


def start_server(env: dict[str, str]) -> subprocess.Popen:
    proc = subprocess.Popen(
        [PYTHON, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(PORT)],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    wait_for_server()
    return proc


def stop_server(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)


def call_mcp(requests: list[dict], env: dict[str, str]) -> list[dict]:
    payload = "\n".join(json.dumps(r) for r in requests) + "\n"
    res = subprocess.run(
        [PYTHON, str(ROOT / "scripts" / "pg_readonly_mcp.py")],
        cwd=str(ROOT),
        env=env,
        input=payload,
        capture_output=True,
        text=True,
        timeout=15,
        check=True,
    )
    return [json.loads(line) for line in res.stdout.splitlines() if line.strip()]


def main() -> int:
    env = os.environ.copy()
    ro_dsn = env.get("MCP_DATABASE_URL")
    if not ro_dsn:
        ro_user = env.get("POSTGRES_RO_USER", "plantpulse_ro")
        ro_pass = env.get("POSTGRES_RO_PASSWORD", "")
        if not ro_pass:
            raise RuntimeError("Set MCP_DATABASE_URL or POSTGRES_RO_PASSWORD in .env before running")
        db_port = env.get("POSTGRES_PORT", "5433")
        db_name = env.get("POSTGRES_DB", "plantpulse")
        ro_dsn = f"postgresql://{ro_user}:{ro_pass}@localhost:{db_port}/{db_name}"
        env["MCP_DATABASE_URL"] = ro_dsn

    print("1) Starting FastAPI server (instance #1) against PostgreSQL...")
    srv1 = start_server(env)
    try:
        create_res = httpx.post(
            f"{BASE_URL}/api/plants",
            json={
                "name": "Аглаонема Сильвер Бэй",
                "species": "Aglaonema commutatum",
                "room": "Кабинет",
                "sunlight": "medium",
                "watering_interval_days": 8,
                "moisture_level": 50,
                "health_status": "good",
                "notes": "Создано для проверки PostgreSQL и MCP",
                "favorite": True,
                "color_tag": "teal",
            },
            timeout=5.0,
        )
        create_res.raise_for_status()
        created = create_res.json()
        plant_id = created["id"]

        patch_res = httpx.patch(
            f"{BASE_URL}/api/plants/{plant_id}",
            json={"moisture_level": 77, "notes": "Обновлено перед перезапуском сервера"},
            timeout=5.0,
        )
        patch_res.raise_for_status()
        updated = patch_res.json()
        print(f"   Created & updated plant id={plant_id}, moisture={updated['moisture_level']}%")
    finally:
        stop_server(srv1)
        print("2) Stopped server instance #1.")

    print("3) Starting FastAPI server (instance #2) to verify persistence after restart...")
    srv2 = start_server(env)
    try:
        after_res = httpx.get(f"{BASE_URL}/api/plants/{plant_id}", timeout=5.0)
        after_res.raise_for_status()
        after_data = after_res.json()
        assert after_data["name"] == "Аглаонема Сильвер Бэй"
        assert after_data["moisture_level"] == 77
        assert after_data["notes"] == "Обновлено перед перезапуском сервера"
        print(f"   Verified via HTTP after restart: id={plant_id}, name='{after_data['name']}', moisture={after_data['moisture_level']}%")
    finally:
        stop_server(srv2)

    print("4) Querying the same plant id via read-only MCP stdio server...")
    mcp_responses = call_mcp(
        [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "get_plant_by_id", "arguments": {"plant_id": plant_id}},
            },
        ],
        env,
    )
    mcp_tool_text = mcp_responses[2]["result"]["content"][0]["text"]
    mcp_payload = json.loads(mcp_tool_text)
    assert mcp_payload["found"] is True
    assert mcp_payload["plant"]["id"] == plant_id
    assert mcp_payload["plant"]["name"] == after_data["name"]
    assert mcp_payload["plant"]["moisture_level"] == after_data["moisture_level"]
    print(f"   MCP match confirmed: id={mcp_payload['plant']['id']}, name='{mcp_payload['plant']['name']}', logs={len(mcp_payload['care_logs'])}")

    print("5) Verifying read-only role rejects write operations at PostgreSQL level...")
    write_rejected = False
    try:
        with psycopg.connect(ro_dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM plants WHERE id = %s", (plant_id,))
    except psycopg.errors.InsufficientPrivilege:
        write_rejected = True
    assert write_rejected, "Expected InsufficientPrivilege when deleting as read-only user"
    print("   Read-only enforcement confirmed: DELETE rejected with InsufficientPrivilege.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
