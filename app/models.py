from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Plant(Base):
    __tablename__ = "plants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    species: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    room: Mapped[str] = mapped_column(String(60), nullable=False, default="Гостиная")
    sunlight: Mapped[str] = mapped_column(String(30), nullable=False, default="bright_indirect")
    watering_interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    last_watered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    moisture_level: Mapped[int] = mapped_column(Integer, nullable=False, default=65)
    health_status: Mapped[str] = mapped_column(String(30), nullable=False, default="good")
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    color_tag: Mapped[str] = mapped_column(String(20), nullable=False, default="emerald")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now)

    care_logs: Mapped[list["CareLog"]] = relationship(
        "CareLog",
        back_populates="plant",
        cascade="all, delete-orphan",
        order_by="CareLog.performed_at.desc()",
    )


class CareLog(Base):
    __tablename__ = "care_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    plant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("plants.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(30), nullable=False, default="water")
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    moisture_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    performed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    plant: Mapped[Plant] = relationship("Plant", back_populates="care_logs")
