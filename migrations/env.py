"""Alembic environment. The URL always comes from WANGER_DATABASE_URL, never from a file in Git."""

from alembic import context
from sqlalchemy import create_engine, text

from backend.core.config import get_settings
from backend.models import Base

target_metadata = Base.metadata


def run() -> None:
    url = get_settings().database_url
    if context.is_offline_mode():
        context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    with create_engine(url).connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata, compare_type=True)
        with context.begin_transaction():
            # Two containers starting together must not migrate at the same time.
            connection.execute(text("SELECT pg_advisory_xact_lock(7240031)"))
            context.run_migrations()


run()
