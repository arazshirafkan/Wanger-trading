"""paper equity curve and stop-limit orders

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

KIND = "ck_paper_orders_kind"


def upgrade() -> None:
    op.create_table(
        "paper_equity",
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("equity", sa.Numeric(38, 18), nullable=False),
        sa.Column("balance", sa.Numeric(38, 18), nullable=False),
        sa.Column("deposits", sa.Numeric(38, 18), nullable=False),
        sa.ForeignKeyConstraint(
            ["account_id"], ["paper_accounts.id"], name=op.f("fk_paper_equity_account_id_paper_accounts"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("account_id", "ts", name=op.f("pk_paper_equity")),
    )
    op.alter_column("paper_orders", "type", type_=sa.String(10), existing_type=sa.String(8), existing_nullable=False)
    op.drop_constraint(op.f(KIND), "paper_orders", type_="check")
    op.create_check_constraint(
        op.f(KIND), "paper_orders", "side IN ('buy','sell') AND type IN ('market','limit','stop','stop_limit')"
    )


def downgrade() -> None:
    # An older version cannot hold stop-limit orders. They are never deleted: remove or convert them first.
    count = op.get_bind().execute(sa.text("SELECT count(*) FROM paper_orders WHERE type = 'stop_limit'")).scalar()
    if count:
        raise RuntimeError(f"{count} stop-limit orders exist; the previous version cannot represent them")
    op.drop_constraint(op.f(KIND), "paper_orders", type_="check")
    op.create_check_constraint(op.f(KIND), "paper_orders", "side IN ('buy','sell') AND type IN ('market','limit','stop')")
    op.alter_column("paper_orders", "type", type_=sa.String(8), existing_type=sa.String(10), existing_nullable=False)
    op.drop_table("paper_equity")
