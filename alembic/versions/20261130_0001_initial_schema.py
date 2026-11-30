"""initial schema for plants and care_logs

Revision ID: 20261130_0001
Revises:
Create Date: 2026-11-30 22:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261130_0001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "plants",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("species", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("room", sa.String(length=60), nullable=False, server_default="Гостиная"),
        sa.Column("sunlight", sa.String(length=30), nullable=False, server_default="bright_indirect"),
        sa.Column("watering_interval_days", sa.Integer(), nullable=False, server_default="7"),
        sa.Column("last_watered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("moisture_level", sa.Integer(), nullable=False, server_default="65"),
        sa.Column("health_status", sa.String(length=30), nullable=False, server_default="good"),
        sa.Column("notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("favorite", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("color_tag", sa.String(length=20), nullable=False, server_default="emerald"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_plants_id", "plants", ["id"], unique=False)

    op.create_table(
        "care_logs",
        sa.Column("id", sa.Integer(), primary_key=True, nullable=False),
        sa.Column(
            "plant_id",
            sa.Integer(),
            sa.ForeignKey("plants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("action_type", sa.String(length=30), nullable=False, server_default="water"),
        sa.Column("note", sa.Text(), nullable=False, server_default=""),
        sa.Column("moisture_after", sa.Integer(), nullable=True),
        sa.Column("performed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_care_logs_id", "care_logs", ["id"], unique=False)
    op.create_index("ix_care_logs_plant_id", "care_logs", ["plant_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_care_logs_plant_id", table_name="care_logs")
    op.drop_index("ix_care_logs_id", table_name="care_logs")
    op.drop_table("care_logs")
    op.drop_index("ix_plants_id", table_name="plants")
    op.drop_table("plants")
