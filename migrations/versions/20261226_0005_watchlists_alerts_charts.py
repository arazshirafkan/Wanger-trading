"""watchlists scanner alerts and charts

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("macro_observations",
    sa.Column("series", sa.String(length=20), nullable=False),
    sa.Column("day", sa.DateTime(timezone=True), nullable=False),
    sa.Column("value", sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint("series", "day", name=op.f("pk_macro_observations"))
    )
    op.create_table("chart_layouts",
    sa.Column("user_id", sa.Uuid(), nullable=False),
    sa.Column("name", sa.String(length=60), nullable=False),
    sa.Column("config", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_chart_layouts_user_id_users"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_chart_layouts")),
    sa.UniqueConstraint("user_id", "name", name=op.f("uq_chart_layouts_user_id_name"))
    )
    op.create_index(op.f("ix_chart_layouts_user_id"), "chart_layouts", ["user_id"], unique=False)
    op.create_table("watchlists",
    sa.Column("user_id", sa.Uuid(), nullable=False),
    sa.Column("name", sa.String(length=60), nullable=False),
    sa.Column("is_favourites", sa.Boolean(), nullable=False),
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_watchlists_user_id_users"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_watchlists")),
    sa.UniqueConstraint("user_id", "name", name=op.f("uq_watchlists_user_id_name"))
    )
    op.create_index(op.f("ix_watchlists_user_id"), "watchlists", ["user_id"], unique=False)
    op.create_index("uq_watchlists_favourites", "watchlists", ["user_id"], unique=True, postgresql_where=sa.text("is_favourites"))
    op.create_table("alerts",
    sa.Column("user_id", sa.Uuid(), nullable=False),
    sa.Column("instrument_id", sa.Uuid(), nullable=False),
    sa.Column("name", sa.String(length=80), nullable=False),
    sa.Column("timeframe", sa.String(length=4), nullable=False),
    sa.Column("conditions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("match", sa.String(length=3), nullable=False),
    sa.Column("repeat", sa.Boolean(), nullable=False),
    sa.Column("cooldown_minutes", sa.Integer(), nullable=False),
    sa.Column("email", sa.Boolean(), nullable=False),
    sa.Column("status", sa.String(length=8), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("is_met", sa.Boolean(), nullable=False),
    sa.Column("checked_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("problem", sa.String(length=60), nullable=True),
    sa.Column("triggered_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("trigger_count", sa.Integer(), nullable=False),
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.CheckConstraint("match IN ('all','any')", name=op.f("ck_alerts_match")),
    sa.CheckConstraint("status IN ('active','paused','done','expired')", name=op.f("ck_alerts_status")),
    sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("fk_alerts_instrument_id_instruments"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_alerts_user_id_users"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_alerts"))
    )
    op.create_index("ix_alerts_status", "alerts", ["status"], unique=False)
    op.create_index(op.f("ix_alerts_user_id"), "alerts", ["user_id"], unique=False)
    op.create_table("chart_drawings",
    sa.Column("user_id", sa.Uuid(), nullable=False),
    sa.Column("instrument_id", sa.Uuid(), nullable=False),
    sa.Column("kind", sa.String(length=20), nullable=False),
    sa.Column("points", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("text", sa.String(length=200), nullable=False),
    sa.Column("color", sa.String(length=10), nullable=False),
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("fk_chart_drawings_instrument_id_instruments"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_chart_drawings_user_id_users"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_chart_drawings"))
    )
    op.create_index("ix_chart_drawings_user_instrument", "chart_drawings", ["user_id", "instrument_id"], unique=False)
    op.create_table("market_snapshots",
    sa.Column("instrument_id", sa.Uuid(), nullable=False),
    sa.Column("timeframe", sa.String(length=4), nullable=False),
    sa.Column("price", sa.Numeric(precision=38, scale=18), nullable=False),
    sa.Column("change", sa.Float(), nullable=False),
    sa.Column("change_5", sa.Float(), nullable=False),
    sa.Column("change_20", sa.Float(), nullable=False),
    sa.Column("volume_ratio", sa.Float(), nullable=True),
    sa.Column("volatility", sa.Float(), nullable=False),
    sa.Column("atr_fraction", sa.Float(), nullable=False),
    sa.Column("rsi", sa.Float(), nullable=True),
    sa.Column("adx", sa.Float(), nullable=True),
    sa.Column("score", sa.Float(), nullable=False),
    sa.Column("bias", sa.String(length=10), nullable=False),
    sa.Column("structure", sa.String(length=30), nullable=False),
    sa.Column("breakout", sa.String(length=20), nullable=False),
    sa.Column("unusual", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("spark", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("source_id", sa.String(length=30), nullable=False),
    sa.Column("freshness", sa.String(length=12), nullable=False),
    sa.Column("as_of", sa.DateTime(timezone=True), nullable=False),
    sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("fk_market_snapshots_instrument_id_instruments"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["source_id"], ["data_sources.id"], name=op.f("fk_market_snapshots_source_id_data_sources")),
    sa.PrimaryKeyConstraint("instrument_id", "timeframe", name=op.f("pk_market_snapshots"))
    )
    op.create_table("watchlist_items",
    sa.Column("watchlist_id", sa.Uuid(), nullable=False),
    sa.Column("instrument_id", sa.Uuid(), nullable=False),
    sa.Column("position", sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("fk_watchlist_items_instrument_id_instruments"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["watchlist_id"], ["watchlists.id"], name=op.f("fk_watchlist_items_watchlist_id_watchlists"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("watchlist_id", "instrument_id", name=op.f("pk_watchlist_items"))
    )
    op.create_index(op.f("ix_watchlist_items_instrument_id"), "watchlist_items", ["instrument_id"], unique=False)
    op.create_table("alert_events",
    sa.Column("user_id", sa.Uuid(), nullable=False),
    sa.Column("alert_id", sa.Uuid(), nullable=True),
    sa.Column("instrument_id", sa.Uuid(), nullable=False),
    sa.Column("name", sa.String(length=80), nullable=False),
    sa.Column("symbol", sa.String(length=40), nullable=False),
    sa.Column("price", sa.Numeric(precision=38, scale=18), nullable=True),
    sa.Column("readings", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column("source_id", sa.String(length=30), nullable=True),
    sa.Column("emailed_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("id", sa.Uuid(), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("clock_timestamp()"), nullable=False),
    sa.ForeignKeyConstraint(["alert_id"], ["alerts.id"], name=op.f("fk_alert_events_alert_id_alerts"), ondelete="SET NULL"),
    sa.ForeignKeyConstraint(["instrument_id"], ["instruments.id"], name=op.f("fk_alert_events_instrument_id_instruments"), ondelete="CASCADE"),
    sa.ForeignKeyConstraint(["user_id"], ["users.id"], name=op.f("fk_alert_events_user_id_users"), ondelete="CASCADE"),
    sa.PrimaryKeyConstraint("id", name=op.f("pk_alert_events"))
    )
    op.create_index(op.f("ix_alert_events_alert_id"), "alert_events", ["alert_id"], unique=False)
    op.create_index(op.f("ix_alert_events_user_id"), "alert_events", ["user_id"], unique=False)
    op.add_column("ingestion_jobs", sa.Column("duplicate_rows", sa.Integer(), server_default="0", nullable=False))
    op.alter_column("ingestion_jobs", "duplicate_rows", server_default=None)


def downgrade() -> None:
    op.drop_column("ingestion_jobs", "duplicate_rows")
    op.drop_index(op.f("ix_alert_events_user_id"), table_name="alert_events")
    op.drop_index(op.f("ix_alert_events_alert_id"), table_name="alert_events")
    op.drop_table("alert_events")
    op.drop_index(op.f("ix_watchlist_items_instrument_id"), table_name="watchlist_items")
    op.drop_table("watchlist_items")
    op.drop_table("market_snapshots")
    op.drop_index("ix_chart_drawings_user_instrument", table_name="chart_drawings")
    op.drop_table("chart_drawings")
    op.drop_index(op.f("ix_alerts_user_id"), table_name="alerts")
    op.drop_index("ix_alerts_status", table_name="alerts")
    op.drop_table("alerts")
    op.drop_index("uq_watchlists_favourites", table_name="watchlists", postgresql_where=sa.text("is_favourites"))
    op.drop_index(op.f("ix_watchlists_user_id"), table_name="watchlists")
    op.drop_table("watchlists")
    op.drop_index(op.f("ix_chart_layouts_user_id"), table_name="chart_layouts")
    op.drop_table("chart_layouts")
    op.drop_table("macro_observations")
