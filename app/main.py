import base64
import secrets
from datetime import timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.orm import Session

from app import services
from app.config import get_settings
from app.database import get_db
from app.models import CareLog, Plant, utc_now
from app.schemas import (
    CareAdvisorRequest,
    CareAdvisorResponse,
    CareLogCreate,
    ImportPlantsRequest,
    PlantCreate,
    PlantDetailOut,
    PlantOut,
    PlantUpdate,
    PlantWaterRequest,
    StatsOut,
)

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

app = FastAPI(
    title="PlantPulse",
    description="Интерактивный дневник и студия ухода за комнатными растениями",
    version="1.0.0",
)


@app.middleware("http")
async def optional_basic_auth_middleware(request: Request, call_next):
    """Protect app routes with HTTP Basic Auth when APP_AUTH_USER & APP_AUTH_PASS are configured."""
    settings = get_settings()
    if not settings.auth_enabled or request.url.path == "/api/health":
        return await call_next(request)

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Basic "):
        try:
            decoded = base64.b64decode(auth_header[6:]).decode("utf-8")
            username, password = decoded.split(":", 1)
            if secrets.compare_digest(username, settings.app_auth_user) and secrets.compare_digest(
                password, settings.app_auth_pass
            ):
                return await call_next(request)
        except Exception:
            pass

    return Response(
        status_code=status.HTTP_401_UNAUTHORIZED,
        headers={"WWW-Authenticate": 'Basic realm="PlantPulse"'},
        content="Authentication required",
    )


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/", include_in_schema=False)
def serve_index():
    index_file = STATIC_DIR / "index.html"
    if not index_file.exists():
        return JSONResponse({"app": "PlantPulse", "status": "api_only"})
    return FileResponse(str(index_file))


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}


@app.get("/api/stats", response_model=StatsOut)
def get_stats(db: Session = Depends(get_db)):
    return services.compute_stats(db)


@app.get("/api/plants", response_model=list[PlantOut])
def get_plants(
    q: str | None = None,
    room: str | None = None,
    sunlight: str | None = None,
    health_status: str | None = None,
    urgency: str | None = None,
    favorite: bool | None = None,
    sort: str = "due_asc",
    db: Session = Depends(get_db),
):
    return services.list_plants(
        db=db,
        q=q,
        room=room,
        sunlight=sunlight,
        health_status=health_status,
        urgency=urgency,
        favorite=favorite,
        sort=sort,
    )


@app.post("/api/plants", response_model=PlantDetailOut, status_code=status.HTTP_201_CREATED)
def create_plant_endpoint(payload: PlantCreate, db: Session = Depends(get_db)):
    return services.create_plant(db, payload)


@app.post("/api/plants/water-overdue")
def water_overdue_endpoint(db: Session = Depends(get_db)):
    return services.water_all_overdue(db)


@app.get("/api/plants/{plant_id}", response_model=PlantDetailOut)
def get_plant_endpoint(plant_id: int, db: Session = Depends(get_db)):
    plant = services.get_plant_or_none(db, plant_id)
    if not plant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Растение не найдено")
    return services.serialize_plant_detail(plant)


@app.patch("/api/plants/{plant_id}", response_model=PlantDetailOut)
def update_plant_endpoint(plant_id: int, payload: PlantUpdate, db: Session = Depends(get_db)):
    plant = services.get_plant_or_none(db, plant_id)
    if not plant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Растение не найдено")
    return services.update_plant(db, plant, payload)


@app.delete("/api/plants/{plant_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_plant_endpoint(plant_id: int, db: Session = Depends(get_db)):
    plant = services.get_plant_or_none(db, plant_id)
    if not plant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Растение не найдено")
    db.delete(plant)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/api/plants/{plant_id}/water", response_model=PlantDetailOut)
def water_plant_endpoint(
    plant_id: int,
    payload: PlantWaterRequest = PlantWaterRequest(),
    db: Session = Depends(get_db),
):
    plant = services.get_plant_or_none(db, plant_id)
    if not plant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Растение не найдено")
    return services.water_plant(db, plant, payload)


@app.post("/api/plants/{plant_id}/care-logs", response_model=PlantDetailOut, status_code=status.HTTP_201_CREATED)
def add_care_log_endpoint(plant_id: int, payload: CareLogCreate, db: Session = Depends(get_db)):
    plant = services.get_plant_or_none(db, plant_id)
    if not plant:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Растение не найдено")
    return services.add_care_log(db, plant, payload)


@app.post("/api/advisor", response_model=CareAdvisorResponse)
def care_advisor_endpoint(payload: CareAdvisorRequest):
    return services.recommend_care(payload)


@app.get("/api/export")
def export_plants(db: Session = Depends(get_db)):
    plants = services.list_plants(db, sort="name_asc")
    return {
        "exported_at": utc_now().isoformat(),
        "count": len(plants),
        "plants": [
            {
                "name": p.name,
                "species": p.species,
                "room": p.room,
                "sunlight": p.sunlight,
                "watering_interval_days": p.watering_interval_days,
                "last_watered_at": p.last_watered_at.isoformat(),
                "moisture_level": p.moisture_level,
                "health_status": p.health_status,
                "notes": p.notes,
                "favorite": p.favorite,
                "color_tag": p.color_tag,
            }
            for p in plants
        ],
    }


@app.post("/api/import", status_code=status.HTTP_201_CREATED)
def import_plants(payload: ImportPlantsRequest, db: Session = Depends(get_db)):
    created_ids = []
    for item in payload.plants:
        created = services.create_plant(db, item)
        created_ids.append(created.id)
    return {"imported_count": len(created_ids), "plant_ids": created_ids}


@app.post("/api/demo/seed", status_code=status.HTTP_201_CREATED)
def seed_demo_plants(db: Session = Depends(get_db)):
    now = utc_now()
    demo_items = [
        Plant(
            name="Монстера Делициоза",
            species="Monstera deliciosa",
            room="Гостиная",
            sunlight="bright_indirect",
            watering_interval_days=7,
            last_watered_at=now - timedelta(days=9),
            moisture_level=24,
            health_status="needs_attention",
            notes="Протирать листья от пыли раз в неделю, опора из мха.",
            favorite=True,
            color_tag="emerald",
            created_at=now,
            updated_at=now,
        ),
        Plant(
            name="Фикус Лирата",
            species="Ficus lyrata",
            room="Кабинет",
            sunlight="bright_indirect",
            watering_interval_days=6,
            last_watered_at=now - timedelta(days=6),
            moisture_level=38,
            health_status="good",
            notes="Не любит сквозняки и резкие перестановки.",
            favorite=True,
            color_tag="teal",
            created_at=now,
            updated_at=now,
        ),
        Plant(
            name="Замиокулькас",
            species="Zamioculcas zamiifolia",
            room="Спальня",
            sunlight="low_light",
            watering_interval_days=14,
            last_watered_at=now - timedelta(days=3),
            moisture_level=62,
            health_status="thriving",
            notes="Полив только после полного просыхания грунта.",
            favorite=False,
            color_tag="emerald",
            created_at=now,
            updated_at=now,
        ),
        Plant(
            name="Нефролепис (Папоротник)",
            species="Nephrolepis exaltata",
            room="Кухня",
            sunlight="medium",
            watering_interval_days=3,
            last_watered_at=now - timedelta(days=4),
            moisture_level=22,
            health_status="needs_attention",
            notes="Требует регулярного опрыскивания мягкой водой.",
            favorite=False,
            color_tag="amber",
            created_at=now,
            updated_at=now,
        ),
        Plant(
            name="Розмарин домашний",
            species="Salvia rosmarinus",
            room="Балкон",
            sunlight="bright_direct",
            watering_interval_days=4,
            last_watered_at=now - timedelta(days=1),
            moisture_level=72,
            health_status="thriving",
            notes="Максимум солнца, рыхлый дренированный грунт.",
            favorite=True,
            color_tag="violet",
            created_at=now,
            updated_at=now,
        ),
        Plant(
            name="Калатея Орбифолия",
            species="Goeppertia orbifolia",
            room="Спальня",
            sunlight="medium",
            watering_interval_days=5,
            last_watered_at=now - timedelta(days=3),
            moisture_level=58,
            health_status="good",
            notes="Поливать отстоянной водой комнатной температуры.",
            favorite=False,
            color_tag="rose",
            created_at=now,
            updated_at=now,
        ),
    ]
    db.add_all(demo_items)
    db.flush()
    for p in demo_items:
        db.add(
            CareLog(
                plant_id=p.id,
                action_type="note",
                note="Добавлено из демо-теплицы PlantPulse",
                moisture_after=p.moisture_level,
                performed_at=now,
            )
        )
    db.commit()
    return {"seeded_count": len(demo_items), "plant_ids": [p.id for p in demo_items]}
