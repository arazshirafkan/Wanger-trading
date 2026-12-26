"""append-only protection for history tables

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = (
    "audit_logs", "decision_snapshots", "decision_checks", "decision_events", "strategy_versions", "strategy_parameters",
    "paper_executions", "ledger_entries", "trade_revisions",
)


def upgrade() -> None:
    # Updates are never allowed. Deletes are allowed only in a transaction that opted in with
    # SET LOCAL wanger.allow_purge = 'on' (account erasure, deleting an owned parent record).
    op.execute(
        """
        CREATE FUNCTION wanger_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF TG_OP = 'DELETE' AND current_setting('wanger.allow_purge', true) = 'on' THEN
            RETURN OLD;
          END IF;
          RAISE EXCEPTION '% is append-only', TG_TABLE_NAME USING ERRCODE = 'restrict_violation';
        END $$
        """
    )
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION wanger_append_only()"
        )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
    op.execute("DROP FUNCTION wanger_append_only()")
