from datetime import datetime
from enum import Enum
from pydantic import BaseModel, ConfigDict, Field, field_validator


class SunlightLevel(str, Enum):
    bright_direct = "bright_direct"
    bright_indirect = "bright_indirect"
    medium = "medium"
    low_light = "low_light"


class HealthStatus(str, Enum):
    thriving = "thriving"
    good = "good"
    needs_attention = "needs_attention"
    critical = "critical"


class CareActionType(str, Enum):
    water = "water"
    fertilize = "fertilize"
    mist = "mist"
    repot = "repot"
    prune = "prune"
    note = "note"


class ColorTag(str, Enum):
    emerald = "emerald"
    teal = "teal"
    amber = "amber"
    rose = "rose"
    violet = "violet"


class CareLogCreate(BaseModel):
    action_type: CareActionType = CareActionType.note
    note: str = Field(default="", max_length=500)
    moisture_after: int | None = Field(default=None, ge=0, le=100)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        return value.strip()


class CareLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    plant_id: int
    action_type: str
    note: str
    moisture_after: int | None
    performed_at: datetime


class PlantBase(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    species: str = Field(default="", max_length=120)
    room: str = Field(default="Гостиная", min_length=1, max_length=60)
    sunlight: SunlightLevel = SunlightLevel.bright_indirect
    watering_interval_days: int = Field(default=7, ge=1, le=365)
    moisture_level: int = Field(default=65, ge=0, le=100)
    health_status: HealthStatus = HealthStatus.good
    notes: str = Field(default="", max_length=2000)
    favorite: bool = False
    color_tag: ColorTag = ColorTag.emerald

    @field_validator("name", "room")
    @classmethod
    def non_blank_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не может быть пустым или состоять только из пробелов")
        return cleaned

    @field_validator("species", "notes")
    @classmethod
    def strip_optional_text(cls, value: str) -> str:
        return value.strip()


class PlantCreate(PlantBase):
    last_watered_at: datetime | None = None


class PlantUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    species: str | None = Field(default=None, max_length=120)
    room: str | None = Field(default=None, min_length=1, max_length=60)
    sunlight: SunlightLevel | None = None
    watering_interval_days: int | None = Field(default=None, ge=1, le=365)
    last_watered_at: datetime | None = None
    moisture_level: int | None = Field(default=None, ge=0, le=100)
    health_status: HealthStatus | None = None
    notes: str | None = Field(default=None, max_length=2000)
    favorite: bool | None = None
    color_tag: ColorTag | None = None

    @field_validator("name", "room")
    @classmethod
    def non_blank_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Поле не может быть пустым или состоять только из пробелов")
        return cleaned

    @field_validator("species", "notes")
    @classmethod
    def strip_optional(cls, value: str | None) -> str | None:
        return value.strip() if value is not None else None


class PlantWaterRequest(BaseModel):
    note: str = Field(default="Плановый полив", max_length=500)
    moisture_level: int = Field(default=85, ge=0, le=100)

    @field_validator("note")
    @classmethod
    def strip_water_note(cls, value: str) -> str:
        cleaned = value.strip()
        return cleaned or "Плановый полив"


class PlantOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    species: str
    room: str
    sunlight: str
    watering_interval_days: int
    last_watered_at: datetime
    moisture_level: int
    health_status: str
    notes: str
    favorite: bool
    color_tag: str
    created_at: datetime
    updated_at: datetime
    next_watering_at: datetime
    days_until_watering: int
    urgency_status: str
    care_logs_count: int = 0


class PlantDetailOut(PlantOut):
    care_logs: list[CareLogOut] = []


class RoomStat(BaseModel):
    room: str
    count: int
    overdue: int


class ForecastDay(BaseModel):
    date: str
    label: str
    plant_ids: list[int]
    plant_names: list[str]
    count: int


class StatsOut(BaseModel):
    total_plants: int
    overdue_count: int
    due_today_count: int
    favorite_count: int
    avg_moisture: float
    total_care_logs: int
    by_room: list[RoomStat]
    by_health: dict[str, int]
    forecast_7_days: list[ForecastDay]


class CareAdvisorRequest(BaseModel):
    plant_type: str = Field(default="tropical", min_length=1, max_length=60)
    sunlight: SunlightLevel = SunlightLevel.bright_indirect
    season: str = Field(default="spring_summer", pattern="^(spring_summer|autumn_winter)$")
    pot_material: str = Field(default="ceramic", pattern="^(terracotta|ceramic|plastic)$")


class CareAdvisorResponse(BaseModel):
    recommended_interval_days: int
    target_moisture: int
    tips: list[str]
    suggested_sunlight: SunlightLevel


class ImportPlantsRequest(BaseModel):
    plants: list[PlantCreate] = Field(min_length=1, max_length=100)
