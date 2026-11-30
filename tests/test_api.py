from datetime import datetime, timedelta, timezone
import base64

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import get_settings
from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("APP_AUTH_USER", "")
    monkeypatch.setenv("APP_AUTH_PASS", "")
    get_settings.cache_clear()

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=engine)
    get_settings.cache_clear()


def test_health_endpoint(client: TestClient):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "database": "connected"}


def test_create_read_update_delete_plant_flow(client: TestClient):
    # Create
    create_res = client.post(
        "/api/plants",
        json={
            "name": "Монстера Тай Констеллейшн",
            "species": "Monstera deliciosa",
            "room": "Гостиная",
            "sunlight": "bright_indirect",
            "watering_interval_days": 7,
            "moisture_level": 55,
            "health_status": "thriving",
            "notes": "Любит умеренный полив",
            "favorite": True,
            "color_tag": "emerald",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    plant_id = created["id"]
    assert created["name"] == "Монстера Тай Констеллейшн"
    assert created["days_until_watering"] == 7
    assert created["urgency_status"] == "hydrated"
    assert len(created["care_logs"]) == 1

    # List & Search
    list_res = client.get("/api/plants", params={"q": "Тай Констеллейшн"})
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["id"] == plant_id

    # Update
    patch_res = client.patch(
        f"/api/plants/{plant_id}",
        json={"room": "Кабинет", "moisture_level": 40, "health_status": "good"},
    )
    assert patch_res.status_code == 200
    updated = patch_res.json()
    assert updated["room"] == "Кабинет"
    assert updated["moisture_level"] == 40
    assert updated["health_status"] == "good"

    # Detail
    detail_res = client.get(f"/api/plants/{plant_id}")
    assert detail_res.status_code == 200
    assert detail_res.json()["room"] == "Кабинет"

    # Delete
    del_res = client.delete(f"/api/plants/{plant_id}")
    assert del_res.status_code == 204
    assert client.get(f"/api/plants/{plant_id}").status_code == 404


def test_watering_overdue_and_care_logs(client: TestClient):
    overdue_date = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    res = client.post(
        "/api/plants",
        json={
            "name": "Спатифиллум",
            "room": "Спальня",
            "watering_interval_days": 5,
            "last_watered_at": overdue_date,
            "moisture_level": 18,
        },
    )
    assert res.status_code == 201
    plant = res.json()
    assert plant["urgency_status"] == "overdue"
    assert plant["days_until_watering"] == -5

    # Add misting log
    log_res = client.post(
        f"/api/plants/{plant['id']}/care-logs",
        json={"action_type": "mist", "note": "Опрыскали тёплой водой", "moisture_after": 30},
    )
    assert log_res.status_code == 201
    assert log_res.json()["moisture_level"] == 30
    assert len(log_res.json()["care_logs"]) == 2

    # Bulk water overdue
    bulk_res = client.post("/api/plants/water-overdue")
    assert bulk_res.status_code == 200
    assert bulk_res.json()["watered_count"] == 1
    assert plant["id"] in bulk_res.json()["plant_ids"]

    # Check updated urgency
    after = client.get(f"/api/plants/{plant['id']}").json()
    assert after["urgency_status"] == "hydrated"
    assert after["moisture_level"] >= 85


def test_validation_errors_and_not_found(client: TestClient):
    # Blank name
    res_blank = client.post("/api/plants", json={"name": "   ", "watering_interval_days": 5})
    assert res_blank.status_code == 422

    # Out-of-range moisture
    res_moisture = client.post("/api/plants", json={"name": "Алоэ", "moisture_level": 150})
    assert res_moisture.status_code == 422

    # Invalid interval
    res_interval = client.post("/api/plants", json={"name": "Алоэ", "watering_interval_days": 0})
    assert res_interval.status_code == 422

    # Invalid enum
    res_enum = client.post("/api/plants", json={"name": "Алоэ", "sunlight": "laser_beam"})
    assert res_enum.status_code == 422

    # Non-existent plant IDs
    assert client.get("/api/plants/999999").status_code == 404
    assert client.patch("/api/plants/999999", json={"name": "Новое имя"}).status_code == 404
    assert client.post("/api/plants/999999/water", json={}).status_code == 404
    assert client.delete("/api/plants/999999").status_code == 404


def test_stats_advisor_export_import_and_seed(client: TestClient):
    seed_res = client.post("/api/demo/seed")
    assert seed_res.status_code == 201
    assert seed_res.json()["seeded_count"] == 6

    stats_res = client.get("/api/stats")
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_plants"] == 6
    assert stats["overdue_count"] >= 2
    assert len(stats["forecast_7_days"]) == 7

    advisor_res = client.post(
        "/api/advisor",
        json={
            "plant_type": "succulent",
            "sunlight": "bright_direct",
            "season": "autumn_winter",
            "pot_material": "terracotta",
        },
    )
    assert advisor_res.status_code == 200
    assert advisor_res.json()["recommended_interval_days"] >= 1

    export_res = client.get("/api/export")
    assert export_res.status_code == 200
    exported = export_res.json()
    assert exported["count"] == 6

    import_res = client.post("/api/import", json={"plants": exported["plants"][:2]})
    assert import_res.status_code == 201
    assert import_res.json()["imported_count"] == 2


def test_optional_basic_auth_protection(client: TestClient, monkeypatch):
    monkeypatch.setenv("APP_AUTH_USER", "curator")
    monkeypatch.setenv("APP_AUTH_PASS", "demo_pass_for_test")
    get_settings.cache_clear()
    try:
        # Health stays accessible
        assert client.get("/api/health").status_code == 200
        # Protected route rejects missing auth
        assert client.get("/api/plants").status_code == 401
        # Valid basic auth passes
        token = base64.b64encode(b"curator:demo_pass_for_test").decode("utf-8")
        res = client.get("/api/plants", headers={"Authorization": f"Basic {token}"})
        assert res.status_code == 200
    finally:
        get_settings.cache_clear()


def test_frontend_static_assets_and_filters(client: TestClient):
    # Index & static files served
    index_res = client.get("/")
    assert index_res.status_code == 200
    assert "PlantPulse" in index_res.text

    css_res = client.get("/static/styles.css")
    assert css_res.status_code == 200

    js_res = client.get("/static/app.js")
    assert js_res.status_code == 200

    # Filtering & sorting on seeded data
    client.post("/api/demo/seed")
    fav_res = client.get("/api/plants", params={"favorite": True, "sort": "name_asc"})
    assert fav_res.status_code == 200
    favs = fav_res.json()
    assert len(favs) == 3
    assert [p["name"] for p in favs] == sorted(p["name"] for p in favs)

    room_res = client.get("/api/plants", params={"room": "Спальня"})
    assert room_res.status_code == 200
    assert all(p["room"] == "Спальня" for p in room_res.json())

