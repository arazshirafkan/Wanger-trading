import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

pytestmark = pytest.mark.integration


def test_models_match_migrations(database):
    command.check(Config("alembic.ini"))


def test_downgrade_and_upgrade(database, monkeypatch):
    """Runs on its own database, never on one with data."""
    from backend.core.config import get_settings

    name = database.rsplit("/", 1)[1] + "_updown"
    admin = create_engine(database, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'DROP DATABASE IF EXISTS "{name}"'))
        c.execute(text(f'CREATE DATABASE "{name}"'))
    url = database.rsplit("/", 1)[0] + "/" + name
    monkeypatch.setattr(get_settings(), "database_url", url)
    try:
        cfg = Config("alembic.ini")
        command.upgrade(cfg, "head")
        command.downgrade(cfg, "base")
        engine = create_engine(url)
        with engine.connect() as c:
            left = (
                c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'")).scalars().all()
            )
        assert left == ["alembic_version"]
        command.upgrade(cfg, "head")
        engine.dispose()
    finally:
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE "{name}" WITH (FORCE)'))
        admin.dispose()
