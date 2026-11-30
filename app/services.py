from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models import CareLog, Plant, utc_now
from app.schemas import (
    CareAdvisorRequest,
    CareAdvisorResponse,
    CareLogCreate,
    ForecastDay,
    PlantCreate,
    PlantDetailOut,
    PlantOut,
    PlantUpdate,
    PlantWaterRequest,
    RoomStat,
    StatsOut,
    SunlightLevel,
)

DAY_NAMES_RU = ["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"]


def ensure_utc(dt: datetime) -> datetime:
    """Normalize naive or aware datetimes to UTC."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def compute_hydration(plant: Plant, now: datetime | None = None) -> tuple[datetime, int, str]:
    """Compute next watering timestamp, remaining days, and urgency label."""
    ref = ensure_utc(now or utc_now())
    last_watered = ensure_utc(plant.last_watered_at)
    next_watering = last_watered + timedelta(days=plant.watering_interval_days)
    days_until = (next_watering.date() - ref.date()).days

    if days_until < 0:
        urgency = "overdue"
    elif days_until == 0:
        urgency = "due_today"
    elif days_until <= 2:
        urgency = "upcoming"
    else:
        urgency = "hydrated"
    return next_watering, days_until, urgency


def serialize_plant(plant: Plant, now: datetime | None = None) -> PlantOut:
    next_watering, days_until, urgency = compute_hydration(plant, now)
    return PlantOut(
        id=plant.id,
        name=plant.name,
        species=plant.species,
        room=plant.room,
        sunlight=plant.sunlight,
        watering_interval_days=plant.watering_interval_days,
        last_watered_at=ensure_utc(plant.last_watered_at),
        moisture_level=plant.moisture_level,
        health_status=plant.health_status,
        notes=plant.notes,
        favorite=plant.favorite,
        color_tag=plant.color_tag,
        created_at=ensure_utc(plant.created_at),
        updated_at=ensure_utc(plant.updated_at),
        next_watering_at=next_watering,
        days_until_watering=days_until,
        urgency_status=urgency,
        care_logs_count=len(plant.care_logs) if plant.care_logs is not None else 0,
    )


def serialize_plant_detail(plant: Plant, now: datetime | None = None) -> PlantDetailOut:
    base = serialize_plant(plant, now)
    return PlantDetailOut(
        **base.model_dump(),
        care_logs=plant.care_logs,
    )


def create_plant(db: Session, payload: PlantCreate) -> PlantDetailOut:
    now = utc_now()
    last_watered = ensure_utc(payload.last_watered_at) if payload.last_watered_at else now
    plant = Plant(
        name=payload.name,
        species=payload.species,
        room=payload.room,
        sunlight=payload.sunlight.value,
        watering_interval_days=payload.watering_interval_days,
        last_watered_at=last_watered,
        moisture_level=payload.moisture_level,
        health_status=payload.health_status.value,
        notes=payload.notes,
        favorite=payload.favorite,
        color_tag=payload.color_tag.value,
        created_at=now,
        updated_at=now,
    )
    db.add(plant)
    db.flush()
    db.add(
        CareLog(
            plant_id=plant.id,
            action_type="note",
            note="Растение добавлено в коллекцию",
            moisture_after=plant.moisture_level,
            performed_at=now,
        )
    )
    db.commit()
    db.refresh(plant)
    return serialize_plant_detail(plant, now)


def list_plants(
    db: Session,
    q: str | None = None,
    room: str | None = None,
    sunlight: str | None = None,
    health_status: str | None = None,
    urgency: str | None = None,
    favorite: bool | None = None,
    sort: str = "due_asc",
) -> list[PlantOut]:
    stmt = select(Plant).options(selectinload(Plant.care_logs))
    if room:
        stmt = stmt.where(Plant.room == room)
    if sunlight:
        stmt = stmt.where(Plant.sunlight == sunlight)
    if health_status:
        stmt = stmt.where(Plant.health_status == health_status)
    if favorite is not None:
        stmt = stmt.where(Plant.favorite == favorite)

    plants = db.scalars(stmt).all()
    now = utc_now()
    items = [serialize_plant(p, now) for p in plants]

    if q:
        needle = q.strip().lower()
        items = [
            item
            for item in items
            if needle in item.name.lower()
            or needle in item.species.lower()
            or needle in item.room.lower()
            or needle in item.notes.lower()
        ]
    if urgency:
        items = [item for item in items if item.urgency_status == urgency]

    sort_key_map = {
        "due_asc": lambda x: (x.days_until_watering, x.name.lower()),
        "name_asc": lambda x: x.name.lower(),
        "moisture_asc": lambda x: (x.moisture_level, x.days_until_watering),
        "updated_desc": lambda x: -x.updated_at.timestamp(),
    }
    items.sort(key=sort_key_map.get(sort, sort_key_map["due_asc"]))
    return items


def get_plant_or_none(db: Session, plant_id: int) -> Plant | None:
    stmt = select(Plant).options(selectinload(Plant.care_logs)).where(Plant.id == plant_id)
    return db.scalar(stmt)


def update_plant(db: Session, plant: Plant, payload: PlantUpdate) -> PlantDetailOut:
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        if hasattr(value, "value"):
            value = value.value
        if field == "last_watered_at" and value is not None:
            value = ensure_utc(value)
        setattr(plant, field, value)
    plant.updated_at = utc_now()
    db.commit()
    db.refresh(plant)
    return serialize_plant_detail(plant)


def water_plant(db: Session, plant: Plant, payload: PlantWaterRequest) -> PlantDetailOut:
    now = utc_now()
    plant.last_watered_at = now
    plant.moisture_level = payload.moisture_level
    plant.updated_at = now
    db.add(
        CareLog(
            plant_id=plant.id,
            action_type="water",
            note=payload.note,
            moisture_after=payload.moisture_level,
            performed_at=now,
        )
    )
    db.commit()
    db.refresh(plant)
    return serialize_plant_detail(plant, now)


def water_all_overdue(db: Session) -> dict:
    now = utc_now()
    plants = db.scalars(select(Plant)).all()
    watered_ids: list[int] = []
    for plant in plants:
        _, days_until, _ = compute_hydration(plant, now)
        if days_until <= 0:
            plant.last_watered_at = now
            plant.moisture_level = max(plant.moisture_level, 85)
            plant.updated_at = now
            db.add(
                CareLog(
                    plant_id=plant.id,
                    action_type="water",
                    note="Массовый полив просроченных растений",
                    moisture_after=plant.moisture_level,
                    performed_at=now,
                )
            )
            watered_ids.append(plant.id)
    db.commit()
    return {"watered_count": len(watered_ids), "plant_ids": watered_ids}


def add_care_log(db: Session, plant: Plant, payload: CareLogCreate) -> PlantDetailOut:
    now = utc_now()
    if payload.moisture_after is not None:
        plant.moisture_level = payload.moisture_after
    if payload.action_type.value == "water":
        plant.last_watered_at = now
    plant.updated_at = now
    db.add(
        CareLog(
            plant_id=plant.id,
            action_type=payload.action_type.value,
            note=payload.note,
            moisture_after=payload.moisture_after,
            performed_at=now,
        )
    )
    db.commit()
    db.refresh(plant)
    return serialize_plant_detail(plant, now)


def compute_stats(db: Session) -> StatsOut:
    now = utc_now()
    plants = db.scalars(select(Plant).options(selectinload(Plant.care_logs))).all()
    serialized = [serialize_plant(p, now) for p in plants]
    total_logs = db.scalar(select(func.count(CareLog.id))) or 0

    room_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    health_counts: Counter[str] = Counter()
    overdue_count = 0
    due_today_count = 0
    favorite_count = 0

    forecast_buckets: dict[str, list[PlantOut]] = defaultdict(list)
    today = now.date()

    for p in serialized:
        room_totals[p.room][0] += 1
        if p.urgency_status == "overdue":
            overdue_count += 1
            room_totals[p.room][1] += 1
            forecast_buckets[today.isoformat()].append(p)
        elif p.urgency_status == "due_today":
            due_today_count += 1
            forecast_buckets[today.isoformat()].append(p)
        else:
            target_day = p.next_watering_at.date()
            if today <= target_day <= today + timedelta(days=6):
                forecast_buckets[target_day.isoformat()].append(p)

        if p.favorite:
            favorite_count += 1
        health_counts[p.health_status] += 1

    avg_moisture = (
        round(sum(p.moisture_level for p in serialized) / len(serialized), 1)
        if serialized
        else 0.0
    )

    by_room = [
        RoomStat(room=room, count=vals[0], overdue=vals[1])
        for room, vals in sorted(room_totals.items(), key=lambda kv: (-kv[1][0], kv[0]))
    ]

    forecast_7_days: list[ForecastDay] = []
    for offset in range(7):
        day = today + timedelta(days=offset)
        day_key = day.isoformat()
        day_plants = forecast_buckets.get(day_key, [])
        label = "Сегодня" if offset == 0 else ("Завтра" if offset == 1 else f"{DAY_NAMES_RU[day.weekday()]} {day.strftime('%d.%m')}")
        forecast_7_days.append(
            ForecastDay(
                date=day_key,
                label=label,
                plant_ids=[p.id for p in day_plants],
                plant_names=[p.name for p in day_plants],
                count=len(day_plants),
            )
        )

    return StatsOut(
        total_plants=len(serialized),
        overdue_count=overdue_count,
        due_today_count=due_today_count,
        favorite_count=favorite_count,
        avg_moisture=avg_moisture,
        total_care_logs=int(total_logs),
        by_room=by_room,
        by_health=dict(health_counts),
        forecast_7_days=forecast_7_days,
    )


def recommend_care(req: CareAdvisorRequest) -> CareAdvisorResponse:
    """Deterministic botanical care calculator (no LLM required)."""
    profiles = {
        "succulent": (14, 30, SunlightLevel.bright_direct, "Суккуленты накапливают влагу в листьях — давайте грунту полностью просохнуть."),
        "fern": (3, 75, SunlightLevel.medium, "Папоротники любят стабильную влажность почвы и регулярное опрыскивание."),
        "tropical": (6, 65, SunlightLevel.bright_indirect, "Тропическим растениям нужен рыхлый грунт и рассеянный свет без прямых ожогов."),
        "orchid": (8, 55, SunlightLevel.bright_indirect, "Орхидеи лучше поливать методом погружения, когда корни становятся серебристыми."),
        "herb": (4, 70, SunlightLevel.bright_direct, "Пряные травы активно испаряют влагу при ярком солнце — проверяйте верхний слой почвы."),
    }
    base_days, target_moisture, suggested_light, core_tip = profiles.get(
        req.plant_type,
        (7, 60, SunlightLevel.bright_indirect, "Проверяйте влажность почвы на глубине 2–3 см перед поливом."),
    )

    interval = float(base_days)
    tips = [core_tip]

    if req.sunlight == SunlightLevel.bright_direct:
        interval *= 0.85
        tips.append("При ярком прямом солнце испарение выше — сократите интервал полива примерно на 15%.")
    elif req.sunlight == SunlightLevel.low_light:
        interval *= 1.3
        tips.append("В тени растения пьют медленнее — избегайте перелива и застоя воды в поддоне.")

    if req.season == "autumn_winter":
        interval *= 1.35
        tips.append("В осенне-зимний период замедляется рост: увеличьте паузу между поливами.")
    else:
        tips.append("Весной и летом в период активного роста полезно вносить удобрение раз в 2–3 недели.")

    if req.pot_material == "terracotta":
        interval *= 0.85
        tips.append("Терракотовый горшок дышит и быстрее испаряет влагу, чем пластик или глазурованная керамика.")
    elif req.pot_material == "plastic":
        interval *= 1.1
        tips.append("Пластиковый горшок дольше удерживает влагу — обязательно наличие дренажных отверстий.")

    final_days = max(1, min(365, round(interval)))
    return CareAdvisorResponse(
        recommended_interval_days=final_days,
        target_moisture=target_moisture,
        tips=tips,
        suggested_sunlight=suggested_light,
    )
